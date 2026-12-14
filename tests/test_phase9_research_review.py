"""Phase 9 Automated Acceptance Tests: Independent Read-Only Research Review Extension (Section 10)."""

from __future__ import annotations

import http.cookiejar
import json
import re
import shutil
import sqlite3
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from research_ledger import FieldNotesStore, PermissionDeniedError, ValidationError
from research_ledger.adapters import build_antigravity_review_plugin_bundle, generate_client_config
from research_ledger.cli import main as cli_main
from research_ledger.evidence_store import EvidenceStore
from research_ledger.local_service import LocalUIService
from research_ledger.mcp_server import (
    MCP_APP_MIME_TYPE,
    MCP_NOTES_APP_URI,
    MCP_REVIEW_WORKBENCH_URI,
    LedgerMCPServer,
)
from research_ledger.project import init_project, sync_append_only_projections
from research_ledger.review import (
    build_experiments_view,
    build_roadmap_view,
    build_timeline_replay_view,
    read_traceable_source,
    render_research_review_html,
)


def _approve_proposal(ledger: Any, prop: dict[str, Any], approver: str = "pi-human") -> dict[str, Any]:
    res = ledger.approve_proposal(
        proposal_id=prop["proposal_id"],
        expected_content_sha256=prop["content_sha256"],
        approver_id=approver,
        role="human_approver",
        verification_source="local_cli",
    )
    sync_append_only_projections(ledger)
    return res


def _build_long_running_project(root: Path) -> dict[str, Any]:
    """Create a realistic multi-stage research project covering branches, pivots, conflicts, downgrades, and unlinked runs."""
    ledger = init_project(
        root,
        project_name="Longitudinal Benchmark Study",
        objective_summary="Evaluate retrieval-grounded reasoning under strict holdout isolation",
        plan_summary="Stage 1 Baseline -> Stage 2 Sparse Routing -> Stage 3 Hybrid Verification",
        authority_mode="git_main_authority",
        lang="zh",
    )

    # 1. Freeze dataset v1 & protocol v1
    p_ds1 = ledger.submit_gated_change(
        topic_key="freeze-ds-v1",
        event_type="activate_dataset_or_protocol",
        title="Freeze Benchmark v1 & Protocol v1",
        grant_scope="benchmark-v1",
        payload={
            "dataset_ref": "bench-v1@a1b2",
            "protocol_ref": "proto-v1",
            "summary": "Initial clean split frozen before formal runs",
        },
    )
    _approve_proposal(ledger, p_ds1)

    # 2. Formal Plan A (later superseded by Plan B)
    p_plan_a = ledger.submit_gated_change(
        topic_key="plan-a",
        event_type="approve_experiment_plan",
        title="Plan A: Dense Retrieval Baseline",
        grant_scope="plan-a",
        payload={
            "plan_id": "plan-a",
            "title": "Plan A: Dense Retrieval Baseline",
            "dataset_ref": "bench-v1@a1b2",
            "protocol_ref": "proto-v1",
            "thresholds": {"f1": {"min": 0.75}},
            "summary": "Establish verified dense retrieval baseline",
        },
    )
    _approve_proposal(ledger, p_plan_a)

    # Register public, holdout_isolated, and blind_restricted evidence
    ev_store = EvidenceStore(ledger)
    pub_file = root / "evidence" / "runs" / "batch_a1_metrics.json"
    pub_file.write_text('{"f1": 0.82, "notes": "batch-a1 raw output"}', encoding="utf-8")
    ev_store.register_file(
        source_path=pub_file,
        evidence_id="ev-a1-pub",
        visibility="public",
        summary={"batch_id": "batch-a1"},
    )
    holdout_file = root / "evidence" / "audits" / "holdout_audit.txt"
    holdout_file.write_text("HOLDOUT_SECRET_AUDIT_CONTENT", encoding="utf-8")
    ev_store.register_file(
        source_path=holdout_file,
        evidence_id="ev-holdout-1",
        visibility="holdout_isolated",
        summary={"batch_id": "batch-a1"},
    )
    blind_file = root / "evidence" / "audits" / "blind_notes.txt"
    blind_file.write_text("BLIND_RESTRICTED_AUDIT_CONTENT", encoding="utf-8")
    ev_store.register_file(
        source_path=blind_file,
        evidence_id="ev-blind-1",
        visibility="blind_restricted",
        summary={"batch_id": "batch-a1"},
    )

    # Batch A1 + Claim C1 -> approved as citable at seq_before_downgrade!
    ledger.record_batch(
        batch_id="batch-a1",
        plan_id="plan-a",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-dense-v1",
        dataset_ref="bench-v1@a1b2",
        protocol_ref="proto-v1",
        manifest_sha256="aaaa1111bbbb2222",
        summary={"model": "dense-7b", "lr": 1e-4, "evidence_uris": ["ev://ev-a1-pub"]},
    )
    c1 = ledger.record_claim(
        claim_id="clm-a1-f1",
        pool_id="suite-main",
        comparison_id="dense-vs-zero",
        metric_name="f1",
        evidence_version="ev://ev-a1-pub",
        batch_id="batch-a1",
        value_text="82.0%",
        numeric_value=0.82,
    )
    p_c1_ok = ledger.submit_gated_change(
        topic_key="adjudicate-c1-ok",
        event_type="adjudicate_claim_status",
        title="Approve Batch A1 F1 as Citable",
        grant_scope="suite-main",
        payload={
            "claim_id": c1["claim_id"],
            "new_status": "citable",
            "summary": "All verification checks passed on initial audit",
        },
    )
    res_c1_ok = _approve_proposal(ledger, p_c1_ok)
    seq_before_downgrade = int(res_c1_ok["ledger_seq"])

    # 3. Exploratory Plan C (approved then abandoned)
    p_plan_c = ledger.submit_gated_change(
        topic_key="plan-c",
        event_type="approve_experiment_plan",
        title="Plan C: Pure Lexical Route",
        grant_scope="plan-c",
        payload={
            "plan_id": "plan-c",
            "title": "Plan C: Pure Lexical Route",
            "is_exploratory": True,
            "derived_from": "plan-a",
            "summary": "Test fast BM25-only alternative",
        },
    )
    _approve_proposal(ledger, p_plan_c)
    ledger.abandon_plan(plan_id="plan-c", reason="Recall collapsed on multi-hop queries")

    # 4. Unlinked exploratory ad-hoc batch (no derived_from, no formal approval -> MUST stay Unlinked!)
    ledger.record_batch(
        batch_id="batch-adhoc-1",
        plan_id="plan-unlinked-probe",
        execution_status="finished",
        verification_status="pending_verify",
        config_version="cfg-probe",
        manifest_sha256="dddd4444eeee5555",
        summary={"model": "probe-small"},
    )

    # 5. Later: Objective shift + Dataset v2 + Plan B superseding Plan A + Downgrade of C1!
    p_obj2 = ledger.submit_gated_change(
        topic_key="shift-objective-v2",
        event_type="change_active_objective",
        title="Pivot to Hybrid Verification Architecture",
        grant_scope="project",
        payload={
            "objective_summary": "Evaluate hybrid sparse+dense verification under updated clean split v2",
            "plan_summary": "Replace dense-only baseline with hybrid verifier",
            "summary": "Dense baseline leaked surface overlap; pivot to hybrid verification",
        },
    )
    _approve_proposal(ledger, p_obj2)

    p_ds2 = ledger.submit_gated_change(
        topic_key="freeze-ds-v2",
        event_type="activate_dataset_or_protocol",
        title="Freeze Benchmark v2",
        grant_scope="benchmark-v2",
        payload={"dataset_ref": "bench-v2@c3d4", "protocol_ref": "proto-v2"},
    )
    _approve_proposal(ledger, p_ds2)

    p_plan_b = ledger.submit_gated_change(
        topic_key="plan-b",
        event_type="approve_experiment_plan",
        title="Plan B: Hybrid Verifier",
        grant_scope="plan-b",
        payload={
            "plan_id": "plan-b",
            "title": "Plan B: Hybrid Verifier",
            "dataset_ref": "bench-v2@c3d4",
            "protocol_ref": "proto-v2",
            "thresholds": {"f1": {"min": 0.80}},
            "supersedes_plan_id": "plan-a",
            "summary": "Supersede Plan A on cleaned split v2",
        },
    )
    _approve_proposal(ledger, p_plan_b)

    # Downgrade C1 AFTER seq_before_downgrade!
    p_c1_down = ledger.submit_gated_change(
        topic_key="downgrade-c1",
        event_type="adjudicate_claim_status",
        title="Downgrade Batch A1 F1 to Citation Hold",
        grant_scope="suite-main",
        payload={
            "claim_id": c1["claim_id"],
            "new_status": "citation_hold",
            "boundary_note": "Held due to split v1 surface overlap",
            "record_validity_failure": True,
            "summary": "Post-hoc audit found overlap in bench-v1; hold citation",
            "root_cause": "bench-v1 duplicate passages",
        },
    )
    res_c1_down = _approve_proposal(ledger, p_c1_down)
    seq_after_downgrade = int(res_c1_down["ledger_seq"])

    # Batch B1 (finished, verified, citable on bench-v2)
    pub_b1 = root / "evidence" / "runs" / "batch_b1_metrics.json"
    pub_b1.write_text('{"f1": 0.86, "notes": "batch-b1 clean output"}', encoding="utf-8")
    ev_store.register_file(
        source_path=pub_b1,
        evidence_id="ev-b1-pub",
        visibility="public",
        summary={"batch_id": "batch-b1"},
    )
    ledger.record_batch(
        batch_id="batch-b1",
        plan_id="plan-b",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-hybrid-v2",
        dataset_ref="bench-v2@c3d4",
        protocol_ref="proto-v2",
        manifest_sha256="ffff666677778888",
        summary={"model": "hybrid-14b", "lr": 5e-5, "evidence_uris": ["ev://ev-b1-pub"]},
    )
    c2 = ledger.record_claim(
        claim_id="clm-b1-f1",
        pool_id="suite-main",
        comparison_id="dense-vs-zero",
        metric_name="f1",
        evidence_version="ev://ev-b1-pub",
        batch_id="batch-b1",
        value_text="86.0%",
        numeric_value=0.86,
    )
    p_c2_ok = ledger.submit_gated_change(
        topic_key="adjudicate-c2-ok",
        event_type="adjudicate_claim_status",
        title="Approve Batch B1 F1 as Citable",
        grant_scope="suite-main",
        payload={"claim_id": c2["claim_id"], "new_status": "citable", "summary": "Clean split v2 verified"},
    )
    _approve_proposal(ledger, p_c2_ok)

    # Edit working-writable 02 doc AFTER historical events to prove historical replay never substitutes it
    doc02 = ledger.profile.doc_by_id("02")
    assert doc02 is not None
    (root / doc02.filename).write_text("# 02 Related Literature\n\nLATER_DOC02_EDIT_SHOULD_NOT_APPEAR_AS_HISTORICAL\n", encoding="utf-8")

    sync_append_only_projections(ledger)
    return {
        "ledger": ledger,
        "seq_before_downgrade": seq_before_downgrade,
        "seq_after_downgrade": seq_after_downgrade,
    }


def test_module_independence_and_zero_notes_or_write_access(tmp_path: Path) -> None:
    """Section 10: Core, Field Notes, and Research Review work independently; Review never reads notes/ or writes."""
    info = _build_long_running_project(tmp_path)
    ledger = info["ledger"]

    # Add a secret Field Note on disk to prove Research Review NEVER reads notes/
    notes_store = FieldNotesStore(tmp_path, ledger=ledger)
    notes_store.capture_note(excerpt_verbatim="SECRET_FIELD_NOTE_MUST_NEVER_APPEAR_IN_REVIEW")

    seq_before = ledger.get_ledger_seq()

    # 1. Core only: neither Field Notes nor Research Review enabled
    core_srv = LedgerMCPServer(ledger, mode="core")
    core_tools = {t["name"] for t in core_srv.tool_definitions()}
    assert not any(t.startswith("note_") or t.startswith("review_") for t in core_tools)

    # 2. Core + Research Review ONLY (without Field Notes!)
    core_rev = LedgerMCPServer(ledger, mode="core", with_review=True)
    assert core_rev.notes is None
    cr_tools = {t["name"] for t in core_rev.tool_definitions()}
    assert "review_open" in cr_tools and not any(t.startswith("note_") for t in cr_tools)

    # 3. Standalone read-only review-only server
    rev_only = LedgerMCPServer(ledger, mode="review-only", default_role="human_approver")
    assert rev_only.notes is None
    ro_tools = {t["name"] for t in rev_only.tool_definitions()}
    assert ro_tools == {"review_open", "review_roadmap", "review_experiments", "review_timeline", "review_source"}
    res_list = rev_only.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})["result"]["resources"]
    assert [r["uri"] for r in res_list] == [MCP_REVIEW_WORKBENCH_URI]
    assert res_list[0]["mimeType"] == MCP_APP_MIME_TYPE

    # review-only blocks notes & write/approval tools
    for blocked in ("note_pull", "approve_proposal", "propose_gated_change", "record_batch"):
        with pytest.raises((ValidationError, PermissionDeniedError)):
            rev_only.call_tool(blocked, {})

    # 4. Core + Both extensions
    both_srv = LedgerMCPServer(ledger, mode="full", with_review=True)
    both_uris = {
        r["uri"]
        for r in both_srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})["result"]["resources"]
    }
    assert MCP_NOTES_APP_URI in both_uris and MCP_REVIEW_WORKBENCH_URI in both_uris

    # Run all 3 review views -> ZERO Field Notes text leaked, ZERO SQLite writes!
    rm = rev_only.call_tool("review_roadmap", {})
    ex = rev_only.call_tool("review_experiments", {"compare_batch_ids": ["batch-a1", "batch-b1"]})
    tl = rev_only.call_tool("review_timeline", {"at_seq": info["seq_before_downgrade"]})
    combined = json.dumps({"rm": rm, "ex": ex, "tl": tl}, ensure_ascii=False)
    assert "SECRET_FIELD_NOTE_MUST_NEVER_APPEAR_IN_REVIEW" not in combined
    assert ledger.get_ledger_seq() == seq_before

    # Client config & Antigravity plugin bundle match packaged plugin and obey strict schema
    cfg_rev = generate_client_config("codex", project_root="./study", mode="review-only", lang="en")
    assert '"--mode", "review-only"' in cfg_rev["content"]
    assert "disabled_tools" not in cfg_rev["content"]

    built_plugin = build_antigravity_review_plugin_bundle(tmp_path / "ag-review", project_root=".", lang="zh")
    packaged = Path(__file__).resolve().parents[1] / "plugins/antigravity/research-ledger-review"
    assert (built_plugin / "skills/research-review/SKILL.md").read_text("utf-8") == (
        packaged / "skills/research-review/SKILL.md"
    ).read_text("utf-8")
    manifest = json.loads((built_plugin / "plugin.json").read_text("utf-8"))
    assert manifest["name"] == "research-ledger-review"


def test_review_view1_roadmap_branches_unlinked_and_traceability(tmp_path: Path) -> None:
    """Section 10 View 1: roadmap branches, current mainline == 08, unlinked preserved, authorized traceability."""
    info = _build_long_running_project(tmp_path)
    ledger = info["ledger"]

    rm = build_roadmap_view(ledger, role="human_approver", lang="zh")
    meta = ledger.get_meta_snapshot()
    assert rm["mainline"]["active_objective"] == meta["active_objective"]
    assert rm["mainline"]["active_dataset"] == "bench-v2@c3d4"
    assert rm["mainline"]["active_protocol"] == "proto-v2"

    # Linked plan branches include plan-a (superseded), plan-b (closed), plan-c (abandoned)
    linked_ids = {n["id"] for n in rm["nodes"]}
    assert "plan:plan-a" in linked_ids
    assert "plan:plan-b" in linked_ids
    assert "plan:plan-c" in linked_ids
    assert "plan:plan-unlinked-probe" not in linked_ids

    # Explicit supersedes edge from plan-a -> plan-b; plan-c derived from plan-a
    edge_pairs = {(e["from"], e["to"], e["relation"]) for e in rm["edges"]}
    assert ("plan:plan-a", "plan:plan-b", "supersedes") in edge_pairs
    assert ("plan:plan-a", "plan:plan-c", "derived_from") in edge_pairs

    # Unlinked exploratory plan stays in `unlinked`, with zero fabricated causal edges!
    unlinked_plan_ids = {p["plan_id"] for p in rm["unlinked"]["plans"]}
    assert "plan-unlinked-probe" in unlinked_plan_ids
    assert not any(e["to"] == "plan:plan-unlinked-probe" for e in rm["edges"])

    # Traceable source reading works for authorized docs & evidence, blocks hidden evidence & traversal
    doc07 = read_traceable_source(ledger, role="agent", doc_id="07")
    assert doc07["exists"] is True and "Plan B: Hybrid Verifier" in doc07["content"]

    ev_pub = read_traceable_source(ledger, role="agent", evidence_ref="ev://ev-a1-pub")
    assert "batch-a1 raw output" in ev_pub["content"]

    with pytest.raises(PermissionDeniedError):
        read_traceable_source(ledger, role="agent", evidence_ref="ev://ev-holdout-1")
    with pytest.raises(PermissionDeniedError):
        read_traceable_source(ledger, role="agent", evidence_ref="ev://ev-blind-1")
    with pytest.raises((ValidationError, Exception)):
        read_traceable_source(ledger, role="human_approver", doc_id="../notes/buckets.json")


def test_review_view2_experiments_comparison_separates_statuses_and_blocks_ranking(tmp_path: Path) -> None:
    """Section 10 View 2: finished-but-citation_hold vs citable, condition diffs & missing fields, zero ranking."""
    info = _build_long_running_project(tmp_path)
    ledger = info["ledger"]

    # Compare batch-a1 (finished + verified, but claim is citation_hold on bench-v1) vs batch-b1 (citable on bench-v2)
    ex = build_experiments_view(
        ledger,
        role="agent",
        lang="zh",
        compare_batch_ids=["batch-a1", "batch-b1"],
    )
    runs_by_id = {r["batch_id"]: r for r in ex["runs"]}
    assert runs_by_id["batch-a1"]["execution_status"] == "finished"
    assert runs_by_id["batch-a1"]["verification_status"] == "verified"
    assert runs_by_id["batch-a1"]["citation_summary_code"] == "citation_hold"
    assert runs_by_id["batch-b1"]["citation_summary_code"] == "citable"

    # Role visibility: `agent` only sees public evidence (NOT holdout_isolated or blind_restricted!)
    a1_ev_ids = {e["evidence_id"] for e in runs_by_id["batch-a1"]["evidence"]}
    assert "ev-a1-pub" in a1_ev_ids
    assert "ev-holdout-1" not in a1_ev_ids and "ev-blind-1" not in a1_ev_ids

    # Comparison detects condition differences and forbids ranking!
    comp = ex["comparison"]
    assert comp is not None
    assert comp["comparable"] is False
    assert comp["ranking_allowed"] is False
    diff_keys = {d["key"] for d in comp["condition_diffs"]}
    assert {"dataset_ref", "protocol_ref", "config_version", "model_params_text"}.issubset(diff_keys)
    assert any(mr["evidence_version_differs"] for mr in comp["metric_rows"])

    # Filter by claim_status=citation_hold returns only batch-a1
    ex_hold = build_experiments_view(ledger, role="human_approver", claim_status="citation_hold")
    assert [r["batch_id"] for r in ex_hold["runs"]] == ["batch-a1"]

    # Verify baseline switching, percentage-point delta for comparable runs, and '不计算' for non-comparable runs
    ex_same = build_experiments_view(
        ledger,
        role="human_approver",
        lang="zh",
        compare_batch_ids=["batch-a1", "batch-b1"],
        baseline_batch_id="batch-b1",
    )
    assert ex_same["comparison"]["baseline_batch_id"] == "batch-b1"
    assert ex_same["comparison"]["batch_ids"][0] == "batch-b1"
    assert ex_same["comparison"]["column_comparability"]["batch-a1"]["comparable_to_baseline"] is False
    assert ex_same["comparison"]["metric_rows"][0]["deltas"]["batch-a1"]["text"] == "不计算"
    assert len(ex_same["comparison"]["page_notices"]) >= 1

    # Missing fields flagged on unlinked ad-hoc batch & marked '未记录' (never 0)
    assert "dataset_ref" in runs_by_id["batch-adhoc-1"]["missing_fields"]
    assert "protocol_ref" in runs_by_id["batch-adhoc-1"]["missing_fields"]
    assert runs_by_id["batch-adhoc-1"]["is_unlinked_route"] is True
    ex_miss = build_experiments_view(
        ledger, role="human_approver", lang="zh", compare_batch_ids=["batch-b1", "batch-adhoc-1"]
    )
    ds_row = next(r for r in ex_miss["comparison"]["condition_rows"] if r["key"] == "dataset_ref")
    assert ds_row["values"]["batch-adhoc-1"] == "未记录"
    assert any("信息不足" in r for r in ex_miss["comparison"]["column_comparability"]["batch-adhoc-1"]["reasons"])


def test_review_view3_timeline_replay_no_future_leakage_and_unreconstructible(tmp_path: Path) -> None:
    """Section 10 View 3: pre-downgrade seq shows earlier citable status; later downgrade isolated; 02 marked unreconstructible."""
    info = _build_long_running_project(tmp_path)
    ledger = info["ledger"]

    # 1. Replay BEFORE downgrade: C1 MUST still be `citable` with ZERO future leakage!
    tl_before = build_timeline_replay_view(
        ledger, role="human_approver", lang="zh", at_seq=info["seq_before_downgrade"]
    )
    assert tl_before["is_historical_replay"] is True
    claims_before = {c["claim_id"]: c for c in tl_before["state_at_seq"]["claims"]}
    assert claims_before["clm-a1-f1"]["status"] == "citable"
    assert "clm-b1-f1" not in claims_before
    assert tl_before["state_at_seq"]["meta"]["active_dataset"] == "bench-v1@a1b2"

    # Later downgrade MUST appear in `later_changes`, NOT in `state_at_seq`!
    later_kinds = {(ch["change_kind"], ch["target_id"]) for ch in tl_before["later_changes"]}
    assert ("claim_downgrade", "clm-a1-f1") in later_kinds
    assert ("plan_superseded", "plan-a") in later_kinds

    # Working-writable doc 02 is explicitly marked `cannot_reconstruct` and current text is NOT substituted!
    unrec_docs = {u["doc_id"]: u for u in tl_before["unreconstructible_items"]}
    assert "02" in unrec_docs and unrec_docs["02"]["status"] == "cannot_reconstruct"
    assert "LATER_DOC02_EDIT_SHOULD_NOT_APPEAR_AS_HISTORICAL" not in json.dumps(tl_before, ensure_ascii=False)

    # 2. Replay AFTER downgrade: C1 now shows `citation_hold` in `state_at_seq`
    tl_after = build_timeline_replay_view(
        ledger, role="human_approver", lang="zh", at_seq=info["seq_after_downgrade"]
    )
    claims_after = {c["claim_id"]: c for c in tl_after["state_at_seq"]["claims"]}
    assert claims_after["clm-a1-f1"]["status"] == "citation_hold"


def test_review_local_service_html_hygiene_and_js_smoke(tmp_path: Path) -> None:
    """Section 10: B+C local browser service for Research Review (read-only, single-file window UI, Node.js smoke)."""
    info = _build_long_running_project(tmp_path)
    ledger = info["ledger"]
    FieldNotesStore(tmp_path, ledger=ledger).capture_note(excerpt_verbatim="NOTES_STAY_ISOLATED")

    # Verify HTML hygiene for both zh and en, zero external CDN, zero <form>, zero localStorage, zero write controls
    for lang in ("zh", "en"):
        html = render_research_review_html(lang=lang, transport="mcp_app")
        assert "<form" not in html.lower()
        assert "window.prompt" not in html and "window.confirm" not in html
        assert "localStorage" not in html
        assert 'src="http' not in html and 'href="http' not in html and 'fetch("http' not in html
        assert "approve_proposal" not in html and "note_capture" not in html
        assert "computeGitGraphLayout" in html
        assert "diffOnlyToggle" in html
        assert "tl-split-panel" in html
        assert "buildTimeAxisColumns" in html
        assert "groupConsecutiveMonths" in html

    # Verify live LocalUIService(app="review") blocks mutations and serves all 3 views cleanly
    svc = LocalUIService(
        tmp_path,
        app="review",
        lang="zh",
        idle_timeout_sec=60,
        runtime_dir=tmp_path / "rt",
        write_registry=False,
    )
    assert svc.notes is None
    svc.start_background_thread()
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        with opener.open(svc.url, timeout=5) as resp:
            assert resp.status == 200
            live_html = resp.read().decode("utf-8")
        m = re.search(r"const LOCAL_CFG = (\{.*?\});", live_html)
        assert m
        cfg = json.loads(m.group(1))

        def _call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            req = urllib.request.Request(
                svc.url + "api/tool",
                data=json.dumps({"name": name, "arguments": arguments}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Origin": svc.url.rstrip("/"),
                    "X-RL-CSRF": cfg["csrfToken"],
                    "X-RL-Project-Id": cfg["projectId"],
                    "X-RL-Instance-Id": cfg["instanceId"],
                    "X-Requested-With": "research-ledger-local-ui",
                },
                method="POST",
            )
            with opener.open(req, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))["result"]

        # Read-only review endpoints work; notes & write endpoints are 403!
        rm = _call("review_roadmap", {})
        ex = _call("review_experiments", {"compare_batch_ids": ["batch-a1", "batch-b1"]})
        tl = _call("review_timeline", {"at_seq": info["seq_before_downgrade"]})
        src = _call("review_source", {"doc_id": "08"})
        assert "NOTES_STAY_ISOLATED" not in json.dumps([rm, ex, tl, src], ensure_ascii=False)

        for forbidden in ("note_pull", "note_capture", "approve_proposal", "record_batch"):
            with pytest.raises(urllib.error.HTTPError) as exc:
                _call(forbidden, {})
            assert exc.value.code == 403

        # Node.js VM smoke test exercising all 3 views of the actual embedded review UI JS!
        if shutil.which("node"):
            smoke = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { html, rm, ex, tl, src } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));

function element(classes = "") {
  const names = new Set((classes || "").split(" ").filter(Boolean));
  const attrs = {};
  return {
    value: "", textContent: "", children: [], style: {}, disabled: false, checked: false,
    scrollLeft: 0, scrollTop: 0, clientWidth: 1000, clientHeight: 500, tabIndex: 0,
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    addEventListener() {},
    focus() {},
    scrollIntoView() {},
    appendChild(el) { this.children.push(el); return el; },
    replaceChildren() { this.children = []; },
    set innerHTML(_v) { this.replaceChildren(); },
    classList: {
      add: n => names.add(n), remove: n => names.delete(n),
      contains: n => names.has(n),
      toggle(n, on) { if (on) names.add(n); else names.delete(n); }
    }
  };
}

function collectBy(el, pred, out = []) {
  if (!el || typeof el !== "object") return out;
  if (pred(el)) out.push(el);
  for (const ch of el.children || []) collectBy(ch, pred, out);
  return out;
}

(async () => {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) {
    dom[id] = element(cls);
  }
  const called = [];
  async function mockFetch(url, opts = {}) {
    if (url === "/api/heartbeat") return { ok: true, status: 200, json: async () => ({ ok: true }) };
    if (url === "/api/tool") {
      const { name } = JSON.parse(opts.body);
      called.push(name);
      const map = { review_roadmap: rm, review_experiments: ex, review_timeline: tl, review_source: src };
      return { ok: true, status: 200, json: async () => ({ result: map[name] }) };
    }
    return { ok: false, status: 404, json: async () => ({ error: "not found" }) };
  }

  vm.runInNewContext(script, {
    window: { addEventListener() {} },
    location: { hash: "" },
    document: {
      getElementById: id => dom[id],
      documentElement: element(),
      createElement: () => element(),
      createElementNS: (_ns, _tag) => element(),
      createTextNode: s => ({ textContent: s }),
    },
    fetch: mockFetch,
    setTimeout(fn, ms) { return setTimeout(fn, ms).unref(); }, clearTimeout,
    setInterval(fn, ms) { return setInterval(fn, ms).unref(); }, clearInterval,
  });
  await tick();
  // View 1 opens full-canvas SVG roadmap (detail drawer hidden until a node is clicked!)
  assert.deepEqual(called, ["review_roadmap"]);
  assert.equal(dom.roadmapView.classList.contains("hidden"), false);
  assert.equal(dom.roadmapDetail.classList.contains("hidden"), true);
  assert.equal(dom.roadmapLayout.classList.contains("has-detail"), false);
  assert.ok(dom.roadmapGraph.children.length > 0);
  const rmNodes = collectBy(dom.roadmapGraph, el => typeof el.getAttribute === "function" && el.getAttribute("data-node-id"));
  assert.ok(rmNodes.length >= 5);
  rmNodes[0].onclick();
  assert.equal(dom.roadmapDetail.classList.contains("hidden"), false);
  assert.equal(dom.roadmapLayout.classList.contains("has-detail"), true);

  // Switch to View 2 (Panorama default + Day/Week/Month granularity + Table switch)
  await dom.tabExperiments.onclick();
  assert.equal(dom.experimentsView.classList.contains("hidden"), false);
  assert.equal(dom.expDetailDrawer.classList.contains("hidden"), true);
  assert.equal(dom.comparisonPanel.classList.contains("hidden"), true);
  dom.granWeek.onclick();
  assert.equal(dom.granWeek.classList.contains("active"), true);
  dom.granMonth.onclick();
  assert.equal(dom.granMonth.classList.contains("active"), true);
  dom.expModeTable.onclick();
  assert.equal(dom.expModeTable.classList.contains("active"), true);
  dom.expModePanorama.onclick();
  assert.equal(dom.expModePanorama.classList.contains("active"), true);

  // Switch to View 3 (Vertical split timeline auto-selects latest node immediately!)
  await dom.tabTimeline.onclick();
  assert.equal(dom.timelineView.classList.contains("hidden"), false);
  assert.equal(dom.tlSplitPanel.classList.contains("hidden"), false);
  assert.ok(dom.tlRail.children.length >= 1);
  assert.ok(dom.tlSnapshotPanel.children.length > 0);
  assert.ok(dom.tlLaterPanel.children.length > 0);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
            subprocess.run(
                ["node", "-e", smoke],
                input=json.dumps({"html": live_html, "rm": rm, "ex": ex, "tl": tl, "src": src}),
                text=True,
                encoding="utf-8",
                check=True,
                timeout=15,
            )

        # CLI launcher creation works independently of Field Notes
        assert cli_main(["--root", str(tmp_path), "review-ui", "--create-launcher", str(tmp_path / "lch")]) == 0
    finally:
        svc.request_stop()


def test_roadmap_baseline_usage_and_edge_cases(tmp_path: Path) -> None:
    """View 1: Separate decision validity vs 08 baseline usage; test protocol-only update, missing 08 pointer, pivot before/after, duplicate & long titles."""
    # 1. Original fixture: v2 is current baseline, v1 is historical version (NOT marked revoked!)
    orig_dir = tmp_path / "orig"
    info = _build_long_running_project(orig_dir)
    rm = build_roadmap_view(info["ledger"], role="human_approver", lang="zh")
    freezes = [n for n in rm["nodes"] if n["kind"] == "dataset_protocol_freeze"]
    assert len(freezes) == 2
    f_v1 = next(f for f in freezes if f["details"]["dataset_ref"] == "bench-v1@a1b2")
    f_v2 = next(f for f in freezes if f["details"]["dataset_ref"] == "bench-v2@c3d4")
    assert f_v2["baseline_usage_status"] == "current_baseline"
    assert f_v2["baseline_usage_label"] == "当前基线"
    assert f_v2["is_mainline"] is True
    assert f_v2["dataset_in_use"] is True and f_v2["protocol_in_use"] is True

    assert f_v1["baseline_usage_status"] == "historical_version"
    assert f_v1["baseline_usage_label"] == "历史版本"
    assert f_v1["is_mainline"] is False
    assert f_v1["decision_status"] == "active"  # Historical decision stays active, never auto-revoked!

    # Pivot node captures before/after objective & plan
    shifts = [n for n in rm["nodes"] if n["kind"] == "objective_shift"]
    assert len(shifts) == 1
    assert "holdout isolation" in shifts[0]["details"]["previous_objective"]
    assert "hybrid sparse+dense" in shifts[0]["details"]["objective_summary"]

    # 2. Protocol-only update: dataset stays v1 while protocol moves to v2
    proto_dir = tmp_path / "proto_only"
    ledger = init_project(
        proto_dir,
        project_name="Protocol-Only Update Study",
        objective_summary="Evaluate protocol revision without dataset change",
        plan_summary="Initial protocol then revised scoring protocol",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="freeze-both-v1",
            event_type="activate_dataset_or_protocol",
            title="冻结基线（同标题测试）",
            grant_scope="ds-v1",
            payload={"dataset_ref": "corpus-v1", "protocol_ref": "eval-v1"},
        ),
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="freeze-proto-v2",
            event_type="activate_dataset_or_protocol",
            title="冻结基线（同标题测试）",  # Duplicate title edge case!
            grant_scope="proto-v2",
            payload={"protocol_ref": "eval-v2"},
        ),
    )
    # Also add a very long title plan to verify distinct IDs and safe payload
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="long-plan",
            event_type="approve_experiment_plan",
            title="超长标题实验方案用于验证路线图两行截断与悬停完整阅读能力以及多分支交叉表现验证",
            grant_scope="long-plan",
            payload={
                "plan_id": "plan-long-1",
                "title": "超长标题实验方案用于验证路线图两行截断与悬停完整阅读能力以及多分支交叉表现验证",
                "dataset_ref": "corpus-v1",
                "protocol_ref": "eval-v2",
                "thresholds": {"f1": {"min": 0.75}},
            },
        ),
    )
    rm_proto = build_roadmap_view(ledger, role="human_approver", lang="zh")
    p_freezes = [n for n in rm_proto["nodes"] if n["kind"] == "dataset_protocol_freeze"]
    assert len(p_freezes) == 2
    assert p_freezes[0]["id"] != p_freezes[1]["id"]  # Duplicate titles keep distinct node IDs
    f_both = next(f for f in p_freezes if f["details"]["dataset_ref"] == "corpus-v1")
    f_pr2 = next(f for f in p_freezes if f["details"]["protocol_ref"] == "eval-v2")
    assert f_both["baseline_usage_status"] == "partial_dataset_only"
    assert f_both["dataset_in_use"] is True and f_both["protocol_in_use"] is False
    assert f_both["is_mainline"] is False
    assert "数据集" in f_both["baseline_usage_label"] and "协议" in f_both["baseline_usage_label"]
    assert f_pr2["baseline_usage_status"] == "current_protocol"
    assert f_pr2["protocol_in_use"] is True and f_pr2["is_mainline"] is True

    # 3. Missing 08 authoritative pointer -> unconfirmed
    with sqlite3.connect(ledger.db_path) as conn:
        conn.execute("DELETE FROM meta WHERE key IN ('active_dataset', 'active_protocol')")
        conn.commit()
    rm_unconf = build_roadmap_view(ledger, role="human_approver", lang="zh")
    u_freezes = [n for n in rm_unconf["nodes"] if n["kind"] == "dataset_protocol_freeze"]
    assert all(f["baseline_usage_status"] == "unconfirmed" for f in u_freezes)
    assert all("无法确认" in f["baseline_usage_label"] for f in u_freezes)


def test_timeline_vertical_backfill_same_day_and_edge_cases(tmp_path: Path) -> None:
    """View 3: Authoritative ledger_seq order survives cross-month backfill, missing dates, same-day items, and single-item timelines."""
    # Single-node project (only project_initialized)
    single_dir = tmp_path / "single"
    single_ledger = init_project(
        single_dir,
        project_name="Single Decision Study",
        objective_summary="Baseline only",
        plan_summary="Single stage",
        authority_mode="git_main_authority",
        lang="zh",
    )
    tl_single = build_timeline_replay_view(single_ledger, role="human_approver", lang="zh")
    assert len(tl_single["timeline_nodes"]) == 1
    assert tl_single["selected_node"]["title"] == "Single Decision Study"

    # Cross-month backfill & missing date & same-day items
    info = _build_long_running_project(tmp_path / "backfill")
    ledger = info["ledger"]
    tl_raw = build_timeline_replay_view(ledger, role="human_approver", lang="zh")
    nodes = tl_raw["timeline_nodes"]
    assert len(nodes) >= 6

    # Assign specific dates in isolated test SQLite:
    # node 0: 2026-11-07, node 1: 2026-11-07 (same day), node 2: 2026-12-03,
    # node 3: 2026-11-15 (cross-month backfill AFTER Dec in ledger_seq!),
    # node 4: "" (missing date!), node 5+: 2026-12-09
    assigned = [
        "2026-11-07T09:00:00Z",
        "2026-11-07T15:30:00Z",
        "2026-12-03T10:00:00Z",
        "2026-11-15T11:00:00Z",
        "",
    ]
    with sqlite3.connect(ledger.db_path) as conn:
        for idx, n in enumerate(nodes):
            ts = assigned[idx] if idx < len(assigned) else "2026-12-09T12:00:00Z"
            conn.execute("UPDATE events SET occurred_at = ? WHERE ledger_seq = ?", (ts, n["ledger_seq"]))
        conn.commit()

    tl_upd = build_timeline_replay_view(ledger, role="human_approver", lang="zh", at_seq=info["seq_before_downgrade"])
    seqs = [n["ledger_seq"] for n in tl_upd["timeline_nodes"]]
    assert seqs == sorted(seqs)  # Strict ledger_seq order preserved!
    mkeys = [n["month_key"] for n in tl_upd["timeline_nodes"][:6]]
    assert mkeys == ["2026-11", "2026-11", "2026-12", "2026-11", "unknown", "2026-12"]
    assert any(ch["is_decision_node"] and ch["ledger_seq"] == info["seq_after_downgrade"] for ch in tl_upd["later_changes"])


def test_comparison_units_zero_negative_and_five_batches(tmp_path: Path) -> None:
    """View 2 Compare: 2/3/5 batches, shared units, unit mismatch refusal, zero/negative bar suppression, structured notices."""
    ledger = init_project(
        tmp_path,
        project_name="Cache Latency & Delta Study",
        objective_summary="Compare cache policies on fixed workload",
        plan_summary="5-batch comparison",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-cache",
            event_type="approve_experiment_plan",
            title="缓存策略对比",
            grant_scope="cache",
            payload={
                "plan_id": "plan-cache",
                "title": "缓存策略对比",
                "dataset_ref": "trace-prod-v1",
                "protocol_ref": "fixed-rate-10k",
                "thresholds": {"p95_ms": {"max": 30}},
            },
        ),
    )

    ev_store = EvidenceStore(ledger)
    ev_f = tmp_path / "evidence" / "runs" / "cache_runs.json"
    ev_f.write_text('{"ok": true}', encoding="utf-8")
    ev_store.register_file(source_path=ev_f, evidence_id="ev-cache-1", visibility="public", summary={})

    specs = [
        ("r1", "trace-prod-v1", "fixed-rate-10k", {"workload": "fixed", "threads": 1, "warmup_s": 30}, "24 ms", 24.0, "citable"),
        ("r2", "trace-prod-v1", "fixed-rate-10k", {"workload": "fixed", "threads": 4, "warmup_s": 30}, "21 ms", 21.0, "citable"),
        ("r3", "trace-prod-v1", "fixed-rate-10k", {"workload": "fixed", "threads": 8}, "0 ms", 0.0, "citable"),
        ("r4", "trace-prod-v1", "fixed-rate-10k", {"workload": "fixed", "threads": 8}, "0.019 s", 0.019, "citable"),  # Unit mismatch!
        ("r5", "trace-prod-v1", "burst-load", {"workload": "burst", "threads": 4}, "18 ms", 18.0, "citation_hold"),
    ]
    for bid, ds, pr, params, val_txt, num_val, cstatus in specs:
        ledger.record_batch(
            batch_id=bid,
            plan_id="plan-cache",
            execution_status="finished",
            verification_status="verified",
            config_version=f"cfg-{bid}",
            dataset_ref=ds,
            protocol_ref=pr,
            manifest_sha256=f"{len(bid):02x}abcdef0123456789",
            summary={**params, "evidence_uris": ["ev://ev-cache-1"]},
        )
        cl = ledger.record_claim(
            claim_id=f"clm-{bid}-p95",
            pool_id="perf",
            comparison_id="cache-p95",
            metric_name="P95 延迟",
            evidence_version="ev://ev-cache-1",
            batch_id=bid,
            value_text=val_txt,
            numeric_value=num_val,
        )
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{bid}",
                event_type="adjudicate_claim_status",
                title=f"裁决 {bid}",
                grant_scope="perf",
                payload={"claim_id": cl["claim_id"], "new_status": cstatus, "summary": f"Status {cstatus}"},
            ),
        )

    # 5-batch comparison with r1 as baseline
    ex5 = build_experiments_view(
        ledger, role="human_approver", lang="zh",
        compare_batch_ids=["r1", "r2", "r3", "r4", "r5"],
        baseline_batch_id="r1",
    )
    comp = ex5["comparison"]
    assert comp["batch_ids"] == ["r1", "r2", "r3", "r4", "r5"]
    # Non-model params use honest "批次摘要（05）" without forcing "模型"
    mp_diff = next(d for d in comp["condition_diffs"] if d["key"] == "model_params_text")
    assert "模型" not in mp_diff["label"] and "批次摘要" in mp_diff["label"]
    # Missing warmup_s stays flagged as has_missing & always_show_in_diff_only
    warmup_row = next(r for r in comp["condition_rows"] if r["key"] == "param:warmup_s")
    assert warmup_row["has_missing"] is True and warmup_row["always_show_in_diff_only"] is True
    assert warmup_row["values"]["r3"] == "未记录"

    mr = comp["metric_rows"][0]
    assert mr["deltas"]["r2"]["text"] == "-3 ms"
    assert mr["deltas"]["r3"]["text"] == "-24 ms"
    assert mr["deltas"]["r4"]["comparable"] is False and "单位不一致" in mr["deltas"]["r4"]["text"]
    assert mr["deltas"]["r5"]["comparable"] is False and mr["deltas"]["r5"]["text"] == "不计算"

    # Structured notice_items separate scope vs citation restrictions and name which batch is held!
    r5_notice = next(it for it in comp["notice_items"] if it["batch_id"] == "r5")
    assert any("评测协议不同" in s for s in r5_notice["scope_reasons"])
    assert any("r5" in s and "r1" in s for s in r5_notice["citation_restrictions"])

    # Negative value suppresses bar chart (no misleading positive bars!)
    c_g1 = ledger.record_claim(
        claim_id="clm-r1-gain",
        pool_id="perf",
        comparison_id="delta-check",
        metric_name="net_gain",
        evidence_version="ev://ev-cache-1",
        batch_id="r1",
        value_text="-2.5 dB",
        numeric_value=-2.5,
    )
    c_g2 = ledger.record_claim(
        claim_id="clm-r2-gain",
        pool_id="perf",
        comparison_id="delta-check",
        metric_name="net_gain",
        evidence_version="ev://ev-cache-1",
        batch_id="r2",
        value_text="1.5 dB",
        numeric_value=1.5,
    )
    for cl_g in (c_g1, c_g2):
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{cl_g['claim_id']}",
                event_type="adjudicate_claim_status",
                title=f"裁决 {cl_g['claim_id']}",
                grant_scope="perf",
                payload={"claim_id": cl_g["claim_id"], "new_status": "citable", "summary": "citable gain"},
            ),
        )
    ex_neg = build_experiments_view(ledger, role="human_approver", lang="zh", compare_batch_ids=["r1", "r2"], baseline_batch_id="r1")
    gain_row = next(m for m in ex_neg["comparison"]["metric_rows"] if m["metric_name"] == "net_gain")
    assert gain_row["deltas"]["r2"]["text"] == "+4 dB"
    assert gain_row["comparable_bars"] == []


def test_scale_ai_and_systems_non_model_workloads(tmp_path: Path) -> None:
    """Scale & generality test: (A) 8-month cross-year AI study (~100 decisions, 300 batches, 10 routes), (B) non-model Systems benchmark."""
    # --- Dataset A: Scale AI Evaluation (cross-year 2025-10 .. 2026-06, empty gap month 2026-01, 10 routes, ~100 decisions, 300 batches) ---
    ai_dir = tmp_path / "ai_scale"
    ai_ledger = init_project(
        ai_dir,
        project_name="Cross-Year Multi-Route AI Eval",
        objective_summary="Scale test across 10 routes and 8 months",
        plan_summary="10-route longitudinal evaluation",
        authority_mode="git_main_authority",
        lang="zh",
    )
    ev_store = EvidenceStore(ai_ledger)
    ev_f = ai_dir / "evidence" / "runs" / "scale_ev.json"
    ev_f.write_text('{"scale": true}', encoding="utf-8")
    ev_store.register_file(source_path=ev_f, evidence_id="ev-scale", visibility="public", summary={})

    # Create 10 routes + freezes + pivots + claim adjudications to reach ~100 decision milestones
    for r_idx in range(1, 11):
        pid = f"route-{r_idx:02d}"
        payload: dict[str, Any] = {
            "plan_id": pid,
            "title": f"路线 {r_idx:02d}：检索与排序实验",
            "dataset_ref": f"ds-v{(r_idx - 1) // 5 + 1}",
            "protocol_ref": f"proto-v{(r_idx - 1) // 5 + 1}",
            "thresholds": {"f1": {"min": 0.75}},
            "is_exploratory": r_idx in (4, 7, 9),
        }
        if r_idx in (4, 7, 9):
            payload["derived_from"] = "route-01"
        elif r_idx == 6:
            payload["supersedes_plan_id"] = "route-01"
        _approve_proposal(
            ai_ledger,
            ai_ledger.submit_gated_change(
                topic_key=f"plan-{pid}",
                event_type="approve_experiment_plan",
                title=payload["title"],
                grant_scope=pid,
                payload=payload,
            ),
        )
    for f_idx in range(1, 5):
        _approve_proposal(
            ai_ledger,
            ai_ledger.submit_gated_change(
                topic_key=f"freeze-{f_idx}",
                event_type="activate_dataset_or_protocol",
                title=f"冻结评测集 v{f_idx}",
                grant_scope=f"ds-v{f_idx}",
                payload={"dataset_ref": f"ds-v{f_idx}", "protocol_ref": f"proto-v{f_idx}"},
            ),
        )
    for p_idx in range(1, 4):
        _approve_proposal(
            ai_ledger,
            ai_ledger.submit_gated_change(
                topic_key=f"pivot-{p_idx}",
                event_type="change_active_objective",
                title=f"阶段转向 #{p_idx}",
                grant_scope="project",
                payload={"objective_summary": f"Stage {p_idx} objective", "summary": f"Reason for pivot {p_idx}"},
            ),
        )

    # Record 300 batches across 10 routes + 1 unlinked route; adjudicate 82 claims -> ~100 decisions total!
    # Months: 2025-10, 2025-11, 2025-12, (skip 2026-01 gap!), 2026-02, 2026-03, 2026-04, 2026-05, plus unknown time!
    active_months = [
        (2025, 10), (2025, 11), (2025, 12),
        (2026, 2), (2026, 3), (2026, 4), (2026, 5),
    ]
    batch_ts_map: dict[str, str] = {}
    for b_idx in range(1, 301):
        bid = f"b-{b_idx:03d}"
        pid = "route-unlinked-adhoc" if b_idx > 295 else f"route-{((b_idx - 1) % 10) + 1:02d}"
        exec_st = "failed_tech" if b_idx % 23 == 0 else ("running" if b_idx == 300 else "finished")
        ver_st = "verify_failed" if exec_st == "failed_tech" else ("pending_verify" if exec_st == "running" else "verified")
        ai_ledger.record_batch(
            batch_id=bid,
            plan_id=pid,
            execution_status=exec_st,
            verification_status=ver_st,
            config_version=f"cfg-{(b_idx % 5) + 1}",
            dataset_ref=None if pid == "route-unlinked-adhoc" else "ds-v4",
            protocol_ref=None if pid == "route-unlinked-adhoc" else "proto-v4",
            manifest_sha256=f"{b_idx:016x}",
            summary={"run_name": f"Run {b_idx}" if b_idx % 2 == 0 else "", "lr": 1e-4, "evidence_uris": ["ev://ev-scale"]},
        )
        if b_idx == 299:
            batch_ts_map[bid] = ""  # Unknown timestamp edge case!
        elif b_idx <= 12:
            # Same-day dense burst (12 batches on 2025-11-15!)
            batch_ts_map[bid] = f"2025-11-15T{(8 + (b_idx % 10)):02d}:00:00Z"
        else:
            ym = active_months[b_idx % len(active_months)]
            day = 1 + (b_idx % 26)
            batch_ts_map[bid] = f"{ym[0]:04d}-{ym[1]:02d}-{day:02d}T10:00:00Z"

        if b_idx <= 82:
            cl = ai_ledger.record_claim(
                claim_id=f"clm-{bid}",
                pool_id="main",
                comparison_id="cmp-1",
                metric_name="f1",
                evidence_version="ev://ev-scale",
                batch_id=bid,
                value_text=f"{75.0 + (b_idx % 15):.1f}%",
                numeric_value=round(0.75 + (b_idx % 15) / 100.0, 3),
            )
            _approve_proposal(
                ai_ledger,
                ai_ledger.submit_gated_change(
                    topic_key=f"adj-{bid}",
                    event_type="adjudicate_claim_status",
                    title=f"裁决批次 {bid} 结论",
                    grant_scope="main",
                    payload={
                        "claim_id": cl["claim_id"],
                        "new_status": "citation_hold" if (b_idx % 9 == 0 or ver_st != "verified") else "citable",
                        "summary": f"Audit for {bid}",
                    },
                ),
            )

    # Spread event & batch timestamps across the 8-month cross-year span
    with sqlite3.connect(ai_ledger.db_path) as conn:
        for bid, ts in batch_ts_map.items():
            conn.execute("UPDATE batches SET recorded_at = ? WHERE batch_id = ?", (ts, bid))
        ev_rows = conn.execute("SELECT ledger_seq FROM events ORDER BY ledger_seq ASC").fetchall()
        start_dt = datetime(2025, 10, 1, 9, 0, tzinfo=timezone.utc)
        for idx, (seq,) in enumerate(ev_rows):
            dt = start_dt + timedelta(days=int(idx * 240 / max(len(ev_rows), 1)))
            conn.execute("UPDATE events SET occurred_at = ? WHERE ledger_seq = ?", (dt.strftime("%Y-%m-%dT%H:%M:%SZ"), seq))
        conn.commit()

    rm_ai = build_roadmap_view(ai_ledger, role="human_approver", lang="zh")
    ex_ai = build_experiments_view(ai_ledger, role="human_approver", lang="zh")
    tl_ai = build_timeline_replay_view(ai_ledger, role="human_approver", lang="zh")

    assert len(ex_ai["runs"]) == 300
    assert len(tl_ai["timeline_nodes"]) >= 99
    assert len(rm_ai["nodes"]) >= 17

    # Verify JS time-axis bucket sum == Table count across Day / Week / Month AND gap month 2026-01 preserved!
    if shutil.which("node"):
        html = render_research_review_html(lang="zh", transport="mcp_app")
        script = html.match_check if False else re.search(r"<script>([\s\S]*?)</script>", html).group(1)
        # Extract pure helper functions by running in VM with exposed check hook
        check_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { script, rm, ex, tl } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const exposed = {};
const patched = script.replace(
  "applyStaticI18n();",
  "globalThis.__EXPORT = { computeGitGraphLayout, buildTimeAxisColumns, bucketKeyForRun, groupConsecutiveMonths }; return;"
);
vm.runInNewContext(patched, {
  globalThis: exposed,
  window: { addEventListener() {} },
  location: { hash: "" },
  document: { getElementById: () => ({ addEventListener() {}, style: {}, classList: { add() {}, remove() {}, toggle() {} } }), documentElement: {}, createElement: () => ({}) },
});
const { computeGitGraphLayout, buildTimeAxisColumns, bucketKeyForRun, groupConsecutiveMonths } = exposed.__EXPORT;

// 1. Cross-granularity count invariance & empty gap month (2026-01) preservation!
for (const gran of ["day", "week", "month"]) {
  const cols = buildTimeAxisColumns(ex.runs, gran);
  const colKeys = new Set(cols.map(c => c.key));
  assert.ok(colKeys.has("__unknown__"), `unknown time col missing in ${gran}`);
  if (gran === "month") {
    assert.ok(colKeys.has("2026-01"), "empty gap month 2026-01 must be preserved!");
    assert.ok(colKeys.has("2025-12") && colKeys.has("2026-02"));
  }
  let totalBucketed = 0;
  for (const r of ex.runs) {
    const k = bucketKeyForRun(r, gran);
    assert.ok(colKeys.has(k), `bucket ${k} not in columns for ${gran}`);
    totalBucketed++;
  }
  assert.equal(totalBucketed, ex.runs.length);
}

// 2. Vertical timeline consecutive-month grouping keeps exact ledger_seq order for ~100 decisions
const segs = groupConsecutiveMonths(tl.timeline_nodes);
const flatSeqs = segs.flatMap(s => s.nodes.map(n => n.ledger_seq));
assert.equal(JSON.stringify(flatSeqs), JSON.stringify(tl.timeline_nodes.map(n => n.ledger_seq)));

// 3. Roadmap layout folds secondary leaves on large graph without crashing or dropping mainline
const folded = computeGitGraphLayout(rm.nodes, rm.edges, true, new Set());
assert.ok(folded.ordered.length > 0 && folded.laneCount >= 2);
"""
        subprocess.run(
            ["node", "-e", check_js],
            input=json.dumps({"script": script, "rm": rm_ai, "ex": ex_ai, "tl": tl_ai}),
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )

    # --- Dataset B: Non-model Systems Cache Performance Experiment (NO dataset_ref, NO ML model!) ---
    sys_dir = tmp_path / "sys_cache"
    sys_ledger = init_project(
        sys_dir,
        project_name="Cache Engine Latency Study",
        objective_summary="Measure lock-free cache tail latency under single vs concurrent workloads",
        plan_summary="Baseline -> Cache Policy -> Concurrency Scheduling",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        sys_ledger,
        sys_ledger.submit_gated_change(
            topic_key="sys-plan-base",
            event_type="approve_experiment_plan",
            title="基线测量",
            grant_scope="sys-base",
            # Honest boundary: core ledger formal plan requires dataset_ref, so dataset-free systems route uses is_exploratory=True without fabricating dataset_ref
            payload={"plan_id": "sys-base", "title": "基线测量", "protocol_ref": "fixed-rate", "is_exploratory": True},
        ),
    )
    sys_ledger.record_batch(
        batch_id="R1",
        plan_id="sys-base",
        execution_status="finished",
        verification_status="verified",
        config_version="sys-v1",
        protocol_ref="fixed-rate",
        manifest_sha256="aaaa111122223333",
        summary={"run_name": "单线程基线", "workload": "固定请求速率", "threads": 1, "warmup_s": 30},
    )
    sys_ledger.record_batch(
        batch_id="R8",
        plan_id="sys-base",
        execution_status="failed_tech",
        verification_status="verify_failed",
        config_version="sys-v2",
        protocol_ref="burst-load",
        manifest_sha256="bbbb444455556666",
        summary={"run_name": "突发压测", "workload": "突发负载", "threads": 4},
    )
    # Failed run WITH partial claim result (tests failed-with-partial-result edge case!)
    sys_ledger.record_claim(
        claim_id="clm-r8-partial",
        pool_id="sys",
        comparison_id="p95",
        metric_name="P95 延迟",
        evidence_version="ev://local-log",
        batch_id="R8",
        value_text="21 ms",
        numeric_value=21.0,
    )
    ex_sys = build_experiments_view(
        sys_ledger, role="human_approver", lang="zh",
        compare_batch_ids=["R1", "R8"], baseline_batch_id="R1",
    )
    assert ex_sys["time_field"] == "recorded_at"
    r_map = {r["batch_id"]: r for r in ex_sys["runs"]}
    assert r_map["R1"]["run_name"] == "单线程基线"
    assert r_map["R1"]["dataset_ref"] == ""  # Never fabricated for systems benchmarks!
    assert r_map["R8"]["execution_status"] == "failed_tech" and len(r_map["R8"]["claims"]) == 1
    assert ex_sys["comparison"]["column_comparability"]["R1"]["comparable_to_baseline"] is False
    assert any("信息不足" in r for r in ex_sys["comparison"]["column_comparability"]["R1"]["scope_reasons"])


# ======================================================================
# Core-Ledger Alignment & Dictionary Alignment Tests (P0-1 .. P0-6)
# ======================================================================


def test_p0_1_execution_status_four_values_and_unknown_guard(tmp_path: Path) -> None:
    """P0-1: All 4 execution_status values map 1-to-1 with core vocab; interrupted/unknown never render as finished."""
    ledger = init_project(
        tmp_path,
        project_name="Execution Status Alignment",
        objective_summary="Verify all four execution_status values",
        plan_summary="Single route",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-exec",
            event_type="approve_experiment_plan",
            title="执行状态核对方案",
            grant_scope="plan-exec",
            payload={
                "plan_id": "plan-exec",
                "title": "执行状态核对方案",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"acc": {"min": 0.5}},
            },
        ),
    )
    for idx, st in enumerate(("running", "interrupted", "finished", "failed_tech"), start=1):
        ledger.record_batch(
            batch_id=f"b-{st}",
            plan_id="plan-exec",
            execution_status=st,
            verification_status="pending_verify" if st != "finished" else "verified",
            config_version="cfg-1",
            dataset_ref="ds-1",
            protocol_ref="pr-1",
            manifest_sha256=f"{idx:016x}",
        )

    ex_zh = build_experiments_view(ledger, role="human_approver", lang="zh")
    ex_en = build_experiments_view(ledger, role="human_approver", lang="en")
    zh_map = {r["batch_id"]: r["execution_label"] for r in ex_zh["runs"]}
    en_map = {r["batch_id"]: r["execution_label"] for r in ex_en["runs"]}
    assert zh_map == {
        "b-running": "运行中",
        "b-interrupted": "中断待续",
        "b-finished": "运行结束",
        "b-failed_tech": "运行异常",
    }
    assert en_map == {
        "b-running": "Running",
        "b-interrupted": "Interrupted",
        "b-finished": "Finished",
        "b-failed_tech": "Execution Failed",
    }

    # Verify UI JS handles interrupted & unknown explicitly (never falls into finished!) and legend uses exact vocab terms
    html_zh = render_research_review_html(lang="zh", transport="mcp_app")
    assert "中断待续" in html_zh
    assert "运行结束" in html_zh
    assert "运行异常" in html_zh
    assert "interrupted" in html_zh
    if shutil.which("node"):
        script = re.search(r"<script>([\s\S]*?)</script>", html_zh).group(1)
        check_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { script } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const exposed = {};
const patched = script.replace(
  "applyStaticI18n();",
  "globalThis.__EXPORT = { executionVisualFor, T }; return;"
);
vm.runInNewContext(patched, {
  globalThis: exposed,
  window: { addEventListener() {} },
  location: { hash: "" },
  document: { getElementById: () => ({ addEventListener() {}, style: {}, classList: { add() {}, remove() {}, toggle() {} } }), documentElement: {}, createElement: () => ({}) },
});
const { executionVisualFor, T } = exposed.__EXPORT;
const fin = executionVisualFor("finished");
const run = executionVisualFor("running");
const intr = executionVisualFor("interrupted");
const fail = executionVisualFor("failed_tech");
const unk = executionVisualFor("legacy_custom_state");
assert.notEqual(intr.sym, fin.sym, "interrupted must not use finished symbol");
assert.notEqual(intr.cls, fin.cls, "interrupted must not use finished class");
assert.notEqual(unk.sym, fin.sym, "unknown execution_status must not fall into finished");
assert.notEqual(unk.cls, fin.cls, "unknown execution_status must not use finished class");
assert.equal(T.legFinished, "运行结束");
assert.equal(T.legFailed, "运行异常");
assert.equal(T.legInterrupted, "中断待续");
assert.equal(T.legRunning, "运行中");
"""
        subprocess.run(
            ["node", "-e", check_js],
            input=json.dumps({"script": script}),
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )


def test_p0_2_citation_summary_order_independent_and_restricted_distinct(tmp_path: Path) -> None:
    """P0-2: Citation summary uses no_claims / single claim_status / mixed_with_hold / mixed regardless of row order; restricted != primary."""
    ledger = init_project(
        tmp_path,
        project_name="Citation Summary Alignment",
        objective_summary="Verify order-independent citation summary",
        plan_summary="Multi-claim combinations",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-cit",
            event_type="approve_experiment_plan",
            title="引用汇总核对",
            grant_scope="plan-cit",
            payload={
                "plan_id": "plan-cit",
                "title": "引用汇总核对",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"m": {"min": 0.5}},
            },
        ),
    )
    ev_f = tmp_path / "evidence" / "runs" / "cit.json"
    ev_f.write_text("{}", encoding="utf-8")
    EvidenceStore(ledger).register_file(source_path=ev_f, evidence_id="ev-cit", visibility="public", summary={})

    combos = [
        ("b-none", []),
        ("b-primary-only", ["citable"]),
        ("b-restricted-only", ["citable_restricted"]),
        ("b-prim-and-restr", ["citable", "citable_restricted"]),
        ("b-restr-and-prim", ["citable_restricted", "citable"]),
        ("b-prim-and-revoked", ["citable", "revoked"]),
        ("b-revoked-and-prim", ["revoked", "citable"]),
        ("b-unapp-and-sup", ["unapproved", "superseded"]),
        ("b-sup-and-unapp", ["superseded", "unapproved"]),
        ("b-restr-and-hold", ["citable_restricted", "citation_hold"]),
        ("b-hold-and-restr", ["citation_hold", "citable_restricted"]),
    ]
    for idx, (bid, statuses) in enumerate(combos, start=1):
        ledger.record_batch(
            batch_id=bid,
            plan_id="plan-cit",
            execution_status="finished",
            verification_status="verified",
            config_version="cfg-1",
            dataset_ref="ds-1",
            protocol_ref="pr-1",
            manifest_sha256=f"{idx + 10:016x}",
            summary={"evidence_uris": ["ev://ev-cit"]},
        )
        for j, st in enumerate(statuses):
            cl = ledger.record_claim(
                claim_id=f"clm-{bid}-{j}",
                pool_id="p",
                comparison_id=f"c-{j}",
                metric_name=f"m{j}",
                evidence_version="ev://ev-cit",
                batch_id=bid,
                value_text="0.8",
                numeric_value=0.8,
            )
            if st != "unapproved":
                adj_payload: dict[str, Any] = {
                    "claim_id": cl["claim_id"],
                    "new_status": st,
                    "summary": f"set {st}",
                }
                if st == "citable_restricted":
                    adj_payload["boundary_note"] = "仅限当前条件解释，不可直接外推"
                _approve_proposal(
                    ledger,
                    ledger.submit_gated_change(
                        topic_key=f"adj-{bid}-{j}",
                        event_type="adjudicate_claim_status",
                        title=f"Adj {bid}-{j}",
                        grant_scope="p",
                        payload=adj_payload,
                    ),
                )

    ex = build_experiments_view(ledger, role="human_approver", lang="zh")
    by_id = {r["batch_id"]: r for r in ex["runs"]}
    assert by_id["b-none"]["citation_summary_code"] == "no_claims"
    assert by_id["b-none"]["citation_summary_label"] == "无已登记结论"
    assert by_id["b-primary-only"]["citation_summary_code"] == "citable"
    assert by_id["b-restricted-only"]["citation_summary_code"] == "citable_restricted"
    # Order-independent multi-status checks
    assert by_id["b-prim-and-restr"]["citation_summary_code"] == "mixed"
    assert by_id["b-restr-and-prim"]["citation_summary_code"] == "mixed"
    assert by_id["b-prim-and-restr"]["citation_summary_label"] == "多种引用状态"
    assert by_id["b-prim-and-revoked"]["citation_summary_code"] == "mixed"
    assert by_id["b-revoked-and-prim"]["citation_summary_code"] == "mixed"
    assert by_id["b-unapp-and-sup"]["citation_summary_code"] == "mixed"
    assert by_id["b-sup-and-unapp"]["citation_summary_code"] == "mixed"
    assert by_id["b-restr-and-hold"]["citation_summary_code"] == "mixed_with_hold"
    assert by_id["b-hold-and-restr"]["citation_summary_code"] == "mixed_with_hold"
    assert by_id["b-restr-and-hold"]["citation_summary_label"] == "混合（含可引用与暂缓引用）"
    # Breakdown counts match regardless of order
    assert by_id["b-prim-and-restr"]["citation_status_counts"] == {"citable": 1, "citable_restricted": 1}
    assert by_id["b-restr-and-prim"]["citation_status_counts"] == {"citable": 1, "citable_restricted": 1}

    # UI distinguishes citable vs citable_restricted vs mixed!
    html = render_research_review_html(lang="zh", transport="mcp_app")
    if shutil.which("node"):
        script = re.search(r"<script>([\s\S]*?)</script>", html).group(1)
        check_js = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const { script } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const exposed = {};
const patched = script.replace(
  "applyStaticI18n();",
  "globalThis.__EXPORT = { citationCardClass, pillClassForStatus }; return;"
);
vm.runInNewContext(patched, {
  globalThis: exposed,
  window: { addEventListener() {} },
  location: { hash: "" },
  document: { getElementById: () => ({ addEventListener() {}, style: {}, classList: { add() {}, remove() {}, toggle() {} } }), documentElement: {}, createElement: () => ({}) },
});
const { citationCardClass, pillClassForStatus } = exposed.__EXPORT;
assert.notEqual(citationCardClass("citable"), citationCardClass("citable_restricted"));
assert.notEqual(citationCardClass("citable"), citationCardClass("mixed"));
assert.notEqual(pillClassForStatus("citable"), pillClassForStatus("citable_restricted"));
"""
        subprocess.run(
            ["node", "-e", check_js],
            input=json.dumps({"script": script}),
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )


def test_p0_3_design_fallback_cannot_pass_actual_comparison_check(tmp_path: Path) -> None:
    """P0-3: Batch missing actual dataset_ref/protocol_ref shows plan source explicitly and NEVER passes actual condition check."""
    ledger = init_project(
        tmp_path,
        project_name="Design vs Actual Separation",
        objective_summary="Verify plan fallback does not pass actual comparison check",
        plan_summary="Same plan, two batches",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-da",
            event_type="approve_experiment_plan",
            title="同方案两批测试",
            grant_scope="plan-da",
            payload={
                "plan_id": "plan-da",
                "title": "同方案两批测试",
                "dataset_ref": "ds-design-v1",
                "protocol_ref": "pr-design-v1",
                "thresholds": {"f1": {"min": 0.7}},
            },
        ),
    )
    ev_f = tmp_path / "evidence" / "runs" / "da.json"
    ev_f.write_text("{}", encoding="utf-8")
    EvidenceStore(ledger).register_file(source_path=ev_f, evidence_id="ev-da", visibility="public", summary={})

    # Batch 1 records actual dataset_ref & protocol_ref; Batch 2 omits them (only plan has design values!)
    ledger.record_batch(
        batch_id="b-actual-recorded",
        plan_id="plan-da",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref="ds-design-v1",
        protocol_ref="pr-design-v1",
        manifest_sha256="1111222233334444",
        summary={"evidence_uris": ["ev://ev-da"]},
    )
    ledger.record_batch(
        batch_id="b-plan-only",
        plan_id="plan-da",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref=None,
        protocol_ref=None,
        manifest_sha256="5555666677778888",
        summary={"evidence_uris": ["ev://ev-da"]},
    )
    for bid, val in (("b-actual-recorded", 0.80), ("b-plan-only", 0.85)):
        cl = ledger.record_claim(
            claim_id=f"clm-{bid}",
            pool_id="main",
            comparison_id="cmp",
            metric_name="f1",
            evidence_version="ev://ev-da",
            batch_id=bid,
            value_text=f"{val * 100:.1f}%",
            numeric_value=val,
        )
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{bid}",
                event_type="adjudicate_claim_status",
                title=f"Approve {bid}",
                grant_scope="main",
                payload={"claim_id": cl["claim_id"], "new_status": "citable", "summary": "ok"},
            ),
        )

    ex = build_experiments_view(
        ledger, role="human_approver", lang="zh",
        compare_batch_ids=["b-actual-recorded", "b-plan-only"],
        baseline_batch_id="b-actual-recorded",
    )
    comp = ex["comparison"]
    ds_row = next(r for r in comp["condition_rows"] if r["key"] == "dataset_ref")
    assert "方案记录，批次未记录" in ds_row["values"]["b-plan-only"]
    assert comp["column_comparability"]["b-plan-only"]["comparable_to_baseline"] is False
    assert comp["metric_rows"][0]["deltas"]["b-plan-only"]["comparable"] is False
    assert comp["metric_rows"][0]["deltas"]["b-plan-only"]["text"] == "不计算"


def test_p0_4_metric_pairwise_isolation_evidence_version_and_ambiguous_claims(tmp_path: Path) -> None:
    """P0-4: No silent claims[0] pick, differing evidence versions refuse delta, 3rd batch never pollutes pair (A,B)."""
    ledger = init_project(
        tmp_path,
        project_name="Pairwise Metric Alignment",
        objective_summary="Verify strict pairwise delta eligibility",
        plan_summary="3-batch isolation + multi-claim + evidence mismatch",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-pw",
            event_type="approve_experiment_plan",
            title="逐对判定方案",
            grant_scope="plan-pw",
            payload={
                "plan_id": "plan-pw",
                "title": "逐对判定方案",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"f1": {"min": 0.7}},
            },
        ),
    )
    ev_store = EvidenceStore(ledger)
    for eid in ("ev-shared", "ev-other-1", "ev-other-2"):
        p = tmp_path / "evidence" / "runs" / f"{eid}.json"
        p.write_text(f'{{"id": "{eid}"}}', encoding="utf-8")
        ev_store.register_file(source_path=p, evidence_id=eid, visibility="public", summary={})

    for idx, bid in enumerate(("b-a", "b-b", "b-c-diff-ev", "b-d-multi-claim", "b-e-conflict"), start=1):
        ledger.record_batch(
            batch_id=bid,
            plan_id="plan-pw",
            execution_status="finished",
            verification_status="verified",
            config_version="cfg-1",
            dataset_ref="ds-1",
            protocol_ref="pr-1",
            manifest_sha256=f"{idx + 20:016x}",
            summary={"evidence_uris": ["ev://ev-shared"]},
        )

    def _add_citable(cid: str, bid: str, ev_uri: str, val_t: str, num: float) -> None:
        cl = ledger.record_claim(
            claim_id=cid,
            pool_id="main",
            comparison_id="cmp",
            metric_name="f1",
            evidence_version=ev_uri,
            batch_id=bid,
            value_text=val_t,
            numeric_value=num,
        )
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{cid}",
                event_type="adjudicate_claim_status",
                title=f"Approve {cid}",
                grant_scope="main",
                payload={"claim_id": cl["claim_id"], "new_status": "citable", "summary": "ok"},
            ),
        )

    # b-a and b-b share identical ev://ev-shared -> comparable pair!
    _add_citable("clm-a", "b-a", "ev://ev-shared", "80.0%", 0.80)
    _add_citable("clm-b", "b-b", "ev://ev-shared", "84.0%", 0.84)
    # b-c-diff-ev uses different evidence version -> MUST NOT compute delta, and MUST NOT pollute (b-a, b-b)!
    _add_citable("clm-c", "b-c-diff-ev", "ev://ev-other-1", "90.0%", 0.90)
    # b-d-multi-claim has TWO active citable claims in the same metric group (different evidence_version, same value_text)
    # -> ambiguous, MUST NOT silently pick [0]!
    _add_citable("clm-d1", "b-d-multi-claim", "ev://ev-shared", "85.0%", 0.85)
    _add_citable("clm-d2", "b-d-multi-claim", "ev://ev-other-2", "85.0%", 0.85)
    # b-e-conflict triggers a real core open conflict on its citable claim -> MUST block delta!
    _add_citable("clm-e1", "b-e-conflict", "ev://ev-shared", "86.0%", 0.86)
    conflict_ev = ledger.record_claim(
        claim_id="clm-e2",
        pool_id="main",
        comparison_id="cmp",
        metric_name="f1",
        evidence_version="ev://ev-other-2",
        batch_id="b-e-conflict",
        value_text="88.0%",
        numeric_value=0.88,
    )
    assert conflict_ev.get("ledger_seq") is not None
    assert any(c["status"] == "open" and c["target_id"] == "clm-e1" for c in ledger.fetch_all_state()["conflicts"])

    # Pair (b-a, b-b) alone vs with 3rd/4th/5th polluting batches in different orders!
    ex_pair = build_experiments_view(ledger, compare_batch_ids=["b-a", "b-b"], baseline_batch_id="b-a", lang="zh")
    ex_all_1 = build_experiments_view(ledger, compare_batch_ids=["b-a", "b-b", "b-c-diff-ev", "b-d-multi-claim", "b-e-conflict"], baseline_batch_id="b-a", lang="zh")
    ex_all_2 = build_experiments_view(ledger, compare_batch_ids=["b-e-conflict", "b-d-multi-claim", "b-c-diff-ev", "b-b", "b-a"], baseline_batch_id="b-a", lang="zh")

    mr_pair = ex_pair["comparison"]["metric_rows"][0]
    mr_all_1 = ex_all_1["comparison"]["metric_rows"][0]
    mr_all_2 = ex_all_2["comparison"]["metric_rows"][0]

    # Third/fourth/fifth batches NEVER pollute (b-a, b-b) delta!
    assert mr_pair["deltas"]["b-b"]["comparable"] is True
    assert mr_pair["deltas"]["b-b"]["text"] == "+4.0 个百分点"
    assert mr_all_1["deltas"]["b-b"] == mr_pair["deltas"]["b-b"]
    assert mr_all_2["deltas"]["b-b"] == mr_pair["deltas"]["b-b"]

    # Differing evidence version, ambiguous multi-claim & open conflict ALL refuse delta while preserving all raw claims!
    assert mr_all_1["deltas"]["b-c-diff-ev"]["comparable"] is False
    assert mr_all_1["deltas"]["b-d-multi-claim"]["comparable"] is False
    assert len(mr_all_1["cells"]["b-d-multi-claim"]) == 2
    assert mr_all_1["deltas"]["b-e-conflict"]["comparable"] is False

    # Switching baseline to b-b computes -4.0 pp for b-a cleanly!
    ex_swap = build_experiments_view(ledger, compare_batch_ids=["b-a", "b-b", "b-c-diff-ev"], baseline_batch_id="b-b", lang="zh")
    mr_swap = ex_swap["comparison"]["metric_rows"][0]
    assert mr_swap["deltas"]["b-a"]["comparable"] is True
    assert mr_swap["deltas"]["b-a"]["text"] == "-4.0 个百分点"
    assert mr_swap["deltas"]["b-c-diff-ev"]["comparable"] is False


def test_p0_5_no_invented_plan_mainline_and_no_objective_derivation_edges(tmp_path: Path) -> None:
    """P0-5: Two parallel plans + one recently closed plan -> NONE auto-elected as mainline; approval objective is context, not edge."""
    ledger = init_project(
        tmp_path,
        project_name="No Invented Mainline",
        objective_summary="Compare parallel routes",
        plan_summary="Parallel routes A, B, C",
        authority_mode="git_main_authority",
        lang="zh",
    )
    for pid, title in (("plan-p1", "并行方案一"), ("plan-p2", "并行方案二"), ("plan-p3", "最近结案方案")):
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"approve-{pid}",
                event_type="approve_experiment_plan",
                title=title,
                grant_scope=pid,
                payload={
                    "plan_id": pid,
                    "title": title,
                    "dataset_ref": "ds-1",
                    "protocol_ref": "pr-1",
                    "thresholds": {"f1": {"min": 0.7}},
                },
            ),
        )
    # Finish a batch on plan-p3 so plan-p3 transitions to `closed`
    ledger.record_batch(
        batch_id="b-p3-1",
        plan_id="plan-p3",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref="ds-1",
        protocol_ref="pr-1",
        manifest_sha256="abcdef0123456789",
    )

    rm = build_roadmap_view(ledger, role="human_approver", lang="zh")
    plan_nodes = [n for n in rm["nodes"] if n["kind"] == "plan_branch"]
    assert len(plan_nodes) == 3
    # NONE of the plans may be auto-selected as current mainline!
    assert all(n["is_mainline"] is False for n in plan_nodes)
    # Approval-time objective is context metadata, NOT a derivation edge!
    assert not any(e["relation"] == "approved_plan" for e in rm["edges"])
    assert all(n.get("approval_context_objective_id") == "root:project" for n in plan_nodes)


def test_p0_6_missing_initial_objective_never_backfilled_with_later_objective(tmp_path: Path) -> None:
    """P0-6: Missing initial objective_summary/plan_summary stays empty/unrecorded and NEVER pulls later active_objective."""
    ledger = init_project(
        tmp_path,
        project_name="Missing Initial Summary Study",
        objective_summary="placeholder",
        plan_summary="placeholder",
        authority_mode="git_main_authority",
        lang="zh",
    )
    # Simulate an older/migrated event log where project_initialized lacked objective_summary/plan_summary
    with sqlite3.connect(ledger.db_path) as conn:
        row = conn.execute("SELECT ledger_seq, payload_json FROM events WHERE event_type = 'project_initialized'").fetchone()
        assert row is not None
        p = json.loads(row[1])
        p["objective_summary"] = ""
        p["plan_summary"] = ""
        conn.execute("UPDATE events SET payload_json = ? WHERE ledger_seq = ?", (json.dumps(p), row[0]))
        conn.commit()
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="later-shift",
            event_type="change_active_objective",
            title="后期转向目标",
            grant_scope="project",
            payload={
                "objective_summary": "LATER_OBJECTIVE_MUST_NOT_LEAK_INTO_ROOT",
                "plan_summary": "LATER_PLAN_MUST_NOT_LEAK_INTO_ROOT",
                "summary": "Later shift",
            },
        ),
    )
    rm = build_roadmap_view(ledger, role="human_approver", lang="zh")
    root = next(n for n in rm["nodes"] if n["kind"] == "root_objective")
    assert "LATER_OBJECTIVE_MUST_NOT_LEAK_INTO_ROOT" not in root["subtitle"]
    assert "LATER_PLAN_MUST_NOT_LEAK_INTO_ROOT" not in root["plan_summary"]
    assert root["subtitle"] == ""
    assert root["plan_summary"] == ""


# ----------------------------------------------------------------------
# P1 & Section 5 Acceptance Tests:
# P1-1 Summary/Params, P1-2 Shared Plan Linkage, P1-3 Per-seq Replay Parity,
# P1-4 Dictionary / Legacy Fallback / ZH-EN / MCP Parity,
# Section 5 Profile Safety (personal-dev) & Sparse / Visibility / Zero-Write
# ----------------------------------------------------------------------


def test_p1_1_batch_summary_raw_and_run_name_source_no_guessed_params(tmp_path: Path) -> None:
    """P1-1: Expose raw batch_summary, track run_name_source, exclude descriptive/result/operator keys from model_params, never flag empty model_params as missing."""
    ledger = init_project(
        tmp_path,
        project_name="Batch Summary Honesty",
        objective_summary="Verify honest summary_json handling",
        plan_summary="Single route",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-sum",
            event_type="approve_experiment_plan",
            title="摘要处理测试",
            grant_scope="plan-sum",
            payload={
                "plan_id": "plan-sum",
                "title": "摘要处理测试",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"acc": {"min": 0.5}},
            },
        ),
    )
    ledger.record_batch(
        batch_id="b-rich",
        plan_id="plan-sum",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref="ds-1",
        protocol_ref="pr-1",
        manifest_sha256="a1b2c3d4e5f60708",
        summary={
            "title": "Descriptive Title",
            "name": "Nick",
            "label": "Lbl",
            "notes": "Human remark",
            "results": {"f1": 0.91},
            "actor": "alice",
            "operator": "bob",
            "lr": 1e-4,
            "seed": 42,
        },
    )
    ledger.record_batch(
        batch_id="b-noparams",
        plan_id="plan-sum",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref="ds-1",
        protocol_ref="pr-1",
        manifest_sha256="b1b2c3d4e5f60708",
        summary={"note": "Only descriptive note", "author": "carol"},
    )

    ex_zh = build_experiments_view(
        ledger,
        role="human_approver",
        lang="zh",
        compare_batch_ids=["b-rich", "b-noparams"],
        baseline_batch_id="b-rich",
    )
    by_id = {r["batch_id"]: r for r in ex_zh["runs"]}

    # Primary ID is batch_id; run_name carries explicit source
    assert by_id["b-rich"]["batch_id"] == "b-rich"
    assert by_id["b-rich"]["run_name"] == "Descriptive Title"
    assert by_id["b-rich"]["run_name_source"] == "summary.title"
    assert by_id["b-noparams"]["run_name"] == ""
    assert by_id["b-noparams"]["run_name_source"] == ""

    # Raw batch_summary preserved verbatim; descriptive/result/operator keys excluded from model_params
    assert by_id["b-rich"]["batch_summary"]["notes"] == "Human remark"
    assert by_id["b-rich"]["batch_summary"]["actor"] == "alice"
    assert by_id["b-rich"]["batch_summary"]["results"] == {"f1": 0.91}
    for forbidden_k in ("title", "name", "label", "notes", "results", "actor", "operator"):
        assert forbidden_k not in by_id["b-rich"]["model_params"]
    assert by_id["b-rich"]["model_params"] == {"lr": 1e-4, "seed": 42}

    # Empty model_params MUST NOT be flagged as missing ledger data
    assert by_id["b-noparams"]["model_params"] == {}
    assert "model_params" not in by_id["b-noparams"]["missing_fields"]
    comp = ex_zh["comparison"]
    assert "model_params" not in comp["missing_fields"].get("b-noparams", [])
    mp_row = next(r for r in comp["condition_diffs"] if r["key"] == "model_params_text")
    assert mp_row["label"] == "批次摘要（05）"

    ex_en = build_experiments_view(
        ledger,
        role="human_approver",
        lang="en",
        compare_batch_ids=["b-rich", "b-noparams"],
        baseline_batch_id="b-rich",
    )
    mp_row_en = next(r for r in ex_en["comparison"]["condition_diffs"] if r["key"] == "model_params_text")
    assert mp_row_en["label"] == "Batch Summary (05)"


def test_p1_2_shared_plan_linkage_parity_between_roadmap_and_experiments(tmp_path: Path) -> None:
    """P1-2: Roadmap & Experiments share ONE linkage classification across draft chains, missing parent, cycles, and approved ancestors."""
    ledger = init_project(
        tmp_path,
        project_name="Plan Linkage Parity",
        objective_summary="Verify shared plan linkage across views",
        plan_summary="4 plan-linkage edge cases",
        authority_mode="git_main_authority",
        lang="zh",
    )
    # Case 4: Approved plan + draft child derived from it -> BOTH linked!
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-approved",
            event_type="approve_experiment_plan",
            title="已批准方案",
            grant_scope="plan-approved",
            payload={
                "plan_id": "plan-approved",
                "title": "已批准方案",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"acc": {"min": 0.5}},
            },
        ),
    )
    def _draft(pid: str, title: str, derived_from: str | None = None) -> None:
        ledger.commit_event(
            event_type="plan_draft_upserted",
            actor="agent",
            payload={
                "plan_id": pid,
                "title": title,
                "derived_from": derived_from,
                "thresholds": {},
                "is_exploratory": True,
                "notes": "",
            },
        )

    _draft("draft-from-approved", "源自已批准的草稿", derived_from="plan-approved")
    # Case 1: Draft chain with NO approved ancestor -> BOTH unlinked!
    _draft("draft-root", "未批准草稿根")
    _draft("draft-child", "未批准草稿子项", derived_from="draft-root")
    # Case 2: Draft whose derived_from points to a nonexistent parent -> unlinked!
    _draft("draft-missing-parent", "缺父方案草稿", derived_from="plan-does-not-exist")
    # Case 3: Draft cycle (draft-cyc-a <-> draft-cyc-b) -> unlinked, no infinite recursion!
    _draft("draft-cyc-a", "循环草稿 A", derived_from="draft-cyc-b")
    _draft("draft-cyc-b", "循环草稿 B", derived_from="draft-cyc-a")

    all_pids = [
        "plan-approved",
        "draft-from-approved",
        "draft-root",
        "draft-child",
        "draft-missing-parent",
        "draft-cyc-a",
        "draft-cyc-b",
    ]
    for idx, pid in enumerate(all_pids, start=1):
        ledger.record_batch(
            batch_id=f"b-{pid}",
            plan_id=pid,
            execution_status="finished",
            verification_status="verified",
            config_version="cfg-1",
            dataset_ref="ds-1",
            protocol_ref="pr-1",
            manifest_sha256=f"{idx + 100:016x}",
        )

    rm = build_roadmap_view(ledger, role="human_approver", lang="zh")
    ex = build_experiments_view(ledger, role="human_approver", lang="zh")

    rm_linked = {n["plan_id"] for n in rm["nodes"] if n["kind"] == "plan_branch"}
    rm_unlinked = {u["plan_id"] for u in rm["unlinked"]["plans"]}
    ex_linked = {r["plan_id"] for r in ex["runs"] if not r["is_unlinked_route"]}
    ex_unlinked = {r["plan_id"] for r in ex["runs"] if r["is_unlinked_route"]}

    expected_linked = {"plan-approved", "draft-from-approved"}
    expected_unlinked = {"draft-root", "draft-child", "draft-missing-parent", "draft-cyc-a", "draft-cyc-b"}
    assert rm_linked == expected_linked
    assert rm_unlinked == expected_unlinked
    assert ex_linked == expected_linked
    assert ex_unlinked == expected_unlinked

    # Even unlinked drafts with known plan_id still trace back to 04 with record_id == plan_id!
    child_run = next(r for r in ex["runs"] if r["batch_id"] == "b-draft-child")
    assert child_run["plan_id"] == "draft-child"
    assert any(sr["doc_id"] == "04" and sr["record_id"] == "draft-child" for sr in child_run["source_refs"])


def test_p1_3_per_ledger_seq_replay_parity_against_core_projection(tmp_path: Path) -> None:
    """P1-3: Compare _replay_state_up_to against live core fetch_all_state() at every ledger_seq across all core event types."""
    from research_ledger.evidence_store import ROLE_ALLOWED_VISIBILITY
    from research_ledger.review import _replay_state_up_to

    ledger = init_project(
        tmp_path,
        project_name="Replay Parity Study",
        objective_summary="Initial objective",
        plan_summary="Initial plan",
        authority_mode="git_main_authority",
        lang="zh",
    )
    snapshots: dict[int, dict[str, Any]] = {}

    def _snap() -> None:
        st = ledger.fetch_all_state()
        snapshots[int(ledger.get_ledger_seq())] = st

    _snap()  # seq 1: project_initialized

    # Draft create + draft update (preserves version & derived_from)
    ledger.upsert_draft_plan(plan_id="plan-1", title="V1 Draft", dataset_ref="ds-0", protocol_ref="pr-0")
    _snap()
    ledger.upsert_draft_plan(plan_id="plan-1", title="V1 Draft Edited", notes="refined")
    _snap()

    # Approve plan-1
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-1",
            event_type="approve_experiment_plan",
            title="Plan 1 Approved",
            grant_scope="plan-1",
            payload={
                "plan_id": "plan-1",
                "title": "Plan 1 Approved",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"acc": {"min": 0.7}},
            },
        ),
    )
    _snap()

    # Activate dataset/protocol
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="freeze-1",
            event_type="activate_dataset_or_protocol",
            title="Freeze ds-1/pr-1",
            grant_scope="ds-1",
            payload={"dataset_ref": "ds-1", "protocol_ref": "pr-1"},
        ),
    )
    _snap()

    # Register public + restricted evidence
    ev_store = EvidenceStore(ledger)
    ev1 = tmp_path / "evidence" / "runs" / "ev1.json"
    ev1.write_text('{"v": 1}', encoding="utf-8")
    ev_store.register_file(source_path=ev1, evidence_id="ev-pub", visibility="public", summary={"batch_id": "b-1"})
    _snap()
    ev2 = tmp_path / "evidence" / "runs" / "ev2.json"
    ev2.write_text('{"v": 2, "secret": true}', encoding="utf-8")
    ev_store.register_file(source_path=ev2, evidence_id="ev-priv", visibility="blind_restricted", summary={"batch_id": "b-1"})
    _snap()

    # Batch create + update same batch_id (verifies upsert preserves recorded_at/config/dataset/protocol)
    ledger.record_batch(
        batch_id="b-1",
        plan_id="plan-1",
        execution_status="running",
        verification_status="pending_verify",
        config_version="cfg-1",
        dataset_ref="ds-1",
        protocol_ref="pr-1",
        manifest_sha256="1111222233334444",
        summary={"step": 1, "evidence_uris": ["ev://ev-pub"]},
    )
    _snap()
    ledger.record_batch(
        batch_id="b-1",
        plan_id="plan-1",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-1",
        dataset_ref="ds-1",
        protocol_ref="pr-1",
        manifest_sha256="1111222233334444",
        summary={"step": 2, "evidence_uris": ["ev://ev-pub"]},
    )
    _snap()

    # Claim create + 5-tuple upsert + derived claim + adjudication + downstream citation_hold cascade
    cl1 = ledger.record_claim(
        claim_id="clm-root",
        pool_id="main",
        comparison_id="cmp-1",
        metric_name="acc",
        evidence_version="ev://ev-pub",
        batch_id="b-1",
        value_text="80.0%",
        numeric_value=0.80,
    )
    _snap()
    # 5-tuple upsert with same value (updates timestamp/numeric cleanly)
    ledger.record_claim(
        claim_id="clm-root",
        pool_id="main",
        comparison_id="cmp-1",
        metric_name="acc",
        evidence_version="ev://ev-pub",
        batch_id="b-1",
        value_text="80.0%",
        numeric_value=0.80,
    )
    _snap()
    cl_child = ledger.record_claim(
        claim_id="clm-derived",
        pool_id="main",
        comparison_id="cmp-2",
        metric_name="delta_acc",
        evidence_version="ev://ev-pub",
        batch_id="b-1",
        value_text="+2.0%",
        numeric_value=0.02,
        derived_from_claim_ids=["clm-root"],
    )
    _snap()
    for cid in (cl1["claim_id"], cl_child["claim_id"]):
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{cid}",
                event_type="adjudicate_claim_status",
                title=f"Approve {cid}",
                grant_scope="main",
                payload={"claim_id": cid, "new_status": "citable", "summary": "verified"},
            ),
        )
        _snap()

    # Downgrade clm-root -> citation_hold cascades to clm-derived!
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="downgrade-root",
            event_type="adjudicate_claim_status",
            title="Hold clm-root",
            grant_scope="main",
            payload={"claim_id": "clm-root", "new_status": "citation_hold", "summary": "hold"},
        ),
    )
    _snap()

    # Open conflict via competing claim value + resolve conflict
    ledger.record_claim(
        claim_id="clm-conflict",
        pool_id="main",
        comparison_id="cmp-1",
        metric_name="acc",
        evidence_version="ev://ev-pub-v2",
        batch_id="b-1",
        value_text="85.0%",
        numeric_value=0.85,
    )
    _snap()
    open_cf = next(c for c in ledger.fetch_all_state()["conflicts"] if c["status"] == "open")
    ledger.commit_event(
        event_type="conflict_resolved",
        actor="pi-human",
        payload={
            "conflict_id": open_cf["conflict_id"],
            "status": "resolved",
            "resolution_note": "Keep original measurement",
        },
    )
    _snap()

    # Record failure, supersede plan-1 with plan-2, abandon plan-2, change objective
    ledger.commit_event(
        event_type="failure_recorded",
        actor="verifier",
        payload={
            "failure_id": "fail-1",
            "failure_kind": "below_threshold_pending_review",
            "batch_id": "b-1",
            "claim_id": "clm-root",
            "summary": "Below 0.85 goal",
            "attribution_status": "uninvestigated",
            "root_cause": "",
        },
    )
    _snap()
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-2",
            event_type="approve_experiment_plan",
            title="Plan 2 Superseding Plan 1",
            grant_scope="plan-2",
            payload={
                "plan_id": "plan-2",
                "title": "Plan 2 Superseding Plan 1",
                "supersedes_plan_id": "plan-1",
                "dataset_ref": "ds-1",
                "protocol_ref": "pr-1",
                "thresholds": {"acc": {"min": 0.75}},
            },
        ),
    )
    _snap()
    ledger.abandon_plan(plan_id="plan-2", reason="Switched approach", actor="pi-human")
    _snap()
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="obj-2",
            event_type="change_active_objective",
            title="Objective Pivot",
            grant_scope="project",
            payload={"objective_summary": "Updated objective", "plan_summary": "Updated plan"},
        ),
    )
    _snap()

    # Now replay EVERY captured ledger_seq from the final event log and assert strict parity!
    final_events = ledger.fetch_all_state()["events"]
    approver_vis = ROLE_ALLOWED_VISIBILITY["human_approver"]
    for seq, expected in sorted(snapshots.items()):
        replayed = _replay_state_up_to(final_events, seq, approver_vis)
        # Meta key fields
        for mk in ("project_name", "active_objective", "active_plan", "active_dataset", "active_protocol"):
            assert replayed["meta"].get(mk, "") == expected["meta"].get(mk, ""), f"meta.{mk} drift at seq={seq}"
        # Plans status & derived_from
        exp_plans = {p["plan_id"]: (p["status"], p["title"], p.get("derived_from") or "") for p in expected["plans"]}
        rep_plans = {p["plan_id"]: (p["status"], p["title"], p.get("derived_from") or "") for p in replayed["plans"].values()}
        assert rep_plans == exp_plans, f"plans drift at seq={seq}"
        # Batches status, recorded_at preservation & config
        exp_batches = {
            b["batch_id"]: (b["plan_id"], b["execution_status"], b["verification_status"], b["config_version"], b["recorded_at"])
            for b in expected["batches"]
        }
        rep_batches = {
            b["batch_id"]: (b["plan_id"], b["execution_status"], b["verification_status"], b["config_version"], b["recorded_at"])
            for b in replayed["batches"].values()
        }
        assert rep_batches == exp_batches, f"batches drift at seq={seq}"
        # Claims status & values (including downstream hold cascade!)
        exp_claims = {c["claim_id"]: (c["status"], c["value_text"], c["numeric_value"]) for c in expected["claims"]}
        rep_claims = {c["claim_id"]: (c["status"], c["value_text"], c["numeric_value"]) for c in replayed["claims"].values()}
        assert rep_claims == exp_claims, f"claims drift at seq={seq}"
        # Conflicts status
        exp_conf = {c["conflict_id"]: c["status"] for c in expected["conflicts"]}
        rep_conf = {c["conflict_id"]: c["status"] for c in replayed["conflicts"].values()}
        assert rep_conf == exp_conf, f"conflicts drift at seq={seq}"
        # Failures
        assert {f["failure_id"] for f in replayed["failures"].values()} == {f["failure_id"] for f in expected["failures"]}
        # Visible evidence
        assert {e["evidence_id"] for e in replayed["evidence"].values()} == {e["evidence_id"] for e in expected["evidence"]}

    # Verify role visibility during replay: agent MUST NOT see private evidence!
    tl_agent = build_timeline_replay_view(ledger, role="agent", lang="zh")
    assert all(e["evidence_id"] != "ev-priv" for e in tl_agent["state_at_seq"]["evidence"])
    tl_human = build_timeline_replay_view(ledger, role="human_approver", lang="zh")
    assert any(e["evidence_id"] == "ev-priv" for e in tl_human["state_at_seq"]["evidence"])


def test_p1_4_vocab_unknown_code_legacy_fallback_and_zh_en_mcp_parity(tmp_path: Path) -> None:
    """P1-4: Unknown codes stay raw+unrecognized; legacy vocab falls back ONLY for display_terms; ZH/EN & MCP parity."""
    from research_ledger.vocab import Vocabulary

    ledger = init_project(
        tmp_path,
        project_name="Vocab Alignment Study",
        objective_summary="Verify vocab & display_terms wiring",
        plan_summary="Single route",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-v",
            event_type="approve_experiment_plan",
            title="字典对齐方案",
            grant_scope="plan-v",
            payload={
                "plan_id": "plan-v",
                "title": "字典对齐方案",
                "dataset_ref": "ds-v",
                "protocol_ref": "pr-v",
                "thresholds": {"acc": {"min": 0.5}},
            },
        ),
    )
    ledger.record_batch(
        batch_id="b-v1",
        plan_id="plan-v",
        execution_status="interrupted",
        verification_status="pending_verify",
        config_version="cfg-1",
        dataset_ref="ds-v",
        protocol_ref="pr-v",
        manifest_sha256="abcdef0123456789",
    )

    # 1. Legacy project vocab without display_terms + custom project enum label
    raw_vocab = {
        "version": ledger.vocab.version,
        "languages": list(ledger.vocab.languages),
        "enums": json.loads(json.dumps(ledger.vocab.enums)),
    }
    raw_vocab["enums"]["execution_status"]["interrupted"] = {
        "zh": "项目自定义中断",
        "en": "Custom Interrupted",
    }
    orig_vocab = ledger.vocab
    try:
        ledger.vocab = Vocabulary(raw_vocab)
        ex_legacy_zh = build_experiments_view(ledger, role="human_approver", lang="zh")
        ex_legacy_en = build_experiments_view(ledger, role="human_approver", lang="en")
        # Project enum preserved!
        assert ex_legacy_zh["runs"][0]["execution_label"] == "项目自定义中断"
        assert ex_legacy_en["runs"][0]["execution_label"] == "Custom Interrupted"
        # display_terms fell back cleanly to packaged DEFAULT_VOCAB!
        assert ex_legacy_zh["runs"][0]["citation_summary_label"] == "无已登记结论"
        assert ex_legacy_en["runs"][0]["citation_summary_label"] == "No Registered Claims"
    finally:
        ledger.vocab = orig_vocab

    # 2. Unknown enum value in DB keeps raw value + unrecognized marker (never finished/passed!)
    with sqlite3.connect(ledger.db_path) as conn:
        conn.execute("UPDATE batches SET execution_status = 'legacy_paused' WHERE batch_id = 'b-v1'")
        conn.commit()
    ex_unk_zh = build_experiments_view(ledger, role="human_approver", lang="zh")
    ex_unk_en = build_experiments_view(ledger, role="human_approver", lang="en")
    assert ex_unk_zh["runs"][0]["execution_label"] == "legacy_paused（未识别）"
    assert ex_unk_en["runs"][0]["execution_label"] == "legacy_paused (unrecognized)"
    assert "结束" not in ex_unk_zh["runs"][0]["execution_label"]
    assert "Finished" not in ex_unk_en["runs"][0]["execution_label"]

    # Restore valid status for ZH/EN MCP parity check
    with sqlite3.connect(ledger.db_path) as conn:
        conn.execute("UPDATE batches SET execution_status = 'interrupted' WHERE batch_id = 'b-v1'")
        conn.commit()

    # 3. ZH vs EN parity across direct builders AND MCP review-only server
    for ui_lang, exp_exec, exp_noclaim in (
        ("zh", "中断待续", "无已登记结论"),
        ("en", "Interrupted", "No Registered Claims"),
    ):
        mcp_srv = LedgerMCPServer(ledger, mode="review-only", default_role="human_approver", lang=ui_lang)
        rm_mcp = mcp_srv.call_tool("review_roadmap", {})
        ex_mcp = mcp_srv.call_tool("review_experiments", {})
        tl_mcp = mcp_srv.call_tool("review_timeline", {})
        assert rm_mcp["lang"] == ui_lang and ex_mcp["lang"] == ui_lang and tl_mcp["lang"] == ui_lang
        assert ex_mcp["runs"][0]["execution_label"] == exp_exec
        assert ex_mcp["runs"][0]["citation_summary_label"] == exp_noclaim
        assert rm_mcp["nodes"][0]["kind_label"] == ledger.vocab.display_label("review_node", "root_objective", lang=ui_lang)
        assert tl_mcp["timeline_nodes"][0]["type_label"] == ledger.vocab.display_label("review_milestone", "project_initialized", lang=ui_lang)


def test_section5_personal_dev_profile_safety_and_notice(tmp_path: Path) -> None:
    """Section 5: personal-dev profile resolves source_refs strictly via profile.doc_by_id, never fabricates 02/03, and emits profile_notice."""
    ledger = init_project(
        tmp_path,
        project_name="Personal Dev App",
        objective_summary="Build personal CLI tool",
        plan_summary="Sprint 1",
        profile_name="personal-dev",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-dev",
            event_type="approve_experiment_plan",
            title="CLI 重构计划",
            grant_scope="plan-dev",
            payload={"plan_id": "plan-dev", "title": "CLI 重构计划", "is_exploratory": True},
        ),
    )
    ledger.record_batch(
        batch_id="b-dev1",
        plan_id="plan-dev",
        execution_status="finished",
        verification_status="verified",
        config_version="v0.1",
        manifest_sha256="1234567890abcdef",
    )

    valid_doc_ids = {d.id for d in ledger.profile.documents}
    assert "02" not in valid_doc_ids and "03" not in valid_doc_ids

    def _collect_all_doc_ids(obj: Any) -> set[str]:
        found: set[str] = set()
        if isinstance(obj, dict):
            if obj.get("kind") == "doc" and obj.get("doc_id"):
                found.add(str(obj["doc_id"]))
            for v in obj.values():
                found.update(_collect_all_doc_ids(v))
        elif isinstance(obj, list):
            for it in obj:
                found.update(_collect_all_doc_ids(it))
        return found

    for ui_lang in ("zh", "en"):
        rm = build_roadmap_view(ledger, role="human_approver", lang=ui_lang)
        ex = build_experiments_view(ledger, role="human_approver", lang=ui_lang)
        tl = build_timeline_replay_view(ledger, role="human_approver", lang=ui_lang)
        for view in (rm, ex, tl):
            assert view["profile_name"] == "personal-dev"
            assert view["profile_supported"] is False
            assert view["profile_notice"] != ""
            referenced_ids = _collect_all_doc_ids(view)
            assert referenced_ids <= valid_doc_ids
            assert "02" not in referenced_ids and "03" not in referenced_ids


def test_section5_sparse_records_ambiguous_pct_and_visibility_boundary(tmp_path: Path) -> None:
    """Section 5: Evidence-only, non-numeric, no-claims, missing-plan, ambiguous % scale, visibility boundary, and zero writes."""
    ledger = init_project(
        tmp_path,
        project_name="Sparse & Visibility Study",
        objective_summary="Test sparse records and strict access control",
        plan_summary="Mixed sparse batches",
        authority_mode="git_main_authority",
        lang="zh",
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="plan-sp",
            event_type="approve_experiment_plan",
            title="稀疏与权限测试方案",
            grant_scope="plan-sp",
            payload={
                "plan_id": "plan-sp",
                "title": "稀疏与权限测试方案",
                "dataset_ref": "ds-sp",
                "protocol_ref": "pr-sp",
                "thresholds": {"m": {"min": 0.1}},
            },
        ),
    )
    ev_store = EvidenceStore(ledger)
    ev_pub = tmp_path / "evidence" / "runs" / "pub.json"
    ev_pub.write_text('{"public": true}', encoding="utf-8")
    ev_store.register_file(source_path=ev_pub, evidence_id="ev-pub", visibility="public", summary={})
    ev_secret = tmp_path / "evidence" / "runs" / "secret.json"
    ev_secret.write_text('{"secret_payload": "TOP_SECRET_VALUE"}', encoding="utf-8")
    ev_store.register_file(
        source_path=ev_secret,
        evidence_id="ev-secret",
        visibility="blind_restricted",
        summary={"batch_id": "b-restricted-ev"},
    )

    # 1. Evidence-only batch (no claims, no dataset/protocol)
    ledger.record_batch(
        batch_id="b-ev-only",
        plan_id="plan-sp",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-ev",
        manifest_sha256="aaaa000011112222",
        summary={"evidence_uris": ["ev://ev-pub"]},
    )
    # 2. Missing-plan batch (references unregistered plan_id)
    ledger.record_batch(
        batch_id="b-no-plan",
        plan_id="plan-unregistered",
        execution_status="finished",
        verification_status="pending_verify",
        config_version="cfg-np",
        manifest_sha256="bbbb000011112222",
    )
    # 3. Non-numeric claim + ambiguous % scale claims (0.5% with 0.005 vs 0.5% with 0.5)
    for idx, bid in enumerate(("b-pct-ratio", "b-pct-direct", "b-non-num"), start=1):
        ledger.record_batch(
            batch_id=bid,
            plan_id="plan-sp",
            execution_status="finished",
            verification_status="verified",
            config_version="cfg-1",
            dataset_ref="ds-sp",
            protocol_ref="pr-sp",
            manifest_sha256=f"cccc00001111222{idx}",
            summary={"evidence_uris": ["ev://ev-pub"]},
        )
    for cid, bid, mname, vtxt, nval in (
        ("clm-pct-r", "b-pct-ratio", "err_rate", "0.5%", 0.005),
        ("clm-pct-d", "b-pct-direct", "err_rate", "0.5%", 0.5),
        ("clm-qual-1", "b-pct-ratio", "qual_check", "PASS (no artifacts)", None),
        ("clm-qual-2", "b-non-num", "qual_check", "PASS (verified)", None),
    ):
        cl = ledger.record_claim(
            claim_id=cid,
            pool_id="sp",
            comparison_id="cmp-sp",
            metric_name=mname,
            evidence_version="ev://ev-pub",
            batch_id=bid,
            value_text=vtxt,
            numeric_value=nval,
        )
        _approve_proposal(
            ledger,
            ledger.submit_gated_change(
                topic_key=f"adj-{cid}",
                event_type="adjudicate_claim_status",
                title=f"Approve {cid}",
                grant_scope="sp",
                payload={"claim_id": cl["claim_id"], "new_status": "citable", "summary": "ok"},
            ),
        )
    # 4. Restricted-evidence batch
    ledger.record_batch(
        batch_id="b-restricted-ev",
        plan_id="plan-sp",
        execution_status="finished",
        verification_status="verified",
        config_version="cfg-r",
        dataset_ref="ds-sp",
        protocol_ref="pr-sp",
        manifest_sha256="dddd000011112222",
        summary={"evidence_uris": ["ev://ev-secret"]},
    )
    cl_sec = ledger.record_claim(
        claim_id="clm-sec",
        pool_id="sp",
        comparison_id="cmp-sec",
        metric_name="priv_score",
        evidence_version="ev://ev-secret",
        batch_id="b-restricted-ev",
        value_text="91.0%",
        numeric_value=0.91,
    )
    _approve_proposal(
        ledger,
        ledger.submit_gated_change(
            topic_key="adj-clm-sec",
            event_type="adjudicate_claim_status",
            title="Approve clm-sec",
            grant_scope="sp",
            payload={"claim_id": cl_sec["claim_id"], "new_status": "citable", "summary": "ok"},
        ),
    )

    # Snapshot disk state BEFORE all read-only review calls (zero-write verification!)
    seq_before = ledger.get_ledger_seq()
    docs_before = {
        p.name: p.read_bytes()
        for p in sorted(tmp_path.glob("*.md"))
    }
    events_dir = tmp_path / ".research_ledger" / "events"
    event_files_before = (
        {p.name: p.read_bytes() for p in sorted(events_dir.glob("*"))}
        if events_dir.exists()
        else {}
    )

    # Query as `agent` (cannot view `private` evidence) vs `human_approver`
    ex_agent = build_experiments_view(
        ledger,
        role="agent",
        lang="zh",
        compare_batch_ids=["b-pct-ratio", "b-pct-direct", "b-non-num"],
        baseline_batch_id="b-pct-ratio",
    )
    by_id_agent = {r["batch_id"]: r for r in ex_agent["runs"]}

    # Evidence-only batch preserved, no_claims
    assert by_id_agent["b-ev-only"]["citation_summary_code"] == "no_claims"
    assert len(by_id_agent["b-ev-only"]["evidence"]) == 1

    # Missing-plan batch preserved cleanly (core record_batch auto-creates an unlinked draft stub)
    assert by_id_agent["b-no-plan"]["is_unlinked_route"] is True
    assert by_id_agent["b-no-plan"]["plan_status"] == "draft"
    assert by_id_agent["b-no-plan"]["plan_status_label"] == "草稿"

    # Ambiguous % scale (0.5% w/ 0.005 vs 0.5% w/ 0.5) & non-numeric claim BOTH refuse delta!
    err_row = next(m for m in ex_agent["comparison"]["metric_rows"] if m["metric_name"] == "err_rate")
    assert err_row["deltas"]["b-pct-direct"]["comparable"] is False
    assert err_row["cells"]["b-pct-ratio"][0]["value_text"] == "0.5%"
    assert err_row["cells"]["b-pct-direct"][0]["value_text"] == "0.5%"
    qual_row = next(m for m in ex_agent["comparison"]["metric_rows"] if m["metric_name"] == "qual_check")
    assert qual_row["deltas"]["b-non-num"]["comparable"] is False
    assert qual_row["cells"]["b-non-num"][0]["value_text"] == "PASS (verified)"

    # Visibility boundary: agent hides private evidence, distinguishes restricted vs missing, and cannot read_traceable_source!
    r_sec_agent = by_id_agent["b-restricted-ev"]
    assert r_sec_agent["evidence"] == []
    assert r_sec_agent["hidden_evidence_count"] == 1
    assert "权限" in r_sec_agent["evidence_access_notice"]
    assert "evidence" not in r_sec_agent["missing_fields"]
    assert "ev-secret" not in json.dumps(r_sec_agent, ensure_ascii=False)
    assert "TOP_SECRET_VALUE" not in json.dumps(r_sec_agent, ensure_ascii=False)
    with pytest.raises(PermissionDeniedError):
        read_traceable_source(ledger, role="agent", evidence_ref="ev://ev-secret")

    # human_approver CAN view private evidence
    ex_human = build_experiments_view(ledger, role="human_approver", lang="zh")
    r_sec_human = next(r for r in ex_human["runs"] if r["batch_id"] == "b-restricted-ev")
    assert len(r_sec_human["evidence"]) == 1 and r_sec_human["evidence"][0]["evidence_id"] == "ev-secret"
    assert r_sec_human["hidden_evidence_count"] == 0
    src_ok = read_traceable_source(ledger, role="human_approver", evidence_ref="ev://ev-secret")
    assert "TOP_SECRET_VALUE" in src_ok["content"]

    # Also invoke roadmap & timeline
    build_roadmap_view(ledger, role="agent", lang="zh")
    build_timeline_replay_view(ledger, role="agent", lang="zh")

    # Verify ZERO writes to ledger_seq, 00~08 docs, and event files!
    assert ledger.get_ledger_seq() == seq_before
    docs_after = {p.name: p.read_bytes() for p in sorted(tmp_path.glob("*.md"))}
    assert docs_after == docs_before
    event_files_after = (
        {p.name: p.read_bytes() for p in sorted(events_dir.glob("*"))}
        if events_dir.exists()
        else {}
    )
    assert event_files_after == event_files_before


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_timeline_matches_markdown_without_linking_drafts(tmp_path: Path, lang: str) -> None:
    from research_ledger.render import render_timeline

    ledger = init_project(tmp_path / lang, project_name="Timeline", objective_summary="O",
                          plan_summary="P", authority_mode="git_main_authority", lang=lang)
    ledger.upsert_draft_plan(plan_id="draft", title="Trial", is_exploratory=True)
    ledger.record_batch(batch_id="trial-1", plan_id="draft", execution_status="interrupted",
                        verification_status="pending_verify", manifest_sha256="a" * 64,
                        summary={"note": "not a decision"})
    ledger.append_history_backfill(doc_id="03", title="Origin", body="Example", source_ref="doc")
    ledger.abandon_plan(plan_id="draft", reason="End of trial")
    view = build_timeline_replay_view(ledger, role="agent", lang=lang, at_seq=3)
    nodes = view["timeline_nodes"]
    seqs = [int(n) for n in re.findall(r"^\| (\d+) \|", render_timeline(ledger), re.M)]
    assert seqs == [n["ledger_seq"] for n in nodes] == [1, 3, 4, 5]
    assert [n["event_type"] for n in nodes[1:]] == ["batch_recorded", "history_backfill", "plan_abandoned"]
    sel = view["selected_node"]
    assert sel["title"] == "trial-1" and not sel["rationale_missing"]
    assert ledger.vocab.label("execution_status", "interrupted", lang=lang) in sel["record_summary"]
    assert [r["doc_id"] for r in sel["source_refs"]] == ["05", "TIMELINE"]
    assert build_roadmap_view(ledger)["unlinked"]["plans"][0]["plan_id"] == "draft"
