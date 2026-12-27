"""Read-only timeline index. Input must be in ledger order for one archive."""
from collections import defaultdict
from typing import Any

FIELDS = ("task_id", "task_title", "group_id", "group_title")
MAX_LABEL_LENGTH = 160


def timeline_group_schema() -> dict:
    return {
        "type": "object",
        "description": (
            "Optional for new runs with known membership. Use stable public labels, no paths or secrets. "
            "Group builds, regressions and device checks separately under a development goal, or group "
            "replicates by design under a research question. Give each run, retry and seed a distinct "
            "batch_id. Use get_plan(include_groups=true) or list_timeline_groups. Reuse task_id + group_id, or pass task_title "
            "and optional group_title for server creation. For a new group under a task pass task_id and group_title. "
            "Omit the tag on same-manifest status updates. Legacy four-field inputs remain supported."
        ),
        "anyOf": [{"required":["task_title"]},{"required":["task_id"]}],
        "properties": {
            key: {"type": "string", "minLength": 1, "maxLength": MAX_LABEL_LENGTH, "pattern": r"\S"}
            for key in FIELDS
        },
    }


def _membership(payload):
    summary = payload.get("summary")
    tag = summary.get("timeline_group") if isinstance(summary, dict) else None
    if not isinstance(tag, dict):
        return None
    values = (payload.get("plan_id"), *(tag.get(k) for k in FIELDS))
    if not all(isinstance(v, str) and v.strip() and len(v) <= MAX_LABEL_LENGTH for v in values):
        return None
    refs = (payload.get("dataset_ref"), payload.get("protocol_ref"))
    if any(v is not None and not isinstance(v, str) for v in refs):
        return None
    return ((values[0], *refs), *values[1:])


def build_group_index(nodes: list[dict[str, Any]], batches: dict[int, dict], cutoff: int) -> dict:
    """Index each visible event exactly once. Preserve ambiguous histories as singletons."""
    visible = [n for n in nodes if n["ledger_seq"] <= cutoff]
    memberships = defaultdict(set)
    task_names = defaultdict(set)
    group_names = defaultdict(set)
    for n in visible:
        p = batches.get(n["ledger_seq"])
        if not p or not p.get("batch_id"):
            continue
        key = _membership(p)
        memberships[p["batch_id"]].add(key)
        if key:
            plan, task, title, group, label = key
            task_names[plan, task].add(title)
            group_names[plan, task, group].add(label)

    tasks, groups, singles = {}, {}, []
    for n in visible:
        seq = n["ledger_seq"]
        p = batches.get(seq, {})
        key = _membership(p)
        if key:
            plan, task, title, group, label = key
        if (not key or not p.get("batch_id") or len(memberships[p["batch_id"]]) != 1
                or len(task_names[plan, task]) != 1 or len(group_names[plan, task, group]) != 1):
            singles.append({"kind": "event", "last_seq": seq, "node": n})
            continue
        parent = tasks.setdefault((plan, task), {
            "kind": "task", "plan_id": plan[0], "task_id": task, "title": title,
            "dataset_ref": plan[1], "protocol_ref": plan[2],
            "first_seq": seq, "groups": [], "event_count": 0,
        })
        if (plan, task, group) not in groups:
            groups[plan, task, group] = {"group_id": group, "title": label, "runs": {}}
            parent["groups"].append(groups[plan, task, group])
        bucket = groups[plan, task, group]
        parent["last_seq"] = seq
        parent["event_count"] += 1
        run = bucket["runs"].setdefault(p["batch_id"], {
            "batch_id": p["batch_id"], "sequences": [], "had_exception": False,
        })
        run["sequences"].append(seq)
        run["execution_status"] = p["execution_status"]
        run["verification_status"] = p["verification_status"]
        run["had_exception"] |= (p["execution_status"] in ("failed_tech", "interrupted")
                                 or p["verification_status"] == "verify_failed")

    for parent in tasks.values():
        parent.update(run_count=0, exception_runs=0, pending_runs=0)
        for bucket in parent["groups"]:
            runs = list(bucket["runs"].values())
            bucket.update(runs=runs, run_count=len(runs),
                          exception_runs=sum(r["had_exception"] for r in runs),
                          pending_runs=sum(r["verification_status"] == "pending_verify" for r in runs))
            for field in ("run_count", "exception_runs", "pending_runs"):
                parent[field] += bucket[field]
    items = sorted([*singles, *tasks.values()], key=lambda item: item["last_seq"])
    return {"view": "timeline_groups", "selected_seq": cutoff, "event_count": len(visible), "items": items}
