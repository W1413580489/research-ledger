"""Phase 2 Automated Acceptance Tests (Zero Double-Approval, TOCTOU, Scoped Conflicts, Hooks & Export)."""

from __future__ import annotations

from pathlib import Path

import pytest

from research_ledger import ConflictBlockedError, LedgerError, ProposalStaleError, ValidationError
from research_ledger.exporter import export_review_pack
from research_ledger.hooks import run_ci_merge_check, validate_working_changes
from research_ledger.project import init_project, sync_append_only_projections
from research_ledger.render import render_08_current_status
from research_ledger.tui import run_review_tui


def test_phase2_zero_double_approval_and_history_backfill(tmp_path: Path) -> None:
    """Acceptance ①: matching ApprovalReceipt & history backfill never trigger second approval."""
    ledger = init_project(
        tmp_path,
        project_name="Dual-Path Approval Demo",
        objective_summary="Initial research question",
        plan_summary="Initial project plan",
        authority_mode="git_main_authority",
    )

    bf = ledger.append_history_backfill(
        doc_id="00",
        title="Early exploratory outline archive",
        body="Archive original pilot design without altering active main objective.",
        source_ref="appendices/legacy-pilot.md",
    )
    assert bf["ack"] is True
    assert ledger.list_proposals() == []

    p1 = ledger.submit_gated_change(
        topic_key="freeze-suite-alpha",
        event_type="activate_dataset_or_protocol",
        title="Freeze Suite Alpha Dataset",
        grant_scope="suite-alpha",
        payload={"dataset_ref": "suite-alpha@demo01", "summary": "Double-checked benchmark snapshot"},
    )
    app = ledger.approve_proposal(
        proposal_id=p1["proposal_id"],
        expected_content_sha256=p1["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )
    receipt = app["receipt"]

    sync_append_only_projections(ledger)
    doc07 = (tmp_path / "07-重要决策修改记录.md").read_text(encoding="utf-8")
    assert "Freeze Suite Alpha Dataset" in doc07
    assert ledger.list_proposals() == []

    res_reuse = ledger.submit_gated_change(
        topic_key="freeze-suite-alpha-peer",
        event_type="activate_dataset_or_protocol",
        title="Freeze Suite Alpha Dataset",
        grant_scope="suite-alpha",
        payload={"dataset_ref": "suite-alpha@demo01", "summary": "Double-checked benchmark snapshot"},
    )
    assert res_reuse["mode"] == "reused_existing_approval"
    assert res_reuse["reused_receipt_id"] == receipt["receipt_id"]
    assert ledger.list_proposals() == []

    res_direct = ledger.submit_gated_change(
        topic_key="freeze-suite-alpha-direct",
        event_type="activate_dataset_or_protocol",
        title="Freeze Suite Alpha Dataset",
        grant_scope="suite-alpha",
        payload={"dataset_ref": "suite-alpha@demo01", "summary": "Double-checked benchmark snapshot"},
        approval_receipt=receipt,
    )
    assert res_direct["mode"] == "direct_sync_committed"


def test_phase2_toctou_stale_diff_and_single_topic_update_and_dismiss(tmp_path: Path) -> None:
    """Acceptance ② & ③: same topic_key updates in place; stale approval fails with diff; dismiss suppresses spam."""
    ledger = init_project(
        tmp_path,
        project_name="TOCTOU Guard Demo",
        objective_summary="Verify content-bound approvals",
        plan_summary="Plan",
    )

    p_v1 = ledger.submit_gated_change(
        topic_key="budget-eval-run",
        event_type="approve_experiment_plan",
        title="Evaluation API Budget",
        grant_scope="suite-alpha",
        payload={
            "plan_id": "plan-eval",
            "title": "Cross-Model Eval",
            "dataset_ref": "suite-alpha@v1",
            "thresholds": {"recall": {"min": 0.8}},
            "budget_calls": 500,
        },
    )
    assert p_v1["mode"] == "proposal_created"
    assert p_v1["proposal_revision"] == 1

    p_v2 = ledger.submit_gated_change(
        topic_key="budget-eval-run",
        event_type="approve_experiment_plan",
        title="Evaluation API Budget",
        grant_scope="suite-alpha",
        payload={
            "plan_id": "plan-eval",
            "title": "Cross-Model Eval",
            "dataset_ref": "suite-alpha@v1",
            "thresholds": {"recall": {"min": 0.8}},
            "budget_calls": 2000,
        },
    )
    assert p_v2["mode"] == "proposal_updated"
    assert p_v2["proposal_id"] == p_v1["proposal_id"]
    assert p_v2["proposal_revision"] == 2
    assert len(ledger.list_proposals()) == 1

    with pytest.raises(ProposalStaleError) as exc_info:
        ledger.approve_proposal(
            proposal_id=p_v1["proposal_id"],
            expected_content_sha256=p_v1["content_sha256"],
            approver_id="pi",
            role="human_approver",
            verification_source="local_tui",
        )
    assert "budget_calls" in exc_info.value.diff
    assert exc_info.value.diff["budget_calls"] == {"approved": 500, "current": 2000}

    outputs: list[str] = []
    inputs = iter(["d", "Budget too high; discussion only"])
    stats = run_review_tui(ledger, input_fn=lambda _p: next(inputs), output_fn=outputs.append)
    assert stats["dismissed"] == 1

    again = ledger.submit_gated_change(
        topic_key="budget-eval-run",
        event_type="approve_experiment_plan",
        title="Evaluation API Budget",
        grant_scope="suite-alpha",
        payload={
            "plan_id": "plan-eval",
            "title": "Cross-Model Eval",
            "dataset_ref": "suite-alpha@v1",
            "thresholds": {"recall": {"min": 0.8}},
            "budget_calls": 2000,
        },
    )
    assert again["mode"] == "ignored_dismissed_discussion"


def test_phase2_scoped_conflict_non_blocking_08_and_scoped_export(tmp_path: Path) -> None:
    """Acceptance ④ & ⑤: single-claim conflict does not block 08 or Suite A formal export; zero broken links."""
    ledger = init_project(
        tmp_path,
        project_name="Scoped Conflict Demo",
        objective_summary="Parallel multi-suite evaluation",
        plan_summary="Suite A + Suite B",
    )
    ledger.record_batch(
        batch_id="sa-b1", plan_id="plan-sa", execution_status="finished",
        verification_status="verified", manifest_sha256="aaaa111122223333",
    )
    ledger.record_batch(
        batch_id="sb-b1", plan_id="plan-sb", execution_status="finished",
        verification_status="verified", manifest_sha256="bbbb111122223333",
    )

    c1 = ledger.record_claim(
        pool_id="suite-a", comparison_id="method_a_vs_base", metric_name="hit_rate",
        evidence_version="v1", batch_id="sa-b1", value_text="88/100", numeric_value=0.88,
    )
    pr = ledger.submit_gated_change(
        topic_key="ok-sa", event_type="adjudicate_claim_status", title="Approve Suite A",
        grant_scope="suite-a", payload={"claim_id": c1["claim_id"], "new_status": "citable"},
    )
    ledger.approve_proposal(
        proposal_id=pr["proposal_id"], expected_content_sha256=pr["content_sha256"],
        approver_id="pi", role="human_approver", verification_source="local_tui",
    )

    ledger.record_claim(
        pool_id="suite-b", comparison_id="method-b", metric_name="recall",
        evidence_version="v1", batch_id="sb-b1", value_text="70/80", numeric_value=70 / 80,
    )
    conf_res = ledger.record_claim(
        pool_id="suite-b", comparison_id="method-b", metric_name="recall",
        evidence_version="v2", batch_id="sb-b1", value_text="70/82", numeric_value=70 / 82,
        base_ledger_seq=1, actor="agent-b",
    )
    assert conf_res["ack"] is True

    doc08 = render_08_current_status(ledger)
    assert "**88/100**" in doc08
    assert "当前待裁决冲突" in doc08
    assert "70/80" in doc08 and "70/82" in doc08

    out_sa = export_review_pack(ledger, tmp_path / "pack_suite_a", scope_pools=["suite-a"], mode="formal")
    assert out_sa["in_scope_conflicts"] == 0
    assert (tmp_path / "pack_suite_a" / "REVIEW_PACK_MANIFEST.json").exists()

    with pytest.raises(ConflictBlockedError):
        export_review_pack(ledger, tmp_path / "pack_sb_formal", scope_pools=["suite-b"], mode="formal")

    out_sb_rev = export_review_pack(
        ledger, tmp_path / "pack_sb_review", scope_pools=["suite-b"], mode="review_with_conflicts"
    )
    assert out_sb_rev["in_scope_conflicts"] == 1
    assert "含待裁决争议" in (tmp_path / "pack_sb_review" / "README.md").read_text(encoding="utf-8")


def test_phase2_hooks_and_ci_merge_check_catch_violations(tmp_path: Path) -> None:
    """Guardrail hooks catch readonly tampering, append-only deletion, .sqlite staging, and abs paths."""
    ledger = init_project(
        tmp_path, project_name="Hook Guardrail Demo", objective_summary="Goal", plan_summary="Plan"
    )
    ci_ok = run_ci_merge_check(ledger)
    assert ci_ok["ok"] is True

    doc05_old = (tmp_path / "05-已完成实验配置及结果路径.md").read_text(encoding="utf-8") + "\nPreserved entry A\n"
    doc05_bad = (tmp_path / "05-已完成实验配置及结果路径.md").read_text(encoding="utf-8") + "\nMutated entry B\n"
    doc08_tampered = (tmp_path / "08-当前研究进度.md").read_text(encoding="utf-8") + "\nManual edit\n"
    doc02_abs = "# 相关文献\n\nSee [local file](file:///D:/private/notes.md)\n"

    report = validate_working_changes(
        ledger,
        staged_paths=[
            ".research-lab/ledger.sqlite",
            "05-已完成实验配置及结果路径.md",
            "08-当前研究进度.md",
            "02-相关文献.md",
        ],
        old_contents={"05-已完成实验配置及结果路径.md": doc05_old},
        new_contents={
            "05-已完成实验配置及结果路径.md": doc05_bad,
            "08-当前研究进度.md": doc08_tampered,
            "02-相关文献.md": doc02_abs,
        },
    )
    assert report["ok"] is False
    rules_hit = {v["rule"] for v in report["violations"]}
    assert rules_hit == {
        "git_main_authority_no_sqlite",
        "append_only",
        "generated_readonly",
        "no_absolute_paths",
    }

    (tmp_path / "02-相关文献.md").write_text(doc02_abs, encoding="utf-8")
    with pytest.raises(LedgerError, match="本机绝对路径"):
        export_review_pack(ledger, tmp_path / "pack_bad_abs", mode="formal")


def test_phase2_gated_payload_validation_blocks_silent_noop(tmp_path: Path) -> None:
    """Mistyped or empty gated payloads fail fast at propose & approve time instead of silently no-oping."""
    ledger = init_project(
        tmp_path,
        project_name="Payload Validation Guard",
        objective_summary="Initial goal",
        plan_summary="Initial plan",
        authority_mode="git_main_authority",
    )

    # 1. activate_dataset_or_protocol: mistyped `dataset_id` or `protocol_id` or empty payload -> ValidationError
    with pytest.raises(ValidationError, match="dataset_ref"):
        ledger.submit_gated_change(
            topic_key="freeze-bad-1",
            event_type="activate_dataset_or_protocol",
            title="Wrong key dataset_id",
            grant_scope="suite-a",
            payload={"dataset_id": "suite-a@v1"},
        )
    with pytest.raises(ValidationError, match="protocol_ref"):
        ledger.submit_gated_change(
            topic_key="freeze-bad-2",
            event_type="activate_dataset_or_protocol",
            title="Partial wrong key protocol_id",
            grant_scope="suite-a",
            payload={"dataset_ref": "suite-a@v1", "protocol_id": "proto-v1"},
        )
    with pytest.raises(ValidationError, match="dataset_ref"):
        ledger.submit_gated_change(
            topic_key="freeze-bad-3",
            event_type="activate_dataset_or_protocol",
            title="Empty payload",
            grant_scope="suite-a",
            payload={},
        )

    # 2. change_active_objective: mistyped `objective` / `plan` or empty payload -> ValidationError
    with pytest.raises(ValidationError, match="objective_summary"):
        ledger.submit_gated_change(
            topic_key="obj-bad-1",
            event_type="change_active_objective",
            title="Wrong key objective",
            grant_scope="global",
            payload={"objective": "New goal"},
        )
    with pytest.raises(ValidationError, match="objective_summary"):
        ledger.submit_gated_change(
            topic_key="obj-bad-2",
            event_type="change_active_objective",
            title="Empty objective payload",
            grant_scope="global",
            payload={"summary": "Only notes"},
        )

    # 3. Valid proposal passes, and edited_payload during approval is ALSO validated
    valid = ledger.submit_gated_change(
        topic_key="freeze-good",
        event_type="activate_dataset_or_protocol",
        title="Valid Freeze",
        grant_scope="suite-a",
        payload={"dataset_ref": "suite-a@v1"},
    )
    with pytest.raises(ValidationError, match="dataset_ref"):
        ledger.approve_proposal(
            proposal_id=valid["proposal_id"],
            expected_content_sha256=valid["content_sha256"],
            approver_id="pi",
            role="human_approver",
            verification_source="local_cli",
            edited_payload={"dataset_id": "suite-a@v2"},
        )
    assert ledger.get_meta_snapshot()["active_dataset"] == ""

    ledger.approve_proposal(
        proposal_id=valid["proposal_id"],
        expected_content_sha256=valid["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_cli",
    )
    assert ledger.get_meta_snapshot()["active_dataset"] == "suite-a@v1"
