"""Phase 3 Automated Acceptance Tests (MCP Auth 403, Cross-Machine Evidence, Outbox ACK, 5 Security Defenses)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from research_ledger import EvidenceSecurityError, PermissionDeniedError
from research_ledger.evidence_store import EvidenceStore
from research_ledger.hashing import bytes_sha256
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project

TOKENS = {
    "tok-agent": "agent",
    "tok-blind": "blind_reviewer",
    "tok-eval": "evaluator",
    "tok-human": "human_approver",
}


def _make_mcp(tmp_path: Path) -> tuple[LedgerMCPServer, Path]:
    ledger = init_project(
        tmp_path,
        project_name="跨客户端 MCP 实测",
        objective_summary="跨机器共享唯一台账与证据",
        plan_summary="MCP 服务端权威模式",
        authority_mode="mcp_server_authority",
    )
    return LedgerMCPServer(ledger, role_tokens=TOKENS, default_role="agent"), tmp_path


def test_phase3_agent_role_403_on_approve_even_ignoring_ui_visibility(tmp_path: Path) -> None:
    """Acceptance ①: agent role calling approve_proposal directly via JSON-RPC gets 403 Forbidden."""
    srv, _ = _make_mcp(tmp_path)

    # Agent creates a proposal
    resp_prop = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "propose_gated_change",
                "arguments": {
                    "topic_key": "freeze-ds-v2",
                    "event_type": "activate_dataset_or_protocol",
                    "title": "Freeze Dataset v2",
                    "grant_scope": "suite-alpha",
                    "payload": {"dataset_ref": "suite-alpha@v2", "summary": "Cross-client freeze"},
                },
            },
        },
        auth_token="tok-agent",
    )
    prop = resp_prop["result"]["structuredContent"]
    assert prop["mode"] == "proposal_created"

    # Agent ignores MCP Apps visibility metadata and calls approve_proposal directly -> MUST 403!
    resp_forbidden = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "approve_proposal",
                "arguments": {
                    "proposal_id": prop["proposal_id"],
                    "expected_content_sha256": prop["content_sha256"],
                    "approver_id": "fake-agent",
                },
            },
        },
        auth_token="tok-agent",
    )
    assert "error" in resp_forbidden
    assert resp_forbidden["error"]["code"] == -32003
    assert resp_forbidden["error"]["data"]["http_status"] == 403

    # Independent human_approver channel succeeds cleanly
    resp_ok = srv.handle_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "approve_proposal",
                "arguments": {
                    "proposal_id": prop["proposal_id"],
                    "expected_content_sha256": prop["content_sha256"],
                    "approver_id": "pi-user",
                },
            },
        },
        auth_token="tok-human",
    )
    assert resp_ok["result"]["structuredContent"]["status"] == "approved_and_committed"

    # MCP Apps review panel resource is exposed for desktop hosts
    res_ui = srv.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "ui://research-ledger/review-panel"}},
        auth_token="tok-agent",
    )
    assert "候选决策审阅台" in res_ui["result"]["contents"][0]["text"]


def test_phase3_cross_machine_evidence_20mb_tiering_and_push(tmp_path: Path) -> None:
    """Acceptance ②: Laptop A uploads <=20MB core artifact -> Laptop B reads slice; >20MB stays local_only + summary until pushed."""
    srv, _ = _make_mcp(tmp_path)

    # Laptop A uploads a lightweight summary.json (<= 20MB) via MCP
    payload_bytes = json.dumps({"pool": "suite-alpha", "recall": "41/50", "fp": "0/50"}, ensure_ascii=False).encode("utf-8")
    up_res = srv.call_tool(
        "upload_evidence",
        {
            "evidence_id": "alpha-summary",
            "filename": "summary.json",
            "visibility": "public",
            "content_base64": base64.b64encode(payload_bytes).decode("ascii"),
            "sha256": bytes_sha256(payload_bytes),
            "source_host": "laptop-A",
            "summary": {"desc": "Suite Alpha primary summary"},
        },
        auth_token="tok-agent",
    )
    assert up_res["availability"] == "hosted_available"
    assert up_res["uri"] == "ev://alpha-summary"

    # Laptop B reads via logical ev:// URI with pagination and untrusted data envelope
    slice_b = srv.call_tool(
        "read_evidence_slice",
        {"evidence_ref": "ev://alpha-summary", "offset": 0, "limit": 4096},
        auth_token="tok-agent",
    )
    assert slice_b["availability"] == "hosted_available"
    assert slice_b["untrusted_external_data"] is True
    assert "41/50" in slice_b["content"]

    # Laptop A registers a >20MB heavy artifact as local_only (summary + checksum only)
    heavy_sha = bytes_sha256(b"simulated-heavy-raw-trace")
    heavy_reg = srv.call_tool(
        "upload_evidence",
        {
            "evidence_id": "raw-trace-200mb",
            "filename": "requests_raw.jsonl",
            "visibility": "public",
            "size_bytes": 210 * 1024 * 1024,
            "sha256": heavy_sha,
            "source_host": "laptop-A",
            "summary": {"rows": 1200, "desc": "Full turn-by-turn raw trace"},
        },
        auth_token="tok-agent",
    )
    assert heavy_reg["availability"] == "local_only"

    # Laptop B reads heavy artifact -> receives precomputed summary + clear source host push hint
    heavy_read = srv.call_tool(
        "read_evidence_slice",
        {"evidence_ref": "ev://raw-trace-200mb", "offset": 0, "limit": 4096},
        auth_token="tok-agent",
    )
    assert heavy_read["availability"] == "local_only"
    assert heavy_read["summary"]["rows"] == 1200
    assert "laptop-A" in heavy_read["notice"]
    assert "lab evidence push raw-trace-200mb" in heavy_read["notice"]

    # Source machine later executes explicit push -> becomes hosted_available
    raw_file = tmp_path / "local_heavy.jsonl"
    raw_file.write_bytes(b"simulated-heavy-raw-trace")
    store = EvidenceStore(srv.ledger)
    pushed = store.push_local_evidence(evidence_id="raw-trace-200mb", source_path=raw_file)
    assert pushed["availability"] == "hosted_available"
    after_push = srv.call_tool(
        "read_evidence_slice",
        {"evidence_ref": "ev://raw-trace-200mb", "offset": 0, "limit": 4096},
        auth_token="tok-agent",
    )
    assert after_push["content"] == "simulated-heavy-raw-trace"


def test_phase3_offline_outbox_ack_and_idempotent_dedup(tmp_path: Path) -> None:
    """Acceptance ③: offline outbox events are NOT official until server ACKs; duplicate submits record once."""
    srv, _ = _make_mcp(tmp_path)
    offline_client = init_project(
        tmp_path / "offline_laptop",
        project_name="离线客户端缓存",
        objective_summary="临时",
        plan_summary="临时",
        authority_mode="mcp_server_authority",
    )

    queued = offline_client.enqueue_outbox(
        event_type="batch_recorded",
        actor="laptop-offline",
        payload={
            "batch_id": "offline-b1",
            "plan_id": "plan-off",
            "execution_status": "finished",
            "verification_status": "verified",
            "manifest_sha256": "faceb00c12345678",
            "config_version": "v1",
            "summary": {},
        },
        idempotency_key="offline-batch:offline-b1:v1",
    )
    assert len(offline_client.list_outbox()) == 1
    # Server has NOT received it yet
    assert all(b["batch_id"] != "offline-b1" for b in srv.ledger.fetch_all_state()["batches"])

    # Simulate failed network submit (no ACK) -> outbox keeps item safely
    acked_fail = offline_client.sync_outbox(lambda _item: {"ack": False})
    assert acked_fail == []
    assert len(offline_client.list_outbox()) == 1

    # Network restored: submit to MCP server -> ACK with ledger_seq clears outbox!
    acked = offline_client.sync_outbox(
        lambda item: srv.call_tool("submit_outbox_event", item, auth_token="tok-agent")
    )
    assert len(acked) == 1
    assert isinstance(acked[0]["ledger_seq"], int)
    assert len(offline_client.list_outbox()) == 0

    # Duplicate submission with same idempotency_key is deduplicated cleanly
    dup = srv.call_tool("submit_outbox_event", queued, auth_token="tok-agent")
    assert dup["deduplicated"] is True
    assert dup["ledger_seq"] == acked[0]["ledger_seq"]


def test_phase3_five_hard_evidence_security_defenses(tmp_path: Path) -> None:
    """Acceptance ④: path traversal, secret upload, blind_restricted vs holdout_isolated, >32KB cap, binary guard."""
    srv, _ = _make_mcp(tmp_path)
    store = EvidenceStore(srv.ledger)

    # Register public, blind_restricted (anonymous blind materials), holdout_isolated (ground truth labels), and .sqlite
    f_pub = tmp_path / "pub.md"
    f_pub.write_text("公开汇总报告", encoding="utf-8")
    f_blind = tmp_path / "blind_case.md"
    f_blind.write_text("匿名盲核案例 #06", encoding="utf-8")
    f_holdout = tmp_path / "ground_truth_labels.json"
    f_holdout.write_text('{"case_06": "FAIL_GROUND_TRUTH"}', encoding="utf-8")
    f_db = tmp_path / "requests.sqlite"
    f_db.write_bytes(b"SQLite format 3\x00dummy-binary")

    store.register_file(source_path=f_pub, evidence_id="ev-pub", visibility="public")
    store.register_file(source_path=f_blind, evidence_id="ev-blind", visibility="blind_restricted")
    store.register_file(source_path=f_holdout, evidence_id="ev-gt", visibility="holdout_isolated")
    store.register_file(
        source_path=f_db, evidence_id="ev-db", visibility="public", summary={"total_requests": 1200}
    )

    # Defense 1: Path traversal blocked
    with pytest.raises(EvidenceSecurityError, match="路径穿越"):
        srv.call_tool("read_evidence_slice", {"evidence_ref": "../../.env"}, auth_token="tok-agent")
    with pytest.raises(EvidenceSecurityError, match="路径穿越"):
        srv.call_tool("read_evidence_slice", {"evidence_ref": "C:/Windows/win.ini"}, auth_token="tok-agent")

    # Defense 2: Secret scanning blocks API keys and .env files on upload
    f_secret = tmp_path / "leaked_config.json"
    f_secret.write_text('{"api_key": "sk-1234567890abcdef1234567890"}', encoding="utf-8")
    with pytest.raises(EvidenceSecurityError, match="脱敏拦截"):
        store.register_file(source_path=f_secret, evidence_id="ev-leak", visibility="public")

    f_env = tmp_path / ".env"
    f_env.write_text("FOO=bar\n", encoding="utf-8")
    with pytest.raises(EvidenceSecurityError, match="Blocked secret filename"):
        store.register_file(source_path=f_env, evidence_id="ev-env", visibility="public")

    # Defense 3: Blinding & holdout role isolation
    blind_list = {i["evidence_id"] for i in srv.call_tool("list_evidence", auth_token="tok-blind")["items"]}
    assert "ev-blind" in blind_list and "ev-pub" in blind_list
    assert "ev-gt" not in blind_list  # Blind reviewer CANNOT see ground truth answers!

    with pytest.raises(PermissionDeniedError):
        srv.call_tool("read_evidence_slice", {"evidence_ref": "ev://ev-gt"}, auth_token="tok-blind")
    with pytest.raises(PermissionDeniedError):
        srv.call_tool("read_evidence_slice", {"evidence_ref": "ev://ev-gt"}, auth_token="tok-agent")
    # Evaluator CAN read holdout_isolated
    gt_read = srv.call_tool("read_evidence_slice", {"evidence_ref": "ev://ev-gt"}, auth_token="tok-eval")
    assert "FAIL_GROUND_TRUTH" in gt_read["content"]

    # Defense 4: >32KB single-slice read blocked, binary .sqlite returns summary only
    with pytest.raises(EvidenceSecurityError, match="单次读取大小超限"):
        srv.call_tool(
            "read_evidence_slice", {"evidence_ref": "ev://ev-pub", "limit": 65536}, auth_token="tok-agent"
        )
    db_read = srv.call_tool("read_evidence_slice", {"evidence_ref": "ev://ev-db"}, auth_token="tok-agent")
    assert db_read["summary_only"] is True
    assert db_read["summary"]["total_requests"] == 1200
    assert "content" not in db_read
