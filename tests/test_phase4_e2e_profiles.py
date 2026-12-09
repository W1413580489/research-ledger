"""Phase 4 End-to-End Trial Tests: Full Research Lifecycle + Zero-Code `personal-dev` Profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from research_ledger import PrerequisiteError, ResearchLedger
from research_ledger.cli import main as cli_main
from research_ledger.evidence_store import EvidenceStore
from research_ledger.exporter import export_review_pack
from research_ledger.hooks import run_ci_merge_check
from research_ledger.project import init_project, sync_append_only_projections
from research_ledger.render import render_08_current_status, render_timeline


def test_phase4_full_research_lifecycle_e2e_handoff_clarity(tmp_path: Path) -> None:
    """Acceptance ①: full research lifecycle from init -> freeze -> run -> negative -> adjudicate -> export."""
    rc = cli_main([
        "--root", str(tmp_path),
        "init",
        "--name", "Demo Verification Benchmark",
        "--objective", "Evaluate evidence-grounded decision making on a clean holdout suite",
        "--plan", "Stage 1 freeze suite -> Stage 2 run main batch -> Stage 3 adjudicate & export",
        "--profile", "academic-research",
        "--authority", "git_main_authority",
    ])
    assert rc == 0

    ledger = ResearchLedger(tmp_path)

    pr_ds = ledger.submit_gated_change(
        topic_key="freeze-pool-v1",
        event_type="activate_dataset_or_protocol",
        title="Freeze Suite Alpha v1",
        grant_scope="suite-alpha",
        payload={"dataset_ref": "suite-alpha@demo1234", "protocol_ref": "eval-proto-v1"},
    )
    ledger.approve_proposal(
        proposal_id=pr_ds["proposal_id"],
        expected_content_sha256=pr_ds["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    with pytest.raises(PrerequisiteError, match="开跑前反向卡点拦截"):
        ledger.record_batch(
            batch_id="illegal-drift-batch",
            plan_id="plan-main",
            execution_status="running",
            verification_status="pending_verify",
            manifest_sha256="0000111122223333",
            dataset_ref="unapproved-pool-v99",
            check_prerun=True,
        )

    pr_plan = ledger.submit_gated_change(
        topic_key="freeze-main-plan",
        event_type="approve_experiment_plan",
        title="Freeze Main Benchmark Plan",
        grant_scope="suite-alpha",
        payload={
            "plan_id": "plan-main",
            "title": "Model-A Full Suite Evaluation",
            "dataset_ref": "suite-alpha@demo1234",
            "protocol_ref": "eval-proto-v1",
            "thresholds": {"recall": {"min": 0.85}},
        },
    )
    ledger.approve_proposal(
        proposal_id=pr_plan["proposal_id"],
        expected_content_sha256=pr_plan["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    summary_file = tmp_path / "evidence" / "runs" / "main-summary.json"
    summary_file.write_text('{"recall": "42/50", "fp": "0/50"}', encoding="utf-8")
    EvidenceStore(ledger).register_file(source_path=summary_file, evidence_id="main-summary", visibility="public")

    ledger.record_batch(
        batch_id="alpha-main-01",
        plan_id="plan-main",
        execution_status="finished",
        verification_status="verified",
        dataset_ref="suite-alpha@demo1234",
        protocol_ref="eval-proto-v1",
        manifest_sha256="abcd1234ef567890",
        check_prerun=True,
    )
    c_rec = ledger.record_claim(
        claim_id="clm-rec",
        pool_id="suite-alpha",
        comparison_id="method-x",
        metric_name="recall",
        evidence_version="ev://main-summary",
        batch_id="alpha-main-01",
        value_text="42/50 (84.0%)",
        numeric_value=42 / 50,
    )
    assert c_rec["threshold_notices"][0]["failure_kind"] == "below_threshold_pending_review"

    pr_clm = ledger.submit_gated_change(
        topic_key="cite-rec-restricted",
        event_type="adjudicate_claim_status",
        title="Approve single-model primary metric (with boundary)",
        grant_scope="suite-alpha",
        payload={
            "claim_id": "clm-rec",
            "new_status": "citable_restricted",
            "boundary_note": "Single-model Model-A result; cross-model generalization pending",
        },
    )
    ledger.approve_proposal(
        proposal_id=pr_clm["proposal_id"],
        expected_content_sha256=pr_clm["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    sync_append_only_projections(ledger)
    assert run_ci_merge_check(ledger)["ok"] is True

    doc08 = render_08_current_status(ledger)
    tl = render_timeline(ledger)
    assert "suite-alpha@demo1234" in doc08
    assert "受限可引用" in doc08
    assert "Single-model Model-A result" in doc08
    assert "低于预登记门槛（待复盘归因）" in tl

    pack = export_review_pack(ledger, tmp_path / "exported_pack", mode="formal")
    assert pack["in_scope_conflicts"] == 0
    assert (tmp_path / "exported_pack" / "08-当前研究进度.md").exists()
    assert (tmp_path / "exported_pack" / "TIMELINE.md").exists()


def test_phase4_personal_dev_profile_zero_code_change(tmp_path: Path) -> None:
    """Acceptance ②: switching to `personal-dev` profile works with zero code changes."""
    ledger = init_project(
        tmp_path,
        project_name="Personal Expense CLI",
        objective_summary="Build a local-first personal finance CLI with CSV import and monthly reports",
        plan_summary="MVP: SQLite ledger + bank CSV parser + monthly summary",
        profile_name="personal-dev",
        authority_mode="git_main_authority",
    )

    assert (tmp_path / "00-项目愿景与范围.md").exists()
    assert (tmp_path / "01-架构与技术选型.md").exists()
    assert (tmp_path / "05-重要架构决策ADR.md").exists()
    assert (tmp_path / "06-当前项目进度.md").exists()
    assert not (tmp_path / "02-相关文献.md").exists()

    pr = ledger.submit_gated_change(
        topic_key="iter-01-csv",
        event_type="approve_experiment_plan",
        title="Freeze Iteration 01: CSV Importer",
        grant_scope="iter-01",
        payload={
            "plan_id": "iter-01",
            "title": "Bank CSV parser & deduplicated import",
            "dataset_ref": "schema-v1",
            "is_exploratory": False,
        },
    )
    ledger.approve_proposal(
        proposal_id=pr["proposal_id"],
        expected_content_sha256=pr["content_sha256"],
        approver_id="dev-owner",
        role="human_approver",
        verification_source="local_tui",
    )

    sync_append_only_projections(ledger)
    doc06 = (tmp_path / "06-当前项目进度.md").read_text(encoding="utf-8")
    adr = (tmp_path / "05-重要架构决策ADR.md").read_text(encoding="utf-8")
    assert "个人项目开发模板包" in doc06
    assert "Freeze Iteration 01: CSV Importer" in adr
    assert run_ci_merge_check(ledger)["ok"] is True


def test_phase4_english_language_mode_end_to_end(tmp_path: Path) -> None:
    """Verify `--lang en` generates pure English 00~08 filenames and pure English rendered views."""
    rc = cli_main([
        "--root", str(tmp_path),
        "init",
        "--name", "English Benchmark Study",
        "--objective", "Verify reproducible claims across heterogeneous AI agents",
        "--plan", "Freeze dataset -> run main batch -> adjudicate -> export",
        "--profile", "academic-research",
        "--authority", "git_main_authority",
        "--lang", "en",
    ])
    assert rc == 0

    expected_files = [
        "00-research-plan.md",
        "01-core-objectives.md",
        "02-related-literature.md",
        "03-datasets-and-preprocessing.md",
        "04-planned-experiments.md",
        "05-completed-experiments.md",
        "06-failures-and-negative-findings.md",
        "07-key-decisions.md",
        "08-current-progress.md",
        "TIMELINE.md",
        "README.md",
        "AGENTS.md",
    ]
    for fname in expected_files:
        assert (tmp_path / fname).exists(), f"Missing English file: {fname}"

    doc08 = (tmp_path / "08-current-progress.md").read_text(encoding="utf-8")
    tl = (tmp_path / "TIMELINE.md").read_text(encoding="utf-8")
    rm = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "# Current Research Progress" in doc08
    assert "## 1. Active Mainline & Frozen Versions" in doc08
    assert "# Research Evolution & Milestone Timeline" in tl
    assert "08-current-progress.md" in rm
    # Ensure zero Chinese characters leaked into pure English rendered outputs
    for text in (doc08, tl, rm):
        assert not any("\u4e00" <= ch <= "\u9fff" for ch in text)

