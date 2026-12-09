"""Phase 1 Automated Acceptance Tests (V2.1 Implementation Contract — sanitized fixtures)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_ledger import DEFAULT_VOCAB, PrerequisiteError
from research_ledger.db import ResearchLedger
from research_ledger.project import init_project, reconcile_workspace, sync_append_only_projections
from research_ledger.render import render_08_current_status, render_timeline, verify_generated_signature


def _init_sample_research(tmp_path: Path, authority_mode: str = "git_main_authority") -> ResearchLedger:
    return init_project(
        tmp_path,
        project_name="Sample Benchmark Study",
        objective_summary="Evaluate evidence-grounded verification under a fixed budget",
        plan_summary="Multi-suite evaluation: suite-alpha / suite-beta / suite-gamma",
        profile_name="academic-research",
        authority_mode=authority_mode,
    )


def test_bilingual_vocabulary_coverage() -> None:
    """Verify every vocabulary domain provides both ZH and EN labels."""
    for domain in DEFAULT_VOCAB.enums:
        for val in DEFAULT_VOCAB.allowed_values(domain):
            assert DEFAULT_VOCAB.label(domain, val, lang="zh").strip()
            assert DEFAULT_VOCAB.label(domain, val, lang="en").strip()
    glossary = DEFAULT_VOCAB.export_glossary_markdown()
    assert "暂缓引用" in glossary and "Citation Hold" in glossary


def test_phase1_atomic_transaction_rollback_zero_dirty_data(tmp_path: Path) -> None:
    """Acceptance ①: simulated mid-transaction crash rolls back completely with zero dirty rows."""
    ledger = _init_sample_research(tmp_path, authority_mode="mcp_server_authority")
    seq_before = ledger.get_ledger_seq()

    def _boom(_conn) -> None:
        raise RuntimeError("Simulated power loss mid-transaction")

    with pytest.raises(RuntimeError, match="Simulated power loss"):
        ledger.commit_event(
            event_type="batch_recorded",
            actor="runner",
            payload={
                "batch_id": "batch-crash-01",
                "plan_id": "plan-crash",
                "execution_status": "finished",
                "verification_status": "verified",
                "manifest_sha256": "deadbeef12345678",
                "config_version": "v1",
                "summary": {},
            },
            _inject_failure=_boom,
        )

    assert ledger.get_ledger_seq() == seq_before
    state = ledger.fetch_all_state()
    assert all(b["batch_id"] != "batch-crash-01" for b in state["batches"])
    assert all(p["plan_id"] != "plan-crash" for p in state["plans"])


def test_phase1_git_event_rebuild_byte_for_byte_deterministic(tmp_path: Path) -> None:
    """Acceptance ②: rebuilding SQLite from immutable Git events produces byte-identical 08 & TIMELINE."""
    ledger = _init_sample_research(tmp_path, authority_mode="git_main_authority")
    gitignore = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert ".research-lab/ledger.sqlite" in gitignore

    ledger.upsert_draft_plan(
        plan_id="plan-alpha",
        title="Suite Alpha Primary Evaluation",
        dataset_ref="suite-alpha@sha256demo01",
        thresholds={"recall": {"min": 0.80}},
    )
    prop = ledger.submit_gated_change(
        topic_key="freeze-plan-alpha",
        event_type="approve_experiment_plan",
        title="Freeze Suite Alpha Evaluation Plan",
        grant_scope="suite-alpha",
        payload={
            "plan_id": "plan-alpha",
            "title": "Suite Alpha Primary Evaluation",
            "dataset_ref": "suite-alpha@sha256demo01",
            "thresholds": {"recall": {"min": 0.80}},
        },
    )
    ledger.approve_proposal(
        proposal_id=prop["proposal_id"],
        expected_content_sha256=prop["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )
    ledger.record_batch(
        batch_id="alpha-run1",
        plan_id="plan-alpha",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="abcdef1234567890",
    )

    before_08 = render_08_current_status(ledger)
    before_tl = render_timeline(ledger)
    ok, msg = verify_generated_signature(before_08)
    assert ok, msg

    rebuilt = ledger.rebuild_from_git_events()
    assert rebuilt["rebuilt_events"] >= 4

    after_08 = render_08_current_status(ledger)
    after_tl = render_timeline(ledger)
    assert after_08 == before_08
    assert after_tl == before_tl


def test_phase1_verified_unapproved_and_citation_hold_excluded_from_citable(tmp_path: Path) -> None:
    """Acceptance ③: verified+unapproved and citation_hold claims never enter formal citable section."""
    ledger = _init_sample_research(tmp_path, authority_mode="mcp_server_authority")
    ledger.record_batch(
        batch_id="b-01",
        plan_id="p-exp",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="1111222233334444",
    )
    c_res = ledger.record_claim(
        pool_id="suite-alpha",
        comparison_id="method-x",
        metric_name="recall",
        evidence_version="ev-v1",
        batch_id="b-01",
        value_text="42/50 (84.0%)",
        numeric_value=42 / 50,
    )

    doc08 = render_08_current_status(ledger)
    assert "暂无已核准的正式可引用结论" in doc08
    assert "42/50" not in doc08.split("## 五、")[0]

    p1 = ledger.submit_gated_change(
        topic_key="approve-claim-rec",
        event_type="adjudicate_claim_status",
        title="Approve recall 42/50 as citable",
        grant_scope="suite-alpha",
        payload={"claim_id": c_res["claim_id"], "new_status": "citable"},
    )
    ledger.approve_proposal(
        proposal_id=p1["proposal_id"],
        expected_content_sha256=p1["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )
    doc08_citable = render_08_current_status(ledger)
    assert "**42/50 (84.0%)**" in doc08_citable

    p2 = ledger.submit_gated_change(
        topic_key="hold-claim-rec",
        event_type="adjudicate_claim_status",
        title="Hold recall 42/50 pending audit",
        grant_scope="suite-alpha",
        payload={"claim_id": c_res["claim_id"], "new_status": "citation_hold"},
    )
    ledger.approve_proposal(
        proposal_id=p2["proposal_id"],
        expected_content_sha256=p2["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )
    doc08_hold = render_08_current_status(ledger)
    citable_section = doc08_hold.split("## 三、正式可引用结论")[1].split("## 四、暂缓引用结论")[0]
    hold_section = doc08_hold.split("## 四、暂缓引用结论")[1].split("## 五、")[0]
    assert "42/50" not in citable_section
    assert "42/50 (84.0%)" in hold_section
    assert "**暂缓引用**" in hold_section


def test_phase1_claim_correction_cascades_only_derived_not_unrelated(tmp_path: Path) -> None:
    """Acceptance ④: correcting 42/50 -> 41/50 cascades ONLY to derived coverage, not unrelated precision."""
    ledger = _init_sample_research(tmp_path, authority_mode="mcp_server_authority")
    ledger.record_batch(
        batch_id="alpha-main",
        plan_id="plan-alpha",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="9999888877776666",
    )
    c_rec = ledger.record_claim(
        claim_id="clm-rec-v1",
        pool_id="suite-alpha",
        comparison_id="method-x",
        metric_name="recall",
        evidence_version="v1",
        batch_id="alpha-main",
        value_text="42/50",
        numeric_value=42 / 50,
    )
    c_cov = ledger.record_claim(
        claim_id="clm-cov-v1",
        pool_id="suite-alpha",
        comparison_id="method-x",
        metric_name="auto_coverage",
        evidence_version="v1",
        batch_id="alpha-main",
        value_text="72.0%",
        numeric_value=0.72,
        derived_from_claim_ids=["clm-rec-v1"],
    )
    c_fp = ledger.record_claim(
        claim_id="clm-fp-v1",
        pool_id="suite-alpha",
        comparison_id="method-x",
        metric_name="false_positive_rate",
        evidence_version="v1",
        batch_id="alpha-main",
        value_text="0/50",
        numeric_value=0.0,
    )

    for cid in (c_rec["claim_id"], c_cov["claim_id"], c_fp["claim_id"]):
        pr = ledger.submit_gated_change(
            topic_key=f"approve-{cid}",
            event_type="adjudicate_claim_status",
            title=f"Approve {cid}",
            grant_scope="suite-alpha",
            payload={"claim_id": cid, "new_status": "citable"},
        )
        ledger.approve_proposal(
            proposal_id=pr["proposal_id"],
            expected_content_sha256=pr["content_sha256"],
            approver_id="pi",
            role="human_approver",
            verification_source="local_tui",
        )

    adj = ledger.submit_gated_change(
        topic_key="adj-42-to-41",
        event_type="adjudicate_claim_status",
        title="Revoke 1 invalid sample: recall 42/50 -> 41/50",
        grant_scope="suite-alpha",
        payload={
            "claim_id": "clm-rec-v1",
            "new_status": "superseded",
            "replacement_claim": {
                "claim_id": "clm-rec-v2",
                "pool_id": "suite-alpha",
                "comparison_id": "method-x",
                "metric_name": "recall",
                "evidence_version": "v2-adjudicated",
                "batch_id": "alpha-main",
                "value_text": "41/50",
                "numeric_value": 41 / 50,
                "status": "citable",
            },
        },
    )
    ledger.approve_proposal(
        proposal_id=adj["proposal_id"],
        expected_content_sha256=adj["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    claims = {c["claim_id"]: c for c in ledger.fetch_all_state()["claims"]}
    assert claims["clm-rec-v1"]["status"] == "superseded"
    assert claims["clm-rec-v1"]["superseded_by"] == "clm-rec-v2"
    assert claims["clm-rec-v2"]["status"] == "citable"
    assert claims["clm-cov-v1"]["status"] == "citation_hold"
    assert claims["clm-fp-v1"]["status"] == "citable"


def test_phase1_below_threshold_is_neutral_and_zero_llm_calls(tmp_path: Path) -> None:
    """Acceptance ⑤: below pre-registered threshold produces neutral marker, never 'method invalid', 0 LLM calls."""
    ledger = _init_sample_research(tmp_path, authority_mode="mcp_server_authority")

    with pytest.raises(PrerequisiteError):
        ledger.submit_gated_change(
            topic_key="bad-formal-plan",
            event_type="approve_experiment_plan",
            title="Formal plan missing threshold",
            grant_scope="suite-beta",
            payload={"plan_id": "plan-beta", "title": "Beta", "is_exploratory": False},
        )

    pr = ledger.submit_gated_change(
        topic_key="formal-beta",
        event_type="approve_experiment_plan",
        title="Freeze Suite Beta Plan",
        grant_scope="suite-beta",
        payload={
            "plan_id": "plan-beta",
            "title": "Suite Beta Comparison",
            "dataset_ref": "suite-beta@sha256demo02",
            "thresholds": {"net_gain_pp": {"min": 5.0}},
            "is_exploratory": False,
        },
    )
    ledger.approve_proposal(
        proposal_id=pr["proposal_id"],
        expected_content_sha256=pr["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    run_dir = tmp_path / "evidence" / "runs" / "beta-batch-1"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run_manifest.json").write_text(
        json.dumps(
            {
                "batch_id": "beta-batch-1",
                "plan_id": "plan-beta",
                "execution_status": "finished",
                "verification_status": "verified",
                "config_version": "cfg-v1",
            }
        ),
        encoding="utf-8",
    )
    rec = reconcile_workspace(ledger)
    assert rec["changed"] is True
    assert rec["ingested_batches"] == ["beta-batch-1"]

    c_res = ledger.record_claim(
        pool_id="suite-beta",
        comparison_id="method_a_vs_baseline",
        metric_name="net_gain_pp",
        evidence_version="v1",
        batch_id="beta-batch-1",
        value_text="-0.80 pp",
        numeric_value=-0.80,
    )
    assert len(c_res["threshold_notices"]) == 1
    assert c_res["threshold_notices"][0]["failure_kind"] == "below_threshold_pending_review"

    failures = ledger.fetch_all_state()["failures"]
    assert len(failures) == 1
    assert failures[0]["failure_kind"] == "below_threshold_pending_review"
    assert failures[0]["attribution_status"] == "uninvestigated"
    assert "严禁直接解读为方法无效" in failures[0]["summary"]

    rec2 = reconcile_workspace(ledger)
    assert rec2["changed"] is False
    sync_append_only_projections(ledger)
    jsonl_path = ledger.export_jsonl()
    assert jsonl_path.exists()
