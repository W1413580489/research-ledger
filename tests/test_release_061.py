"""Release 0.6.1 acceptance tests: outbox downgrade-with-trace, evidence ID normalization,
non-blocking drift detection + citable gate, zero-subprocess env snapshot, and export verify.py / missing-information.md / RO-Crate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from research_ledger import PrerequisiteError, ResearchLedger
from research_ledger.env_snapshot import capture_environment_snapshot
from research_ledger.evidence_store import EvidenceStore
from research_ledger.exporter import export_review_pack
from research_ledger.hashing import find_absolute_paths
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project, reconcile_workspace
from research_ledger.render import render_08_current_status

TOKENS = {
    "tok-agent": "agent",
    "tok-blind": "blind_reviewer",
    "tok-eval": "evaluator",
    "tok-human": "human_approver",
}


def _make_ledger(tmp_path: Path) -> tuple[ResearchLedger, LedgerMCPServer]:
    ledger = init_project(
        tmp_path,
        project_name="Release 0.6.1 Trial",
        objective_summary="Verify 0.6.1 governance and offline enhancements",
        plan_summary="Freeze -> Run -> Reconcile -> Adjudicate -> Export",
        authority_mode="mcp_server_authority",
        lang="zh",
    )
    srv = LedgerMCPServer(ledger, role_tokens=TOKENS, default_role="agent")
    return ledger, srv


def test_061_outbox_downgrades_verified_and_blocks_citable_and_actor_spoofing(tmp_path: Path) -> None:
    ledger, srv = _make_ledger(tmp_path)

    # Agent tries to spoof evaluator + verified batch via outbox -> ACK succeeds (no queue jam), downgraded with trace
    res_b = srv.call_tool(
        "submit_outbox_event",
        {
            "event_type": "batch_recorded",
            "actor": "evaluator",
            "idempotency_key": "outbox-b1",
            "payload": {
                "batch_id": "b-outbox-1",
                "plan_id": "plan-off",
                "execution_status": "finished",
                "verification_status": "verified",
                "manifest_sha256": "faceb00c12345678",
                "summary": {},
            },
        },
        auth_token="tok-agent",
    )
    assert res_b["ack"] is True
    assert res_b.get("downgrade_notices")

    # Agent tries to mint citable claim via outbox -> forced to unapproved + actor='agent'
    res_c = srv.call_tool(
        "submit_outbox_event",
        {
            "event_type": "claim_recorded",
            "actor": "human_approver",
            "idempotency_key": "outbox-c1",
            "payload": {
                "claim_id": "clm-outbox-1",
                "pool_id": "p1",
                "comparison_id": "m1",
                "metric_name": "f1",
                "evidence_version": "ev://fake",
                "batch_id": "b-outbox-1",
                "value_text": "0.99",
                "numeric_value": 0.99,
                "status": "citable",
            },
        },
        auth_token="tok-agent",
    )
    assert res_c["ack"] is True
    assert res_c.get("downgrade_notices")

    # Agent tries to write root_caused failure via outbox -> forced to uninvestigated
    res_f = srv.call_tool(
        "submit_outbox_event",
        {
            "event_type": "failure_recorded",
            "actor": "evaluator",
            "idempotency_key": "outbox-f1",
            "payload": {
                "failure_id": "fail-outbox-1",
                "batch_id": "b-outbox-1",
                "failure_kind": "tech_failure",
                "summary": "OOM",
                "attribution_status": "root_caused",
                "root_cause": "Unverified guess",
            },
        },
        auth_token="tok-agent",
    )
    assert res_f["ack"] is True
    assert res_f.get("downgrade_notices")

    st = ledger.fetch_all_state()
    b = next(x for x in st["batches"] if x["batch_id"] == "b-outbox-1")
    b_sum = json.loads(b["summary_json"])
    assert b["verification_status"] == "pending_verify"
    assert b_sum["client_claimed_verification_status"] == "verified"
    assert b_sum["downgraded_from_outbox"] is True

    c = next(x for x in st["claims"] if x["claim_id"] == "clm-outbox-1")
    assert c["status"] == "unapproved"

    f = next(x for x in st["failures"] if x["failure_id"] == "fail-outbox-1")
    assert f["attribution_status"] == "uninvestigated"

    for ev in st["events"]:
        if ev["event_type"] in ("batch_recorded", "claim_recorded", "failure_recorded"):
            assert ev["actor"] == "agent"


def test_061_evidence_id_normalization_and_nonblocking_drift_with_citable_gate(tmp_path: Path) -> None:
    ledger, _ = _make_ledger(tmp_path)

    # Freeze dataset_v1, proto_v1, and formal plan-main with macro_f1 threshold
    p1 = ledger.submit_gated_change(
        topic_key="freeze-ds",
        event_type="activate_dataset_or_protocol",
        title="Freeze v1",
        grant_scope="pool-v1",
        payload={"dataset_ref": "dataset_v1", "protocol_ref": "proto_v1"},
    )
    ledger.approve_proposal(
        proposal_id=p1["proposal_id"],
        expected_content_sha256=p1["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )
    p2 = ledger.submit_gated_change(
        topic_key="freeze-plan",
        event_type="approve_experiment_plan",
        title="Freeze formal plan",
        grant_scope="pool-v1",
        payload={
            "plan_id": "plan-main",
            "title": "Main Plan",
            "dataset_ref": "dataset_v1",
            "protocol_ref": "proto_v1",
            "is_exploratory": False,
            "thresholds": {"macro_f1": {"min": 0.85}},
        },
    )
    ledger.approve_proposal(
        proposal_id=p2["proposal_id"],
        expected_content_sha256=p2["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )

    # Register real evidence file
    rep = tmp_path / "drift_report.json"
    rep.write_text('{"weighted_f1": 0.91}', encoding="utf-8")
    ev_reg = EvidenceStore(ledger).register_file(source_path=rep, evidence_id="ev-real-01", visibility="public")
    sha12 = ev_reg["sha256"][:12]

    # Record drifted batch -> MUST NOT block, MUST tag drift_flags and mark in 08
    b_res = ledger.record_batch(
        batch_id="batch-drift-1",
        plan_id="plan-main",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="1234567890abcdef",
        dataset_ref="dataset_v1_filtered",
        protocol_ref="proto_v1",
        actor="evaluator",
    )
    assert any("dataset_ref_mismatch" in x for x in b_res.get("drift_flags", []))
    md08 = render_08_current_status(ledger)
    assert "口径偏离" in md08

    # Nonexistent ev:// or bare ev- MUST be blocked via MCP record_claim (and explicit verify_evidence_exists=True)
    with pytest.raises(PrerequisiteError, match="尚未在账本登记"):
        ledger.record_claim(
            pool_id="pool-v1",
            comparison_id="m1",
            metric_name="macro_f1",
            evidence_version="ev://nonexistent-999",
            batch_id="batch-drift-1",
            value_text="0.91",
            numeric_value=0.91,
            verify_evidence_exists=True,
        )
    with pytest.raises(PrerequisiteError, match="尚未在账本登记"):
        ledger.record_claim(
            pool_id="pool-v1",
            comparison_id="m1",
            metric_name="macro_f1",
            evidence_version="ev-fake-999@sha256:000000000000",
            batch_id="batch-drift-1",
            value_text="0.91",
            numeric_value=0.91,
            verify_evidence_exists=True,
        )

    # Bare registered ID (without ev://) + unregistered metric MUST succeed with drift_flags
    c_res = ledger.record_claim(
        claim_id="clm-drift-1",
        pool_id="pool-v1",
        comparison_id="m1",
        metric_name="weighted_f1",
        evidence_version=f"ev-real-01@sha256:{sha12}",
        batch_id="batch-drift-1",
        value_text="0.91",
        numeric_value=0.91,
    )
    assert any("unregistered_metric" in x for x in c_res.get("drift_flags", []))

    # Unrestricted citable MUST be blocked by drift
    with pytest.raises(PrerequisiteError, match="未批准口径漂移"):
        ledger.submit_gated_change(
            topic_key="cite-drift-unrestricted",
            event_type="adjudicate_claim_status",
            title="Try unrestricted citable",
            grant_scope="pool-v1",
            payload={"claim_id": "clm-drift-1", "new_status": "citable"},
        )

    # citable_restricted WITH boundary_note MUST succeed (bare evidence_version normalized cleanly)
    pr_res = ledger.submit_gated_change(
        topic_key="cite-drift-restricted",
        event_type="adjudicate_claim_status",
        title="Approve restricted with drift boundary",
        grant_scope="pool-v1",
        payload={
            "claim_id": "clm-drift-1",
            "new_status": "citable_restricted",
            "boundary_note": "Filtered dataset_v1_filtered; differs from frozen dataset_v1",
        },
    )
    ledger.approve_proposal(
        proposal_id=pr_res["proposal_id"],
        expected_content_sha256=pr_res["content_sha256"],
        approver_id="pi",
        role="human_approver",
        verification_source="local_tui",
    )


def test_061_reconcile_env_snapshot_and_export_deliverables(tmp_path: Path) -> None:
    ledger, _ = _make_ledger(tmp_path)

    # Create a fake lockfile and .venv metadata inside workspace to test zero-subprocess capture
    (tmp_path / "requirements.txt").write_text("numpy==2.1.0\n", encoding="utf-8")
    venv_site = tmp_path / ".venv" / "Lib" / "site-packages" / "numpy-2.1.0.dist-info"
    venv_site.mkdir(parents=True)
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("version = 3.12.7\n", encoding="utf-8")

    snap = capture_environment_snapshot(tmp_path)
    assert snap["python"]["source"] == "venv"
    assert snap["python"]["version"] == "3.12.7"
    assert {"name": "numpy", "version": "2.1.0"} in snap["python"]["packages"]
    assert any(lf["path"] == "requirements.txt" for lf in snap["lockfiles"])
    assert find_absolute_paths(json.dumps(snap)) == []

    # Prepare a local run_manifest for reconcile_workspace
    run_dir = tmp_path / "evidence" / "runs" / "batch-rec-01"
    run_dir.mkdir(parents=True)
    res_file = run_dir / "metrics.json"
    res_file.write_text('{"f1": 0.88}', encoding="utf-8")
    manifest = {
        "batch_id": "batch-rec-01",
        "plan_id": "plan-rec",
        "execution_status": "finished",
        "verification_status": "pending_verify",
        "artifacts": [{"path": "metrics.json", "evidence_id": "ev-rec-metrics", "visibility": "public"}],
    }
    (run_dir / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    rec = reconcile_workspace(ledger)
    assert rec["changed"] is True
    assert "batch-rec-01" in rec["ingested_batches"]
    st = ledger.fetch_all_state()
    b = next(x for x in st["batches"] if x["batch_id"] == "batch-rec-01")
    b_sum = json.loads(b["summary_json"])
    assert b_sum["environment_snapshot"]["env_id"] == snap["env_id"]
    assert b_sum["environment_snapshot"]["package_count"] == 1
    assert (ledger.sys_dir / "environments" / f"{snap['env_id']}.json").is_file()

    # Export review pack and verify verify.py, missing-information.md, and ro-crate-metadata.json
    pack_dir = tmp_path / "review_pack_out"
    exp = export_review_pack(ledger, pack_dir, mode="formal", allowed_visibilities=["public"])
    assert (pack_dir / "verify.py").is_file()
    assert (pack_dir / "missing-information.md").is_file()
    assert (pack_dir / "ro-crate-metadata.json").is_file()
    assert exp["file_count"] >= 3

    missing_text = (pack_dir / "missing-information.md").read_text(encoding="utf-8")
    assert "batch-rec-01" in missing_text
    assert find_absolute_paths(missing_text) == []

    crate = json.loads((pack_dir / "ro-crate-metadata.json").read_text(encoding="utf-8"))
    assert "https://w3id.org/ro/crate/1.1/context" in crate["@context"]
    assert any(node.get("@id") == "verify.py" for node in crate["@graph"])

    # Run verify.py in isolated mode (-I) -> MUST pass
    proc_ok = subprocess.run(
        [sys.executable, "-I", str(pack_dir / "verify.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr + proc_ok.stdout
    assert "Verified" in proc_ok.stdout

    # Tamper a file -> verify.py MUST fail
    (pack_dir / "missing-information.md").write_text("tampered\n", encoding="utf-8")
    proc_bad = subprocess.run(
        [sys.executable, "-I", str(pack_dir / "verify.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad.returncode != 0
    assert "Checksum mismatch" in (proc_bad.stderr + proc_bad.stdout)
