"""Cross-client MCP JSON-RPC 2.0 server (stdio & Streamable HTTP 2025-03-26) with role isolation & MCP Apps UI."""

from __future__ import annotations

import argparse
import base64
import json
import secrets
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .auth import load_token_to_role_map
from .db import ResearchLedger
from .errors import (
    EvidenceSecurityError,
    LedgerError,
    PermissionDeniedError,
    PrerequisiteError,
    ProposalStaleError,
    ValidationError,
)
from .evidence_store import EvidenceStore
from .project import sync_append_only_projections
from .render import render_08_current_status

PROTOCOL_VERSION = "2025-03-26"
MCP_APP_MIME_TYPE = "text/html;profile=mcp-app"
MCP_APP_URI = "ui://research-ledger/review-panel"

_MCP_APP_REVIEW_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Research Ledger · Proposal Review</title>
<style>
  :root { color-scheme: light dark; }
  body {
    margin: 0; padding: 16px;
    background: var(--color-background-primary, #0d1117);
    color: var(--color-text-primary, #e6edf3);
    font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
    font-size: 13px; line-height: 1.5;
  }
  header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 8px; }
  h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .hint { font-size: 12px; color: var(--color-text-secondary, #8b949e); margin: 0 0 12px; }
  .card {
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-secondary, #161b22);
    border-radius: 8px; padding: 14px; margin-bottom: 10px;
  }
  .card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 4px; }
  .title { font-weight: 600; font-size: 14px; }
  .tag {
    font-size: 11px; padding: 2px 7px; border-radius: 4px;
    border: 1px solid var(--color-border-primary, #30363d);
    color: var(--color-text-secondary, #8b949e);
  }
  .meta { font-size: 11px; color: var(--color-text-secondary, #8b949e); margin-bottom: 8px; font-family: ui-monospace, monospace; }
  pre {
    background: var(--color-background-tertiary, #0d1117);
    border: 1px solid var(--color-border-secondary, #21262d);
    border-radius: 6px; padding: 8px 10px; overflow: auto; font-size: 11px; margin: 8px 0;
  }
  .actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  button {
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-tertiary, #21262d);
    color: var(--color-text-primary, #e6edf3);
    border-radius: 6px; padding: 5px 11px; font-size: 12px; font-weight: 500; cursor: pointer;
  }
  button:hover { opacity: 0.92; }
  .btn-approve { background: #238636; border-color: #2ea043; color: #ffffff; }
  .btn-edit { background: #196c2e; border-color: #2ea043; color: #e6ffed; }
  .btn-defer { background: #9e6a03; border-color: #bb8009; color: #ffffff; }
  .btn-dismiss { background: #b62324; border-color: #da3633; color: #ffffff; }
  .banner { padding: 8px 10px; border-radius: 6px; margin-bottom: 10px; font-size: 12px; display: none; border: 1px solid #30363d; }
  .banner.err { display: block; background: rgba(248,81,73,.1); border-color: #f85149; color: #ffa198; }
  .banner.ok  { display: block; background: rgba(46,160,67,.1); border-color: #2ea043; color: #7ee787; }
  .empty { padding: 18px; text-align: center; color: var(--color-text-secondary, #8b949e); border: 1px dashed var(--color-border-primary, #30363d); border-radius: 8px; }
</style>
</head>
<body>
  <header>
    <h2>候选决策审阅台 · Proposal Review</h2>
    <button id="refreshBtn">刷新 / Refresh</button>
  </header>
  <p class="hint">
    安全边界：审批须由服务端验证独立 <code>human_approver</code> 凭据；受限 <code>agent</code> 会话点击将返回 403，请改用本地终端 <code>lab review</code>。
  </p>
  <div id="statusBanner" class="banner"></div>
  <div id="cards"><div class="empty">正在加载待审候选决策卡... / Loading proposals...</div></div>

<script>
(() => {
  let reqSeq = 1;
  const pendingRpc = new Map();

  function postRpc(method, params) {
    const id = reqSeq++;
    return new Promise((resolve, reject) => {
      pendingRpc.set(id, { resolve, reject });
      window.parent.postMessage({ jsonrpc: "2.0", id, method, params: params || {} }, "*");
    });
  }

  function postNotify(method, params) {
    window.parent.postMessage({ jsonrpc: "2.0", method, params: params || {} }, "*");
  }

  function applyTheme(ctx) {
    if (!ctx || !ctx.styles || !ctx.styles.variables) return;
    const root = document.documentElement;
    for (const [k, v] of Object.entries(ctx.styles.variables)) {
      root.style.setProperty(k, String(v));
    }
  }

  function showBanner(msg, isError) {
    const el = document.getElementById("statusBanner");
    el.textContent = msg;
    el.className = "banner " + (isError ? "err" : "ok");
  }

  function renderProposals(proposals) {
    const container = document.getElementById("cards");
    if (!proposals || proposals.length === 0) {
      container.innerHTML = '<div class="empty">当前无待审候选决策卡 / No pending proposals.</div>';
      return;
    }
    container.innerHTML = "";
    for (const p of proposals) {
      const card = document.createElement("div");
      card.className = "card";
      card.innerHTML = `
        <div class="card-head"><span class="title"></span><span class="tag"></span></div>
        <div class="meta"></div>
        <pre class="payload"></pre>
        <div class="actions">
          <button class="btn-approve">批准生效 / Approve</button>
          <button class="btn-edit">微调后批准 / Edit &amp; Approve</button>
          <button class="btn-defer">暂缓 / Defer</button>
          <button class="btn-dismiss">丢弃 / Dismiss</button>
        </div>`;
      card.querySelector(".title").textContent = `${p.title} (v${p.proposal_revision})`;
      card.querySelector(".tag").textContent = p.status || "pending";
      card.querySelector(".meta").textContent =
        `ID: ${p.proposal_id} | Scope: ${p.grant_scope} | SHA-256: ${(p.content_sha256 || "").slice(0, 12)} | Base seq=${p.base_ledger_seq}`;
      card.querySelector(".payload").textContent = JSON.stringify(p.payload, null, 2);

      card.querySelector(".btn-approve").onclick = async () => {
        try {
          const res = await postRpc("tools/call", {
            name: "approve_proposal",
            arguments: {
              proposal_id: p.proposal_id,
              expected_content_sha256: p.content_sha256,
              approver_id: "human_approver"
            }
          });
          if (res && res.isError) {
            showBanner("审批被拦截: " + JSON.stringify(res), true);
          } else {
            showBanner(`已批准生效: ${p.proposal_id}`, false);
            await refresh();
          }
        } catch (err) {
          showBanner("审批失败（若返回 403 请使用终端 `lab review` 独立人类通道）: " + (err.message || err), true);
        }
      };

      card.querySelector(".btn-edit").onclick = async () => {
        const editedRaw = window.prompt("编辑 JSON 载荷 / Edit JSON payload:", JSON.stringify(p.payload));
        if (editedRaw === null) return;
        try {
          const editedPayload = JSON.parse(editedRaw);
          await postRpc("tools/call", {
            name: "approve_proposal",
            arguments: {
              proposal_id: p.proposal_id,
              expected_content_sha256: p.content_sha256,
              approver_id: "human_approver",
              edited_payload: editedPayload
            }
          });
          showBanner(`已微调并批准生效: ${p.proposal_id}`, false);
          await refresh();
        } catch (err) {
          showBanner("微调审批失败: " + (err.message || err), true);
        }
      };

      card.querySelector(".btn-defer").onclick = async () => {
        try {
          await postRpc("tools/call", {
            name: "defer_proposal",
            arguments: { proposal_id: p.proposal_id }
          });
          showBanner(`已暂缓: ${p.proposal_id}`, false);
          await refresh();
        } catch (err) {
          showBanner("暂缓操作被拒绝: " + (err.message || err), true);
        }
      };

      card.querySelector(".btn-dismiss").onclick = async () => {
        try {
          await postRpc("tools/call", {
            name: "dismiss_proposal",
            arguments: { proposal_id: p.proposal_id, reason: "Dismissed in review panel" }
          });
          showBanner(`已丢弃并记录忽略指纹: ${p.proposal_id}`, false);
          await refresh();
        } catch (err) {
          showBanner("操作被拒绝: " + (err.message || err), true);
        }
      };

      container.appendChild(card);
    }
  }

  async function refresh() {
    try {
      const res = await postRpc("tools/call", { name: "list_pending_proposals", arguments: {} });
      const data = res && res.structuredContent ? res.structuredContent : null;
      if (data && Array.isArray(data.proposals)) {
        renderProposals(data.proposals);
      }
    } catch (err) {
      showBanner("刷新失败: " + (err.message || err), true);
    }
  }

  window.addEventListener("message", (ev) => {
    const msg = ev.data;
    if (!msg || msg.jsonrpc !== "2.0") return;
    if (msg.id && pendingRpc.has(msg.id)) {
      const { resolve, reject } = pendingRpc.get(msg.id);
      pendingRpc.delete(msg.id);
      if (msg.error) reject(msg.error);
      else resolve(msg.result);
      return;
    }
    if (msg.method === "ui/notifications/tool-result" && msg.params && msg.params.structuredContent) {
      const sc = msg.params.structuredContent;
      if (Array.isArray(sc.proposals)) renderProposals(sc.proposals);
    } else if (msg.method === "ui/notifications/host-context-changed") {
      applyTheme(msg.params);
    }
  });

  document.getElementById("refreshBtn").onclick = refresh;

  postRpc("ui/initialize", {
    appInfo: { name: "research-ledger-review", version: "2.1.0" },
    appCapabilities: {}
  }).then((initRes) => {
    applyTheme(initRes && initRes.hostContext);
    postNotify("ui/notifications/initialized", {});
    refresh();
  }).catch(() => {});
})();
</script>
</body>
</html>
"""


class LedgerMCPServer:
    """Standards-compliant MCP JSON-RPC 2.0 server supporting stdio and Streamable HTTP (2025-03-26)."""

    def __init__(
        self,
        ledger: ResearchLedger,
        *,
        role_tokens: dict[str, str] | None = None,
        default_role: str = "agent",
    ) -> None:
        self.ledger = ledger
        self.evidence = EvidenceStore(ledger)
        self.role_tokens: dict[str, str] = dict(role_tokens or {})
        self.default_role = default_role
        self.sessions: dict[str, dict[str, Any]] = {}

    def resolve_role(self, auth_token: str | None) -> str:
        if auth_token is None:
            return self.default_role
        if auth_token in self.role_tokens:
            return self.role_tokens[auth_token]
        raise PermissionDeniedError("无效的客户端认证凭据（403 Forbidden）")

    def create_session(self, role: str) -> str:
        sid = f"rls-{secrets.token_hex(16)}"
        self.sessions[sid] = {"role": role}
        return sid

    def delete_session(self, session_id: str) -> bool:
        return self.sessions.pop(session_id, None) is not None

    def tool_definitions(self) -> list[dict[str, Any]]:
        vocab = self.ledger.vocab
        return [
            {
                "name": "get_current_status",
                "title": "Current Progress (08)",
                "description": "Read the single active progress view (08), ledger sequence, open conflicts, and citable claims.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "list_evidence",
                "title": "List Evidence",
                "description": "List registered read-only evidence artifacts and precomputed summaries filtered by caller role visibility.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "read_evidence_slice",
                "title": "Read Evidence Slice",
                "description": "Read a paginated slice (<=32KB) by logical evidence URI (ev://<id>). Filesystem paths are rejected.",
                "inputSchema": {
                    "type": "object",
                    "required": ["evidence_ref"],
                    "properties": {
                        "evidence_ref": {"type": "string", "description": "Logical URI e.g. ev://ev-123456"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 8192},
                    },
                },
            },
            {
                "name": "upload_evidence",
                "title": "Upload Evidence",
                "description": "Upload & verify <=20MB core evidence into content-addressed storage, or register >20MB local_only summary + checksum.",
                "inputSchema": {
                    "type": "object",
                    "required": ["filename", "visibility"],
                    "properties": {
                        "evidence_id": {"type": "string"},
                        "filename": {"type": "string"},
                        "visibility": {
                            "type": "string",
                            "enum": vocab.allowed_values("evidence_visibility"),
                            "description": " | ".join(vocab.bilingual_options("evidence_visibility")),
                        },
                        "content_base64": {"type": "string"},
                        "size_bytes": {"type": "integer"},
                        "sha256": {"type": "string"},
                        "source_host": {"type": "string"},
                        "summary": {"type": "object"},
                    },
                },
            },
            {
                "name": "record_batch",
                "title": "Record Batch",
                "description": "Record batch execution & verification status (engineering status only; does not grant citability).",
                "inputSchema": {
                    "type": "object",
                    "required": ["batch_id", "plan_id", "execution_status", "verification_status", "manifest_sha256"],
                    "properties": {
                        "batch_id": {"type": "string"},
                        "plan_id": {"type": "string"},
                        "execution_status": {
                            "type": "string",
                            "enum": vocab.allowed_values("execution_status"),
                            "description": " | ".join(vocab.bilingual_options("execution_status")),
                        },
                        "verification_status": {
                            "type": "string",
                            "enum": vocab.allowed_values("verification_status"),
                            "description": " | ".join(vocab.bilingual_options("verification_status")),
                        },
                        "manifest_sha256": {"type": "string"},
                        "config_version": {"type": "string"},
                        "dataset_ref": {"type": "string"},
                        "protocol_ref": {"type": "string"},
                        "summary": {"type": "object"},
                    },
                },
            },
            {
                "name": "record_claim",
                "title": "Record Claim",
                "description": "Record a concrete claim by 5-tuple key (starts unapproved; conflicting value opens scoped conflict).",
                "inputSchema": {
                    "type": "object",
                    "required": ["pool_id", "comparison_id", "metric_name", "evidence_version", "batch_id", "value_text"],
                    "properties": {
                        "claim_id": {"type": "string"},
                        "pool_id": {"type": "string"},
                        "comparison_id": {"type": "string"},
                        "metric_name": {"type": "string"},
                        "evidence_version": {"type": "string"},
                        "batch_id": {"type": "string"},
                        "value_text": {"type": "string"},
                        "numeric_value": {"type": "number"},
                        "derived_from_claim_ids": {"type": "array", "items": {"type": "string"}},
                        "base_ledger_seq": {"type": "integer"},
                    },
                },
            },
            {
                "name": "submit_outbox_event",
                "title": "Submit Outbox Event",
                "description": "Sync an offline client outbox event atomically and return global ledger_seq ACK.",
                "inputSchema": {
                    "type": "object",
                    "required": ["event_type", "payload", "idempotency_key"],
                    "properties": {
                        "event_id": {"type": "string"},
                        "event_type": {"type": "string"},
                        "actor": {"type": "string"},
                        "occurred_at": {"type": "string"},
                        "payload": {"type": "object"},
                        "idempotency_key": {"type": "string"},
                    },
                },
            },
            {
                "name": "propose_gated_change",
                "title": "Propose Gated Change",
                "description": "Create or update a pending proposal by topic_key, or auto-sync if a matching verifiable receipt already exists.",
                "inputSchema": {
                    "type": "object",
                    "required": ["topic_key", "event_type", "title", "grant_scope", "payload"],
                    "properties": {
                        "topic_key": {"type": "string"},
                        "event_type": {
                            "type": "string",
                            "enum": vocab.allowed_values("gated_event_type"),
                            "description": " | ".join(vocab.bilingual_options("gated_event_type")),
                        },
                        "title": {"type": "string"},
                        "grant_scope": {"type": "string"},
                        "payload": {"type": "object"},
                        "approval_receipt": {"type": "object"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_APP_URI}},
            },
            {
                "name": "list_pending_proposals",
                "title": "Proposal Review Panel",
                "description": "List pending decision proposals and open the interactive MCP Apps review panel (accepts empty {}).",
                "inputSchema": {"type": "object", "properties": {}},
                "_meta": {
                    "ui": {"resourceUri": MCP_APP_URI},
                    "com.google.antigravity/ui": {
                        "entrypoints": [
                            {"type": "aux_pane", "title": "Proposal Review"},
                            {"type": "global", "title": "Research Ledger Review"},
                        ]
                    },
                },
            },
            {
                "name": "approve_proposal",
                "title": "Approve Proposal",
                "description": "Approve a pending proposal (server enforces human_approver role credential; agent role always gets 403).",
                "inputSchema": {
                    "type": "object",
                    "required": ["proposal_id", "expected_content_sha256", "approver_id"],
                    "properties": {
                        "proposal_id": {"type": "string"},
                        "expected_content_sha256": {"type": "string"},
                        "approver_id": {"type": "string"},
                        "edited_payload": {"type": "object"},
                        "edited_title": {"type": "string"},
                        "edited_grant_scope": {"type": "string"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_APP_URI, "visibility": ["app"]}},
            },
            {
                "name": "defer_proposal",
                "title": "Defer Proposal",
                "description": "Defer a pending proposal for later review (requires human_approver role).",
                "inputSchema": {
                    "type": "object",
                    "required": ["proposal_id"],
                    "properties": {"proposal_id": {"type": "string"}},
                },
                "_meta": {"ui": {"visibility": ["app"]}},
            },
            {
                "name": "dismiss_proposal",
                "title": "Dismiss Proposal",
                "description": "Dismiss a pending proposal and record ignore fingerprint (requires human_approver role).",
                "inputSchema": {
                    "type": "object",
                    "required": ["proposal_id"],
                    "properties": {
                        "proposal_id": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                },
                "_meta": {"ui": {"visibility": ["app"]}},
            },
        ]

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        auth_token: str | None = None,
    ) -> dict[str, Any]:
        args = arguments or {}
        role = self.resolve_role(auth_token)

        if name == "get_current_status":
            snap = self.ledger.get_meta_snapshot()
            return {
                "ledger_seq": snap["ledger_seq"],
                "meta": snap,
                "markdown_08": render_08_current_status(self.ledger),
            }

        if name == "list_evidence":
            return {"role": role, "items": self.evidence.list_evidence(role=role)}

        if name == "read_evidence_slice":
            return self.evidence.read_evidence_slice(
                evidence_ref=str(args["evidence_ref"]),
                role=role,
                offset=int(args.get("offset", 0)),
                limit=int(args.get("limit", 8192)),
            )

        if name == "upload_evidence":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色禁止上传篡改证据库（403 Forbidden）")
            max_auto = self.ledger.profile.evidence_auto_host_max_bytes
            filename = str(args["filename"])
            visibility = str(args["visibility"])
            summary = dict(args.get("summary") or {})
            source_host = str(args.get("source_host") or "remote-client")

            if "content_base64" in args and args["content_base64"] is not None:
                raw = base64.b64decode(str(args["content_base64"]))
                if len(raw) > max_auto:
                    raise EvidenceSecurityError(
                        f"单次直传内容超过 20MB 上限（{len(raw)} > {max_auto}），请先登记 local_only 摘要后按需 push"
                    )
                with tempfile.TemporaryDirectory() as td:
                    tmp_path = Path(td) / Path(filename).name
                    tmp_path.write_bytes(raw)
                    return self.evidence.register_file(
                        source_path=tmp_path,
                        evidence_id=args.get("evidence_id"),
                        visibility=visibility,
                        summary=summary,
                        source_host=source_host,
                        expected_sha256=args.get("sha256"),
                        actor=role,
                    )

            size_bytes = int(args.get("size_bytes", 0))
            sha256_hex = str(args.get("sha256", ""))
            if not sha256_hex or not summary:
                raise PrerequisiteError(
                    "大体积 local_only 证据登记必须提供 sha256 与预计算 summary",
                    missing=["sha256", "summary"],
                )
            ev_id = str(args.get("evidence_id") or f"ev-{sha256_hex[:10]}")
            summary.setdefault("filename", Path(filename).name)
            summary.setdefault("size_bytes", size_bytes)
            summary.setdefault("suffix", Path(filename).suffix.lower())
            res = self.ledger.commit_event(
                event_type="evidence_registered",
                actor=role,
                payload={
                    "evidence_id": ev_id,
                    "uri": f"ev://{ev_id}",
                    "sha256": sha256_hex,
                    "size_bytes": size_bytes,
                    "visibility": visibility,
                    "availability": "local_only",
                    "source_host": source_host,
                    "summary": summary,
                    "rel_path": None,
                    "store_rel_path": None,
                },
                idempotency_key=f"evidence:{ev_id}:{sha256_hex}:local_only:{visibility}",
            )
            return {"evidence_id": ev_id, "uri": f"ev://{ev_id}", "availability": "local_only", **res}

        if name == "record_batch":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权写入批次（403 Forbidden）")
            res = self.ledger.record_batch(
                batch_id=str(args["batch_id"]),
                plan_id=str(args["plan_id"]),
                execution_status=str(args["execution_status"]),
                verification_status=str(args["verification_status"]),
                manifest_sha256=str(args["manifest_sha256"]),
                config_version=str(args.get("config_version", "v1")),
                dataset_ref=args.get("dataset_ref"),
                protocol_ref=args.get("protocol_ref"),
                summary=args.get("summary"),
                actor=role,
            )
            sync_append_only_projections(self.ledger)
            return res

        if name == "record_claim":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权写入结论（403 Forbidden）")
            res = self.ledger.record_claim(
                claim_id=args.get("claim_id"),
                pool_id=str(args["pool_id"]),
                comparison_id=str(args["comparison_id"]),
                metric_name=str(args["metric_name"]),
                evidence_version=str(args["evidence_version"]),
                batch_id=str(args["batch_id"]),
                value_text=str(args["value_text"]),
                numeric_value=args.get("numeric_value"),
                derived_from_claim_ids=args.get("derived_from_claim_ids"),
                base_ledger_seq=args.get("base_ledger_seq"),
                actor=role,
            )
            sync_append_only_projections(self.ledger)
            return res

        if name == "submit_outbox_event":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权提交事件（403 Forbidden）")
            etype = str(args["event_type"])
            if etype in self.ledger.vocab.allowed_values("gated_event_type"):
                raise PermissionDeniedError("需人工批准事件不得绕过审批直接通过 outbox 提交（403 Forbidden）")
            res = self.ledger.commit_event(
                event_type=etype,
                actor=str(args.get("actor") or role),
                payload=dict(args["payload"]),
                idempotency_key=str(args["idempotency_key"]),
                occurred_at=args.get("occurred_at"),
                event_id=args.get("event_id"),
            )
            sync_append_only_projections(self.ledger)
            return res

        if name == "propose_gated_change":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权提交研究变更提议（403 Forbidden）")
            res = self.ledger.submit_gated_change(
                topic_key=str(args["topic_key"]),
                event_type=str(args["event_type"]),
                title=str(args["title"]),
                grant_scope=str(args["grant_scope"]),
                payload=dict(args["payload"]),
                actor=role,
                approval_receipt=args.get("approval_receipt"),
            )
            sync_append_only_projections(self.ledger)
            return res

        if name == "list_pending_proposals":
            return {"proposals": self.ledger.list_proposals()}

        if name == "approve_proposal":
            if role != "human_approver":
                raise PermissionDeniedError(
                    f"403 Forbidden：当前凭据角色为 {role!r}，无权调用审批接口（即便客户端忽略 UI 可见性标记亦强制拦截）"
                )
            res = self.ledger.approve_proposal(
                proposal_id=str(args["proposal_id"]),
                expected_content_sha256=str(args["expected_content_sha256"]),
                approver_id=str(args["approver_id"]),
                role=role,
                verification_source="mcp_human_approver_channel",
                edited_payload=args.get("edited_payload"),
                edited_title=args.get("edited_title"),
                edited_grant_scope=args.get("edited_grant_scope"),
            )
            sync_append_only_projections(self.ledger)
            return res

        if name == "defer_proposal":
            if role != "human_approver":
                raise PermissionDeniedError("403 Forbidden：仅 human_approver 角色可暂缓待审提议")
            return self.ledger.defer_proposal(proposal_id=str(args["proposal_id"]), role=role)

        if name == "dismiss_proposal":
            if role != "human_approver":
                raise PermissionDeniedError("403 Forbidden：仅 human_approver 角色可丢弃待审提议")
            return self.ledger.dismiss_proposal(
                proposal_id=str(args["proposal_id"]),
                role=role,
                reason=str(args.get("reason") or "仅为讨论"),
            )

        raise ValidationError(f"未知 MCP 工具：{name}")

    def handle_jsonrpc(
        self,
        request: dict[str, Any],
        *,
        auth_token: str | None = None,
    ) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 MCP message. Returns None for notifications."""
        method = request.get("method", "")
        params = request.get("params") or {}

        # Notifications (no id, e.g. notifications/initialized) require no JSON-RPC body
        if "id" not in request or method.startswith("notifications/"):
            return None

        req_id = request.get("id")
        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "serverInfo": {"name": "research-ledger-mcp", "version": "2.1.0"},
                        "capabilities": {"tools": {}, "resources": {}},
                    },
                }
            if method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}
            if method == "tools/list":
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.tool_definitions()}}
            if method == "resources/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "resources": [
                            {
                                "uri": MCP_APP_URI,
                                "name": "Research Ledger Proposal Review Panel",
                                "mimeType": MCP_APP_MIME_TYPE,
                                "_meta": {"ui": {"prefersBorder": False}},
                            }
                        ]
                    },
                }
            if method == "resources/read":
                uri = params.get("uri")
                if uri == MCP_APP_URI:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "contents": [
                                {
                                    "uri": uri,
                                    "mimeType": MCP_APP_MIME_TYPE,
                                    "text": _MCP_APP_REVIEW_HTML,
                                    "_meta": {"ui": {"prefersBorder": False}},
                                }
                            ]
                        },
                    }
                raise ValidationError(f"未知资源 URI：{uri}")
            if method == "tools/call":
                tool_name = str(params["name"])
                tool_args = dict(params.get("arguments") or {})
                result = self.call_tool(tool_name, tool_args, auth_token=auth_token)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                        "structuredContent": result,
                        "isError": False,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except PermissionDeniedError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32003, "message": str(exc), "data": {"http_status": 403}},
            }
        except ProposalStaleError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32009,
                    "message": str(exc),
                    "data": {
                        "code": "PROPOSAL_STALE",
                        "proposal_id": exc.proposal_id,
                        "diff": exc.diff,
                    },
                },
            }
        except (EvidenceSecurityError, PrerequisiteError, ValidationError, LedgerError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def serve_stdio(self, *, auth_token: str | None = None) -> None:
        """Standard MCP stdio JSON-RPC loop."""
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            req = json.loads(line)
            resp = self.handle_jsonrpc(req, auth_token=auth_token)
            if resp is None:
                continue
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def build_http_server(self, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
        """Build a spec-compliant MCP Streamable HTTP (2025-03-26) ThreadingHTTPServer."""
        mcp_server = self

        class _StreamableHandler(BaseHTTPRequestHandler):
            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "POST, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Mcp-Session-Id")
                self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(204)
                self._cors()
                self.end_headers()

            def do_DELETE(self) -> None:  # noqa: N802
                sid = self.headers.get("Mcp-Session-Id")
                if not sid or not mcp_server.delete_session(sid):
                    self.send_response(404)
                    self._cors()
                    self.end_headers()
                    return
                self.send_response(204)
                self._cors()
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                req = json.loads(raw.decode("utf-8"))

                auth_header = self.headers.get("Authorization", "")
                token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else None
                sid = self.headers.get("Mcp-Session-Id")

                # Validate explicit session ID if client supplied one on non-initialize calls
                method = req.get("method", "")
                if method != "initialize" and sid and sid not in mcp_server.sessions:
                    self.send_response(404)
                    self._cors()
                    self.end_headers()
                    return

                resp = mcp_server.handle_jsonrpc(req, auth_token=token)
                if resp is None:
                    # Per MCP Streamable HTTP spec, notifications return 202 Accepted
                    self.send_response(202)
                    self._cors()
                    self.end_headers()
                    return

                new_sid: str | None = None
                if method == "initialize" and "result" in resp:
                    try:
                        role = mcp_server.resolve_role(token)
                    except PermissionDeniedError:
                        role = mcp_server.default_role
                    new_sid = mcp_server.create_session(role)

                status = 403 if resp.get("error", {}).get("data", {}).get("http_status") == 403 else 200
                body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._cors()
                if new_sid:
                    self.send_header("Mcp-Session-Id", new_sid)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        return ThreadingHTTPServer((host, port), _StreamableHandler)

    def serve_http(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        httpd = self.build_http_server(host=host, port=port)
        httpd.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research-ledger-mcp")
    parser.add_argument("--root", default=".", help="Project root directory")
    parser.add_argument("--transport", default="stdio", choices=["stdio", "http"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--agent-token", default=None)
    parser.add_argument("--human-token", default=None)
    parser.add_argument("--blind-token", default=None)
    parser.add_argument("--eval-token", default=None)
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    tokens = load_token_to_role_map(root)
    if args.agent_token:
        tokens[args.agent_token] = "agent"
    if args.human_token:
        tokens[args.human_token] = "human_approver"
    if args.blind_token:
        tokens[args.blind_token] = "blind_reviewer"
    if args.eval_token:
        tokens[args.eval_token] = "evaluator"

    ledger = ResearchLedger(root)
    srv = LedgerMCPServer(ledger, role_tokens=tokens, default_role="agent")
    if args.transport == "stdio":
        srv.serve_stdio()
    else:
        srv.serve_http(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
