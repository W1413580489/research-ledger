"""Test release archives when explicitly built before pytest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from research_ledger.project import init_project

DIST = Path(os.environ.get("RL_TEST_KITS_DIR", Path(__file__).resolve().parents[1] / "dist/desktop"))


@pytest.mark.parametrize("client", ["workbuddy", "traework"])
@pytest.mark.skipif(os.environ.get("LEDGER_TEST_KITS") != "1", reason="Build desktop kits first")
def test_release(client, tmp_path, monkeypatch):
    digest, name = next(line.split() for line in (DIST / "SHA256SUMS").read_text().splitlines()
                        if f"-{client}-" in line)
    archive = DIST / name
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest
    dest = tmp_path / "中文 Kit"
    with zipfile.ZipFile(archive) as kit:
        assert kit.read("client.txt").decode() == client
        assert "local-mcp.json" not in kit.namelist()
        kit.extractall(dest)
    for skill in ["research-ledger", "field-notes", "research-review"]:
        with zipfile.ZipFile(dest / (skill + ".zip")) as z:
            assert z.read("SKILL.md").decode().splitlines()[1] == "name: " + skill
            if skill == "research-ledger":
                assert "references/tools.md" in z.namelist()
    config = dest / "local-mcp.json"
    cmd = [sys.executable, str(dest / "install.py")]
    monkeypatch.setenv("RESEARCH_LEDGER_BINDINGS_DIR", str(tmp_path / "registry"))
    install_output = subprocess.check_output(
        [*cmd, "install"], env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    ).decode("utf-8")
    assert str(dest) in install_output
    subprocess.run([*cmd, "check"], check=True)
    entry = json.loads(config.read_text(encoding="utf8"))["mcpServers"]["research-ledger"]
    assert "--multi-project" in entry["args"] and "--root" not in entry["args"]
    assert not list(tmp_path.rglob("ledger.sqlite"))
    assert not list(tmp_path.rglob(".research-ledger.json"))
    assert subprocess.run([*cmd, "install", "--fixed-root", str(tmp_path / "missing")]).returncode != 0
    workspace = tmp_path / "项目 workspace"
    workspace.mkdir()
    ledger = workspace / "项目审阅包"
    lab = Path(entry["command"]).with_name("lab.exe" if sys.platform == "win32" else "lab")
    env = {**os.environ, "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    created = json.loads(subprocess.check_output([
        lab, "bind", "create", "--workspace", workspace, "--ledger", ledger,
        "--name", "Desktop", "--profile", "personal-dev",
    ], cwd=dest, env=env))
    for session in ("first", "next"):
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26",
             "capabilities": {}, "clientInfo": {"name": "preview-test", "version": "1"}}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/call", "params": {"name": "binding_resume",
             "arguments": {"workspace_path": str(workspace)}, "_meta": {"openai/session": session}}},
            {"id": 3, "method": "tools/call", "params": {"name": "get_current_status",
             "arguments": {}, "_meta": {"openai/session": session}}},
        ]
        payload = "".join(json.dumps({"jsonrpc": "2.0", **req}) + "\n" for req in requests)
        response = subprocess.check_output([entry["command"], *entry["args"]],
                                           cwd=dest, input=payload, encoding="utf8", timeout=30)
        _, resumed, status = map(json.loads, response.splitlines())
        assert resumed["result"]["structuredContent"]["binding"]["ledger_id"] == created["ledger_id"]
        assert status["result"]["structuredContent"]["meta"]["project_uuid"] == created["ledger_id"]
    config.write_text(config.read_text(encoding="utf8").replace("--multi-project", "--other"), encoding="utf8")
    assert subprocess.run([*cmd, "check"]).returncode != 0
    root = tmp_path / "研究 项目"
    root.mkdir()
    init_project(root, project_name="Desktop", objective_summary="Test", plan_summary="Smoke")
    subprocess.run([*cmd, "install", "--fixed-root", str(root)], check=True)
    fixed = config.read_bytes()
    assert b"--root" in fixed and b"--multi-project" not in fixed
    subprocess.run([*cmd, "check"], check=True)
    subprocess.run([*cmd, "install", str(root)], check=True)
    assert config.read_bytes() == fixed
    config.write_text(config.read_text(encoding="utf8").replace("--root", "--other"), encoding="utf8")
    assert subprocess.run([*cmd, "check"]).returncode != 0
    subprocess.run([*cmd, "uninstall"], check=True)
    assert (root / ".research-lab/profile.json").exists()
    assert (ledger / ".research-lab/profile.json").exists()
