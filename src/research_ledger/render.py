"""Deterministic read-only view renderers (08, README, TIMELINE, 07 status index)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .hashing import bytes_sha256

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


def render_08_current_status(ledger: ResearchLedger) -> str:
    """Deterministically render 08 (Current Progress) from SQLite state. Never blocked by local conflicts."""
    state = ledger.fetch_all_state()
    meta = state["meta"]
    vocab = ledger.vocab
    seq = meta["ledger_seq"]
    doc08 = ledger.profile.doc_by_id("08")
    title = doc08.title if doc08 else "当前研究进度"

    open_conflicts = [c for c in state["conflicts"] if c["status"] == "open"]
    conflict_by_target = {c["target_id"]: c for c in open_conflicts}

    lines: list[str] = [
        f"# {title}",
        "",
        f"> **项目**：{meta.get('project_name', '')} ｜ **模板包**：{ledger.profile.display_name} ｜ "
        f"**权威模式**：{vocab.label('authority_mode', meta.get('authority_mode', ledger.profile.authority_mode))} ｜ "
        f"**台账版本**：`seq={seq}`",
        "",
        "## 一、现行主线与有效版本",
        "",
        f"- **现行研究计划/范围**：{meta.get('active_plan', '（待补充）')}",
        f"- **现行核心目的/架构**：{meta.get('active_objective', '（待补充）')}",
        f"- **现行冻结数据集/基线**：{meta.get('active_dataset') or '（尚未冻结）'}",
        f"- **现行冻结协议**：{meta.get('active_protocol') or '（尚未冻结）'}",
        "",
    ]

    # Top Open Conflicts Banner (scoped isolation: transparent without blocking 08)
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

    # Citable Claims (STRICT whitelist: only citable & citable_restricted)
    citable_claims = [c for c in state["claims"] if c["status"] in ("citable", "citable_restricted")]
    hold_claims = [c for c in state["claims"] if c["status"] == "citation_hold"]
    unapproved_claims = [c for c in state["claims"] if c["status"] == "unapproved"]

    lines.extend([
        "## 三、正式可引用结论（写作唯一准入区）",
        "",
    ])
    if citable_claims:
        lines.extend([
            "| 题池 | 对照/臂 | 指标 | 数值 | 证据版本 | 引用状态 | 解释边界 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for c in citable_claims:
            status_zh = vocab.label("claim_status", c["status"])
            boundary = c["boundary_note"] or "正式主口径"
            lines.append(
                f"| {c['pool_id']} | {c['comparison_id']} | {c['metric_name']} | **{c['value_text']}** "
                f"| `{c['evidence_version']}` | {status_zh} | {boundary} |"
            )
    else:
        lines.append("暂无已核准的正式可引用结论（所有新跑批次结论默认为「未核准」，须经核准后方可引用）。")
    lines.append("")

    # Citation Hold Claims (visible for trace, explicitly blocked from citation)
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
                f"| **{vocab.label('claim_status', c['status'])}** | {reason} |"
            )
        lines.append("")

    # Batches overview (Execution + Verification ONLY — separated from citability)
    lines.extend([
        "## 五、实验批次运行与校验概况",
        "",
    ])
    if state["batches"]:
        lines.extend([
            "| 批次编号 | 关联方案 | 运行状态 | 工件校验状态 | 配置版本 | 工件指纹 |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for b in state["batches"]:
            lines.append(
                f"| `{b['batch_id']}` | `{b['plan_id']}` | {vocab.label('execution_status', b['execution_status'])} "
                f"| {vocab.label('verification_status', b['verification_status'])} | {b['config_version']} "
                f"| `{b['manifest_sha256'][:12]}` |"
            )
    else:
        lines.append("尚无已入账实验批次。")
    if unapproved_claims:
        lines.append(f"\n> 提示：当前另有 **{len(unapproved_claims)}** 条已登记但处于「未核准」的指标，未进入上方正式可引用表。")
    lines.append("")

    # Active Plans & Pending Proposals
    active_plans = [p for p in state["plans"] if p["status"] in ("draft", "frozen", "running")]
    pending_props = [p for p in state["proposals"] if p["status"] in ("pending", "deferred")]
    lines.extend(["## 六、待开展计划与待审事项", ""])
    if active_plans:
        for p in active_plans:
            kind = "探索小试" if p["is_exploratory"] else "正式计划"
            lines.append(
                f"- `{p['plan_id']}`（v{p['version']} · {kind} · **{vocab.label('plan_status', p['status'])}**）：{p['title']}"
            )
    else:
        lines.append("- 当前无进行中或待开展方案。")

    if pending_props:
        lines.append("")
        lines.append(f"当前待审队列有 **{len(pending_props)}** 条候选决策卡（使用 `lab review` 或审阅面板集中批复）：")
        for pr in pending_props:
            lines.append(
                f"- `{pr['proposal_id']}`（v{pr['proposal_revision']} · {vocab.label('proposal_status', pr['status'])}）："
                f"{pr['title']}（授权范围：`{pr['grant_scope']}`）"
            )
    lines.append("")

    return _sign_generated("\n".join(lines), seq)


def render_timeline(ledger: ResearchLedger) -> str:
    """Deterministically render TIMELINE.md from ledger milestones (05/06/07/decisions)."""
    state = ledger.fetch_all_state()
    meta = state["meta"]
    vocab = ledger.vocab
    seq = meta["ledger_seq"]
    doc_tl = ledger.profile.doc_by_id("TIMELINE")
    title = doc_tl.title if doc_tl else "研究演进与里程碑时间线"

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
        if etype in vocab.enums["gated_event_type"]:
            type_label = vocab.label("gated_event_type", etype)
            summary = p.get("title") or p.get("summary") or etype
        elif etype == "batch_recorded":
            type_label = "实验批次记录"
            summary = (
                f"批次 `{p['batch_id']}`（运行：{vocab.label('execution_status', p['execution_status'])}，"
                f"校验：{vocab.label('verification_status', p['verification_status'])}）"
            )
        elif etype == "failure_recorded":
            type_label = vocab.label("failure_kind", p["failure_kind"])
            summary = p["summary"]
        elif etype == "conflict_opened":
            type_label = "发现作用域冲突"
            summary = f"作用域 `{p['scope_key']}` 存在冲突 `{p['conflict_id']}`"
        elif etype == "project_initialized":
            type_label = "项目初始化"
            summary = f"初始化项目「{p['project_name']}」（{p['profile_name']} / {p['authority_mode']}）"
        elif etype == "history_backfill":
            type_label = "历史补录"
            summary = f"补录至文档 {p['doc_id']}：{p['title']}（出处：{p['source_ref']}）"
        else:
            continue
        lines.append(f"| {ev['ledger_seq']} | {ev['occurred_at']} | {type_label} | {summary} |")

    lines.append("")
    return _sign_generated("\n".join(lines), seq)


def render_readme(ledger: ResearchLedger) -> str:
    """Deterministically render README.md navigation index with verified relative links."""
    state = ledger.fetch_all_state()
    meta = state["meta"]
    vocab = ledger.vocab
    seq = meta["ledger_seq"]
    doc08 = ledger.profile.doc_by_id("08")

    lines = [
        f"# {meta.get('project_name', '研究项目')} · 资料索引",
        "",
        f"> **台账版本**：`seq={seq}` ｜ **模板包**：{ledger.profile.display_name} ｜ "
        f"**权威模式**：{vocab.label('authority_mode', meta.get('authority_mode', ledger.profile.authority_mode))}",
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
        rule_zh = vocab.label("doc_write_rule", doc.write_rule)
        lines.append(f"| {doc.title} | {rule_zh} | [{doc.filename}]({doc.filename}) |")

    # Optional appendices auto-discovered from appendices/
    appendices_dir = ledger.root / "appendices"
    if appendices_dir.exists():
        app_files = sorted(p for p in appendices_dir.rglob("*") if p.is_file())
        if app_files:
            lines.extend(["", "## 已启用可选扩展材料", ""])
            for af in app_files:
                rel = af.relative_to(ledger.root).as_posix()
                lines.append(f"- [{af.name}]({rel})")

    # Evidence registry summary
    if state["evidence"]:
        lines.extend([
            "",
            "## 已登记只读证据概览",
            "",
            "| 证据索引 | 可见性 | 跨端可达性 | SHA-256（前 12 位） |",
            "| --- | --- | --- | --- |",
        ])
        for ev in state["evidence"]:
            lines.append(
                f"| `{ev['uri']}` | {vocab.label('evidence_visibility', ev['visibility'])} "
                f"| {vocab.label('evidence_availability', ev['availability'])} | `{ev['sha256'][:12]}` |"
            )

    lines.append("")
    return _sign_generated("\n".join(lines), seq)


def render_07_decision_index_block(ledger: ResearchLedger) -> str:
    """Deterministically render the auto-managed top decision index block inside 07."""
    state = ledger.fetch_all_state()
    vocab = ledger.vocab
    seq = state["meta"]["ledger_seq"]
    lines = [
        INDEX_START,
        f"> 以下决策状态索引由台账（`seq={seq}`）自动刷新，严禁手工改写；下方决策正文按时间只追加留痕。",
        "",
        "| 决策编号 | 决策事项 | 事件类别 | 现行状态 | 替代旧项 | 授权范围 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    if state["decisions"]:
        for d in state["decisions"]:
            type_zh = vocab.label("gated_event_type", d["event_type"]) if d["event_type"] in vocab.enums["gated_event_type"] else d["event_type"]
            status_zh = vocab.label("decision_status", d["status"])
            sup = f"`{d['supersedes_id']}`" if d["supersedes_id"] else "—"
            lines.append(
                f"| `{d['decision_id']}` | {d['title']} | {type_zh} | **{status_zh}** | {sup} | `{d['grant_scope']}` |"
            )
    else:
        lines.append("| — | 暂无已生效决策 | — | — | — | — |")
    lines.append(INDEX_END)
    return "\n".join(lines)


def render_all_readonly_views(ledger: ResearchLedger) -> dict[str, Path]:
    """Write all deterministic read-only views (08, README, TIMELINE, 07 index block)."""
    written: dict[str, Path] = {}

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
        if p07.exists():
            old_text = p07.read_text(encoding="utf-8")
            if INDEX_START in old_text and INDEX_END in old_text:
                prefix = old_text[: old_text.index(INDEX_START)]
                suffix = old_text[old_text.index(INDEX_END) + len(INDEX_END) :]
                new_text = prefix + index_block + suffix
            else:
                new_text = f"# {doc07.title}\n\n{index_block}\n\n{old_text}"
        else:
            new_text = f"# {doc07.title}\n\n{index_block}\n\n## 决策正文（只追加留痕）\n"
        p07.write_text(new_text, encoding="utf-8")
        written["07"] = p07

    return written
