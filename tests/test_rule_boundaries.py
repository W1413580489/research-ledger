"""Required guardrails for clients that load only one rules entry point."""
from pathlib import Path

import pytest

from research_ledger.adapters import PLUGIN_RULES
from research_ledger.project import init_project


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("profile", ["personal-dev", "academic-research"])
def test_archive_rules(tmp_path, profile, lang):
    ledger = init_project(tmp_path, project_name="Demo", objective_summary="Test",
                          plan_summary="Plan", lang=lang, profile_name=profile)
    rules = (tmp_path / "AGENTS.md").read_text("utf8")
    for doc in ("00", "01", "05", "06", "07", "08"):
        assert ledger.profile.doc_by_id(doc).filename in rules
    for phrase in ("seq", "ev://", "citable_restricted", "record_batch", "reconcile",
                   "save_discussion", "summary.timeline_group"):
        assert phrase in rules
    guards = (("禁止自批", "历史只追加", "合并须用户确认", "讨论不授权执行", "失败")
              if lang == "zh" else ("Never self-approve", "Append only", "Only users confirm merges",
                                    "Discussion never grants authority", "failures"))
    assert all(g in rules for g in guards)
    if profile == "personal-dev":
        assert "pending_verify" in rules and "record_claim" in rules


def test_plugin_and_skill_rules():
    for guard in ("binding_status", "binding_resume", "UUID", "read-only", "append-only",
                  "Never self-approve", "citable_restricted", "Preserve failed", "Only users confirm merges"):
        assert guard in PLUGIN_RULES
    skill = (Path(__file__).parents[1] / "src/research_ledger/data/templates/SKILL.md").read_text("utf8")
    for guard in ("--expect-project", "meta.project_uuid", "pending_verify", "citable_restricted",
                  "禁止代输确认词", "合并须用户确认", "不代核验", "不授权发布", "不自动保存",
                  "讨论不授权执行", "expected_event_id", "保留失败", "ev://"):
        assert guard in skill

