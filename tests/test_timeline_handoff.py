"""Synthetic handoff checks. No real ledger, tokens or remote services."""
import json

import pytest

from research_ledger.cli import main
from research_ledger.errors import ValidationError
from research_ledger.evidence_store import EvidenceStore
from research_ledger.local_service import LocalUIService
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.timeline_history import prepare

TAG = dict(task_id="study", task_title="Study", group_id="series", group_title="Repeated")


def record(ledger, bid, **changes):
    args = dict(batch_id=bid, plan_id="p", manifest_sha256="a"*64, execution_status="finished",
                verification_status="pending_verify", summary={"timeline_group": TAG})
    return ledger.record_batch(**{**args, **changes})["ledger_seq"]


def query(ledger, role="agent", **filters):
    client = LedgerMCPServer(ledger, mode="review-only", default_role=role)
    return client.call_tool("review_timeline", {"handoff": True, **filters})


@pytest.fixture(params=["personal-dev", "academic-research"])
def ledger(tmp_path, request):
    return init_project(tmp_path, project_name="Synthetic", objective_summary="test",
                        plan_summary="demo", profile_name=request.param)


def test_handoff_scopes_history_and_limits(ledger):
    first = record(ledger, "a", execution_status="interrupted")
    past = query(ledger)
    record(ledger, "a", verification_status="verified")
    for i in range(6):
        record(ledger, f"r{i}", execution_status="failed_tech")
    record(ledger, "b", plan_id="second")
    record(ledger, "c", protocol_ref="different")
    record(ledger, "d", dataset_ref="different")
    record(ledger, "legacy", summary={})
    state = ledger.fetch_all_state()
    result = query(ledger)
    assert result["selected_seq"] == state["meta"]["ledger_seq"]
    assert len(result["tasks"]) == 4
    assert result["ungrouped"]["run_count"] == result["archive_ungrouped_runs"] == 1
    assert len(query(ledger, plan_id="p", task_id="study")["tasks"]) == 3
    assert not query(ledger, task_id="missing")["tasks"]
    task = result["tasks"][-1]
    assert task["first_seq"] == first and task["recorded_from"] <= task["recorded_to"]
    assert task["run_count"] == task["exception_runs"] == 7
    assert len(task["exception_seqs"]) == result["sample_limit"] == 3
    for key in ("pending_verify", "current_exceptions", "open_failures"):
        assert task["attention"][key]["count"] == 6
        assert len(task["attention"][key]["seqs"]) == 3
    assert query(ledger, at_seq=first) == past
    assert query(ledger, at_seq=0)["tasks"] == []
    assert ledger.fetch_all_state() == state


def test_visibility_and_conflicts(ledger):
    record(ledger, "a", summary={"timeline_group":TAG, "raw":"SECRET_TEXT",
                                  "evidence_uris":["ev://hidden", "ev://visible", "ev://fake"]})
    before = query(ledger)
    for eid, visibility in [("hidden","holdout_isolated"), ("visible","public"), ("blind","blind_restricted"),
                            ("claim-link","public")]:
        f = ledger.root / "evidence/runs" / (eid+".txt")
        f.write_text("SECRET_TEXT " + eid)
        EvidenceStore(ledger).register_file(source_path=f, evidence_id=eid, visibility=visibility,
                                            summary={"batch_id":"a"} if eid=="blind" else {})
    args = dict(batch_id="a", pool_id="pool", comparison_id="c", metric_name="m", evidence_version="claim-link")
    ledger.record_claim(**args, value_text="SECRET_TEXT")
    ledger.record_claim(**args, value_text="conflicting")
    result = query(ledger)
    assert all(word not in json.dumps(result) for word in ("SECRET_TEXT", "hidden", "blind", "fake", "conflicting"))
    task, = result["tasks"]
    assert task["evidence_uris"] == ["ev://claim-link", "ev://visible"]
    assert query(ledger, "evaluator")["tasks"][0]["visible_evidence_count"] == 3
    assert "ev://blind" in query(ledger, "blind_reviewer")["tasks"][0]["evidence_uris"]
    human = query(ledger, "human_approver")["tasks"][0]
    assert human["visible_evidence_count"] == 4 and len(human["evidence_uris"]) == 3
    assert task["attention"]["open_conflicts"]["count"] == task["attention"]["citation_hold"]["count"] == 1
    assert query(ledger, at_seq=before["selected_seq"]) == before
    conf = ledger.fetch_all_state()["conflicts"][0]
    ledger.commit_event(event_type="conflict_resolved", actor="test", payload={"conflict_id":conf["conflict_id"]})
    assert "open_conflicts" not in query(ledger)["tasks"][0]["attention"]
    assert query(ledger, at_seq=result["selected_seq"]) == result


def test_history_links_and_compatibility(ledger, capsys):
    for bid in ("a","b"):
        record(ledger, bid, summary={})
    server = LedgerMCPServer(ledger, mode="review-only")
    raw = server.call_tool("review_timeline", {})
    assert not query(ledger)["tasks"]
    assert raw == server.call_tool("review_timeline", {"handoff": False})
    uid, events = ledger.read_event_prefix()
    link = ledger.confirm_history_link(prepare(events, uid, batch_ids=["a","b"], timeline_group=TAG),
                                       actor="human_approver")
    now = query(ledger)
    assert now["tasks"][0]["run_count"] == 2
    assert "ungrouped" not in now
    local = LocalUIService(ledger.root, app="review", role="agent", write_registry=False)
    assert local._dispatch_tool("review_timeline", {"handoff":True}) == now
    path = ledger.root / "query.json"
    path.write_text('{"handoff":true}', encoding="utf8")
    capsys.readouterr()
    assert main(["--root",str(ledger.root),"call","review_timeline","--input",str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == now
    ledger.confirm_history_link(prepare(ledger.read_event_prefix()[1], uid, undo=link["event_id"]),
                                actor="human_approver")
    assert not query(ledger)["tasks"]
    assert query(ledger, at_seq=link["ledger_seq"]) == now
    for modes in ({"history_preview":True}, {"navigation":True}, {"grouped":True}, {"task_id":" "}):
        with pytest.raises(ValidationError):
            query(ledger, **modes)
    with pytest.raises(ValidationError):
        server.call_tool("review_timeline", {"plan_id":"p"})

def test_unassigned_and_recovered_alerts(ledger):
    seq = ledger.commit_event(event_type="failure_recorded", actor="test", payload={
        "failure_id":"unlinked", "failure_kind":"tech_failure", "summary":"not in handoff"
    })["ledger_seq"]
    result = query(ledger)
    assert result["archive_unassigned_alerts"] == 1 and result["unassigned_seqs"] == [seq]
    assert not result["tasks"] and "not in handoff" not in json.dumps(result)
    record(ledger, "a", execution_status="interrupted")
    record(ledger, "a", verification_status="verified")
    task, = query(ledger)["tasks"]
    assert task["exception_runs"] == 1 and task["attention"] == {}

def test_replay_restricts_selected_event_and_structured_refs(ledger):
    from research_ledger.errors import PermissionDeniedError

    f = ledger.root / "evidence/runs/held.txt"
    f.write_text("fixture", encoding="utf8")
    EvidenceStore(ledger).register_file(source_path=f, evidence_id="private-marker",
                                        visibility="holdout_isolated", summary={"note":"private-metadata"})
    registration = ledger.get_ledger_seq()
    seq = record(ledger, "a", summary={"evidence_uris":["ev://private-marker@sha256:01234567",
                                                       "ev://public-example"]})
    ledger.record_claim(batch_id="a", pool_id="x", comparison_id="c", metric_name="m",
                        evidence_version="private-marker", value_text="1")
    before = ledger.fetch_all_state()
    for role in ("agent", "blind_reviewer"):
        server = LedgerMCPServer(ledger, mode="review-only", default_role=role)
        with pytest.raises(PermissionDeniedError):
            server.call_tool("review_timeline", {"at_seq":registration})
        for at in (seq, ledger.get_ledger_seq()):
            result = server.call_tool("review_timeline", {"at_seq":at})
            assert "private-marker" not in json.dumps(result)
            assert "ev://public-example" in json.dumps(result)
    server = LedgerMCPServer(ledger, mode="review-only", default_role="evaluator")
    assert "private-metadata" in json.dumps(server.call_tool("review_timeline", {"at_seq":registration}))
    assert "private-marker" in json.dumps(server.call_tool("review_timeline", {"at_seq":seq}))
    assert before == ledger.fetch_all_state()
