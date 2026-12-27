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
    assert len(list(target.glob("skills/*/SKILL.md"))) == 1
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


@pytest.mark.parametrize("client", ["codex", "antigravity"])
def test_mode_roundtrip(isolated, monkeypatch, client):
    monkeypatch.setattr(inst, "_codex", lambda *a: '{"marketplaces":[]}')
    for action, mode, expected in [
        ("install", None, "core"), ("upgrade", "full", "full"),
        ("upgrade", None, "full"), ("upgrade", "core", "core"),
    ]:
        folder = Path(inst.manage(action, client, mode=mode)["path"])
        if client == "codex":
            folder = folder / "plugins/research-ledger"
        cfg = folder / (".mcp.json" if client == "codex" else "mcp_config.json")
        entry, = json.loads(cfg.read_text("utf8"))["mcpServers"].values()
        args = entry["args"]
        assert args[args.index("--mode") + 1] == expected
        assert ("--with-review" in args) == (expected == "full")
        assert len(list(folder.glob("skills/*/SKILL.md"))) == (3 if expected == "full" else 1)
        from research_ledger.versions import doctor
        issues = doctor([cfg], folder / "skills")["issues"]
        assert not any(x.startswith(("skill_differs:", "review_not_enabled")) for x in issues)


def test_locked_directory_upgrade_falls_back_in_place(isolated, monkeypatch):
    target = Path(inst.manage("install", "antigravity", mode="full")["path"])
    assert len(list(target.glob("skills/*/SKILL.md"))) == 3
    stale = target / "stale-old-file.txt"
    stale.write_text("old", encoding="utf8")

    real_rename = Path.rename

    def locked_rename(self, dest):
        if self == target:
            raise PermissionError(13, "locked by running client", str(self))
        return real_rename(self, dest)

    monkeypatch.setattr(Path, "rename", locked_rename)
    updated = inst.manage("upgrade", "antigravity", mode="core")
    assert updated["status"] == "installed"
    assert updated["restart_client"] is True
    assert (Path(updated["backup"]) / "bundle/stale-old-file.txt").is_file()
    assert not stale.exists()
    assert len(list(target.glob("skills/*/SKILL.md"))) == 1
    cfg = json.loads((target / "mcp_config.json").read_text("utf8"))
    args = next(iter(cfg["mcpServers"].values()))["args"]
    assert args[args.index("--mode") + 1] == "core"
