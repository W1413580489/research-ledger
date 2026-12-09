"""30-second self-contained demonstration of both `academic-research` and `personal-dev` profiles."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from research_ledger.evidence_store import EvidenceStore
from research_ledger.exporter import export_review_pack
from research_ledger.project import init_project, sync_append_only_projections
from research_ledger.render import render_08_current_status


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run_demo() -> None:
    _configure_utf8_stdio()
    with tempfile.TemporaryDirectory(prefix="research-ledger-demo-") as td:
        base = Path(td)

        # 1. Academic Research Demo
        res_dir = base / "demo-research"
        ledger = init_project(
            res_dir,
            project_name="Demo Benchmark Study",
            objective_summary="Evaluate evidence-grounded verification on clean holdout suites",
            plan_summary="Freeze Suite Alpha -> Run Model-A -> Adjudicate Claims -> Export Review Pack",
            profile_name="academic-research",
            authority_mode="git_main_authority",
        )
        pr = ledger.submit_gated_change(
            topic_key="freeze-alpha",
            event_type="activate_dataset_or_protocol",
            title="Freeze Suite Alpha v1",
            grant_scope="suite-alpha",
            payload={"dataset_ref": "suite-alpha@demo01", "protocol_ref": "proto-v1"},
        )
        ledger.approve_proposal(
            proposal_id=pr["proposal_id"],
            expected_content_sha256=pr["content_sha256"],
            approver_id="demo-pi",
            role="human_approver",
            verification_source="demo_script",
        )

        ev_file = res_dir / "evidence" / "runs" / "summary.json"
        ev_file.write_text('{"recall": "42/50", "fp": "0/50"}', encoding="utf-8")
        EvidenceStore(ledger).register_file(source_path=ev_file, evidence_id="alpha-sum", visibility="public")

        ledger.record_batch(
            batch_id="alpha-run-01",
            plan_id="plan-alpha",
            execution_status="finished",
            verification_status="verified",
            dataset_ref="suite-alpha@demo01",
            protocol_ref="proto-v1",
            manifest_sha256="1234567890abcdef",
        )
        c = ledger.record_claim(
            pool_id="suite-alpha",
            comparison_id="method-x",
            metric_name="recall",
            evidence_version="ev://alpha-sum",
            batch_id="alpha-run-01",
            value_text="42/50 (84.0%)",
            numeric_value=0.84,
        )
        pr2 = ledger.submit_gated_change(
            topic_key="approve-recall",
            event_type="adjudicate_claim_status",
            title="Approve Suite Alpha Recall",
            grant_scope="suite-alpha",
            payload={"claim_id": c["claim_id"], "new_status": "citable"},
        )
        ledger.approve_proposal(
            proposal_id=pr2["proposal_id"],
            expected_content_sha256=pr2["content_sha256"],
            approver_id="demo-pi",
            role="human_approver",
            verification_source="demo_script",
        )
        sync_append_only_projections(ledger)
        pack = export_review_pack(ledger, base / "exported-pack", mode="formal")

        print("=== Academic Research Demo: 08 Current Progress ===")
        print(render_08_current_status(ledger))
        print(f"Exported review pack files: {pack['file_count']} (conflicts: {pack['in_scope_conflicts']})\n")

        # 2. Personal Dev Demo
        dev_dir = base / "demo-personal-dev"
        dev_ledger = init_project(
            dev_dir,
            project_name="Personal Notes Sync CLI",
            objective_summary="Local-first markdown notes sync tool with conflict safety",
            plan_summary="MVP: SQLite index + incremental sync + CLI",
            profile_name="personal-dev",
            authority_mode="git_main_authority",
        )
        print("=== Personal Dev Demo: 06 Current Progress ===")
        print(render_08_current_status(dev_ledger))


if __name__ == "__main__":
    run_demo()
