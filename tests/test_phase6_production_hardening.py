"""Phase 6 Production-Readiness Acceptance Tests covering all 5 pre-migration audit gaps:
1. Remote HTTP mandatory auth & server-verified HMAC approval receipts (blocking forged receipts)
2. Immutable content-pinned evidence versioning (local_only -> hosted_available & @vN branching)
3. Scoped, visibility-filtered, ev://-resolved, atomically published review pack export
4. Git `main` first-parent commit history authoritative ordering & unmerged branch isolation
5. Real two-machine HTTP auto-reconcile & >20MB streaming evidence push
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from research_ledger import (
    AuthenticationError,
    EvidenceSecurityError,
    LedgerError,
    PermissionDeniedError,
    PrerequisiteError,
    ResearchLedger,
)
from research_ledger.auth import (
    get_or_create_approval_secret,
    init_auth_tokens,
    load_token_to_role_map,
    sign_approval_receipt,
)
from research_ledger.cli import main as cli_main
from research_ledger.evidence_store import EvidenceStore
from research_ledger.exporter import export_review_pack
from research_ledger.hashing import canonical_sha256, file_sha256, proposal_content_sha256
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.remote import RemoteMCPClient


def _start_http_server(ledger: ResearchLedger, root: Path):
    tokens = init_auth_tokens(root)
    srv = LedgerMCPServer(ledger, role_tokens=load_token_to_role_map(root), default_role="agent")
    httpd = srv.build_http_server(host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return srv, httpd, f"http://127.0.0.1:{port}/mcp", tokens


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed:\nSTDOUT:{res.stdout}\nSTDERR:{res.stderr}"
    return res


def test_gap1_remote_http_mandatory_auth_and_forged_approval_receipt_blocked(tmp_path: Path) -> None:
    """Gap 1: Remote HTTP rejects missing/invalid tokens with 401; forged receipts are rejected with 403 while genuine ones reuse cleanly."""
    ledger = init_project(
        tmp_path,
        project_name="Auth & Receipt Verification",
        objective_summary="Verify server-side auth and HMAC receipt validation",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )
    srv, httpd, url, tokens = _start_http_server(ledger, tmp_path)
    try:
        # 1a. Missing Authorization header -> HTTP 401 (never falls back to default agent role)
        req_no_auth = urllib.request.Request(
            url,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_no_auth:
            urllib.request.urlopen(req_no_auth, timeout=5)
        assert exc_no_auth.value.code == 401

        # 1b. Invalid Bearer token -> HTTP 401
        req_bad_tok = urllib.request.Request(
            url,
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer forged-token"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_bad_tok:
            urllib.request.urlopen(req_bad_tok, timeout=5)
        assert exc_bad_tok.value.code == 401

        # 1c. Cross-role session hijacking rejected with HTTP 403
        with RemoteMCPClient(url, bearer_token=tokens["agent"]) as agent_client:
            hijack_req = urllib.request.Request(
                url,
                data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {tokens['human_approver']}",
                    "Mcp-Session-Id": agent_client.session_id or "",
                },
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc_hijack:
                urllib.request.urlopen(hijack_req, timeout=5)
            assert exc_hijack.value.code == 403

            # 1d. Rogue agent crafts a forged approval_receipt with exact content_sha256 & legacy unkeyed sha256 signature -> MUST 403!
            payload = {"dataset_ref": "suite-forged@v9", "summary": "Sneaky bypass attempt"}
            title = "Forged Dataset Freeze"
            scope = "suite-forged"
            csha = proposal_content_sha256(
                event_type="activate_dataset_or_protocol",
                title=title,
                grant_scope=scope,
                payload=payload,
            )
            forged_receipt = {
                "receipt_id": "rcpt-forged123456",
                "proposal_id": "prop-fake",
                "proposal_revision": 1,
                "content_sha256": csha,
                "grant_scope": scope,
                "approver_id": "pi",
                "approved_at": "2026-06-01T00:00:00+00:00",
                "verification_source": "local_tui",
                "signature": canonical_sha256(
                    {
                        "proposal_id": "prop-fake",
                        "content_sha256": csha,
                        "grant_scope": scope,
                        "approver_id": "pi",
                        "verification_source": "local_tui",
                    }
                ),
            }
            with pytest.raises(PermissionDeniedError):
                agent_client.call_tool(
                    "propose_gated_change",
                    {
                        "topic_key": "forged-freeze",
                        "event_type": "activate_dataset_or_protocol",
                        "title": title,
                        "grant_scope": scope,
                        "payload": payload,
                        "approval_receipt": forged_receipt,
                    },
                )
            assert ledger.get_meta_snapshot()["active_dataset"] == ""

            # 1e. Genuine human approval issues HMAC-signed receipt -> direct reuse works, tampered copy fails!
            prop = agent_client.call_tool(
                "propose_gated_change",
                {
                    "topic_key": "real-freeze",
                    "event_type": "activate_dataset_or_protocol",
                    "title": "Legitimate Freeze",
                    "grant_scope": "suite-real",
                    "payload": {"dataset_ref": "suite-real@v1"},
                },
            )
            with RemoteMCPClient(url, bearer_token=tokens["human_approver"]) as human_client:
                approved = human_client.call_tool(
                    "approve_proposal",
                    {
                        "proposal_id": prop["proposal_id"],
                        "expected_content_sha256": prop["content_sha256"],
                        "approver_id": "pi-verified",
                    },
                )
            receipt = approved["receipt"]
            assert receipt["signature"].startswith("hmac-sha256:")

            # Tampering with approver_id on genuine receipt -> 403!
            tampered = {**receipt, "approver_id": "impostor"}
            with pytest.raises(PermissionDeniedError):
                agent_client.call_tool(
                    "propose_gated_change",
                    {
                        "topic_key": "real-freeze-tampered",
                        "event_type": "activate_dataset_or_protocol",
                        "title": "Legitimate Freeze",
                        "grant_scope": "suite-real",
                        "payload": {"dataset_ref": "suite-real@v1"},
                        "approval_receipt": tampered,
                    },
                )

            # Unmodified genuine receipt -> direct sync succeeds ("approve once")!
            reused = agent_client.call_tool(
                "propose_gated_change",
                {
                    "topic_key": "real-freeze-reuse",
                    "event_type": "activate_dataset_or_protocol",
                    "title": "Legitimate Freeze",
                    "grant_scope": "suite-real",
                    "payload": {"dataset_ref": "suite-real@v1"},
                    "approval_receipt": receipt,
                },
            )
            assert reused["mode"] == "direct_sync_committed"

            # Independently server-signed HMAC receipt (not yet in DB) -> accepted!
            oob_payload = {"protocol_ref": "proto-hmac@v2"}
            oob_sha = proposal_content_sha256(
                event_type="activate_dataset_or_protocol",
                title="OOB Signed Protocol",
                grant_scope="suite-real",
                payload=oob_payload,
            )
            secret = get_or_create_approval_secret(tmp_path)
            oob_receipt = {
                "receipt_id": "rcpt-oob-signed01",
                "proposal_id": None,
                "proposal_revision": 1,
                "content_sha256": oob_sha,
                "grant_scope": "suite-real",
                "approver_id": "pi-signed",
                "approved_at": "2026-06-01T10:00:00+00:00",
                "verification_source": "git_signed_approval",
            }
            oob_receipt["signature"] = sign_approval_receipt(oob_receipt, secret)
            oob_res = agent_client.call_tool(
                "propose_gated_change",
                {
                    "topic_key": "oob-proto",
                    "event_type": "activate_dataset_or_protocol",
                    "title": "OOB Signed Protocol",
                    "grant_scope": "suite-real",
                    "payload": oob_payload,
                    "approval_receipt": oob_receipt,
                },
            )
            assert oob_res["mode"] == "direct_sync_committed"
            assert ledger.get_meta_snapshot()["active_protocol"] == "proto-hmac@v2"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_gap2_evidence_id_pinned_to_immutable_content_version(tmp_path: Path) -> None:
    """Gap 2: Existing ev:// IDs cannot be overwritten with different bytes; content changes mint @vN while keeping old refs immutable."""
    ledger = init_project(
        tmp_path,
        project_name="Immutable Evidence Versioning",
        objective_summary="Pin ev:// refs to immutable SHA-256 content",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )
    store = EvidenceStore(ledger)

    f_v1 = tmp_path / "metrics_v1.json"
    f_v1.write_text('{"recall": "41/50"}', encoding="utf-8")
    f_v2 = tmp_path / "metrics_v2.json"
    f_v2.write_text('{"recall": "42/50"}', encoding="utf-8")

    r1 = store.register_file(source_path=f_v1, evidence_id="alpha-metrics", visibility="public")
    assert r1["evidence_id"] == "alpha-metrics"
    assert r1["version"] == 1
    assert r1["sha256"] == file_sha256(f_v1)

    # Attempting to overwrite alpha-metrics with different bytes MUST fail by default
    with pytest.raises(EvidenceSecurityError, match="已固定到 SHA-256"):
        store.register_file(source_path=f_v2, evidence_id="alpha-metrics", visibility="public")

    # Attempting to change visibility on same content MUST fail
    with pytest.raises(EvidenceSecurityError, match="可见性已固定"):
        store.register_file(source_path=f_v1, evidence_id="alpha-metrics", visibility="holdout_isolated")

    # Direct low-level event overwrite MUST also fail at DB projection layer
    with pytest.raises(EvidenceSecurityError, match="禁止覆写"):
        ledger.commit_event(
            event_type="evidence_registered",
            actor="rogue",
            payload={
                "evidence_id": "alpha-metrics",
                "uri": "ev://alpha-metrics",
                "sha256": file_sha256(f_v2),
                "size_bytes": f_v2.stat().st_size,
                "visibility": "public",
                "availability": "hosted_available",
                "source_host": "host-x",
                "summary": {},
            },
            idempotency_key="rogue-overwrite-1",
        )

    # Explicit new_version registers alpha-metrics@v2 while preserving ev://alpha-metrics (v1) unchanged!
    r2 = store.register_file(
        source_path=f_v2,
        evidence_id="alpha-metrics",
        visibility="public",
        on_content_change="new_version",
    )
    assert r2["evidence_id"] == "alpha-metrics@v2"
    assert r2["uri"] == "ev://alpha-metrics@v2"
    assert r2["logical_key"] == "alpha-metrics"
    assert r2["version"] == 2
    assert r2["supersedes_evidence_id"] == "alpha-metrics"

    # Both v1 and v2 remain readable and pinned to their exact original bytes
    s1 = store.read_evidence_slice(evidence_ref="ev://alpha-metrics")
    s2 = store.read_evidence_slice(evidence_ref="ev://alpha-metrics@v2")
    assert "41/50" in s1["content"] and s1["sha256"] == r1["sha256"]
    assert "42/50" in s2["content"] and s2["sha256"] == r2["sha256"]

    # Pinned @sha256:<prefix> read succeeds on matching digest and fails on mismatch
    s1_pinned = store.read_evidence_slice(evidence_ref=f"ev://alpha-metrics@sha256:{r1['sha256'][:12]}")
    assert "41/50" in s1_pinned["content"]
    with pytest.raises(EvidenceSecurityError, match="摘要不匹配"):
        store.read_evidence_slice(evidence_ref=f"ev://alpha-metrics@sha256:{r2['sha256'][:12]}")

    # Same version local_only -> hosted_available promotion works cleanly
    f_heavy = tmp_path / "heavy_v1.jsonl"
    f_heavy.write_bytes(b'{"turn": 1}\n')
    heavy_sha = file_sha256(f_heavy)
    loc = store.register_local_only(
        evidence_id="heavy-trace",
        filename="heavy_v1.jsonl",
        size_bytes=f_heavy.stat().st_size,
        sha256_hex=heavy_sha,
        visibility="public",
        summary={"rows": 1},
    )
    assert loc["availability"] == "local_only"
    promoted = store.push_local_evidence(evidence_id="heavy-trace", source_path=f_heavy)
    assert promoted["evidence_id"] == "heavy-trace"
    assert promoted["version"] == 1
    assert promoted["availability"] == "hosted_available"
    assert store.read_evidence_slice(evidence_ref="ev://heavy-trace")["content"] == '{"turn": 1}\n'


def test_gap3_scoped_visibility_filtered_export_ev_resolution_and_atomic_publish(tmp_path: Path) -> None:
    """Gap 3: Exporter packages only allowed-visibility in-scope artifacts from store, validates ev:// links, and never destroys prior output on failure."""
    ledger = init_project(
        tmp_path,
        project_name="Scoped Export Hygiene",
        objective_summary="Zero holdout/blind leaks + verified hosted artifacts + atomic publish",
        plan_summary="Suite A & Suite B",
        authority_mode="mcp_server_authority",
    )
    store = EvidenceStore(ledger)

    # Hosted artifact that does NOT live under workspace evidence/ (e.g. uploaded from remote Laptop A)
    external_src = tmp_path.parent / f"external_hosted_{tmp_path.name}.json"
    external_src.write_text('{"suite": "suite-a", "recall": "45/50"}', encoding="utf-8")
    try:
        pub_a = store.register_file(
            source_path=external_src,
            evidence_id="ev-suite-a-hosted",
            visibility="public",
            summary={"pool_id": "suite-a", "batch_id": "sa-b1", "filename": "suite_a_summary.json"},
        )
    finally:
        external_src.unlink(missing_ok=True)

    # Out-of-scope public Suite B artifact
    f_b = tmp_path / "evidence" / "runs" / "sb_summary.json"
    f_b.write_text('{"suite": "suite-b"}', encoding="utf-8")
    store.register_file(
        source_path=f_b,
        evidence_id="ev-suite-b-pub",
        visibility="public",
        summary={"pool_id": "suite-b", "batch_id": "sb-b1"},
    )

    # Isolated holdout & blind materials sitting inside workspace evidence/
    f_holdout = tmp_path / "evidence" / "holdout_ground_truth.json"
    f_holdout.write_text('{"secret_label": "HOLDOUT_ANSWER"}', encoding="utf-8")
    store.register_file(source_path=f_holdout, evidence_id="ev-holdout-gt", visibility="holdout_isolated")

    f_blind = tmp_path / "evidence" / "blind_case_01.md"
    f_blind.write_text("Blind review material", encoding="utf-8")
    store.register_file(source_path=f_blind, evidence_id="ev-blind-01", visibility="blind_restricted")

    # Unregistered scratch file inside evidence/
    (tmp_path / "evidence" / "unregistered_scratch.txt").write_text("DO NOT EXPORT", encoding="utf-8")

    # Record Suite A batch & claim referencing ev://ev-suite-a-hosted
    ledger.record_batch(
        batch_id="sa-b1",
        plan_id="plan-a",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="1111222233334444",
    )
    ledger.record_claim(
        pool_id="suite-a",
        comparison_id="method-a",
        metric_name="recall",
        evidence_version="ev://ev-suite-a-hosted",
        batch_id="sa-b1",
        value_text="45/50",
        numeric_value=0.90,
    )

    # Reference the hosted artifact via ev:// link in doc 02
    doc02 = tmp_path / "02-相关文献.md"
    doc02.write_text("# 相关文献\n\n参见 [Suite A 摘要](ev://ev-suite-a-hosted)\n", encoding="utf-8")

    out_dir = tmp_path / "review_pack_sa"
    res = export_review_pack(ledger, out_dir, scope_pools=["suite-a"], mode="formal")
    assert res["evidence_count"] == 1
    manifest = json.loads((out_dir / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8"))
    assert [e["evidence_id"] for e in manifest["evidence_manifest"]] == ["ev-suite-a-hosted"]

    # Hosted artifact from artifact_store IS packaged and byte-verified!
    packed_art = out_dir / manifest["evidence_manifest"][0]["pack_path"]
    assert packed_art.exists()
    assert file_sha256(packed_art) == pub_a["sha256"]

    # ZERO leaks of holdout, blind, unregistered scratch, or out-of-scope Suite B!
    all_pack_paths = set(manifest["files"].keys())
    assert not any("holdout" in p for p in all_pack_paths)
    assert not any("blind" in p for p in all_pack_paths)
    assert not any("unregistered_scratch" in p for p in all_pack_paths)
    assert not any("sb_summary" in p for p in all_pack_paths)

    readme_pack = (out_dir / "README.md").read_text(encoding="utf-8")
    assert "ev-suite-a-hosted" in readme_pack
    assert "ev-holdout-gt" not in readme_pack
    assert "ev-blind-01" not in readme_pack

    # Atomic publish check 1: broken ev:// link fails export WITHOUT destroying pre-existing out_dir!
    sentinel_manifest = (out_dir / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8")
    doc02.write_text("# 相关文献\n\n坏链：[missing](ev://non-existent-id)\n", encoding="utf-8")
    with pytest.raises(LedgerError, match="未登记 ev://"):
        export_review_pack(ledger, out_dir, scope_pools=["suite-a"], mode="formal")
    assert out_dir.exists()
    assert (out_dir / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8") == sentinel_manifest

    # Atomic publish check 2: linking to holdout_isolated evidence in a public export MUST fail & preserve out_dir!
    doc02.write_text("# 相关文献\n\n泄密：[gt](ev://ev-holdout-gt)\n", encoding="utf-8")
    with pytest.raises(EvidenceSecurityError, match="隔离证据引用"):
        export_review_pack(ledger, out_dir, scope_pools=["suite-a"], mode="formal")
    assert (out_dir / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8") == sentinel_manifest

    # No leftover staging directories
    leftovers = [p for p in tmp_path.iterdir() if ".staging-" in p.name or ".backup-" in p.name]
    assert leftovers == []


def test_gap4_git_main_commit_history_authority_ordering_and_branch_isolation(tmp_path: Path) -> None:
    """Gap 4: Git rebuild uses `main` first-parent merge history; unmerged branch/working-tree events are excluded and later merges never reorder prior main events."""
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "tester@example.com")
    _git(tmp_path, "config", "user.name", "Research Tester")
    _git(tmp_path, "config", "commit.gpgsign", "false")

    ledger = init_project(
        tmp_path,
        project_name="Git Main Authority Test",
        objective_summary="Verify main merge-history ordering",
        plan_summary="Plan",
        authority_mode="git_main_authority",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "init project on main")

    # Create feature branch BEFORE adding batch-main-1 on main
    _git(tmp_path, "checkout", "-b", "feat-earlier-clock")
    ledger.commit_event(
        event_type="batch_recorded",
        actor="branch-agent",
        occurred_at="2026-06-01T08:00:00+00:00",  # EARLIER client clock!
        payload={
            "batch_id": "batch-branch-early",
            "plan_id": "plan-b",
            "execution_status": "finished",
            "verification_status": "verified",
            "manifest_sha256": "bbbb111122223333",
            "config_version": "v1",
            "summary": {},
        },
        idempotency_key="batch:branch-early",
    )
    _git(tmp_path, "add", ".research-lab/events")
    _git(tmp_path, "commit", "-m", "add earlier-clock event on feature branch")

    # Switch back to main and commit batch-main-1 with LATER client clock
    _git(tmp_path, "checkout", "main")
    ledger.rebuild_from_git_events(require_git_main=True)
    ledger.commit_event(
        event_type="batch_recorded",
        actor="main-agent",
        occurred_at="2026-06-01T12:00:00+00:00",  # LATER client clock!
        payload={
            "batch_id": "batch-main-first",
            "plan_id": "plan-a",
            "execution_status": "finished",
            "verification_status": "verified",
            "manifest_sha256": "aaaa111122223333",
            "config_version": "v1",
            "summary": {},
        },
        idempotency_key="batch:main-first",
    )
    _git(tmp_path, "add", ".research-lab/events")
    _git(tmp_path, "commit", "-m", "add later-clock event on main first")

    # Drop an uncommitted dirty event into working tree
    dirty_ev = {
        "event_id": "ev-dirty-uncommitted",
        "idempotency_key": "batch:dirty",
        "event_type": "batch_recorded",
        "actor": "dirty",
        "occurred_at": "2026-06-01T07:00:00+00:00",
        "recorded_at": "2026-06-01T07:00:00+00:00",
        "payload": {
            "batch_id": "batch-dirty",
            "plan_id": "plan-dirty",
            "execution_status": "finished",
            "verification_status": "verified",
            "manifest_sha256": "dddd111122223333",
            "config_version": "v1",
            "summary": {},
        },
        "parent_event_ids": [],
        "approval_receipt": None,
    }
    dirty_path = tmp_path / ".research-lab" / "events" / "20260601T070000_ev-dirty.json"
    dirty_path.write_text(json.dumps(dirty_ev), encoding="utf-8")

    # Rebuild BEFORE merging feature branch: must strictly reflect main only!
    reb_before = ledger.rebuild_from_git_events(require_git_main=True)
    assert reb_before["authority_source"] == "git_main_history"
    assert reb_before["git_ref"] == "refs/heads/main"
    assert any("ev-dirty.json" in p for p in reb_before["excluded_working_tree_events"])

    events_before = ledger.fetch_all_state()["events"]
    batches_before = {b["batch_id"] for b in ledger.fetch_all_state()["batches"]}
    assert "batch-main-first" in batches_before
    assert "batch-branch-early" not in batches_before
    assert "batch-dirty" not in batches_before
    seq_main_before = next(
        e["ledger_seq"]
        for e in events_before
        if e["event_type"] == "batch_recorded" and json.loads(e["payload_json"])["batch_id"] == "batch-main-first"
    )

    # Even when checked out on feature branch, rebuilding defaults to `main` so unmerged branch commits don't pollute!
    dirty_path.unlink()
    _git(tmp_path, "checkout", "feat-earlier-clock")
    reb_on_branch = ledger.rebuild_from_git_events(require_git_main=True)
    assert reb_on_branch["authority_source"] == "git_main_history"
    assert all(b["batch_id"] != "batch-branch-early" for b in ledger.fetch_all_state()["batches"])

    # Now merge feature branch into main (with --no-ff merge commit) and rebuild!
    _git(tmp_path, "checkout", "main")
    _git(tmp_path, "merge", "--no-ff", "feat-earlier-clock", "-m", "merge feat-earlier-clock into main")
    reb_after = ledger.rebuild_from_git_events(require_git_main=True)
    assert reb_after["authority_source"] == "git_main_history"

    events_after = ledger.fetch_all_state()["events"]
    seq_main_after = next(
        e["ledger_seq"]
        for e in events_after
        if e["event_type"] == "batch_recorded" and json.loads(e["payload_json"])["batch_id"] == "batch-main-first"
    )
    seq_branch_after = next(
        e["ledger_seq"]
        for e in events_after
        if e["event_type"] == "batch_recorded" and json.loads(e["payload_json"])["batch_id"] == "batch-branch-early"
    )

    # CRITICAL INVARIANT: earlier-clock branch event merged later gets a HIGHER seq and NEVER alters prior main seq!
    assert seq_main_after == seq_main_before
    assert seq_branch_after > seq_main_after


def test_gap5_real_two_machine_http_reconcile_and_over_20mb_streaming_push(tmp_path: Path) -> None:
    """Gap 5: Laptop A auto-reconciles over real HTTP (<=20MB auto-hosted, >20MB local_only) and pushes real 21MB raw file; Laptop B reads both remotely."""
    server_root = tmp_path / "central_server"
    laptop_a_root = tmp_path / "laptop_a"

    server_ledger = init_project(
        server_root,
        project_name="Central Multi-Laptop Ledger",
        objective_summary="Cross-machine live HTTP reconcile & >20MB push",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )
    init_project(
        laptop_a_root,
        project_name="Laptop A Local Runner",
        objective_summary="Runner cache",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )

    # Prepare a batch on Laptop A with both a small summary (<=20MB) and a REAL >20MB (21 MiB) raw file!
    run_dir = laptop_a_root / "evidence" / "runs" / "batch-net-01"
    run_dir.mkdir(parents=True, exist_ok=True)
    small_file = run_dir / "summary.json"
    small_file.write_text('{"batch": "batch-net-01", "recall": "46/50", "fp": "0/50"}\n', encoding="utf-8")

    heavy_file = run_dir / "raw_trace_21mb.jsonl"
    # Build a 21 MiB file (> 20 MiB auto-host cap) deterministically without excessive memory
    header_line = b'{"seq":0,"msg":"START_OF_21MB_TRACE"}\n'
    pad_line = (b'{"seq":1,"payload":"' + b"A" * 1000 + b'"}\n')  # 1024 bytes per line
    footer_line = b'{"seq":999999,"msg":"END_OF_21MB_TRACE"}\n'
    target_pad_lines = (21 * 1024 * 1024) // len(pad_line)  # 21,504 lines = 21 MiB
    with heavy_file.open("wb") as fh:
        fh.write(header_line)
        block = pad_line * 256  # 256 KiB chunk
        full_blocks, rem = divmod(target_pad_lines, 256)
        for _ in range(full_blocks):
            fh.write(block)
        if rem:
            fh.write(pad_line * rem)
        fh.write(footer_line)

    heavy_size = heavy_file.stat().st_size
    assert heavy_size > 20 * 1024 * 1024
    heavy_sha = file_sha256(heavy_file)

    (run_dir / "run_manifest.json").write_text(
        json.dumps(
            {
                "batch_id": "batch-net-01",
                "plan_id": "plan-net",
                "execution_status": "finished",
                "verification_status": "verified",
                "config_version": "cfg-net-v1",
            }
        ),
        encoding="utf-8",
    )

    _, httpd, url, tokens = _start_http_server(server_ledger, server_root)
    try:
        # 1. Laptop A runs `lab reconcile --remote <url> --token <agent>` over real HTTP
        rc_rec = cli_main(
            [
                "--root",
                str(laptop_a_root),
                "reconcile",
                "--remote",
                url,
                "--token",
                tokens["agent"],
                "--source-host",
                "laptop-A",
            ]
        )
        assert rc_rec == 0

        # Remote agent reconcile MUST record pending_verify (never blindly trust client-claimed verified)
        srv_batches = {b["batch_id"]: b for b in server_ledger.fetch_all_state()["batches"]}
        assert srv_batches["batch-net-01"]["verification_status"] == "pending_verify"
        assert json.loads(srv_batches["batch-net-01"]["summary_json"])["client_claimed_verification_status"] == "verified"

        # Agent attempting to self-mark verified directly via MCP record_batch -> 403 Forbidden!
        with RemoteMCPClient(url, bearer_token=tokens["agent"]) as laptop_a_mcp:
            with pytest.raises(PermissionDeniedError):
                laptop_a_mcp.call_tool(
                    "record_batch",
                    {
                        "batch_id": "batch-net-01",
                        "plan_id": "plan-net",
                        "execution_status": "finished",
                        "verification_status": "verified",
                        "manifest_sha256": "a1b2c3d4e5f60718",
                    },
                )

        # Export BEFORE pushing the 21 MiB raw file: hosted summary is verified=True, local_only stub is verified=False!
        pre_push_pack = tmp_path / "pack_before_push"
        export_review_pack(server_ledger, pre_push_pack, mode="formal")
        pre_manifest = json.loads((pre_push_pack / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8"))
        by_ev = {e["evidence_id"]: e for e in pre_manifest["evidence_manifest"]}
        assert by_ev["batch-net-01--summary.json"]["verified"] is True
        assert by_ev["batch-net-01--summary.json"]["verification_state"] == "artifact_sha256_verified"
        assert by_ev["batch-net-01--raw_trace_21mb.jsonl"]["verified"] is False
        assert by_ev["batch-net-01--raw_trace_21mb.jsonl"]["summary_included"] is True
        assert by_ev["batch-net-01--raw_trace_21mb.jsonl"]["artifact_included"] is False
        assert by_ev["batch-net-01--raw_trace_21mb.jsonl"]["verification_state"] == "summary_only_unverified"
        assert pre_manifest["unverified_local_only_evidence"] == ["batch-net-01--raw_trace_21mb.jsonl"]

        # Non-hex or too-short manifest_sha256 is rejected by record_batch
        with pytest.raises(PrerequisiteError, match="十六进制摘要"):
            server_ledger.record_batch(
                batch_id="bad-digest-batch",
                plan_id="plan-net",
                execution_status="finished",
                verification_status="pending_verify",
                manifest_sha256="not-a-hex-digest!",
            )

        # Independent evaluator role CAN promote batch to verified once checked
        with RemoteMCPClient(url, bearer_token=tokens["evaluator"]) as eval_client:
            eval_client.call_tool(
                "record_batch",
                {
                    "batch_id": "batch-net-01",
                    "plan_id": "plan-net",
                    "execution_status": "finished",
                    "verification_status": "verified",
                    "manifest_sha256": srv_batches["batch-net-01"]["manifest_sha256"],
                },
            )
        assert {b["batch_id"]: b for b in server_ledger.fetch_all_state()["batches"]}["batch-net-01"]["verification_status"] == "verified"

        # 2. Laptop B (pure remote HTTP client) immediately inspects batch & evidence
        with RemoteMCPClient(url, bearer_token=tokens["agent"]) as laptop_b:
            status_b = laptop_b.call_tool("get_current_status")
            assert "batch-net-01" in status_b["markdown_08"]

            ev_list = {i["evidence_id"]: i for i in laptop_b.call_tool("list_evidence")["items"]}
            assert "batch-net-01--summary.json" in ev_list
            assert "batch-net-01--raw_trace_21mb.jsonl" in ev_list
            assert ev_list["batch-net-01--summary.json"]["availability"] == "hosted_available"
            assert ev_list["batch-net-01--raw_trace_21mb.jsonl"]["availability"] == "local_only"

            # Laptop B reads small hosted summary immediately
            small_slice = laptop_b.call_tool(
                "read_evidence_slice",
                {"evidence_ref": "ev://batch-net-01--summary.json", "offset": 0, "limit": 4096},
            )
            assert small_slice["availability"] == "hosted_available"
            assert "46/50" in small_slice["content"]

            # Laptop B inspects >20MB trace -> gets local_only precomputed summary + laptop-A hint
            heavy_before = laptop_b.call_tool(
                "read_evidence_slice",
                {"evidence_ref": "ev://batch-net-01--raw_trace_21mb.jsonl", "offset": 0, "limit": 4096},
            )
            assert heavy_before["availability"] == "local_only"
            assert heavy_before["summary"]["size_bytes"] == heavy_size
            assert heavy_before["summary"]["line_count"] == target_pad_lines + 2
            assert "laptop-A" in heavy_before["notice"]

        # 3. Security checks on remote streaming push endpoint
        # 3a. blind_reviewer cannot push (403)
        blind_client = RemoteMCPClient(url, bearer_token=tokens["blind_reviewer"])
        with pytest.raises(PermissionDeniedError):
            blind_client.push_evidence_file(
                evidence_id="batch-net-01--raw_trace_21mb.jsonl", source_path=heavy_file
            )

        # 3b. Mismatched content hash is rejected (422 EvidenceSecurityError)
        wrong_file = laptop_a_root / "wrong.jsonl"
        wrong_file.write_bytes(b"tampered-bytes")
        agent_remote = RemoteMCPClient(url, bearer_token=tokens["agent"])
        with pytest.raises(EvidenceSecurityError):
            agent_remote.push_evidence_file(
                evidence_id="batch-net-01--raw_trace_21mb.jsonl", source_path=wrong_file
            )

        # 4. Laptop A pushes the REAL 21 MiB raw file over HTTP via `lab evidence push --remote`!
        rc_push = cli_main(
            [
                "--root",
                str(laptop_a_root),
                "evidence",
                "push",
                "batch-net-01--raw_trace_21mb.jsonl",
                str(heavy_file),
                "--remote",
                url,
                "--token",
                tokens["agent"],
            ]
        )
        assert rc_push == 0

        # 5. Laptop B now reads head & tail slices of the real 21 MiB file over HTTP!
        with RemoteMCPClient(url, bearer_token=tokens["agent"]) as laptop_b:
            head_slice = laptop_b.call_tool(
                "read_evidence_slice",
                {"evidence_ref": "ev://batch-net-01--raw_trace_21mb.jsonl", "offset": 0, "limit": 2048},
            )
            assert head_slice["availability"] == "hosted_available"
            assert head_slice["sha256"] == heavy_sha
            assert head_slice["total_bytes"] == heavy_size
            assert "START_OF_21MB_TRACE" in head_slice["content"]
            assert head_slice["has_more"] is True

            tail_offset = heavy_size - len(footer_line)
            tail_slice = laptop_b.call_tool(
                "read_evidence_slice",
                {"evidence_ref": "ev://batch-net-01--raw_trace_21mb.jsonl", "offset": tail_offset, "limit": 2048},
            )
            assert "END_OF_21MB_TRACE" in tail_slice["content"]
            assert tail_slice["has_more"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_examples_run_demo_end_to_end() -> None:
    """Ensure the 30-second CI demo script stays in sync with approval & export guardrails."""
    repo_root = Path(__file__).resolve().parent.parent
    res = subprocess.run(
        [sys.executable, str(repo_root / "examples" / "run_demo.py")],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert res.returncode == 0, f"run_demo.py failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "Demo Benchmark Study" in res.stdout
    assert "Personal Notes Sync CLI" in res.stdout
