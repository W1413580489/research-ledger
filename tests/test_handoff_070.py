"""Offline compatibility of handoff, client rules and optional hooks."""
import json
from pathlib import Path

import pytest

from research_ledger.adapters import PLUGIN_RULES
from research_ledger.cli import main
from research_ledger.hooks import install_pre_commit_hook
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.render import verify_generated_signature


@pytest.mark.parametrize("profile", ["personal-dev", "academic-research"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_brief(tmp_path, profile, lang):
    ledger = init_project(tmp_path, project_name="Demo", plan_summary="Plan",
                          objective_summary="Objective", profile_name=profile, lang=lang)
    server = LedgerMCPServer(ledger, role_tokens={"b": "blind_reviewer"})
    ledger.save_discussion(topic_key="topic", title="Topic", summary="private-detail")
    for i in range(10):
        summary = {"timeline_group": {"task_title": "Widget", "task_id": "feature",
                                      "group_title": "Suite", "group_id": "suite"}}
        if i == 9:
            summary["drift_flags"] = ["protocol"]
        ledger.record_batch(batch_id=f"batch-{i}", plan_id="demo", manifest_sha256=str(i)*64,
                            summary=summary, execution_status="failed_tech" if i == 7 else "finished",
                            verification_status="verify_failed" if i == 8 else "pending_verify")
    before = ledger.get_ledger_seq()
    status = server.call_tool("get_current_status", {"view": "brief"})
    full = server.call_tool("get_current_status")
    assert full == server.call_tool("get_current_status", {"view": "full"})
    assert status["discussions"] == full["discussions"]
    assert json.dumps(status).count("private-detail") == 1
    assert "private-detail" not in str(server.call_tool("get_current_status", {"view": "brief"}, auth_token="b"))
    md = status["markdown_08"]
    assert verify_generated_signature(md)[0] and "batch-0" not in md
    assert all(f"batch-{i}" in md for i in range(6, 10))
    assert "batch-0" in full["markdown_08"] and "view=full" in md
    if profile == "personal-dev":
        assert "Widget" in md
        assert ("9/10" in md and ("待审提案 0" if lang == "zh" else "0 pending proposals") in md)
    assert ("Drift" if lang == "en" else "口径偏离") in md
    assert ledger.get_ledger_seq() == before


def test_hook_preservation(tmp_path, capsys):
    ledger = init_project(tmp_path, project_name="Demo", plan_summary="Plan", objective_summary="Test")
    (tmp_path / ".git").mkdir()
    assert main(["--root", str(tmp_path), "doctor"]) == 0
    assert "absent" in json.loads(capsys.readouterr().out)["local_pre_commit"]
    path = install_pre_commit_hook(ledger)
    assert install_pre_commit_hook(ledger) == path
    path.write_bytes(b"custom hook")
    with pytest.raises(FileExistsError):
        install_pre_commit_hook(ledger)
    assert path.read_bytes() == b"custom hook"


def test_rules():
    root = Path(__file__).resolve().parents[1]
    assert (root / "plugins/antigravity/research-ledger/rules/AGENTS.md").read_text("utf8") == PLUGIN_RULES
