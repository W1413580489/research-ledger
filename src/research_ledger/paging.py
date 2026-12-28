"""Opt-in pages for progress and evidence. Counts refer to the same read as the rows."""
import json

from .errors import ValidationError


PAGE_FIELDS = {
    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
    "offset": {"type": "integer", "minimum": 0},
}


def page_bounds(args):
    offset, limit = args.get("offset", 0), args.get("limit", 10)
    if type(offset) is not int or not 0 <= offset < 2**63 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValidationError("Expected offset >= 0 and limit 1..100")
    return offset, limit


def page_info(total, offset, limit):
    return {"total": total, "offset": offset, "limit": limit,
            "next_offset": offset + limit if offset + limit < total else None}


def needs_attention(batch):
    summary = json.loads(batch.get("summary_json") or "{}")
    return (batch["execution_status"] != "finished"
            or batch["verification_status"] not in ("verified", "pending_verify")
            or not isinstance(summary, dict) or bool(summary.get("drift_flags")))


def batch_page(state, args):
    offset, limit = page_bounds(args)
    plan = args.get("plan_id")
    attention = args.get("attention_only", False)
    if type(attention) is not bool or ("plan_id" in args and (not isinstance(plan, str) or not plan.strip())):
        raise ValidationError("Expected a non-empty plan_id and boolean attention_only")
    batches = state["batches"]
    hits = []
    flagged = pending = matched = 0
    for batch in reversed(batches):
        alert = needs_attention(batch)
        flagged += alert
        pending += batch["verification_status"] == "pending_verify"
        if (not plan or plan == batch["plan_id"]) and (not attention or alert):
            if offset <= matched < offset + limit:
                hits.append(batch)
            matched += 1
    info = dict(page_info(matched, offset, limit), plan_id=plan, attention_only=attention,
                global_total=len(batches), global_attention=flagged, global_pending_verify=pending)
    return dict(state, batches=hits, batch_page=info), info

