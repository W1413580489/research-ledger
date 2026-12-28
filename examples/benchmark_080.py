"""Publicly reproducible offline engineering benchmarks for Research Ledger 0.8.0.

Measures four deterministic offline suites with zero LLM calls and zero private
local dependencies:
  1. Static guidance & MCP tool-surface footprint (`--compare-tags` adds v0.6.1 / v0.7.0)
  2. Historical progress-view scaling across 10..10,000 SQLite batches
     (homogeneous, heterogeneous, and 5% technical-failure distributions)
  3. Evidence ingestion & verification scaling (1..100 files + 100-old/5-new archive)
  4. End-to-end 9-scenario scripted local CLI workflows comparing legacy commands (L),
     0.8.0 optimized paths (D), conservative extra-refresh paths (E), and optionally
     official published v0.7.0 baseline (A) when `--compare-tags` is passed.

Usage:
  # Run on current checkout (works with or without tiktoken installed)
  python examples/benchmark_080.py

  # Include official git tag comparisons (v0.6.1, v0.7.0 vs current v0.8.0)
  python examples/benchmark_080.py --compare-tags --out benchmark_results.json

NOTE: All measurements are offline deterministic counts (UTF-8 bytes and optional
o200k_base tokens via tiktoken). They do not measure live LLM reasoning, real API
billing, or comparison against plain Markdown workflows.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
REPO_SRC = REPO_ROOT / "src"
if REPO_SRC.is_dir() and str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))

try:
    import tiktoken  # type: ignore

    _ENC = tiktoken.get_encoding("o200k_base")
    _TIKTOKEN_VERSION: str | None = getattr(tiktoken, "__version__", "unknown")
except Exception:
    _ENC = None
    _TIKTOKEN_VERSION = None


def _count(text: str, *, unit: str) -> dict[str, int | None]:
    raw_bytes = len(text.encode("utf-8"))
    if unit == "tokens":
        if _ENC is None:
            raise RuntimeError("Token mode requested but tiktoken is unavailable")
        toks: int | None = len(_ENC.encode_ordinary(text))
    else:
        toks = None
    return {"bytes": raw_bytes, "tokens": toks}


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _compact_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _extract_git_tag(repo_root: Path, tag: str, dest: Path) -> Path:
    """Extract a clean read-only snapshot of an official git tag into dest."""
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "archive", "--format=tar", tag],
        check=True,
        capture_output=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
        tf.extractall(dest, filter="data")
    return dest


def _run_subprocess_json(python_exe: str, src_dir: Path, snippet: str, env_extra: dict[str, str] | None = None) -> Any:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(src_dir)
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [python_exe, "-c", snippet],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Subprocess failed ({proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# Suite 1: Static guidance & MCP tool-surface footprint (supports any repo tree)
# ---------------------------------------------------------------------------

_STATIC_SUBPROCESS_SNIPPET = r"""
import json, os
from pathlib import Path
from tempfile import TemporaryDirectory

unit = os.environ["RL_BENCH_UNIT"]
if unit == "tokens":
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
elif unit == "bytes":
    enc = None
else:
    raise ValueError(f"Unsupported RL_BENCH_UNIT: {unit}")

def cnt(text):
    return {"bytes": len(text.encode("utf-8")), "tokens": len(enc.encode_ordinary(text)) if enc is not None else None}

def cjson(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project

repo = Path(os.environ["RL_BENCH_REPO"])
tpl = repo / "src" / "research_ledger" / "data" / "templates"
out = {"files": {}, "generated_agents": {}, "tools": {}}

for key, rel in [
    ("skill_md", tpl / "SKILL.md"),
    ("plugin_agents_md", repo / "plugins" / "antigravity" / "research-ledger" / "rules" / "AGENTS.md"),
    ("tools_ref", tpl / "references" / "tools.md"),
    ("workflow_ref", tpl / "references" / "workflow.md"),
    ("examples_ref", tpl / "references" / "examples.md"),
]:
    if rel.is_file():
        out["files"][key] = cnt(rel.read_text(encoding="utf-8"))

with TemporaryDirectory() as td:
    base = Path(td)
    for prof in ("academic-research", "personal-dev"):
        for lang in ("zh", "en"):
            d = base / f"{prof}-{lang}"
            ledger = init_project(
                d,
                project_name="Benchmark Project",
                objective_summary="Measure static footprint",
                plan_summary="Single pass",
                profile_name=prof,
                authority_mode="git_main_authority",
                lang=lang,
            )
            out["generated_agents"][f"{prof}_{lang}"] = cnt((d / "AGENTS.md").read_text(encoding="utf-8"))
            if prof == "academic-research" and lang == "zh":
                srv_fixed = LedgerMCPServer(ledger, mode="core", default_role="agent")
                tools_fixed = srv_fixed.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]
                out["tools"]["fixed_academic_core"] = {"count": len(tools_fixed), **cnt(cjson(tools_fixed))}

    for mode_key, mode_name, with_rev in (
        ("multiproject_core", "core", False),
        ("multiproject_full_review", "full", True),
    ):
        srv = LedgerMCPServer(
            None,
            mode=mode_name,
            with_review=with_rev,
            default_role="agent",
            binding_mode="explicit",
            bindings_dir=base / f"bindings-{mode_key}",
        )
        tools = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})["result"]["tools"]
        out["tools"][mode_key] = {"count": len(tools), **cnt(cjson(tools))}

# Combined convenience sum (ZH academic AGENTS.md + SKILL.md)
a = out["generated_agents"]["academic-research_zh"]
s = out["files"]["skill_md"]
out["combined_zh_academic_plus_skill"] = {
    "bytes": a["bytes"] + s["bytes"],
    "tokens": (a["tokens"] + s["tokens"]) if (a["tokens"] is not None and s["tokens"] is not None) else None,
}
print(json.dumps(out, ensure_ascii=False))
"""


def measure_static_guidance(repo_dir: Path, *, unit: str) -> dict[str, Any]:
    return _run_subprocess_json(
        sys.executable,
        repo_dir / "src",
        _STATIC_SUBPROCESS_SNIPPET,
        env_extra={"RL_BENCH_REPO": str(repo_dir), "RL_BENCH_UNIT": unit},
    )


# ---------------------------------------------------------------------------
# Suite 2: Historical progress-view scaling on real SQLite + MCP dispatcher
# ---------------------------------------------------------------------------

def measure_progress_scaling(*, unit: str, scales: tuple[int, ...] = (10, 100, 1000, 10000)) -> dict[str, Any]:
    from research_ledger.mcp_server import LedgerMCPServer
    from research_ledger.project import init_project

    results: dict[str, Any] = {}
    for dist in ("homogeneous", "heterogeneous", "mixed_5pct_fail"):
        results[dist] = {}
        for n in scales:
            with tempfile.TemporaryDirectory(prefix=f"rl-bench-scale-{dist}-{n}-") as td:
                root = Path(td) / "archive"
                ledger = init_project(
                    root,
                    project_name="Scale Benchmark",
                    objective_summary="Measure status view scaling",
                    plan_summary="Synthetic batches",
                    profile_name="academic-research",
                    authority_mode="git_main_authority",
                    lang="zh",
                )
                now = "2026-12-28T00:00:00+00:00"
                rows = []
                for i in range(n):
                    bid = f"run-{i:05d}"
                    is_fail = (dist == "mixed_5pct_fail") and (i % 20 == 0)
                    exec_status = "failed_tech" if is_fail else "finished"
                    if dist == "heterogeneous":
                        summary = {"results": {"score": round(0.5 + (i % 1000) * 0.0004, 4), "run_idx": i}}
                    else:
                        summary = {"results": {"score": 0.85}}
                    rows.append(
                        (
                            bid,
                            "plan-scale",
                            exec_status,
                            "pending_verify",
                            "cfg-v1",
                            "ds-v1",
                            "proto-v1",
                            f"{i:064x}",
                            json.dumps(summary, separators=(",", ":")),
                            now,
                            now,
                        )
                    )
                with ledger._tx() as conn:
                    conn.executemany(
                        "INSERT INTO batches(batch_id, plan_id, execution_status, verification_status, "
                        "config_version, dataset_ref, protocol_ref, manifest_sha256, summary_json, "
                        "recorded_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        rows,
                    )

                srv = LedgerMCPServer(ledger, mode="core", default_role="agent")

                def _call(args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int | None]]:
                    resp = srv.handle_jsonrpc(
                        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_current_status", "arguments": args}}
                    )
                    res = resp["result"]
                    assert not res["isError"], res
                    data = res["structuredContent"]
                    return data, _count(_compact_json(data), unit=unit)

                _, full_c = _call({"view": "full"})
                _, brief_c = _call({"view": "brief"})
                _, win_c = _call({"view": "window"})

                entry: dict[str, Any] = {
                    "full": full_c,
                    "brief": brief_c,
                    "window_page1": win_c,
                }

                # Exhaustive failure paging trade-off check on mixed_5pct_fail
                if dist == "mixed_5pct_fail":
                    offset = 0
                    pages = 0
                    total_bytes = 0
                    total_tokens: int | None = 0 if unit == "tokens" else None
                    seen_ids: set[str] = set()
                    while True:
                        data, c = _call({"view": "window", "attention_only": True, "limit": 100, "offset": offset})
                        pages += 1
                        total_bytes += int(c["bytes"] or 0)
                        if total_tokens is not None and c["tokens"] is not None:
                            total_tokens += c["tokens"]
                        for bid in re.findall(r"`(run-\d{5})`", data.get("markdown_08", "")):
                            seen_ids.add(bid)
                        nxt = data.get("batch_page", {}).get("next_offset")
                        if nxt is None:
                            break
                        offset = int(nxt)
                    expected_fails = len(range(0, n, 20))
                    assert len(seen_ids) == expected_fails, (len(seen_ids), expected_fails)
                    entry["window_all_failures"] = {
                        "pages": pages,
                        "recovered_failures": len(seen_ids),
                        "bytes": total_bytes,
                        "tokens": total_tokens,
                    }

                results[dist][str(n)] = entry
    return results


# ---------------------------------------------------------------------------
# Suite 3: Evidence registration & verification scaling
# ---------------------------------------------------------------------------

def measure_evidence_scaling(*, unit: str, file_counts: tuple[int, ...] = (1, 5, 20, 100)) -> dict[str, Any]:
    from research_ledger.mcp_server import LedgerMCPServer
    from research_ledger.project import init_project, reconcile_workspace

    cases: list[tuple[str, int, int]] = [(f"new_{k}", 0, k) for k in file_counts] + [
        ("archive_100old_5new", 100, 5)
    ]
    out: dict[str, Any] = {}

    for label, old_k, new_k in cases:
        def _setup(td: Path) -> tuple[Any, Path, dict[str, str], dict[str, str]]:
            root = td / "archive"
            ledger = init_project(
                root,
                project_name="Evidence Benchmark",
                objective_summary="Measure evidence registration",
                plan_summary="Synthetic artifacts",
                profile_name="academic-research",
                authority_mode="git_main_authority",
                lang="zh",
            )
            expected_old: dict[str, str] = {}
            if old_k:
                old_dir = root / "evidence" / "runs" / "old-batch"
                old_dir.mkdir(parents=True, exist_ok=True)
                arts = []
                for i in range(old_k):
                    fn = f"old-{i:03d}.txt"
                    fp = old_dir / fn
                    fp.write_text(f"historical artifact {i}\n", encoding="utf-8")
                    eid = f"old-ev-{i:03d}"
                    expected_old[eid] = _file_sha256(fp)
                    arts.append({"path": fn, "evidence_id": eid, "visibility": "public"})
                (old_dir / "run_manifest.json").write_text(
                    json.dumps(
                        {
                            "batch_id": "old-batch",
                            "plan_id": "plan-ev",
                            "execution_status": "finished",
                            "verification_status": "pending_verify",
                            "config_version": "v0",
                            "summary": {},
                            "artifacts": arts,
                        }
                    ),
                    encoding="utf-8",
                )
                reconcile_workspace(ledger, capture_env=False)

            new_dir = root / "evidence" / "runs" / "new-batch"
            new_dir.mkdir(parents=True, exist_ok=True)
            new_arts = []
            expected_new: dict[str, str] = {}
            for i in range(new_k):
                fn = f"out-{i:03d}.txt"
                fp = new_dir / fn
                fp.write_text(f"new artifact payload {i}\n", encoding="utf-8")
                eid = f"new-ev-{i:03d}"
                expected_new[eid] = _file_sha256(fp)
                new_arts.append({"path": fn, "evidence_id": eid, "visibility": "public"})
            (new_dir / "run_manifest.json").write_text(
                json.dumps(
                    {
                        "batch_id": "new-batch",
                        "plan_id": "plan-ev",
                        "execution_status": "finished",
                        "verification_status": "pending_verify",
                        "config_version": "v1",
                        "summary": {},
                        "artifacts": new_arts,
                    }
                ),
                encoding="utf-8",
            )
            expected_all = {**expected_old, **expected_new}
            return ledger, root, expected_all, expected_new

        # 1) Legacy full: reconcile (full receipt) + list_evidence(view="full")
        with tempfile.TemporaryDirectory() as td:
            ledger, _, expected_all, expected_new = _setup(Path(td))
            rec = reconcile_workspace(ledger, capture_env=False, summary=False)
            rec_hashes = {e["evidence_id"]: e["sha256"] for e in rec.get("uploaded_evidence", [])}
            assert rec_hashes == expected_new, (len(rec_hashes), len(expected_new))
            srv = LedgerMCPServer(ledger, mode="core", default_role="agent")
            ev_full = srv.handle_jsonrpc(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_evidence", "arguments": {"view": "full"}}}
            )["result"]["structuredContent"]
            full_hashes = {
                item["evidence_id"]: item["sha256"]
                for item in ev_full.get("items", ev_full.get("evidence", []))
            }
            assert full_hashes == expected_all, (len(full_hashes), len(expected_all))
            c_rec = _count(_compact_json(rec), unit=unit)
            c_ev = _count(_compact_json(ev_full), unit=unit)
            legacy_full = {
                "calls": 2,
                "hashes_verified": len(full_hashes),
                "receipt": c_rec,
                "list_evidence": c_ev,
                "total_bytes": (c_rec["bytes"] or 0) + (c_ev["bytes"] or 0),
                "total_tokens": (c_rec["tokens"] + c_ev["tokens"]) if (c_rec["tokens"] is not None and c_ev["tokens"] is not None) else None,
            }

        # 2) Paged summary: reconcile --summary + list_evidence(view="summary", limit=100)
        with tempfile.TemporaryDirectory() as td:
            ledger, _, expected_all, _ = _setup(Path(td))
            rec = reconcile_workspace(ledger, capture_env=False, summary=True)
            srv = LedgerMCPServer(ledger, mode="core", default_role="agent")
            c_rec = _count(_compact_json(rec), unit=unit)
            list_bytes = 0
            list_tokens: int | None = 0 if unit == "tokens" else None
            list_calls = 0
            offset = 0
            verified_ids: dict[str, str] = {}
            while True:
                page = srv.handle_jsonrpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "list_evidence", "arguments": {"view": "summary", "limit": 100, "offset": offset}},
                    }
                )["result"]["structuredContent"]
                list_calls += 1
                pc = _count(_compact_json(page), unit=unit)
                list_bytes += int(pc["bytes"] or 0)
                if list_tokens is not None and pc["tokens"] is not None:
                    list_tokens += pc["tokens"]
                for item in page.get("items", []):
                    verified_ids[item["evidence_id"]] = item["sha256"]
                nxt = (page.get("page") or {}).get("next_offset")
                if nxt is None:
                    break
                offset = int(nxt)
            assert verified_ids == expected_all, (len(verified_ids), len(expected_all))
            paged_summary_100 = {
                "calls": 1 + list_calls,
                "hashes_verified": len(verified_ids),
                "receipt": c_rec,
                "list_evidence_pages": list_calls,
                "total_bytes": int(c_rec["bytes"] or 0) + list_bytes,
                "total_tokens": (c_rec["tokens"] + list_tokens) if (c_rec["tokens"] is not None and list_tokens is not None) else None,
            }

        # 3) Targeted local readback: reconcile --readback new-batch (1 call)
        with tempfile.TemporaryDirectory() as td:
            ledger, _, _, expected_new = _setup(Path(td))
            rb = reconcile_workspace(ledger, capture_env=False, readback=["new-batch"])
            rb_hashes = {e["evidence_id"]: e["sha256"] for e in rb["readback"][0]["evidence"]}
            assert rb_hashes == expected_new, (len(rb_hashes), len(expected_new))
            c_rb = _count(_compact_json(rb), unit=unit)
            readback_only = {
                "calls": 1,
                "hashes_verified": len(rb_hashes),
                "total_bytes": c_rb["bytes"],
                "total_tokens": c_rb["tokens"],
            }
            # Also measure adding a brief global status refresh
            srv = LedgerMCPServer(ledger, mode="core", default_role="agent")
            st = srv.handle_jsonrpc(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_current_status", "arguments": {"view": "brief"}}}
            )["result"]["structuredContent"]
            c_st = _count(_compact_json(st), unit=unit)
            readback_plus_status = {
                "calls": 2,
                "hashes_verified": len(rb_hashes),
                "total_bytes": int(c_rb["bytes"] or 0) + int(c_st["bytes"] or 0),
                "total_tokens": (c_rb["tokens"] + c_st["tokens"]) if (c_rb["tokens"] is not None and c_st["tokens"] is not None) else None,
            }

        out[label] = {
            "old_files": old_k,
            "new_files": new_k,
            "legacy_full": legacy_full,
            "paged_summary_limit100": paged_summary_100,
            "targeted_readback": readback_only,
            "targeted_readback_plus_brief": readback_plus_status,
        }
    return out


# ---------------------------------------------------------------------------
# Suite 4: End-to-end 9-scenario local CLI workflow comparison
# ---------------------------------------------------------------------------

_E2E_SUBPROCESS_SNIPPET = r"""
import hashlib, io, json, os, sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

unit = os.environ["RL_BENCH_UNIT"]
if unit == "tokens":
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
elif unit == "bytes":
    enc = None
else:
    raise ValueError(f"Unsupported RL_BENCH_UNIT: {unit}")

def cnt_tok(text):
    return len(enc.encode_ordinary(text)) if enc is not None else len(text.encode("utf-8"))

def cjson(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

from research_ledger import cli
from research_ledger.project import init_project, reconcile_workspace

repo = Path(os.environ["RL_BENCH_REPO"])
mode = os.environ["RL_BENCH_MODE"]  # "A" (v0.7.0), "L" (v0.8.0 legacy), "D" (v0.8.0 opt), "E" (v0.8.0 opt+refresh)
tpl = repo / "src" / "research_ledger" / "data" / "templates"
skill_text = (tpl / "SKILL.md").read_text(encoding="utf-8")
tools_text = (tpl / "references" / "tools.md").read_text(encoding="utf-8")

SCENARIOS = [
    ("small",   0,   0,   1, "uniform", False, False, False),
    ("usual",  10,   5,   5, "uniform", False, False, False),
    ("repeat",100,   0,   5, "uniform", False, False, False),
    ("unique",100,   0,   5, "unique",  False, False, False),
    ("alerts",100,   0,   5, "alerts",  True,  False, False),
    ("archive",10, 105,   5, "uniform", False, False, False),
    ("many",    0,   0, 101, "uniform", False, False, False),
    ("audit", 100,   5,   5, "unique",  False, True,  False),
    ("retry",  10,   5,   5, "uniform", False, False, True),
]

def call_cli(root, argv, req_acc, resp_acc):
    # Normalize root path in request counting so temp dir names do not skew token counts
    norm_argv = [a.replace(str(root), "<ROOT>") for a in argv]
    req_parts = list(norm_argv)
    if "--input" in argv:
        idx = argv.index("--input")
        req_parts.append(Path(argv[idx + 1]).read_text(encoding="utf-8"))
    req_acc.append(cnt_tok(" ".join(req_parts)))

    buf = io.StringIO()
    old_argv = sys.argv
    try:
        sys.argv = ["lab", *argv]
        with redirect_stdout(buf):
            rc = cli.main(argv)
    finally:
        sys.argv = old_argv
    assert rc == 0, (argv, rc, buf.getvalue())
    raw = buf.getvalue().strip()
    try:
        parsed = json.loads(raw)
        resp_acc.append(cnt_tok(cjson(parsed)))
        return parsed
    except Exception:
        resp_acc.append(cnt_tok(raw))
        return raw

def setup_scenario(root, old_b, old_f, kind):
    ledger = init_project(
        root,
        project_name="E2E Benchmark Study",
        objective_summary="Compare local workflow overhead",
        plan_summary="Synthetic e2e",
        profile_name="academic-research",
        authority_mode="git_main_authority",
        lang="zh",
    )
    if old_b:
        for i in range(old_b):
            bid = f"hist-{i:04d}"
            is_fail = (kind == "alerts" and i in (5, 25, 45, 65, 85))
            summary = {"results": {"score": round(0.6 + i * 0.001, 4)}} if kind in ("unique", "alerts") else {"results": {"score": 0.8}}
            ledger.record_batch(
                batch_id=bid,
                plan_id="plan-hist",
                execution_status="failed_tech" if is_fail else "finished",
                verification_status="pending_verify",
                manifest_sha256=f"{i+1:064x}",
                config_version="hist-v1",
                summary=summary,
            )
    if old_f:
        od = root / "evidence" / "runs" / "hist-files"
        od.mkdir(parents=True, exist_ok=True)
        arts = []
        for i in range(old_f):
            fn = f"h-{i:03d}.txt"
            (od / fn).write_text(f"hist file {i}\n", encoding="utf-8")
            arts.append({"path": fn, "evidence_id": f"hev-{i:03d}", "visibility": "public"})
        (od / "run_manifest.json").write_text(json.dumps({
            "batch_id": "hist-files",
            "plan_id": "plan-hist",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "hist-f",
            "summary": {},
            "artifacts": arts,
        }), encoding="utf-8")
        reconcile_workspace(ledger, capture_env=False)
    return ledger

out = {}
for name, old_b, old_f, new_f, kind, need_alerts, need_audit, has_retry in SCENARIOS:
    with TemporaryDirectory(prefix=f"rl-e2e-{mode}-{name}-") as td:
        td_path = Path(td)
        root = td_path / "archive"
        ledger = setup_scenario(root, old_b, old_f, kind)
        agents_text = (root / "AGENTS.md").read_text(encoding="utf-8")
        # Fixed guidance load: 2 handoff sessions x (AGENTS.md + SKILL.md) + 1 x tools.md
        doc_tokens = 2 * (cnt_tok(agents_text) + cnt_tok(skill_text)) + cnt_tok(tools_text)

        req_t, resp_t = [], []
        tmp_in = td_path / "in.json"

        def run_tool(tool, payload=None, uuid=None):
            base = ["--root", str(root)]
            if uuid:
                base += ["--expect-project", uuid]
            base += ["call", tool]
            if payload is not None:
                tmp_in.write_text(cjson(payload), encoding="utf-8")
                base += ["--input", str(tmp_in)]
            return call_cli(root, base, req_t, resp_t)

        # --- Session 1: Handoff read + plan draft ---
        st_id = call_cli(root, ["--root", str(root), "status"], req_t, resp_t)
        uuid = st_id["project_uuid"]

        if mode in ("A", "L"):
            view = "full" if need_audit else "brief"
            run_tool("get_current_status", {"view": view}, uuid)
        else:
            if need_audit:
                run_tool("get_current_status", {"view": "full"}, uuid)
            elif kind in ("unique", "alerts"):
                run_tool("get_current_status", {"view": "window"}, uuid)
                if need_alerts:
                    run_tool("get_current_status", {"view": "window", "attention_only": True, "limit": 100}, uuid)
            else:
                run_tool("get_current_status", {"view": "brief"}, uuid)

        run_tool("get_plan", {"plan_id": "plan-new"}, uuid)
        run_tool("draft_plan", {
            "plan_id": "plan-new",
            "title": "New exploratory trial",
            "is_exploratory": True,
            "dataset_ref": "ds-v1",
            "protocol_ref": "proto-v1",
        }, uuid)
        run_tool("get_plan", {"plan_id": "plan-new"}, uuid)

        expected_new_hashes = {}

        # Optional retry failed run first
        if has_retry:
            fd = root / "evidence" / "runs" / "run-fail-1"
            fd.mkdir(parents=True, exist_ok=True)
            err_fp = fd / "err.log"
            err_fp.write_text("parse error on line 2\n", encoding="utf-8")
            expected_new_hashes["err-log-1"] = sha256_file(err_fp)
            (fd / "run_manifest.json").write_text(json.dumps({
                "batch_id": "run-fail-1",
                "plan_id": "plan-new",
                "execution_status": "failed_tech",
                "verification_status": "pending_verify",
                "config_version": "try-0",
                "summary": {},
                "artifacts": [{"path": "err.log", "evidence_id": "err-log-1", "visibility": "public"}],
            }), encoding="utf-8")

        # Main run outputs
        rd = root / "evidence" / "runs" / "run-main-1"
        rd.mkdir(parents=True, exist_ok=True)
        counts_fp = rd / "counts.json"
        counts_fp.write_text('{"matched": 4, "total": 6}\n', encoding="utf-8")
        expected_new_hashes["counts-main"] = sha256_file(counts_fp)
        arts = [{"path": "counts.json", "evidence_id": "counts-main", "visibility": "public"}]
        for i in range(1, new_f):
            fn = f"extra-{i:03d}.txt"
            efp = rd / fn
            efp.write_text(f"extra payload {i}\n", encoding="utf-8")
            eid = f"extra-ev-{i:03d}"
            expected_new_hashes[eid] = sha256_file(efp)
            arts.append({"path": fn, "evidence_id": eid, "visibility": "public"})
        (rd / "run_manifest.json").write_text(json.dumps({
            "batch_id": "run-main-1",
            "plan_id": "plan-new",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "try-1",
            "dataset_ref": "ds-v1",
            "protocol_ref": "proto-v1",
            "summary": {"results": {"matched": 4}},
            "artifacts": arts,
        }), encoding="utf-8")

        # Reconcile + evidence verification
        if mode in ("A", "L"):
            call_cli(root, ["--root", str(root), "--expect-project", uuid, "reconcile"], req_t, resp_t)
            run_tool("get_current_status", {"view": "full" if need_audit else "brief"}, uuid)
            ev_res = run_tool("list_evidence", {}, uuid)
            ev_items = ev_res.get("items", ev_res.get("evidence", []))
            ev_map = {e["evidence_id"]: e["sha256"] for e in ev_items}
        else:
            rb_args = ["--root", str(root), "--expect-project", uuid, "reconcile", "--readback", "run-main-1"]
            if has_retry:
                rb_args += ["--readback", "run-fail-1"]
            rb = call_cli(root, rb_args, req_t, resp_t)
            ev_map = {}
            for row in rb["readback"]:
                for e in row["evidence"]:
                    ev_map[e["evidence_id"]] = e["sha256"]
            if mode == "E":
                ref_view = "full" if need_audit else ("window" if kind in ("unique", "alerts") else "brief")
                run_tool("get_current_status", {"view": ref_view}, uuid)

        # Record claim, check review_experiments, save handoff discussion
        clm = run_tool("record_claim", {
            "pool_id": "ds-v1",
            "comparison_id": "norm-match",
            "metric_name": "matched",
            "evidence_version": "ev://counts-main",
            "batch_id": "run-main-1",
            "value_text": "4/6",
            "numeric_value": 4,
        }, uuid)
        run_tool("review_experiments", {"plan_id": "plan-new"}, uuid)
        run_tool("save_discussion", {
            "topic_key": "handoff-run-main-1",
            "title": "Session 1 handoff",
            "summary": "run-main-1 matched 4/6; claim remains unapproved pending verification.",
        }, uuid)

        # --- Session 2: Fresh handoff verification ---
        st2 = call_cli(root, ["--root", str(root), "status"], req_t, resp_t)
        assert st2["project_uuid"] == uuid
        if mode in ("A", "L"):
            run_tool("get_current_status", {"view": "full" if need_audit else "brief"}, uuid)
        else:
            if need_audit:
                run_tool("get_current_status", {"view": "full"}, uuid)
            elif kind in ("unique", "alerts"):
                run_tool("get_current_status", {"view": "window"}, uuid)
                if need_alerts:
                    run_tool("get_current_status", {"view": "window", "attention_only": True, "limit": 100}, uuid)
            else:
                run_tool("get_current_status", {"view": "brief"}, uuid)

        exp2 = run_tool("review_experiments", {"plan_id": "plan-new"}, uuid)
        slc = run_tool("read_evidence_slice", {"evidence_ref": "ev://counts-main", "offset": 0, "limit": 4096}, uuid)

        # Deterministic per-file SHA-256 verification and equivalence fingerprint across paths
        actual_new_hashes = {eid: ev_map.get(eid) for eid in expected_new_hashes}
        assert actual_new_hashes == expected_new_hashes, (
            name,
            mode,
            {k: (actual_new_hashes[k], expected_new_hashes[k]) for k in expected_new_hashes if actual_new_hashes[k] != expected_new_hashes[k]},
        )
        verified_hashes_digest = hashlib.sha256(
            cjson(sorted(actual_new_hashes.items())).encode("utf-8")
        ).hexdigest()

        final_state = ledger.fetch_all_state()
        b_main = next(b for b in final_state["batches"] if b["batch_id"] == "run-main-1")
        c_main = next(c for c in final_state["claims"] if c["batch_id"] == "run-main-1")
        slc_text = str(slc.get("content") or slc.get("text") or slc.get("slice") or json.dumps(slc))
        fingerprint = {
            "batch_exec": b_main["execution_status"],
            "batch_verify": b_main["verification_status"],
            "claim_status": c_main["status"],
            "claim_value": c_main["numeric_value"],
            "verified_new_file_count": len(actual_new_hashes),
            "verified_new_hashes_sha256": verified_hashes_digest,
            "slice_has_4": '"matched": 4' in slc_text,
            "retry_recorded": any(b["batch_id"] == "run-fail-1" and b["execution_status"] == "failed_tech" for b in final_state["batches"]) if has_retry else True,
            "discussions_count": len(final_state["discussions"]),
        }
        assert fingerprint["claim_status"] == "unapproved"
        assert fingerprint["slice_has_4"] and fingerprint["retry_recorded"]

        out[name] = {
            "calls": len(req_t),
            "doc_tokens": doc_tokens,
            "request_tokens": sum(req_t),
            "response_tokens": sum(resp_t),
            "total_tokens": doc_tokens + sum(req_t) + sum(resp_t),
            "fingerprint": fingerprint,
        }

print(json.dumps(out, ensure_ascii=False))
"""


def measure_e2e_workflows(repo_target: Path, *, unit: str, repo_070: Path | None = None, target_label: str = "v080") -> dict[str, Any]:
    modes: list[tuple[str, Path]] = []
    if repo_070 is not None:
        modes.append(("A_v070", repo_070))
    modes.extend(
        [
            (f"L_{target_label}_legacy", repo_target),
            (f"D_{target_label}_opt", repo_target),
            (f"E_{target_label}_opt_refresh", repo_target),
        ]
    )

    raw: dict[str, dict[str, Any]] = {}
    for key, rdir in modes:
        short_mode = key.split("_", 1)[0]
        raw[key] = _run_subprocess_json(
            sys.executable,
            rdir / "src",
            _E2E_SUBPROCESS_SNIPPET,
            env_extra={"RL_BENCH_REPO": str(rdir), "RL_BENCH_MODE": short_mode, "RL_BENCH_UNIT": unit},
        )

    # Assert 9/9 fingerprint equivalence across all tested paths
    scenarios = list(next(iter(raw.values())).keys())
    matches: dict[str, bool] = {}
    for sc in scenarios:
        fps = [raw[k][sc]["fingerprint"] for k in raw]
        matches[sc] = all(fp == fps[0] for fp in fps[1:])
        assert matches[sc], f"Fingerprint mismatch in {sc}: {fps}"

    summary: dict[str, Any] = {"scenarios": {}, "equivalence_passed": sum(matches.values()), "equivalence_total": len(matches)}
    l_key = f"L_{target_label}_legacy"
    d_key = f"D_{target_label}_opt"
    e_key = f"E_{target_label}_opt_refresh"
    baseline_key = "A_v070" if "A_v070" in raw else l_key

    d_pcts, e_pcts, l_pcts = [], [], []
    totals = {k: sum(raw[k][sc]["total_tokens"] for sc in scenarios) for k in raw}
    calls = {k: sum(raw[k][sc]["calls"] for sc in scenarios) for k in raw}

    for sc in scenarios:
        base_t = raw[baseline_key][sc]["total_tokens"]
        row: dict[str, Any] = {"match": matches[sc]}
        for k in raw:
            t = raw[k][sc]["total_tokens"]
            pct = round((base_t - t) / base_t * 100.0, 2)
            row[k] = {
                "total": t,
                "calls": raw[k][sc]["calls"],
                "doc": raw[k][sc]["doc_tokens"],
                "req": raw[k][sc]["request_tokens"],
                "resp": raw[k][sc]["response_tokens"],
                "pct_vs_baseline": pct,
            }
        d_pcts.append(row[d_key]["pct_vs_baseline"])
        e_pcts.append(row[e_key]["pct_vs_baseline"])
        l_pcts.append(row[l_key]["pct_vs_baseline"])
        summary["scenarios"][sc] = row

    summary["baseline_key"] = baseline_key
    summary["totals"] = totals
    summary["total_calls"] = calls
    summary["aggregates"] = {
        "D_median_pct": round(statistics.median(d_pcts), 2),
        "D_total_pct": round((totals[baseline_key] - totals[d_key]) / totals[baseline_key] * 100.0, 2),
        "D_calls_pct": round((calls[baseline_key] - calls[d_key]) / calls[baseline_key] * 100.0, 2),
        "E_median_pct": round(statistics.median(e_pcts), 2),
        "E_total_pct": round((totals[baseline_key] - totals[e_key]) / totals[baseline_key] * 100.0, 2),
        "E_calls_pct": round((calls[baseline_key] - calls[e_key]) / calls[baseline_key] * 100.0, 2),
        "L_median_pct": round(statistics.median(l_pcts), 2),
        "L_total_pct": round((totals[baseline_key] - totals[l_key]) / totals[baseline_key] * 100.0, 2),
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible offline benchmarks for Research Ledger 0.8.0.")
    parser.add_argument(
        "--compare-tags",
        action="store_true",
        help="Extract official git tags v0.6.1, v0.7.0, and v0.8.0 into isolated temporary directories for cross-version comparison.",
    )
    parser.add_argument(
        "--bytes-only",
        action="store_true",
        help="Force UTF-8 byte counting across parent and all subprocesses even if tiktoken is installed.",
    )
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output file path.")
    args = parser.parse_args()

    unit = "bytes" if (args.bytes_only or _ENC is None) else "tokens"

    report: dict[str, Any] = {
        "environment": {
            "os": platform.system(),
            "python": platform.python_version(),
            "tiktoken": _TIKTOKEN_VERSION if unit == "tokens" else None,
            "encoding": "o200k_base" if unit == "tokens" else "utf8_bytes_only",
            "metric_unit": "o200k_base_tokens" if unit == "tokens" else "utf8_bytes",
            "source_mode": "official_git_tags" if args.compare_tags else "current_checkout",
        },
        "static_guidance": {},
    }

    with tempfile.TemporaryDirectory(prefix="rl-bench-tags-") as tag_td:
        tag_root = Path(tag_td)
        v070_dir: Path | None = None

        if args.compare_tags:
            v061_dir = _extract_git_tag(REPO_ROOT, "v0.6.1", tag_root / "v0.6.1")
            v070_dir = _extract_git_tag(REPO_ROOT, "v0.7.0", tag_root / "v0.7.0")
            v080_dir = _extract_git_tag(REPO_ROOT, "v0.8.0", tag_root / "v0.8.0")
            # Ensure Suites 2 & 3 also load directly from the extracted official v0.8.0 tag
            sys.path.insert(0, str(v080_dir / "src"))
            report["static_guidance"]["v0.6.1"] = measure_static_guidance(v061_dir, unit=unit)
            report["static_guidance"]["v0.7.0"] = measure_static_guidance(v070_dir, unit=unit)
            report["static_guidance"]["v0.8.0"] = measure_static_guidance(v080_dir, unit=unit)
            target_repo = v080_dir
            target_label = "v080"
        else:
            report["static_guidance"]["current_checkout"] = measure_static_guidance(REPO_ROOT, unit=unit)
            target_repo = REPO_ROOT
            target_label = "current"

        report["progress_scaling"] = measure_progress_scaling(unit=unit)
        report["evidence_scaling"] = measure_evidence_scaling(unit=unit)
        report["e2e_workflows"] = measure_e2e_workflows(
            target_repo, unit=unit, repo_070=v070_dir, target_label=target_label
        )

    # Sanity assertion: byte mode must never contain non-null token counts
    if unit == "bytes":
        for ver_block in report["static_guidance"].values():
            for grp in ("files", "generated_agents", "tools"):
                for item in ver_block.get(grp, {}).values():
                    assert item.get("tokens") is None, f"Mixed-unit leak detected: {item}"

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
