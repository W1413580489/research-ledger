"""Project scaffolding, append-only document projection, and zero-LLM reconciliation."""

from __future__ import annotations

import base64
import json
import re
import socket
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .env_snapshot import capture_environment_snapshot, compact_environment_summary
from .evidence_store import EvidenceStore
from .hashing import bytes_sha256, ensure_within_root, file_sha256
from .profiles import Profile, load_profile
from .remote import RemoteMCPClient
from .render import INDEX_END, INDEX_START, decision_label, render_all_readonly_views, validation_cells

_AGENTS_MD_TEMPLATE = """# AGENTS.md · 多 Agent 协同操作规程

本工作区由 `research-ledger`（V2.1）治理，所有接入本项目的 Agent 必须遵守以下规则：

1. **接手必读**：开始任务前先读 `{doc08}`（唯一现行入口）与 `TIMELINE.md`（演进脉络），记住当前台账版本号 `seq`。
2. **严禁手改只读视图**：`{doc08}`、`README.md`、`TIMELINE.md` 与 `{doc07}` 顶部状态索引表由台账自动生成并带校验签名，严禁直接编辑。
3. **只追加留痕红线**：不得删除或篡改 `{doc00}`、`{doc01}`、`{doc05}`、`{doc06}` 与 `{doc07}` 已有历史条目；更正必须通过新记录替代旧项。
4. **写作引用红线**：只有结论引用状态为「可引用（正式口径）」或「受限可引用（必须带解释边界）」的指标才允许写入论文/正式交付；严禁引用「未核准」或「暂缓引用」的数字；严禁把「低于预登记门槛（待复盘归因）」直接解读为“方法无效”。
5. **无打扰提议**：仅当形成具体可执行变更提议时提交/更新候选决策卡（同事项复用同一 `topic_key`），不打断用户讨论思路；审批必须由人类通过独立审批通道完成。
6. **路径红线**：严禁在文档或台账中写入本机绝对路径，一律使用 `ev://` 逻辑索引或相对路径。
7. **任务收尾对账**：子任务结束前执行 `lab reconcile`（零额外模型调用）检查是否有未入账清单。
8. **讨论接续**：接手先查 get_current_status 的 discussions 和设计文档草稿区。获授权维护项目时，收尾主动用 save_discussion 暂存可跨会话复用的完整方案、优先级或分歧，注明来源、理由和待决项。同主题复用 topic_key，更新传最新 expected_event_id。AI 建议默认待用户确认，分歧标讨论中。沉默、要求记录或方案完整都不代表同意。讨论不授权执行，不替代正式审批。普通闲聊、个人笔记和只读任务不自动保存。
"""


_AGENTS_MD_TEMPLATE_EN = """# AGENTS.md · Multi-Agent Workspace Protocol

This workspace is governed by `research-ledger` (V2.1). All connected agents must follow these rules:

1. **Read Active Entry Point First**: Always read `{doc08}` and `TIMELINE.md` before starting a task, noting the current ledger version `seq`.
2. **Never Hand-Edit Read-Only Views**: `{doc08}`, `README.md`, `TIMELINE.md`, and the top status index of `{doc07}` are auto-rendered with SHA-256 checksums. Refresh via `lab render`.
3. **Append-Only History**: Never delete or mutate existing entries in `{doc00}`, `{doc01}`, `{doc05}`, `{doc06}`, or `{doc07}`. Corrections must append a superseding entry.
4. **Citation Whitelist**: Only cite claims with status `Citable (Primary)` or `Citable (Restricted)` (with boundary note). Never cite `Unapproved` or `Citation Hold` numbers, and never interpret `Below Pre-Registered Threshold (Pending Review)` as "method invalid".
5. **Non-Intrusive Proposals**: Only submit/update a proposal card when a concrete executable change is formed (reuse `topic_key` for the same topic). Human approval happens through an independent approval channel (`lab review`).
6. **Path Hygiene**: Never write host-specific absolute paths; always use `ev://` logical URIs or relative paths.
7. **Zero-LLM Reconciliation**: Run `lab reconcile` at task boundaries to ingest new run manifests cleanly.
8. **Discussion handoff**: Check get_current_status.discussions and the design draft on resume. When authorized to maintain the archive, use save_discussion for substantial plans, priorities or unresolved alternatives before handoff. Include source, reasons and open questions. Reuse topic_key with the latest expected_event_id. AI suggestions default to pending. Silence, a request to save or a complete proposal never implies agreement. Discussions grant no execution or approval. Skip casual chat, personal notes and read-only tasks.
"""


def init_project(
    root: Path,
    *,
    project_name: str,
    objective_summary: str,
    plan_summary: str,
    profile_name: str = "academic-research",
    authority_mode: str = "git_main_authority",
    lang: str = "zh",
) -> ResearchLedger:
    """Scaffold a full project workspace according to the selected domain profile and language (zh/en)."""
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    profile: Profile = load_profile(profile_name, authority_mode=authority_mode, lang=lang)
    ledger = ResearchLedger(root, profile=profile)
    ledger.initialize(
        project_name=project_name,
        objective_summary=objective_summary,
        plan_summary=plan_summary,
        profile=profile,
    )

    (root / "appendices").mkdir(exist_ok=True)
    (root / "evidence" / "runs").mkdir(parents=True, exist_ok=True)
    (root / "evidence" / "datasets").mkdir(parents=True, exist_ok=True)
    (root / "evidence" / "audits").mkdir(parents=True, exist_ok=True)

    # Ensure .gitignore protects local rebuildable SQLite in git_main_authority mode
    gitignore = root / ".gitignore"
    gi_entries = [
        ".research-lab/ledger.sqlite",
        ".research-lab/ledger.sqlite-wal",
        ".research-lab/ledger.sqlite-shm",
        ".research-lab/outbox/",
        ".research-lab/auth_tokens.json",
        ".research-lab/approval_secret.key",
        ".env",
    ]
    existing_gi = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    missing_gi = [e for e in gi_entries if e not in existing_gi]
    if missing_gi:
        prefix = existing_gi.rstrip("\n") + ("\n" if existing_gi.strip() else "")
        gitignore.write_text(prefix + "\n".join(missing_gi) + "\n", encoding="utf-8")

    # Scaffold core editable & append-only markdown documents
    is_en = profile.lang == "en"
    for doc in profile.documents:
        if doc.write_rule == "generated_readonly":
            continue
        p = root / doc.filename
        if p.exists():
            continue
        if doc.id == "00":
            body = (
                f"# {doc.title}\n\n## Initial Plan\n\n{plan_summary.strip()}\n\n## Revisions & Backfills (Append-Only)\n"
                if is_en
                else f"# {doc.title}\n\n## 立项初始版本\n\n{plan_summary.strip()}\n\n## 后续修订与补录（只追加留痕）\n"
            )
            p.write_text(body, encoding="utf-8")
        elif doc.id == "01":
            body = (
                f"# {doc.title}\n\n## Initial Core Objectives\n\n{objective_summary.strip()}\n\n## Evolution & Backfills (Append-Only)\n"
                if is_en
                else f"# {doc.title}\n\n## 初始核心目标\n\n{objective_summary.strip()}\n\n## 演进修订与补录（只追加留痕）\n"
            )
            p.write_text(body, encoding="utf-8")
        elif doc.id == "04":
            body = (
                f"# {doc.title}\n\n## Draft Section (Working Writable)\n\n## Frozen & Executed Plans (Append-Only Forks)\n"
                if is_en
                else f"# {doc.title}\n\n## 草稿区（自由编辑）\n\n## 已定稿与执行记录（只追加分叉）\n"
            )
            p.write_text(body, encoding="utf-8")
        elif doc.id == "07":
            body = (
                f"# {doc.title}\n\n{INDEX_START}\n{INDEX_END}\n\n## Decision Body (Append-Only)\n"
                if is_en
                else f"# {doc.title}\n\n{INDEX_START}\n{INDEX_END}\n\n## 决策正文（只追加留痕）\n"
            )
            p.write_text(body, encoding="utf-8")
        else:
            rule_lbl = ledger.vocab.label("doc_write_rule", doc.write_rule, lang=profile.lang)
            prefix = "Write Rule" if is_en else "写入规则"
            p.write_text(f"# {doc.title}\n\n> {prefix}: {rule_lbl}\n\n", encoding="utf-8")

    # Write AGENTS.md
    doc00 = profile.doc_by_id("00").filename if profile.doc_by_id("00") else "00"
    doc01 = profile.doc_by_id("01").filename if profile.doc_by_id("01") else "01"
    doc05 = profile.doc_by_id("05").filename if profile.doc_by_id("05") else "05"
    doc06 = profile.doc_by_id("06").filename if profile.doc_by_id("06") else "06"
    doc07 = profile.doc_by_id("07").filename if profile.doc_by_id("07") else "07"
    doc08 = profile.doc_by_id("08").filename if profile.doc_by_id("08") else "08"
    tpl = _AGENTS_MD_TEMPLATE_EN if is_en else _AGENTS_MD_TEMPLATE
    if profile.profile_name == "personal-dev":
        rule = (
            "4. **Test evidence**: Use save_discussion only for plans and consensus. Every test, regression "
            "or real-device run needs record_batch (or reconcile) and record_claim for each observed result. "
            "Include summary.validation_scope and summary.validation_note when known. Use pending_verify. "
            "Neither a passing test nor an approved finding authorizes release."
            if is_en else
            "4. **工程验证入账**：save_discussion 仅接续方案与共识。凡运行测试、回归或实机验证，"
            "必须 record_batch（或通过 reconcile 登记批次），并对每项实际结果 record_claim。"
            "如实填写 summary.validation_scope 与 summary.validation_note，缺证据不得编造。"
            "Agent 只报 pending_verify，受限结论须带边界。测试通过和结论核准均不授权发布。"
        )
        tpl = re.sub(r"^4\. .*", rule, tpl, flags=re.MULTILINE)
    tpl += "\n- " + (
        "Call list_timeline_groups with plan_id before tagging a new run in summary.timeline_group. Reuse task_id and group_id in the same dataset and protocol. For new entries supply titles and let the server assign IDs. Keep each run separate. Omit tags on same-manifest status changes, unknown membership or unsupported servers. Never confirm merges for the user."
        if is_en else
        "新运行登记前必须先查 list_timeline_groups(plan_id)。同数据和协议下优先在 summary.timeline_group 复用 task_id 和 group_id。新建只给标题，由服务端分配 ID。每次运行单独登记。同批次同清单更新状态、归属不明或旧服务不支持时省略标签。不得代替用户确认合并。"
    ) + "\n"
    (root / "AGENTS.md").write_text(
        tpl.format(
            doc00=doc00, doc01=doc01, doc05=doc05, doc06=doc06, doc07=doc07, doc08=doc08
        ),
        encoding="utf-8",
    )

    render_all_readonly_views(ledger)
    return ledger


def sync_append_only_projections(ledger: ResearchLedger) -> dict[str, int]:
    """Deterministically append newly committed decisions, batches, failures & history into markdown docs.
    Uses idempotent HTML entry markers so repeated syncs never duplicate lines and never require re-approval.
    """
    state = ledger.fetch_all_state()
    vocab = ledger.vocab
    counts = {"00": 0, "01": 0, "05": 0, "06": 0, "07": 0}

    def _append_once(doc_id: str, marker_id: str, block: str) -> None:
        doc = ledger.profile.doc_by_id(doc_id)
        if not doc:
            return
        path = ledger.root / doc.filename
        if not path.exists():
            return
        marker = f"<!-- ENTRY:{marker_id} -->"
        text = path.read_text(encoding="utf-8")
        if marker in text:
            return
        sep = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
        # Preserve existing bytes (including mixed newlines) in append-only history.
        with path.open("a", encoding="utf-8") as stream:
            stream.write(f"{sep}{marker}\n{block.rstrip()}\n")
        if doc_id in counts:
            counts[doc_id] += 1

    for h in state["history_entries"]:
        _append_once(
            h["doc_id"],
            h["entry_id"],
            f"### 历史补录：{h['title']}（{h['recorded_at']}）\n\n{h['body']}\n\n- 出处：`{h['source_ref']}`",
        )

    for d in state["decisions"]:
        lang = ledger.profile.lang if ledger.profile.profile_name == "personal-dev" else "zh"
        event = d["event_type"]
        type_label = decision_label(ledger, event, lang) if event in vocab.enums["gated_event_type"] else event
        _append_once(
            "07",
            d["decision_id"],
            f"### `{d['decision_id']}` {d['title']}（{d['recorded_at']}）\n\n"
            f"- **事件类别**：{type_label}\n"
            f"- **授权范围**：`{d['grant_scope']}`\n"
            f"- **审批凭据**：`{d['receipt_id'] or '直通同步'}`\n"
            f"- **摘要**：{d['summary'] or '（详见台账事件）'}",
        )

    for b in state["batches"]:
        if ledger.profile.profile_name == "personal-dev":
            lang = ledger.profile.lang
            scope, note = validation_cells(b, lang)
            run = vocab.label("execution_status", b["execution_status"], lang=lang)
            check = vocab.label("verification_status", b["verification_status"], lang=lang)
            if lang == "en":
                block = (
                    f"### Test run `{b['batch_id']}` (iteration `{b['plan_id']}` · {b['updated_at']})\n\n"
                    f"- **Execution**: {run} | **Artifact verification**: {check}\n"
                    f"- **Validation scope**: {scope}\n- **Validation notes and limitations**: {note}\n"
                    f"- **Config**: {b['config_version']} | **Manifest SHA-256**: `{b['manifest_sha256']}`"
                )
            else:
                block = (
                    f"### 测试批次 `{b['batch_id']}`（迭代方案 `{b['plan_id']}` · {b['updated_at']}）\n\n"
                    f"- **运行状态**：{run} ｜ **工件校验**：{check}\n"
                    f"- **验证范围**：{scope}\n- **验证说明与未验证事项**：{note}\n"
                    f"- **配置版本**：{b['config_version']} ｜ **清单指纹**：`{b['manifest_sha256']}`"
                )
            # New verification snapshots append once, including a supplement for legacy entries.
            _append_once("05", f"test:{b['batch_id']}:{b['updated_at']}", block)
            continue
        _append_once(
            "05",
            f"batch:{b['batch_id']}",
            f"### 批次 `{b['batch_id']}`（方案 `{b['plan_id']}` · {b['recorded_at']}）\n\n"
            f"- **运行状态**：{vocab.label('execution_status', b['execution_status'])} ｜ "
            f"**工件校验**：{vocab.label('verification_status', b['verification_status'])}\n"
            f"- **配置版本**：`{b['config_version']}` ｜ **清单指纹**：`{b['manifest_sha256']}`",
        )

    for f in state["failures"]:
        _append_once(
            "06",
            f["failure_id"],
            f"### `{f['failure_id']}` {vocab.label('failure_kind', f['failure_kind'])}（{f['recorded_at']}）\n\n"
            f"- **归因状态**：{vocab.label('failure_attribution', f['attribution_status'])}\n"
            f"- **关联批次/结论**：`{f['batch_id'] or '—'}` / `{f['claim_id'] or '—'}`\n"
            f"- **说明**：{f['summary']}",
        )

    render_all_readonly_views(ledger)
    return counts


_TEXT_SUMMARY_EXTS = {".json", ".jsonl", ".txt", ".md", ".csv", ".tsv", ".log", ".yaml", ".yml"}
_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _build_artifact_summary(
    path: Path,
    *,
    batch_id: str,
    manifest: dict[str, Any],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically precompute lightweight summary metadata (streamed safely for >20MB files)."""
    summary: dict[str, Any] = dict(extra or {})
    summary.setdefault("filename", path.name)
    summary.setdefault("size_bytes", path.stat().st_size)
    summary.setdefault("suffix", path.suffix.lower())
    summary.setdefault("batch_id", batch_id)
    if manifest.get("pool_id"):
        summary.setdefault("pool_id", manifest["pool_id"])
    if path.suffix.lower() in _TEXT_SUMMARY_EXTS and "line_count" not in summary:
        lines = 0
        with path.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                lines += chunk.count(b"\n")
        summary["line_count"] = lines
    return summary


def _discover_batch_artifacts(
    ledger_root: Path,
    run_dir: Path,
    batch_id: str,
    manifest: dict[str, Any],
) -> list[dict[str, Any]]:
    """Collect artifacts declared in run_manifest.json or sibling files under run_dir."""
    items: list[dict[str, Any]] = []
    declared = manifest.get("artifacts")
    if isinstance(declared, list):
        for entry in declared:
            if isinstance(entry, str):
                entry = {"path": entry}
            raw_rel = str(entry["path"])
            candidate = Path(raw_rel)
            if not candidate.is_absolute():
                candidate = (run_dir / candidate) if (run_dir / candidate).exists() else (ledger_root / candidate)
            src = ensure_within_root(ledger_root, candidate)
            if not src.exists() or not src.is_file():
                continue
            slug = _SAFE_SLUG_RE.sub("-", src.relative_to(run_dir).as_posix() if src.is_relative_to(run_dir) else src.name).strip("-")
            items.append(
                {
                    "path": src,
                    "evidence_id": str(entry.get("evidence_id") or f"{batch_id}--{slug}"),
                    "visibility": str(entry.get("visibility") or "public"),
                    "summary": dict(entry.get("summary") or {}),
                    "on_content_change": str(entry.get("on_content_change") or "error"),
                }
            )
        return items

    for f in sorted(run_dir.rglob("*")):
        if not f.is_file() or f.name == "run_manifest.json" or f.name.startswith("."):
            continue
        rel_in_run = f.relative_to(run_dir).as_posix()
        slug = _SAFE_SLUG_RE.sub("-", rel_in_run).strip("-")
        items.append(
            {
                "path": f,
                "evidence_id": f"{batch_id}--{slug}",
                "visibility": "public",
                "summary": {},
                "on_content_change": "error",
            }
        )
    return items


def reconcile_workspace(
    ledger: ResearchLedger,
    *,
    remote_url: str | None = None,
    auth_token: str | None = None,
    source_host: str | None = None,
    upload_artifacts: bool = True,
    capture_env: bool = True,
) -> dict[str, Any]:
    """Zero-LLM-call task-end reconciliation: scan evidence/runs/**/run_manifest.json.

    - Local mode (`remote_url=None`): ingests new batches into the local ledger (and registers declared artifacts).
    - Remote mode (`remote_url=...`): uploads <=20MB artifacts over authenticated HTTP MCP, registers >20MB
      artifacts as `local_only` with precomputed summary + SHA-256 + `source_host`, and submits batches to
      the central MCP server so Laptop B can immediately inspect them.
    """
    runs_dir = ledger.root / "evidence" / "runs"
    ingested: list[str] = []
    uploaded_evidence: list[dict[str, Any]] = []
    local_only_evidence: list[dict[str, Any]] = []
    host = source_host or socket.gethostname()
    max_auto = ledger.profile.evidence_auto_host_max_bytes

    if remote_url:
        if not auth_token:
            raise ValueError("远程 reconcile 必须提供 auth_token（Bearer Token）")
        if not runs_dir.exists():
            return {
                "changed": False,
                "remote_url": remote_url,
                "ingested_batches": [],
                "uploaded_evidence": [],
                "local_only_evidence": [],
            }
        with RemoteMCPClient(remote_url, bearer_token=auth_token) as client:
            env_summary_cached: dict[str, Any] | None = None
            for manifest_path in sorted(runs_dir.rglob("run_manifest.json")):
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                batch_id = manifest["batch_id"]
                digest = manifest.get("manifest_sha256") or file_sha256(manifest_path)
                batch_summary = dict(manifest.get("summary") or {})
                batch_uris: list[str] = []

                if capture_env and "environment_snapshot" not in batch_summary:
                    if env_summary_cached is None:
                        snap = capture_environment_snapshot(ledger.root)
                        env_dir = ledger.sys_dir / "environments"
                        env_dir.mkdir(parents=True, exist_ok=True)
                        env_file = env_dir / f"{snap['env_id']}.json"
                        if not env_file.exists():
                            env_file.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                        env_summary_cached = compact_environment_summary(snap)
                    batch_summary["environment_snapshot"] = dict(env_summary_cached)

                if upload_artifacts:
                    artifacts = _discover_batch_artifacts(ledger.root, manifest_path.parent, batch_id, manifest)
                    for art in artifacts:
                        src_file: Path = art["path"]
                        size_bytes = src_file.stat().st_size
                        sha_hex = file_sha256(src_file)
                        summary = _build_artifact_summary(
                            src_file, batch_id=batch_id, manifest=manifest, extra=art["summary"]
                        )
                        if size_bytes <= max_auto:
                            raw_b64 = base64.b64encode(src_file.read_bytes()).decode("ascii")
                            res = client.call_tool(
                                "upload_evidence",
                                {
                                    "evidence_id": art["evidence_id"],
                                    "filename": src_file.name,
                                    "visibility": art["visibility"],
                                    "content_base64": raw_b64,
                                    "sha256": sha_hex,
                                    "source_host": host,
                                    "summary": summary,
                                    "on_content_change": art["on_content_change"],
                                },
                            )
                            uploaded_evidence.append(
                                {
                                    "evidence_id": res["evidence_id"],
                                    "uri": res["uri"],
                                    "availability": res["availability"],
                                    "sha256": sha_hex,
                                }
                            )
                        else:
                            res = client.call_tool(
                                "upload_evidence",
                                {
                                    "evidence_id": art["evidence_id"],
                                    "filename": src_file.name,
                                    "visibility": art["visibility"],
                                    "size_bytes": size_bytes,
                                    "sha256": sha_hex,
                                    "source_host": host,
                                    "summary": summary,
                                    "on_content_change": art["on_content_change"],
                                },
                            )
                            local_only_evidence.append(
                                {
                                    "evidence_id": res["evidence_id"],
                                    "uri": res["uri"],
                                    "availability": res["availability"],
                                    "sha256": sha_hex,
                                    "size_bytes": size_bytes,
                                }
                            )
                        batch_uris.append(str(res["uri"]))

                if batch_uris:
                    batch_summary["evidence_uris"] = batch_uris

                # Remote reconcile separates upload/ingestion from independent verification:
                # never blindly promote client-claimed `verified` to official `verified` over remote agent sync.
                client_ver = str(manifest.get("verification_status") or "pending_verify")
                if client_ver == "verified":
                    batch_summary["client_claimed_verification_status"] = client_ver
                    remote_ver = "pending_verify"
                else:
                    remote_ver = client_ver

                b_res = client.call_tool(
                    "record_batch",
                    {
                        "batch_id": batch_id,
                        "plan_id": manifest["plan_id"],
                        "execution_status": manifest.get("execution_status", "finished"),
                        "verification_status": remote_ver,
                        "manifest_sha256": digest,
                        "config_version": manifest.get("config_version", "v1"),
                        "dataset_ref": manifest.get("dataset_ref"),
                        "protocol_ref": manifest.get("protocol_ref"),
                        "summary": batch_summary,
                    },
                )
                if not b_res.get("deduplicated"):
                    ingested.append(batch_id)

        return {
            "changed": bool(ingested or uploaded_evidence or local_only_evidence),
            "remote_url": remote_url,
            "ingested_batches": ingested,
            "uploaded_evidence": uploaded_evidence,
            "local_only_evidence": local_only_evidence,
        }

    if runs_dir.exists():
        state = ledger.fetch_all_state()
        known_batches = {b["batch_id"]: b["manifest_sha256"] for b in state["batches"]}
        store = EvidenceStore(ledger)
        env_summary_cached: dict[str, Any] | None = None
        for manifest_path in sorted(runs_dir.rglob("run_manifest.json")):
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            batch_id = manifest["batch_id"]
            digest = manifest.get("manifest_sha256") or file_sha256(manifest_path)
            if known_batches.get(batch_id) == digest:
                continue

            batch_summary = dict(manifest.get("summary") or {})
            if capture_env and "environment_snapshot" not in batch_summary:
                if env_summary_cached is None:
                    snap = capture_environment_snapshot(ledger.root)
                    env_dir = ledger.sys_dir / "environments"
                    env_dir.mkdir(parents=True, exist_ok=True)
                    env_file = env_dir / f"{snap['env_id']}.json"
                    if not env_file.exists():
                        env_file.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    env_summary_cached = compact_environment_summary(snap)
                batch_summary["environment_snapshot"] = dict(env_summary_cached)
            if upload_artifacts and isinstance(manifest.get("artifacts"), list):
                batch_uris = []
                for art in _discover_batch_artifacts(ledger.root, manifest_path.parent, batch_id, manifest):
                    src_file = art["path"]
                    summary = _build_artifact_summary(
                        src_file, batch_id=batch_id, manifest=manifest, extra=art["summary"]
                    )
                    res = store.register_file(
                        source_path=src_file,
                        evidence_id=art["evidence_id"],
                        visibility=art["visibility"],
                        summary=summary,
                        source_host=host,
                        on_content_change=art["on_content_change"],
                        actor="reconcile_script",
                    )
                    batch_uris.append(res["uri"])
                    if res["availability"] == "hosted_available":
                        uploaded_evidence.append(res)
                    else:
                        local_only_evidence.append(res)
                if batch_uris:
                    batch_summary["evidence_uris"] = batch_uris

            ledger.record_batch(
                batch_id=batch_id,
                plan_id=manifest["plan_id"],
                execution_status=manifest.get("execution_status", "finished"),
                verification_status=manifest.get("verification_status", "pending_verify"),
                manifest_sha256=digest,
                config_version=manifest.get("config_version", "v1"),
                dataset_ref=manifest.get("dataset_ref"),
                protocol_ref=manifest.get("protocol_ref"),
                summary=batch_summary,
                actor="reconcile_script",
            )
            ingested.append(batch_id)

    if ingested:
        sync_append_only_projections(ledger)
        return {
            "changed": True,
            "ingested_batches": ingested,
            "uploaded_evidence": uploaded_evidence,
            "local_only_evidence": local_only_evidence,
            "ledger_seq": ledger.get_ledger_seq(),
        }
    return {
        "changed": False,
        "ingested_batches": [],
        "uploaded_evidence": uploaded_evidence,
        "local_only_evidence": local_only_evidence,
        "ledger_seq": ledger.get_ledger_seq(),
    }
