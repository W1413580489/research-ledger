"""Offline host contract tests. These do not assert a particular desktop app is installed."""

import json
import tomllib

import pytest

from research_ledger.adapters import SUPPORTED_CLIENTS, generate_client_config
from research_ledger.cli import main, run_setup_wizard
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project


@pytest.mark.parametrize("client", SUPPORTED_CLIENTS)
def test_config_isolation_and_windows_paths(client):
    root = r"D:\AI 研究\test\notes"
    names = set()
    for mode in ("core", "notes-only", "review-only", "full"):
        cfg = generate_client_config(client, project_root=root, mode=mode, with_review=mode == "full")
        content = cfg["content"]
        if cfg["format"] == "toml":
            servers = tomllib.loads(content)["mcp_servers"]
        elif cfg["format"] == "json":
            servers = json.loads(content)["mcpServers"]
        else:
            # The YAML generator uses a JSON flow sequence. Keep PyYAML optional.
            name = content.split('serverName: "')[1].split('"')[0]
            servers = {name: {"args": json.loads(content.split("args: ")[1])}}
        (name, entry), = servers.items()
        names.add(name)
        assert entry["args"][1] == root
        assert ("--with-review" in entry["args"]) == (mode == "full")
    assert names == {"research-ledger", "research-ledger-field-notes", "research-ledger-review"}


def test_http_credentials_and_plugin_transport(tmp_path):
    def config(client):
        return generate_client_config(client, transport="http")["content"]

    assert "expandTemplates: true" in config("deepseek-harness")
    assert "credential:RESEARCH_LEDGER_TOKEN" in config("deepseek-harness")
    assert "env:RESEARCH_LEDGER_TOKEN" in config("cursor")
    for client in ("claude-code", "codebuddy"):
        assert "Bearer ${RESEARCH_LEDGER_TOKEN}" in config(client)
    assert "bearer_token_env_var" in config("codex")
    url = "https://example.invalid/mcp"
    result = run_setup_wizard(project_root=".", client="antigravity", transport="http",
                              remote_url=url, out_dir=str(tmp_path), with_review=True, non_interactive=True)
    assert len(result["plugin_bundles"]) == 1
    remote = json.loads((tmp_path / "research-ledger/mcp_config.json").read_text(encoding="utf8"))
    entry = remote["mcpServers"]["research-ledger"]
    assert entry["serverUrl"] == url and entry["variables"][0]["name"] == "RESEARCH_LEDGER_TOKEN"
    assert main(["setup-client", "antigravity", "--with-review", "--out-dir", str(tmp_path / "local")]) == 0
    local = json.loads((tmp_path / "local/mcp_config.json").read_text(encoding="utf8"))
    assert "--with-review" in local["mcpServers"]["research-ledger"]["args"]


def test_panel_entrypoints_and_default_theme(tmp_path):
    ledger = init_project(tmp_path, project_name="UI", objective_summary="UI", plan_summary="Check panels")
    server = LedgerMCPServer(ledger, mode="full", with_review=True)
    tools = {tool["name"]: tool for tool in server.tool_definitions()}
    for name in ("list_pending_proposals", "note_open", "review_open"):
        meta = tools[name]["_meta"]
        assert {e["type"] for e in meta["openai/ui"]["entrypoints"]} == {"thread", "global"}
        assert {e["type"] for e in meta["com.google.antigravity/ui"]["entrypoints"]} == {"aux_pane", "global"}
        result = server.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                                        "params": {"uri": meta["ui"]["resourceUri"]}})
        panel = result["result"]["contents"][0]
        assert panel["mimeType"] == "text/html;profile=mcp-app"
        html = panel["text"]
        assert "color-scheme: light" in html.split(":root {", 1)[1].split("}", 1)[0]
        assert ':root[data-theme="dark"]' in html
        if name != "list_pending_proposals":
            assert "setMode(true);" in html


@pytest.mark.parametrize("lang,titles", [
    ("zh", ("科研现场笔记", "研究复盘", "候选决策审阅台")),
    ("en", ("Field Notes", "Research Review", "Proposal Review")),
])
def test_localized_panel_names(tmp_path, lang, titles):
    from research_ledger.notes import render_field_notes_html
    from research_ledger.review_ui import render_research_review_html

    ledger = init_project(tmp_path, project_name="UI", objective_summary="UI", plan_summary="UI", lang=lang)
    server = LedgerMCPServer(ledger, mode="full", with_review=True)
    tools = {tool["name"]: tool for tool in server.tool_definitions()}
    resources = server.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
    names = {item["uri"]: item["name"] for item in resources["result"]["resources"]}
    for tool_name, title in zip(("note_open", "review_open", "list_pending_proposals"), titles):
        tool = tools[tool_name]
        uri = tool["_meta"]["ui"]["resourceUri"]
        assert tool["title"] == names[uri] == title
        entries = tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]
        assert all(item["title"] == title for item in entries)
        response = server.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "resources/read",
                                          "params": {"uri": uri}})
        html = response["result"]["contents"][0]["text"]
        assert f"<title>{title}</title>" in html and f">{title}</h2>" in html
    for render, title in zip((render_field_notes_html, render_research_review_html), titles):
        assert f"<title>{title}</title>" in render(lang=lang, transport="local_http")


@pytest.mark.parametrize("client, target", [("traework", "TraeWork Desktop"), ("workbuddy", "WorkBuddy")])
def test_desktop_registration(client, target):
    root = "/Users/test/研究 项目"
    cfg = generate_client_config(client, project_root=root)
    assert cfg["target_path"].startswith(target)
    entry = json.loads(cfg["content"])["mcpServers"]["research-ledger"]
    assert entry["args"][:2] == ["--root", root]
    http = generate_client_config(client, transport="http")
    remote = json.loads(http["content"])["mcpServers"]["research-ledger"]
    assert remote["headers"]["Authorization"] == "Bearer <AGENT_TOKEN>"
    assert "command" not in remote
