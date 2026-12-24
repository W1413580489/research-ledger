"""P4 uses synthetic archives only."""
import json
import sys

import pytest

from research_ledger import PermissionDeniedError, ValidationError
from research_ledger.cli import main
from research_ledger.local_service import LocalUIService
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.render import render_timeline
from research_ledger.timeline_history import prepare

TAG = dict(task_id="goal", task_title="Check", group_id="group", group_title="Regression")


def write(ledger, bid, **overrides):
    ledger.record_batch(**dict(dict(batch_id=bid, plan_id="p", execution_status="finished",
                                    verification_status="pending_verify", manifest_sha256="a"*64,
                                    dataset_ref="data", protocol_ref="protocol"), **overrides))


def make_archive(path, **kwargs):
    ledger = init_project(path, project_name="Synthetic", objective_summary="test", plan_summary="test", **kwargs)
    write(ledger, "a", execution_status="interrupted")
    write(ledger, "a", verification_status="verified")
    write(ledger, "b")
    return ledger


def view(ledger, **kwargs):
    return LedgerMCPServer(ledger, mode="review-only").call_tool("review_timeline", kwargs)


def proposal(ledger, **kw):
    state = ledger.fetch_all_state()
    return prepare(state["events"], state["meta"]["project_uuid"],
                   **(kw or dict(batch_ids=["a", "b"], timeline_group=TAG)))


def confirm(ledger, p):
    return ledger.confirm_history_link(p, actor="human_approver")


def tasks(ledger, **kw):
    return [t for t in view(ledger, grouped=True, **kw)["items"] if t["kind"] == "task"]


@pytest.mark.parametrize("profile,mode", [("academic-research", "git_main_authority"),
                                          ("personal-dev", "mcp_server_authority")])
def test_preview_link_undo_and_replay(tmp_path, profile, mode):
    ledger = make_archive(tmp_path, profile_name=profile, authority_mode=mode)
    write(ledger, "c")
    write(ledger, "d", protocol_ref="other")
    write(ledger, "e", config_version="v2")
    write(ledger, "f", dataset_ref="other")
    write(ledger, "g", plan_id="other")
    write(ledger, "h", summary={"timeline_group": TAG})
    evidence = tmp_path / "evidence/runs/log.txt"
    evidence.write_bytes(b"unchanged")
    old = ledger.fetch_all_state()
    preview = view(ledger, history_preview=True)
    service = LocalUIService(tmp_path, app="review", write_registry=False)
    assert service._dispatch_tool("review_timeline", {"history_preview": True}) == preview
    assert old == ledger.fetch_all_state()
    group, = preview["candidates"]
    assert (group["run_count"], group["exception_runs"], group["pending_runs"]) == (3, 1, 2)
    assert len(preview["unclassified"]) == 4 and preview["tagged_runs"] == 1
    assert len(group["members"][0]["event_ids"]) == 2
    before = tasks(ledger)
    link = confirm(ledger, proposal(ledger))
    assert tasks(ledger, at_seq=preview["selected_seq"]) == before
    task, = tasks(ledger)
    assert task["run_count"] == 3 and task["event_count"] == 4 and task["exception_runs"] == 1
    assert view(ledger, navigation=True)["navigation_tasks"] == [task]
    assert view(ledger, history_preview=True)["active_links"][0]["link_event_id"] == link["event_id"]
    assert "历史关联" in render_timeline(ledger)
    node = view(ledger, at_seq=link["ledger_seq"])["selected_node"]
    assert not node["rationale_missing"] and "dec-" not in str(node["source_refs"])
    assert node["record_summary"]
    undo = proposal(ledger, undo=link["event_id"])
    confirm(ledger, undo)
    assert tasks(ledger) == before
    assert tasks(ledger, at_seq=link["ledger_seq"]) == [task]
    assert not view(ledger, history_preview=True)["active_links"]
    with pytest.raises(ValidationError):
        confirm(ledger, undo)
    new = ledger.fetch_all_state()
    assert new["events"][:-2] == old["events"]
    for key in ("batches", "claims", "evidence", "decisions", "proposals"):
        assert new[key] == old[key]
    assert evidence.read_bytes() == b"unchanged"
    if mode == "git_main_authority":
        ledger.rebuild_from_git_events()
        assert tasks(ledger) == before
        assert tasks(ledger, at_seq=link["ledger_seq"]) == [task]


def test_guards_and_stale_preview(tmp_path):
    ledger = make_archive(tmp_path)
    p = proposal(ledger)
    with pytest.raises(PermissionDeniedError):
        ledger.confirm_history_link(p, actor="agent")
    with pytest.raises(PermissionDeniedError):
        LedgerMCPServer(ledger, mode="review-only", default_role="blind_reviewer").call_tool(
            "review_timeline", {"history_preview": True})
    for kind in ("timeline_linked", "timeline_unlinked"):
        with pytest.raises(PermissionDeniedError):
            LedgerMCPServer(ledger).call_tool("submit_outbox_event", dict(
                event_type=kind, actor="human_approver", payload=p, idempotency_key="fake"))
    for changes in ({"project_uuid":"another"}, {"event_ids":["forged"]}, {"expected_seq":0}):
        with pytest.raises(ValidationError):
            confirm(ledger, dict(p, **changes))
    write(ledger, "other", plan_id="x")
    with pytest.raises(ValidationError):
        confirm(ledger, p)
    write(ledger, "explicit", summary={"timeline_group":TAG})
    for ids, tag in [(["a","a"], TAG), (["a","other"], TAG), (["a","explicit"], TAG),
                     (["a","b"], dict(TAG, group_title="different")), (["a","b"], {})]:
        with pytest.raises(ValidationError):
            proposal(ledger, batch_ids=ids, timeline_group=tag)
    assert not view(ledger, history_preview=True)["active_links"]


def test_later_status_never_inherits_link(tmp_path):
    ledger = make_archive(tmp_path)
    link = confirm(ledger, proposal(ledger))
    write(ledger, "b", verification_status="verified")
    assert tasks(ledger)[0]["run_count"] == 1
    assert tasks(ledger, at_seq=link["ledger_seq"])[0]["run_count"] == 2
    assert view(ledger, history_preview=True)["unclassified"][0]["reason"] == "partial_link"
    confirm(ledger, proposal(ledger, undo=link["event_id"]))
    write(ledger, "a", manifest_sha256="b"*64)
    assert "conflicting_history" in {r["reason"] for r in view(ledger, history_preview=True)["unclassified"]}


def test_cli_confirmation(tmp_path, monkeypatch):
    ledger = make_archive(tmp_path)
    uid = ledger.get_meta_snapshot()["project_uuid"]
    path = tmp_path / "tag.json"
    path.write_text(json.dumps(TAG), encoding="utf8")
    command = ["--root", str(tmp_path), "--expect-project", uid, "history-link"]
    assert main(command) == 0
    seq = ledger.get_ledger_seq()
    args = command + ["--batch","a","--batch","b","--tag",str(path),"--at-seq",str(seq)]
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert main(args) == 1
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert main(args) == 0 and ledger.get_ledger_seq() == seq
    monkeypatch.setattr("builtins.input", lambda _: "LINK")
    assert main(args) == 0 and tasks(ledger)[0]["run_count"] == 2
    assert main(args) == 1
    eid = view(ledger, history_preview=True)["active_links"][0]["link_event_id"]
    monkeypatch.setattr("builtins.input", lambda _: "UNLINK")
    assert main(command+["--undo",eid,"--at-seq",str(seq+1)]) == 0 and not tasks(ledger)

def test_cross_batch_conflicts_and_cutoff(tmp_path):
    ledger = make_archive(tmp_path)
    write(ledger, "original", summary={"timeline_group": TAG})
    cutoff = ledger.get_ledger_seq()
    write(ledger, "collision", summary={"timeline_group": dict(TAG, task_title="Other")})
    current = view(ledger, history_preview=True)
    assert [r["reason"] for r in current["unclassified"]] == ["conflicting_tags"] * 2
    past = view(ledger, history_preview=True, at_seq=cutoff)
    assert not past["unclassified"] and past["tagged_runs"] == 1


def test_preview_readable_titles_and_interactive_cli(tmp_path, monkeypatch):
    from research_ledger.timeline_history import _candidate_title

    ledger = make_archive(tmp_path)
    write(ledger, "c1", config_version="win-review-r1", summary={"run_name": "逐句回归"})
    write(ledger, "c2", config_version="win-review-r1", summary={"run_name": "逐句回归"})
    write(ledger, "d1", config_version="win-review-r2")
    write(ledger, "d2", config_version="win-review-r2")
    prev = view(ledger, history_preview=True)
    assert prev["project_name"] == "Synthetic"
    by_cfg = {c["scope"]["config_version"]: c for c in prev["candidates"]}
    assert by_cfg["win-review-r1"]["display_title"] == "逐句回归"
    assert by_cfg["win-review-r2"]["display_title"] == "win-review-r2"
    assert by_cfg["v1"]["date_span"]
    assert _candidate_title({"plan_id": "p", "config_version": None}, "", [
        {"batch_id": "x1", "run_name": "", "first_recorded_at": "2026-12-19T10:00:00Z", "last_recorded_at": "2026-12-19T10:00:00Z"},
        {"batch_id": "x2", "run_name": "", "first_recorded_at": "2026-12-19T11:00:00Z", "last_recorded_at": "2026-12-19T11:00:00Z"},
    ], 3, False) == "12-19 · #3"

    uid = ledger.get_meta_snapshot()["project_uuid"]
    seq = ledger.get_ledger_seq()
    cmd = ["--root", str(tmp_path), "--expect-project", uid, "history-link",
           "--at-seq", str(seq), "--batch", "c1", "--batch", "c2"]
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert main(cmd) == 1

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    answers = iter(["离线回归任务", "构建验证", "LINK"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert main(cmd) == 0
    linked = tasks(ledger)
    assert len(linked) == 1 and linked[0]["title"] == "离线回归任务"
    assert linked[0]["task_id"].startswith("tt-")
    assert linked[0]["groups"][0]["group_id"].startswith("tg-")
    assert linked[0]["groups"][0]["title"] == "构建验证"

    # Reuse existing task [1] with a new group for d1/d2
    seq2 = ledger.get_ledger_seq()
    cmd2 = ["--root", str(tmp_path), "--expect-project", uid, "history-link",
            "--at-seq", str(seq2), "--batch", "d1", "--batch", "d2"]
    answers2 = iter(["1", "0", "实机回归", "LINK"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers2))
    assert main(cmd2) == 0
    linked2 = tasks(ledger)
    assert len(linked2) == 1 and len(linked2[0]["groups"]) == 2
    assert {g["title"] for g in linked2[0]["groups"]} == {"构建验证", "实机回归"}
