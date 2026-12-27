"""Scoped timeline group directory derived from the immutable event prefix."""

import json
import re
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from itertools import combinations

from .errors import ValidationError
from .timeline_groups import FIELDS, MAX_LABEL_LENGTH, _membership, build_group_index
from .timeline_history import overlay

SCOPE = ("plan_id", "dataset_ref", "protocol_ref")
WINDOW = timedelta(days=1)


def normalize(s):
    return re.sub(r"[\s_-]+", "", unicodedata.normalize("NFKC", s).casefold())


def valid(s):
    return isinstance(s, str) and 0 < len(s) <= MAX_LABEL_LENGTH and bool(normalize(s)) and s.isprintable()


def scope(p):
    return tuple(p.get(k) for k in SCOPE)


def directory(events, uuid, cutoff, plan=None):
    nodes, batches, conflicts = [], {}, []
    for row in events:
        if row["ledger_seq"] > cutoff:
            break
        if row["event_type"] != "batch_recorded":
            continue
        p = json.loads(row["payload_json"])
        nodes.append(row)
        batches[row["ledger_seq"]] = p
        if p.get("timeline_group_conflict") and (plan is None or p["plan_id"] == plan):
            conflicts.append(dict(batch_id=p["batch_id"], seq=row["ledger_seq"]))
    batches = overlay(events, uuid, cutoff, batches)
    index = build_group_index(nodes, batches, cutoff)
    times = {n["ledger_seq"]: n["recorded_at"] for n in nodes}
    rows = []
    for task in index["items"]:
        if task["kind"] != "task" or (plan is not None and task["plan_id"] != plan):
            continue
        for g in task["groups"]:
            seqs = sorted(s for run in g["runs"] for s in run["sequences"])
            last = seqs[-1]
            seeds = set()
            for run in g["runs"]:
                first = batches[run["sequences"][0]]["summary"]
                if not any(first.get(k) is not None for k in ("seed", "random_seed")):
                    seeds.add(None)
            for s in seqs:
                summary = batches[s]["summary"]
                for k in ("seed", "random_seed"):
                    if summary.get(k) is not None:
                        seed = summary[k]
                        if type(seed) is int or (isinstance(seed, str) and seed.strip()):
                            seeds.add(json.dumps(seed))
                        else:
                            seeds.add(None)
            rows.append(
                dict(
                    plan_id=task["plan_id"],
                    dataset_ref=task["dataset_ref"],
                    protocol_ref=task["protocol_ref"],
                    task_id=task["task_id"],
                    task_title=task["title"],
                    group_id=g["group_id"],
                    group_title=g["title"],
                    last_seq=last,
                    last_activity=times[last],
                    member_count=g["run_count"],
                    _runs=g["runs"],
                    _seqs=seqs,
                    _seeds=seeds,
                )
            )
    return sorted(rows, key=lambda r: r["last_seq"], reverse=True), conflicts


def _near(a, b):
    aliases = {
        "回归测试": "regression",
        "回归": "regression",
        "构建": "build",
        "实机": "device",
        "regressiontest": "regression",
        "单元测试": "unittest",
    }
    a, b = (aliases.get(normalize(s), normalize(s)) for s in (a, b))
    return a == b or (
        min(len(a), len(b)) >= 6
        and re.findall(r"\d+", a) == re.findall(r"\d+", b)
        and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.92
    )


def compatible(a, b, academic):
    if scope(a) != scope(b):
        return False
    if academic:
        if (
            not (a["protocol_ref"] or "").strip()
            or None in a["_seeds"]
            or len(a["_seeds"]) != 1
            or a["_seeds"] != b["_seeds"]
        ):
            return False
    return True


def nearby(a, b, window):
    try:
        return abs(datetime.fromisoformat(a) - datetime.fromisoformat(b)) <= window
    except (TypeError, ValueError):
        return False


def group_events(conn):
    # Keep cross-plan batch collisions visible to the same index used by historical replay.
    return conn.execute(
        "SELECT ledger_seq, event_id, actor, event_type, recorded_at, payload_json FROM events "
        "WHERE event_type IN ('batch_recorded','timeline_linked','timeline_unlinked') ORDER BY ledger_seq"
    ).fetchall()


def list_groups(ledger, plan_id, limit=10, *, include_plan=False):
    if not valid(plan_id) or type(limit) is not int or not 1 <= limit <= 50:
        raise ValidationError("Supply plan_id and limit 1..50")
    with ledger._tx() as conn:
        uuid = ledger._get_meta(conn, "project_uuid")
        cutoff = conn.execute("SELECT COALESCE(MAX(ledger_seq),0) FROM events").fetchone()[0]
        events = group_events(conn)
        if include_plan:
            plan = ledger._read_plan(conn, plan_id)
    rows, conflicts = directory(events, uuid, cutoff, plan_id)
    page = rows[:limit]
    academic = ledger.profile.profile_name == "academic-research"
    hints = []
    for i, j in combinations(range(len(page)), 2):
        a, b = page[i], page[j]
        if (
            compatible(a, b, academic)
            and nearby(a["last_activity"], b["last_activity"], timedelta(days=7))
            and _near(a["task_title"], b["task_title"])
            and _near(a["group_title"], b["group_title"])
        ):
            hints.append([i, j])
            if len(hints) >= limit:
                break
    result = dict(
        plan_id=plan_id,
        selected_seq=cutoff,
        has_more=len(rows) > limit,
        groups=[{k: v for k, v in r.items() if not k.startswith("_") and k != "plan_id"} for r in page],
        possible_duplicates=hints,
        conflict_count=len(conflicts),
        conflicts=conflicts[::-1][:limit],
    )
    return dict(plan=plan, timeline_groups=result) if include_plan else result


def _select(rows, tag, kind, now, generate):
    key, title = kind + "_id", kind + "_title"
    if key in tag:
        matches = [r for r in rows if r[key] == tag[key]]
        if not matches:
            raise ValidationError("Unknown scoped ID. Refresh list_timeline_groups")
        return matches[0][key], matches[0][title]
    value = tag.get(title, "General" if kind == "group" else None)
    if not valid(value):
        raise ValidationError("Supply a nonblank task title or a known ID")
    matches = {r[key]: r for r in reversed(rows) if normalize(r[title]) == normalize(value)}
    if not matches:
        return generate("tt" if kind == "task" else "tg"), value.strip()
    row = next(iter(matches.values()))
    if len(matches) != 1 or not nearby(row["last_activity"], now, WINDOW):
        raise ValidationError("Ambiguous or older title. Reuse explicit IDs from list_timeline_groups")
    return row[key], row[title]


def conflicts_with(tag, original):
    return tag is not None and (
        not isinstance(tag, dict)
        or any(tag[k] != original[k] for k in ("task_id", "group_id") if k in tag)
        or any(
            k in tag
            and k.replace("title", "id") not in tag
            and (not valid(tag[k]) or normalize(tag[k]) != normalize(original[k]))
            for k in ("task_title", "group_title")
        )
    )


def resolve(conn, uuid, p, now, generate):
    """Called under BEGIN IMMEDIATE, before appending a new batch event."""
    summary = p.get("summary") or {}
    tag = summary.get("timeline_group") if isinstance(summary, dict) else None
    if not all(isinstance(p.get(k), str) for k in ("plan_id", "batch_id", "manifest_sha256")):
        raise ValidationError("Expected batch, manifest and plan identifiers")
    old = conn.execute(
        "SELECT * FROM batches WHERE batch_id=? AND manifest_sha256=? AND plan_id=?",
        (p["batch_id"], p["manifest_sha256"], p["plan_id"]),
    ).fetchone()
    if old:
        previous = dict(old, summary=json.loads(old["summary_json"]))
        if _membership(previous):
            if not isinstance(summary, dict) or any(p.get(k) not in (None, old[k]) for k in SCOPE[1:]):
                raise ValidationError("Status updates must preserve the dataset and protocol")
            original = previous["summary"]["timeline_group"]
            conflict = conflicts_with(tag, original)
            if conflict:
                p["timeline_group_conflict"] = True
            p.update(
                dataset_ref=old["dataset_ref"],
                protocol_ref=old["protocol_ref"],
                summary={**summary, "timeline_group": original},
            )
            return
    # Older clients supply all four fields. Preserve historical identity and P1 ambiguity handling.
    if not isinstance(tag, dict):
        return
    if all(k in tag for k in FIELDS) and not str(tag["task_id"]).startswith("tt-"):
        return
    if not tag or set(tag) - set(FIELDS) or not all(valid(v) for v in tag.values()):
        raise ValidationError("Invalid timeline_group")
    if not valid(p["plan_id"]):
        raise ValidationError("Supply a valid plan ID")
    events = group_events(conn)
    rows, _ = directory(events, uuid, events[-1]["ledger_seq"] if events else 0, p["plan_id"])
    rows = [r for r in rows if scope(r) == scope(p)]
    tid, title = _select(rows, tag, "task", now, generate)
    gid, label = _select([r for r in rows if r["task_id"] == tid], tag, "group", now, generate)
    p["summary"] = {
        **summary,
        "timeline_group": dict(task_id=tid, task_title=title, group_id=gid, group_title=label),
    }


def prepare_edit(events, uuid, edit, academic):
    if not isinstance(edit, dict) or not uuid or not events:
        raise ValidationError("A scoped edit object and initialized archive are required")
    op = edit.get("operation")
    extras = {
        "rename_task": {"title"},
        "rename_group": {"title"},
        "merge": {"target_task_id", "target_group_id"},
    }
    if (
        not isinstance(op, str)
        or op not in extras
        or set(edit) != set(SCOPE) | {"operation", "task_id", "group_id"} | extras[op]
    ):
        raise ValidationError("Specify operation, exact scope, task_id, group_id and title or target IDs")
    cutoff = events[-1]["ledger_seq"]
    rows, _ = directory(events, uuid, cutoff, edit["plan_id"])
    rows = [r for r in rows if scope(r) == scope(edit)]

    def find(prefix):
        for r in rows:
            if all(r[k] == edit[prefix + k] for k in ("task_id", "group_id")):
                return r
        raise ValidationError("Unknown group in selected scope")

    src = find("")
    affected = [src]
    tag = {k: src[k] for k in FIELDS}
    if op == "merge":
        other = find("target_")
        if src is other or not compatible(src, other, academic):
            raise ValidationError("Distinct compatible groups required. Check protocol and seed.")
        tag = {k: other[k] for k in FIELDS}
    else:
        key = "task_title" if op == "rename_task" else "group_title"
        if not valid(edit["title"]) or edit["title"].strip() == src[key]:
            raise ValidationError("Supply a changed public title")
        if op == "rename_task":
            affected = [r for r in rows if r["task_id"] == src["task_id"]]
        tag[key] = edit["title"].strip()
    ids = {e["ledger_seq"]: e["event_id"] for e in events}
    return dict(
        project_uuid=uuid,
        expected_seq=cutoff,
        edit=edit,
        previous={k: src[k] for k in FIELDS},
        timeline_group=tag,
        batch_ids=[run["batch_id"] for r in affected for run in r["_runs"]],
        event_ids=[ids[s] for r in affected for s in r["_seqs"]],
    )


def apply_edits(events, uuid, cutoff, batches, links):
    # A rename and its reversal both apply to later runs using the same stable ID.
    changes = []
    history = {}
    for ev in events:
        if ev["ledger_seq"] > cutoff:
            break
        if (
            ev["event_type"] not in ("timeline_linked", "timeline_unlinked")
            or ev["actor"] != "human_approver"
        ):
            continue
        p = json.loads(ev["payload_json"])
        if p.get("project_uuid") != uuid:
            continue
        if "edit" in p:
            history[ev["event_id"]] = p
            if p["edit"]["operation"] != "merge" or ev["event_id"] in links:
                changes.append((p, p["timeline_group"]))
        elif ev["event_type"] == "timeline_unlinked":
            old = history.get(p["link_event_id"])
            if old and old["edit"]["operation"] != "merge":
                changes.append((old, old["previous"]))
    for change, tag in changes:
        spec = change["edit"]
        ids = set(change["batch_ids"])
        for seq, p in list(batches.items()):
            if seq > cutoff or scope(p) != scope(spec) or not _membership(p):
                continue
            current = p["summary"]["timeline_group"]
            if current["task_id"] != spec["task_id"]:
                continue
            if spec["operation"] == "rename_task":
                new = {**current, "task_title": tag["task_title"]}
            elif current["group_id"] != spec["group_id"]:
                continue
            elif spec["operation"] == "rename_group":
                new = {**current, "group_title": tag["group_title"]}
            elif p["batch_id"] in ids:
                new = tag
            else:
                continue
            batches[seq] = {**p, "summary": {**p["summary"], "timeline_group": new}}
    return batches
