"""History suggestions and reversible navigation metadata. No changes to batch projections."""
from collections import defaultdict
import json

from .errors import ValidationError
from .timeline_groups import FIELDS, _membership, build_group_index

LINK = "timeline_linked"
UNDO = "timeline_unlinked"
SCOPE = ("plan_id", "dataset_ref", "protocol_ref", "config_version")


def active_links(events, project_uuid, cutoff):
    active = {}
    for ev in events:
        if ev["ledger_seq"] > cutoff:
            break
        kind = ev["event_type"]
        if kind not in (LINK, UNDO) or ev["actor"] != "human_approver":
            continue
        p = json.loads(ev["payload_json"])
        if not project_uuid or p["project_uuid"] != project_uuid:
            continue
        if kind == LINK:
            active[ev["event_id"]] = p
        else:
            active.pop(p["link_event_id"], None)
    return active


def overlay(events, project_uuid, cutoff, batches):
    """Apply only exact source events. Concurrent overlapping Git links stay ungrouped."""
    links = active_links(events, project_uuid, cutoff)
    if not links and not any(e["event_type"] == LINK and e["ledger_seq"] <= cutoff for e in events):
        return batches
    tags = defaultdict(list)
    for link in links.values():
        if "edit" in link:
            continue
        for eid in link["event_ids"]:
            tags[eid].append(link["timeline_group"])
    result = batches.copy()
    for ev in events:
        seq = ev["ledger_seq"]
        if seq > cutoff:
            break
        choices = tags.get(ev["event_id"])
        if seq in batches and choices and len(choices) == 1:
            p = batches[seq]
            summary = p.get("summary", {})
            if isinstance(summary, dict) and "timeline_group" not in summary:
                result[seq] = {**p, "summary": {**summary, "timeline_group": choices[0]}}
    from .group_directory import apply_edits
    return apply_edits(events,project_uuid,cutoff,result,links)


def preview(events, project_uuid, cutoff):
    links = active_links(events, project_uuid, cutoff)
    linked = {eid for link in links.values() if "edit" not in link for eid in link["event_ids"]}
    histories = defaultdict(list)
    nodes, batches = [], {}
    for ev in events:
        if ev["ledger_seq"] > cutoff:
            break
        if ev["event_type"] == "batch_recorded":
            p = json.loads(ev["payload_json"])
            histories[p["batch_id"]].append((ev, p))
            nodes.append(ev)
            batches[ev["ledger_seq"]] = p

    # A title collision across distinct batches also prevents grouping in the actual timeline.
    effective = overlay(events, project_uuid, cutoff, batches)
    index = build_group_index(nodes, effective, cutoff)
    standalone = {item["last_seq"] for item in index["items"] if item["kind"] == "event"}
    buckets = defaultdict(list)
    unclassified = []
    tagged = 0
    for bid, rows in histories.items():
        last = rows[-1][1]
        run = dict(batch_id=bid, event_ids=[e["event_id"] for e, _ in rows],
                   sequences=[e["ledger_seq"] for e, _ in rows],
                   execution_status=last["execution_status"], verification_status=last["verification_status"],
                   had_exception=any(p["execution_status"] in ("failed_tech", "interrupted")
                                     or p["verification_status"] == "verify_failed" for _, p in rows))
        keys = [tuple(p.get(k) for k in SCOPE) for _, p in rows]
        summaries = [p.get("summary", {}) for _, p in rows]
        grouped = all(e["ledger_seq"] not in standalone for e, _ in rows)
        if grouped and all(e["event_id"] in linked for e, _ in rows):
            continue
        if any(e["event_id"] in linked for e, _ in rows):
            reason = "partial_link"
        elif any(not isinstance(s, dict) for s in summaries):
            reason = "invalid_summary"
        elif any("timeline_group" in s for s in summaries):
            if grouped:
                tagged += 1
                continue
            reason = "conflicting_tags"
        elif not isinstance(bid, str) or not bid.strip() or not keys[0][0] or any(
                v is not None and (not isinstance(v, str) or not v.strip()) for v in keys[0]):
            reason = "invalid_scope"
        elif any(k != keys[0] for k in keys[1:]) or len({p.get("manifest_sha256") for _, p in rows}) != 1:
            reason = "conflicting_history"
        else:
            buckets[keys[0]].append(run)
            continue
        unclassified.append(dict(run, reason=reason))

    candidates = []
    for key, runs in buckets.items():
        if len(runs) < 2:
            unclassified.append(dict(runs[0], reason="single_run"))
            continue
        candidates.append(dict(scope=dict(zip(SCOPE, key)), reason="same_recorded_scope",
                               members=runs, run_count=len(runs),
                               exception_runs=sum(r["had_exception"] for r in runs),
                               pending_runs=sum(r["verification_status"] == "pending_verify" for r in runs)))
    return dict(view="history_preview", project_uuid=project_uuid, selected_seq=cutoff,
                candidates=candidates, unclassified=unclassified, tagged_runs=tagged,
                active_links=[dict(link_event_id=k, **v) for k, v in links.items()])


def prepare(events, project_uuid, *, batch_ids=None, timeline_group=None, undo=None):
    """Validate the exact human selection, including collisions with existing display labels."""
    cutoff = events[-1]["ledger_seq"] if events else 0
    base = dict(project_uuid=project_uuid, expected_seq=cutoff)
    if not project_uuid:
        raise ValidationError("Archive UUID required")
    if undo:
        active = active_links(events, project_uuid, cutoff)
        link = active.get(undo)
        if link:
            for later in list(active.values())[list(active).index(undo)+1:]:
                if set(link["batch_ids"]).intersection(later["batch_ids"]):
                    raise ValidationError("Undo later overlapping edits first")
        if not link or batch_ids or timeline_group is not None:
            raise ValidationError("Select one active link to undo")
        return dict(base, link_event_id=undo, event_ids=link["event_ids"],
                    batch_ids=link["batch_ids"], timeline_group=link["timeline_group"])
    if (not isinstance(timeline_group, dict) or set(timeline_group) != set(FIELDS)
            or not _membership(dict(plan_id="p", summary=dict(timeline_group=timeline_group)))):
        raise ValidationError("Supply exactly four nonblank timeline fields, each at most 160 characters")
    if not batch_ids or len(set(batch_ids)) < 2 or len(set(batch_ids)) != len(batch_ids):
        raise ValidationError("Select at least two distinct candidate runs")
    selected = set(batch_ids)
    for group in preview(events, project_uuid, cutoff)["candidates"]:
        members = [m for m in group["members"] if m["batch_id"] in selected]
        if len(members) == len(selected):
            break
    else:
        raise ValidationError("Select unlinked runs from one candidate only")
    nodes = [e for e in events if e["event_type"] == "batch_recorded"]
    batches = overlay(events, project_uuid, cutoff,
                      {e["ledger_seq"]: json.loads(e["payload_json"]) for e in nodes})
    for m in members:
        for seq in m["sequences"]:
            p = batches[seq]
            batches[seq] = {**p, "summary": {**p.get("summary", {}), "timeline_group": timeline_group}}
    index = build_group_index(nodes, batches, cutoff)
    if any(item["kind"] == "event" and batches[item["last_seq"]]["batch_id"] in selected
           for item in index["items"]):
        raise ValidationError("Conflicting task or group title. Choose consistent labels")
    return dict(base, scope=group["scope"], timeline_group=timeline_group,
                batch_ids=[m["batch_id"] for m in members],
                event_ids=[eid for m in members for eid in m["event_ids"]],
                exception_runs=sum(m["had_exception"] for m in members),
                pending_runs=sum(m["verification_status"] == "pending_verify" for m in members))
