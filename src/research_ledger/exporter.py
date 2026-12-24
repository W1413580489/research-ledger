"""Scoped, visibility-filtered, atomically published review package exporter with ev:// resolution."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Iterable

from .db import ResearchLedger
from .errors import ConflictBlockedError, EvidenceSecurityError, LedgerError
from .hashing import ensure_within_root, file_sha256, find_absolute_paths
from .project import sync_append_only_projections
from .render import render_readme

_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
_EV_URI_RE = re.compile(r"ev://([A-Za-z0-9._@-]+(?::[0-9a-f]{8,64})?)")
_SAFE_DIR_RE = re.compile(r"[^A-Za-z0-9._@-]")

_VERIFY_PY_SOURCE = """# Static integrity verifier for Research Ledger review packs. Never executes analysis code.
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath

if not sys.flags.isolated:
    raise SystemExit("Run as: python3 -I verify.py (isolated mode required)")

root = Path(__file__).resolve().parent
manifest_path = root / "REVIEW_PACK_MANIFEST.json"
if not manifest_path.is_file() or manifest_path.is_symlink():
    raise SystemExit("Missing or unsafe REVIEW_PACK_MANIFEST.json")

manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
expected = manifest.get("files")
if not isinstance(expected, dict) or not expected:
    raise SystemExit("Invalid REVIEW_PACK_MANIFEST.json: missing files mapping")

for name, digest in expected.items():
    rel = PurePosixPath(str(name))
    if (
        not isinstance(name, str)
        or not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
        or rel.is_absolute()
        or ".." in rel.parts
        or "\\\\" in name
    ):
        raise SystemExit(f"Invalid manifest entry: {name!r}")

actual = {
    p.relative_to(root).as_posix()
    for p in root.rglob("*")
    if p.is_file() or p.is_symlink()
}
allowed_set = set(expected.keys()) | {"REVIEW_PACK_MANIFEST.json"}
if actual != allowed_set:
    missing = sorted(allowed_set - actual)
    extra = sorted(actual - allowed_set)
    raise SystemExit(f"File inventory mismatch (missing={missing[:5]}, extra={extra[:5]})")

for name, digest in sorted(expected.items()):
    target = root / name
    if target.is_symlink() or root not in target.resolve().parents:
        raise SystemExit(f"Unsafe file path: {name}")
    h = hashlib.sha256()
    with target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    if h.hexdigest() != digest:
        raise SystemExit(f"Checksum mismatch: {name}")

print(f"Verified {len(expected)} file hashes. Integrity only: not reproduced or scientifically validated.")
"""


def _build_missing_information_md(
    *,
    state: dict[str, Any],
    evidence_manifest: list[dict[str, Any]],
    in_scope_batch_ids: set[str],
    in_scope_conflicts: list[dict[str, Any]],
    is_scoped: bool,
) -> str:
    lines: list[str] = [
        "# Missing and Unverified Information / 已知缺口与待核验清单",
        "",
        "> 本清单由 `research-ledger` 确定性生成，如实列出导出范围内的未复核原件、待校验批次、口径偏离与未闭环异常。",
        "> 哈希校验仅证明文件字节完整，不代表结果已被独立复现或具备科学有效性。",
        "",
    ]
    gaps = 0

    local_only = [e for e in evidence_manifest if not e.get("verified")]
    lines.append("## 1. 仅收录摘要的大体积/源机本地证据（未在包内复核原件字节）")
    if local_only:
        for e in local_only:
            gaps += 1
            lines.append(
                f"- `{e['evidence_id']}` (`{e['uri']}`): `local_only`, sha256=`{str(e['sha256'])[:12]}`, "
                f"source_host=`{e.get('source_host', 'unknown')}`"
            )
    else:
        lines.append("- （无）")
    lines.append("")

    batches = [
        b for b in state["batches"]
        if (not is_scoped) or (b["batch_id"] in in_scope_batch_ids)
    ]
    unverified_batches = [b for b in batches if b["verification_status"] != "verified"]
    lines.append("## 2. 尚未校验通过的实验批次")
    if unverified_batches:
        for b in unverified_batches:
            gaps += 1
            lines.append(
                f"- `{b['batch_id']}` (plan=`{b['plan_id']}`): execution=`{b['execution_status']}`, "
                f"verification=`{b['verification_status']}`"
            )
    else:
        lines.append("- （无）")
    lines.append("")

    drifted_batches: list[tuple[str, list[str]]] = []
    for b in batches:
        b_sum = json.loads(b.get("summary_json") or "{}")
        flags = b_sum.get("drift_flags") if isinstance(b_sum, dict) else None
        if isinstance(flags, list) and flags:
            drifted_batches.append((b["batch_id"], [str(x) for x in flags]))
    lines.append("## 3. 存在口径/版本偏离标记的批次")
    if drifted_batches:
        for bid, flags in drifted_batches:
            gaps += 1
            lines.append(f"- `{bid}`: {', '.join(flags)}")
    else:
        lines.append("- （无）")
    lines.append("")

    open_failures = [
        f for f in state["failures"]
        if f["attribution_status"] == "uninvestigated"
        and ((not is_scoped) or (f.get("batch_id") in in_scope_batch_ids))
    ]
    lines.append("## 4. 尚未归因的失败或未达门槛记录")
    if open_failures:
        for f in open_failures:
            gaps += 1
            lines.append(
                f"- `{f['failure_id']}` (batch=`{f.get('batch_id') or '-'}`): "
                f"kind=`{f['failure_kind']}`, status=`{f['attribution_status']}` — {f['summary']}"
            )
    else:
        lines.append("- （无）")
    lines.append("")

    lines.append("## 5. 范围内未决冲突")
    if in_scope_conflicts:
        for c in in_scope_conflicts:
            gaps += 1
            lines.append(f"- `{c['conflict_id']}` (scope=`{c['scope_key']}`, target=`{c['target_id']}`)")
    else:
        lines.append("- （无）")
    lines.append("")

    if gaps == 0:
        lines.append("当前导出范围内未检测到上述结构化缺口（仍须人工核验科学假设与方法细节）。")
    return "\n".join(lines) + "\n"


def _build_ro_crate_metadata(
    *,
    project_name: str,
    ledger_seq: int,
    export_mode: str,
    file_entries: list[tuple[str, int, str]],
) -> dict[str, Any]:
    """Build a lightweight, zero-dependency RO-Crate 1.1 JSON-LD descriptor."""
    has_part = [{"@id": rel} for rel, _, _ in file_entries] + [{"@id": "REVIEW_PACK_MANIFEST.json"}]
    graph: list[dict[str, Any]] = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": project_name or "Research Ledger Review Pack",
            "description": (
                f"Research Ledger review package (seq={ledger_seq}, mode={export_mode}). "
                "See REVIEW_PACK_MANIFEST.json and missing-information.md. "
                "Checksums prove byte integrity only, not scientific validation or reproduction."
            ),
            "hasPart": has_part,
        },
    ]
    for rel, size_bytes, sha in file_entries:
        graph.append(
            {
                "@id": rel,
                "@type": "File",
                "name": rel,
                "contentSize": str(size_bytes),
                "sha256": sha,
            }
        )
    graph.append(
        {
            "@id": "REVIEW_PACK_MANIFEST.json",
            "@type": "File",
            "name": "REVIEW_PACK_MANIFEST.json",
            "description": "Integrity inventory covering all files in this package, including ro-crate-metadata.json and verify.py.",
        }
    )
    return {
        "@context": [
            "https://w3id.org/ro/crate/1.1/context",
            {"sha256": "urn:research-ledger:sha256"},
        ],
        "@graph": graph,
    }


def _parse_ev_uri(uri_or_ref: str) -> tuple[str, str | None]:
    raw = uri_or_ref.strip()
    if raw.startswith("ev://"):
        raw = raw[len("ev://") :]
    if "@sha256:" in raw:
        ev_id, sha_prefix = raw.split("@sha256:", 1)
        return ev_id, sha_prefix
    return raw, None


def _conflict_in_scope(
    conflict: dict[str, Any],
    *,
    scope_pools: set[str] | None,
    scope_batches: set[str] | None,
    claims_by_id: dict[str, dict[str, Any]],
) -> bool:
    if scope_pools is None and scope_batches is None:
        return True
    target_id = str(conflict["target_id"])
    scope_key = str(conflict["scope_key"])
    if conflict["target_type"] == "claim" and target_id in claims_by_id:
        clm = claims_by_id[target_id]
        if scope_pools is not None and clm["pool_id"] in scope_pools:
            return True
        if scope_batches is not None and clm["batch_id"] in scope_batches:
            return True
        return False
    # Fallback substring check on scope_key
    if scope_pools and any(p in scope_key for p in scope_pools):
        return True
    if scope_batches and any(b in scope_key for b in scope_batches):
        return True
    return False


def _claim_in_scope(
    claim: dict[str, Any],
    *,
    scope_pools: set[str] | None,
    scope_batches: set[str] | None,
) -> bool:
    if scope_pools is None and scope_batches is None:
        return True
    if scope_pools is not None and scope_batches is not None:
        return claim["pool_id"] in scope_pools and claim["batch_id"] in scope_batches
    if scope_pools is not None:
        return claim["pool_id"] in scope_pools
    return claim["batch_id"] in scope_batches  # type: ignore[operator]


def _extract_ev_refs_from_text(text: str) -> list[str]:
    return [f"ev://{m.group(1)}" for m in _EV_URI_RE.finditer(text)]


def _atomic_publish_dir(staging: Path, target: Path) -> None:
    """Atomically swap validated staging directory into target without losing previous target on failure."""
    backup: Path | None = None
    try:
        if target.exists():
            backup = target.parent / f".{target.name}.backup-{uuid.uuid4().hex[:8]}"
            target.rename(backup)
        staging.rename(target)
    except Exception:
        if backup is not None and backup.exists() and not target.exists():
            try:
                backup.rename(target)
            except OSError:
                pass
        raise
    else:
        if backup is not None and backup.exists():
            shutil.rmtree(backup, ignore_errors=True)


def export_review_pack(
    ledger: ResearchLedger,
    output_dir: Path,
    *,
    scope_pools: list[str] | None = None,
    scope_batches: list[str] | None = None,
    mode: str = "formal",
    allowed_visibilities: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Export a self-contained review package validated strictly against scope & visibility rules.

    - Unrelated out-of-scope open conflicts NEVER block exporting this package.
    - In-scope open conflicts block `mode='formal'` (raising ConflictBlockedError),
      while `mode='review_with_conflicts'` exports with explicit dispute banner.
    - Packages ONLY allowed-visibility, in-scope registered evidence from content-addressed storage
      (NEVER blindly copies `evidence/`, preventing holdout/blind leaks and missing hosted artifacts).
    - Resolves & validates every `ev://` link, verifies every packaged artifact SHA-256, and guarantees
      zero absolute paths and zero broken relative links.
    - Builds in an isolated staging directory and publishes atomically ONLY after all checks pass,
      preserving any pre-existing `output_dir` untouched if validation fails.
    """
    if mode not in ("formal", "review_with_conflicts"):
        raise LedgerError(f"不支持的导出模式：{mode}（仅支持 formal / review_with_conflicts）")

    vis_list = list(allowed_visibilities) if allowed_visibilities is not None else ["public"]
    if not vis_list:
        raise LedgerError("allowed_visibilities 不能为空")
    for v in vis_list:
        ledger.vocab.validate("evidence_visibility", v)
    allowed_vis_set = frozenset(vis_list)

    sync_append_only_projections(ledger)
    state = ledger.fetch_all_state()
    claims_by_id = {c["claim_id"]: c for c in state["claims"]}
    evidence_by_id = {e["evidence_id"]: e for e in state["evidence"]}
    pools_set = set(scope_pools) if scope_pools is not None else None
    batches_set = set(scope_batches) if scope_batches is not None else None
    is_scoped = pools_set is not None or batches_set is not None

    in_scope_conflicts = [
        c
        for c in state["conflicts"]
        if c["status"] == "open"
        and _conflict_in_scope(
            c,
            scope_pools=pools_set,
            scope_batches=batches_set,
            claims_by_id=claims_by_id,
        )
    ]

    if in_scope_conflicts and mode == "formal":
        raise ConflictBlockedError(
            f"引用范围内存在 {len(in_scope_conflicts)} 条待裁决冲突，禁止导出正式引用版审阅包"
            "（可改用 mode='review_with_conflicts' 导出带争议标注的复核包）",
            conflicts=in_scope_conflicts,
        )

    # Identify in-scope claims and batches
    in_scope_claims = [
        c for c in state["claims"] if _claim_in_scope(c, scope_pools=pools_set, scope_batches=batches_set)
    ]
    in_scope_batch_ids: set[str] = set(batches_set or set())
    in_scope_batch_ids.update(str(c["batch_id"]) for c in in_scope_claims)
    if not is_scoped:
        in_scope_batch_ids.update(str(b["batch_id"]) for b in state["batches"])
    in_scope_batches = [b for b in state["batches"] if b["batch_id"] in in_scope_batch_ids]

    out = Path(output_dir).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = out.parent / f".{out.name}.staging-{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=False)

    try:
        # 1. Copy core markdown docs (except README.md which is rendered with filtered evidence below) + AGENTS.md
        for doc in ledger.profile.documents:
            if doc.id == "README":
                continue
            src = ledger.root / doc.filename
            if src.exists():
                shutil.copy2(src, staging / doc.filename)

        agents_src = ledger.root / "AGENTS.md"
        if agents_src.exists():
            shutil.copy2(agents_src, staging / "AGENTS.md")

        # Copy appendices (excluding any file explicitly registered with disallowed visibility)
        disallowed_rel_paths = {
            e["rel_path"]
            for e in state["evidence"]
            if e.get("rel_path") and e["visibility"] not in allowed_vis_set
        }
        appendices_dir = ledger.root / "appendices"
        if appendices_dir.exists():
            for f in sorted(appendices_dir.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(ledger.root).as_posix()
                    if rel in disallowed_rel_paths:
                        continue
                    dst = staging / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)

        # 2. Collect all referenced ev:// URIs from in-scope claims, in-scope batches, and markdown links
        required_ev_refs: list[tuple[str, str]] = []  # (source_label, ev_uri)
        for clm in in_scope_claims:
            ev_ver = str(clm.get("evidence_version") or "")
            if ev_ver.startswith("ev://"):
                required_ev_refs.append((f"claim:{clm['claim_id']}", ev_ver))
        for b in in_scope_batches:
            for field in ("dataset_ref", "protocol_ref", "summary_json"):
                val = str(b.get(field) or "")
                for uri in _extract_ev_refs_from_text(val):
                    required_ev_refs.append((f"batch:{b['batch_id']}", uri))

        rel_md_links_to_evidence: set[str] = set()
        for md_file in sorted(staging.rglob("*.md")):
            rel_md = md_file.relative_to(staging).as_posix()
            text = md_file.read_text(encoding="utf-8")
            for m in _MD_LINK_RE.finditer(text):
                target = m.group(1).strip()
                if target.startswith("ev://"):
                    required_ev_refs.append((rel_md, target))
                elif not target.startswith(("http://", "https://", "mailto:", "#")):
                    target_clean = target.split("#", 1)[0]
                    if target_clean:
                        norm_rel = (Path(rel_md).parent / target_clean).as_posix().lstrip("./")
                        if norm_rel.startswith("evidence/"):
                            rel_md_links_to_evidence.add(norm_rel)

        # 3. Validate referenced ev:// URIs and build the allowed evidence manifest
        broken_links: list[dict[str, Any]] = []
        visibility_violations: list[dict[str, Any]] = []
        integrity_violations: list[dict[str, Any]] = []
        selected_ids: set[str] = set()

        for src_label, ev_uri in required_ev_refs:
            ev_id, sha_prefix = _parse_ev_uri(ev_uri)
            rec = evidence_by_id.get(ev_id)
            if rec is None:
                broken_links.append({"file": src_label, "link": ev_uri, "reason": "unregistered_evidence"})
                continue
            if sha_prefix and not str(rec["sha256"]).startswith(sha_prefix):
                integrity_violations.append(
                    {
                        "file": src_label,
                        "link": ev_uri,
                        "expected_sha_prefix": sha_prefix,
                        "actual_sha256": rec["sha256"],
                    }
                )
                continue
            if rec["visibility"] not in allowed_vis_set:
                visibility_violations.append(
                    {
                        "file": src_label,
                        "link": ev_uri,
                        "visibility": rec["visibility"],
                        "allowed_visibilities": sorted(allowed_vis_set),
                    }
                )
                continue
            selected_ids.add(ev_id)

        # Also include in-scope registered evidence matching allowed visibilities
        for rec in state["evidence"]:
            if rec["visibility"] not in allowed_vis_set:
                continue
            ev_id = rec["evidence_id"]
            if not is_scoped:
                selected_ids.add(ev_id)
                continue
            summary = json.loads(rec["summary_json"])
            rel_path = str(rec.get("rel_path") or "")
            if (
                (pools_set is not None and summary.get("pool_id") in pools_set)
                or (summary.get("batch_id") in in_scope_batch_ids)
                or any(rel_path.startswith(f"evidence/runs/{bid}/") for bid in in_scope_batch_ids)
                or (rel_path in rel_md_links_to_evidence)
            ):
                selected_ids.add(ev_id)

        # 4. Package selected allowed evidence from content-addressed store & verify SHA-256 item-by-item
        evidence_manifest: list[dict[str, Any]] = []
        packaged_ids: set[str] = set()
        for ev_id in sorted(selected_ids):
            rec = evidence_by_id[ev_id]
            summary = json.loads(rec["summary_json"])
            safe_id = _SAFE_DIR_RE.sub("_", ev_id)
            fname = Path(str(summary.get("filename") or f"{safe_id}.dat")).name

            if rec["availability"] == "hosted_available":
                store_rel = rec.get("store_rel_path")
                if not store_rel:
                    integrity_violations.append(
                        {"evidence_id": ev_id, "reason": "missing_store_rel_path"}
                    )
                    continue
                src_blob = ensure_within_root(ledger.store_dir, ledger.store_dir / store_rel)
                if not src_blob.exists():
                    integrity_violations.append(
                        {"evidence_id": ev_id, "sha256": rec["sha256"], "reason": "hosted_blob_missing"}
                    )
                    continue
                actual_sha = file_sha256(src_blob)
                if actual_sha != rec["sha256"]:
                    integrity_violations.append(
                        {
                            "evidence_id": ev_id,
                            "expected_sha256": rec["sha256"],
                            "actual_sha256": actual_sha,
                            "reason": "sha256_mismatch",
                        }
                    )
                    continue

                pack_rel = f"evidence/artifacts/{safe_id}/{fname}"
                dst_blob = ensure_within_root(staging, staging / pack_rel)
                dst_blob.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_blob, dst_blob)

                # If an exported doc links to this verified artifact via its workspace rel_path, place verified copy there too
                rel_path = rec.get("rel_path")
                if rel_path and rel_path in rel_md_links_to_evidence:
                    rel_dst = ensure_within_root(staging, staging / rel_path)
                    rel_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_blob, rel_dst)

                packaged_ids.add(ev_id)
                evidence_manifest.append(
                    {
                        "evidence_id": ev_id,
                        "uri": rec["uri"],
                        "logical_key": rec.get("logical_key") or ev_id,
                        "version": int(rec.get("version") or 1),
                        "sha256": rec["sha256"],
                        "size_bytes": int(rec["size_bytes"]),
                        "visibility": rec["visibility"],
                        "availability": "hosted_available",
                        "pack_path": pack_rel,
                        "summary_included": True,
                        "artifact_included": True,
                        "verified": True,
                        "verification_state": "artifact_sha256_verified",
                    }
                )
            else:
                # local_only (>20MB) artifact: export summary metadata stub ONLY; raw bytes NOT verified in pack
                stub_rel = f"evidence/summaries/{safe_id}.summary.json"
                stub_dst = ensure_within_root(staging, staging / stub_rel)
                stub_dst.parent.mkdir(parents=True, exist_ok=True)
                stub_payload = {
                    "evidence_id": ev_id,
                    "uri": rec["uri"],
                    "logical_key": rec.get("logical_key") or ev_id,
                    "version": int(rec.get("version") or 1),
                    "sha256": rec["sha256"],
                    "size_bytes": int(rec["size_bytes"]),
                    "visibility": rec["visibility"],
                    "availability": "local_only",
                    "source_host": rec["source_host"],
                    "summary": summary,
                    "verification_state": "summary_only_unverified",
                    "notice": "摘要已收录，原始件位于源主机且尚未在导出包内复核字节内容",
                }
                stub_dst.write_text(json.dumps(stub_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                packaged_ids.add(ev_id)
                evidence_manifest.append(
                    {
                        "evidence_id": ev_id,
                        "uri": rec["uri"],
                        "logical_key": rec.get("logical_key") or ev_id,
                        "version": int(rec.get("version") or 1),
                        "sha256": rec["sha256"],
                        "size_bytes": int(rec["size_bytes"]),
                        "visibility": rec["visibility"],
                        "availability": "local_only",
                        "source_host": rec["source_host"],
                        "pack_path": stub_rel,
                        "summary_included": True,
                        "artifact_included": False,
                        "verified": False,
                        "verification_state": "summary_only_unverified",
                    }
                )

        # 5. Render visibility- and scope-filtered README.md into staging
        readme_doc = ledger.profile.doc_by_id("README")
        readme_name = readme_doc.filename if readme_doc else "README.md"
        readme_path = staging / readme_name
        readme_text = render_readme(
            ledger,
            allowed_visibilities=allowed_vis_set,
            evidence_ids=packaged_ids,
        )
        if mode == "review_with_conflicts" and in_scope_conflicts:
            banner = (
                "> **[复核用审阅包 · 含待裁决争议]** 本导出包引用范围内包含 "
                f"{len(in_scope_conflicts)} 条未决冲突，仅用于外部评审与裁决，严禁直接作为论文定稿引用。\n\n"
            )
            readme_text = banner + readme_text
        readme_path.write_text(readme_text, encoding="utf-8")

        # 5b. Write deterministic reviewer deliverables (missing-information.md, verify.py, ro-crate-metadata.json)
        missing_info_md = _build_missing_information_md(
            state=state,
            evidence_manifest=evidence_manifest,
            in_scope_batch_ids=in_scope_batch_ids,
            in_scope_conflicts=in_scope_conflicts,
            is_scoped=is_scoped,
        )
        (staging / "missing-information.md").write_text(missing_info_md, encoding="utf-8")
        (staging / "verify.py").write_text(_VERIFY_PY_SOURCE, encoding="utf-8")

        # 6. Validate zero absolute paths, zero broken relative links, and resolved ev:// links across staging
        abs_path_violations: list[dict[str, Any]] = []
        for md_file in sorted(staging.rglob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            rel_md = md_file.relative_to(staging).as_posix()
            abs_hits = find_absolute_paths(text)
            if abs_hits:
                abs_path_violations.append({"file": rel_md, "paths": abs_hits})
            for m in _MD_LINK_RE.finditer(text):
                target = m.group(1).strip()
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                if target.startswith("ev://"):
                    ev_id, _ = _parse_ev_uri(target)
                    if ev_id not in packaged_ids and not any(
                        b.get("file") == rel_md and b.get("link") == target for b in broken_links
                    ) and not any(
                        v.get("file") == rel_md and v.get("link") == target for v in visibility_violations
                    ):
                        broken_links.append({"file": rel_md, "link": target, "reason": "not_packaged"})
                    continue
                target_clean = target.split("#", 1)[0]
                if not target_clean:
                    continue
                try:
                    resolved = ensure_within_root(staging, md_file.parent / target_clean)
                except EvidenceSecurityError:
                    broken_links.append({"file": rel_md, "link": target, "reason": "escapes_pack_root"})
                    continue
                if not resolved.exists():
                    broken_links.append({"file": rel_md, "link": target})

        if visibility_violations:
            raise EvidenceSecurityError(f"导出校验失败：检测到超出允许可见性范围的隔离证据引用：{visibility_violations}")
        if integrity_violations:
            raise EvidenceSecurityError(f"导出校验失败：证据完整性校验未通过：{integrity_violations}")
        if abs_path_violations:
            raise LedgerError(f"导出校验失败：检测到禁止的本机绝对路径：{abs_path_violations}")
        if broken_links:
            raise LedgerError(f"导出校验失败：检测到断链或未登记 ev:// 引用：{broken_links}")

        pre_crate_files = [
            (f.relative_to(staging).as_posix(), f.stat().st_size, file_sha256(f))
            for f in sorted(staging.rglob("*"))
            if f.is_file()
        ]
        ro_crate = _build_ro_crate_metadata(
            project_name=str(state["meta"].get("project_name", "")),
            ledger_seq=int(state["meta"]["ledger_seq"]),
            export_mode=mode,
            file_entries=pre_crate_files,
        )
        (staging / "ro-crate-metadata.json").write_text(
            json.dumps(ro_crate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        unverified_local_only = [e["evidence_id"] for e in evidence_manifest if not e["verified"]]
        manifest = {
            "schema_version": "2.2.0",
            "project_name": state["meta"].get("project_name", ""),
            "profile_name": ledger.profile.profile_name,
            "ledger_seq": state["meta"]["ledger_seq"],
            "export_mode": mode,
            "scope_pools": scope_pools,
            "scope_batches": scope_batches,
            "allowed_visibilities": sorted(allowed_vis_set),
            "in_scope_conflicts": [c["conflict_id"] for c in in_scope_conflicts],
            "evidence_manifest": evidence_manifest,
            "unverified_local_only_evidence": unverified_local_only,
            "files": {
                f.relative_to(staging).as_posix(): file_sha256(f)
                for f in sorted(staging.rglob("*"))
                if f.is_file()
            },
        }
        manifest_path = staging / "REVIEW_PACK_MANIFEST.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # 7. Publish atomically ONLY after all validations succeed
        _atomic_publish_dir(staging, out)

        return {
            "output_dir": str(out),
            "mode": mode,
            "ledger_seq": state["meta"]["ledger_seq"],
            "file_count": len(manifest["files"]),
            "evidence_count": len(evidence_manifest),
            "allowed_visibilities": sorted(allowed_vis_set),
            "in_scope_conflicts": len(in_scope_conflicts),
            "manifest_path": str(out / "REVIEW_PACK_MANIFEST.json"),
        }
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
