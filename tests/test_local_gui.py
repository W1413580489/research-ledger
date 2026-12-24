"""Exercise local-only human decisions against disposable ledgers."""
import pytest

from research_ledger.errors import LedgerError
from research_ledger.project import init_project
from research_ledger.mcp_server import LedgerMCPServer


@pytest.fixture()
def pending(tmp_path):
    ledger = init_project(tmp_path, project_name="Test", objective_summary="Test", plan_summary="Try")
    ledger.submit_gated_change(topic_key="gui", event_type="change_active_objective", title="Test",
                               grant_scope="project", payload={"objective_summary": "Next"})
    return ledger, ledger.list_proposals()[0]


def test_ui_permissions(pending):
    ledger, _ = pending
    srv = LedgerMCPServer(ledger, role_tokens={"test-human": "human_approver"})
    for token, allowed in [(None, False), ("test-human", True)]:
        res = srv.handle_jsonrpc({"jsonrpc":"2.0", "method":"tools/list", "id":1}, auth_token=token)
        names = {t["name"] for t in res["result"]["tools"]}
        for tool in ("approve_proposal", "defer_proposal", "dismiss_proposal"):
            assert (tool in names) == allowed
        assert srv.call_tool("list_pending_proposals", {}, auth_token=token).get("can_review", False) is allowed


def test_gui_revision_and_close(pending):
    ledger, card = pending
    args = dict(proposal_id=card["proposal_id"], expected_content_sha256="old", role="human_approver")
    for action in (ledger.defer_proposal, ledger.dismiss_proposal):
        with pytest.raises(LedgerError):
            action(**args)
    assert ledger.list_proposals()[0]["status"] == "pending"
    args["expected_content_sha256"] = card["content_sha256"]
    ledger.dismiss_proposal(**args)
    with pytest.raises(LedgerError):
        ledger.approve_proposal(**args, approver_id="tester", verification_source="local_gui")
    assert not ledger.list_proposals()


def test_gui_cancel_edit_and_approve(pending, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox
    from research_ledger.review_gui import run_gui

    ledger, _ = pending
    try:
        probe = tk.Tk()
        probe.withdraw()
        probe.destroy()
    except tk.TclError:
        pytest.skip("Tk display unavailable")

    answers = iter([False, True])
    monkeypatch.setattr(messagebox, "askyesno", lambda *args, **kw: next(answers))
    def unexpected(*args, **kwargs):
        raise AssertionError(args)
    monkeypatch.setattr(messagebox, "showerror", unexpected)
    monkeypatch.setattr(messagebox, "showwarning", unexpected)

    def descendants(w):
        for child in w.winfo_children():
            yield child
            yield from descendants(child)

    def exercise(win):
        win.withdraw()
        try:
            buttons = {w.cget("text"):w for w in descendants(win) if isinstance(w, tk.Button)}
            buttons["批准生效"].invoke()
            assert len(ledger.list_proposals()) == 1
            buttons["编辑"].invoke()
            box = next(w for w in descendants(win) if isinstance(w, tk.Text))
            box.delete("1.0","end")
            box.insert("end",'{"objective_summary":"Revised"}')
            buttons["批准生效"].invoke()
            assert not ledger.list_proposals()
            assert ledger.list_proposals(statuses=("approved",))[0]["payload"]["objective_summary"] == "Revised"
        finally:
            win.destroy()
    monkeypatch.setattr(tk.Tk, "mainloop", exercise)
    run_gui(ledger, "test-only")


def test_gui_history_grouping_confirm_and_undo(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox
    from research_ledger.review_gui import run_gui

    ledger = init_project(tmp_path, project_name="GUI分组测试", objective_summary="Test", plan_summary="Try")
    for bid in ("r1", "r2"):
        ledger.record_batch(
            batch_id=bid,
            plan_id="p1",
            execution_status="finished",
            verification_status="pending_verify",
            manifest_sha256="a" * 64,
            dataset_ref="d1",
            protocol_ref="proto1",
            config_version="cfg-1",
        )
    answers = iter([True, True])
    monkeypatch.setattr(messagebox, "askyesno", lambda *args, **kw: next(answers))
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: (_ for _ in ()).throw(AssertionError(a)))
    monkeypatch.setattr(messagebox, "showwarning", lambda *a, **k: (_ for _ in ()).throw(AssertionError(a)))

    def descendants(w):
        for child in w.winfo_children():
            yield child
            yield from descendants(child)

    def exercise(win):
        win.withdraw()
        try:
            buttons = {w.cget("text"): w for w in descendants(win) if isinstance(w, tk.Button)}
            buttons["确认归组"].invoke()
            srv = LedgerMCPServer(ledger, mode="review-only")
            prev = srv.call_tool("review_timeline", {"history_preview": True})
            assert len(prev["active_links"]) == 1
            assert prev["active_links"][0]["timeline_group"]["task_title"] == "cfg-1"
            buttons["撤销选中关联"].invoke()
            prev2 = srv.call_tool("review_timeline", {"history_preview": True})
            assert not prev2["active_links"]
        finally:
            win.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", exercise)
    try:
        run_gui(ledger, "test-only")
    except tk.TclError:
        pytest.skip("Tk display unavailable")
