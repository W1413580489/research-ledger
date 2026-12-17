"""Test release archives when explicitly built before pytest."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from research_ledger.project import init_project

DIST = Path(__file__).resolve().parents[1] / "dist/desktop"


@pytest.mark.parametrize("client", ["workbuddy", "traework"])
@pytest.mark.skipif(os.environ.get("LEDGER_TEST_KITS") != "1", reason="Build desktop kits first")
def test_release(client, tmp_path):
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
    root = tmp_path / "研究 项目"
    root.mkdir()
    init_project(root, project_name="Desktop", objective_summary="Test", plan_summary="Smoke")
    cmd = [sys.executable, str(dest / "install.py")]
    subprocess.run([*cmd, "install", str(root)], check=True)
    subprocess.run([*cmd, "check"], check=True)
    subprocess.run([*cmd, "install", str(root)], check=True)
    config = dest / "local-mcp.json"
    config.write_text(config.read_text(encoding="utf8").replace("--root", "--other"), encoding="utf8")
    assert subprocess.run([*cmd, "check"]).returncode != 0
    subprocess.run([*cmd, "uninstall"], check=True)
    assert (root / ".research-lab/profile.json").exists()
