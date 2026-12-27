"""Discussion records survive handoff but never become executable plans."""
import pytest

from research_ledger import PermissionDeniedError, ValidationError
from research_ledger.db import ResearchLedger
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.render import verify_generated_signature


DATA = {"topic_key": "ordering", "title": "P0–P8", "summary": "Assess interfaces before migration."}


@pytest.fixture
def ledger(tmp_path):
    return init_project(tmp_path / "archive", project_name="Tutor", objective_summary="test",
                        plan_summary="Original", profile_name="personal-dev")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_handoff_and_replay(tmp_path, lang):
    root = tmp_path / "archive"
    ledger = init_project(root, project_name="Tutor", objective_summary="test", plan_summary="Original",
                          profile_name="personal-dev", lang=lang)
    server = LedgerMCPServer(ledger)
    first = server.call_tool("save_discussion", DATA)
    assert server.call_tool("save_discussion", DATA)["deduplicated"]
    new = dict(DATA, summary="B", expected_event_id=first["event_id"])
    second = server.call_tool("save_discussion", new)
    with pytest.raises(ValidationError):
        server.call_tool("save_discussion", dict(new, summary="stale"))
    server.call_tool("save_discussion", dict(DATA, expected_event_id=second["event_id"]))
    assert ledger.get_ledger_seq() == first["ledger_seq"] + 2
    ledger.rebuild_from_git_events()
    other = LedgerMCPServer(ResearchLedger(root), with_review=True)
    status = other.call_tool("get_current_status")
    item, = status["discussions"]
    assert item["source"] == "agent_proposal" and item["confirmation"] == "pending"
    assert item["execution"] == "not_started" and item["summary"] == DATA["summary"]
    assert status["meta"]["active_plan"] == "Original"
    md = (root / ledger.profile.doc_by_id("08").filename).read_text("utf8")
    assert verify_generated_signature(md)[0] and md == status["markdown_08"]
    assert md.count(DATA["title"]) == 1
    assert ("待用户确认" if lang == "zh" else "Pending user confirmation") in md
    assert DATA["title"] in (root / "TIMELINE.md").read_text("utf8")
    road = other.call_tool("review_roadmap")
    assert road["discussions"] == [item] and not road["mainline"]["active_plan_ids"]
    assert not road["unlinked"]["plans"] and ledger.get_plan(DATA["topic_key"]) is None
    assert not ledger.list_proposals()


def test_no_agent_resolution_or_execution(ledger):
    server = LedgerMCPServer(ledger, role_tokens={"h": "human_approver", "b": "blind_reviewer"})
    saved = server.call_tool("save_discussion", DATA)
    current = dict(DATA, expected_event_id=saved["event_id"])
    for extra in ({"execution": "running"}, {"actor": "human_approver"}, {"summary": "a\nb"},
                  {"source": "user"}, {"confirmation": "approved"}):
        with pytest.raises(ValidationError):
            server.call_tool("save_discussion", {**current, **extra})
    with pytest.raises(PermissionDeniedError):
        server.call_tool("save_discussion", current, auth_token="b")
    assert not server.call_tool("get_current_status", auth_token="b")["discussions"]
    with pytest.raises(PermissionDeniedError):
        LedgerMCPServer(ledger, mode="review-only").call_tool("save_discussion", DATA)
    with pytest.raises(PermissionDeniedError):
        server.call_tool("submit_outbox_event", {"event_type": "discussion_saved", "payload": DATA})
    resolved = dict(current, confirmation="confirmed")
    with pytest.raises(PermissionDeniedError):
        server.call_tool("save_discussion", resolved)
    with pytest.raises(ValidationError):
        server.call_tool("save_discussion", dict(resolved, title="modified"), auth_token="h")
    assert saved["ledger_seq"] == ledger.get_ledger_seq()
    result = server.call_tool("save_discussion", resolved, auth_token="h")
    with pytest.raises(ValidationError):
        server.call_tool("save_discussion", dict(DATA, expected_event_id=result["event_id"]))
    state = ledger.fetch_all_state()
    assert state["discussions"][0]["confirmation"] == "confirmed"
    assert not any(state[k] for k in ("plans", "batches", "proposals", "decisions"))

@pytest.mark.parametrize("profile", ["academic-research", "personal-dev"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_status_uses_one_filtered_snapshot(tmp_path, monkeypatch, profile, lang):
    ledger = init_project(tmp_path / "archive", project_name="Snapshot", objective_summary="test",
                          plan_summary="Original", profile_name=profile, lang=lang)
    server = LedgerMCPServer(ledger, role_tokens={"blind": "blind_reviewer"})
    server.call_tool("save_discussion", DATA)
    full = ledger.fetch_all_state()
    md = (ledger.root / ledger.profile.doc_by_id("08").filename).read_text("utf8")
    queries = []
    connect = ledger._connect

    def traced_connection():
        conn = connect()
        conn.set_trace_callback(queries.append)
        return conn

    monkeypatch.setattr(ledger, "_connect", traced_connection)
    status = server.call_tool("get_current_status")
    assert status == {"meta": full["meta"], "ledger_seq": full["meta"]["ledger_seq"],
                      "markdown_08": md, "discussions": full["discussions"]}
    assert sum("FROM meta" in sql for sql in queries) == 1
    assert sum("discussion_saved" in sql for sql in queries) == 1
    for table in ("events", "failures", "decisions", "evidence", "history_entries"):
        assert not any(f"SELECT * FROM {table} " in sql for sql in queries)
    queries.clear()
    blind = server.call_tool("get_current_status", auth_token="blind")
    assert blind["discussions"] == []
    assert DATA["summary"] not in blind["markdown_08"]
    assert verify_generated_signature(blind["markdown_08"])[0]
    assert not any("discussion_saved" in sql for sql in queries)
