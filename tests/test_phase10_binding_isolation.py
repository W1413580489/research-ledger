"""Phase 10 Automated Acceptance Tests: Multi-Project Ledger Binding & Session/Window Isolation.

Prevents cross-project mix-writes across Codex, Antigravity, Claude Code, Cursor, TRAE,
CodeBuddy/WorkBuddy, and DeepSeek Harness while keeping binding config strictly user-local
(zero pollution of 00~08 or Git repos) and blocking autonomous Agent self-binding.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from research_ledger import (
    LedgerUnboundError,
    PermissionDeniedError,
    UserBindingStore,
    ValidationError,
)
from research_ledger.bindings import BindingContext
from research_ledger.cli import main as cli_main
from research_ledger.mcp_server import (
    MCP_APP_URI,
    MCP_NOTES_APP_URI,
    MCP_REVIEW_WORKBENCH_URI,
    LedgerMCPServer,
)
from research_ledger.project import init_project


def _extract_panel_token(html: str) -> str:
    m = re.search(r'"panelToken"\s*:\s*"([^"]+)"', html)
    assert m is not None, "Expected embedded panelToken in multi-project panel HTML"
    return m.group(1)


def _rpc_tool(
    srv: LedgerMCPServer,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    meta: dict[str, Any] | None = None,
    auth_token: str | None = None,
    http_session_id: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"name": name, "arguments": arguments or {}}
    if meta is not None:
        params["_meta"] = meta
    resp = srv.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params},
        auth_token=auth_token,
        http_session_id=http_session_id,
    )
    assert resp is not None
    return resp


def test_unbound_blocks_all_reads_and_writes_zero_silent_mutation(tmp_path: Path) -> None:
    """In multi-project explicit mode, unbound requests MUST stop before any read/write with zero side effects."""
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    bdir = tmp_path / "user_bindings"
    la = init_project(proj_a, project_name="代码验收科研", objective_summary="Obj A", plan_summary="Plan A", lang="zh")
    lb = init_project(proj_b, project_name="草莓病斑识别", objective_summary="Obj B", plan_summary="Plan B", lang="zh")

    # Pre-register both projects in user-local bindings (still NO active binding for any window/session!)
    store = UserBindingStore(config_dir=bdir)
    store.register_ledger(proj_a)
    store.register_ledger(proj_b)

    seq_a_before = la.get_ledger_seq()
    seq_b_before = lb.get_ledger_seq()

    srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)

    # All read/write tools MUST reject cleanly with JSON-RPC -32010 / LEDGER_UNBOUND
    for tool_name, tool_args in (
        ("note_capture", {"excerpt_verbatim": "MUST_NOT_BE_WRITTEN"}),
        ("note_pull", {}),
        ("note_manage_buckets", {"action": "list"}),
        ("get_current_status", {}),
        ("list_evidence", {}),
        ("review_roadmap", {}),
        ("review_experiments", {}),
        ("review_timeline", {}),
        ("propose_gated_change", {"topic_key": "t", "event_type": "change_active_objective", "title": "x", "grant_scope": "project", "payload": {"objective_summary": "x"}}),
    ):
        resp = _rpc_tool(srv, tool_name, tool_args)
        assert "error" in resp, f"Expected LEDGER_UNBOUND error for {tool_name}, got: {resp}"
        assert resp["error"]["code"] == -32010
        assert resp["error"]["data"]["code"] == "LEDGER_UNBOUND"
        assert resp["error"]["data"]["binding_required"] is True

    # Panel entrypoints return binding_required=True cleanly without leaking any project's data!
    assert _rpc_tool(srv, "note_open")["result"]["structuredContent"]["binding_required"] is True
    assert _rpc_tool(srv, "review_open")["result"]["structuredContent"]["binding_required"] is True
    prop_res = _rpc_tool(srv, "list_pending_proposals")["result"]["structuredContent"]
    assert prop_res["binding_required"] is True and prop_res["proposals"] == []

    # ZERO writes to either project!
    assert la.get_ledger_seq() == seq_a_before
    assert lb.get_ledger_seq() == seq_b_before
    assert not (proj_a / "notes" / "buckets").exists() or not any((proj_a / "notes").rglob("*.md"))
    assert not (proj_b / "notes" / "buckets").exists() or not any((proj_b / "notes").rglob("*.md"))


def test_agent_cannot_self_bind_requires_panel_token_or_human(tmp_path: Path) -> None:
    """Autonomous agents MUST NOT self-bind or guess project ownership; only panel UI token or human_approver may bind."""
    proj_a = tmp_path / "proj_a"
    bdir = tmp_path / "user_bindings"
    init_project(proj_a, project_name="AI Tutor", objective_summary="Obj", plan_summary="Plan", lang="zh")

    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        role_tokens={"tok-agent": "agent", "tok-human": "human_approver"},
        default_role="agent",
    )

    # 1. Agent without panel_token CANNOT call any binding mutation tool!
    for bad_tool, bad_args in (
        ("binding_select", {"ledger_root": str(proj_a), "scope": "window", "_window_id": "win-1"}),
        ("binding_select", {"ledger_root": str(proj_a), "scope": "window", "_window_id": "win-1", "_panel_token": "forged-token"}),
        ("binding_register_ledger", {"ledger_root": str(proj_a)}),
        ("binding_unbind", {"scope": "window", "_window_id": "win-1"}),
        (
            "binding_create_ledger",
            {
                "ledger_root": str(tmp_path / "agent_created"),
                "project_name": "Rogue",
                "objective_summary": "Rogue",
                "plan_summary": "Rogue",
                "scope": "window",
                "_window_id": "win-1",
            },
        ),
    ):
        resp = _rpc_tool(srv, bad_tool, bad_args, auth_token="tok-agent")
        assert "error" in resp and resp["error"]["code"] == -32003, f"Agent should be blocked on {bad_tool}: {resp}"

    assert not (tmp_path / "agent_created").exists()

    # 2. Reading a panel via resources/read mints a valid server-side panel_token -> human panel click succeeds!
    res = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}})
    assert res is not None
    html = res["result"]["contents"][0]["text"]
    ptok = _extract_panel_token(html)

    ok_resp = _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(proj_a), "scope": "window", "_window_id": "win-1", "_panel_token": ptok},
        auth_token="tok-agent",
    )
    assert "result" in ok_resp
    assert ok_resp["result"]["structuredContent"]["bound"] is True
    assert ok_resp["result"]["structuredContent"]["binding"]["project_name"] == "AI Tutor"


def test_window_isolation_switching_window_a_never_affects_window_b(tmp_path: Path) -> None:
    """Default `window` scope isolates Window A, Window B, and Window C strictly in memory; switching A never moves B."""
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_c = tmp_path / "proj_c"
    bdir = tmp_path / "user_bindings"
    init_project(proj_a, project_name="Project A", objective_summary="Obj A", plan_summary="Plan A", lang="zh")
    init_project(proj_b, project_name="Project B", objective_summary="Obj B", plan_summary="Plan B", lang="zh")
    init_project(proj_c, project_name="Project C", objective_summary="Obj C", plan_summary="Plan C", lang="zh")

    srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    ptok = _extract_panel_token(
        srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}})["result"]["contents"][0]["text"]
    )

    # Bind Window A -> proj_a, Window B -> proj_b
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_a), "scope": "window", "_window_id": "win-A", "_panel_token": ptok})
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_b), "scope": "window", "_window_id": "win-B", "_panel_token": ptok})

    # Write notes via Window A and Window B
    res_a = _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "EXCERPT_ONLY_IN_A", "_window_id": "win-A"})
    res_b = _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "EXCERPT_ONLY_IN_B", "_window_id": "win-B"})
    assert "result" in res_a and "result" in res_b

    # Verify _window_id & _panel_token NEVER leak into note files!
    all_a_text = "\n".join(p.read_text(encoding="utf-8") for p in (proj_a / "notes").rglob("*") if p.is_file())
    all_b_text = "\n".join(p.read_text(encoding="utf-8") for p in (proj_b / "notes").rglob("*") if p.is_file())
    assert "EXCERPT_ONLY_IN_A" in all_a_text and "EXCERPT_ONLY_IN_B" not in all_a_text
    assert "EXCERPT_ONLY_IN_B" in all_b_text and "EXCERPT_ONLY_IN_A" not in all_b_text
    assert "_window_id" not in all_a_text and "_panel_token" not in all_a_text and "win-A" not in all_a_text

    # Unrelated Window C MUST remain unbound!
    res_c = _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "MUST_FAIL", "_window_id": "win-C"})
    assert res_c["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # Switch Window A mid-session to proj_c -> Window B MUST stay on proj_b!
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_c), "scope": "window", "_window_id": "win-A", "_panel_token": ptok})
    _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "EXCERPT_ONLY_IN_C", "_window_id": "win-A"})
    _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "SECOND_IN_B", "_window_id": "win-B"})

    notes_b = _rpc_tool(srv, "note_pull", {"_window_id": "win-B"})["result"]["structuredContent"]["notes"]
    blob_b = "\n".join(n["content"] for n in notes_b)
    assert len(notes_b) == 2 and "EXCERPT_ONLY_IN_B" in blob_b and "SECOND_IN_B" in blob_b and "EXCERPT_ONLY_IN_C" not in blob_b

    notes_c = _rpc_tool(srv, "note_pull", {"_window_id": "win-A"})["result"]["structuredContent"]["notes"]
    assert len(notes_c) == 1 and "EXCERPT_ONLY_IN_C" in notes_c[0]["content"]

    # Restarting a fresh server instance clears ephemeral window bindings (never persisted globally!)
    srv2 = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    assert _rpc_tool(srv2, "get_current_status", {"_window_id": "win-A"})["error"]["data"]["code"] == "LEDGER_UNBOUND"
    assert _rpc_tool(srv2, "get_current_status", {"_window_id": "win-B"})["error"]["data"]["code"] == "LEDGER_UNBOUND"


def test_session_isolation_openai_meta_multi_agent_and_http_session_header(tmp_path: Path) -> None:
    """Session-level binding works ONLY with reliable host session IDs, isolates A/B, allows shared multi-agent sessions, and works over HTTP Mcp-Session-Id."""
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_c = tmp_path / "proj_c"
    bdir = tmp_path / "user_bindings"
    init_project(proj_a, project_name="Code Audit", objective_summary="Obj A", plan_summary="Plan A", lang="zh")
    init_project(proj_b, project_name="Strawberry", objective_summary="Obj B", plan_summary="Plan B", lang="zh")
    init_project(proj_c, project_name="AI Tutor", objective_summary="Obj C", plan_summary="Plan C", lang="zh")

    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        role_tokens={"tok-agent": "agent", "tok-human": "human_approver"},
        default_role="agent",
    )

    # 1. Without a host session ID, can_bind_session is False and scope="session" MUST be rejected!
    st_no_sess = _rpc_tool(srv, "binding_status", {"_window_id": "w0"})["result"]["structuredContent"]
    assert st_no_sess["capabilities"]["can_bind_session"] is False
    bad_sess = _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(proj_a), "scope": "session", "_window_id": "w0"},
        auth_token="tok-human",
    )
    assert "error" in bad_sess

    # 2. With official OpenAI _meta["openai/session"], Session A & Session B stay isolated even across server restarts!
    meta_a = {"openai/session": "codex-thread-A"}
    meta_b = {"openai/session": "codex-thread-B"}
    meta_c = {"openai/session": "codex-thread-C"}
    meta_collab = {"openai/session": "codex-thread-A-agent2"}

    assert _rpc_tool(srv, "binding_status", meta=meta_a)["result"]["structuredContent"]["capabilities"]["can_bind_session"] is True
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_a), "scope": "session"}, meta=meta_a, auth_token="tok-human")
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_b), "scope": "session"}, meta=meta_b, auth_token="tok-human")
    # Second collaborative agent explicitly binds to the SAME project A
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_a), "scope": "session"}, meta=meta_collab, auth_token="tok-human")

    # Writes land strictly in each session's bound project
    _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "FROM_SESS_A"}, meta=meta_a)
    _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "FROM_SESS_B"}, meta=meta_b)
    _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "FROM_COLLAB_A2"}, meta=meta_collab)

    # New unrelated Session C is NOT bound!
    assert _rpc_tool(srv, "get_current_status", meta=meta_c)["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # Switching Session A to proj_c leaves Session B on proj_b AND Session collab on proj_a!
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_c), "scope": "session"}, meta=meta_a, auth_token="tok-human")
    assert _rpc_tool(srv, "get_current_status", meta=meta_a)["result"]["structuredContent"]["meta"]["project_name"] == "AI Tutor"
    assert _rpc_tool(srv, "get_current_status", meta=meta_b)["result"]["structuredContent"]["meta"]["project_name"] == "Strawberry"
    collab_notes = _rpc_tool(srv, "note_pull", meta=meta_collab)["result"]["structuredContent"]["notes"]
    collab_blob = "\n".join(n["content"] for n in collab_notes)
    assert len(collab_notes) == 2 and "FROM_SESS_A" in collab_blob and "FROM_COLLAB_A2" in collab_blob and "FROM_SESS_B" not in collab_blob

    # 3. Streamable HTTP Mcp-Session-Id isolation across two live HTTP clients
    httpd = srv.build_http_server(host="127.0.0.1", port=0, require_auth=True)
    port = httpd.server_address[1]
    import threading

    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        def _http_rpc(payload: dict[str, Any], token: str, sid: str | None = None) -> tuple[dict[str, Any], str | None]:
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
            if sid:
                headers["Mcp-Session-Id"] = sid
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8")), resp.headers.get("Mcp-Session-Id")

        _, sid1 = _http_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, "tok-human")
        _, sid2 = _http_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, "tok-human")
        assert sid1 and sid2 and sid1 != sid2

        _http_rpc(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "binding_select", "arguments": {"ledger_root": str(proj_a), "scope": "session"}}},
            "tok-human",
            sid=sid1,
        )
        # sid1 sees proj_a; sid2 is STILL unbound!
        r1, _ = _http_rpc(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_current_status", "arguments": {}}},
            "tok-human",
            sid=sid1,
        )
        r2, _ = _http_rpc(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_current_status", "arguments": {}}},
            "tok-human",
            sid=sid2,
        )
        assert r1["result"]["structuredContent"]["meta"]["project_name"] == "Code Audit"
        assert r2["error"]["data"]["code"] == "LEDGER_UNBOUND"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_workspace_binding_opt_in_inheritance_and_window_override(tmp_path: Path) -> None:
    """Workspace roots surface match suggestions without auto-writing; inheritance is opt-in; windows can override safely."""
    ws_dir = tmp_path / "ws_project"
    other_ledger = tmp_path / "other_ledger"
    bdir = tmp_path / "user_bindings"
    init_project(ws_dir, project_name="Workspace Ledger", objective_summary="WS Obj", plan_summary="WS Plan", lang="zh")
    init_project(other_ledger, project_name="Other Ledger", objective_summary="O Obj", plan_summary="O Plan", lang="zh")

    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        default_role="human_approver",
    )
    # Host advertises workspace root via MCP initialize roots
    srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"roots": [{"uri": ws_dir.as_uri()}]}})

    # Unbound initially, but ws_dir appears as workspace_match suggestion (NOT auto-bound!)
    st = _rpc_tool(srv, "binding_status")["result"]["structuredContent"]
    assert st["bound"] is False
    assert st["capabilities"]["can_bind_workspace"] is True
    assert any(k["root_path"] == str(ws_dir.resolve()) and k["workspace_match"] is True for k in st["known_ledgers"])
    assert _rpc_tool(srv, "get_current_status")["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # Bind workspace with inherit_new_sessions=False -> current window works, NEW session stays unbound!
    _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(ws_dir), "scope": "workspace", "inherit_new_sessions": False, "_window_id": "win-ws-1"},
    )
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-ws-1"})["result"]["structuredContent"]["meta"]["project_name"] == "Workspace Ledger"
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-ws-new"})["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # Enable inherit_new_sessions=True -> new session in this workspace inherits ws_dir, while another window can override to other_ledger!
    _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(ws_dir), "scope": "workspace", "inherit_new_sessions": True, "_window_id": "win-ws-1"},
    )
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-ws-new"})["result"]["structuredContent"]["meta"]["project_name"] == "Workspace Ledger"

    # Window override does NOT mutate workspace binding!
    _rpc_tool(srv, "binding_select", {"ledger_root": str(other_ledger), "scope": "window", "_window_id": "win-override"})
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-override"})["result"]["structuredContent"]["meta"]["project_name"] == "Other Ledger"
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-ws-new"})["result"]["structuredContent"]["meta"]["project_name"] == "Workspace Ledger"


def test_create_ledger_optional_task_stale_guard_and_zero_ledger_pollution(tmp_path: Path) -> None:
    """Create-and-bind works, optional task validates plan_id, deleted folders fail safely, and 00~08 stay 100% clean."""
    new_dir = tmp_path / "brand_new_study"
    bdir = tmp_path / "user_bindings"
    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        default_role="human_approver",
    )

    # Create new ledger and bind to window
    created = _rpc_tool(
        srv,
        "binding_create_ledger",
        {
            "ledger_root": str(new_dir),
            "project_name": "新建多模态研究",
            "objective_summary": "初始研究目标",
            "plan_summary": "初始研究计划",
            "scope": "window",
            "_window_id": "win-new",
        },
    )["result"]["structuredContent"]
    assert created["bound"] is True
    assert (new_dir / ".research-lab" / "ledger.sqlite").is_file()

    # Add a draft plan and bind optional task_plan_id
    from research_ledger.db import ResearchLedger

    ResearchLedger(new_dir).upsert_draft_plan(plan_id="plan-task-1", title="实验任务 1")
    with_task = _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(new_dir), "scope": "window", "task_plan_id": "plan-task-1", "_window_id": "win-new"},
    )["result"]["structuredContent"]
    assert with_task["binding"]["task_plan_id"] == "plan-task-1"

    # Unknown task_plan_id rejected cleanly
    bad_task = _rpc_tool(
        srv,
        "binding_select",
        {"ledger_root": str(new_dir), "scope": "window", "task_plan_id": "plan-nonexistent", "_window_id": "win-new"},
    )
    assert "error" in bad_task

    # Zero pollution inside ledger directory: bindings.json lives strictly in bdir!
    assert (bdir / "bindings.json").is_file()
    assert not any("bindings.json" in p.name for p in new_dir.rglob("*"))

    # If the bound directory disappears on disk, server refuses to fabricate a phantom DB and reports stale_warning!
    srv._ledger_cache.clear()
    shutil.rmtree(new_dir)
    st_after = _rpc_tool(srv, "binding_status", {"_window_id": "win-new"})["result"]["structuredContent"]
    assert st_after["bound"] is False
    assert st_after["stale_warning"] is not None
    assert _rpc_tool(srv, "get_current_status", {"_window_id": "win-new"})["error"]["data"]["code"] == "LEDGER_UNBOUND"
    assert not new_dir.exists()


def test_cli_bind_codex_multi_project_plugin_and_panel_js_smoke(tmp_path: Path) -> None:
    """Verify `lab bind` CLI, Codex multi-project plugin builder, and embedded JS binding flow across all 3 panels."""
    proj_a = tmp_path / "proj_a"
    bdir = tmp_path / "user_bindings"
    init_project(proj_a, project_name="CLI & Plugin Study", objective_summary="Obj", plan_summary="Plan", lang="zh")

    # 1. `lab bind` CLI commands
    assert cli_main(["bind", "--bindings-dir", str(bdir), "add", str(proj_a)]) == 0
    assert cli_main(["bind", "--bindings-dir", str(bdir), "list"]) == 0
    assert cli_main(["bind", "--bindings-dir", str(bdir), "workspace", str(tmp_path), "--ledger", str(proj_a), "--inherit"]) == 0
    assert cli_main(["bind", "--bindings-dir", str(bdir), "status"]) == 0
    assert cli_main(["bind", "--bindings-dir", str(bdir), "clear-workspace", str(tmp_path)]) == 0
    assert cli_main(["bind", "--bindings-dir", str(bdir), "remove", str(proj_a)]) == 0

    # 2. Codex local plugin builder defaults to --multi-project (NO hardcoded --root!) when present
    build_local_path = Path(__file__).resolve().parents[1] / "plugins" / "codex" / "build_local.py"
    if build_local_path.is_file():
        spec = importlib.util.spec_from_file_location("codex_build_local", build_local_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        out_multi = tmp_path / "market_multi"
        mod.build(out_multi, mode="full", root=proj_a, lang="zh", fixed_root=False, bindings_dir=bdir)
        plugin_dir = out_multi / "plugins" / "research-ledger"
        pjson = json.loads((plugin_dir / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        assert pjson["skills"] == "./skills/"
        assert pjson["mcpServers"] == "./.mcp.json"
        assert not (plugin_dir / "hooks.json").exists()
        for sk_name in ("research-ledger", "field-notes", "research-review"):
            sk_path = plugin_dir / "skills" / sk_name / "SKILL.md"
            assert sk_path.is_file(), f"Missing bundled Codex skill: {sk_name}"
            sk_txt = sk_path.read_text(encoding="utf-8")
            assert "binding_resume" in sk_txt
        mcp_cfg = json.loads((plugin_dir / ".mcp.json").read_text(encoding="utf-8"))
        srv_entry = mcp_cfg["mcpServers"]["research-ledger-local"]
        srv_args = srv_entry["args"]
        assert "--multi-project" in srv_args and "--root" not in srv_args
        assert set(srv_entry["disabled_tools"]) == {"approve_proposal", "defer_proposal", "dismiss_proposal"}
        # Pre-registered into user-local bindings.json without mutating proj_a!
        assert any(k["root_path"] == str(proj_a.resolve()) for k in UserBindingStore(config_dir=bdir).list_known_ledgers())

        out_fixed = tmp_path / "market_fixed"
        mod.build(out_fixed, root=proj_a, lang="en", fixed_root=True)
        mcp_fixed = json.loads((out_fixed / "plugins" / "research-ledger" / ".mcp.json").read_text(encoding="utf-8"))
        fixed_args = mcp_fixed["mcpServers"]["research-ledger-local"]["args"]
        assert "--root" in fixed_args and "--multi-project" not in fixed_args

    # 3. Node.js VM smoke test of all 3 panels in multi-project mode:
    #    unbound -> picker shown (zero premature domain reads) -> select & confirm -> bound -> unbind!
    if shutil.which("node"):
        srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
        for uri in (MCP_NOTES_APP_URI, MCP_APP_URI, MCP_REVIEW_WORKBENCH_URI):
            html = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri}})["result"]["contents"][0]["text"]
            assert "<form" not in html.lower()
            assert "localStorage" not in html

            smoke_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { html, uri, ledgerRoot } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));

function makeEl(tag = "div", cls = "") {
  const names = new Set((cls || "").split(" ").filter(Boolean));
  const attrs = {};
  const el = {
    tagName: tag.toUpperCase(),
    id: "", value: "", textContent: "", type: "", name: "", checked: false, disabled: false,
    children: [], style: {}, title: "", placeholder: "", tabIndex: 0, scrollLeft: 0, scrollTop: 0, clientWidth: 1000, clientHeight: 500,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    addEventListener() {}, focus() {}, blur() {}, scrollIntoView() {},
    querySelector() { return makeEl(); },
    querySelectorAll() { return []; },
    appendChild(ch) { this.children.push(ch); return ch; },
    replaceChildren() { this.children = []; },
    set innerHTML(_v) { this.replaceChildren(); },
    classList: {
      add: n => names.add(n), remove: n => names.delete(n),
      contains: n => names.has(n),
      toggle(n, on) { if (on) names.add(n); else names.delete(n); }
    }
  };
  return el;
}
function findAll(node, pred, out = []) {
  if (!node || typeof node !== "object") return out;
  if (pred(node)) out.push(node);
  for (const ch of node.children || []) findAll(ch, pred, out);
  return out;
}

(async () => {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) {
    dom[id] = makeEl("div", cls);
    dom[id].id = id;
  }
  const body = makeEl("body");
  const root = makeEl("html");
  let receive;
  const calls = [];
  let bound = false;

  const parent = {
    postMessage(msg) {
      calls.push(msg);
      if (!msg.id) return;
      let result;
      if (msg.method === "ui/initialize") {
        result = { protocolVersion: "2026-01-26", hostCapabilities: { serverTools: {} }, hostContext: { theme: "light" } };
      } else if (msg.method === "tools/call") {
        const nm = msg.params.name;
        const a = msg.params.arguments || {};
        if (nm === "binding_status") {
          result = {
            structuredContent: {
              binding_mode: "explicit",
              bound,
              binding: bound ? { ledger_root: ledgerRoot, project_name: "CLI & Plugin Study", scope: "window", task_plan_id: null, plans: [] } : null,
              capabilities: { can_bind_window: true, can_bind_session: false, can_bind_workspace: false },
              known_ledgers: [{ root_path: ledgerRoot, project_name: "CLI & Plugin Study", plans: [], workspace_match: false }]
            }
          };
        } else if (nm === "binding_select") {
          assert.ok(a._window_id && a._window_id.startsWith("win-"));
          assert.ok(a._panel_token && a._panel_token.startsWith("rlp-"));
          assert.equal(a.scope, "workspace");
          assert.equal(a.workspace_root, ledgerRoot);
          assert.ok(a.inherit_new_sessions && a.write_anchor);
          bound = true;
          result = {
            structuredContent: {
              binding_mode: "explicit",
              bound: true,
              binding: { ledger_root: ledgerRoot, project_name: "CLI & Plugin Study", scope: "window", task_plan_id: null, plans: [] },
              capabilities: { can_bind_window: true, can_bind_session: false, can_bind_workspace: false },
              known_ledgers: [{ root_path: ledgerRoot, project_name: "CLI & Plugin Study", plans: [], workspace_match: false }]
            }
          };
        } else if (nm === "binding_unbind") {
          assert.ok(a._panel_token && a._panel_token.startsWith("rlp-"));
          bound = false;
          result = {
            structuredContent: {
              binding_mode: "explicit",
              bound: false,
              binding: null,
              capabilities: { can_bind_window: true, can_bind_session: false, can_bind_workspace: false },
              known_ledgers: [{ root_path: ledgerRoot, project_name: "CLI & Plugin Study", plans: [], workspace_match: false }]
            }
          };
        } else {
          assert.equal(bound, true, "Domain tool called while unbound: " + nm);
          assert.ok(a._window_id && a._window_id.startsWith("win-"));
          result = {
            structuredContent: {
              buckets: [{ id: "unclassified", label: "未分类", default_capture: true, system: true, note_count: 0 }],
              proposals: [],
              can_review: false,
              view: "roadmap",
              mainline: { project_name: "CLI & Plugin Study", active_objective: "Obj", active_plan: "Plan", ledger_seq: 1, authority_mode_label: "Git", open_conflicts_count: 0 },
              nodes: [], edges: [], unlinked: { plans: [], batches: [], failures: [], notice: "" }
            }
          };
        }
      }
      queueMicrotask(() => receive({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result } }));
    }
  };

  vm.runInNewContext(script, {
    window: { parent, addEventListener(t, cb) { if (t === "message") receive = cb; } },
    document: {
      body,
      documentElement: root,
      getElementById: id => dom[id] || null,
      createElement: tag => makeEl(tag),
      createTextNode: txt => ({ textContent: String(txt) }),
      createElementNS: (_ns, tag) => makeEl(tag),
      querySelectorAll: () => []
    },
    location: { hash: "" },
    setTimeout: (fn, ms) => setTimeout(fn, ms).unref(),
    clearTimeout
  });

  await tick(); await tick(); await tick();
  // First open when unbound: ONLY binding_status called, ZERO domain tool calls!
  const toolCalls1 = calls.filter(m => m.method === "tools/call").map(m => m.params.name);
  assert.deepEqual(toolCalls1, ["binding_status"]);

  // Select the ledger option and click "确认绑定"
  const opt = findAll(body, el => el.className && String(el.className).includes("rl-bind-option"))[0];
  assert.ok(opt, "Picker option missing for " + uri);
  opt.onclick();
  const confirmBtn = findAll(body, el => el.tagName === "BUTTON" && el.textContent === "确认绑定")[0];
  assert.ok(confirmBtn && confirmBtn.disabled === false);
  assert.ok(findAll(body, el => el.tagName === "INPUT" && el.value === "session")[0].disabled);
  await confirmBtn.onclick();
  assert.ok(!calls.some(m => m.params && m.params.name === "binding_select"));
  const workspace = findAll(body, el => el.id === "rlWorkspaceRootInput")[0];
  workspace.value = ledgerRoot;
  workspace.oninput();
  await findAll(body, el => el.tagName === "BUTTON" && el.textContent === "确认绑定")[0].onclick();
  await tick(); await tick();

  const toolCalls2 = calls.filter(m => m.method === "tools/call").map(m => m.params.name);
  assert.ok(toolCalls2.includes("binding_select"));
  // Domain load tool ran AFTER binding_select!
  assert.ok(toolCalls2.length >= 3);

  // Open switcher pill and click "解除绑定"
  const pill = findAll(dom.bindingMount, el => el.id === "rlBindingBtn")[0];
  assert.ok(pill && pill.textContent.includes("CLI & Plugin Study"));
  await pill.onclick();
  await tick();
  const unbindBtn = findAll(body, el => el.tagName === "BUTTON" && el.textContent === "解除绑定")[0];
  assert.ok(unbindBtn);
  await unbindBtn.onclick();
  await tick();
  assert.equal(bound, false);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
            subprocess.run(
                ["node", "-e", smoke_js],
                input=json.dumps({"html": html, "uri": uri, "ledgerRoot": str(proj_a.resolve())}),
                text=True,
                encoding="utf-8",
                check=True,
                timeout=15,
            )


def test_fresh_install_shows_archive_identity_card_first_and_activates_only_after_user_submits(tmp_path: Path) -> None:
    """Fresh install MUST pop up '研究档案身份证' first, block all writes until user fills & submits it, then generate 00~08 and activate."""
    bdir = tmp_path / "fresh_user_bindings"
    archive_dir = tmp_path / "strawberry_archive"

    # Fresh multi-project server: ZERO known ledgers, archive_dir does not exist yet!
    srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)

    # Before filling the Identity Card: zero files on disk, all domain reads/writes hard-stopped!
    assert not archive_dir.exists()
    for blocked_tool, blocked_args in (
        ("note_capture", {"excerpt_verbatim": "BLOCKED_BEFORE_ID_CARD", "_window_id": "win-fresh"}),
        ("get_current_status", {"_window_id": "win-fresh"}),
        ("review_roadmap", {"_window_id": "win-fresh"}),
    ):
        r = _rpc_tool(srv, blocked_tool, blocked_args)
        assert r["error"]["data"]["code"] == "LEDGER_UNBOUND"
    assert not archive_dir.exists()

    # Check ALL 3 panels in real Node.js VM: fresh install auto-opens Research Archive Identity Card!
    if shutil.which("node"):
        for uri in (MCP_NOTES_APP_URI, MCP_APP_URI, MCP_REVIEW_WORKBENCH_URI):
            html = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri}})["result"]["contents"][0]["text"]
            target_for_panel = tmp_path / f"panel_archive_{uri.rsplit('/', 1)[-1]}"
            assert not target_for_panel.exists()

            fresh_smoke_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { html, uri, targetDir } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));

function makeEl(tag = "div", cls = "") {
  const names = new Set((cls || "").split(" ").filter(Boolean));
  const attrs = {};
  return {
    tagName: tag.toUpperCase(),
    id: "", value: "", textContent: "", type: "", name: "", checked: false, disabled: false,
    children: [], style: {}, title: "", placeholder: "", tabIndex: 0, scrollLeft: 0, scrollTop: 0, clientWidth: 1000, clientHeight: 500,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    addEventListener() {}, focus() {}, blur() {}, scrollIntoView() {},
    querySelector() { return makeEl(); },
    querySelectorAll() { return []; },
    appendChild(ch) { this.children.push(ch); return ch; },
    replaceChildren() { this.children = []; },
    set innerHTML(_v) { this.replaceChildren(); },
    classList: {
      add: n => names.add(n), remove: n => names.delete(n),
      contains: n => names.has(n),
      toggle(n, on) { if (on) names.add(n); else names.delete(n); }
    }
  };
}
function findOne(node, pred) {
  if (!node || typeof node !== "object") return null;
  if (pred(node)) return node;
  for (const ch of node.children || []) {
    const f = findOne(ch, pred);
    if (f) return f;
  }
  return null;
}

(async () => {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) {
    dom[id] = makeEl("div", cls);
    dom[id].id = id;
  }
  const body = makeEl("body");
  const root = makeEl("html");
  let receive;
  const calls = [];
  let createdPayload = null;
  let bound = false;

  const parent = {
    postMessage(msg) {
      calls.push(msg);
      if (!msg.id) return;
      let result;
      if (msg.method === "ui/initialize") {
        result = { protocolVersion: "2026-01-26", hostCapabilities: { serverTools: {} }, hostContext: { theme: "light" } };
      } else if (msg.method === "tools/call") {
        const nm = msg.params.name;
        const a = msg.params.arguments || {};
        if (nm === "binding_status") {
          result = {
            structuredContent: {
              binding_mode: "explicit",
              bound: false,
              binding: null,
              capabilities: { can_bind_window: true, can_bind_session: false, can_bind_workspace: false, can_pick_folder: true },
              known_ledgers: []
            }
          };
        } else if (nm === "binding_pick_folder") {
          assert.ok(a._panel_token && a._panel_token.startsWith("rlp-"));
          result = { structuredContent: { supported: true, cancelled: false, path: targetDir } };
        } else if (nm === "binding_create_ledger") {
          assert.ok(a._window_id && a._window_id.startsWith("win-"));
          assert.ok(a._panel_token && a._panel_token.startsWith("rlp-"));
          assert.equal(a.workspace_root, targetDir);
          assert.ok(a.ledger_root.endsWith("研究审阅包"));
          assert.equal(a.inherit_new_sessions, true);
          assert.equal(a.write_anchor, true);
          assert.equal(a.project_name, "草莓病斑识别研究");
          assert.equal(a.scope, "workspace");
          assert.equal(a.objective_summary, undefined);
          assert.equal(a.plan_summary, undefined);
          createdPayload = a;
          bound = true;
          result = {
            structuredContent: {
              binding_mode: "explicit",
              bound: true,
              binding: {
                ledger_root: targetDir,
                ledger_id: "rlid-0123456789abcdef",
                project_name: "草莓病斑识别研究",
                scope: "window",
                task_plan_id: null,
                plans: []
              },
              capabilities: { can_bind_window: true, can_bind_session: false, can_bind_workspace: false, can_pick_folder: true },
              known_ledgers: [{ root_path: targetDir, ledger_id: "rlid-0123456789abcdef", project_name: "草莓病斑识别研究", plans: [] }]
            }
          };
        } else {
          assert.equal(bound, true, "Domain tool must NOT run before Identity Card submission: " + nm);
          result = {
            structuredContent: {
              buckets: [{ id: "unclassified", label: "未分类", default_capture: true, system: true, note_count: 0 }],
              proposals: [], can_review: false, view: "roadmap",
              mainline: { project_name: "草莓病斑识别研究", active_objective: "识别", active_plan: "阶段1", ledger_seq: 1, authority_mode_label: "Git", open_conflicts_count: 0 },
              nodes: [], edges: [], unlinked: { plans: [], batches: [], failures: [], notice: "" }
            }
          };
        }
      }
      queueMicrotask(() => receive({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result } }));
    }
  };

  vm.runInNewContext(script, {
    window: { parent, addEventListener(t, cb) { if (t === "message") receive = cb; } },
    document: {
      body, documentElement: root,
      getElementById: id => dom[id] || null,
      createElement: tag => makeEl(tag),
      createTextNode: txt => ({ textContent: String(txt) }),
      createElementNS: (_ns, tag) => makeEl(tag),
      querySelectorAll: () => []
    },
    location: { hash: "" },
    setTimeout: (fn, ms) => setTimeout(fn, ms).unref(),
    clearTimeout
  });

  await tick(); await tick(); await tick();

  // 1. Fresh install MUST immediately display the Research Archive Identity Card modal!
  const backdrop = findOne(body, el => el.id === "rlBindingBackdrop");
  assert.ok(backdrop && !backdrop.classList.contains("hidden"), "Identity card backdrop must be visible on fresh install");
  const titleEl = findOne(body, el => el.id === "rlBindModalTitle");
  assert.ok(titleEl && titleEl.textContent.includes("研究档案身份证"), "Title must show 研究档案身份证: " + (titleEl && titleEl.textContent));
  const cardBox = findOne(body, el => el.id === "rlIdentityCardBox");
  assert.ok(cardBox, "Identity Card inputs must be auto-expanded on fresh install");

  // 2. Before user fills & submits: ZERO domain tools called, write controls stay disabled!
  assert.deepEqual(calls.filter(m => m.method === "tools/call").map(m => m.params.name), ["binding_status"]);
  if (dom.saveNoteBtn) assert.equal(dom.saveNoteBtn.disabled, true);
  if (dom.refreshBtn && uri.endsWith("review-panel")) assert.equal(dom.refreshBtn.disabled, true);

  // 2b. Button toggle UX: when New Archive is open, top bar has ONLY "绑定已有研究档案文件夹";
  // clicking it opens Add Folder box and swaps top bar to ONLY "新建研究档案"; clicking again returns!
  const switchRow1 = findOne(body, el => el.id === "rlBindSwitchRow");
  assert.equal(switchRow1.children.length, 1);
  assert.equal(switchRow1.children[0].id, "rlSwitchToOpenBtn");
  assert.equal(findOne(body, el => el.id === "rlIdObjInput"), null, "Objective should be deferred until after registration");
  assert.equal(findOne(body, el => el.id === "rlIdPlanInput"), null, "Plan summary should be deferred until after registration");
  switchRow1.children[0].onclick();
  assert.ok(findOne(body, el => el.id === "rlOpenFolderBox"), "Open folder box should appear");
  assert.equal(findOne(body, el => el.id === "rlIdentityCardBox"), null);
  const switchRow2 = findOne(body, el => el.id === "rlBindSwitchRow");
  assert.equal(switchRow2.children.length, 1);
  assert.equal(switchRow2.children[0].id, "rlSwitchToCreateBtn");
  switchRow2.children[0].onclick();
  assert.ok(findOne(body, el => el.id === "rlIdentityCardBox"), "Should return to default New Archive Identity Card");

  // 3. User clicks native folder picker ("选择文件夹…") -> auto-fills folder path -> only types project name & clicks activate!
  const browseBtn = findOne(body, el => el.id === "rlIdBrowseBtn");
  assert.ok(browseBtn, "Browse folder button must be visible");
  await browseBtn.onclick();
  assert.equal(findOne(body, el => el.id === "rlIdRootInput").value, targetDir);
  findOne(body, el => el.id === "rlIdNameInput").value = "草莓病斑识别研究";
  const createBtn = findOne(body, el => el.id === "rlIdCreateBtn");
  assert.ok(createBtn && createBtn.textContent === "生成研究档案并生效");
  await createBtn.onclick();
  await tick(); await tick();

  // 4. After user submits: modal closes, topbar pill shows project name + archive ID tooltip, and panel activates!
  assert.ok(createdPayload !== null);
  assert.equal(backdrop.classList.contains("hidden"), true);
  const pill = findOne(dom.bindingMount, el => el.id === "rlBindingBtn");
  assert.ok(pill && pill.textContent.includes("草莓病斑识别研究"));
  assert.ok(pill.title.includes("rlid-0123456789abcdef"));
  if (dom.saveNoteBtn) assert.equal(dom.saveNoteBtn.disabled, false);
  assert.ok(calls.filter(m => m.method === "tools/call").length >= 3);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
            subprocess.run(
                ["node", "-e", fresh_smoke_js],
                input=json.dumps({"html": html, "uri": uri, "targetDir": str(target_for_panel)}),
                text=True,
                encoding="utf-8",
                check=True,
                timeout=15,
            )

    # Also verify real server-side execution of binding_create_ledger with a minted panel_token:
    # - Quoted Windows 'Copy as path' string ("...") MUST be normalized cleanly (never joined to cwd!)
    # - objective_summary and plan_summary are OPTIONAL (deferred until after registration!)
    panel_html_str = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 9, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}})["result"]["contents"][0]["text"]
    ptok = _extract_panel_token(panel_html_str)

    # Agent without panel_token MUST be blocked from calling binding_pick_folder
    pick_blocked = _rpc_tool(srv, "binding_pick_folder", {"purpose": "create"})
    assert pick_blocked["error"]["data"]["http_status"] == 403

    create_res = _rpc_tool(
        srv,
        "binding_create_ledger",
        {
            "ledger_root": f'"{archive_dir}"',
            "project_name": "草莓病斑识别研究",
            "scope": "window",
            "_window_id": "win-fresh",
            "_panel_token": ptok,
        },
    )
    sc = create_res["result"]["structuredContent"]
    assert sc["bound"] is True
    assert sc["binding"]["project_name"] == "草莓病斑识别研究"
    assert sc["binding"]["ledger_id"].startswith("rlid-")
    # 00~08 batch-generated ONLY AFTER user filled & submitted the Identity Card!
    assert (archive_dir / ".research-lab" / "ledger.sqlite").is_file()
    assert (archive_dir / "08-当前研究进度.md").is_file()
    assert (archive_dir / "00-研究计划.md").is_file()

    # Registering an existing archive with surrounding quotes ("...") also works cleanly!
    reg_quoted = _rpc_tool(
        srv,
        "binding_register_ledger",
        {"ledger_root": f'  "{archive_dir}"  ', "_window_id": "win-fresh", "_panel_token": ptok},
    )
    assert "result" in reg_quoted
    assert any(k["root_path"] == str(archive_dir.resolve()) for k in reg_quoted["result"]["structuredContent"]["known_ledgers"])

    # Safety guard: NEVER allow create_ledger to overwrite an existing non-empty folder (e.g. legacy hand-written 08)!
    legacy_dir = tmp_path / "手工旧档案"
    legacy_dir.mkdir()
    legacy_08 = legacy_dir / "08-当前研究进度.md"
    legacy_08.write_text("# 原有手工研究进度\n不可被覆盖！\n", encoding="utf-8")
    blocked_nonempty = _rpc_tool(
        srv,
        "binding_create_ledger",
        {
            "ledger_root": str(legacy_dir),
            "project_name": "不应覆盖",
            "scope": "window",
            "_window_id": "win-fresh",
            "_panel_token": ptok,
        },
    )
    assert "error" in blocked_nonempty
    assert "非空目录" in blocked_nonempty["error"]["message"]
    assert legacy_08.read_text(encoding="utf-8") == "# 原有手工研究进度\n不可被覆盖！\n"
    assert not (legacy_dir / ".research-lab").exists()
    # Now reads & writes succeed strictly on this bound window!
    cap = _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "ACTIVATED_AFTER_ID_CARD", "_window_id": "win-fresh"})
    assert "result" in cap
    st_ok = _rpc_tool(srv, "get_current_status", {"_window_id": "win-fresh"})["result"]["structuredContent"]
    assert st_ok["meta"]["project_name"] == "草莓病斑识别研究"
    assert st_ok["meta"]["project_uuid"] == sc["binding"]["ledger_id"]


def test_immutable_project_uuid_survives_git_rebuild_and_distinguishes_same_name_archives(tmp_path: Path) -> None:
    """Two archives with identical project_name get distinct immutable project_uuid values that survive rebuild_from_git_events."""
    from research_ledger.bindings import inspect_ledger_dir

    dir_1 = tmp_path / "same_name_1"
    dir_2 = tmp_path / "same_name_2"
    l1 = init_project(dir_1, project_name="同名研究档案", objective_summary="Obj 1", plan_summary="Plan 1", lang="zh")
    l2 = init_project(dir_2, project_name="同名研究档案", objective_summary="Obj 2", plan_summary="Plan 2", lang="zh")

    u1 = l1.get_meta_snapshot()["project_uuid"]
    u2 = l2.get_meta_snapshot()["project_uuid"]
    assert u1.startswith("rlid-") and u2.startswith("rlid-") and u1 != u2

    i1 = inspect_ledger_dir(dir_1)
    i2 = inspect_ledger_dir(dir_2)
    assert i1["ledger_id"] == u1 and i2["ledger_id"] == u2 and i1["ledger_id"] != i2["ledger_id"]

    # Rebuilding from event log restores the exact same immutable project_uuid!
    l1.rebuild_from_git_events()
    assert l1.get_meta_snapshot()["project_uuid"] == u1


def test_skill_cli_anchor_resolution_same_dir_workspace_binding_and_unbound_block(tmp_path: Path, monkeypatch) -> None:
    """Skill + `lab` CLI resolves ancestor archive (up to Git root) or workspace binding, blocks unbound/wrong-project writes, and never creates phantom notes/."""
    bdir = tmp_path / "cli_bindings"

    # Case 1: Same-directory archive inside a Git repo -> nested subdir automatically resolves parent archive!
    repo_same = tmp_path / "repo_same"
    (repo_same / ".git").mkdir(parents=True)
    init_project(repo_same, project_name="同目录研究档案", objective_summary="Obj", plan_summary="Plan", lang="zh")
    nested = repo_same / "src" / "experiments"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    assert cli_main(["--bindings-dir", str(bdir), "--expect-project", "同目录研究档案", "status"]) == 0
    assert cli_main(["--bindings-dir", str(bdir), "--expect-project", "同目录研究档案", "note", "add", "--text", "Nested note"]) == 0
    # Wrong --expect-project MUST fail with PermissionDeniedError!
    with pytest.raises(PermissionDeniedError):
        cli_main(["--bindings-dir", str(bdir), "--expect-project", "错误的项目名", "note", "add", "--text", "MUST_BLOCK"])

    # Case 2: Separated archive directory + separate code repo bound via `lab bind workspace` (zero files written into code repo!)
    code_repo = tmp_path / "code_repo"
    (code_repo / ".git").mkdir(parents=True)
    (code_repo / "pkg").mkdir()
    archive_sep = tmp_path / "archive_sep"
    init_project(archive_sep, project_name="独立档案目录", objective_summary="Obj Sep", plan_summary="Plan Sep", lang="zh")
    assert cli_main(["bind", "--bindings-dir", str(bdir), "workspace", str(code_repo), "--ledger", str(archive_sep)]) == 0
    monkeypatch.chdir(code_repo / "pkg")
    assert cli_main(["--bindings-dir", str(bdir), "--expect-project", "独立档案目录", "status"]) == 0
    assert cli_main(["--bindings-dir", str(bdir), "--expect-project", "独立档案目录", "note", "add", "--text", "From separated code repo"]) == 0
    # Code repo itself stayed 100% clean (no .research-lab, no notes/, no bindings.json)!
    assert not (code_repo / ".research-lab").exists()
    assert not (code_repo / "notes").exists()
    assert any((archive_sep / "notes").rglob("*.md"))

    # Case 3: Unbound directory & multi-project parent folder -> HARD STOP, ZERO phantom notes/ or .research-lab/!
    unbound_dir = tmp_path / "unbound_parent"
    unbound_dir.mkdir()
    monkeypatch.chdir(unbound_dir)
    with pytest.raises(LedgerUnboundError):
        cli_main(["--bindings-dir", str(bdir), "status"])
    with pytest.raises(LedgerUnboundError):
        cli_main(["--bindings-dir", str(bdir), "note", "add", "--text", "NO_PHANTOM_NOTES"])
    assert not (unbound_dir / "notes").exists()
    assert not (unbound_dir / ".research-lab").exists()

    # Case 4: Explicit --standalone allows opt-in standalone notes/ creation intentionally
    assert cli_main(["--root", str(unbound_dir), "note", "--standalone", "add", "--text", "Explicit standalone"]) == 0
    assert (unbound_dir / "notes").is_dir()


def test_adapters_multi_project_and_antigravity_templates_avoid_cwd_dot(tmp_path: Path) -> None:
    """Client config generators support --multi-project, and checked-in Antigravity templates & SKILL/AGENTS enforce archive identity."""
    from research_ledger.adapters import SUPPORTED_CLIENTS, generate_client_config

    for client in SUPPORTED_CLIENTS:
        cfg = generate_client_config(client, mode="full", with_review=True, multi_project=True)
        assert "--multi-project" in cfg["content"]
        assert '"--root"' not in cfg["content"]

    assert cli_main(["setup-client", "antigravity", "--multi-project", "--with-review", "--out-dir", str(tmp_path / "ag_mp")]) == 0
    ag_cfg = json.loads((tmp_path / "ag_mp" / "mcp_config.json").read_text(encoding="utf-8"))
    ag_args = ag_cfg["mcpServers"]["research-ledger"]["args"]
    assert "--multi-project" in ag_args and "--root" not in ag_args

    repo_root = Path(__file__).resolve().parents[1]
    for rel in (
        "plugins/antigravity/research-ledger/mcp_config.json",
        "plugins/antigravity/research-ledger-field-notes/mcp_config.json",
        "plugins/antigravity/research-ledger-review/mcp_config.json",
    ):
        data = json.loads((repo_root / rel).read_text(encoding="utf-8"))
        entry = next(iter(data["mcpServers"].values()))
        assert "--multi-project" in entry["args"] and "--root" not in entry["args"], f"{rel} still uses --root!"

    skill_txt = (repo_root / "src/research_ledger/data/templates/SKILL.md").read_text(encoding="utf-8")
    agents_txt = (repo_root / "plugins/antigravity/research-ledger/rules/AGENTS.md").read_text(encoding="utf-8")
    assert "研究档案身份证" in skill_txt
    assert "Verify Research Archive Identity First" in agents_txt


def test_antigravity_official_plugin_spec_compliance_and_readonly_review_guard(tmp_path: Path) -> None:
    """Antigravity plugins strictly follow official plugin.json & MCP Apps specs with zero hooks and strict read-only review guard."""
    repo_root = Path(__file__).resolve().parents[1]
    allowed_plugin_keys = {
        "name",
        "description",
        "logo",
        "suggestedPrompts",
        "displayName",
        "version",
        "author",
        "homepage",
        "repository",
        "disabled",
    }

    # 1. All 3 checked-in Antigravity plugins obey official plugin.json schema, ship zero hooks, and include Identity Card discipline
    plugin_dirs = (
        repo_root / "plugins/antigravity/research-ledger",
        repo_root / "plugins/antigravity/research-ledger-field-notes",
        repo_root / "plugins/antigravity/research-ledger-review",
    )
    seen_server_names: set[str] = set()
    for pdir in plugin_dirs:
        pjson = json.loads((pdir / "plugin.json").read_text(encoding="utf-8"))
        assert set(pjson.keys()) <= allowed_plugin_keys, f"Unknown top-level keys in {pdir}/plugin.json"
        assert not (pdir / "hooks.json").exists(), f"Plugin {pdir.name} must not ship unauthorized hooks.json"
        mcfg = json.loads((pdir / "mcp_config.json").read_text(encoding="utf-8"))
        for sname in mcfg["mcpServers"]:
            assert sname not in seen_server_names, f"Duplicate MCP server name: {sname}"
            seen_server_names.add(sname)
        skills = list((pdir / "skills").rglob("SKILL.md"))
        assert skills, f"Expected SKILL.md under {pdir}"
        for sk in skills:
            txt = sk.read_text(encoding="utf-8")
            assert ("研究档案身份证" in txt) or ("Research Archive Identity" in txt), f"Missing archive identity rule in {sk}"

    # 2. All-in-one Antigravity builder includes all 3 skills when mode=full + with_review=True
    assert (
        cli_main(
            [
                "setup-client",
                "antigravity",
                "--multi-project",
                "--mode",
                "full",
                "--with-review",
                "--out-dir",
                str(tmp_path / "ag_all"),
            ]
        )
        == 0
    )
    assert (tmp_path / "ag_all/skills/research-ledger/SKILL.md").is_file()
    assert (tmp_path / "ag_all/skills/field-notes/SKILL.md").is_file()
    assert (tmp_path / "ag_all/skills/research-review/SKILL.md").is_file()
    assert not (tmp_path / "ag_all/hooks.json").exists()

    # 3. --multi-project --mode full exposes note_promote, while --mode review-only omits & blocks binding_create_ledger
    bdir = tmp_path / "bindings_spec"
    srv_full = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    full_tools = {t["name"]: t for t in srv_full.tool_definitions()}
    assert "note_promote" in full_tools
    assert "binding_create_ledger" in full_tools
    for app_only in ("binding_select", "binding_unbind", "binding_register_ledger", "binding_create_ledger"):
        assert full_tools[app_only]["_meta"]["ui"]["visibility"] == ["app"]

    srv_ro = LedgerMCPServer(None, mode="review-only", lang="zh", binding_mode="explicit", bindings_dir=bdir)
    ro_tools = {t["name"] for t in srv_ro.tool_definitions()}
    assert "binding_create_ledger" not in ro_tools
    tok = srv_ro._mint_panel_token()
    ro_resp = srv_ro.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {
                "name": "binding_create_ledger",
                "arguments": {
                    "ledger_root": str(tmp_path / "should_not_exist"),
                    "project_name": "Blocked",
                    "objective_summary": "Blocked",
                    "plan_summary": "Blocked",
                    "_window_id": "win-ro",
                    "_panel_token": tok,
                },
            },
        }
    )
    assert ro_resp["error"]["data"]["http_status"] == 403
    assert not (tmp_path / "should_not_exist").exists()

    # 4. MCP Apps HTML handles host `ping` and inline ResizeObserver size-changed safely
    html = srv_full.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 100, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}}
    )["result"]["contents"][0]["text"]
    assert 'msg.method === "ping"' in html
    assert "ui/notifications/size-changed" in html
    if shutil.which("node"):
        ping_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { html } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));
function el() {
  return {
    children: [], style: {}, value: "", textContent: "", disabled: false,
    setAttribute() {}, addEventListener() {}, focus() {}, blur() {},
    querySelector() { return el(); }, querySelectorAll() { return []; },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() { this.children = []; },
    set innerHTML(_v) {}, getBoundingClientRect() { return { width: 420, height: 520 }; },
    classList: { add() {}, remove() {}, contains() { return false; }, toggle() {} }
  };
}
(async () => {
  const dom = {};
  for (const [, id] of html.matchAll(/id="([^"]+)"/g)) dom[id] = el();
  const sent = [];
  let receive;
  const parent = {
    postMessage(msg) {
      sent.push(msg);
      if (msg.method === "ui/initialize") {
        queueMicrotask(() => receive({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result: { protocolVersion: "2026-01-26", hostCapabilities: { serverTools: {} }, hostContext: { theme: "dark" } } } }));
      } else if (msg.method === "tools/call") {
        queueMicrotask(() => receive({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result: { structuredContent: { bound: false, known_ledgers: [], capabilities: { can_bind_window: true } } } } }));
      }
    }
  };
  class FakeRO { constructor(cb) { this.cb = cb; } observe() { this.cb(); } }
  const root = el();
  const body = el();
  body.scrollWidth = 420; body.scrollHeight = 520;
  vm.runInNewContext(script, {
    window: { parent, addEventListener(t, cb) { if (t === "message") receive = cb; } },
    document: { getElementById: id => dom[id], documentElement: root, body, createElement: () => el(), createTextNode: s => ({ textContent: s }) },
    ResizeObserver: FakeRO,
    setTimeout: (fn, ms) => setTimeout(fn, ms).unref(),
    clearTimeout,
  });
  await tick(); await tick();
  // Host sends JSON-RPC ping -> app MUST respond with empty result
  receive({ source: parent, data: { jsonrpc: "2.0", id: "host-ping-1", method: "ping", params: {} } });
  const pong = sent.find(m => m.id === "host-ping-1" && m.result && typeof m.result === "object");
  assert.ok(pong, "App did not respond to host ping");
  const resized = sent.find(m => m.method === "ui/notifications/size-changed" && m.params.height === 520);
  assert.ok(resized, "App did not report inline size-changed");
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        subprocess.run(
            ["node", "-e", ping_js],
            input=json.dumps({"html": html}),
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )


def test_antigravity_conversation_id_session_scope_and_mcp_roots_handshake(tmp_path: Path) -> None:
    """Official Antigravity `_meta['antigravity.google/conversation_id']` enables per-conversation session scope; standard MCP `roots/list` enables workspace scope."""
    proj_a = tmp_path / "ag_proj_a"
    proj_b = tmp_path / "ag_proj_b"
    ws_dir = tmp_path / "ag_ws"
    bdir = tmp_path / "ag_bindings"
    ws_dir.mkdir()
    init_project(proj_a, project_name="AG Alpha", objective_summary="Obj A", plan_summary="Plan A", lang="zh")
    init_project(proj_b, project_name="AG Beta", objective_summary="Obj B", plan_summary="Plan B", lang="zh")

    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        role_tokens={"tok-human": "human_approver"},
        default_role="agent",
    )

    conv_a = {"antigravity.google/conversation_id": "conv-ag-aaa"}
    conv_b = {"antigravity.google/conversation_id": "conv-ag-bbb"}

    # 1. Antigravity conversation panel advertises can_bind_session via official conversation_id
    st_a = _rpc_tool(srv, "binding_status", {"_window_id": "win-a"}, meta=conv_a)["result"]["structuredContent"]
    assert st_a["capabilities"]["can_bind_session"] is True
    assert st_a["capabilities"]["session_source"] == "antigravity.google/conversation_id"

    # Binding Conversation A with scope="session" activates BOTH the panel AND chat Agent in Conv A, leaving Conv B unbound!
    _rpc_tool(srv, "binding_select", {"ledger_root": str(proj_a), "scope": "session", "_window_id": "win-a"}, meta=conv_a, auth_token="tok-human")
    agent_a = _rpc_tool(srv, "get_current_status", meta=conv_a)
    assert agent_a["result"]["structuredContent"]["meta"]["project_name"] == "AG Alpha"
    agent_b = _rpc_tool(srv, "get_current_status", meta=conv_b)
    assert agent_b["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # 2. Standard MCP `initialize` capabilities.roots + `roots/list` response enables can_bind_workspace
    srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"roots": {"listChanged": True}},
                "clientInfo": {"name": "roots-client", "version": "1.0"},
            },
        }
    )
    assert srv._client_supports_roots is True
    srv._pending_server_requests["srv-roots-1"] = "roots/list"
    srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": "srv-roots-1",
            "result": {"roots": [{"uri": ws_dir.as_uri(), "name": "ws"}]},
        }
    )
    st_ws = _rpc_tool(srv, "binding_status", {"_window_id": "win-ws"})["result"]["structuredContent"]
    assert st_ws["capabilities"]["can_bind_workspace"] is True
    assert st_ws["capabilities"]["workspace_source"] == "mcp.roots"
    assert Path(st_ws["capabilities"]["workspace_root"]).resolve() == ws_dir.resolve()


def test_workspace_anchor_and_binding_resume_across_new_conversations(tmp_path: Path) -> None:
    """Workspace `.research-ledger.json` anchor lets new conversations auto-resume via `binding_resume` while blocking hijacks and unanchored dirs."""
    from research_ledger.bindings import WORKSPACE_ANCHOR_FILENAME, resolve_cli_workspace_ledger

    ws_a = tmp_path / "code_repo_a"
    ws_b = tmp_path / "code_repo_b"
    ws_unbound = tmp_path / "random_chat_dir"
    archive_a = tmp_path / "archives" / "study_a"
    archive_b = tmp_path / "archives" / "study_b"
    bdir = tmp_path / "resume_bindings"
    for d in (ws_a, ws_b, ws_unbound):
        d.mkdir(parents=True)
    (ws_a / ".git").mkdir()
    sub_a = ws_a / "src" / "models"
    sub_a.mkdir(parents=True)
    init_project(archive_a, project_name="Study Alpha", objective_summary="Obj A", plan_summary="Plan A", lang="zh")
    init_project(archive_b, project_name="Study Beta", objective_summary="Obj B", plan_summary="Plan B", lang="zh")

    srv = LedgerMCPServer(
        None,
        mode="full",
        with_review=True,
        lang="zh",
        binding_mode="explicit",
        bindings_dir=bdir,
        role_tokens={"tok-human": "human_approver"},
        default_role="agent",
    )

    # 1. User binds ws_a to archive_a with write_anchor=True (simulating Antigravity panel without MCP roots)
    conv1 = {"antigravity.google/conversation_id": "conv-1-full-context"}
    conv2 = {"antigravity.google/conversation_id": "conv-2-fresh-window"}
    conv3 = {"antigravity.google/conversation_id": "conv-3-unrelated"}

    _rpc_tool(
        srv,
        "binding_select",
        {
            "ledger_root": str(archive_a),
            "scope": "workspace",
            "workspace_root": str(ws_a),
            "inherit_new_sessions": True,
            "write_anchor": True,
            "_window_id": "win-1",
        },
        meta=conv1,
        auth_token="tok-human",
    )
    anchor_file = ws_a / WORKSPACE_ANCHOR_FILENAME
    assert anchor_file.is_file()
    anchor_data = json.loads(anchor_file.read_text(encoding="utf-8"))
    assert anchor_data["project_name"] == "Study Alpha"
    assert anchor_data["project_uuid"].startswith("rlid-")
    # Zero host-specific absolute paths stored inside .research-ledger.json!
    assert str(archive_a) not in anchor_file.read_text(encoding="utf-8")
    assert str(ws_a) not in anchor_file.read_text(encoding="utf-8")

    # 2. Context fills up -> user opens NEW Conversation 2 -> before resume, still unbound; after Agent calls binding_resume(sub_a), seamlessly resumes Study Alpha!
    assert _rpc_tool(srv, "get_current_status", meta=conv2)["error"]["data"]["code"] == "LEDGER_UNBOUND"
    resumed = _rpc_tool(srv, "binding_resume", {"workspace_path": str(sub_a)}, meta=conv2)["result"]["structuredContent"]
    assert resumed["resumed"] is True
    assert resumed["bound"] is True
    assert resumed["anchor_type"] == "workspace_anchor_file"
    assert resumed["binding"]["project_name"] == "Study Alpha"
    assert resumed["binding"]["ledger_id"] == anchor_data["project_uuid"]

    # Now Agent in Conversation 2 can read 08 and capture notes directly into Study Alpha!
    st2 = _rpc_tool(srv, "get_current_status", meta=conv2)["result"]["structuredContent"]
    assert st2["meta"]["project_name"] == "Study Alpha"
    assert "result" in _rpc_tool(srv, "note_capture", {"excerpt_verbatim": "RESUMED_IN_CONV_2"}, meta=conv2)

    # 3. Anti-hijack guard: even if ws_b is anchored to archive_b, Agent in conv2 (already bound to Study Alpha) CANNOT hijack conv2 to Study Beta!
    _rpc_tool(
        srv,
        "binding_select",
        {
            "ledger_root": str(archive_b),
            "scope": "workspace",
            "workspace_root": str(ws_b),
            "inherit_new_sessions": True,
            "write_anchor": True,
            "_window_id": "win-b",
        },
        auth_token="tok-human",
    )
    hijack = _rpc_tool(srv, "binding_resume", {"workspace_path": str(ws_b)}, meta=conv2)
    assert hijack["error"]["data"]["http_status"] == 403
    assert _rpc_tool(srv, "get_current_status", meta=conv2)["result"]["structuredContent"]["meta"]["project_name"] == "Study Alpha"

    # 4. Unanchored directory in Conversation 3 -> binding_resume refuses & stays LEDGER_UNBOUND!
    no_anchor = _rpc_tool(srv, "binding_resume", {"workspace_path": str(ws_unbound)}, meta=conv3)["result"]["structuredContent"]
    assert no_anchor["resumed"] is False
    assert no_anchor["reason"] == "no_approved_anchor"
    assert _rpc_tool(srv, "get_current_status", meta=conv3)["error"]["data"]["code"] == "LEDGER_UNBOUND"

    # 5. CLI anchor resolver also recognizes `.research-ledger.json` from nested subdirectory!
    cli_res = resolve_cli_workspace_ledger(sub_a, bindings_dir=bdir)
    assert cli_res["anchor"] == "workspace_anchor_file"
    assert cli_res["project_name"] == "Study Alpha"


def test_unbind_single_click_stale_panel_token_and_personal_dev_profile_creation(tmp_path: Path) -> None:
    """Single-click unbind clears linked window+session, stale rlp- token gives restart hint, and personal-dev profile works in Identity Card."""
    dev_archive = tmp_path / "eng_dev_archive"
    ws_dev = tmp_path / "eng_workspace"
    bdir = tmp_path / "eng_bindings"
    ws_dev.mkdir()

    srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    html = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}})["result"]["contents"][0]["text"]
    ptok = _extract_panel_token(html)
    conv = {"antigravity.google/conversation_id": "conv-dev-1"}

    # 1. Create a personal-dev (engineering) archive anchored to ws_dev
    res = _rpc_tool(
        srv,
        "binding_create_ledger",
        {
            "ledger_root": str(dev_archive),
            "project_name": "工程开发测试",
            "profile_name": "personal-dev",
            "scope": "workspace",
            "workspace_root": str(ws_dev),
            "inherit_new_sessions": True,
            "write_anchor": True,
            "_window_id": "win-dev",
            "_panel_token": ptok,
        },
        meta=conv,
    )
    assert res["result"]["structuredContent"]["bound"] is True
    assert (dev_archive / "06-当前项目进度.md").is_file()

    # 2. Single click on binding_unbind(scope="auto") MUST transition immediately to bound=False!
    ub = _rpc_tool(srv, "binding_unbind", {"scope": "auto", "_window_id": "win-dev", "_panel_token": ptok}, meta=conv)
    assert ub["result"]["structuredContent"]["bound"] is False

    # 3. Simulate MCP server restart (new server instance has empty _panel_tokens) -> stale rlp- token gets clear restart message + 403!
    srv2 = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    stale_resp = _rpc_tool(srv2, "binding_unbind", {"scope": "auto", "_window_id": "win-dev", "_panel_token": ptok}, meta=conv)
    assert stale_resp["error"]["data"]["http_status"] == 403
    assert "重启过期" in stale_resp["error"]["message"]


def test_empty_workspace_reuses_project_dir_with_review_pack_subfolder(tmp_path: Path) -> None:
    """Leaving workspace blank under Workspace scope uses the chosen project folder as workspace and creates a clean `研究审阅包` subfolder inside it."""
    code_proj = tmp_path / "my_code_project"
    code_proj.mkdir()
    (code_proj / "main.py").write_text("print('existing user code')\n", encoding="utf-8")
    bdir = tmp_path / "auto_sub_bindings"

    srv = LedgerMCPServer(None, mode="full", with_review=True, lang="zh", binding_mode="explicit", bindings_dir=bdir)
    html = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}})["result"]["contents"][0]["text"]
    ptok = _extract_panel_token(html)

    if shutil.which("node"):
        auto_sub_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { html, projDir } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));
function makeEl(tag = "div", cls = "") {
  const names = new Set((cls || "").split(" ").filter(Boolean));
  return {
    tagName: tag.toUpperCase(), id: "", value: "", textContent: "", type: "", name: "", checked: false, disabled: false,
    children: [], style: {}, title: "", placeholder: "",
    setAttribute() {}, addEventListener() {}, focus() {}, blur() {},
    querySelector() { return makeEl(); }, querySelectorAll() { return []; },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() { this.children = []; },
    set innerHTML(_v) { this.replaceChildren(); },
    classList: { add: n => names.add(n), remove: n => names.delete(n), contains: n => names.has(n), toggle(n, on) { if (on) names.add(n); else names.delete(n); } }
  };
}
function findOne(node, pred) {
  if (!node || typeof node !== "object") return null;
  if (pred(node)) return node;
  for (const ch of node.children || []) { const f = findOne(ch, pred); if (f) return f; }
  return null;
}
(async () => {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) { dom[id] = makeEl("div", cls); dom[id].id = id; }
  const body = makeEl("body"), root = makeEl("html");
  let receive, createdArgs = null;
  const parent = {
    postMessage(msg) {
      if (!msg.id) return;
      let result;
      if (msg.method === "ui/initialize") {
        result = { protocolVersion: "2026-01-26", hostCapabilities: { serverTools: {} }, hostContext: { theme: "light" } };
      } else if (msg.params.name === "binding_status") {
        result = { structuredContent: { binding_mode: "explicit", bound: false, binding: null, capabilities: { can_bind_window: true, can_bind_session: true, can_bind_workspace: false, can_pick_folder: true }, known_ledgers: [] } };
      } else if (msg.params.name === "binding_create_ledger") {
        createdArgs = msg.params.arguments;
        result = { structuredContent: { binding_mode: "explicit", bound: true, binding: { ledger_root: createdArgs.ledger_root, ledger_id: "rlid-1111222233334444", project_name: createdArgs.project_name, scope: "workspace", plans: [] }, capabilities: { can_bind_window: true, can_bind_session: true, can_bind_workspace: false, can_pick_folder: true }, known_ledgers: [] } };
      } else {
        result = { structuredContent: { buckets: [] } };
      }
      queueMicrotask(() => receive({ source: parent, data: { jsonrpc: "2.0", id: msg.id, result } }));
    }
  };
  vm.runInNewContext(script, {
    window: { parent, addEventListener(t, cb) { if (t === "message") receive = cb; } },
    document: { body, documentElement: root, getElementById: id => dom[id] || null, createElement: tag => makeEl(tag), createTextNode: s => ({ textContent: String(s) }) },
    setTimeout: (fn, ms) => setTimeout(fn, ms).unref(), clearTimeout
  });
  await tick(); await tick(); await tick();
  // Select workspace scope radio, leave workspace input empty, fill project folder & name
  const wsRadio = findOne(body, el => el.tagName === "INPUT" && el.value === "workspace");
  assert.ok(wsRadio.checked);
  assert.equal(findOne(body, el => el.tagName === "INPUT" && el.value === "window"), null);
  const profile = findOne(body, el => el.id === "rlIdProfileSelect");
  profile.value = "personal-dev";
  profile.onchange();
  assert.ok(findOne(body, el => el.id === "rlWorkspaceAutoHint"), "Auto subfolder hint must be visible");
  findOne(body, el => el.id === "rlIdRootInput").value = projDir;
  findOne(body, el => el.id === "rlIdNameInput").value = "单目录项目";
  await findOne(body, el => el.id === "rlIdCreateBtn").onclick();
  await tick();
  assert.ok(createdArgs !== null);
  assert.equal(createdArgs.workspace_root, projDir);
  assert.ok(createdArgs.ledger_root.endsWith("项目审阅包"), "Expected ledger_root inside 项目审阅包 subfolder: " + createdArgs.ledger_root);
  assert.equal(createdArgs.write_anchor, true);
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        subprocess.run(
            ["node", "-e", auto_sub_js],
            input=json.dumps({"html": html, "projDir": str(code_proj)}),
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )

    # Verify real server creates `my_code_project/研究审阅包` without touching `main.py`, and new conversation auto-resumes!
    res = _rpc_tool(
        srv,
        "binding_create_ledger",
        {
            "ledger_root": str(code_proj / "研究审阅包"),
            "project_name": "单目录项目",
            "profile_name": "personal-dev",
            "scope": "workspace",
            "workspace_root": str(code_proj),
            "inherit_new_sessions": True,
            "write_anchor": True,
            "_window_id": "win-1",
            "_panel_token": ptok,
        },
        meta={"antigravity.google/conversation_id": "conv-1"},
    )
    assert res["result"]["structuredContent"]["bound"] is True
    assert (code_proj / "main.py").read_text(encoding="utf-8") == "print('existing user code')\n"
    assert (code_proj / "研究审阅包" / "06-当前项目进度.md").is_file()
    assert (code_proj / ".research-ledger.json").is_file()

    # Brand new conversation opens `my_code_project` -> binding_resume lands cleanly on `研究审阅包`!
    resumed = _rpc_tool(
        srv,
        "binding_resume",
        {"workspace_path": str(code_proj)},
        meta={"antigravity.google/conversation_id": "conv-2"},
    )["result"]["structuredContent"]
    assert resumed["resumed"] is True
    assert Path(resumed["binding"]["ledger_root"]).resolve() == (code_proj / "研究审阅包").resolve()


@pytest.mark.parametrize("profile, folder", [("academic-research", "研究审阅包"), ("personal-dev", "项目审阅包")])
def test_cli_create_and_resume_from_parent(tmp_path, capsys, profile, folder):
    ws, registry = tmp_path / "code", tmp_path / "private"
    ws.mkdir()
    (ws / "source.txt").write_bytes(b"existing")
    args = ["bind", "--bindings-dir", str(registry), "create", "--workspace", str(ws),
            "--ledger", str(ws / folder), "--name", "示例", "--profile", profile]
    assert cli_main(args) == 0
    result = json.loads(capsys.readouterr().out)
    anchor = (ws / ".research-ledger.json").read_bytes()
    assert json.loads(anchor)["project_uuid"] == result["ledger_id"]
    assert (ws / "source.txt").read_bytes() == b"existing"
    assert (ws / folder / "TIMELINE.md").is_file()
    for session in ("first", "second"):
        srv = LedgerMCPServer(None, mode="full", binding_mode="explicit", bindings_dir=registry)
        meta = {"openai/session": session}
        resume = _rpc_tool(srv, "binding_resume", {"workspace_path": str(ws)}, meta=meta)
        assert resume["result"]["structuredContent"]["binding"]["ledger_id"] == result["ledger_id"]
        status = _rpc_tool(srv, "get_current_status", meta=meta)["result"]["structuredContent"]
        assert status["meta"]["project_uuid"] == result["ledger_id"]
    store = UserBindingStore(config_dir=registry)
    host = BindingContext(host_workspace_root=str(ws.resolve()))
    assert store.resume_from_workspace(host, ws)["scope"] == "workspace"
    with pytest.raises(ValidationError):
        store.create_and_bind(host, ws / "other", scope="workspace", project_name="other")
    assert not (ws / "other").exists()
    assert (ws / ".research-ledger.json").read_bytes() == anchor


def test_create_scope_checks_precede_disk_writes(tmp_path):
    store = UserBindingStore(config_dir=tmp_path / "registry")
    target = tmp_path / "archive"
    ctx = BindingContext(window_id="panel")
    for scope in ("session", "workspace", "invalid"):
        with pytest.raises(ValidationError):
            store.create_and_bind(ctx, target, scope=scope, project_name="demo")
        assert not target.exists()
    target.mkdir()
    (target / ".hidden").write_bytes(b"keep")
    with pytest.raises(ValidationError):
        store.create_and_bind(ctx, target, scope="workspace", workspace_root=tmp_path, project_name="demo")
    assert list(target.iterdir()) == [target / ".hidden"]
    assert not (tmp_path / ".research-ledger.json").exists()
    session = BindingContext(host_session_id="one")
    store.create_and_bind(session, tmp_path / "temporary", scope="session", project_name="demo")
    assert store.resolve(session)[0]["project_name"] == "demo"
    assert store.resolve(BindingContext(host_session_id="two"))[0] is None
    assert not store.list_all_bindings()["workspace_bindings"]
    assert not (tmp_path / "temporary" / ".research-ledger.json").exists()


def test_workspace_choice_replaces_only_current_session_override(tmp_path):
    store = UserBindingStore(config_dir=tmp_path / "registry")
    ws = tmp_path / "workspace"
    ws.mkdir()
    one = BindingContext(host_session_id="one", host_workspace_root=str(ws.resolve()))
    two = BindingContext(host_session_id="two", host_workspace_root=str(ws.resolve()))
    store.create_and_bind(one, tmp_path / "old", scope="session", project_name="old")
    store.bind(two, tmp_path / "old", scope="session")
    store.create_and_bind(one, ws / "new", scope="workspace", project_name="new")
    assert store.resolve(one)[0]["project_name"] == "new"
    assert store.resolve(two)[0]["project_name"] == "old"
