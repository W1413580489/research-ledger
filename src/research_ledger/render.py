"""Deterministic read-only view renderers (08, README, TIMELINE, 07 status index) supporting ZH and EN."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .engineering import CLAIM_LABELS, DECISION_LABELS, scope_fields
from .hashing import bytes_sha256
from .timeline_groups import _membership
from .vocab import DEFAULT_VOCAB

GENERATED_SIG_RE = re.compile(r"<!-- GENERATED:LEDGER_SEQ=(\d+):SHA256=([0-9a-f]{64}) -->\s*$")
INDEX_START = "<!-- GENERATED:07-INDEX:START -->"
INDEX_END = "<!-- GENERATED:07-INDEX:END -->"


def _sign_generated(body: str, ledger_seq: int) -> str:
    clean = body.rstrip("\n") + "\n"
    digest = bytes_sha256(clean.encode("utf-8"))
    return f"{clean}\n<!-- GENERATED:LEDGER_SEQ={ledger_seq}:SHA256={digest} -->\n"


def verify_generated_signature(content: str) -> tuple[bool, str]:
    """Verify that a read-only generated markdown file has not been hand-edited."""
    match = GENERATED_SIG_RE.search(content)
    if not match:
        return False, "缺少自动生成签名尾注（疑似被手工改写）"
    expected_hash = match.group(2)
    body = content[: match.start()].rstrip("\n") + "\n"
    actual_hash = bytes_sha256(body.encode("utf-8"))
    if actual_hash != expected_hash:
        return False, f"校验和不匹配（期望 {expected_hash[:12]}，实际 {actual_hash[:12]}，禁止手工编辑只读视图）"
    return True, "ok"


def discussion_label(item: dict[str, Any], en: bool) -> str:
    source = (("AI suggestion" if en else "AI 建议") if item["source"] == "agent_proposal"
              else ("Joint discussion" if en else "共同讨论"))
    status = {"pending": ("待用户确认", "Pending user confirmation"), "discussing": ("讨论中", "Discussing"),
              "confirmed": ("用户已确认", "User confirmed"), "declined": ("未采纳", "Declined")}
    return source + " · " + status[item["confirmation"]][int(en)]


def discussion_text(text: str) -> str:
    from html import escape

    return re.sub(r"([\\`*_\[\]~|])", lambda m: "\\" + m[0], escape(text))


def decision_label(ledger: ResearchLedger, event: str, lang: str) -> str:
    if ledger.profile.profile_name == "personal-dev" and event in DECISION_LABELS:
        return DECISION_LABELS[event][int(lang == "en")]
    return ledger.vocab.label("gated_event_type", event, lang=lang)


def validation_cells(batch: dict[str, Any], lang: str) -> tuple[str, str]:
    scope, note = scope_fields(batch, lang)
    return discussion_text(" ".join(scope.splitlines())), discussion_text(" ".join(note.splitlines()))


def _engineering_overview(state, lang):
    """Summarize recorded work without promoting a run to a completed task."""
    en = lang == "en"
    batches = state["batches"]
    pending = sum(b["verification_status"] == "pending_verify" for b in batches)
    done = sum(b["execution_status"] == "finished" for b in batches)
    proposals = sum(p["status"] == "pending" for p in state["proposals"])
    conflicts = sum(c["status"] == "open" for c in state["conflicts"])
    tasks = {}
    for b in batches:
        summary = json.loads(b.get("summary_json") or "{}")
        tag = _membership({**b, "summary": summary})
        if tag:
            scope, task_id, title, _, _ = tag
            tasks[scope, task_id, title] = b
    def label(key):
        return DEFAULT_VOCAB.display_label("engineering_progress", key, lang=lang)

    verification = DEFAULT_VOCAB.display_label("timeline_handoff", "pending_verify", lang=lang)
    lines = [
        "## " + label("overview"),
        "",
        (f"- Runs finished: {done}/{len(batches)}. {verification}: {pending}."
         if en else f"- 运行结束 {done}/{len(batches)}，{verification} {pending}。"),
        (f"- {label('decisions')}: {proposals} pending proposals, {conflicts} open conflicts."
         if en else f"- {label('decisions')}：待审提案 {proposals}，未决冲突 {conflicts}。"),
        ("Task completion is undetermined from runs alone. Pending checks are not approval requests."
         if en else "仅凭运行记录无法判定任务完成。工件待校验不等于待审批。"),
        "",
    ]
    if tasks:
        lines.append(label("latest"))
        for (scope, task_id, title), b in tasks.items():
            status = DEFAULT_VOCAB.label("execution_status", b["execution_status"], lang=lang)
            name = discussion_text(" ".join(title.splitlines()))
            summary = json.loads(b["summary_json"])
            note = validation_cells(b, lang)[1] if summary.get("validation_note") else ""
            detail = f" · {note}" if note else ""
            lines.append(f"- {name} · {discussion_text(scope[0])} · {status} · {discussion_text(b['batch_id'])}{detail}")
        lines.append("")
    return lines


def _engineering_results(ledger, state, approved, held, conflicts, pending):
    """Sections 3–5 of the engineering progress view, with no changes to claim eligibility."""
    lang = ledger.profile.lang
    en = lang == "en"

    def label(zh: str, english: str) -> str:
        return english if en else zh

    lines = state["overview"] + [label("## 三、已核准的验证结论", "## 3. Approved Validation Findings"), "",
             label("核准仅适用于所列结论和范围，不代表发布授权。",
                   "Approval covers only the stated findings and scope. Release requires separate authorization."), ""]
    if not approved:
        lines.append(label("暂无已核准的验证结论。", "No approved validation findings yet."))
    else:
        lines.extend([label("| 验证对象 | 测试配置 | 检查项 | 结果 | 证据版本 | 核准状态 | 适用范围与未验证事项 |",
                            "| Target | Test configuration | Check | Result | Evidence version | Approval | Scope and limitations |"),
                      "| --- | --- | --- | --- | --- | --- | --- |"])
        for c in approved:
            status = CLAIM_LABELS[c["status"]][int(en)]
            boundary = discussion_text(" ".join(c["boundary_note"].splitlines())) or label("未标注", "Unspecified")
            lines.append(f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | **{c['value_text']}** "
                         f"| `{c['evidence_version']}` | {status} | {boundary} |")
    lines.append("")
    if held:
        lines.extend([label("## 四、暂缓采用的验证结论", "## 4. Findings on Hold"), "",
                      label("| 验证对象 | 测试配置 | 检查项 | 原结果 | 状态 | 原因 |",
                            "| Target | Test configuration | Check | Original result | Status | Reason |"),
                      "| --- | --- | --- | --- | --- | --- |"])
        for c in held:
            conflict = conflicts.get(c["claim_id"])
            reason = (conflict["conflict_id"] if conflict else label("上游更正或争议", "Upstream revision or conflict"))
            lines.append(f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | {c['value_text']} "
                         f"| {CLAIM_LABELS[c['status']][int(en)]} | {reason} |")
        lines.append("")
    lines.extend([label("## 五、测试执行与校验记录", "## 5. Test Runs and Artifact Verification"), ""])
    if state["batches"]:
        lines.extend([label("| 测试批次 | 迭代方案 | 运行状态 | 工件校验 | 验证范围 | 验证说明与未验证事项 | 配置版本 | 工件指纹 |",
                            "| Test run | Iteration | Execution | Artifact verification | Validation scope | Validation notes and limitations | Config | Manifest SHA-256 |"),
                      "| --- | --- | --- | --- | --- | --- | --- | --- |"])
        for b in state["batches"]:
            scope, note = validation_cells(b, lang)
            summary = json.loads(b.get("summary_json") or "{}")
            if isinstance(summary, dict) and summary.get("drift_flags"):
                note = ("⚠ Drift · " if en else "⚠ 口径偏离 · ") + note
            run = ledger.vocab.label("execution_status", b["execution_status"], lang=lang)
            check = ledger.vocab.label("verification_status", b["verification_status"], lang=lang)
            lines.append(f"| `{b['batch_id']}` | `{b['plan_id']}` | {run} | {check} | {scope} | {note} "
                         f"| {b['config_version']} | `{b['manifest_sha256'][:12]}` |")
    elif not state.get("grouped_batches"):
        lines.append(label("尚无已入账的测试批次。", "No test runs recorded yet."))
    if pending:
        lines.extend(["", label(f"另有 **{len(pending)}** 条验证结论待核准。",
                                f"**{len(pending)}** findings await approval.")])
    return lines + [""]




def render_08_current_status(ledger: ResearchLedger, *, include_discussions: bool = True) -> str:
    """Deterministically render 08 (Current Progress) from SQLite state. Never blocked by local conflicts."""
    state = ledger.fetch_progress_state(include_discussions=include_discussions)
    return render_progress_snapshot(ledger, state)


def _compact_batches(state, lang, dev, *, brief=False):
    """Group equivalent finished runs. Only brief may elide older IDs."""
    groups = {}
    for b in state["batches"]:
        summary = json.loads(b["summary_json"] or "{}")
        if (b["execution_status"] != "finished"
                or b["verification_status"] not in ("verified", "pending_verify")
                or not isinstance(summary, dict) or summary.get("drift_flags")):
            continue
        # Only omit per-run identifiers absent from both progress tables.
        # Keep results, limitations, timeline membership and unknown fields distinct.
        metadata = {k: v for k, v in summary.items() if k not in ("run_name", "evidence_uris")}
        key = (b["plan_id"], b["config_version"], b["dataset_ref"], b["protocol_ref"],
               b["verification_status"], json.dumps(metadata, sort_keys=True, ensure_ascii=False))
        groups.setdefault(key, []).append(b)

    lines = []
    grouped = set()
    en = lang == "en"
    for rows in groups.values():
        if len(rows) < 4:
            continue
        b = rows[0]
        scope, note = validation_cells(b, lang)
        detail = f" · {scope} · {note}" if dev else ""
        status = DEFAULT_VOCAB.label("verification_status", b["verification_status"], lang=lang)
        ids = " ".join(f"`{r['batch_id']}:{r['manifest_sha256'][:12]}`" for r in (rows[-1:] if brief else rows))
        grouped.update(r["batch_id"] for r in rows)
        lines.append(f"- `{b['plan_id']}` / `{b['config_version']}` · "
                     f"{'Finished' if en else '运行结束'} × {len(rows)} · {status}{detail} — {ids}")
    if not grouped:
        return state, []
    header = ("Compact groups (batch:hash). Use get_current_status(view=full) for original order."
              if en else "紧凑分组（批次:指纹）。原顺序见 get_current_status(view=full)。")
    if brief:
        header = ("Repeated finished runs, latest ID per group. All IDs: get_current_status(view=full)."
                  if en else "同类已结束批次仅展示最近一个编号。全部编号见 get_current_status(view=full)。")
    remaining = [b for b in state["batches"] if b["batch_id"] not in grouped]
    return dict(state, batches=remaining, grouped_batches=True), [header, "", *lines, ""]


def render_progress_snapshot(ledger: ResearchLedger, state: dict[str, Any], *, compact: bool = False, brief: bool = False) -> str:
    """Render the same role-filtered snapshot returned to the caller."""
    if "batch_page" in state:
        page = state["batch_page"]
        total, flagged = page["global_total"], page["global_attention"]
        note = (f"Partial batch page. Global runs: {total}, attention: {flagged}. "
                if ledger.profile.lang == "en" else f"仅列本页批次。全局 {total} 批，需关注 {flagged} 批。")
        note += "attention_only=true / view=full"
        page_state = dict(state, discussions=[], overview=[], grouped_batches=True)
        return _render_progress(ledger, page_state, [note, ""])
    if ledger.profile.profile_name == "personal-dev":
        state = dict(state, overview=_engineering_overview(state, ledger.profile.lang))
    if brief:
        # The caller already returns role-filtered discussions in a separate field.
        reduced, groups = _compact_batches(dict(state, discussions=[]), ledger.profile.lang,
                                           ledger.profile.profile_name == "personal-dev", brief=True)
        return _render_progress(ledger, reduced, groups)
    full = _render_progress(ledger, state, [])
    if not compact:
        return full
    reduced, groups = _compact_batches(state, ledger.profile.lang, ledger.profile.profile_name == "personal-dev")
    if not groups:
        return full
    candidate = _render_progress(ledger, reduced, groups)
    return candidate if len(candidate.encode()) < len(full.encode()) else full


def _render_progress(ledger, state, grouped):
    meta = state["meta"]
    vocab = ledger.vocab
    lang = ledger.profile.lang
    is_en = lang == "en"
    seq = meta["ledger_seq"]
    dev = ledger.profile.profile_name == "personal-dev"
    doc08 = ledger.profile.doc_by_id("08")
    title = doc08.title if doc08 else ("Current Research Progress" if is_en else "当前研究进度")

    discussions = []
    if state["discussions"]:
        for resolved in (False, True):
            items = [d for d in state["discussions"]
                     if (d["confirmation"] in ("confirmed", "declined")) == resolved]
            if not items:
                continue
            heading = (("Resolved discussions" if resolved else "Pending discussions") if is_en
                       else ("已处理的讨论成果" if resolved else "待确认的讨论成果"))
            discussions.extend(["", "## " + heading, "",
                                "Discussion only. No execution or formal approval." if is_en
                                else "仅供接续讨论，不构成执行授权或正式审批。", ""])
            for d in items:
                discussions.append(f"- **{discussion_text(d['title'])}** · {discussion_label(d, is_en)}"
                                   f"  \n  {discussion_text(d['summary'])}")
    open_conflicts = [c for c in state["conflicts"] if c["status"] == "open"]
    conflict_by_target = {c["target_id"]: c for c in open_conflicts}
    citable_claims = [c for c in state["claims"] if c["status"] in ("citable", "citable_restricted")]
    hold_claims = [c for c in state["claims"] if c["status"] == "citation_hold"]
    unapproved_claims = [c for c in state["claims"] if c["status"] == "unapproved"]
    active_plans = [p for p in state["plans"] if p["status"] in ("draft", "frozen", "running")]
    pending_props = [p for p in state["proposals"] if p["status"] in ("pending", "deferred")]

    auth_lbl = vocab.label("authority_mode", meta.get("authority_mode", ledger.profile.authority_mode), lang=lang)

    plan = meta.get("active_plan", "(TBD)" if is_en else "（待补充）")
    objective = meta.get("active_objective", "(TBD)" if is_en else "（待补充）")
    if dev:
        # Translate only the old registration placeholders, never user-entered prose.
        if plan in ("待补充（已完成研究档案注册，后续填入初始研究计划摘要）",
                    "Pending (archive registered; fill in initial research plan summary next)"):
            plan = "Development plan pending" if is_en else "待补充开发计划与范围"
        if objective in ("待补充（已完成研究档案注册，后续填入核心研究目标）",
                         "Pending (archive registered; fill in core research objective next)"):
            objective = "Project objective pending" if is_en else "待补充项目目标与技术架构"

    if is_en:
        lines: list[str] = [
            f"# {title}",
            "",
            f"> **Project**: {meta.get('project_name', '')} | **Profile**: {ledger.profile.display_name} | "
            f"**Authority**: {auth_lbl} | **Ledger Version**: `seq={seq}`",
            "",
            "## 1. Active Mainline & Frozen Versions",
            "",
            f"- **{'Development Plan / Scope' if dev else 'Active Plan / Scope'}**: {plan}",
            f"- **{'Project Objective / Architecture' if dev else 'Active Objective / Architecture'}**: {objective}",
            f"- **{'Test Baseline' if dev else 'Active Frozen Dataset / Baseline'}**: {meta.get('active_dataset') or '(Not frozen yet)'}",
            f"- **{'Acceptance Criteria' if dev else 'Active Frozen Protocol'}**: {meta.get('active_protocol') or '(Not frozen yet)'}",
            "",
        ]
        if open_conflicts:
            lines.extend([
                "## 2. Open Scoped Conflicts (Isolated — Does Not Block Other Modules)",
                "",
                "| Conflict ID | Scope | Existing Value | Incoming Value | Status |",
                "| --- | --- | --- | --- | --- |",
            ])
            for c in open_conflicts:
                ex = json.loads(c["existing_json"])
                inc = json.loads(c["incoming_json"])
                lines.append(
                    f"| `{c['conflict_id']}` | `{c['scope_key']}` | {ex.get('value_text', ex)} "
                    f"| {inc.get('value_text', inc)} | **{vocab.label('conflict_status', c['status'], lang='en')}** |"
                )
            lines.append("")

        if dev:
            lines.extend(_engineering_results(ledger, state, citable_claims, hold_claims, conflict_by_target, unapproved_claims))
        else:
            lines.extend(["## 3. Citable Claims in This Ledger", "", "Formal ledger reports may cite only approved claims here. Artifact verification tracks evidence checks. Separately authorized external deliverables follow their own original authorization and scope. Neither approval grants or revokes the other.", ""])
            if citable_claims:
                lines.extend([
                    "| Pool / Suite | Comparison | Metric | Value | Evidence | Citability | Boundary |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                ])
                for c in citable_claims:
                    boundary = c["boundary_note"] or "Primary citable scope"
                    lines.append(
                        f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | **{c['value_text']}** "
                        f"| `{c['evidence_version']}` | {vocab.label('claim_status', c['status'], lang='en')} (`{c['status']}`) | {boundary} |"
                    )
            else:
                lines.append("No approved citable claims yet (new claims default to Unapproved until adjudicated).")
            lines.append("")

            if hold_claims:
                lines.extend([
                    "## 4. Citation Hold (Visible for Traceability — Do Not Cite)",
                    "",
                    "| Pool / Suite | Comparison | Metric | Original Value | Status | Reason |",
                    "| --- | --- | --- | --- | --- | --- |",
                ])
                for c in hold_claims:
                    conf = conflict_by_target.get(c["claim_id"])
                    reason = f"Open conflict `{conf['conflict_id']}`" if conf else "Cascaded from upstream revision/conflict"
                    lines.append(
                        f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | {c['value_text']} "
                        f"| **{vocab.label('claim_status', c['status'], lang='en')}** (`{c['status']}`) | {reason} |"
                    )
                lines.append("")

            lines.extend(["## 5. Batch Execution & Verification Overview", ""])
            if state["batches"]:
                lines.extend([
                    "| Batch ID | Plan ID | Execution | Verification | Config | Manifest SHA-256 |",
                    "| --- | --- | --- | --- | --- | --- |",
                ])
                for b in state["batches"]:
                    b_sum = json.loads(b.get("summary_json") or "{}")
                    d_flags = b_sum.get("drift_flags") if isinstance(b_sum, dict) else None
                    drift_tag = " ⚠ Drift" if d_flags else ""
                    lines.append(
                        f"| `{b['batch_id']}`{drift_tag} | `{b['plan_id']}` | {vocab.label('execution_status', b['execution_status'], lang='en')} "
                        f"| {vocab.label('verification_status', b['verification_status'], lang='en')} | {b['config_version']} "
                        f"| `{b['manifest_sha256'][:12]}` |"
                    )
            elif not state.get("grouped_batches"):
                lines.append("No recorded batches yet.")
            if unapproved_claims:
                lines.append(f"\n> Note: **{len(unapproved_claims)}** recorded claim(s) remain Unapproved and are excluded from Section 3.")
            lines.append("")

        lines.extend(grouped)
        lines.extend(["## 6. Planned Work & Pending Proposals", ""])
        if active_plans:
            for p in active_plans:
                kind = "Exploratory" if p["is_exploratory"] else "Formal"
                lines.append(
                    f"- `{p['plan_id']}` (v{p['version']} · {kind} · **{vocab.label('plan_status', p['status'], lang='en')}**): {p['title']}"
                )
        else:
            lines.append("- No active plans. Discussion records are listed separately." if discussions
                         else "- No active or planned specs.")
        if pending_props:
            lines.append("")
            lines.append(f"**{len(pending_props)}** pending or deferred proposal(s) (`lab review`):")
            for pr in pending_props:
                lines.append(
                    f"- `{pr['proposal_id']}` (v{pr['proposal_revision']} · {vocab.label('proposal_status', pr['status'], lang='en')}): "
                    f"{pr['title']} (scope: `{pr['grant_scope']}`)"
                )
        lines.append("")
        return _sign_generated("\n".join(lines + discussions), seq)

    # Chinese rendering (default)
    lines = [
        f"# {title}",
        "",
        f"> **项目**：{meta.get('project_name', '')} ｜ **模板包**：{ledger.profile.display_name} ｜ "
        f"**权威模式**：{auth_lbl} ｜ **台账版本**：`seq={seq}`",
        "",
        "## 一、现行主线与有效版本",
        "",
        f"- **{'当前开发计划与范围' if dev else '现行研究计划/范围'}**：{plan}",
        f"- **{'项目目标与技术架构' if dev else '现行核心目的/架构'}**：{objective}",
        f"- **{'当前测试基线' if dev else '现行冻结数据集/基线'}**：{meta.get('active_dataset') or '（尚未冻结）'}",
        f"- **{'当前验收规范' if dev else '现行冻结协议'}**：{meta.get('active_protocol') or '（尚未冻结）'}",
        "",
    ]

    if open_conflicts:
        lines.extend([
            "## 二、当前待裁决冲突（按作用域隔离，不阻塞其他模块）",
            "",
            "| 冲突编号 | 作用域 | 原有口径 | 新提交口径 | 状态 |",
            "| --- | --- | --- | --- | --- |",
        ])
        for c in open_conflicts:
            ex = json.loads(c["existing_json"])
            inc = json.loads(c["incoming_json"])
            lines.append(
                f"| `{c['conflict_id']}` | `{c['scope_key']}` | {ex.get('value_text', ex)} "
                f"| {inc.get('value_text', inc)} | **{vocab.label('conflict_status', c['status'])}** |"
            )
        lines.append("")

    if dev:
        lines.extend(_engineering_results(ledger, state, citable_claims, hold_claims, conflict_by_target, unapproved_claims))
    else:
        lines.extend(["## 三、正式可引用结论（本账本）", "", "本账本正式写作只可引用本区已核准结论。工件校验反映材料核验进度。另有独立授权的外部交付按其授权原件和范围判断，两者互不授予或撤销资格。", ""])
        if citable_claims:
            lines.extend([
                "| 题池 | 对照/臂 | 指标 | 数值 | 证据版本 | 引用状态 | 解释边界 |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ])
            for c in citable_claims:
                status_zh = vocab.label("claim_status", c["status"]) + f" (`{c['status']}`)"
                boundary = c["boundary_note"] or "正式主口径"
                lines.append(
                    f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | **{c['value_text']}** "
                    f"| `{c['evidence_version']}` | {status_zh} | {boundary} |"
                )
        else:
            lines.append("暂无已核准的正式可引用结论（所有新跑批次结论默认为「未核准」，须经核准后方可引用）。")
        lines.append("")

        if hold_claims:
            lines.extend([
                "## 四、暂缓引用结论（原口径保留追溯，严禁写作引用）",
                "",
                "| 题池 | 对照/臂 | 指标 | 原数值（追溯） | 状态 | 关联冲突/原因 |",
                "| --- | --- | --- | --- | --- | --- |",
            ])
            for c in hold_claims:
                conf = conflict_by_target.get(c["claim_id"])
                reason = f"存在待裁决冲突 `{conf['conflict_id']}`" if conf else "受上游更正或争议级联影响，待终裁"
                lines.append(
                    f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | {c['value_text']} "
                    f"| **{vocab.label('claim_status', c['status'])}** (`{c['status']}`) | {reason} |"
                )
            lines.append("")

        lines.extend(["## 五、实验批次运行与校验概况", ""])
        if state["batches"]:
            lines.extend([
                "| 批次编号 | 关联方案 | 运行状态 | 工件校验状态 | 配置版本 | 工件指纹 |",
                "| --- | --- | --- | --- | --- | --- |",
            ])
            for b in state["batches"]:
                b_sum = json.loads(b.get("summary_json") or "{}")
                d_flags = b_sum.get("drift_flags") if isinstance(b_sum, dict) else None
                drift_tag = " ⚠ 口径偏离" if d_flags else ""
                lines.append(
                    f"| `{b['batch_id']}`{drift_tag} | `{b['plan_id']}` | {vocab.label('execution_status', b['execution_status'])} "
                    f"| {vocab.label('verification_status', b['verification_status'])} | {b['config_version']} "
                    f"| `{b['manifest_sha256'][:12]}` |"
                )
        elif not state.get("grouped_batches"):
            lines.append("尚无已入账实验批次。")
        if unapproved_claims:
            lines.append(f"\n> 提示：当前另有 **{len(unapproved_claims)}** 条已登记但处于「未核准」的指标，未进入上方正式可引用表。")
        lines.append("")

    lines.extend(grouped)
    lines.extend(["## 六、待开展计划与待审事项", ""])
    if active_plans:
        for p in active_plans:
            if dev:
                kind = "探索性迭代" if p["is_exploratory"] else "正式迭代"
            else:
                kind = "探索小试" if p["is_exploratory"] else "正式计划"
            lines.append(
                f"- `{p['plan_id']}`（v{p['version']} · {kind} · **{vocab.label('plan_status', p['status'])}**）：{p['title']}"
            )
    else:
        lines.append("- 当前无已登记的执行计划。讨论成果单独列于下方。" if discussions
                     else "- 当前无进行中或待开展方案。")

    if pending_props:
        lines.append("")
        lines.append(f"待审或暂缓的提案共 **{len(pending_props)}** 条候选决策卡（使用 `lab review` 或审阅面板集中批复）：")
        for pr in pending_props:
            lines.append(
                f"- `{pr['proposal_id']}`（v{pr['proposal_revision']} · {vocab.label('proposal_status', pr['status'])}）："
                f"{pr['title']}（授权范围：`{pr['grant_scope']}`）"
            )
    lines.append("")

    return _sign_generated("\n".join(lines + discussions), seq)


def timeline_entry(ledger: ResearchLedger, etype: str, p: dict[str, Any], lang: str) -> tuple[str, str] | None:
    """One milestone policy for Markdown and replay. Use only the recorded event payload."""
    vocab = ledger.vocab
    is_en = lang == "en"
    if etype in vocab.enums["gated_event_type"]:
        type_label = decision_label(ledger, etype, lang)
        summary = p.get("title") or p.get("summary") or etype
    elif etype in ("timeline_linked", "timeline_unlinked"):
        type_label = vocab.display_label("timeline_history", p.get("edit", {}).get("operation", etype), lang=lang)
        count = len(p["batch_ids"])
        summary = f"{count} runs" if is_en else f"{count} 次运行"
    elif etype == "discussion_saved":
        type_label = "Discussion" if is_en else "讨论成果"
        summary = discussion_label(p, is_en) + " · " + discussion_text(p["title"])
    elif etype == "batch_recorded":
        if ledger.profile.profile_name == "personal-dev":
            type_label = "Test Run Recorded" if is_en else "测试批次记录"
        else:
            type_label = "Batch Recorded" if is_en else "实验批次记录"
        ex_l = vocab.label("execution_status", p["execution_status"], lang=lang)
        vf_l = vocab.label("verification_status", p["verification_status"], lang=lang)
        summary = (
            f"Batch `{p['batch_id']}` (execution: {ex_l}, verification: {vf_l})"
            if is_en
            else f"批次 `{p['batch_id']}`（运行：{ex_l}，校验：{vf_l}）"
        )
    elif etype == "failure_recorded":
        type_label = vocab.label("failure_kind", p["failure_kind"], lang=lang)
        summary = p["summary"]
    elif etype == "conflict_opened":
        type_label = "Scoped Conflict Opened" if is_en else "发现作用域冲突"
        summary = (
            f"Scope `{p['scope_key']}` conflict `{p['conflict_id']}`"
            if is_en
            else f"作用域 `{p['scope_key']}` 存在冲突 `{p['conflict_id']}`"
        )
    elif etype == "project_initialized":
        type_label = "Project Initialized" if is_en else "项目初始化"
        summary = (
            f"Initialized '{p['project_name']}' ({p['profile_name']} / {p['authority_mode']})"
            if is_en
            else f"初始化项目「{p['project_name']}」（{p['profile_name']} / {p['authority_mode']}）"
        )
    elif etype == "history_backfill":
        type_label = "History Backfill" if is_en else "历史补录"
        summary = (
            f"Backfilled doc {p['doc_id']}: {p['title']} (source: {p['source_ref']})"
            if is_en
            else f"补录至文档 {p['doc_id']}：{p['title']}（出处：{p['source_ref']}）"
        )
    elif etype in {"plan_abandoned", "conflict_resolved", "authority_migrated"}:
        labels = vocab.display_terms.get("review_milestone", {}).get(etype)
        type_label = labels[lang] if labels else DEFAULT_VOCAB.display_label("review_milestone", etype, lang=lang)
        ref = p.get("plan_id") or p.get("conflict_id") or p.get("to_mode")
        summary = " · ".join(str(x) for x in (ref, p.get("reason") or p.get("summary")) if x) or type_label
    else:
        return None
    return type_label, str(summary)


def render_timeline(ledger: ResearchLedger) -> str:
    """Deterministically render TIMELINE.md from ledger milestones (ZH or EN)."""
    state = ledger.fetch_all_state()
    meta = state["meta"]
    lang = ledger.profile.lang
    is_en = lang == "en"
    seq = meta["ledger_seq"]
    doc_tl = ledger.profile.doc_by_id("TIMELINE")
    title = doc_tl.title if doc_tl else ("Research Evolution Timeline" if is_en else "研究演进与里程碑时间线")

    if is_en:
        lines = [
            f"# {title}",
            "",
            f"> Auto-generated from ledger (`seq={seq}`). Do not hand-edit.",
            "",
            "| Seq | Timestamp | Event Type | Summary |",
            "| ---: | --- | --- | --- |",
        ]
    else:
        lines = [
            f"# {title}",
            "",
            f"> 本文件由唯一台账（`seq={seq}`）按时间顺序自动汇总，禁止手工修改。",
            "",
            "| 序号 | 发生时间 | 事件类型 | 核心摘要 |",
            "| ---: | --- | --- | --- |",
        ]

    for ev in state["events"]:
        p = json.loads(ev["payload_json"])
        etype = ev["event_type"]
        entry = timeline_entry(ledger, etype, p, lang)
        if entry is None:
            continue
        type_label, summary = entry
        summary = summary.replace("|", "&#124;").replace("\n", " ").replace("\r", " ")
        lines.append(f"| {ev['ledger_seq']} | {ev['occurred_at']} | {type_label} | {summary} |")

    lines.append("")
    return _sign_generated("\n".join(lines), seq)


def render_readme(
    ledger: ResearchLedger,
    *,
    allowed_visibilities: set[str] | frozenset[str] | None = None,
    evidence_ids: set[str] | frozenset[str] | None = None,
) -> str:
    """Deterministically render README.md navigation index with verified relative links (ZH or EN)."""
    state = ledger.fetch_all_state()
    meta = state["meta"]
    vocab = ledger.vocab
    lang = ledger.profile.lang
    is_en = lang == "en"
    seq = meta["ledger_seq"]
    doc08 = ledger.profile.doc_by_id("08")
    auth_lbl = vocab.label("authority_mode", meta.get("authority_mode", ledger.profile.authority_mode), lang=lang)

    if is_en:
        lines = [
            f"# {meta.get('project_name', 'Research Project')} · Navigation Index",
            "",
            f"> **Ledger Version**: `seq={seq}` | **Profile**: {ledger.profile.display_name} | **Authority**: {auth_lbl}",
            "",
            f"**Reading Order**: Start with [{doc08.title}]({doc08.filename}) (single active status entry point), "
            f"then review [Timeline](TIMELINE.md) and the core documents below.",
            "",
            "## Core Documents",
            "",
            "| Document | Write Rule | Link |",
            "| --- | --- | --- |",
        ]
    else:
        lines = [
            f"# {meta.get('project_name', '研究项目')} · 资料索引",
            "",
            f"> **台账版本**：`seq={seq}` ｜ **模板包**：{ledger.profile.display_name} ｜ **权威模式**：{auth_lbl}",
            "",
            f"**阅读顺序**：接手或审阅请先读 [{doc08.title}]({doc08.filename})（唯一现行状态入口），"
            f"再按时间线查看 [演进时间线](TIMELINE.md) 及下方各核心文档。",
            "",
            "## 核心文档导航",
            "",
            "| 文档 | 写入规则 | 链接 |",
            "| --- | --- | --- |",
        ]

    for doc in ledger.profile.documents:
        if doc.id == "README":
            continue
        rule_lbl = vocab.label("doc_write_rule", doc.write_rule, lang=lang)
        lines.append(f"| {doc.title} | {rule_lbl} | [{doc.filename}]({doc.filename}) |")

    appendices_dir = ledger.root / "appendices"
    if appendices_dir.exists():
        app_files = sorted(p for p in appendices_dir.rglob("*") if p.is_file())
        if app_files:
            lines.extend(["", "## Optional Appendices" if is_en else "## 已启用可选扩展材料", ""])
            for af in app_files:
                rel = af.relative_to(ledger.root).as_posix()
                lines.append(f"- [{af.name}]({rel})")

    visible_evidence = [
        ev
        for ev in state["evidence"]
        if (allowed_visibilities is None or ev["visibility"] in allowed_visibilities)
        and (evidence_ids is None or ev["evidence_id"] in evidence_ids)
    ]
    if visible_evidence:
        if is_en:
            lines.extend([
                "",
                "## Registered Read-Only Evidence",
                "",
                "| Evidence URI | Visibility | Availability | SHA-256 (prefix) |",
                "| --- | --- | --- | --- |",
            ])
        else:
            lines.extend([
                "",
                "## 已登记只读证据概览",
                "",
                "| 证据索引 | 可见性 | 跨端可达性 | SHA-256（前 12 位） |",
                "| --- | --- | --- | --- |",
            ])
        for ev in visible_evidence:
            lines.append(
                f"| `{ev['uri']}` | {vocab.label('evidence_visibility', ev['visibility'], lang=lang)} "
                f"| {vocab.label('evidence_availability', ev['availability'], lang=lang)} | `{ev['sha256'][:12]}` |"
            )

    lines.append("")
    return _sign_generated("\n".join(lines), seq)


def render_07_decision_index_block(ledger: ResearchLedger) -> str:
    """Deterministically render the auto-managed top decision index block inside 07 (ZH or EN)."""
    state = ledger.fetch_all_state()
    vocab = ledger.vocab
    lang = ledger.profile.lang
    is_en = lang == "en"
    seq = state["meta"]["ledger_seq"]

    if is_en:
        lines = [
            INDEX_START,
            f"> Auto-generated from ledger (`seq={seq}`). Do not hand-edit; decision body below is append-only.",
            "",
            "| Decision ID | Title | Event Type | Status | Supersedes | Grant Scope |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    else:
        lines = [
            INDEX_START,
            f"> 以下决策状态索引由台账（`seq={seq}`）自动刷新，严禁手工改写；下方决策正文按时间只追加留痕。",
            "",
            "| 决策编号 | 决策事项 | 事件类别 | 现行状态 | 替代旧项 | 授权范围 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]

    if state["decisions"]:
        for d in state["decisions"]:
            type_lbl = (
                decision_label(ledger, d["event_type"], lang)
                if d["event_type"] in vocab.enums["gated_event_type"]
                else d["event_type"]
            )
            status_lbl = vocab.label("decision_status", d["status"], lang=lang)
            sup = f"`{d['supersedes_id']}`" if d["supersedes_id"] else "—"
            lines.append(
                f"| `{d['decision_id']}` | {d['title']} | {type_lbl} | **{status_lbl}** | {sup} | `{d['grant_scope']}` |"
            )
    else:
        empty_msg = "No committed decisions yet" if is_en else "暂无已生效决策"
        lines.append(f"| — | {empty_msg} | — | — | — | — |")
    lines.append(INDEX_END)
    return "\n".join(lines)


def render_all_readonly_views(ledger: ResearchLedger) -> dict[str, Path]:
    """Write all deterministic read-only views (08, README, TIMELINE, 07 index block)."""
    written: dict[str, Path] = {}
    is_en = ledger.profile.lang == "en"

    doc08 = ledger.profile.doc_by_id("08")
    if doc08:
        p08 = ledger.root / doc08.filename
        p08.write_text(render_08_current_status(ledger), encoding="utf-8")
        written["08"] = p08

    doc_tl = ledger.profile.doc_by_id("TIMELINE")
    if doc_tl:
        ptl = ledger.root / doc_tl.filename
        ptl.write_text(render_timeline(ledger), encoding="utf-8")
        written["TIMELINE"] = ptl

    doc_rm = ledger.profile.doc_by_id("README")
    if doc_rm:
        prm = ledger.root / doc_rm.filename
        prm.write_text(render_readme(ledger), encoding="utf-8")
        written["README"] = prm

    doc07 = ledger.profile.doc_by_id("07")
    if doc07:
        p07 = ledger.root / doc07.filename
        index_block = render_07_decision_index_block(ledger)
        body_hdr = "## Decision Body (Append-Only)\n" if is_en else "## 决策正文（只追加留痕）\n"
        if p07.exists():
            old_text = p07.read_text(encoding="utf-8")
            if INDEX_START in old_text and INDEX_END in old_text:
                prefix = old_text[: old_text.index(INDEX_START)]
                suffix = old_text[old_text.index(INDEX_END) + len(INDEX_END) :]
                new_text = prefix + index_block + suffix
            else:
                new_text = f"# {doc07.title}\n\n{index_block}\n\n{old_text}"
        else:
            new_text = f"# {doc07.title}\n\n{index_block}\n\n{body_hdr}"
        p07.write_text(new_text, encoding="utf-8")
        written["07"] = p07

    return written
