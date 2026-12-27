import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest

from research_ledger import PermissionDeniedError, ValidationError
from research_ledger.cli import main
from research_ledger.group_directory import prepare_edit, list_groups
from research_ledger.timeline_history import prepare
from research_ledger.project import init_project, reconcile_workspace
from research_ledger.mcp_server import LedgerMCPServer


def init(tmp_path, academic=False):
    return init_project(
        tmp_path,
        project_name="test",
        objective_summary="fixture",
        plan_summary="test",
        profile_name="academic-research" if academic else "personal-dev",
    )


def run(l, bid, tag=None, seed=1, **changes):
    summary = {"seed": seed}
    if tag is not None:
        summary["timeline_group"] = tag
    return l.record_batch(
        **{
            **dict(
                batch_id=bid,
                plan_id="demo",
                dataset_ref="set",
                protocol_ref="v1",
                execution_status="finished",
                verification_status="pending_verify",
                manifest_sha256="a" * 64,
                summary=summary,
            ),
            **changes,
        }
    )


def ids(row):
    return {k: row[k] for k in ("task_id", "group_id")}


def edit(l, tag, op, **kwargs):
    uid, events = l.read_event_prefix()
    spec = dict(plan_id="demo", dataset_ref="set", protocol_ref="v1", operation=op, **ids(tag), **kwargs)
    return prepare_edit(events, uid, spec, l.profile.profile_name == "academic-research")


def apply(l, p):
    return l.confirm_history_link(p, actor="human_approver")


def undo(l, ack):
    uid, events = l.read_event_prefix()
    return apply(l, prepare(events, uid, undo=ack["event_id"]))


def test_concurrent_create_reuse_and_filter(tmp_path):
    l = init(tmp_path)
    barrier = Barrier(2)

    def create(pair):
        barrier.wait()
        return run(l, pair[0], dict(task_title=pair[1], group_title="Regression"))["timeline_group"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(create, [("a", "Fix-Auth"), ("b", "fix_auth")])
    assert a == b and a["task_id"].startswith("tt-") and a["group_id"].startswith("tg-")
    run(l, "third", ids(a))
    run(l, "other", dict(task_title="Fix Auth"), plan_id="other")
    with pytest.raises(ValidationError):
        run(l, "invalid", ids(a), protocol_ref="v2")
    run(l, "test", dict(task_id=a["task_id"], group_title="Device"))
    view = list_groups(l, "demo")
    assert [r["member_count"] for r in view["groups"]] == [1, 3]
    assert list_groups(l, "demo", 1)["has_more"]
    assert "seed" not in json.dumps(view) and "batch_ids" not in json.dumps(view)
    assert not list_groups(l, "other")["groups"][0]["task_id"] == a["task_id"]
    with pytest.raises(ValidationError):
        list_groups(l, "demo", 51)


def test_inherit_conflict_and_replay(tmp_path):
    l = init(tmp_path)
    tag = run(l, "a", dict(task_title="Task"))["timeline_group"]
    status = dict(verification_status="verified", dataset_ref=None, protocol_ref=None)
    assert run(l, "a", **status)["timeline_group"] == tag
    res = run(l, "a", dict(task_id="wrong", group_id="other"), verification_status="verify_failed")
    assert res["timeline_group_conflict"] and res["timeline_group"] == tag
    assert list_groups(l, "demo")["conflict_count"] == 1
    assert list_groups(l, "demo")["groups"][0]["member_count"] == 1
    assert "timeline_group" not in run(l, "a", manifest_sha256="b" * 64, **status)
    assert not list_groups(l, "demo")["groups"]


def test_rename_merge_undo(tmp_path):
    l = init(tmp_path)
    tag = run(l, "a", dict(task_title="Login", group_title="Regression"))["timeline_group"]
    other = run(l, "b", dict(task_title="Login", group_title="回归"))["timeline_group"]
    assert list_groups(l, "demo")["possible_duplicates"] == [[0, 1]]
    old = l.fetch_all_state()
    p = edit(l, tag, "rename_task", title="Authentication")
    with pytest.raises(PermissionDeniedError):
        l.confirm_history_link(p, actor="agent")
    renamed = apply(l, p)
    with pytest.raises(ValidationError):
        apply(l, p)
    run(l, "c", ids(tag))
    change = apply(l, edit(l, tag, "rename_group", title="Desktop"))
    assert list_groups(l, "demo")["groups"][0]["group_title"] == "Desktop"
    undo(l, change)
    merged = apply(
        l, edit(l, tag, "merge", target_task_id=other["task_id"], target_group_id=other["group_id"])
    )
    assert list_groups(l, "demo")["groups"][0]["member_count"] == 3
    server = LedgerMCPServer(l, mode="review-only")

    def replay(seq):
        return server.call_tool("review_timeline", {"at_seq": seq, "handoff": True})["tasks"][0]

    assert replay(old["meta"]["ledger_seq"])["title"] == "Login"
    nav = server.call_tool("review_timeline", {"at_seq": old["meta"]["ledger_seq"], "navigation": True})
    assert nav["navigation_tasks"][0]["title"] == "Login"
    assert nav["navigation_tasks"][0]["run_count"] == 2
    assert replay(renamed["ledger_seq"])["title"] == "Authentication"
    assert replay(merged["ledger_seq"])["run_count"] == 3
    undo(l, merged)
    undo(l, renamed)
    assert len(list_groups(l, "demo")["groups"]) == 2
    assert all(g["task_title"] == "Login" for g in list_groups(l, "demo")["groups"])
    assert l.fetch_all_state()["events"][: len(old["events"])] == old["events"]
    l.rebuild_from_git_events()
    assert replay(renamed["ledger_seq"])["title"] == "Authentication"


def test_academic_seed_and_protocol(tmp_path):
    l = init(tmp_path, True)
    a = run(l, "a", dict(task_title="X", group_title="regression"), seed=1)["timeline_group"]
    b = run(l, "b", dict(task_title="X", group_title="回归"), seed=2)["timeline_group"]
    run(l, "c", dict(task_title="X", group_title="回归"), protocol_ref="v2", seed=1)
    assert not list_groups(l, "demo")["possible_duplicates"]
    with pytest.raises(ValidationError):
        edit(l, a, "merge", target_task_id=b["task_id"], target_group_id=b["group_id"])


def test_mcp_cli_and_manifest(tmp_path, capsys):
    l = init(tmp_path)
    folder = tmp_path / "evidence/runs/sample"
    folder.mkdir()
    f = folder / "run_manifest.json"
    f.write_text(
        json.dumps(dict(plan_id="demo", batch_id="m", summary={"timeline_group": {"task_title": "Case"}}))
    )
    data = f.read_bytes()
    assert reconcile_workspace(l)["ingested_batches"] == ["m"]
    assert f.read_bytes() == data
    server = LedgerMCPServer(l)
    query = dict(plan_id="demo")
    result = server.call_tool("list_timeline_groups", query)
    assert result["groups"][0]["group_title"] == "General"
    assert "groups" not in server.call_tool("get_current_status", {})
    path = tmp_path / "query.json"
    path.write_text(json.dumps(query))
    capsys.readouterr()
    assert main(["--root", str(tmp_path), "call", "list_timeline_groups", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == result
    with pytest.raises(PermissionDeniedError):
        LedgerMCPServer(l, default_role="blind_reviewer").call_tool("list_timeline_groups", query)


def test_retry_conflict_and_aged_label(tmp_path, monkeypatch):
    from datetime import timedelta
    from research_ledger import group_directory

    l = init(tmp_path)
    tag = run(l, "a", dict(task_title="Task"))["timeline_group"]
    before = l.read_event_prefix()[1]
    assert run(l, "a", dict(task_id="wrong"))["timeline_group_conflict"]
    assert len(l.read_event_prefix()[1]) == len(before)
    monkeypatch.setattr(group_directory, "WINDOW", timedelta(seconds=-1))
    with pytest.raises(ValidationError, match="older"):
        run(l, "b", dict(task_title="TASK"))
    assert run(l, "b", {**tag, "task_title": "stale"})["timeline_group"] == tag


def test_cli_rename(tmp_path, monkeypatch, capsys):
    import sys

    l = init(tmp_path)
    tag = run(l, "a", dict(task_title="Task"))["timeline_group"]
    p = edit(l, tag, "rename_group", title="Smoke")
    path = tmp_path / "edit.json"
    path.write_text(json.dumps(p["edit"]))
    args = [
        "--root",
        str(tmp_path),
        "--expect-project",
        p["project_uuid"],
        "history-link",
        "--at-seq",
        str(p["expected_seq"]),
        "--edit",
        str(path),
    ]
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert main(args) == 1
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "LINK")
    assert main(args) == 0
    assert list_groups(l, "demo")["groups"][0]["group_title"] == "General"
    monkeypatch.setattr("builtins.input", lambda prompt: "RENAME_GROUP")
    assert main(args) == 0
    assert list_groups(l, "demo")["groups"][0]["group_title"] == "Smoke"


@pytest.mark.parametrize("seed", [None, "", False, [], {}, 0])
def test_academic_requires_known_seed(tmp_path, seed):
    l = init(tmp_path, True)
    for bid, title in [("a", "Regression"), ("b", "回归")]:
        run(l, bid, dict(task_title="Test", group_title=title), seed=seed)
    assert bool(list_groups(l, "demo")["possible_duplicates"]) is (type(seed) is int)

@pytest.mark.parametrize("count", [0, 1, 2, 11])
def test_plan_with_groups(tmp_path, count):
    ledger = init(tmp_path, academic=True)
    for i in range(count):
        run(ledger, f"run-{i}", {"task_title": f"Goal {i}", "group_title": "Trial"})
    server = LedgerMCPServer(ledger)
    seq = ledger.get_ledger_seq()
    query = {"plan_id": "demo"}
    request = dict(query, include_groups=True)
    result = server.call_tool("get_plan", request)
    assert result == {**server.call_tool("get_plan", query),
                      "timeline_groups": server.call_tool("list_timeline_groups", query)}
    assert result["timeline_groups"]["selected_seq"] == seq
    assert result["timeline_groups"]["has_more"] == (count > 10)
    assert len(result["timeline_groups"]["groups"]) == min(count, 10)
    with pytest.raises(PermissionDeniedError):
        LedgerMCPServer(ledger, default_role="blind_reviewer").call_tool("get_plan", request)
    with pytest.raises(ValidationError):
        server.call_tool("get_plan", dict(query, include_groups="true"))
    assert ledger.get_ledger_seq() == seq
