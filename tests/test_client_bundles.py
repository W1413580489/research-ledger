"""Tests for TraeWork and WorkBuddy / CodeBuddy self-upload client bundles."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from research_ledger.cli import main as cli_main
from research_ledger.client_bundles import build_client_bundle
from research_ledger.versions import VERSION


def test_traework_bundle_structure_and_zips(tmp_path: Path) -> None:
    out = tmp_path / "tw-kit"
    res = build_client_bundle("traework", out, lang="zh", uv=True)
    assert res["client"] == "traework"
    assert res["multi_project"] is True

    manifest_path = out / "plugin" / ".trae-plugin" / "plugin.json"
    mcp_path = out / "plugin" / ".mcp.json"
    assert manifest_path.is_file()
    assert mcp_path.is_file()
    assert (out / "plugin" / "assets" / "icon.svg").is_file()
    assert (out / "mcp-config.json").is_file()
    assert (out / "README.md").is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "research-ledger"
    assert manifest["version"] == VERSION
    assert manifest["mcp"] == "./.mcp.json"
    assert manifest["skills"] == "./skills/"
    assert "mcp-app" in manifest["keywords"]
    assert "zh-cn" in manifest["i18n"]["display_name"]

    mcp_doc = json.loads(mcp_path.read_text(encoding="utf-8"))
    srv = mcp_doc["mcpServers"]["research-ledger"]
    assert srv["command"] == "uvx"
    assert f"research-ledger=={VERSION}" in srv["args"]
    assert "--multi-project" in srv["args"]
    assert "--with-review" in srv["args"]

    plugin_zip = Path(res["plugin_zip"])
    assert plugin_zip.is_file()
    with zipfile.ZipFile(plugin_zip) as zf:
        names = set(zf.namelist())
        assert ".trae-plugin/plugin.json" in names
        assert ".mcp.json" in names
        assert "skills/research-ledger/SKILL.md" in names
        assert "skills/field-notes/SKILL.md" in names
        assert "skills/research-review/SKILL.md" in names

    assert len(res["skill_zips"]) == 3
    for sz in res["skill_zips"]:
        with zipfile.ZipFile(sz) as zf:
            assert "SKILL.md" in zf.namelist()


def test_workbuddy_bundle_via_cli_with_marketplace(tmp_path: Path) -> None:
    out = tmp_path / "wb-kit"
    rc = cli_main(["bundle", "workbuddy", "--out", str(out), "--lang", "en", "--uv"])
    assert rc == 0

    mp_path = out / "marketplace.json"
    manifest_path = out / "plugins" / "research-ledger" / ".codebuddy-plugin" / "plugin.json"
    mcp_path = out / "plugins" / "research-ledger" / ".mcp.json"
    rules_path = out / "plugins" / "research-ledger" / "rules" / "AGENTS.md"
    assert mp_path.is_file()
    assert manifest_path.is_file()
    assert mcp_path.is_file()
    assert rules_path.is_file()

    mp = json.loads(mp_path.read_text(encoding="utf-8"))
    assert mp["plugins"][0]["name"] == "research-ledger"
    assert mp["plugins"][0]["source"] == "./plugins/research-ledger"
    assert mp["plugins"][0]["version"] == VERSION

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "research-ledger"
    assert manifest["version"] == VERSION
