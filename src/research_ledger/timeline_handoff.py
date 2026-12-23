"""Compact, role-filtered timeline handoffs. No evidence contents or free-form run summaries."""
import json
from collections import defaultdict

from .timeline_groups import build_group_index
from .timeline_history import overlay

SAMPLE_LIMIT = 3


def _exception(p):
    return p["execution_status"] in ("interrupted", "failed_tech") or p["verification_status"] == "verify_failed"


def build_handoff(events, uuid, cutoff, snapshot, task_id=None, plan_id=None):
    nodes = [e for e in events if e["event_type"] == "batch_recorded"]
    batches = {e["ledger_seq"]: json.loads(e["payload_json"]) for e in nodes}
    effective = overlay(events, uuid, cutoff, batches)
    index = build_group_index(nodes, effective, cutoff)
    times = {e["ledger_seq"]: e["recorded_at"] for e in nodes}
    sequences = defaultdict(list)
    for seq, p in batches.items():
        sequences[p["batch_id"]].append(seq)

    # Resolve all references against the authorized, point-in-time evidence registry.
    registry = snapshot["evidence"]
    refs = defaultdict(set)
    risks = defaultdict(list)
    claims = snapshot["claims"]

    def add_ref(bid, ref):
        if isinstance(ref, str):
            ev = registry.get(ref.removeprefix("ev://"))
            if ev and ev["uri"] == "ev://" + ev["evidence_id"]:
                refs[bid].add(ev["uri"])

    for ev in registry.values():
        bid = ev["summary"].get("batch_id")
        if isinstance(bid, str):
            add_ref(bid, ev["uri"])
    for bid, batch in snapshot["batches"].items():
        summary = batch.get("summary")
        uris = summary.get("evidence_uris") if isinstance(summary, dict) else None
        if isinstance(uris, list):
            for uri in uris:
                add_ref(bid, uri)
    for claim in claims.values():
        bid = claim["batch_id"]
        add_ref(bid, claim["evidence_version"])
        if claim["status"] in ("citation_hold", "revoked", "unapproved", "citable_restricted"):
            risks[bid].append((claim["status"], claim["ledger_seq"]))
    for failure in snapshot["failures"].values():
        if failure["attribution_status"] in ("uninvestigated", "root_caused"):
            bid = failure["batch_id"] or claims.get(failure["claim_id"], {}).get("batch_id")
            risks[bid].append(("open_failures", failure["ledger_seq"]))
    for conflict in snapshot["conflicts"].values():
        if conflict["status"] != "open":
            continue
        target = conflict["target_id"]
        bid = target if conflict["target_type"] == "batch" else None
        if conflict["target_type"] == "claim":
            bid = claims.get(target, {}).get("batch_id")
        risks[bid].append(("open_conflicts", conflict["ledger_seq"]))

    def summarize(ids):
        # Count independent batches once, even when their status changed repeatedly.
        seqs = [s for bid in ids for s in sequences[bid]]
        timestamps = [times[s] for s in seqs]
        by_kind = defaultdict(list)
        exceptions = []
        evidence = set()
        for bid in ids:
            history = sequences[bid]
            latest = batches[history[-1]]
            for kind, seq in risks[bid]:
                by_kind[kind].append(seq)
            if latest["verification_status"] == "pending_verify":
                by_kind["pending_verify"].append(history[-1])
            if latest["execution_status"] == "running":
                by_kind["running"].append(history[-1])
            if _exception(latest):
                by_kind["current_exceptions"].append(history[-1])
            last_error = next((s for s in reversed(history) if _exception(batches[s])), None)
            if last_error is not None:
                exceptions.append(last_error)
            evidence.update(refs[bid])
        return {
            "first_seq": min(seqs), "last_seq": max(seqs),
            "recorded_from": min(timestamps), "recorded_to": max(timestamps),
            "run_count": len(ids), "exception_runs": len(exceptions),
            "exception_seqs": sorted(exceptions, reverse=True)[:SAMPLE_LIMIT],
            "attention": {k: {"count": len(v), "seqs": sorted(v, reverse=True)[:SAMPLE_LIMIT]}
                          for k, v in sorted(by_kind.items())},
            "visible_evidence_count": len(evidence), "evidence_uris": sorted(evidence)[:SAMPLE_LIMIT],
        }

    tasks, unmatched = [], set()
    for item in index["items"]:
        if item["kind"] == "event":
            unmatched.add(batches[item["last_seq"]]["batch_id"])
            continue
        if (task_id and item["task_id"] != task_id) or (plan_id and item["plan_id"] != plan_id):
            continue
        ids = [r["batch_id"] for g in item["groups"] for r in g["runs"]]
        scope = {k: item[k] for k in ("task_id", "title", "plan_id", "dataset_ref", "protocol_ref")}
        tasks.append({**scope, **summarize(ids)})
    unassigned = [seq for bid, rows in risks.items() if bid not in sequences for _, seq in rows]
    result = {
        "view": "timeline_handoff", "project_uuid": uuid, "selected_seq": cutoff,
        "sample_limit": SAMPLE_LIMIT, "tasks": list(reversed(tasks)),
        "archive_ungrouped_runs": len(unmatched),
        "archive_unassigned_alerts": len(unassigned),
    }
    if unassigned:
        result["unassigned_seqs"] = sorted(unassigned, reverse=True)[:SAMPLE_LIMIT]
    if unmatched and not (task_id or plan_id):
        result["ungrouped"] = summarize(sorted(unmatched))
    return result
