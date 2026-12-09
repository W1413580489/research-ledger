"""Zero-port terminal interactive review panel (`lab review` — local or remote Streamable HTTP)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

from .db import ResearchLedger
from .errors import LedgerError, ProposalStaleError
from .project import sync_append_only_projections


def run_review_tui(
    ledger: ResearchLedger,
    *,
    approver_id: str = "human_pi",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Interactive terminal review for pending proposals (zero web server, zero LLM calls)."""
    proposals = ledger.list_proposals(statuses=("pending", "deferred"))
    if not proposals:
        output_fn("当前待审队列为空，无需审批。 / No pending proposals.")
        return {"reviewed": 0, "approved": 0, "deferred": 0, "dismissed": 0}

    stats = {"reviewed": 0, "approved": 0, "deferred": 0, "dismissed": 0}
    vocab = ledger.vocab

    for idx, prop in enumerate(proposals, start=1):
        type_lbl = vocab.bilingual_label("gated_event_type", prop["event_type"])
        status_lbl = vocab.bilingual_label("proposal_status", prop["status"])
        output_fn("=" * 72)
        output_fn(f"[{idx}/{len(proposals)}] {prop['title']}  (v{prop['proposal_revision']} · {type_lbl} · {status_lbl})")
        output_fn(f"  提议编号 / Proposal : {prop['proposal_id']}  (topic: {prop['topic_key']})")
        output_fn(f"  授权范围 / Scope    : {prop['grant_scope']}")
        output_fn(f"  内容指纹 / SHA-256  : {prop['content_sha256'][:16]}  (base seq={prop['base_ledger_seq']})")
        output_fn(f"  拟变更内容 / Payload: {json.dumps(prop['payload'], ensure_ascii=False)}")
        if prop.get("previous_payload"):
            output_fn(f"  上一版内容 / Prev   : {json.dumps(prop['previous_payload'], ensure_ascii=False)}")
        output_fn("-" * 72)

        choice = input_fn("操作 [A]批准生效  [E]微调后批准  [S]暂缓  [D]丢弃(仅为讨论)  [Q]退出 > ").strip().lower()
        if choice == "q":
            break
        elif choice == "a":
            try:
                res = ledger.approve_proposal(
                    proposal_id=prop["proposal_id"],
                    expected_content_sha256=prop["content_sha256"],
                    approver_id=approver_id,
                    role="human_approver",
                    verification_source="local_tui",
                )
                sync_append_only_projections(ledger)
                stats["approved"] += 1
                stats["reviewed"] += 1
                output_fn(f"已批准生效（台账 seq={res.get('ledger_seq')}），已自动刷新 07 索引与 08。")
            except ProposalStaleError as exc:
                output_fn(f"[拦截] {exc}")
                output_fn(f"变更差异: {json.dumps(exc.diff, ensure_ascii=False)}")
        elif choice == "e":
            raw_edit = input_fn("请输入微调后的 JSON 载荷（留空保持不变）> ").strip()
            new_scope = input_fn(f"请输入微调后的授权范围（回车保留 `{prop['grant_scope']}`）> ").strip()
            edited_payload = json.loads(raw_edit) if raw_edit else prop["payload"]
            res = ledger.approve_proposal(
                proposal_id=prop["proposal_id"],
                expected_content_sha256=prop["content_sha256"],
                approver_id=approver_id,
                role="human_approver",
                verification_source="local_tui_edited",
                edited_payload=edited_payload,
                edited_grant_scope=new_scope or prop["grant_scope"],
            )
            sync_append_only_projections(ledger)
            stats["approved"] += 1
            stats["reviewed"] += 1
            output_fn(f"已微调并批准生效（台账 seq={res.get('ledger_seq')}）。")
        elif choice == "s":
            ledger.defer_proposal(proposal_id=prop["proposal_id"], role="human_approver")
            stats["deferred"] += 1
            stats["reviewed"] += 1
            output_fn("已暂缓，保留在待定池中。")
        elif choice == "d":
            reason = input_fn("丢弃原因（默认：仅为讨论）> ").strip() or "仅为讨论"
            ledger.dismiss_proposal(proposal_id=prop["proposal_id"], role="human_approver", reason=reason)
            stats["dismissed"] += 1
            stats["reviewed"] += 1
            output_fn("已丢弃并记录忽略指纹，防止重复提议。")
        else:
            output_fn("跳过当前卡片。")

    return stats


def _remote_rpc(
    url: str,
    payload: dict[str, Any],
    *,
    bearer_token: str,
    session_id: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {bearer_token}",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            new_sid = resp.headers.get("Mcp-Session-Id") or session_id
            raw = resp.read().decode("utf-8").strip()
            return (json.loads(raw) if raw else None), new_sid
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise LedgerError(f"远程 MCP 请求被拒绝 (HTTP {exc.code}): {body}") from exc


def run_remote_review_tui(
    *,
    remote_url: str,
    human_token: str,
    approver_id: str = "human_pi",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Connect to a remote Streamable HTTP MCP server using human_approver token and review proposals."""
    init_resp, sid = _remote_rpc(
        remote_url,
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        bearer_token=human_token,
    )
    if not init_resp or "error" in init_resp:
        raise LedgerError(f"远程初始化失败：{init_resp}")
    _remote_rpc(
        remote_url,
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        bearer_token=human_token,
        session_id=sid,
    )

    list_resp, sid = _remote_rpc(
        remote_url,
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_pending_proposals", "arguments": {}}},
        bearer_token=human_token,
        session_id=sid,
    )
    proposals = (list_resp or {}).get("result", {}).get("structuredContent", {}).get("proposals", [])
    if not proposals:
        output_fn("远程待审队列为空。 / Remote queue is empty.")
        return {"reviewed": 0, "approved": 0, "dismissed": 0}

    stats = {"reviewed": 0, "approved": 0, "dismissed": 0}
    rpc_id = 3
    for idx, prop in enumerate(proposals, start=1):
        output_fn("=" * 72)
        output_fn(f"[远程 {idx}/{len(proposals)}] {prop['title']} (v{prop['proposal_revision']})")
        output_fn(f"  ID: {prop['proposal_id']} | Scope: {prop['grant_scope']} | SHA: {prop['content_sha256'][:16]}")
        output_fn(f"  Payload: {json.dumps(prop['payload'], ensure_ascii=False)}")
        choice = input_fn("远程操作 [A]批准生效  [D]丢弃  [Q]退出 > ").strip().lower()
        if choice == "q":
            break
        elif choice == "a":
            resp, sid = _remote_rpc(
                remote_url,
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "method": "tools/call",
                    "params": {
                        "name": "approve_proposal",
                        "arguments": {
                            "proposal_id": prop["proposal_id"],
                            "expected_content_sha256": prop["content_sha256"],
                            "approver_id": approver_id,
                        },
                    },
                },
                bearer_token=human_token,
                session_id=sid,
            )
            rpc_id += 1
            if resp and "error" in resp:
                output_fn(f"[远程拦截] {resp['error']}")
            else:
                stats["approved"] += 1
                stats["reviewed"] += 1
                output_fn(f"远程批准成功: {prop['proposal_id']}")
        elif choice == "d":
            reason = input_fn("丢弃原因（默认：仅为讨论）> ").strip() or "仅为讨论"
            _remote_rpc(
                remote_url,
                {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "method": "tools/call",
                    "params": {
                        "name": "dismiss_proposal",
                        "arguments": {"proposal_id": prop["proposal_id"], "reason": reason},
                    },
                },
                bearer_token=human_token,
                session_id=sid,
            )
            rpc_id += 1
            stats["dismissed"] += 1
            stats["reviewed"] += 1
            output_fn(f"远程丢弃成功: {prop['proposal_id']}")

    return stats
