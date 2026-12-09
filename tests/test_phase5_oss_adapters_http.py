"""Phase 5 Open-Source Readiness Tests: Streamable HTTP, Auth, Remote Review, Client Adapters & Anonymity Audit."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from research_ledger.adapters import SUPPORTED_CLIENTS, build_antigravity_plugin_bundle, generate_client_config
from research_ledger.auth import init_auth_tokens, load_token_to_role_map
from research_ledger.mcp_server import MCP_APP_MIME_TYPE, MCP_APP_URI, LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.tui import run_remote_review_tui

_REPO_ROOT = Path(__file__).resolve().parent.parent

_ALLOWED_ANTIGRAVITY_PLUGIN_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def test_streamable_http_lifecycle_auth_and_remote_review(tmp_path: Path) -> None:
    """Verify live MCP Streamable HTTP (2025-03-26): Mcp-Session-Id, 202 notification, 403 agent block, remote review, 204 DELETE."""
    ledger = init_project(
        tmp_path,
        project_name="Remote Streamable HTTP Demo",
        objective_summary="Verify cross-machine Streamable HTTP MCP",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )
    tokens = init_auth_tokens(tmp_path)
    assert ".research-lab/auth_tokens.json" in (tmp_path / ".gitignore").read_text(encoding="utf-8")

    srv = LedgerMCPServer(ledger, role_tokens=load_token_to_role_map(tmp_path), default_role="agent")
    httpd = srv.build_http_server(host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/mcp"

    try:
        # 1. Initialize returns Mcp-Session-Id
        req = urllib.request.Request(
            url,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {tokens['agent']}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            sid = resp.headers.get("Mcp-Session-Id")
            assert sid and sid.startswith("rls-")

        # 2. notifications/initialized returns 202 Accepted
        req_notif = urllib.request.Request(
            url,
            data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {tokens['agent']}",
                "Mcp-Session-Id": sid,
            },
            method="POST",
        )
        with urllib.request.urlopen(req_notif, timeout=5) as resp:
            assert resp.status == 202

        # 3. Agent submits proposal over HTTP
        req_prop = urllib.request.Request(
            url,
            data=json.dumps({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "propose_gated_change",
                    "arguments": {
                        "topic_key": "remote-freeze",
                        "event_type": "activate_dataset_or_protocol",
                        "title": "Remote Freeze Suite Alpha",
                        "grant_scope": "suite-alpha",
                        "payload": {"dataset_ref": "suite-alpha@remote1"},
                    },
                },
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {tokens['agent']}",
                "Mcp-Session-Id": sid,
            },
            method="POST",
        )
        with urllib.request.urlopen(req_prop, timeout=5) as resp:
            prop = json.loads(resp.read().decode("utf-8"))["result"]["structuredContent"]

        # 4. Agent attempting approve_proposal over HTTP gets HTTP 403!
        req_bad = urllib.request.Request(
            url,
            data=json.dumps({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "approve_proposal",
                    "arguments": {
                        "proposal_id": prop["proposal_id"],
                        "expected_content_sha256": prop["content_sha256"],
                        "approver_id": "rogue-agent",
                    },
                },
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {tokens['agent']}",
                "Mcp-Session-Id": sid,
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_info.value.code == 403

        # 5. Remote human terminal review succeeds using human_approver token!
        logs: list[str] = []
        inputs = iter(["a"])
        stats = run_remote_review_tui(
            remote_url=url,
            human_token=tokens["human_approver"],
            approver_id="pi-remote",
            input_fn=lambda _p: next(inputs),
            output_fn=logs.append,
        )
        assert stats["approved"] == 1
        assert ledger.get_meta_snapshot()["active_dataset"] == "suite-alpha@remote1"

        # 6. DELETE /mcp requires valid Bearer auth and terminates session with 204; subsequent request returns 404
        req_del_unauth = urllib.request.Request(url, headers={"Mcp-Session-Id": sid}, method="DELETE")
        with pytest.raises(urllib.error.HTTPError) as exc_unauth:
            urllib.request.urlopen(req_del_unauth, timeout=5)
        assert exc_unauth.value.code == 401

        req_del = urllib.request.Request(
            url,
            headers={"Mcp-Session-Id": sid, "Authorization": f"Bearer {tokens['agent']}"},
            method="DELETE",
        )
        with urllib.request.urlopen(req_del, timeout=5) as resp:
            assert resp.status == 204

        req_after = urllib.request.Request(
            url,
            data=json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping", "params": {}}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {tokens['agent']}",
                "Mcp-Session-Id": sid,
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_after:
            urllib.request.urlopen(req_after, timeout=5)
        assert exc_after.value.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_mcp_apps_spec_compliance(tmp_path: Path) -> None:
    """Verify Antigravity MCP Apps SEP-1865 compliance: MIME type, entrypoints, empty-arg launch."""
    ledger = init_project(
        tmp_path, project_name="MCP App Spec Check", objective_summary="Goal", plan_summary="Plan"
    )
    srv = LedgerMCPServer(ledger)
    tools = {t["name"]: t for t in srv.tool_definitions()}

    review_tool = tools["list_pending_proposals"]
    assert review_tool["_meta"]["ui"]["resourceUri"] == MCP_APP_URI
    entrypoints = review_tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]
    assert {e["type"] for e in entrypoints} == {"aux_pane", "global"}

    # Entrypoint launches invoke with {}
    res = srv.call_tool("list_pending_proposals", {})
    assert res == {"proposals": []}

    # Resource uses mandatory `text/html;profile=mcp-app` MIME type
    res_list = srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
    assert res_list["result"]["resources"][0]["mimeType"] == MCP_APP_MIME_TYPE
    res_read = srv.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": MCP_APP_URI}}
    )
    html = res_read["result"]["contents"][0]["text"]
    assert res_read["result"]["contents"][0]["mimeType"] == MCP_APP_MIME_TYPE
    assert "ui/initialize" in html and "ui/notifications/initialized" in html


def test_all_client_adapters_and_antigravity_plugin_bundle(tmp_path: Path) -> None:
    """Verify all 8 client config generators (stdio & http) and Antigravity plugin.json schema."""
    for client in SUPPORTED_CLIENTS:
        for transport in ("stdio", "http"):
            cfg = generate_client_config(client, project_root="./demo", transport=transport)
            assert cfg["content"].strip()
            if cfg["format"] == "json":
                parsed = json.loads(cfg["content"])
                assert "mcpServers" in parsed

    bundle_dir = build_antigravity_plugin_bundle(tmp_path / "ag-plugin", project_root=".")
    manifest = json.loads((bundle_dir / "plugin.json").read_text(encoding="utf-8"))
    # Strict compliance: no unknown top-level fields in plugin.json
    assert set(manifest.keys()).issubset(_ALLOWED_ANTIGRAVITY_PLUGIN_KEYS)
    assert len(manifest["suggestedPrompts"]) == 3
    assert (bundle_dir / "mcp_config.json").exists()
    assert (bundle_dir / "skills" / "research-ledger" / "SKILL.md").exists()
    assert (bundle_dir / "rules" / "AGENTS.md").exists()


def test_repository_anonymity_and_sanitization_audit() -> None:
    """Ensure ZERO unpublished paper identifiers or personal host paths leak into the public repository."""
    forbidden_terms = [
        "P0-965",
        "P1-161",
        "Unbiased-73",
        "4b3dc10c",
        "EG-01",
        "代码验收研究",
        "王凌骏",
        "D:/codex",
    ]
    scan_roots = [
        _REPO_ROOT / "src",
        _REPO_ROOT / "tests",
        _REPO_ROOT / "docs",
        _REPO_ROOT / "examples",
        _REPO_ROOT / "plugins",
        _REPO_ROOT / "README.md",
        _REPO_ROOT / "README_ZH.md",
    ]
    this_file = Path(__file__).resolve()
    hits: list[str] = []
    for item in scan_roots:
        if not item.exists():
            continue
        files = [item] if item.is_file() else [p for p in item.rglob("*") if p.is_file()]
        for f in files:
            if f.resolve() == this_file or f.suffix in (".pyc", ".sqlite"):
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            for term in forbidden_terms:
                if term in text:
                    hits.append(f"{f.relative_to(_REPO_ROOT)}: {term}")
    assert hits == [], f"Found forbidden personal/paper identifiers: {hits}"
