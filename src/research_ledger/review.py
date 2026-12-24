"""Research Review (Optional Read-Only Extension) — Cross-file, cross-stage ledger review engine.

Strict module boundaries (Section 10):
- Depends ONLY on Research Ledger Core (`db.py`, `evidence_store.py`, `render.py`, `profiles.py`).
- NEVER imports `notes.py`, NEVER reads `notes/`, and NEVER requires Field Notes to be installed.
- Strictly read-only: NEVER writes to SQLite, events, proposals, or workspace files, and exposes
  zero approval or mutation actions.
- Respects role visibility (`ROLE_ALLOWED_VISIBILITY`) and authoritative ledger order (`ledger_seq`).
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .errors import EvidenceSecurityError, LedgerError, PermissionDeniedError, ValidationError
from .evidence_store import ROLE_ALLOWED_VISIBILITY, EvidenceStore
from .hashing import ensure_within_root
from .render import timeline_entry
from .vocab import DEFAULT_VOCAB

_RECORD_EVENTS = {"batch_recorded", "failure_recorded", "history_backfill", "timeline_linked", "timeline_unlinked"}

_META_SUMMARY_SKIP_KEYS = frozenset({"evidence_uris", "client_claimed_verification_status"})
# P1-1: descriptive/result/operator keys in free-form summary_json are NOT experimental parameters
_NON_PARAM_SUMMARY_KEYS = frozenset(
    {
        "run_name",
        "title",
        "name",
        "label",
        "note",
        "notes",
        "summary",
        "result",
        "results",
        "actor",
        "operator",
        "validation_scope",
        "validation_note",
        "timeline_group",
        "author",
    }
)


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return default
    try:
        return json.loads(str(raw))
    except Exception:
        return default


def _allowed_visibilities(role: str) -> frozenset[str]:
    if role not in ROLE_ALLOWED_VISIBILITY:
        raise PermissionDeniedError(f"未知客户端角色：{role}")
    return ROLE_ALLOWED_VISIBILITY[role]


def _doc_ref_optional(ledger: ResearchLedger, doc_id: str, *, record_id: str | None = None) -> dict[str, Any] | None:
    """Resolve a profile-whitelisted doc ref; return None if this profile does not define `doc_id` (e.g. personal_dev)."""
    doc = ledger.profile.doc_by_id(doc_id)
    if doc is None:
        return None
    return {
        "kind": "doc",
        "doc_id": doc.id,
        "filename": doc.filename,
        "title": doc.title,
        "write_rule": doc.write_rule,
        "record_id": record_id,
    }


def _doc_ref(ledger: ResearchLedger, doc_id: str, *, record_id: str | None = None) -> dict[str, Any] | None:
    return _doc_ref_optional(ledger, doc_id, record_id=record_id)


def _collect_doc_refs(
    ledger: ResearchLedger, specs: list[tuple[str, str | None]]
) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for doc_id, rec_id in specs:
        r = _doc_ref_optional(ledger, doc_id, record_id=rec_id)
        if r is not None:
            refs.append(r)
    return refs


def _profile_support_info(ledger: ResearchLedger, ui_lang: str) -> dict[str, Any]:
    pname = str(ledger.profile.profile_name or "")
    supported = pname in ("academic-research", "academic_research")
    notice = ""
    if not supported:
        notice = (
            f"Current profile '{pname}' differs from 'academic-research' (some 02-08 documents may be absent or have different semantics); only profile-whitelisted sources are linked."
            if ui_lang == "en"
            else f"当前项目模板为「{pname}」（非 academic-research，02～08 文档结构与语义不同）；仅链接模板白名单内实际存在的原文。"
        )
    return {"profile_name": pname, "profile_supported": supported, "profile_notice": notice}


def _vocab_label(ledger: ResearchLedger, domain: str, value: str, lang: str) -> str:
    """Resolve authoritative core enum label; unknown codes keep raw value and are flagged unrecognized."""
    raw = str(value or "")
    if domain in ledger.vocab.enums and raw in ledger.vocab.enums[domain]:
        return ledger.vocab.label(domain, raw, lang=lang)
    return f"{raw} (unrecognized)" if lang == "en" else f"{raw}（未识别）"


def _display_label(ledger: ResearchLedger, domain: str, key: str, lang: str) -> str:
    """Resolve read-only display label from project vocab, falling back to packaged DEFAULT_VOCAB ONLY for display_terms."""
    raw = str(key or "")
    if domain in ledger.vocab.display_terms and raw in ledger.vocab.display_terms[domain]:
        return ledger.vocab.display_label(domain, raw, lang=lang)
    if domain in DEFAULT_VOCAB.display_terms and raw in DEFAULT_VOCAB.display_terms[domain]:
        return DEFAULT_VOCAB.display_label(domain, raw, lang=lang)
    return f"{raw} (unrecognized)" if lang == "en" else f"{raw}（未识别）"


def _compute_linked_plan_ids(
    plans: list[dict[str, Any]],
    approved_plan_ids: set[str],
) -> set[str]:
    """Shared read-only plan linkage query used by both Roadmap and Experiments (P1-2).

    A plan is linked iff it was explicitly approved (`approve_experiment_plan`) OR its `derived_from`
    ancestor chain terminates at an explicitly approved plan (with cycle protection).
    """
    plans_by_id = {str(p["plan_id"]): p for p in plans}
    memo: dict[str, bool] = {}

    def _is_linked(pid: str, visiting: set[str]) -> bool:
        if pid in memo:
            return memo[pid]
        if pid in approved_plan_ids:
            memo[pid] = True
            return True
        plan_row = plans_by_id.get(pid)
        if not plan_row:
            memo[pid] = False
            return False
        parent_pid = str(plan_row.get("derived_from") or "")
        if not parent_pid or parent_pid not in plans_by_id:
            memo[pid] = False
            return False
        if pid in visiting:
            return False
        res = _is_linked(parent_pid, visiting | {pid})
        memo[pid] = res
        return res

    linked: set[str] = set()
    for p in plans:
        pid = str(p["plan_id"])
        if _is_linked(pid, set()):
            linked.add(pid)
    return linked


def _extract_batch_summary(batch_summary: dict[str, Any]) -> dict[str, Any]:
    """Return raw batch summary key/value pairs excluding internal meta keys."""
    if not isinstance(batch_summary, dict):
        return {}
    return {k: v for k, v in batch_summary.items() if k not in _META_SUMMARY_SKIP_KEYS}


def _extract_model_params(batch_summary: dict[str, Any]) -> dict[str, Any]:
    """Extract candidate run/config summary items, excluding descriptive/result/operator keys (P1-1)."""
    if not isinstance(batch_summary, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in batch_summary.items():
        if k in _META_SUMMARY_SKIP_KEYS or k in _NON_PARAM_SUMMARY_KEYS:
            continue
        out[k] = v
    return out


def _extract_run_name_with_source(batch_summary: dict[str, Any]) -> tuple[str, str]:
    """Return (aux_name, source_key) from summary_json if explicitly present; primary ID remains batch_id."""
    if not isinstance(batch_summary, dict):
        return "", ""
    for key in ("run_name", "title", "name", "label"):
        val = batch_summary.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip(), f"summary.{key}"
    return "", ""


def _evaluate_freeze_baseline_usage(
    ledger: ResearchLedger,
    ds: str,
    pr: str,
    active_ds: str,
    active_pr: str,
    *,
    ui_lang: str,
) -> dict[str, Any]:
    """Independently check dataset_ref and protocol_ref against 08 active pointers using display_terms.

    Strictly separates 'is this decision still valid' from 'is this version currently in use'.
    """
    is_en = ui_lang == "en"
    has_ds = bool(ds)
    has_pr = bool(pr)
    has_active_ds = bool(active_ds)
    has_active_pr = bool(active_pr)

    ds_state: str | None = None
    if has_ds:
        if not has_active_ds:
            ds_state = "unconfirmed"
        elif ds == active_ds:
            ds_state = "in_use"
        else:
            ds_state = "historical"

    pr_state: str | None = None
    if has_pr:
        if not has_active_pr:
            pr_state = "unconfirmed"
        elif pr == active_pr:
            pr_state = "in_use"
        else:
            pr_state = "historical"

    ds_item_lbl = _display_label(ledger, "review_baseline_item", ds_state, ui_lang) if ds_state else None
    pr_item_lbl = _display_label(ledger, "review_baseline_item", pr_state, ui_lang) if pr_state else None

    active_items: list[str] = []
    if ds_state == "in_use":
        active_items.append("dataset")
    if pr_state == "in_use":
        active_items.append("protocol")

    if not has_ds and not has_pr:
        status = "unconfirmed"
        label = _display_label(ledger, "review_baseline_usage", status, ui_lang)
        return {
            "baseline_usage_status": status,
            "baseline_usage_label": label,
            "dataset_in_use": False,
            "protocol_in_use": False,
            "dataset_usage_state": None,
            "protocol_usage_state": None,
            "dataset_usage_label": None,
            "protocol_usage_label": None,
            "active_items": [],
            "is_current_baseline": False,
        }

    # Both dataset and protocol were frozen together
    if has_ds and has_pr:
        if ds_state == "in_use" and pr_state == "in_use":
            status = "current_baseline"
            label = _display_label(ledger, "review_baseline_usage", status, ui_lang)
        elif ds_state == "in_use":
            status = "partial_dataset_only"
            base_lbl = _display_label(ledger, "review_baseline_usage", status, ui_lang)
            label = f"{base_lbl} (Protocol: {pr_item_lbl})" if is_en else f"{base_lbl}（协议：{pr_item_lbl}）"
        elif pr_state == "in_use":
            status = "partial_protocol_only"
            base_lbl = _display_label(ledger, "review_baseline_usage", status, ui_lang)
            label = f"{base_lbl} (Dataset: {ds_item_lbl})" if is_en else f"{base_lbl}（数据集：{ds_item_lbl}）"
        elif ds_state == "historical" and pr_state == "historical":
            status = "historical_version"
            label = _display_label(ledger, "review_baseline_usage", status, ui_lang)
        elif ds_state == "unconfirmed" and pr_state == "unconfirmed":
            status = "unconfirmed"
            label = _display_label(ledger, "review_baseline_usage", status, ui_lang)
        else:
            status = "unconfirmed"
            base_lbl = _display_label(ledger, "review_baseline_usage", status, ui_lang)
            label = (
                f"{base_lbl} (Dataset: {ds_item_lbl}, Protocol: {pr_item_lbl})"
                if is_en
                else f"{base_lbl}（数据集：{ds_item_lbl}，协议：{pr_item_lbl}）"
            )
    elif has_ds:
        if ds_state == "in_use":
            status = "current_dataset"
        elif ds_state == "historical":
            status = "historical_version"
        else:
            status = "unconfirmed"
        label = _display_label(ledger, "review_baseline_usage", status, ui_lang)
    else:
        if pr_state == "in_use":
            status = "current_protocol"
        elif pr_state == "historical":
            status = "historical_version"
        else:
            status = "unconfirmed"
        label = _display_label(ledger, "review_baseline_usage", status, ui_lang)

    return {
        "baseline_usage_status": status,
        "baseline_usage_label": label,
        "dataset_in_use": ds_state == "in_use",
        "protocol_in_use": pr_state == "in_use",
        "dataset_usage_state": ds_state,
        "protocol_usage_state": pr_state,
        "dataset_usage_label": ds_item_lbl,
        "protocol_usage_label": pr_item_lbl,
        "active_items": active_items,
        "is_current_baseline": status in ("current_baseline", "current_dataset", "current_protocol"),
    }


# ----------------------------------------------------------------------
# View 1: Research Roadmap Evolution Graph (研究路线演进图)
# ----------------------------------------------------------------------


def build_roadmap_view(
    ledger: ResearchLedger,
    *,
    role: str = "human_approver",
    lang: str | None = None,
) -> dict[str, Any]:
    """Build View 1: explicit research route branches from 00/01/04/05/06/07 aligned with 08.

    Strict anti-inference rule:
    - Only connects nodes via explicitly recorded links (`derived_from`, `supersedes_plan_id`,
      `supersedes_id`, `approve_experiment_plan` decision, `batch.plan_id`, `failure.batch_id`).
    - Plans/experiments/failures lacking an explicit recorded route parent are placed under
      `unlinked` ("未关联"). NEVER infers causality from chronological ordering.
    """
    allowed_vis = _allowed_visibilities(role)
    ui_lang = "en" if str(lang or ledger.profile.lang or "zh").lower().startswith("en") else "zh"
    state = ledger.fetch_all_state()
    meta = state["meta"]
    events = state["events"]
    plans = state["plans"]
    batches = state["batches"]
    claims = state["claims"]
    failures = state["failures"]
    decisions = state["decisions"]
    conflicts = state["conflicts"]
    evidence = [e for e in state["evidence"] if e["visibility"] in allowed_vis]
    evidence_by_uri = {e["uri"]: e for e in evidence}
    evidence_by_id = {e["evidence_id"]: e for e in evidence}

    # Index events by event_id & collect explicit plan approval / objective shift events
    event_by_id: dict[str, dict[str, Any]] = {}
    init_event: dict[str, Any] | None = None
    objective_events: list[dict[str, Any]] = []
    freeze_events: list[dict[str, Any]] = []
    plan_approval_event: dict[str, dict[str, Any]] = {}
    plan_abandon_event: dict[str, dict[str, Any]] = {}
    plan_draft_event: dict[str, dict[str, Any]] = {}

    for ev in events:
        payload = _safe_json_loads(ev["payload_json"], {})
        enriched = {**ev, "payload": payload}
        event_by_id[ev["event_id"]] = enriched
        et = ev["event_type"]
        if et == "project_initialized" and init_event is None:
            init_event = enriched
        elif et == "change_active_objective":
            objective_events.append(enriched)
        elif et == "activate_dataset_or_protocol":
            freeze_events.append(enriched)
        elif et == "approve_experiment_plan":
            pid = str(payload.get("plan_id") or "")
            if pid:
                plan_approval_event[pid] = enriched
        elif et == "plan_abandoned":
            pid = str(payload.get("plan_id") or "")
            if pid:
                plan_abandon_event[pid] = enriched
        elif et == "plan_draft_upserted":
            pid = str(payload.get("plan_id") or "")
            if pid and pid not in plan_draft_event:
                plan_draft_event[pid] = enriched

    decision_by_event_id = {d["event_id"]: d for d in decisions}
    batches_by_plan: dict[str, list[dict[str, Any]]] = {}
    for b in batches:
        batches_by_plan.setdefault(b["plan_id"], []).append(b)
    claims_by_batch: dict[str, list[dict[str, Any]]] = {}
    claim_to_batch: dict[str, str] = {}
    for c in claims:
        claims_by_batch.setdefault(c["batch_id"], []).append(c)
        claim_to_batch[str(c["claim_id"])] = str(c["batch_id"])
    failures_by_batch: dict[str, list[dict[str, Any]]] = {}
    for f in failures:
        eff_bid = str(f.get("batch_id") or claim_to_batch.get(str(f.get("claim_id") or ""), ""))
        if eff_bid:
            failures_by_batch.setdefault(eff_bid, []).append(f)

    # Current mainline summary strictly aligned with 08
    active_plans = [p for p in plans if p["status"] in ("draft", "frozen", "running")]
    citable_claims = [c for c in claims if c["status"] in ("citable", "citable_restricted")]
    hold_claims = [c for c in claims if c["status"] == "citation_hold"]
    open_conflicts = [c for c in conflicts if c["status"] == "open"]

    mainline = {
        "project_name": meta.get("project_name", ""),
        "ledger_seq": int(meta.get("ledger_seq", 0)),
        "authority_mode": meta.get("authority_mode", ledger.profile.authority_mode),
        "authority_label": _vocab_label(
            ledger, "authority_mode", meta.get("authority_mode", ledger.profile.authority_mode), ui_lang
        ),
        "active_objective": meta.get("active_objective", ""),
        "active_plan": meta.get("active_plan", ""),
        "active_dataset": meta.get("active_dataset", ""),
        "active_protocol": meta.get("active_protocol", ""),
        "active_plan_ids": [p["plan_id"] for p in active_plans],
        "citable_claim_count": len(citable_claims),
        "citation_hold_count": len(hold_claims),
        "open_conflict_count": len(open_conflicts),
        "source_ref": _doc_ref(ledger, "08"),
    }

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    # 1. Root node (00/01 initial research question & plan — P0-6: NEVER backfill missing initial summary with current active_objective/plan!)
    root_id = "root:project"
    init_p = init_event["payload"] if init_event else {}
    init_obj = str(init_p.get("objective_summary") or "").strip()
    init_plan = str(init_p.get("plan_summary") or "").strip()
    root_status = "active" if not objective_events else "superseded"
    nodes.append(
        {
            "id": root_id,
            "kind": "root_objective",
            "kind_label": _display_label(ledger, "review_node", "root_objective", ui_lang),
            "title": init_p.get("project_name") or meta.get("project_name") or _display_label(ledger, "review_node", "root_objective", ui_lang),
            "subtitle": init_obj,
            "plan_summary": init_plan,
            "status": root_status,
            "status_label": _vocab_label(ledger, "decision_status", root_status, ui_lang),
            "is_mainline": not objective_events,
            "ledger_seq": int(init_event["ledger_seq"]) if init_event else 0,
            "occurred_at": init_event["occurred_at"] if init_event else "",
            "source_refs": _collect_doc_refs(ledger, [("00", None), ("01", None)]),
            "details": {
                "initial_objective": init_obj,
                "initial_plan": init_plan,
            },
        }
    )

    # 2. Objective / direction shifts (explicit `change_active_objective` decisions from 07 -> 00/01)
    prev_obj_node_id = root_id
    prev_objective_text = init_obj
    prev_plan_text = init_plan
    obj_node_by_decision_id: dict[str, str] = {}
    obj_title_by_node_id: dict[str, str] = {root_id: nodes[0]["title"]}
    for idx, ev in enumerate(objective_events):
        dec = decision_by_event_id.get(ev["event_id"])
        p = ev["payload"]
        nid = f"objective:{dec['decision_id'] if dec else ev['event_id']}"
        is_latest = idx == len(objective_events) - 1
        sup_dec_id = (dec.get("supersedes_id") if dec else None) or p.get("supersedes_decision_id")
        parent_id = obj_node_by_decision_id.get(str(sup_dec_id), prev_obj_node_id) if sup_dec_id else prev_obj_node_id
        dec_status = dec["status"] if dec else ("active" if is_latest else "superseded")
        new_obj_text = str(p.get("objective_summary") or "")
        new_plan_text = str(p.get("plan_summary") or "")
        node_title = p.get("title") or (dec["title"] if dec else _display_label(ledger, "review_node", "objective_shift", ui_lang))
        obj_title_by_node_id[nid] = node_title
        nodes.append(
            {
                "id": nid,
                "kind": "objective_shift",
                "kind_label": _display_label(ledger, "review_node", "objective_shift", ui_lang),
                "title": node_title,
                "subtitle": new_obj_text or new_plan_text or "",
                "status": dec_status,
                "status_label": _vocab_label(ledger, "decision_status", dec_status, ui_lang),
                "is_mainline": is_latest,
                "ledger_seq": int(ev["ledger_seq"]),
                "occurred_at": ev["occurred_at"],
                "decision_id": dec["decision_id"] if dec else None,
                "receipt_id": dec["receipt_id"] if dec else ev.get("approval_receipt_id"),
                "grant_scope": p.get("grant_scope", ""),
                "source_refs": _collect_doc_refs(
                    ledger,
                    [("07", dec["decision_id"] if dec else ev["event_id"]), ("01", None), ("00", None)],
                ),
                "details": {
                    "previous_objective": prev_objective_text,
                    "previous_plan": prev_plan_text,
                    "objective_summary": new_obj_text,
                    "plan_summary": new_plan_text,
                    "summary": p.get("summary") or (dec["summary"] if dec else ""),
                    "actor": ev["actor"],
                },
            }
        )
        if new_obj_text:
            prev_objective_text = new_obj_text
        if new_plan_text:
            prev_plan_text = new_plan_text
        edges.append(
            {
                "from": parent_id,
                "to": nid,
                "relation": "objective_shift",
                "label": _display_label(ledger, "review_relation", "objective_shift", ui_lang),
            }
        )
        if dec:
            obj_node_by_decision_id[dec["decision_id"]] = nid
        prev_obj_node_id = nid

    # Track which objective node was active at any ledger_seq (context metadata ONLY, never a derivation edge!)
    def _active_objective_node_at(seq: int) -> str:
        chosen = root_id
        for ev in objective_events:
            if int(ev["ledger_seq"]) <= seq:
                dec = decision_by_event_id.get(ev["event_id"])
                chosen = f"objective:{dec['decision_id'] if dec else ev['event_id']}"
        return chosen

    # 3. Dataset / protocol freezes (03 / 07)
    freeze_node_by_dec: dict[str, str] = {}
    active_ds_08 = str(meta.get("active_dataset") or "")
    active_pr_08 = str(meta.get("active_protocol") or "")
    for ev in freeze_events:
        dec = decision_by_event_id.get(ev["event_id"])
        p = ev["payload"]
        nid = f"freeze:{dec['decision_id'] if dec else ev['event_id']}"
        ds = str(p.get("dataset_ref") or "")
        pr = str(p.get("protocol_ref") or "")
        usage = _evaluate_freeze_baseline_usage(ledger, ds, pr, active_ds_08, active_pr_08, ui_lang=ui_lang)
        dec_status = dec["status"] if dec else "active"
        dec_status_label = _vocab_label(ledger, "decision_status", dec_status, ui_lang)
        ctx_obj_id = _active_objective_node_at(int(ev["ledger_seq"]))
        nodes.append(
            {
                "id": nid,
                "kind": "dataset_protocol_freeze",
                "kind_label": _display_label(ledger, "review_node", "dataset_protocol_freeze", ui_lang),
                "title": p.get("title") or (dec["title"] if dec else _display_label(ledger, "review_node", "dataset_protocol_freeze", ui_lang)),
                "subtitle": " · ".join(x for x in (ds, pr) if x),
                "status": dec_status,
                "status_label": usage["baseline_usage_label"],
                "decision_status": dec_status,
                "decision_status_label": dec_status_label,
                "baseline_usage_status": usage["baseline_usage_status"],
                "baseline_usage_label": usage["baseline_usage_label"],
                "dataset_in_use": usage["dataset_in_use"],
                "protocol_in_use": usage["protocol_in_use"],
                "dataset_usage_state": usage["dataset_usage_state"],
                "protocol_usage_state": usage["protocol_usage_state"],
                "dataset_usage_label": usage["dataset_usage_label"],
                "protocol_usage_label": usage["protocol_usage_label"],
                "active_items": usage["active_items"],
                "is_mainline": usage["is_current_baseline"],
                "context_objective_id": ctx_obj_id,
                "context_objective_title": obj_title_by_node_id.get(ctx_obj_id, ""),
                "ledger_seq": int(ev["ledger_seq"]),
                "occurred_at": ev["occurred_at"],
                "decision_id": dec["decision_id"] if dec else None,
                "receipt_id": dec["receipt_id"] if dec else ev.get("approval_receipt_id"),
                "source_refs": _collect_doc_refs(
                    ledger,
                    [("07", dec["decision_id"] if dec else ev["event_id"]), ("03", None)],
                ),
                "details": {
                    "dataset_ref": ds,
                    "protocol_ref": pr,
                    "summary": p.get("summary") or (dec["summary"] if dec else ""),
                    "grant_scope": p.get("grant_scope", ""),
                },
            }
        )
        sup_dec = (dec.get("supersedes_id") if dec else None) or p.get("supersedes_decision_id")
        if sup_dec and str(sup_dec) in freeze_node_by_dec:
            edges.append(
                {
                    "from": freeze_node_by_dec[str(sup_dec)],
                    "to": nid,
                    "relation": "supersedes",
                    "label": _display_label(ledger, "review_relation", "supersedes", ui_lang),
                }
            )
        if dec:
            freeze_node_by_dec[dec["decision_id"]] = nid

    # 4. Experiment Plans (04) + Linked Batches (05) + Failures (06) — P1-2 shared linkage + P0-5 no invented plan mainline!
    plans_by_id = {p["plan_id"]: p for p in plans}
    unlinked_plans: list[dict[str, Any]] = []
    linked_plan_ids = _compute_linked_plan_ids(plans, set(plan_approval_event.keys()))

    def _build_plan_node(p: dict[str, Any], *, is_unlinked: bool) -> dict[str, Any]:
        pid = p["plan_id"]
        app_ev = plan_approval_event.get(pid)
        abn_ev = plan_abandon_event.get(pid)
        drf_ev = plan_draft_event.get(pid)
        dec = decision_by_event_id.get(app_ev["event_id"]) if app_ev else None

        p_batches = batches_by_plan.get(pid, [])
        batch_items: list[dict[str, Any]] = []
        ev_refs: list[dict[str, Any]] = []
        seen_ev_uris: set[str] = set()
        plan_failures: list[dict[str, Any]] = []

        # Plan-level abandonment failure
        abn_fail_id = f"fail-abn-{pid}"
        for f in failures:
            if f["failure_id"] == abn_fail_id or (abn_ev and f["failure_id"] == abn_ev["payload"].get("failure_id")):
                plan_failures.append(
                    {
                        "failure_id": f["failure_id"],
                        "failure_kind": f["failure_kind"],
                        "failure_kind_label": _vocab_label(ledger, "failure_kind", f["failure_kind"], ui_lang),
                        "summary": f["summary"],
                        "root_cause": f["root_cause"],
                        "source_ref": _doc_ref(ledger, "06", record_id=f["failure_id"]),
                    }
                )

        for b in p_batches:
            b_claims = claims_by_batch.get(b["batch_id"], [])
            b_fails = failures_by_batch.get(b["batch_id"], [])
            b_summary = _safe_json_loads(b["summary_json"], {})
            for uri in b_summary.get("evidence_uris") or []:
                ev_row = evidence_by_uri.get(str(uri))
                if ev_row and ev_row["uri"] not in seen_ev_uris:
                    seen_ev_uris.add(ev_row["uri"])
                    ev_refs.append(
                        {
                            "kind": "evidence",
                            "uri": ev_row["uri"],
                            "evidence_id": ev_row["evidence_id"],
                            "availability": ev_row["availability"],
                            "visibility": ev_row["visibility"],
                        }
                    )
            for c in b_claims:
                ev_ver = str(c.get("evidence_version") or "")
                ev_row = evidence_by_uri.get(ev_ver) or evidence_by_id.get(ev_ver.replace("ev://", ""))
                if ev_row and ev_row["uri"] not in seen_ev_uris:
                    seen_ev_uris.add(ev_row["uri"])
                    ev_refs.append(
                        {
                            "kind": "evidence",
                            "uri": ev_row["uri"],
                            "evidence_id": ev_row["evidence_id"],
                            "availability": ev_row["availability"],
                            "visibility": ev_row["visibility"],
                        }
                    )
            batch_items.append(
                {
                    "batch_id": b["batch_id"],
                    "execution_status": b["execution_status"],
                    "execution_label": _vocab_label(ledger, "execution_status", b["execution_status"], ui_lang),
                    "verification_status": b["verification_status"],
                    "verification_label": _vocab_label(ledger, "verification_status", b["verification_status"], ui_lang),
                    "config_version": b["config_version"],
                    "dataset_ref": b.get("dataset_ref") or "",
                    "protocol_ref": b.get("protocol_ref") or "",
                    "recorded_at": b["recorded_at"],
                    "claim_count": len(b_claims),
                    "citable_count": sum(1 for c in b_claims if c["status"] in ("citable", "citable_restricted")),
                    "hold_count": sum(1 for c in b_claims if c["status"] == "citation_hold"),
                    "failure_count": len(b_fails),
                    "source_ref": _doc_ref(ledger, "05", record_id=f"batch:{b['batch_id']}"),
                }
            )
            for f in b_fails:
                plan_failures.append(
                    {
                        "failure_id": f["failure_id"],
                        "batch_id": f["batch_id"],
                        "failure_kind": f["failure_kind"],
                        "failure_kind_label": _vocab_label(ledger, "failure_kind", f["failure_kind"], ui_lang),
                        "summary": f["summary"],
                        "root_cause": f["root_cause"],
                        "source_ref": _doc_ref(ledger, "06", record_id=f["failure_id"]),
                    }
                )

        seq_ev = app_ev or drf_ev or abn_ev
        src_specs: list[tuple[str, str | None]] = [("04", pid)]
        if dec:
            src_specs.append(("07", dec["decision_id"]))
        if batch_items:
            src_specs.append(("05", f"batch:{batch_items[0]['batch_id']}"))
        if plan_failures:
            src_specs.append(("06", plan_failures[0]["failure_id"]))
        src_refs: list[dict[str, Any]] = _collect_doc_refs(ledger, src_specs) + ev_refs

        # P0-5: Never auto-elect any plan as "current mainline" by status or recency!
        # Approval-time objective is recorded as context metadata ONLY, never drawn as a derivation edge.
        ctx_obj_id = _active_objective_node_at(int(app_ev["ledger_seq"])) if app_ev else None
        sup_plan_id = str(app_ev["payload"].get("supersedes_plan_id") or "") if app_ev else ""
        sup_plan_row = plans_by_id.get(sup_plan_id) if sup_plan_id else None
        app_summary = str(app_ev["payload"].get("summary") or "") if app_ev else ""
        return {
            "id": f"plan:{pid}",
            "plan_id": pid,
            "kind": "plan_branch",
            "kind_label": _display_label(ledger, "review_node", "plan_branch", ui_lang),
            "title": p["title"],
            "subtitle": f"{pid} · v{p['version']}" + (
                (" · Exploratory" if ui_lang == "en" else " · 探索小试") if p["is_exploratory"] else ""
            ),
            "status": p["status"],
            "status_label": _vocab_label(ledger, "plan_status", p["status"], ui_lang),
            "is_exploratory": bool(p["is_exploratory"]),
            "is_mainline": False,
            "unlinked": is_unlinked,
            "derived_from": p.get("derived_from") or None,
            "supersedes_plan_id": sup_plan_id or None,
            "supersedes_plan_title": sup_plan_row["title"] if sup_plan_row else None,
            "approval_context_objective_id": ctx_obj_id,
            "approval_context_objective_title": obj_title_by_node_id.get(ctx_obj_id, "") if ctx_obj_id else "",
            "ledger_seq": int(seq_ev["ledger_seq"]) if seq_ev else None,
            "occurred_at": seq_ev["occurred_at"] if seq_ev else p.get("updated_at", ""),
            "decision_id": dec["decision_id"] if dec else None,
            "receipt_id": dec["receipt_id"] if dec else None,
            "dataset_ref": p.get("dataset_ref") or "",
            "protocol_ref": p.get("protocol_ref") or "",
            "thresholds": _safe_json_loads(p.get("thresholds_json"), {}),
            "summary": app_summary,
            "notes": (
                ""
                if abn_ev and (p.get("notes") or "").strip() == str(abn_ev["payload"].get("reason", "")).strip()
                else (p.get("notes") or "")
            ),
            "abandon_reason": abn_ev["payload"].get("reason", "") if abn_ev else "",
            "batches": batch_items,
            "failures": plan_failures,
            "source_refs": src_refs,
        }

    for p in plans:
        pid = p["plan_id"]
        if pid not in linked_plan_ids:
            unlinked_plans.append(_build_plan_node(p, is_unlinked=True))
            continue

        node = _build_plan_node(p, is_unlinked=False)
        nodes.append(node)
        parent_pid = p.get("derived_from")
        if parent_pid and parent_pid in linked_plan_ids:
            app_ev = plan_approval_event.get(pid)
            explicitly_supersedes = bool(
                app_ev and str(app_ev["payload"].get("supersedes_plan_id") or "") == str(parent_pid)
            )
            rel = "supersedes" if explicitly_supersedes else "derived_from"
            lbl = _display_label(ledger, "review_relation", rel, ui_lang)
            edges.append({"from": f"plan:{parent_pid}", "to": node["id"], "relation": rel, "label": lbl})
        # P0-5: Plans without explicit derived_from / supersedes_plan_id are peers — do NOT emit approved_plan derivation edges!

    # Also collect any unlinked failures (no batch_id and not tied to a known plan) or orphan batches
    unlinked_batches: list[dict[str, Any]] = []
    for b in batches:
        if b["plan_id"] not in plans_by_id:
            unlinked_batches.append(
                {
                    "batch_id": b["batch_id"],
                    "plan_id": b["plan_id"],
                    "execution_status": b["execution_status"],
                    "execution_label": _vocab_label(ledger, "execution_status", b["execution_status"], ui_lang),
                    "verification_status": b["verification_status"],
                    "verification_label": _vocab_label(ledger, "verification_status", b["verification_status"], ui_lang),
                    "recorded_at": b["recorded_at"],
                    "reason": "Missing recorded plan linkage" if ui_lang == "en" else "缺少对应的已记录实验方案",
                    "source_ref": _doc_ref(ledger, "05", record_id=f"batch:{b['batch_id']}"),
                }
            )

    known_abn_ids = {f"fail-abn-{pid}" for pid in plans_by_id}
    for ev in plan_abandon_event.values():
        if ev["payload"].get("failure_id"):
            known_abn_ids.add(str(ev["payload"]["failure_id"]))
    unlinked_failures: list[dict[str, Any]] = []
    for f in failures:
        eff_bid = str(f.get("batch_id") or claim_to_batch.get(str(f.get("claim_id") or ""), ""))
        if not eff_bid and f["failure_id"] not in known_abn_ids:
            unlinked_failures.append(
                {
                    "failure_id": f["failure_id"],
                    "failure_kind": f["failure_kind"],
                    "failure_kind_label": _vocab_label(ledger, "failure_kind", f["failure_kind"], ui_lang),
                    "summary": f["summary"],
                    "root_cause": f["root_cause"],
                    "recorded_at": f["recorded_at"],
                    "source_ref": _doc_ref(ledger, "06", record_id=f["failure_id"]),
                }
            )

    return {
        "view": "roadmap",
        "lang": ui_lang,
        "role": role,
        **_profile_support_info(ledger, ui_lang),
        "mainline": mainline,
        "discussions": [] if role == "blind_reviewer" else state["discussions"],
        "nodes": nodes,
        "edges": edges,
        "unlinked": {
            "label": _display_label(ledger, "review_display", "unlinked", ui_lang),
            "plans": unlinked_plans,
            "batches": unlinked_batches,
            "failures": unlinked_failures,
            "notice": (
                "Items without an explicit recorded parent/approval link stay in Unlinked; causality is never inferred from timestamps."
                if ui_lang == "en"
                else "以下记录在账本中未明确登记与主线的衍生或定稿关联，按规则列为「未关联」，不凭时间先后推断因果。"
            ),
        },
        "history_entries": [
            {
                "entry_id": h["entry_id"],
                "doc_id": h["doc_id"],
                "title": h["title"],
                "source_ref_text": h["source_ref"],
                "recorded_at": h["recorded_at"],
                "source_ref": _doc_ref(ledger, h["doc_id"], record_id=h["entry_id"]),
            }
            for h in state["history_entries"]
        ],
    }


# ----------------------------------------------------------------------
# View 2: Experiments Panorama & Side-by-Side Comparison (实验全景与横向对比)
# ----------------------------------------------------------------------


def _time_bucket_for_iso(recorded_at: str | None) -> tuple[str, str]:
    """Return (sortable_bucket_key, human_label) by ISO week, or ('9999-unknown', 'unknown') if missing."""
    raw = str(recorded_at or "").strip()
    if len(raw) < 10:
        return "9999-unknown", "unknown"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        iso_year, iso_week, _ = dt.isocalendar()
        return f"{iso_year:04d}-W{iso_week:02d}", f"{dt.strftime('%Y-%m-%d')} (W{iso_week:02d})"
    except Exception:
        return "9999-unknown", "unknown"


_NUM_UNIT_RE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(.*?)\s*$")


def _parse_text_num_and_unit(value_text: str) -> tuple[float | None, str]:
    m = _NUM_UNIT_RE.match(str(value_text or ""))
    if not m:
        return None, ""
    try:
        parsed_num = float(m.group(1))
    except ValueError:
        parsed_num = None
    unit = m.group(2).strip()
    return parsed_num, unit


def _detect_pct_scale(txt_num: float | None, num: float) -> str:
    """Return 'ratio', 'direct', 'zero', or 'ambiguous' for a percentage claim."""
    if txt_num is None:
        return "ambiguous"
    if abs(txt_num) < 1e-12 and abs(num) < 1e-12:
        return "zero"
    matches_ratio = abs(num * 100.0 - txt_num) <= max(1e-4, abs(txt_num) * 0.005)
    matches_direct = abs(num - txt_num) <= max(1e-4, abs(txt_num) * 0.005)
    if matches_ratio and not matches_direct:
        return "ratio"
    if matches_direct and not matches_ratio:
        return "direct"
    return "ambiguous"


def _format_delta_vs_baseline(
    base_claim: dict[str, Any],
    cur_claim: dict[str, Any],
    *,
    is_en: bool,
    not_computed_label: str | None = None,
) -> tuple[float | None, str, bool]:
    """Compute human-readable delta vs baseline for comparable metrics.

    Returns (delta_numeric_or_None, display_text, unit_mismatch).
    Preserves original units and refuses to subtract mismatched or ambiguous units/scales
    (e.g., 0.5% vs 0.005 ambiguity).
    """
    nc = not_computed_label or ("Not Computed" if is_en else "不计算")
    bv = base_claim.get("numeric_value")
    cv = cur_claim.get("numeric_value")
    if bv is None or cv is None:
        return None, nc, False
    try:
        b_num = float(bv)
        c_num = float(cv)
    except (TypeError, ValueError):
        return None, nc, False

    b_txt = str(base_claim.get("value_text") or "").strip()
    c_txt = str(cur_claim.get("value_text") or "").strip()
    b_txt_num, b_unit = _parse_text_num_and_unit(b_txt)
    c_txt_num, c_unit = _parse_text_num_and_unit(c_txt)

    if b_unit != c_unit:
        return (
            None,
            ("Unit mismatch — not computed" if is_en else "单位不一致，不计算"),
            True,
        )

    if b_unit == "%":
        b_scale = _detect_pct_scale(b_txt_num, b_num)
        c_scale = _detect_pct_scale(c_txt_num, c_num)
        if b_scale == "ambiguous" or c_scale == "ambiguous":
            return (
                None,
                ("Ambiguous scale — not computed" if is_en else "百分比尺度不明确，不计算"),
                True,
            )
        if b_scale == "zero" and c_scale == "zero":
            unit = " pp" if is_en else " 个百分点"
            return 0.0, f"0.0{unit}", False
        eff_scale = b_scale if b_scale != "zero" else c_scale
        if b_scale != "zero" and c_scale != "zero" and b_scale != c_scale:
            return (
                None,
                ("Scale mismatch — not computed" if is_en else "数值尺度不一致，不计算"),
                True,
            )
        scale = 100.0 if eff_scale == "ratio" else 1.0
        diff_pp = (c_num - b_num) * scale
        sign = "+" if diff_pp > 0 else ""
        unit = " pp" if is_en else " 个百分点"
        return diff_pp, f"{sign}{diff_pp:.1f}{unit}", False

    diff = c_num - b_num
    sign = "+" if diff > 0 else ""
    unit_suffix = f" {b_unit}" if b_unit else ""
    return diff, f"{sign}{diff:.4g}{unit_suffix}", False


def _select_unique_applicable_claim(claims_in_cell: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """Resolve a unique applicable claim in a metric cell without silently picking [0] (P0-4).

    Returns (claim_or_None, status_code) where status_code in ('ok', 'missing', 'ambiguous').
    """
    if not claims_in_cell:
        return None, "missing"
    if len(claims_in_cell) == 1:
        return claims_in_cell[0], "ok"
    cell_ids = {str(c.get("claim_id") or "") for c in claims_in_cell}
    active = [
        c
        for c in claims_in_cell
        if not (str(c.get("status") or "") == "superseded" and str(c.get("superseded_by") or "") in cell_ids)
    ]
    if len(active) == 1:
        return active[0], "ok"
    return None, "ambiguous"


def build_comparison_matrix(
    selected_runs: list[dict[str, Any]],
    *,
    baseline_batch_id: str | None = None,
    lang: str = "zh",
    ledger: ResearchLedger | None = None,
) -> dict[str, Any]:
    """Compare selected experiment runs against a switchable baseline (Conditions first, then Results).

    - P0-3: Design vs Actual strictly separated; plan-only fallback NEVER passes actual condition checks.
    - P0-4: Strict pairwise (baseline vs target) delta eligibility; never silently picks claims[0];
            requires unique applicable claim, no open conflict, verified artifacts, primary citable status,
            matching evidence_version, and unambiguous units/scales; 3rd batch never pollutes pair (A, B).
    - P1-1: Batch summary displayed honestly; empty model_params is NOT flagged as missing ledger data.
    - NEVER ranks runs (`ranking_allowed=False`).
    """
    is_en = lang == "en"
    def _dl(domain: str, key: str) -> str:
        if ledger is not None:
            return _display_label(ledger, domain, key, lang)
        return DEFAULT_VOCAB.display_label(domain, key, lang=lang)

    not_recorded = _dl("review_value_source", "missing")
    not_computed = _dl("review_display", "not_computed")
    plan_rec_lbl = _dl("review_value_source", "plan")
    batch_rec_lbl = _dl("review_value_source", "batch")

    if len(selected_runs) < 2:
        return {
            "batch_ids": [r["batch_id"] for r in selected_runs],
            "baseline_batch_id": selected_runs[0]["batch_id"] if selected_runs else None,
            "comparable": False,
            "ranking_allowed": False,
            "column_comparability": {},
            "condition_rows": [],
            "condition_diffs": [],
            "missing_fields": {},
            "non_comparable_reasons": [],
            "page_notices": [],
            "notice_items": [],
            "metric_rows": [],
        }

    by_id = {r["batch_id"]: r for r in selected_runs}
    base_id = baseline_batch_id if (baseline_batch_id and baseline_batch_id in by_id) else selected_runs[0]["batch_id"]
    base_run = by_id[base_id]

    # Place baseline first in column order so side-by-side reading starts from baseline
    ordered_runs = [base_run] + [r for r in selected_runs if r["batch_id"] != base_id]
    batch_ids = [r["batch_id"] for r in ordered_runs]

    # Discover all dynamic candidate parameter keys recorded across selected runs
    dynamic_param_keys: list[str] = []
    seen_pkeys: set[str] = set()
    for run in ordered_runs:
        for pk in sorted((run.get("model_params") or {}).keys()):
            if pk in seen_pkeys:
                continue
            seen_pkeys.add(pk)
            dynamic_param_keys.append(pk)

    condition_defs: list[tuple[str, str]] = [
        ("plan_id", "Plan / Route" if is_en else "研究路线 / 方案"),
        ("dataset_ref", "Dataset Version (03)" if is_en else "数据集版本（03）"),
        ("protocol_ref", "Protocol Version (03/04)" if is_en else "评测协议（03/04）"),
        ("config_version", "Config Version (05)" if is_en else "配置版本（05）"),
        *[
            (f"param:{pk}", f"Summary · {pk}" if is_en else f"摘要 · {pk}")
            for pk in dynamic_param_keys
        ],
        ("thresholds_text", "Pre-Registered Thresholds (04)" if is_en else "预登记门槛（04）"),
        ("execution_status", "Execution Status" if is_en else "运行状态"),
        ("verification_status", "Verification Status" if is_en else "工件校验状态"),
        ("citation_summary", "Citation Status (08)" if is_en else "引用状态（08）"),
    ]

    # Core control keys that affect direct automatic delta calculation
    scope_critical_keys = {"dataset_ref", "protocol_ref"}
    diff_critical_keys = {"dataset_ref", "protocol_ref", "config_version", *(f"param:{pk}" for pk in dynamic_param_keys)}

    # P1-1: Do NOT flag empty model_params as missing ledger data; check actual batch dataset/protocol recording
    missing_fields: dict[str, list[str]] = {}
    for run in ordered_runs:
        miss: list[str] = []
        if not run.get("actual_dataset_ref"):
            miss.append("dataset_ref")
        if not run.get("actual_protocol_ref"):
            miss.append("protocol_ref")
        if not run.get("config_version"):
            miss.append("config_version")
        if not run.get("claims"):
            miss.append("claims")
        if not run.get("evidence") and not run.get("hidden_evidence_count"):
            miss.append("evidence")
        if miss:
            missing_fields[run["batch_id"]] = miss

    condition_rows: list[dict[str, Any]] = []
    condition_diffs: list[dict[str, Any]] = []
    non_comparable_reasons: list[str] = []

    for key, label in condition_defs:
        values: dict[str, str] = {}
        display_values: dict[str, str] = {}
        differs_from_base: dict[str, bool] = {}

        for run in ordered_runs:
            bid = run["batch_id"]
            if key.startswith("param:"):
                pk = key.split(":", 1)[1]
                mp = run.get("model_params") or {}
                if pk in mp and mp[pk] is not None and str(mp[pk]).strip() != "":
                    raw_v = json.dumps(mp[pk], ensure_ascii=False, sort_keys=True) if isinstance(mp[pk], (dict, list)) else str(mp[pk])
                    disp_v = raw_v
                else:
                    raw_v = ""
                    disp_v = not_recorded
            elif key == "thresholds_text":
                th = run.get("thresholds") or {}
                raw_v = json.dumps(th, ensure_ascii=False, sort_keys=True) if th else ""
                if th:
                    th_parts = []
                    for mk, mv in sorted(th.items()):
                        if isinstance(mv, dict) and "min" in mv:
                            th_parts.append(f"{mk} ≥ {mv['min']}")
                        elif isinstance(mv, dict) and "max" in mv:
                            th_parts.append(f"{mk} ≤ {mv['max']}")
                        else:
                            th_parts.append(f"{mk}: {mv}")
                    disp_v = " · ".join(th_parts)
                else:
                    disp_v = not_recorded
            elif key == "plan_id":
                raw_v = str(run.get("plan_id") or "")
                pt = str(run.get("plan_title") or "")
                disp_v = f"{pt} ({raw_v})" if (pt and pt != raw_v) else (raw_v or not_recorded)
            elif key == "dataset_ref":
                # P0-3: Actual batch record vs Plan design record strictly separated!
                ds_src = str(run.get("dataset_source") or ("batch" if run.get("actual_dataset_ref") else ("plan" if run.get("design_dataset_ref") else "missing")))
                act_ds = str(run.get("actual_dataset_ref") or "")
                des_ds = str(run.get("design_dataset_ref") or "")
                raw_v = act_ds
                if ds_src == "batch":
                    if run.get("dataset_differs_from_design"):
                        disp_v = f"{batch_rec_lbl}: {act_ds} / {plan_rec_lbl}: {des_ds}"
                    else:
                        disp_v = act_ds
                elif ds_src == "plan":
                    disp_v = (
                        f"{des_ds} ({plan_rec_lbl}; not recorded on batch)"
                        if is_en
                        else f"{des_ds}（{plan_rec_lbl}，批次未记录）"
                    )
                else:
                    disp_v = not_recorded
            elif key == "protocol_ref":
                pr_src = str(run.get("protocol_source") or ("batch" if run.get("actual_protocol_ref") else ("plan" if run.get("design_protocol_ref") else "missing")))
                act_pr = str(run.get("actual_protocol_ref") or "")
                des_pr = str(run.get("design_protocol_ref") or "")
                raw_v = act_pr
                if pr_src == "batch":
                    if run.get("protocol_differs_from_design"):
                        disp_v = f"{batch_rec_lbl}: {act_pr} / {plan_rec_lbl}: {des_pr}"
                    else:
                        disp_v = act_pr
                elif pr_src == "plan":
                    disp_v = (
                        f"{des_pr} ({plan_rec_lbl}; not recorded on batch)"
                        if is_en
                        else f"{des_pr}（{plan_rec_lbl}，批次未记录）"
                    )
                else:
                    disp_v = not_recorded
            elif key == "execution_status":
                raw_v = str(run.get("execution_status") or "")
                disp_v = str(run.get("execution_label") or raw_v or not_recorded)
            elif key == "verification_status":
                raw_v = str(run.get("verification_status") or "")
                disp_v = str(run.get("verification_label") or raw_v or not_recorded)
            elif key == "citation_summary":
                raw_v = str(run.get("citation_summary_code") or "")
                disp_v = str(run.get("citation_summary_label") or raw_v or not_recorded)
            else:
                raw_v = str(run.get(key) or "")
                disp_v = raw_v or not_recorded
            values[bid] = raw_v
            display_values[bid] = disp_v

        base_raw = values[base_id]
        for bid in batch_ids:
            differs_from_base[bid] = (bid != base_id) and (values[bid] != base_raw)

        distinct = set(values.values())
        differs = len(distinct) > 1
        has_missing = any(v == "" for v in values.values())
        row = {
            "key": key,
            "label": label,
            "values": display_values,
            "differs_from_base": differs_from_base,
            "differs": differs,
            "has_missing": has_missing,
            "always_show_in_diff_only": key in ("execution_status", "citation_summary") or has_missing,
            "affects_comparability": key in diff_critical_keys and (differs or has_missing),
        }
        condition_rows.append(row)
        if differs:
            condition_diffs.append({"key": key, "label": label, "values": display_values})
            if key in diff_critical_keys:
                non_comparable_reasons.append(
                    f"{label} differs across selected runs" if is_en else f"{label}在所选实验间存在差异"
                )
        if has_missing and key in scope_critical_keys:
            non_comparable_reasons.append(
                f"{label} is not recorded on at least one batch"
                if is_en
                else f"部分批次未实际记录{label}，信息不足无法自动计算差值"
            )

    # Synthesize backward-compatible summary diff entry using neutral "批次摘要（05）" wording (P1-1)
    if dynamic_param_keys and any(
        (ordered_runs[0].get("model_params") or {}) != (r.get("model_params") or {}) for r in ordered_runs[1:]
    ):
        condition_diffs.append(
            {
                "key": "model_params_text",
                "label": "Batch Summary (05)" if is_en else "批次摘要（05）",
                "values": {
                    r["batch_id"]: " · ".join(f"{k}={v}" for k, v in sorted((r.get("model_params") or {}).items())) or not_recorded
                    for r in ordered_runs
                },
            }
        )

    # P0-3 & P0-4: Strict PAIRWISE (baseline vs target) actual-condition & status checks!
    column_comparability: dict[str, dict[str, Any]] = {}
    page_notices: list[str] = []
    notice_items: list[dict[str, Any]] = []

    base_ds = str(base_run.get("actual_dataset_ref") or "")
    base_ds_src = str(base_run.get("dataset_source") or ("batch" if base_ds else "missing"))
    base_pr = str(base_run.get("actual_protocol_ref") or "")
    base_pr_src = str(base_run.get("protocol_source") or ("batch" if base_pr else "missing"))
    base_ver_ok = base_run.get("verification_status") == "verified"
    base_cit_label = str(base_run.get("citation_summary_label") or base_run.get("citation_summary_code") or "")

    base_scope_reasons: list[str] = []
    base_cit_restrictions: list[str] = []
    if not base_ds:
        base_scope_reasons.append(
            (
                f"Baseline {base_id} dataset only in plan record (actual batch value not recorded, insufficient info)"
                if base_ds_src == "plan"
                else f"Baseline {base_id} actual dataset_ref not recorded (insufficient info)"
            )
            if is_en
            else (
                f"基准批次 {base_id} 数据集仅有方案记录、批次未记录（信息不足，不自动计算差值）"
                if base_ds_src == "plan"
                else f"基准批次 {base_id} 未实际记录数据集版本（信息不足，不自动计算差值）"
            )
        )
    if not base_pr:
        base_scope_reasons.append(
            (
                f"Baseline {base_id} protocol only in plan record (actual batch value not recorded, insufficient info)"
                if base_pr_src == "plan"
                else f"Baseline {base_id} actual protocol_ref not recorded (insufficient info)"
            )
            if is_en
            else (
                f"基准批次 {base_id} 评测协议仅有方案记录、批次未记录（信息不足，不自动计算差值）"
                if base_pr_src == "plan"
                else f"基准批次 {base_id} 未实际记录评测协议（信息不足，不自动计算差值）"
            )
        )
    if not base_ver_ok:
        base_scope_reasons.append(
            f"Baseline {base_id} artifact verification is {base_run.get('verification_label')}"
            if is_en
            else f"基准批次 {base_id} 工件校验状态为「{base_run.get('verification_label')}」"
        )
    if base_run.get("has_open_conflict"):
        base_scope_reasons.append(
            f"Baseline {base_id} has open conflict"
            if is_en
            else f"基准批次 {base_id} 存在待裁决冲突"
        )
    if base_run.get("has_citation_hold"):
        base_cit_restrictions.append(
            f"Baseline {base_id} is {base_cit_label}"
            if is_en
            else f"基准批次 {base_id} 处于「{base_cit_label}」"
        )

    base_reasons = base_scope_reasons + base_cit_restrictions
    column_comparability[base_id] = {
        "is_baseline": True,
        "comparable_to_baseline": len(base_reasons) == 0,
        "scope_reasons": base_scope_reasons,
        "citation_restrictions": base_cit_restrictions,
        "reasons": base_reasons,
    }
    if base_reasons:
        page_notices.append("；".join(base_reasons) if not is_en else "; ".join(base_reasons))
        notice_items.append(
            {
                "batch_id": base_id,
                "baseline_batch_id": base_id,
                "is_baseline": True,
                "can_compute_delta": False,
                "scope_reasons": base_scope_reasons,
                "citation_restrictions": base_cit_restrictions,
            }
        )

    for run in ordered_runs[1:]:
        bid = run["batch_id"]
        scope_reasons: list[str] = []
        citation_restrictions: list[str] = []
        r_ds = str(run.get("actual_dataset_ref") or "")
        r_ds_src = str(run.get("dataset_source") or ("batch" if r_ds else "missing"))
        r_pr = str(run.get("actual_protocol_ref") or "")
        r_pr_src = str(run.get("protocol_source") or ("batch" if r_pr else "missing"))
        r_cit_label = str(run.get("citation_summary_label") or run.get("citation_summary_code") or "")

        if not base_ds or not r_ds:
            parts = []
            if not base_ds:
                parts.append(f"{base_id}（{plan_rec_lbl}，批次未记录）" if (base_ds_src == "plan" and not is_en) else f"{base_id}")
            if not r_ds:
                parts.append(f"{bid}（{plan_rec_lbl}，批次未记录）" if (r_ds_src == "plan" and not is_en) else f"{bid}")
            scope_reasons.append(
                f"Actual dataset_ref not recorded on batch ({', '.join(parts)}, insufficient info)"
                if is_en
                else f"批次未实际记录数据集版本（{'、'.join(parts)}，信息不足）"
            )
        elif r_ds != base_ds:
            scope_reasons.append(
                f"Dataset differs: {base_ds} → {r_ds}"
                if is_en
                else f"数据集不同：{base_ds} → {r_ds}"
            )
        if not base_pr or not r_pr:
            parts = []
            if not base_pr:
                parts.append(f"{base_id}（{plan_rec_lbl}，批次未记录）" if (base_pr_src == "plan" and not is_en) else f"{base_id}")
            if not r_pr:
                parts.append(f"{bid}（{plan_rec_lbl}，批次未记录）" if (r_pr_src == "plan" and not is_en) else f"{bid}")
            scope_reasons.append(
                f"Actual protocol_ref not recorded on batch ({', '.join(parts)}, insufficient info)"
                if is_en
                else f"批次未实际记录评测协议（{'、'.join(parts)}，信息不足）"
            )
        elif r_pr != base_pr:
            scope_reasons.append(
                f"Protocol differs: {base_pr} → {r_pr}"
                if is_en
                else f"评测协议不同：{base_pr} → {r_pr}"
            )
        if not base_ver_ok or run.get("verification_status") != "verified":
            unver_parts = []
            if run.get("verification_status") != "verified":
                unver_parts.append(f"{bid}: {run.get('verification_label')}")
            if not base_ver_ok:
                unver_parts.append(f"{base_id}: {base_run.get('verification_label')}")
            scope_reasons.append(
                f"Artifact verification not passed ({', '.join(unver_parts)})"
                if is_en
                else f"工件未校验通过（{'，'.join(unver_parts)}）"
            )
        if run.get("has_open_conflict") or base_run.get("has_open_conflict"):
            scope_reasons.append(
                "Contains open conflict" if is_en else "存在待裁决冲突"
            )
        if run.get("has_citation_hold") or base_run.get("has_citation_hold"):
            citation_restrictions.append(
                f"{bid} is {r_cit_label}; {base_id} is {base_cit_label}"
                if is_en
                else f"{bid} {r_cit_label}，{base_id} {base_cit_label}"
            )

        reasons = scope_reasons + citation_restrictions
        is_col_comp = len(reasons) == 0
        column_comparability[bid] = {
            "is_baseline": False,
            "comparable_to_baseline": is_col_comp,
            "scope_reasons": scope_reasons,
            "citation_restrictions": citation_restrictions,
            "reasons": reasons,
        }
        if not is_col_comp:
            notice_items.append(
                {
                    "batch_id": bid,
                    "baseline_batch_id": base_id,
                    "is_baseline": False,
                    "can_compute_delta": False,
                    "scope_reasons": scope_reasons,
                    "citation_restrictions": citation_restrictions,
                }
            )
            page_notices.append(
                f"{bid}: {'; '.join(reasons)}. Raw results kept side by side; delta not computed."
                if is_en
                else f"{bid} 与基准 {base_id} 不自动计算差值（{'；'.join(reasons)}）。已保留原始结果并排展示，不自动排名。"
            )

    if any(r.get("verification_status") != "verified" for r in ordered_runs):
        non_comparable_reasons.append(
            "One or more runs have unverified artifacts" if is_en else "包含工件尚未「校验通过」的实验批次"
        )
    if any(r.get("has_citation_hold") or r.get("has_non_citable_only") for r in ordered_runs):
        non_comparable_reasons.append(
            "One or more runs contain Citation Hold / Unapproved / Revoked claims (not citable)"
            if is_en
            else "包含「暂缓引用」「未核准」或「已撤销」结论，不可自动计算或排名"
        )

    # Build aligned metric rows with STRICT PAIRWISE (baseline vs target) delta eligibility (P0-4)
    metric_keys_ordered: list[tuple[str, str, str]] = []
    seen_mk: set[tuple[str, str, str]] = set()
    for run in ordered_runs:
        for c in run.get("claims") or []:
            mk = (str(c["pool_id"]), str(c["comparison_id"]), str(c["metric_name"]))
            if mk not in seen_mk:
                seen_mk.add(mk)
                metric_keys_ordered.append(mk)

    metric_rows: list[dict[str, Any]] = []
    for pool_id, comp_id, metric_name in metric_keys_ordered:
        cells: dict[str, list[dict[str, Any]]] = {}
        deltas: dict[str, dict[str, Any]] = {}
        ev_versions: set[str] = set()
        statuses: set[str] = set()
        missing_in_some = False

        for run in ordered_runs:
            bid = run["batch_id"]
            matched = [
                c
                for c in (run.get("claims") or [])
                if c["pool_id"] == pool_id and c["comparison_id"] == comp_id and c["metric_name"] == metric_name
            ]
            cells[bid] = matched
            if not matched:
                missing_in_some = True
            for c in matched:
                ev_versions.add(str(c.get("evidence_version") or ""))
                statuses.add(str(c.get("status") or ""))

        ev_diff = len(ev_versions) > 1
        if ev_diff:
            non_comparable_reasons.append(
                f"Metric {metric_name} ({pool_id}/{comp_id}) uses differing evidence versions"
                if is_en
                else f"指标 {metric_name}（{pool_id}/{comp_id}）引用的证据版本不一致"
            )

        base_claims = cells.get(base_id) or []
        base_selected, base_sel_state = _select_unique_applicable_claim(base_claims)
        base_claim_eligible = (
            base_selected is not None
            and base_selected.get("status") == "citable"
            and not base_selected.get("has_open_conflict")
        )
        comparable_bar_items: list[dict[str, Any]] = []
        if base_claim_eligible and base_selected is not None and base_selected.get("numeric_value") is not None:
            comparable_bar_items.append(
                {
                    "batch_id": base_id,
                    "is_baseline": True,
                    "value_text": base_selected["value_text"],
                    "numeric_value": float(base_selected["numeric_value"]),
                    "status": base_selected["status"],
                }
            )

        for bid in batch_ids:
            if bid == base_id:
                deltas[bid] = {
                    "comparable": base_claim_eligible and column_comparability[base_id]["comparable_to_baseline"],
                    "text": "—",
                    "numeric": 0.0,
                    "unit_mismatch": False,
                    "reason": "",
                }
                continue
            cur_list = cells.get(bid) or []
            cur_selected, cur_sel_state = _select_unique_applicable_claim(cur_list)
            col_ok = column_comparability[bid]["comparable_to_baseline"]

            # Pairwise gates (NEVER polluted by any 3rd batch!)
            block_reason = ""
            if not col_ok:
                block_reason = "; ".join(column_comparability[bid]["reasons"])
            elif base_sel_state == "ambiguous" or cur_sel_state == "ambiguous":
                block_reason = (
                    "Multiple applicable claims in cell; no unique selection"
                    if is_en
                    else "同指标存在多条未替代结论，无唯一适用记录"
                )
            elif base_selected is None or cur_selected is None:
                block_reason = "Missing metric claim" if is_en else "缺少指标结论"
            elif base_selected.get("has_open_conflict") or cur_selected.get("has_open_conflict"):
                block_reason = "Open conflict on claim" if is_en else "结论存在待裁决冲突"
            elif base_selected.get("status") != "citable" or cur_selected.get("status") != "citable":
                block_reason = (
                    "Claim citability restriction (requires primary citable)"
                    if is_en
                    else "引用状态限制（仅正式可引用结论自动计算差值）"
                )
            elif base_selected.get("evidence_restricted") or cur_selected.get("evidence_restricted"):
                block_reason = (
                    "Evidence restricted for current role; cannot verify equivalence"
                    if is_en
                    else "关联证据受权限限制，当前角色无法核对版本一致性"
                )
            elif not str(base_selected.get("evidence_version") or "") or str(base_selected.get("evidence_version") or "") != str(cur_selected.get("evidence_version") or ""):
                block_reason = (
                    "Evidence versions differ without equivalence record"
                    if is_en
                    else "证据版本不同且无等价依据"
                )

            if block_reason:
                deltas[bid] = {
                    "comparable": False,
                    "text": not_computed,
                    "numeric": None,
                    "unit_mismatch": False,
                    "reason": block_reason,
                }
            else:
                assert base_selected is not None and cur_selected is not None
                d_num, d_txt, u_mismatch = _format_delta_vs_baseline(
                    base_selected, cur_selected, is_en=is_en, not_computed_label=not_computed
                )
                deltas[bid] = {
                    "comparable": d_num is not None,
                    "text": d_txt,
                    "numeric": d_num,
                    "unit_mismatch": u_mismatch,
                    "reason": "" if d_num is not None else d_txt,
                }
                if d_num is not None and cur_selected.get("numeric_value") is not None:
                    comparable_bar_items.append(
                        {
                            "batch_id": bid,
                            "is_baseline": False,
                            "value_text": cur_selected["value_text"],
                            "numeric_value": float(cur_selected["numeric_value"]),
                            "status": cur_selected["status"],
                        }
                    )

        # Suppress bar chart if any comparable value is negative or all values are 0
        bars_safe = (
            len(comparable_bar_items) >= 2
            and all(float(item["numeric_value"]) >= 0.0 for item in comparable_bar_items)
            and any(float(item["numeric_value"]) > 0.0 for item in comparable_bar_items)
        )

        metric_rows.append(
            {
                "pool_id": pool_id,
                "comparison_id": comp_id,
                "metric_name": metric_name,
                "cells": cells,
                "deltas": deltas,
                "comparable_bars": comparable_bar_items if bars_safe else [],
                "evidence_version_differs": ev_diff,
                "missing_in_some_runs": missing_in_some,
                "statuses_present": sorted(statuses),
            }
        )

    dedup_reasons: list[str] = []
    for r in non_comparable_reasons:
        if r not in dedup_reasons:
            dedup_reasons.append(r)

    comparable = len(dedup_reasons) == 0 and len(metric_rows) > 0
    return {
        "batch_ids": batch_ids,
        "baseline_batch_id": base_id,
        "comparable": comparable,
        "ranking_allowed": False,
        "column_comparability": column_comparability,
        "condition_rows": condition_rows,
        "condition_diffs": condition_diffs,
        "missing_fields": missing_fields,
        "non_comparable_reasons": dedup_reasons,
        "page_notices": page_notices,
        "notice_items": notice_items,
        "metric_rows": metric_rows,
    }


def build_experiments_view(
    ledger: ResearchLedger,
    *,
    role: str = "human_approver",
    lang: str | None = None,
    plan_id: str | None = None,
    execution_status: str | None = None,
    claim_status: str | None = None,
    since: str | None = None,
    until: str | None = None,
    query: str | None = None,
    compare_batch_ids: list[str] | None = None,
    baseline_batch_id: str | None = None,
) -> dict[str, Any]:
    """Build View 2: filterable experiment panorama + table + baseline-aware comparison."""
    allowed_vis = _allowed_visibilities(role)
    ui_lang = "en" if str(lang or ledger.profile.lang or "zh").lower().startswith("en") else "zh"
    state = ledger.fetch_all_state()
    plans_by_id = {p["plan_id"]: p for p in state["plans"]}

    # Shared read-only plan linkage query (P1-2: identical to build_roadmap_view!)
    approved_plan_ids: set[str] = set()
    for ev in state["events"]:
        if ev["event_type"] == "approve_experiment_plan":
            p = _safe_json_loads(ev["payload_json"], {})
            if p.get("plan_id"):
                approved_plan_ids.add(str(p["plan_id"]))
    linked_plan_ids = _compute_linked_plan_ids(state["plans"], approved_plan_ids)

    open_claim_conflicts: set[str] = set()
    open_batch_conflicts: set[str] = set()
    open_plan_conflicts: set[str] = set()
    for cf in state["conflicts"]:
        if cf.get("status") != "open":
            continue
        tt = str(cf.get("target_type") or "")
        tid = str(cf.get("target_id") or "")
        if tt == "claim":
            open_claim_conflicts.add(tid)
        elif tt == "batch":
            open_batch_conflicts.add(tid)
        elif tt == "plan":
            open_plan_conflicts.add(tid)

    canonical_claim_order = list(ledger.vocab.allowed_values("claim_status"))

    claims_by_batch: dict[str, list[dict[str, Any]]] = {}
    for c in state["claims"]:
        claims_by_batch.setdefault(c["batch_id"], []).append(c)
    failures_by_batch: dict[str, list[dict[str, Any]]] = {}
    failures_by_claim: dict[str, list[dict[str, Any]]] = {}
    for f in state["failures"]:
        if f.get("batch_id"):
            failures_by_batch.setdefault(str(f["batch_id"]), []).append(f)
        if f.get("claim_id"):
            failures_by_claim.setdefault(str(f["claim_id"]), []).append(f)

    visible_evidence = [e for e in state["evidence"] if e["visibility"] in allowed_vis]
    hidden_evidence = [e for e in state["evidence"] if e["visibility"] not in allowed_vis]
    ev_by_uri = {e["uri"]: e for e in visible_evidence}
    ev_by_id = {e["evidence_id"]: e for e in visible_evidence}
    hidden_ev_by_uri = {e["uri"]: e for e in hidden_evidence}
    hidden_ev_by_id = {e["evidence_id"]: e for e in hidden_evidence}
    ev_by_batch: dict[str, list[dict[str, Any]]] = {}
    hidden_ev_by_batch: dict[str, list[dict[str, Any]]] = {}
    for e in visible_evidence:
        sm = _safe_json_loads(e["summary_json"], {})
        if sm.get("batch_id"):
            ev_by_batch.setdefault(str(sm["batch_id"]), []).append(e)
    for e in hidden_evidence:
        sm = _safe_json_loads(e["summary_json"], {})
        if sm.get("batch_id"):
            hidden_ev_by_batch.setdefault(str(sm["batch_id"]), []).append(e)

    decisions_by_plan: dict[str, list[dict[str, Any]]] = {}
    for ev in state["events"]:
        if ev["event_type"] == "approve_experiment_plan":
            ep = _safe_json_loads(ev["payload_json"], {})
            pid_ev = str(ep.get("plan_id") or "")
            if pid_ev:
                decisions_by_plan.setdefault(pid_ev, []).append(
                    {
                        "event_id": ev["event_id"],
                        "ledger_seq": int(ev["ledger_seq"]),
                        "title": str(ep.get("title") or pid_ev),
                        "occurred_at": ev["occurred_at"],
                    }
                )

    all_runs: list[dict[str, Any]] = []
    for b in state["batches"]:
        bid = b["batch_id"]
        pid = b["plan_id"]
        plan = plans_by_id.get(pid)
        b_summary = _safe_json_loads(b["summary_json"], {})
        thresholds = _safe_json_loads(plan["thresholds_json"], {}) if plan else {}
        batch_summary_raw = _extract_batch_summary(b_summary)
        model_params = _extract_model_params(b_summary)
        run_name, run_name_source = _extract_run_name_with_source(b_summary)

        actual_ds = str(b.get("dataset_ref") or "")
        design_ds = str(plan.get("dataset_ref") or "") if plan else ""
        ds_val = actual_ds or design_ds
        ds_source = "batch" if actual_ds else ("plan" if design_ds else "missing")
        ds_source_label = _display_label(ledger, "review_value_source", ds_source, ui_lang)
        ds_diff_design = bool(actual_ds and design_ds and actual_ds != design_ds)

        actual_pr = str(b.get("protocol_ref") or "")
        design_pr = str(plan.get("protocol_ref") or "") if plan else ""
        pr_val = actual_pr or design_pr
        pr_source = "batch" if actual_pr else ("plan" if design_pr else "missing")
        pr_source_label = _display_label(ledger, "review_value_source", pr_source, ui_lang)
        pr_diff_design = bool(actual_pr and design_pr and actual_pr != design_pr)

        is_unlinked_route = pid not in linked_plan_ids
        tb_key, tb_label = _time_bucket_for_iso(b.get("recorded_at"))

        raw_claims = claims_by_batch.get(bid, [])
        enriched_claims: list[dict[str, Any]] = []
        status_counts_raw: dict[str, int] = {}
        hidden_ev_ids: set[str] = set()
        for c in raw_claims:
            st = str(c["status"])
            status_counts_raw[st] = status_counts_raw.get(st, 0) + 1
            evv = str(c.get("evidence_version") or "")
            hid_er = hidden_ev_by_uri.get(evv) or hidden_ev_by_id.get(evv.replace("ev://", ""))
            ev_is_restricted = hid_er is not None
            if hid_er is not None:
                hidden_ev_ids.add(str(hid_er["evidence_id"]))
            display_evv = (
                ("[Restricted — cannot view]" if ui_lang == "en" else "[受权限限制，无法查看]")
                if ev_is_restricted
                else evv
            )
            enriched_claims.append(
                {
                    "claim_id": c["claim_id"],
                    "pool_id": c["pool_id"],
                    "comparison_id": c["comparison_id"],
                    "metric_name": c["metric_name"],
                    "evidence_version": display_evv,
                    "evidence_restricted": ev_is_restricted,
                    "value_text": c["value_text"],
                    "numeric_value": c["numeric_value"],
                    "status": st,
                    "status_label": _vocab_label(ledger, "claim_status", st, ui_lang),
                    "has_open_conflict": str(c["claim_id"]) in open_claim_conflicts,
                    "boundary_note": c["boundary_note"] or "",
                    "superseded_by": c.get("superseded_by"),
                    "derived_from_claim_ids": _safe_json_loads(c.get("derived_from_json"), []),
                }
            )

        # Canonical order-independent status list & counts (P0-2)
        citation_statuses = [st for st in canonical_claim_order if st in status_counts_raw] + sorted(
            st for st in status_counts_raw if st not in canonical_claim_order
        )
        citation_status_counts = {st: status_counts_raw[st] for st in citation_statuses}
        citation_breakdown = [
            {
                "status": st,
                "label": _vocab_label(ledger, "claim_status", st, ui_lang),
                "count": citation_status_counts[st],
            }
            for st in citation_statuses
        ]

        run_evidence: list[dict[str, Any]] = []
        seen_uris: set[str] = set()
        for u in b_summary.get("evidence_uris") or []:
            us = str(u)
            hid_u = hidden_ev_by_uri.get(us) or hidden_ev_by_id.get(us.replace("ev://", ""))
            if hid_u is not None:
                hidden_ev_ids.add(str(hid_u["evidence_id"]))
                continue
            er = ev_by_uri.get(us)
            if er and er["uri"] not in seen_uris:
                seen_uris.add(er["uri"])
                run_evidence.append(er)
        for c in raw_claims:
            evv = str(c.get("evidence_version") or "")
            er = ev_by_uri.get(evv) or ev_by_id.get(evv.replace("ev://", ""))
            if er and er["uri"] not in seen_uris:
                seen_uris.add(er["uri"])
                run_evidence.append(er)
        for er in ev_by_batch.get(bid, []):
            if er["uri"] not in seen_uris:
                seen_uris.add(er["uri"])
                run_evidence.append(er)
        for her in hidden_ev_by_batch.get(bid, []):
            hidden_ev_ids.add(str(her["evidence_id"]))

        hidden_evidence_count = len(hidden_ev_ids)
        evidence_access_notice = (
            (
                f"{hidden_evidence_count} linked evidence item(s) restricted and cannot be viewed by current role."
                if ui_lang == "en"
                else f"另有 {hidden_evidence_count} 条关联证据受权限限制，当前角色无法查看。"
            )
            if hidden_evidence_count > 0
            else ""
        )
        # Never leak hidden evidence URIs through raw batch_summary
        if hidden_evidence_count > 0 and isinstance(batch_summary_raw.get("evidence_uris"), list):
            batch_summary_raw = dict(batch_summary_raw)
            batch_summary_raw["evidence_uris"] = [
                ("[Restricted]" if ui_lang == "en" else "[受权限限制]")
                if (hidden_ev_by_uri.get(str(u)) or hidden_ev_by_id.get(str(u).replace("ev://", "")))
                else u
                for u in batch_summary_raw["evidence_uris"]
            ]

        formatted_evidence = [
            {
                "evidence_id": e["evidence_id"],
                "uri": e["uri"],
                "pinned_uri": f"{e['uri']}@sha256:{e['sha256'][:12]}",
                "version": int(e.get("version") or 1),
                "visibility": e["visibility"],
                "visibility_label": _vocab_label(ledger, "evidence_visibility", e["visibility"], ui_lang),
                "availability": e["availability"],
                "availability_label": _vocab_label(ledger, "evidence_availability", e["availability"], ui_lang),
                "sha256_prefix": e["sha256"][:12],
                "summary": _safe_json_loads(e["summary_json"], {}),
            }
            for e in run_evidence
        ]

        run_failures: list[dict[str, Any]] = []
        seen_fids: set[str] = set()
        for f in failures_by_batch.get(bid, []):
            if f["failure_id"] not in seen_fids:
                seen_fids.add(f["failure_id"])
                run_failures.append(f)
        for c in raw_claims:
            for f in failures_by_claim.get(c["claim_id"], []):
                if f["failure_id"] not in seen_fids:
                    seen_fids.add(f["failure_id"])
                    run_failures.append(f)

        formatted_failures = [
            {
                "failure_id": f["failure_id"],
                "failure_kind": f["failure_kind"],
                "failure_kind_label": _vocab_label(ledger, "failure_kind", f["failure_kind"], ui_lang),
                "attribution_status": f["attribution_status"],
                "attribution_label": _vocab_label(ledger, "failure_attribution", f["attribution_status"], ui_lang),
                "summary": f["summary"],
                "root_cause": f["root_cause"],
                "source_ref": _doc_ref(ledger, "06", record_id=f["failure_id"]),
            }
            for f in run_failures
        ]

        has_citable = any(st in ("citable", "citable_restricted") for st in citation_statuses)
        has_hold = "citation_hold" in citation_statuses
        has_non_citable_only = bool(citation_statuses) and not has_citable

        # P0-2: Order-independent summary using core claim_status for single status and review_citation_summary for 0 / multi!
        if not citation_statuses:
            cit_summary_code = "no_claims"
            cit_summary_label = _display_label(ledger, "review_citation_summary", "no_claims", ui_lang)
        elif len(citation_statuses) == 1:
            only_st = citation_statuses[0]
            cit_summary_code = only_st
            cit_summary_label = _vocab_label(ledger, "claim_status", only_st, ui_lang)
        elif has_citable and has_hold:
            cit_summary_code = "mixed_with_hold"
            cit_summary_label = _display_label(ledger, "review_citation_summary", "mixed_with_hold", ui_lang)
        else:
            cit_summary_code = "mixed"
            cit_summary_label = _display_label(ledger, "review_citation_summary", "mixed", ui_lang)

        # P1-1: Never flag empty model_params as missing ledger data
        missing_for_run = [
            k
            for k, val in (
                ("dataset_ref", actual_ds),
                ("protocol_ref", actual_pr),
                ("evidence", bool(formatted_evidence) or hidden_evidence_count > 0),
            )
            if not val
        ]

        has_open_conflict = (bid in open_batch_conflicts) or (pid in open_plan_conflicts)

        all_runs.append(
            {
                "batch_id": bid,
                "run_name": run_name,
                "run_name_source": run_name_source,
                "plan_id": pid,
                "plan_title": plan["title"] if plan else pid,
                "plan_status": plan["status"] if plan else "unknown",
                "plan_status_label": (
                    _vocab_label(ledger, "plan_status", plan["status"], ui_lang)
                    if plan
                    else _display_label(ledger, "review_value_source", "missing", ui_lang)
                ),
                "plan_notes": (plan.get("notes") or "") if plan else "",
                "plan_derived_from": (plan.get("derived_from") or None) if plan else None,
                "is_unlinked_route": is_unlinked_route,
                "is_exploratory": bool(plan["is_exploratory"]) if plan else False,
                "has_open_conflict": has_open_conflict,
                "recorded_at": b["recorded_at"],
                "updated_at": b["updated_at"],
                "time_bucket_key": tb_key,
                "time_bucket_label": tb_label,
                # Separated engineering execution / artifact verification / claim citability!
                "execution_status": b["execution_status"],
                "execution_label": _vocab_label(ledger, "execution_status", b["execution_status"], ui_lang),
                "verification_status": b["verification_status"],
                "verification_label": _vocab_label(ledger, "verification_status", b["verification_status"], ui_lang),
                "citation_statuses": citation_statuses,
                "citation_status_counts": citation_status_counts,
                "citation_breakdown": citation_breakdown,
                "citation_summary_code": cit_summary_code,
                "citation_summary_label": cit_summary_label,
                "has_citable": has_citable,
                "has_citation_hold": has_hold,
                "has_non_citable_only": has_non_citable_only,
                # Experimental conditions (03-05): Design vs Actual explicitly separated!
                "dataset_ref": ds_val,
                "dataset_source": ds_source,
                "dataset_source_label": ds_source_label,
                "design_dataset_ref": design_ds,
                "actual_dataset_ref": actual_ds,
                "dataset_differs_from_design": ds_diff_design,
                "protocol_ref": pr_val,
                "protocol_source": pr_source,
                "protocol_source_label": pr_source_label,
                "design_protocol_ref": design_pr,
                "actual_protocol_ref": actual_pr,
                "protocol_differs_from_design": pr_diff_design,
                "config_version": b["config_version"],
                "manifest_sha256": b["manifest_sha256"],
                "thresholds": thresholds,
                "batch_summary": batch_summary_raw,
                "model_params": model_params,
                "missing_fields": missing_for_run,
                # Claims, failures, decisions, evidence, source traceability
                "claims": enriched_claims,
                "failures": formatted_failures,
                "linked_decisions": decisions_by_plan.get(pid, []),
                "evidence": formatted_evidence,
                "hidden_evidence_count": hidden_evidence_count,
                "evidence_access_notice": evidence_access_notice,
                "source_refs": _collect_doc_refs(
                    ledger,
                    [
                        ("05", f"batch:{bid}"),
                        ("04", pid),
                        ("03", None),
                        *(
                            [("06", formatted_failures[0]["failure_id"])]
                            if formatted_failures
                            else []
                        ),
                    ],
                ),
            }
        )

    # Apply optional filters
    filtered = list(all_runs)
    if plan_id:
        filtered = [r for r in filtered if r["plan_id"] == plan_id]
    if execution_status:
        filtered = [r for r in filtered if r["execution_status"] == execution_status]
    if claim_status:
        if claim_status == "no_claims":
            filtered = [r for r in filtered if not r["citation_statuses"]]
        else:
            filtered = [r for r in filtered if claim_status in r["citation_statuses"]]
    if since:
        filtered = [r for r in filtered if str(r["recorded_at"]) >= since]
    if until:
        filtered = [r for r in filtered if str(r["recorded_at"]) <= until]
    if query and str(query).strip():
        ql = str(query).strip().lower()
        filtered = [
            r
            for r in filtered
            if ql
            in (
                f"{r['batch_id']} {r['plan_id']} {r['plan_title']} {r['dataset_ref']} {r['protocol_ref']} "
                f"{r['config_version']} {json.dumps(r['model_params'], ensure_ascii=False)} "
                + " ".join(f"{c['metric_name']} {c['value_text']}" for c in r["claims"])
            ).lower()
        ]

    comparison = None
    if compare_batch_ids:
        by_id = {r["batch_id"]: r for r in all_runs}
        selected = [by_id[bid] for bid in compare_batch_ids if bid in by_id]
        comparison = build_comparison_matrix(
            selected, baseline_batch_id=baseline_batch_id, lang=ui_lang, ledger=ledger
        )

    return {
        "view": "experiments",
        "lang": ui_lang,
        "role": role,
        **_profile_support_info(ledger, ui_lang),
        "time_field": "recorded_at",
        "total_runs": len(all_runs),
        "filtered_runs": len(filtered),
        "facets": {
            "plans": [
                {"plan_id": p["plan_id"], "title": p["title"], "status": p["status"]}
                for p in state["plans"]
            ],
            "execution_statuses": [
                {"value": v, "label": _vocab_label(ledger, "execution_status", v, ui_lang)}
                for v in ledger.vocab.allowed_values("execution_status")
            ],
            "claim_statuses": [
                {"value": v, "label": _vocab_label(ledger, "claim_status", v, ui_lang)}
                for v in ledger.vocab.allowed_values("claim_status")
            ]
            + [{"value": "no_claims", "label": _display_label(ledger, "review_citation_summary", "no_claims", ui_lang)}],
        },
        "runs": filtered,
        "comparison": comparison,
    }


# ----------------------------------------------------------------------
# View 3: Research Decision Timeline Replay (研究决策时间线回放)
# ----------------------------------------------------------------------


def _find_downstream_in_memory(claims_map: dict[str, dict[str, Any]], root_cid: str) -> list[str]:
    children: dict[str, list[str]] = {}
    for cid, c in claims_map.items():
        for pid in c.get("derived_from_claim_ids", []):
            children.setdefault(str(pid), []).append(cid)
    visited: list[str] = []
    queue = list(children.get(root_cid, []))
    seen = {root_cid}
    while queue:
        nxt = queue.pop(0)
        if nxt in seen:
            continue
        seen.add(nxt)
        visited.append(nxt)
        queue.extend(children.get(nxt, []))
    return visited


def _replay_state_up_to(
    events: list[dict[str, Any]],
    target_seq: int,
    allowed_visibilities: frozenset[str],
) -> dict[str, Any]:
    """Pure read-only deterministic state replay for events with ledger_seq <= target_seq.

    Guarantees ZERO future leakage: events after `target_seq` are never read into the snapshot.
    """
    meta: dict[str, Any] = {
        "project_name": "",
        "profile_name": "",
        "authority_mode": "",
        "active_objective": "",
        "active_plan": "",
        "active_dataset": "",
        "active_protocol": "",
        "ledger_seq": 0,
    }
    plans: dict[str, dict[str, Any]] = {}
    batches: dict[str, dict[str, Any]] = {}
    claims: dict[str, dict[str, Any]] = {}
    failures: dict[str, dict[str, Any]] = {}
    decisions: dict[str, dict[str, Any]] = {}
    conflicts: dict[str, dict[str, Any]] = {}
    evidence: dict[str, dict[str, Any]] = {}
    history_entries: dict[str, dict[str, Any]] = {}

    for ev in events:
        seq = int(ev["ledger_seq"])
        if seq > target_seq:
            break
        meta["ledger_seq"] = seq
        etype = ev["event_type"]
        p = _safe_json_loads(ev["payload_json"], {})
        now = ev["recorded_at"]
        occ = ev["occurred_at"]
        receipt_id = ev.get("approval_receipt_id")

        def _rec_decision() -> None:
            did = str(p.get("decision_id") or f"dec-{ev['event_id']}")
            sup = p.get("supersedes_decision_id")
            if sup and str(sup) in decisions:
                decisions[str(sup)]["status"] = "superseded"
            decisions[did] = {
                "decision_id": did,
                "event_id": ev["event_id"],
                "ledger_seq": seq,
                "title": p.get("title", etype),
                "event_type": etype,
                "status": "active",
                "supersedes_id": sup,
                "grant_scope": p.get("grant_scope", "project"),
                "receipt_id": receipt_id,
                "summary": p.get("summary", ""),
                "actor": ev["actor"],
                "occurred_at": occ,
                "recorded_at": now,
            }

        if etype == "project_initialized":
            meta["project_name"] = str(p.get("project_name", ""))
            meta["profile_name"] = str(p.get("profile_name", ""))
            meta["authority_mode"] = str(p.get("authority_mode", ""))
            meta["active_objective"] = str(p.get("objective_summary", ""))
            meta["active_plan"] = str(p.get("plan_summary", ""))
        elif etype == "authority_migrated":
            meta["authority_mode"] = str(p.get("to_mode", meta["authority_mode"]))
        elif etype == "history_backfill":
            history_entries[str(p["entry_id"])] = {
                "entry_id": str(p["entry_id"]),
                "doc_id": str(p["doc_id"]),
                "title": str(p["title"]),
                "body": str(p["body"]),
                "source_ref": str(p["source_ref"]),
                "recorded_at": now,
                "ledger_seq": seq,
            }
        elif etype == "plan_draft_upserted":
            pid = str(p["plan_id"])
            existing = plans.get(pid)
            if existing is None:
                plans[pid] = {
                    "plan_id": pid,
                    "version": int(p.get("version", 1)),
                    "title": str(p["title"]),
                    "status": "draft",
                    "is_exploratory": bool(p.get("is_exploratory")),
                    "dataset_ref": p.get("dataset_ref"),
                    "protocol_ref": p.get("protocol_ref"),
                    "thresholds": p.get("thresholds", {}),
                    "derived_from": p.get("derived_from"),
                    "notes": p.get("notes", ""),
                    "updated_at": now,
                    "ledger_seq": seq,
                }
            elif existing["status"] == "draft":
                existing.update(
                    {
                        "title": str(p["title"]),
                        "is_exploratory": bool(p.get("is_exploratory")),
                        "dataset_ref": p.get("dataset_ref"),
                        "protocol_ref": p.get("protocol_ref"),
                        "thresholds": p.get("thresholds", {}),
                        "notes": p.get("notes", ""),
                        "updated_at": now,
                        "ledger_seq": seq,
                    }
                )
        elif etype == "plan_abandoned":
            pid = str(p["plan_id"])
            if pid in plans:
                plans[pid]["status"] = "abandoned"
                plans[pid]["notes"] = p.get("reason", "")
                plans[pid]["updated_at"] = now
            fid = str(p.get("failure_id") or f"fail-abn-{pid}")
            failures[fid] = {
                "failure_id": fid,
                "batch_id": None,
                "claim_id": None,
                "failure_kind": "abandoned_route",
                "summary": f"方案 {pid} 已放弃：{p.get('reason', '')}",
                "attribution_status": "accepted_limitation",
                "root_cause": p.get("reason", ""),
                "recorded_at": now,
                "ledger_seq": seq,
            }
        elif etype == "change_active_objective":
            if p.get("objective_summary"):
                meta["active_objective"] = str(p["objective_summary"])
            if p.get("plan_summary"):
                meta["active_plan"] = str(p["plan_summary"])
            _rec_decision()
        elif etype == "activate_dataset_or_protocol":
            if p.get("dataset_ref"):
                meta["active_dataset"] = str(p["dataset_ref"])
            if p.get("protocol_ref"):
                meta["active_protocol"] = str(p["protocol_ref"])
            _rec_decision()
        elif etype == "approve_experiment_plan":
            pid = str(p["plan_id"])
            sup_pid = p.get("supersedes_plan_id")
            if sup_pid and str(sup_pid) in plans:
                plans[str(sup_pid)]["status"] = "superseded"
                plans[str(sup_pid)]["updated_at"] = now
            plans[pid] = {
                "plan_id": pid,
                "version": int(p.get("version", 1)),
                "title": str(p["title"]),
                "status": "frozen",
                "is_exploratory": bool(p.get("is_exploratory")),
                "dataset_ref": p.get("dataset_ref"),
                "protocol_ref": p.get("protocol_ref"),
                "thresholds": p.get("thresholds", {}),
                "derived_from": p.get("derived_from") or sup_pid,
                "notes": p.get("notes", ""),
                "updated_at": now,
                "ledger_seq": seq,
            }
            _rec_decision()
        elif etype == "batch_recorded":
            pid = str(p["plan_id"])
            if pid not in plans:
                plans[pid] = {
                    "plan_id": pid,
                    "version": 1,
                    "title": f"探索补录：{pid}",
                    "status": "draft",
                    "is_exploratory": True,
                    "dataset_ref": p.get("dataset_ref"),
                    "protocol_ref": p.get("protocol_ref"),
                    "thresholds": {},
                    "derived_from": None,
                    "notes": "事后补录探索草稿",
                    "updated_at": now,
                    "ledger_seq": seq,
                }
            bid = str(p["batch_id"])
            existing_b = batches.get(bid)
            if existing_b is None:
                batches[bid] = {
                    "batch_id": bid,
                    "plan_id": pid,
                    "execution_status": str(p["execution_status"]),
                    "verification_status": str(p["verification_status"]),
                    "config_version": str(p.get("config_version", "v1")),
                    "dataset_ref": p.get("dataset_ref"),
                    "protocol_ref": p.get("protocol_ref"),
                    "manifest_sha256": str(p["manifest_sha256"]),
                    "summary": p.get("summary", {}),
                    "recorded_at": now,
                    "updated_at": now,
                    "ledger_seq": seq,
                }
            else:
                # Match db.py ON CONFLICT(batch_id) DO UPDATE semantics
                existing_b.update(
                    {
                        "execution_status": str(p["execution_status"]),
                        "verification_status": str(p["verification_status"]),
                        "manifest_sha256": str(p["manifest_sha256"]),
                        "summary": p.get("summary", {}),
                        "updated_at": now,
                        "ledger_seq": seq,
                    }
                )
            if p["execution_status"] == "finished" and plans[pid]["status"] in ("frozen", "running"):
                plans[pid]["status"] = "closed"
                plans[pid]["updated_at"] = now
            elif p["execution_status"] == "running" and plans[pid]["status"] == "frozen":
                plans[pid]["status"] = "running"
                plans[pid]["updated_at"] = now
            elif p["execution_status"] == "failed_tech":
                fid = f"fail-tech-{bid}"
                failures.setdefault(
                    fid,
                    {
                        "failure_id": fid,
                        "batch_id": bid,
                        "claim_id": None,
                        "failure_kind": "tech_failure",
                        "summary": p.get("failure_summary") or f"批次 {bid} 技术异常中止",
                        "attribution_status": "uninvestigated",
                        "root_cause": p.get("root_cause", ""),
                        "recorded_at": now,
                        "ledger_seq": seq,
                    },
                )
        elif etype == "claim_recorded":
            cid = str(p["claim_id"])
            # Match db.py ON CONFLICT(pool_id, comparison_id, metric_name, evidence_version, batch_id) DO UPDATE
            uniq_key = (
                str(p["pool_id"]),
                str(p["comparison_id"]),
                str(p["metric_name"]),
                str(p["evidence_version"]),
                str(p["batch_id"]),
            )
            existing_cid = next(
                (
                    k
                    for k, v in claims.items()
                    if (v["pool_id"], v["comparison_id"], v["metric_name"], v["evidence_version"], v["batch_id"]) == uniq_key
                ),
                None,
            )
            if existing_cid is not None:
                claims[existing_cid].update(
                    {
                        "value_text": str(p["value_text"]),
                        "numeric_value": p.get("numeric_value"),
                        "updated_at": now,
                        "ledger_seq": seq,
                    }
                )
            else:
                claims[cid] = {
                    "claim_id": cid,
                    "pool_id": uniq_key[0],
                    "comparison_id": uniq_key[1],
                    "metric_name": uniq_key[2],
                    "evidence_version": uniq_key[3],
                    "batch_id": uniq_key[4],
                    "value_text": str(p["value_text"]),
                    "numeric_value": p.get("numeric_value"),
                    "status": str(p.get("status", "unapproved")),
                    "boundary_note": str(p.get("boundary_note", "")),
                    "derived_from_claim_ids": list(p.get("derived_from_claim_ids", [])),
                    "superseded_by": None,
                    "updated_at": now,
                    "ledger_seq": seq,
                }
        elif etype == "adjudicate_claim_status":
            cid = str(p["claim_id"])
            new_status = str(p["new_status"])
            bnote = str(p.get("boundary_note", ""))
            rep = p.get("replacement_claim")
            if rep:
                rep_id = str(rep["claim_id"])
                claims[rep_id] = {
                    "claim_id": rep_id,
                    "pool_id": str(rep["pool_id"]),
                    "comparison_id": str(rep["comparison_id"]),
                    "metric_name": str(rep["metric_name"]),
                    "evidence_version": str(rep["evidence_version"]),
                    "batch_id": str(rep["batch_id"]),
                    "value_text": str(rep["value_text"]),
                    "numeric_value": rep.get("numeric_value"),
                    "status": str(rep.get("status", "citable")),
                    "boundary_note": str(rep.get("boundary_note", bnote)),
                    "derived_from_claim_ids": list(rep.get("derived_from_claim_ids", [])),
                    "superseded_by": None,
                    "updated_at": now,
                    "ledger_seq": seq,
                }
                if cid in claims:
                    claims[cid]["status"] = "superseded"
                    claims[cid]["superseded_by"] = rep_id
                    claims[cid]["updated_at"] = now
                derived_updates = p.get("derived_replacements", {})
                for d_id in _find_downstream_in_memory(claims, cid):
                    if d_id in derived_updates:
                        upd = derived_updates[d_id]
                        new_d_id = str(upd["claim_id"])
                        claims[new_d_id] = {
                            "claim_id": new_d_id,
                            "pool_id": str(upd["pool_id"]),
                            "comparison_id": str(upd["comparison_id"]),
                            "metric_name": str(upd["metric_name"]),
                            "evidence_version": str(upd["evidence_version"]),
                            "batch_id": str(upd["batch_id"]),
                            "value_text": str(upd["value_text"]),
                            "numeric_value": upd.get("numeric_value"),
                            "status": str(upd.get("status", "citable")),
                            "boundary_note": str(upd.get("boundary_note", "")),
                            "derived_from_claim_ids": list(upd.get("derived_from_claim_ids", [rep_id])),
                            "superseded_by": None,
                            "updated_at": now,
                            "ledger_seq": seq,
                        }
                        if d_id in claims:
                            claims[d_id]["status"] = "superseded"
                            claims[d_id]["superseded_by"] = new_d_id
                    elif d_id in claims:
                        claims[d_id]["status"] = "citation_hold"
            else:
                if cid in claims:
                    claims[cid]["status"] = new_status
                    claims[cid]["boundary_note"] = bnote
                    claims[cid]["updated_at"] = now
                if new_status in ("citation_hold", "revoked"):
                    for d_id in _find_downstream_in_memory(claims, cid):
                        if d_id in claims and claims[d_id]["status"] in ("citable", "citable_restricted"):
                            claims[d_id]["status"] = "citation_hold"
            if p.get("record_validity_failure"):
                fid = str(p.get("failure_id") or f"fail-val-{cid}-{seq}")
                failures[fid] = {
                    "failure_id": fid,
                    "batch_id": p.get("batch_id"),
                    "claim_id": cid,
                    "failure_kind": "validity_downgrade",
                    "summary": p.get("summary", f"结论 {cid} 效度裁决更新"),
                    "attribution_status": p.get("attribution_status", "root_caused"),
                    "root_cause": p.get("root_cause", ""),
                    "recorded_at": now,
                    "ledger_seq": seq,
                }
            _rec_decision()
        elif etype == "failure_recorded":
            fid = str(p["failure_id"])
            failures[fid] = {
                "failure_id": fid,
                "batch_id": p.get("batch_id"),
                "claim_id": p.get("claim_id"),
                "failure_kind": str(p["failure_kind"]),
                "summary": str(p["summary"]),
                "attribution_status": str(p.get("attribution_status", "uninvestigated")),
                "root_cause": str(p.get("root_cause", "")),
                "recorded_at": now,
                "ledger_seq": seq,
            }
        elif etype == "evidence_registered":
            if str(p.get("visibility", "public")) in allowed_visibilities:
                eid = str(p["evidence_id"])
                existing_e = evidence.get(eid)
                if existing_e is not None:
                    new_avail = (
                        "hosted_available"
                        if (existing_e["availability"] == "hosted_available" or p.get("availability") == "hosted_available")
                        else "local_only"
                    )
                    existing_e["availability"] = new_avail
                    merged_sum = dict(existing_e.get("summary") or {})
                    merged_sum.update(p.get("summary") or {})
                    existing_e["summary"] = merged_sum
                else:
                    evidence[eid] = {
                        "evidence_id": eid,
                        "uri": str(p["uri"]),
                        "logical_key": str(p.get("logical_key") or eid),
                        "version": int(p.get("version") or 1),
                        "supersedes_evidence_id": p.get("supersedes_evidence_id"),
                        "sha256": str(p["sha256"]),
                        "visibility": str(p["visibility"]),
                        "availability": str(p["availability"]),
                        "source_host": str(p.get("source_host", "")),
                        "summary": dict(p.get("summary") or {}),
                        "registered_at": now,
                        "ledger_seq": seq,
                    }
        elif etype == "conflict_opened":
            conf_id = str(p["conflict_id"])
            conflicts[conf_id] = {
                "conflict_id": conf_id,
                "scope_key": str(p["scope_key"]),
                "target_type": str(p["target_type"]),
                "target_id": str(p["target_id"]),
                "status": "open",
                "existing": p.get("existing", {}),
                "incoming": p.get("incoming", {}),
                "resolution_decision_id": None,
                "created_at": now,
                "resolved_at": None,
                "ledger_seq": seq,
            }
            if p.get("target_type") == "claim":
                tid = str(p["target_id"])
                for cid in [tid] + _find_downstream_in_memory(claims, tid):
                    if cid in claims and claims[cid]["status"] in ("citable", "citable_restricted", "unapproved"):
                        claims[cid]["status"] = "citation_hold"
        elif etype == "conflict_resolved":
            conf_id = str(p["conflict_id"])
            if conf_id in conflicts:
                conflicts[conf_id]["status"] = "resolved"
                conflicts[conf_id]["resolution_decision_id"] = p.get("decision_id")
                conflicts[conf_id]["resolved_at"] = now

    return {
        "meta": meta,
        "plans": plans,
        "batches": batches,
        "claims": claims,
        "failures": failures,
        "decisions": decisions,
        "conflicts": conflicts,
        "evidence": evidence,
        "history_entries": history_entries,
    }


def _compute_later_changes(
    events: list[dict[str, Any]],
    snapshot: dict[str, Any],
    target_seq: int,
    ledger: ResearchLedger,
    ui_lang: str,
    allowed_visibilities: frozenset[str],
) -> list[dict[str, Any]]:
    """Compute events occurring AFTER `target_seq` that revised/downgraded items from `<= target_seq`."""
    is_en = ui_lang == "en"
    existing_claims = snapshot["claims"]
    existing_plans = snapshot["plans"]
    existing_decisions = snapshot["decisions"]
    existing_conflicts = snapshot["conflicts"]
    existing_evidence = snapshot["evidence"]

    changes: list[dict[str, Any]] = []
    for ev in events:
        seq = int(ev["ledger_seq"])
        if seq <= target_seq:
            continue
        etype = ev["event_type"]
        p = _safe_json_loads(ev["payload_json"], {})
        occ = ev["occurred_at"]

        if etype == "adjudicate_claim_status":
            cid = str(p.get("claim_id") or "")
            new_st = str(p.get("new_status") or "")
            if cid in existing_claims:
                old_st = existing_claims[cid]["status"]
                is_downgrade = new_st in ("citation_hold", "revoked", "superseded") or bool(p.get("replacement_claim"))
                ckind = "claim_downgrade" if is_downgrade else "claim_revision"
                eff_to_st = "superseded" if p.get("replacement_claim") else new_st
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": ckind,
                        "change_label": _display_label(ledger, "review_change", ckind, ui_lang),
                        "target_type": "claim",
                        "target_id": cid,
                        "from_status": old_st,
                        "from_status_label": _vocab_label(ledger, "claim_status", old_st, ui_lang),
                        "to_status": eff_to_st,
                        "to_status_label": _vocab_label(ledger, "claim_status", eff_to_st, ui_lang),
                        "summary": p.get("summary")
                        or p.get("title")
                        or f"{cid}: {_vocab_label(ledger, 'claim_status', old_st, ui_lang)} -> {_vocab_label(ledger, 'claim_status', eff_to_st, ui_lang)}",
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id") or f"dec-{ev['event_id']}"),
                    }
                )
        elif etype == "conflict_opened":
            tid = str(p.get("target_id") or "")
            if p.get("target_type") == "claim" and tid in existing_claims:
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "conflict_downgrade",
                        "change_label": _display_label(ledger, "review_change", "conflict_downgrade", ui_lang),
                        "target_type": "claim",
                        "target_id": tid,
                        "summary": f"Conflict {p.get('conflict_id')} on scope {p.get('scope_key')}",
                        "source_ref": _doc_ref(ledger, "08"),
                    }
                )
        elif etype == "conflict_resolved":
            conf_id = str(p.get("conflict_id") or "")
            if conf_id in existing_conflicts and existing_conflicts[conf_id]["status"] == "open":
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "conflict_resolved",
                        "change_label": _display_label(ledger, "review_change", "conflict_resolved", ui_lang),
                        "target_type": "conflict",
                        "target_id": conf_id,
                        "summary": f"Resolved by decision {p.get('decision_id') or '—'}",
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id")),
                    }
                )
        elif etype == "plan_abandoned":
            pid = str(p.get("plan_id") or "")
            if pid in existing_plans:
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "plan_abandoned",
                        "change_label": _display_label(ledger, "review_change", "plan_abandoned", ui_lang),
                        "target_type": "plan",
                        "target_id": pid,
                        "summary": str(p.get("reason") or ""),
                        "source_ref": _doc_ref(ledger, "06", record_id=p.get("failure_id") or f"fail-abn-{pid}"),
                    }
                )
        elif etype == "approve_experiment_plan":
            sup_pid = str(p.get("supersedes_plan_id") or "")
            if sup_pid and sup_pid in existing_plans:
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "plan_superseded",
                        "change_label": _display_label(ledger, "review_change", "plan_superseded", ui_lang),
                        "target_type": "plan",
                        "target_id": sup_pid,
                        "summary": f"{sup_pid} -> {p.get('plan_id')}: {p.get('title', '')}",
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id") or f"dec-{ev['event_id']}"),
                    }
                )
        elif etype in ("change_active_objective", "activate_dataset_or_protocol"):
            sup_did = str(p.get("supersedes_decision_id") or "")
            if sup_did and sup_did in existing_decisions:
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "decision_superseded",
                        "change_label": _display_label(ledger, "review_change", "decision_superseded", ui_lang),
                        "target_type": "decision",
                        "target_id": sup_did,
                        "summary": str(p.get("title") or p.get("summary") or etype),
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id") or f"dec-{ev['event_id']}"),
                    }
                )
            elif etype == "change_active_objective":
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "objective_revised",
                        "change_label": _display_label(ledger, "review_change", "objective_revised", ui_lang),
                        "target_type": "objective",
                        "target_id": str(p.get("decision_id") or ev["event_id"]),
                        "summary": str(p.get("title") or p.get("objective_summary") or ""),
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id") or f"dec-{ev['event_id']}"),
                    }
                )
            elif etype == "activate_dataset_or_protocol":
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "baseline_revised",
                        "change_label": _display_label(ledger, "review_change", "baseline_revised", ui_lang),
                        "target_type": "baseline",
                        "target_id": str(p.get("decision_id") or ev["event_id"]),
                        "summary": str(p.get("title") or p.get("dataset_ref") or p.get("protocol_ref") or ""),
                        "source_ref": _doc_ref(ledger, "07", record_id=p.get("decision_id") or f"dec-{ev['event_id']}"),
                    }
                )
        elif etype == "evidence_registered":
            sup_eid = str(p.get("supersedes_evidence_id") or "")
            if (
                sup_eid
                and sup_eid in existing_evidence
                and str(p.get("visibility", "public")) in allowed_visibilities
            ):
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "evidence_superseded",
                        "change_label": _display_label(ledger, "review_change", "evidence_superseded", ui_lang),
                        "target_type": "evidence",
                        "target_id": sup_eid,
                        "summary": f"{sup_eid} -> {p.get('evidence_id')} (v{p.get('version', 2)})",
                        "source_ref": {"kind": "evidence", "uri": str(p.get("uri", ""))},
                    }
                )
        elif etype == "failure_recorded":
            cid = str(p.get("claim_id") or "")
            bid = str(p.get("batch_id") or "")
            if (cid and cid in existing_claims) or (bid and bid in snapshot["batches"]):
                changes.append(
                    {
                        "ledger_seq": seq,
                        "occurred_at": occ,
                        "change_kind": "later_failure_recorded",
                        "change_label": _display_label(ledger, "review_change", "later_failure_recorded", ui_lang),
                        "target_type": "claim" if cid else "batch",
                        "target_id": cid or bid,
                        "summary": str(p.get("summary") or ""),
                        "source_ref": _doc_ref(ledger, "06", record_id=str(p.get("failure_id") or "")),
                    }
                )

    for ch in changes:
        ch["is_decision_node"] = ch["change_kind"] not in ("evidence_superseded", "later_failure_recorded")
    return changes


def _filter_replay_refs(value, hidden_ids):
    """Hide registered evidence references in replay metadata, never mutate stored events."""
    if not hidden_ids:
        return

    def hidden(ref):
        return (isinstance(ref, str)
                and ref.removeprefix("ev://").split("@sha256:", 1)[0] in hidden_ids)

    if isinstance(value, list):
        for item in value:
            _filter_replay_refs(item, hidden_ids)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "evidence_uris" and isinstance(item, list):
                value[key] = [uri for uri in item if not hidden(uri)]
            elif key in ("evidence_version", "evidence_id", "evidence_ref", "supersedes_evidence_id",
                         "uri", "pinned_uri", "evidence_uris") and hidden(item):
                value[key] = None
            elif isinstance(item, (list, dict)):
                _filter_replay_refs(item, hidden_ids)


def build_timeline_replay_view(
    ledger: ResearchLedger,
    *,
    role: str = "human_approver",
    lang: str | None = None,
    at_seq: int | None = None,
    handoff: bool = False,
    task_id: str | None = None,
    plan_id: str | None = None,
    history_preview: bool = False,
    grouped: bool = False,
    navigation: bool = False,
) -> dict[str, Any]:
    """Build View 3: authoritative ledger_seq decision timeline & strict point-in-time replay."""
    allowed_vis = _allowed_visibilities(role)
    if handoff:
        from .timeline_handoff import build_handoff

        if grouped or navigation or history_preview:
            raise ValidationError("Use handoff separately from grouped, navigation and history_preview")
        for value in (task_id, plan_id):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValidationError("Handoff filters must be nonblank strings")
        uuid, prefix = ledger.read_event_prefix(at_seq)
        cutoff = prefix[-1]["ledger_seq"] if prefix else 0
        snapshot = _replay_state_up_to(prefix, cutoff, allowed_vis)
        return build_handoff(prefix, uuid, cutoff, snapshot, task_id, plan_id)
    if task_id is not None or plan_id is not None:
        raise ValidationError("task_id and plan_id require handoff=true")
    ui_lang = "en" if str(lang or ledger.profile.lang or "zh").lower().startswith("en") else "zh"
    is_en = ui_lang == "en"
    state = ledger.fetch_all_state()
    events = state["events"]
    latest_seq = int(state["meta"].get("ledger_seq", 0))

    if history_preview:
        from .timeline_history import preview

        if role == "blind_reviewer":
            raise PermissionDeniedError("History preview is unavailable to blind reviewers")
        if grouped or navigation:
            raise ValidationError("Request history_preview separately")
        cutoff = latest_seq if at_seq is None else max(0, min(int(at_seq), latest_seq))
        return preview(
            events,
            state["meta"].get("project_uuid"),
            cutoff,
            project_name=state["meta"].get("project_name"),
        )

    # Build ordered timeline node index (every decision/milestone event in authoritative ledger_seq order)
    timeline_nodes: list[dict[str, Any]] = []
    group_payloads = {}
    for ev in events:
        et = ev["event_type"]
        p = _safe_json_loads(ev["payload_json"], {})
        entry = timeline_entry(ledger, et, p, ui_lang)
        if entry is None:
            continue
        type_label, recorded_summary = entry
        if et in ("project_initialized", "plan_abandoned", "conflict_opened", "conflict_resolved", "authority_migrated"):
            type_label = _display_label(ledger, "review_milestone", et, ui_lang)

        title = str(
            p.get("title")
            or p.get("project_name")
            or (
                (f"Abandon {p.get('plan_id')}" if is_en else f"放弃方案 {p.get('plan_id')}")
                if et == "plan_abandoned"
                else ""
            )
            or (
                (f"Conflict {p.get('conflict_id')}" if is_en else f"作用域冲突 {p.get('conflict_id')}")
                if et.startswith("conflict_")
                else ""
            )
            or type_label
        )
        summary = str(
            p.get("summary")
            or p.get("reason")
            or p.get("objective_summary")
            or p.get("dataset_ref")
            or p.get("protocol_ref")
            or ""
        )
        if et in _RECORD_EVENTS:
            title = str(p.get("batch_id") or p.get("title") or p.get("failure_id") or type_label)
            summary = recorded_summary.replace("`", "") if et == "batch_recorded" else recorded_summary
        occ_raw = str(ev.get("occurred_at") or "").strip()
        date_key = occ_raw[:10] if len(occ_raw) >= 10 and occ_raw[4:5] == "-" and occ_raw[7:8] == "-" else ""
        month_key = date_key[:7] if date_key else "unknown"
        is_downgrade = (
            et == "plan_abandoned"
            or et == "conflict_opened"
            or (
                et == "adjudicate_claim_status"
                and (
                    str(p.get("new_status") or "") in ("citation_hold", "revoked", "superseded")
                    or bool(p.get("replacement_claim"))
                )
            )
        )
        if (grouped or navigation) and et == "batch_recorded":
            group_payloads[int(ev["ledger_seq"])] = p
        timeline_nodes.append(
            {
                "ledger_seq": int(ev["ledger_seq"]),
                "event_id": ev["event_id"],
                "event_type": et,
                "type_label": type_label,
                "title": title,
                "summary": summary,
                "actor": ev["actor"],
                "occurred_at": ev["occurred_at"],
                "recorded_at": ev["recorded_at"],
                "date_key": date_key,
                "month_key": month_key,
                "is_downgrade": is_downgrade,
                "grant_scope": p.get("grant_scope", ""),
                "receipt_id": ev.get("approval_receipt_id"),
            }
        )

    # Default to latest milestone node (or latest_seq if none)
    if at_seq is None:
        selected_seq = timeline_nodes[-1]["ledger_seq"] if timeline_nodes else latest_seq
    else:
        selected_seq = max(0, min(int(at_seq), latest_seq))

    navigation_tasks = []
    if grouped or navigation:
        from .timeline_groups import build_group_index

        from .timeline_history import overlay

        # Keep later events reachable as individual nodes, without applying future titles.
        cutoff = selected_seq
        effective = overlay(events, state["meta"].get("project_uuid"), cutoff, group_payloads)
        index = build_group_index(timeline_nodes, effective, cutoff)
        if grouped:
            return index
        navigation_tasks = [item for item in index["items"] if item["kind"] == "task"]

    selected_event = next((e for e in events if int(e["ledger_seq"]) == selected_seq), None)
    selected_payload = _safe_json_loads(selected_event["payload_json"], {}) if selected_event else {}

    # Individual event selection must enforce the same visibility as the registry.
    if (selected_event and selected_event["event_type"] == "evidence_registered"
            and selected_payload.get("visibility") not in allowed_vis):
        raise PermissionDeniedError("Evidence is not available to this role")
    hidden_ids = {e["evidence_id"] for e in state["evidence"] if e["visibility"] not in allowed_vis}
    _filter_replay_refs(selected_payload, hidden_ids)

    # True point-in-time state reconstruction (ZERO future leakage!)
    snapshot = _replay_state_up_to(events, selected_seq, allowed_vis)

    # Decision rationale check: never fabricate rationale or substitute current file text
    raw_rationale = str(
        selected_payload.get("summary")
        or selected_payload.get("reason")
        or selected_payload.get("boundary_note")
        or ""
    ).strip()
    is_record = selected_event is not None and selected_event["event_type"] in _RECORD_EVENTS
    if is_record:
        raw_rationale = ""
    rationale_missing = not is_record and selected_event is not None and not raw_rationale and selected_event["event_type"] != "project_initialized"

    # Explicit "无法还原 / Cannot be reconstructed" items for historical replay
    unreconstructible: list[dict[str, Any]] = []
    is_historical = selected_seq < latest_seq
    cannot_rec_lbl = _display_label(ledger, "review_display", "cannot_reconstruct", ui_lang)
    for doc in ledger.profile.documents:
        if doc.write_rule == "working_writable" and is_historical:
            unreconstructible.append(
                {
                    "doc_id": doc.id,
                    "filename": doc.filename,
                    "title": doc.title,
                    "status": "cannot_reconstruct",
                    "status_label": cannot_rec_lbl,
                    "reason": (
                        f"Working-writable document ({doc.filename}) has no point-in-time snapshot at seq={selected_seq}; "
                        "current file content is NOT substituted."
                        if is_en
                        else f"自由编辑文档（{doc.filename}）在 seq={selected_seq} 处无历史版本快照，标记为「{cannot_rec_lbl}」，不以当前文件内容替代。"
                    ),
                }
            )
    if rationale_missing:
        unreconstructible.append(
            {
                "doc_id": "07",
                "filename": ledger.profile.doc_by_id("07").filename if ledger.profile.doc_by_id("07") else "07",
                "title": "Decision Rationale" if is_en else "该节点决策理由原文",
                "status": "cannot_reconstruct",
                "status_label": cannot_rec_lbl,
                "reason": (
                    f"Event seq={selected_seq} recorded no detailed rationale summary in ledger; cannot be reconstructed."
                    if is_en
                    else f"台账事件 seq={selected_seq} 未记录详细决策理由说明，{cannot_rec_lbl}，不依据后续结果倒推。"
                ),
            }
        )

    later_changes = _compute_later_changes(events, snapshot, selected_seq, ledger, ui_lang, allowed_vis)

    for collection in ("batches", "claims", "conflicts", "evidence"):
        for record in snapshot[collection].values():
            _filter_replay_refs(record, hidden_ids)
    _filter_replay_refs(later_changes, hidden_ids)

    # Format point-in-time lists with bilingual labels
    snap_plans = [
        {
            **pl,
            "status_label": _vocab_label(ledger, "plan_status", pl["status"], ui_lang),
            "source_ref": _doc_ref(ledger, "04", record_id=pl["plan_id"]),
        }
        for pl in sorted(snapshot["plans"].values(), key=lambda x: (int(x.get("ledger_seq", 0)), x["plan_id"]))
    ]
    snap_claims = [
        {
            **cl,
            "status_label": _vocab_label(ledger, "claim_status", cl["status"], ui_lang),
        }
        for cl in sorted(snapshot["claims"].values(), key=lambda x: (x["pool_id"], x["comparison_id"], x["metric_name"], x["claim_id"]))
    ]
    snap_conflicts = [
        {
            **cf,
            "status_label": _vocab_label(ledger, "conflict_status", cf["status"], ui_lang),
        }
        for cf in sorted(snapshot["conflicts"].values(), key=lambda x: int(x.get("ledger_seq", 0)))
    ]
    snap_evidence = [
        {
            **ev_item,
            "pinned_uri": f"{ev_item['uri']}@sha256:{ev_item['sha256'][:12]}",
            "visibility_label": _vocab_label(ledger, "evidence_visibility", ev_item["visibility"], ui_lang),
            "availability_label": _vocab_label(ledger, "evidence_availability", ev_item["availability"], ui_lang),
        }
        for ev_item in sorted(snapshot["evidence"].values(), key=lambda x: int(x.get("ledger_seq", 0)))
    ]
    snap_failures = [
        {
            **fl,
            "failure_kind_label": _vocab_label(ledger, "failure_kind", fl["failure_kind"], ui_lang),
            "attribution_label": _vocab_label(ledger, "failure_attribution", fl["attribution_status"], ui_lang),
            "source_ref": _doc_ref(ledger, "06", record_id=fl["failure_id"]),
        }
        for fl in sorted(snapshot["failures"].values(), key=lambda x: int(x.get("ledger_seq", 0)))
    ]
    snap_decisions = [
        {
            **dc,
            "status_label": _vocab_label(ledger, "decision_status", dc["status"], ui_lang),
            "source_ref": _doc_ref(ledger, "07", record_id=dc["decision_id"]),
        }
        for dc in sorted(snapshot["decisions"].values(), key=lambda x: int(x.get("ledger_seq", 0)))
    ]

    selected_node_info = None
    if selected_event is not None:
        matched_tl = next((n for n in timeline_nodes if n["ledger_seq"] == selected_seq), None)
        sel_title = (
            matched_tl["title"]
            if matched_tl
            else str(
                selected_payload.get("title")
                or selected_payload.get("project_name")
                or selected_event["event_type"]
            )
        )
        sel_type_label = matched_tl["type_label"] if matched_tl else selected_event["event_type"]
        source_specs = [("TIMELINE", None)]
        if selected_event["event_type"] == "batch_recorded":
            source_specs.insert(0, ("05", f"batch:{selected_payload['batch_id']}"))
        elif selected_event["event_type"] == "failure_recorded":
            source_specs.insert(0, ("06", selected_payload.get("failure_id")))
        elif selected_event["event_type"] == "history_backfill":
            source_specs.insert(0, (selected_payload["doc_id"], selected_payload.get("entry_id")))
        elif selected_event["event_type"] not in ("timeline_linked", "timeline_unlinked"):
            source_specs.insert(0, ("07", selected_payload.get("decision_id") or f"dec-{selected_event['event_id']}"))
        selected_node_info = {
            "record_summary": matched_tl["summary"] if is_record and matched_tl else None,
            "ledger_seq": selected_seq,
            "event_id": selected_event["event_id"],
            "event_type": selected_event["event_type"],
            "type_label": sel_type_label,
            "actor": selected_event["actor"],
            "occurred_at": selected_event["occurred_at"],
            "recorded_at": selected_event["recorded_at"],
            "title": sel_title,
            "grant_scope": str(selected_payload.get("grant_scope") or ""),
            "receipt_id": selected_event.get("approval_receipt_id"),
            "rationale": raw_rationale,
            "rationale_missing": rationale_missing,
            "payload": selected_payload,
            "source_refs": _collect_doc_refs(ledger, source_specs),
        }

    return {
        "view": "timeline",
        "lang": ui_lang,
        "role": role,
        **_profile_support_info(ledger, ui_lang),
        "latest_seq": latest_seq,
        "selected_seq": selected_seq,
        "is_historical_replay": is_historical,
        "timeline_nodes": timeline_nodes,
        **({"navigation_tasks": navigation_tasks} if navigation else {}),
        "selected_node": selected_node_info,
        "state_at_seq": {
            "meta": snapshot["meta"],
            "plans": snap_plans,
            "batches": sorted(snapshot["batches"].values(), key=lambda x: int(x.get("ledger_seq", 0))),
            "claims": snap_claims,
            "conflicts": snap_conflicts,
            "open_conflicts": [c for c in snap_conflicts if c["status"] == "open"],
            "failures": snap_failures,
            "evidence": snap_evidence,
            "decisions": snap_decisions,
        },
        "unreconstructible_items": unreconstructible,
        "later_changes": later_changes,
    }


# ----------------------------------------------------------------------
# Authorized Read-Only Source Traceability (原始文件/证据溯源)
# ----------------------------------------------------------------------


def read_traceable_source(
    ledger: ResearchLedger,
    *,
    role: str = "human_approver",
    doc_id: str | None = None,
    evidence_ref: str | None = None,
    record_id: str | None = None,
    offset: int = 0,
    limit: int = 16384,
) -> dict[str, Any]:
    """Read an authorized project ledger document (`00`..`08`, `TIMELINE`, `README`) or `ev://` slice.

    Strictly rejects arbitrary filesystem paths and NEVER accesses `notes/`!
    """
    _allowed_visibilities(role)
    safe_limit = max(256, min(32768, int(limit)))
    safe_offset = max(0, int(offset))

    if evidence_ref:
        store = EvidenceStore(ledger)
        return {
            "kind": "evidence",
            "record_id": record_id,
            **store.read_evidence_slice(
                evidence_ref=evidence_ref,
                role=role,
                offset=safe_offset,
                limit=safe_limit,
            ),
        }

    if not doc_id:
        raise ValidationError("Must provide either doc_id or evidence_ref")

    clean_doc = str(doc_id).strip()
    if "/" in clean_doc or "\\" in clean_doc or ".." in clean_doc:
        raise EvidenceSecurityError(f"非法文档标识：{doc_id!r}")

    spec = ledger.profile.doc_by_id(clean_doc)
    if spec is None:
        raise ValidationError(f"未在项目模板白名单中找到文档：{clean_doc!r}")

    target = ensure_within_root(ledger.root, ledger.root / spec.filename)
    if not target.exists() or not target.is_file():
        return {
            "kind": "doc",
            "doc_id": spec.id,
            "filename": spec.filename,
            "title": spec.title,
            "write_rule": spec.write_rule,
            "record_id": record_id,
            "exists": False,
            "content": "",
            "matched_excerpt": "",
        }

    full_text = target.read_text(encoding="utf-8", errors="replace")
    matched_excerpt = ""
    if record_id:
        marker = f"<!-- ENTRY:{record_id} -->"
        if marker in full_text:
            start = full_text.index(marker)
            next_idx = full_text.find("<!-- ENTRY:", start + len(marker))
            matched_excerpt = full_text[start : (next_idx if next_idx != -1 else len(full_text))].strip()
        elif record_id in full_text:
            pos = full_text.index(record_id)
            lo = max(0, pos - 240)
            hi = min(len(full_text), pos + 1000)
            matched_excerpt = full_text[lo:hi].strip()

    chunk = full_text[safe_offset : safe_offset + safe_limit]
    return {
        "kind": "doc",
        "doc_id": spec.id,
        "filename": spec.filename,
        "title": spec.title,
        "write_rule": spec.write_rule,
        "record_id": record_id,
        "exists": True,
        "offset": safe_offset,
        "total_chars": len(full_text),
        "has_more": (safe_offset + len(chunk)) < len(full_text),
        "matched_excerpt": matched_excerpt,
        "content": chunk,
    }


def render_research_review_html(
    *,
    lang: str = "zh",
    transport: str = "local_http",
    local_config: dict[str, Any] | None = None,
) -> str:
    """Delegate single-file HTML rendering to `review_ui.py` (following the window architecture)."""
    from .review_ui import render_research_review_html as _render

    return _render(lang=lang, transport=transport, local_config=local_config)
