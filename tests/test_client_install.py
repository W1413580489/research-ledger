import json
from pathlib import Path

import pytest

from research_ledger import installer as inst


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    monkeypatch.setattr(inst, "doctor", lambda *args: {"issues": []})
    return tmp_path


def test_antigravity_backup_and_unmanaged(isolated):
    target = Path(inst.manage("install", "antigravity")["path"])
    cfg = json.loads((target / "mcp_config.json").read_text("utf8"))
    server = next(iter(cfg["mcpServers"].values()))
    assert "--multi-project" in server["args"] and "--root" not in server["args"]
    assert len(list(target.glob("skills/*/SKILL.md"))) == 3
    updated = inst.manage("upgrade", "antigravity")
    assert (Path(updated["backup"]) / "bundle/plugin.json").is_file()
    inst.manage("uninstall", "antigravity")
    assert not target.exists()
    target.mkdir()
    for action in ("install", "uninstall"):
        with pytest.raises(RuntimeError, match="Unmanaged"):
            inst.manage(action, "antigravity")


def test_codex_rollback(isolated, monkeypatch):
    calls = []

    def fake(*args):
        calls.append(args)
        if args[0] == "add":
            raise RuntimeError("plugin failed")
        return '{"marketplaces":[]}'

    monkeypatch.setattr(inst, "_codex", fake)
    with pytest.raises(RuntimeError, match="plugin failed"):
        inst.manage("install", "codex")
    assert calls[-1] == ("marketplace", "remove", "ledger-local")
    assert not (isolated / ".research-ledger/clients/codex").exists()


def test_codex_existing_market(isolated, monkeypatch):
    monkeypatch.setattr(inst, "_codex", lambda *args: json.dumps(
        {"marketplaces": [{"name": "ledger-local", "root": str(isolated)}]}))
    with pytest.raises(RuntimeError, match="elsewhere"):
        inst.manage("install", "codex")
