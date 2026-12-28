"""Cross-client MCP JSON-RPC 2.0 server (stdio & Streamable HTTP 2025-03-26) with role isolation & MCP Apps UI."""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import secrets
import sys
import tempfile
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .auth import load_token_to_role_map
from .bindings import (
    BindingContext,
    UserBindingStore,
    extract_binding_context,
    inspect_ledger_dir,
    pick_local_folder,
)
from .paging import PAGE_FIELDS, batch_page, page_bounds, page_info
from .db import ResearchLedger
from .versions import VERSION
from .timeline_groups import timeline_group_schema
from .errors import (
    AuthenticationError,
    EvidenceSecurityError,
    LedgerError,
    LedgerUnboundError,
    PermissionDeniedError,
    PrerequisiteError,
    ProposalStaleError,
    ValidationError,
)
from .evidence_store import EvidenceStore
from .mcp_apps import (
    APP_BRIDGE,
    BINDING_WIDGET_CSS,
    BINDING_WIDGET_JS,
    PANEL_PALETTE,
    PANEL_THEME_JS,
    PANEL_TITLES,
    panel_html,
    render_app_bridge,
)
from .notes import FieldNotesStore, render_field_notes_html
from .project import sync_append_only_projections
from .render import render_progress_snapshot
from .vocab import DEFAULT_VOCAB

PROTOCOL_VERSION = "2025-03-26"
MCP_APP_MIME_TYPE = "text/html;profile=mcp-app"
MCP_APP_URI = "ui://research-ledger/review-panel"
MCP_NOTES_APP_URI = "ui://research-ledger/field-notes-panel"
MCP_REVIEW_WORKBENCH_URI = "ui://research-ledger/research-review-panel"

_MCP_APP_REVIEW_HTML = """<!doctype html>
<html lang="__HTML_LANG__">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>__PANEL_TITLE__</title>
<style>
__PALETTE__
  * { box-sizing: border-box; }
  body {
    max-width: 860px; margin: auto; padding: clamp(12px, 3vw, 28px);
    color: var(--color-text-primary); background: var(--color-background-primary);
    font: 14px/1.6 var(--font-sans, system-ui, "Microsoft YaHei UI", sans-serif);
    overflow-wrap: anywhere;
  }
  header, .card-head, .actions, .edit-actions { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  header, .card-head { justify-content:space-between; }
  header { padding-bottom:12px; border-bottom:1px solid var(--color-border-primary); }
  h2 { margin:0; font-size:18px; font-weight:650; }
  .hint, .meta, .tag, summary, .empty { color:var(--color-text-secondary); font-size:12px; }
  .hint { margin:12px 0 18px; }
  .card, .empty { padding:clamp(14px, 3vw, 22px); margin-bottom:14px; border:1px solid var(--color-border-primary);
    background:var(--color-background-secondary); border-radius:12px; }
  .title { font-size:16px; font-weight:650; }
  .tag::before { content:""; display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--pivot); margin-right:6px; }
  .tag.deferred::before { background:var(--history); }
  .summary { margin:10px 0; white-space:pre-wrap; line-height:1.75; }
  .meta { margin:6px 0; font-variant-numeric:tabular-nums; }
  summary { cursor:pointer; padding:6px 0; }
  pre, textarea { white-space:pre-wrap; overflow-wrap:anywhere; font:13px/1.65 ui-monospace,Consolas,monospace;
    background:var(--color-background-primary); color:inherit; padding:12px; border:1px solid var(--color-border-secondary);
    border-radius:8px; width:100%; max-height:45vh; overflow:auto; margin:6px 0; }
  textarea { min-height:160px; resize:vertical; }
  .actions { margin-top:12px; padding-top:14px; border-top:1px solid var(--color-border-secondary); gap:8px; }
  button { cursor:pointer; background:transparent; color:inherit; font:inherit; font-size:13px; padding:6px 12px;
    border:1px solid var(--color-border-primary); border-radius:7px; }
  button:hover { border-color:var(--color-text-secondary); }
  :focus-visible { outline:2px solid var(--record); outline-offset:2px; }
  .btn-approve, .confirm-edit { background:var(--color-text-primary); color:var(--color-background-primary); font-weight:600; }
  .btn-dismiss, .err { color:var(--stopped); }
  .ok { color:var(--current); }
  .banner:not(:empty) { padding:10px 0; }
  [hidden] { display:none !important; }
  @media(max-width:500px) { .actions { display:grid; grid-template-columns:1fr 1fr; } button { padding:7px; } }
__BINDING_CSS__
</style>
</head>
<body>
  <header>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      <h2>__PANEL_TITLE__</h2>
      <span id="bindingMount"></span>
    </div>
    <button id="refreshBtn">刷新 / Refresh</button>
  </header>
  <p class="hint" id="reviewMode">正在核对审阅权限…</p>
  <div role="status" aria-live="polite" id="statusBanner" class="banner"></div>
  <div id="cards"><div class="empty">正在加载待审候选决策卡... / Loading proposals...</div></div>

<script>
(() => {
  __APP_BRIDGE__

__PANEL_THEME__

  function showBanner(msg, isError) {
    const el = document.getElementById("statusBanner");
    el.textContent = msg;
    el.className = "banner " + (isError ? "err" : "ok");
  }

  function renderProposals(proposals, canReview) {
    document.getElementById("reviewMode").textContent = canReview === true
      ? "人类审批通道 · 请先核对变更内容"
      : "当前会话仅供查看。请在账本所在电脑打开「决策审阅」桌面窗口（lab review --gui），处理后点击刷新。";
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
        <div class="scope meta"></div>
        <div class="summary"></div>
        <details open><summary>变更内容与依据 / Details</summary>
          <div class="meta audit"></div><pre class="payload"></pre>
        </details>
        <div class="editor" hidden>
          <label>编辑变更内容 / Edit JSON<textarea spellcheck="false"></textarea></label>
          <div class="edit-actions"><button class="confirm-edit">确认批准 / Approve</button><button class="cancel-edit">取消 / Cancel</button></div>
        </div>
        <div class="actions">
          <button class="btn-approve">批准生效 / Approve</button>
          <button class="btn-edit">编辑 / Edit</button>
          <button class="btn-defer">暂缓 / Defer</button>
          <button class="btn-dismiss">丢弃 / Dismiss</button>
        </div>`;
      card.querySelector(".title").textContent = `${p.title} (v${p.proposal_revision})`;
      const deferred = p.status === "deferred";
      const tag = card.querySelector(".tag");
      tag.textContent = deferred ? "暂缓 / Deferred" : "待审 / Pending";
      if (deferred) tag.classList.add("deferred");
      card.querySelector(".scope").textContent = [p.grant_scope, p.event_type].filter(Boolean).join(" · ");
      const summary = p.payload?.summary || p.payload?.objective_summary || p.payload?.reason;
      card.querySelector(".summary").textContent = typeof summary === "string" ? summary : "";
      card.querySelector(".audit").textContent =
        `ID: ${p.proposal_id} | SHA-256: ${(p.content_sha256 || "").slice(0, 12)} | Base seq=${p.base_ledger_seq}`;
      card.querySelector(".payload").textContent = JSON.stringify(p.payload, null, 2);

      if (canReview !== true) {
        card.querySelector(".actions").hidden = true;
        container.appendChild(card);
        continue;
      }
      const editor = card.querySelector(".editor");
      const input = editor.querySelector("textarea");
      const actions = card.querySelector(".actions");
      const edit = card.querySelector(".btn-edit");
      edit.onclick = () => {
        input.value = JSON.stringify(p.payload, null, 2);
        actions.hidden = true;
        editor.hidden = false;
        input.focus();
      };
      card.querySelector(".cancel-edit").onclick = () => {
        editor.hidden = true;
        actions.hidden = false;
        edit.focus();
      };

      async function submit(name, args, message) {
        const buttons = card.querySelectorAll("button");
        buttons.forEach(btn => btn.disabled = true);
        try {
          const result = await postRpc("tools/call", {name, arguments: {proposal_id: p.proposal_id, ...args}});
          if (!result || result.isError) throw new Error(result?.content?.[0]?.text || "操作未完成");
          showBanner(message + " · " + p.proposal_id, false);
          await refresh();
        } catch (err) {
          showBanner(err.message || String(err), true);
          buttons.forEach(btn => btn.disabled = false);
        }
      }
      const approval = {expected_content_sha256:p.content_sha256, approver_id:"human_approver"};
      card.querySelector(".btn-approve").onclick = () => submit("approve_proposal", approval, "已批准生效");
      card.querySelector(".confirm-edit").onclick = () => {
        let data;
        try { data = JSON.parse(input.value); } catch { data = null; }
        if (!data || typeof data !== "object" || Array.isArray(data)) {
          showBanner("请填写有效的 JSON 对象 / Expected a JSON object", true);
          input.focus();
          return;
        }
        return submit("approve_proposal", {...approval, edited_payload:data}, "已修改并批准");
      };
      card.querySelector(".btn-defer").onclick = () => submit("defer_proposal", {}, "已暂缓");
      card.querySelector(".btn-dismiss").onclick = () =>
        submit("dismiss_proposal", {reason:"Dismissed in review panel"}, "已丢弃并记录忽略指纹");

      container.appendChild(card);
    }
  }

  async function refresh() {
    try {
      const res = await postRpc("tools/call", { name: "list_pending_proposals", arguments: {} });
      const data = res && res.structuredContent ? res.structuredContent : null;
      if (data && Array.isArray(data.proposals)) {
        renderProposals(data.proposals, data.can_review);
      } else {
        throw new Error(res?.content?.[0]?.text || "未收到决策列表");
      }
    } catch (err) {
      showBanner("刷新失败: " + (err.message || err), true);
    }
  }

  function onToolResult(sc) {
    if (Array.isArray(sc.proposals)) renderProposals(sc.proposals, sc.can_review);
  }

  const refreshBtn = document.getElementById("refreshBtn");
  refreshBtn.disabled = true;
  refreshBtn.onclick = refresh;
  initializePanel("research-ledger-review", "2.1.0").then(async () => {
    await rlBindingInit({
      mountButtonEl: document.getElementById("bindingMount"),
      onBound: async () => {
        refreshBtn.disabled = false;
        await refresh();
      },
      onUnbound: () => {
        refreshBtn.disabled = true;
        document.getElementById("cards").innerHTML = '<div class="empty">请先选择研究账本 / Select a research ledger first.</div>';
        document.getElementById("reviewMode").textContent = "未绑定研究账本 / No ledger bound";
      }
    });
  }).catch((err) => {
    document.getElementById("cards").textContent = "";
    showBanner("无法连接审阅台 / Review panel unavailable: " + err.message + " (lab review)", true);
  });
})();
</script>
</body>
</html>
"""


class LedgerMCPServer:
    """Standards-compliant MCP JSON-RPC 2.0 server supporting stdio and Streamable HTTP (2025-03-26)."""

    def __init__(
        self,
        ledger: ResearchLedger | None = None,
        *,
        root: Path | None = None,
        mode: str = "core",
        with_review: bool = False,
        lang: str | None = None,
        role_tokens: dict[str, str] | None = None,
        default_role: str = "agent",
        require_auth: bool = False,
        binding_mode: str = "auto",
        bindings_dir: Path | str | None = None,
    ) -> None:
        if mode not in ("core", "full", "notes-only", "review-only"):
            raise ValidationError(
                f"不支持的服务模式：{mode!r}（仅支持 core / full / notes-only / review-only）"
            )
        if binding_mode not in ("auto", "fixed_root", "explicit"):
            raise ValidationError(
                f"不支持的绑定模式：{binding_mode!r}（仅支持 auto / fixed_root / explicit）"
            )
        resolved_binding_mode = (
            ("explicit" if (ledger is None and root is None) else "fixed_root")
            if binding_mode == "auto"
            else binding_mode
        )
        if resolved_binding_mode == "fixed_root" and mode in ("core", "full", "review-only") and ledger is None:
            raise ValidationError(f"{mode} 模式必须提供 ResearchLedger 实例")
        self.binding_mode = resolved_binding_mode
        self.mode = mode
        self.with_review = bool(with_review or mode == "review-only")
        self.ledger = ledger if resolved_binding_mode == "fixed_root" else None
        self.root = (
            ledger.root
            if (resolved_binding_mode == "fixed_root" and ledger is not None)
            else (Path(root).resolve() if (resolved_binding_mode == "fixed_root" and root is not None) else None)
        )
        if lang is not None:
            self.lang = "en" if str(lang).strip().lower().startswith("en") else "zh"
        elif self.ledger is not None and self.ledger.db_path.exists():
            try:
                detected = str(self.ledger.profile.lang or self.ledger.get_meta_snapshot().get("language") or "zh")
            except Exception:
                detected = "zh"
            self.lang = "en" if detected.lower().startswith("en") else "zh"
        else:
            self.lang = "zh"
        self.panel_titles = PANEL_TITLES[self.lang]
        self.evidence = EvidenceStore(self.ledger) if self.ledger is not None else None
        self.notes = (
            FieldNotesStore(self.root, ledger=self.ledger)
            if (resolved_binding_mode == "fixed_root" and self.root is not None and mode in ("full", "notes-only"))
            else None
        )
        self.binding_store = (
            UserBindingStore(config_dir=bindings_dir) if resolved_binding_mode == "explicit" else None
        )
        self._ledger_cache: dict[
            str, tuple[ResearchLedger | None, EvidenceStore | None, FieldNotesStore | None]
        ] = {}
        self._panel_tokens: list[str] = []
        self._client_roots: list[str] = []
        self._client_supports_roots: bool = False
        self._pending_server_requests: dict[str, str] = {}
        self._server_req_seq: int = 0
        self._allow_local_folder_picker: bool = resolved_binding_mode == "explicit"
        self.role_tokens: dict[str, str] = dict(role_tokens or {})
        self.default_role = default_role
        self.require_auth = require_auth
        self.sessions: dict[str, dict[str, Any]] = {}

    def _mint_panel_token(self) -> str:
        tok = f"rlp-{secrets.token_hex(16)}"
        self._panel_tokens.append(tok)
        if len(self._panel_tokens) > 256:
            self._panel_tokens = self._panel_tokens[-256:]
        return tok

    def _is_valid_panel_token(self, token: str | None) -> bool:
        if not token or not isinstance(token, str):
            return False
        return any(hmac.compare_digest(known, token) for known in self._panel_tokens)

    def _panel_binding_config(self) -> dict[str, Any]:
        if self.binding_mode != "explicit":
            return {"multiProject": False, "panelToken": "", "lang": self.lang, "canCreateLedger": False}
        return {
            "multiProject": True,
            "panelToken": self._mint_panel_token(),
            "lang": self.lang,
            "canCreateLedger": self.mode != "review-only",
        }

    def _render_proposal_review_html(self) -> str:
        bridge = render_app_bridge(self._panel_binding_config()) + "\n" + BINDING_WIDGET_JS
        return (
            panel_html(_MCP_APP_REVIEW_HTML, "proposals", self.lang)
            .replace("__PALETTE__", PANEL_PALETTE)
            .replace("__BINDING_CSS__", BINDING_WIDGET_CSS)
            .replace("__PANEL_THEME__", PANEL_THEME_JS)
            .replace("__APP_BRIDGE__", bridge)
        )

    def set_workspace_roots(self, roots: list[str]) -> None:
        """Register host-provided MCP workspace roots (e.g. from roots/list)."""
        self._client_roots = [str(r) for r in roots if str(r or "").strip()]

    def _get_stores_for_root(
        self, root: Path
    ) -> tuple[ResearchLedger | None, EvidenceStore | None, FieldNotesStore | None]:
        canon = str(root.resolve())
        cached = self._ledger_cache.get(canon)
        if cached is not None:
            return cached
        ledger_obj = None if self.mode == "notes-only" else ResearchLedger(Path(canon))
        evidence_obj = EvidenceStore(ledger_obj) if ledger_obj is not None else None
        notes_obj = (
            FieldNotesStore(Path(canon), ledger=ledger_obj)
            if self.mode in ("full", "notes-only")
            else None
        )
        bundle = (ledger_obj, evidence_obj, notes_obj)
        self._ledger_cache[canon] = bundle
        return bundle

    def _build_binding_status(self, ctx: BindingContext) -> dict[str, Any]:
        if self.binding_mode != "explicit" or self.binding_store is None:
            root_str = str(self.root) if self.root is not None else ""
            info = inspect_ledger_dir(root_str, allow_notes_only=(self.mode == "notes-only")) if root_str else {}
            return {
                "binding_mode": "fixed_root",
                "bound": bool(root_str),
                "binding": (
                    {
                        "ledger_root": root_str,
                        "ledger_id": info.get("ledger_id", ""),
                        "project_name": info.get("project_name", root_str),
                        "lang": self.lang,
                        "scope": "fixed_root",
                        "task_plan_id": None,
                        "plans": info.get("plans", []),
                    }
                    if root_str
                    else None
                ),
                "stale_warning": None,
                "capabilities": {
                    "can_bind_window": False,
                    "can_bind_session": False,
                    "session_source": None,
                    "can_bind_workspace": False,
                    "workspace_source": None,
                    "workspace_root": None,
                },
                "known_ledgers": [],
            }

        active, stale_warn = self.binding_store.resolve(
            ctx, allow_notes_only=(self.mode == "notes-only")
        )
        known = self.binding_store.list_known_ledgers(
            workspace_root=ctx.host_workspace_root,
            allow_notes_only=(self.mode == "notes-only"),
        )
        return {
            "binding_mode": "explicit",
            "bound": active is not None,
            "binding": active,
            "stale_warning": stale_warn,
            "capabilities": {
                "can_bind_window": bool(ctx.window_id),
                "can_bind_session": ctx.can_bind_session,
                "session_source": ctx.session_source,
                "can_bind_workspace": ctx.can_bind_workspace,
                "workspace_source": ctx.workspace_source,
                "workspace_root": ctx.host_workspace_root,
                "can_pick_folder": bool(self._allow_local_folder_picker),
            },
            "known_ledgers": known,
        }

    def _binding_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "binding_status",
                "title": "Ledger Binding Status",
                "description": (
                    "Read-only check of the currently bound research ledger for this window/session/workspace "
                    "and available binding capabilities. Never leaks notes or claims from unbound projects."
                ),
                "inputSchema": {"type": "object", "properties": {}},
                "_meta": {"ui": {"visibility": ["app", "model"]}},
            },
            {
                "name": "binding_resume",
                "title": "Resume Approved Research Archive",
                "description": (
                    "Resume an already user-approved research archive for the current workspace directory into this conversation "
                    "by verifying `.research-ledger.json` anchor, same-directory `.research-lab/ledger.sqlite`, or local workspace binding. "
                    "Safe for autonomous agents to call at the start of a new conversation: NEVER creates archives, NEVER binds unanchored "
                    "folders, and NEVER switches an already-bound conversation to a different archive."
                ),
                "inputSchema": {
                    "type": "object",
                    "required": ["workspace_path"],
                    "properties": {
                        "workspace_path": {
                            "type": "string",
                            "description": "Current project workspace directory path to resume a user-approved archive from.",
                        },
                    },
                },
                "_meta": {"ui": {"visibility": ["app", "model"]}},
            },
            {
                "name": "binding_select",
                "title": "Select Research Ledger",
                "description": (
                    "USER-ONLY UI ACTION: Bind a research ledger folder to this window, session, or workspace. "
                    "Autonomous agents MUST NOT call this tool to guess project ownership; ask the user to choose in the panel UI."
                ),
                "inputSchema": {
                    "type": "object",
                    "required": ["ledger_root"],
                    "properties": {
                        "ledger_root": {"type": "string"},
                        "scope": {"type": "string", "enum": ["window", "session", "workspace"], "default": "window"},
                        "task_plan_id": {"type": ["string", "null"]},
                        "inherit_new_sessions": {"type": "boolean", "default": False},
                        "workspace_root": {"type": ["string", "null"]},
                        "write_anchor": {"type": "boolean", "default": False},
                    },
                },
                "_meta": {"ui": {"visibility": ["app"]}},
            },
            {
                "name": "binding_unbind",
                "title": "Unbind Research Ledger",
                "description": "USER-ONLY UI ACTION: Unbind the active ledger for the requested scope without affecting other sessions/windows.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "scope": {"type": "string", "enum": ["auto", "window", "session", "workspace"], "default": "auto"},
                    },
                },
                "_meta": {"ui": {"visibility": ["app"]}},
            },
            {
                "name": "binding_register_ledger",
                "title": "Register Ledger Folder",
                "description": "USER-ONLY UI ACTION: Register an existing local research ledger folder in the user's local picker list.",
                "inputSchema": {
                    "type": "object",
                    "required": ["ledger_root"],
                    "properties": {"ledger_root": {"type": "string"}},
                },
                "_meta": {"ui": {"visibility": ["app"]}},
            },
            *(
                [
                    {
                        "name": "binding_pick_folder",
                        "title": "Browse Local Folder",
                        "description": "USER-ONLY UI ACTION: Open the OS native file-explorer folder picker locally so the user can choose a research archive folder.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "initial_dir": {"type": "string"},
                                "purpose": {"type": "string", "enum": ["create", "open", "workspace"], "default": "create"},
                            },
                        },
                        "_meta": {"ui": {"visibility": ["app"]}},
                    }
                ]
                if self._allow_local_folder_picker
                else []
            ),
            *(
                []
                if self.mode == "review-only"
                else [
                    {
                        "name": "binding_create_ledger",
                        "title": "Create & Bind Research Ledger",
                        "description": "USER-ONLY UI ACTION: Initialize a brand-new research ledger folder (folder + project name; objective/plan optional and fillable after registration) and bind it to the requested scope.",
                        "inputSchema": {
                            "type": "object",
                            "required": ["ledger_root", "project_name"],
                            "properties": {
                                "ledger_root": {"type": "string"},
                                "project_name": {"type": "string"},
                                "profile_name": {
                                    "type": "string",
                                    "enum": ["academic-research", "personal-dev"],
                                    "default": "academic-research",
                                },
                                "objective_summary": {"type": "string"},
                                "plan_summary": {"type": "string"},
                                "lang": {"type": "string", "enum": ["zh", "en"], "default": "zh"},
                                "scope": {"type": "string", "enum": ["window", "session", "workspace"], "default": "window"},
                                "inherit_new_sessions": {"type": "boolean", "default": False},
                                "workspace_root": {"type": ["string", "null"]},
                                "write_anchor": {"type": "boolean", "default": False},
                            },
                        },
                        "_meta": {"ui": {"visibility": ["app"]}},
                    }
                ]
            ),
        ]

    def resolve_role(self, auth_token: str | None, *, require_auth: bool | None = None) -> str:
        enforce = self.require_auth if require_auth is None else require_auth
        if auth_token is None or not str(auth_token).strip():
            if enforce:
                raise AuthenticationError("缺少客户端认证凭据（401 Unauthorized）：远程服务要求提供有效 Bearer Token")
            return self.default_role
        token_str = str(auth_token)
        for known_tok, role in self.role_tokens.items():
            if hmac.compare_digest(known_tok, token_str):
                return role
        raise AuthenticationError("无效的客户端认证凭据（401 Unauthorized）")

    def create_session(self, role: str) -> str:
        sid = f"rls-{secrets.token_hex(16)}"
        self.sessions[sid] = {"role": role}
        return sid

    def delete_session(self, session_id: str) -> bool:
        return self.sessions.pop(session_id, None) is not None

    def _field_notes_tool_definitions(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = [
            {
                "name": "note_capture",
                "title": "Capture Field Note",
                "description": (
                    "Capture a user-selected verbatim excerpt into a physical bucket with automatic objective context snapshot. "
                    "STRICT ANTI-POLLUTION: NEVER pass AI summaries, interpretations, or analysis; copy user prompts & excerpt verbatim."
                ),
                "inputSchema": {
                    "type": "object",
                    "required": ["excerpt_verbatim"],
                    "properties": {
                        "excerpt_verbatim": {
                            "type": "string",
                            "description": "Exact user-selected snippet to save verbatim (do not summarize or paste full reply).",
                        },
                        "bucket": {
                            "type": "string",
                            "description": "Bucket ID, alias, or label (omit unless the user selects a bucket, defaults to Unclassified).",
                        },
                        "human_intent_verbatim": {
                            "type": "string",
                            "description": "Optional short verbatim note in the user's own words (leave empty if omitted).",
                        },
                        "intent_input_mode": {
                            "type": "string",
                            "enum": ["voice_verbatim", "text_short", "none"],
                        },
                        "user_prompts_verbatim": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional original triggering question, only if available and permitted. Never infer intent or copy a whole conversation.",
                        },
                        "source_tool": {
                            "type": "string",
                            "description": "Source AI or tool name (e.g. Claude, Gemini, GPT, DeepSeek, Codex).",
                        },
                        "origin_ref": {"type": "string"},
                        "trigger_condition": {
                            "type": "string",
                            "description": "Optional IF-THEN memo for conditional reserve notes.",
                        },
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_NOTES_APP_URI}},
            },
            {
                "name": "note_open",
                "title": self.panel_titles["notes"],
                "description": "Open the Field Notes panel without fetching any previous excerpts.",
                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                "_meta": {
                    "ui": {"resourceUri": MCP_NOTES_APP_URI},
                    "com.google.antigravity/ui": {
                        "entrypoints": [
                            {"type": "aux_pane", "title": self.panel_titles["notes"]},
                            {"type": "global", "title": self.panel_titles["notes"]},
                        ]
                    },
                    "openai/ui": {
                        "entrypoints": [
                            {"type": "thread"},
                            {"type": "global"},
                        ]
                    },
                },
            },
            {
                "name": "note_pull",
                "title": "Read Field Notes",
                "description": (
                    "Read matching original notes only on explicit request. Use note_open to open the panel. "
                    "Missing intent is unknown. Never infer why a user saved an excerpt. "
                    "Label requested analysis as a current suggestion and keep it out of the original record."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "bucket": {"type": "string"},
                        "status": {"type": "string", "enum": ["raw", "linked", "consumed", "archived"]},
                        "linked_node": {"type": "string"},
                        "query": {"type": "string"},
                        "min_seq": {"type": "integer"},
                        "max_seq": {"type": "integer"},
                        "limit": {"type": "integer", "default": 20},
                        "include_archived": {"type": "boolean", "default": False},
                        "include_ai_speculation": {"type": "boolean", "default": False},
                    },
                },
            },
            {
                "name": "note_mark",
                "title": "Mark or Move Field Note",
                "description": "Update a Field Note's frontmatter (bucket, status, linked_nodes, trigger_condition) without mutating immutable body.",
                "inputSchema": {
                    "type": "object",
                    "required": ["note_id"],
                    "properties": {
                        "note_id": {"type": "string"},
                        "bucket": {"type": "string"},
                        "status": {"type": "string", "enum": ["raw", "linked", "consumed", "archived"]},
                        "linked_nodes": {"type": "array", "items": {"type": "string"}},
                        "add_nodes": {"type": "array", "items": {"type": "string"}},
                        "trigger_condition": {"type": "string"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_NOTES_APP_URI}},
            },
            {
                "name": "note_manage_buckets",
                "title": "Manage Field Note Buckets",
                "description": "List, create, edit/rename, or safely delete custom physical buckets (deleting a non-empty bucket migrates notes to archive_discarded by default).",
                "inputSchema": {
                    "type": "object",
                    "required": ["action"],
                    "properties": {
                        "action": {"type": "string", "enum": ["list", "create", "update", "delete"]},
                        "bucket_ref": {"type": "string"},
                        "bucket_id": {"type": "string"},
                        "new_id": {"type": "string"},
                        "label": {"type": "string"},
                        "label_en": {"type": "string"},
                        "alias": {"type": "string"},
                        "description": {"type": "string"},
                        "move_notes_to": {"type": "string", "default": "archive_discarded"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_NOTES_APP_URI}},
            },
        ]
        if self.mode == "full" and (self.ledger is not None or self.binding_mode == "explicit"):
            tools.append(
                {
                    "name": "note_promote",
                    "title": "Promote Field Note to Ledger",
                    "description": "Explicitly promote a mature Field Note into a formal 04 draft plan or gated proposal, marking the note consumed.",
                    "inputSchema": {
                        "type": "object",
                        "required": ["note_id", "target", "title"],
                        "properties": {
                            "note_id": {"type": "string"},
                            "target": {"type": "string", "enum": ["draft_plan", "proposal"]},
                            "title": {"type": "string"},
                            "plan_id": {"type": "string"},
                            "topic_key": {"type": "string"},
                            "event_type": {"type": "string"},
                            "grant_scope": {"type": "string"},
                            "payload": {
                            "type": "object",
                            "description": (
                                "Required keys by event_type — "
                                "activate_dataset_or_protocol: dataset_ref and/or protocol_ref (NOT dataset_id/protocol_id); "
                                "change_active_objective: objective_summary and/or plan_summary; "
                                "approve_experiment_plan: plan_id, title (plus dataset_ref/protocol_ref/thresholds); "
                                "adjudicate_claim_status: claim_id, new_status."
                            ),
                        },
                        },
                    },
                }
            )
        return tools

    def _research_review_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "review_open",
                "title": self.panel_titles["review"],
                "description": (
                    "Open the read-only Research Review workbench (Roadmap Evolution, Experiments & Compare, "
                    "Research Timeline Replay) without reading Field Notes or mutating the ledger."
                ),
                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                "_meta": {
                    "ui": {"resourceUri": MCP_REVIEW_WORKBENCH_URI},
                    "com.google.antigravity/ui": {
                        "entrypoints": [
                            {"type": "aux_pane", "title": self.panel_titles["review"]},
                            {"type": "global", "title": self.panel_titles["review"]},
                        ]
                    },
                    "openai/ui": {
                        "entrypoints": [
                            {"type": "thread"},
                            {"type": "global"},
                        ]
                    },
                },
            },
            {
                "name": "review_roadmap",
                "title": "Research Roadmap Evolution",
                "description": "Read-only research route evolution graph from 00/01/04/05/06/07 aligned with 08 (missing links stay Unlinked).",
                "inputSchema": {"type": "object", "properties": {}},
                "_meta": {"ui": {"resourceUri": MCP_REVIEW_WORKBENCH_URI}},
            },
            {
                "name": "review_experiments",
                "title": "Experiments Panorama & Comparison",
                "description": "Read-only filterable experiment panorama and side-by-side comparison across 03-06 (separates execution vs citability; never ranks non-comparable runs).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "plan_id": {"type": "string"},
                        "execution_status": {"type": "string"},
                        "claim_status": {"type": "string"},
                        "since": {"type": "string"},
                        "until": {"type": "string"},
                        "query": {"type": "string"},
                        "compare_batch_ids": {"type": "array", "items": {"type": "string"}},
                        "baseline_batch_id": {"type": "string"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_REVIEW_WORKBENCH_URI}},
            },
            {
                "name": "review_timeline",
                "title": "Research Timeline Replay",
                "description": "Read-only replay of TIMELINE.md milestones, including batches, failures and decisions, by ledger_seq (separates later revisions/downgrades and marks unreconstructible items).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "at_seq": {"type": "integer"},
                        "handoff": {"type": "boolean", "default": False,
                                    "description": "Compact task summaries through at_seq with attention counts, sample event sequences and visible evidence links. Use separately from other modes. Not citation approval."},
                        "task_id": {"type": "string", "description": "Exact task ID for handoff only. Scopes remain separate."},
                        "plan_id": {"type": "string", "description": "Exact plan ID for handoff only."},
                        "history_preview": {"type": "boolean", "default": False,
                                            "description": "Read-only candidate runs, exceptions, unclassified runs and active links through at_seq. Use alone. No approval or write."},
                        "navigation": {"type": "boolean", "default": False,
                                       "description": "Include current task navigation across all dates, separate from the at_seq replay snapshot."},
                        "grouped": {"type": "boolean", "default": False,
                                    "description": "Return a task/group/run index through at_seq instead of a replay snapshot. Use grouped=false to inspect individual sequences."},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_REVIEW_WORKBENCH_URI}},
            },
            {
                "name": "review_source",
                "title": "Read Traceable Source",
                "description": "Read-only authorized ledger document (00-08, TIMELINE) or ev:// evidence slice for traceability.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "string"},
                        "evidence_ref": {"type": "string"},
                        "record_id": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 16384},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_REVIEW_WORKBENCH_URI}},
            },
        ]

    def tool_definitions(self) -> list[dict[str, Any]]:
        binding_tools = self._binding_tool_definitions() if self.binding_mode == "explicit" else []
        if self.mode == "notes-only":
            return [*self._field_notes_tool_definitions(), *binding_tools]
        if self.mode == "review-only":
            return [*self._research_review_tool_definitions(), *binding_tools]
        vocab = self.ledger.vocab if self.ledger is not None else DEFAULT_VOCAB
        # A multi-project server can list tools before the workspace is bound.
        engineering = self.ledger is None or self.ledger.profile.profile_name == "personal-dev"
        def enum_hint(domain: str) -> str:
            # The schema already supplies the machine-readable values in this order.
            return "Enum order: " + " | ".join(
                vocab.bilingual_label(domain, value) for value in vocab.allowed_values(domain)
            )

        summary_fields = {"timeline_group": timeline_group_schema()}
        if engineering:
            summary_fields.update({
                "validation_scope": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Multiple applicable tags: automated, simulated, real_client, real_device, production, manual. Omit if unknown.",
                },
                "validation_note": {"type": "string", "description": "Observed coverage and untested conditions. Not an approval."},
            })
        discussion_hint = (
            "In personal-dev use this only for plans and consensus. "
            "Use record_batch for tests and record_claim for key findings. " if engineering else ""
        )
        return [
            {
                "name": "get_current_status",
                "title": "Current Progress (06 / 08)" if engineering else "Current Progress (08)",
                "description": (
                    "Read current progress (personal-dev 06 or research 08), ledger sequence, conflicts and approved findings."
                    if engineering else "Read the single active progress view (08), ledger sequence, open conflicts, and citable claims."
                ),
                "inputSchema": {"type": "object", "properties": {
                    "view": {"type": "string", "enum": ["full", "compact", "brief", "window"], "default": "full",
                             "description": "Brief for handoff: discussions in JSON only, sampled IDs for repeated finished runs. Compact keeps every ID. Full restores original order. Window pages newest batches first (default 10). Filters only apply to window."},
                    **PAGE_FIELDS,
                    "plan_id": {"type": "string", "minLength": 1},
                    "attention_only": {"type": "boolean", "description": "Non-finished, verification problems or drift."}
                }},
            },
            {
                "name": "list_evidence",
                "title": "List Evidence",
                "description": "List registered read-only evidence artifacts and precomputed summaries filtered by caller role visibility. Summary pages (default 10) return IDs, hashes and availability. Use evidence_id for details.",
                "inputSchema": {"type": "object", "properties": {
                    **PAGE_FIELDS,
                    "view": {"type": "string", "enum": ["full", "summary"]},
                    "evidence_id": {"type": "string", "minLength": 1},
                }},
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
                            "description": enum_hint("evidence_visibility"),
                        },
                        "content_base64": {"type": "string"},
                        "size_bytes": {"type": "integer"},
                        "sha256": {"type": "string"},
                        "source_host": {"type": "string"},
                        "summary": {"type": "object"},
                        "on_content_change": {"type": "string", "enum": ["error", "new_version"], "default": "error"},
                    },
                },
            },
            {
                "name": "list_timeline_groups",
                "title": "Recent timeline groups",
                "description": "Before recording a run, find stable task and group IDs in this plan. Duplicate pairs are zero-based indices into groups, never permission to merge.",
                "inputSchema": {"type":"object","required":["plan_id"],"additionalProperties":False,
                                "properties":{"plan_id":{"type":"string"},"limit":{"type":"integer","minimum":1,"maximum":50,"default":10}}},
            },
            {
                "name": "get_plan",
                "title": "Read plan",
                "description": "Read one plan with status, parent link and full draft fields. Returns null if absent.",
                "inputSchema": {"type": "object", "required": ["plan_id"], "additionalProperties": False,
                                "properties": {"plan_id": {"type": "string"},
                                               "include_groups": {"type": "boolean", "description": "Include list_timeline_groups snapshot."}}},
            },
            {
                "name": "save_discussion",
                "title": "Save a non-executable discussion",
                "description": (
                    "Save a concise handoff, never authorization. Read get_current_status.discussions "
                    "before editing. Reuse topic_key and pass expected_event_id for updates. "
                    f"{discussion_hint}Only human_approver can confirm or decline an unchanged saved version."
                ),
                "inputSchema": {
                    "type": "object", "required": ["topic_key", "title", "summary"],
                    "additionalProperties": False,
                    "properties": {
                        "topic_key": {"type": "string", "maxLength": 100},
                        "title": {"type": "string", "maxLength": 180},
                        "summary": {"type": "string", "maxLength": 2000},
                        "source": {"type": "string", "enum": ["agent_proposal", "joint_discussion"]},
                        "confirmation": {"type": "string", "enum": ["pending", "discussing", "confirmed", "declined"]},
                        "expected_event_id": {"type": "string"},
                    },
                },
            },
            {
                "name": "draft_plan",
                "title": "Create or replace a draft plan",
                "description": (
                    "Write a complete draft, never approve. Read get_plan first. Omitted settings reset to "
                    "defaults except the immutable derived_from link. Use a new ID to fork a frozen plan."
                ),
                "inputSchema": {
                    "type": "object", "required": ["plan_id", "title"], "additionalProperties": False,
                    "properties": {
                        "plan_id": {"type": "string", "minLength": 1},
                        "title": {"type": "string", "minLength": 1},
                        "is_exploratory": {"type": "boolean", "default": False},
                        "dataset_ref": {"type": "string"}, "protocol_ref": {"type": "string"},
                        "thresholds": {"type": "object"}, "notes": {"type": "string"},
                        "derived_from": {"type": "string", "description": "Explicit existing parent ID only"},
                    },
                },
            },
            {
                "name": "record_batch",
                "title": "Record Batch",
                "description": (
                    "Record batch execution and verification. In personal-dev every test, regression or device run must "
                    "be recorded, including failures. Agents use pending_verify. Use record_claim for key "
                    "results. This does not grant citability or release approval."
                    if engineering else "Record batch execution & verification status (engineering status only; does not grant citability)."
                ),
                "inputSchema": {
                    "type": "object",
                    "required": ["batch_id", "plan_id", "execution_status", "verification_status", "manifest_sha256"],
                    "properties": {
                        "batch_id": {"type": "string"},
                        "plan_id": {"type": "string"},
                        "execution_status": {
                            "type": "string",
                            "enum": vocab.allowed_values("execution_status"),
                            "description": enum_hint("execution_status"),
                        },
                        "verification_status": {
                            "type": "string",
                            "enum": vocab.allowed_values("verification_status"),
                            "description": enum_hint("verification_status"),
                        },
                        "manifest_sha256": {"type": "string"},
                        "config_version": {"type": "string"},
                        "dataset_ref": {"type": "string"},
                        "protocol_ref": {"type": "string"},
                        "summary": {
                            "type": "object",
                            "description": "Optional run metadata. Preserve existing fields and evidence references.",
                            "properties": summary_fields,
                        },
                    },
                },
            },
            {
                "name": "record_claim",
                "title": "Record Claim",
                "description": (
                    "Record a concrete claim by 5-tuple key (starts unapproved; conflicting value opens scoped conflict). "
                    "In personal-dev register key findings after record_batch or reconcile. Map target, "
                    "configuration and check to pool_id, comparison_id and metric_name. No invented metrics or release "
                    "approval."
                    if engineering else "Record a concrete claim by 5-tuple key (starts unapproved; conflicting value opens scoped conflict)."
                ),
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
                            "description": enum_hint("gated_event_type"),
                        },
                        "title": {"type": "string"},
                        "grant_scope": {"type": "string"},
                        "payload": {
                            "type": "object",
                            "description": (
                                "Required keys by event_type — "
                                "activate_dataset_or_protocol: dataset_ref and/or protocol_ref (NOT dataset_id/protocol_id); "
                                "change_active_objective: objective_summary and/or plan_summary; "
                                "approve_experiment_plan: plan_id, title (plus dataset_ref/protocol_ref/thresholds); "
                                "adjudicate_claim_status: claim_id, new_status."
                            ),
                        },
                        "approval_receipt": {"type": "object"},
                    },
                },
                "_meta": {"ui": {"resourceUri": MCP_APP_URI}},
            },
            {
                "name": "list_pending_proposals",
                "title": self.panel_titles["proposals"],
                "description": "List pending decision proposals and open the interactive MCP Apps review panel (accepts empty {}).",
                "inputSchema": {"type": "object", "properties": {}},
                "_meta": {
                    "ui": {"resourceUri": MCP_APP_URI},
                    "com.google.antigravity/ui": {
                        "entrypoints": [
                            {"type": "aux_pane", "title": self.panel_titles["proposals"]},
                            {"type": "global", "title": self.panel_titles["proposals"]},
                        ]
                    },
                    "openai/ui": {"entrypoints": [{"type": "thread"}, {"type": "global"}]},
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
            *(self._field_notes_tool_definitions() if self.mode == "full" else []),
            *(self._research_review_tool_definitions() if self.with_review else []),
            *binding_tools,
        ]

    def _require_user_binding_authority(self, role: str, panel_token: str | None) -> None:
        if role == "human_approver" or self._is_valid_panel_token(panel_token):
            return
        if isinstance(panel_token, str) and panel_token.startswith("rlp-"):
            raise PermissionDeniedError(
                "403 Forbidden：当前面板会话已随 MCP 服务重启过期，请关闭此面板标签页并重新打开后再试"
            )
        raise PermissionDeniedError(
            "403 Forbidden：禁止 Agent 自行推断或绑定研究账本；请由用户在插件界面手动选择账本，或使用 `lab bind` 命令绑定"
        )

    def _handle_binding_tool(
        self,
        name: str,
        args: dict[str, Any],
        ctx: BindingContext,
        *,
        role: str,
        panel_token: str | None,
    ) -> dict[str, Any]:
        if name == "binding_status":
            return self._build_binding_status(ctx)
        if self.binding_mode != "explicit" or self.binding_store is None:
            raise ValidationError("当前服务以固定单项目模式（--root）启动，不支持动态切换账本")
        allow_notes_only = self.mode == "notes-only"
        if name == "binding_resume":
            ws_arg = str(args.get("workspace_path") or "").strip()
            if not ws_arg:
                raise ValidationError("请提供当前工作区路径（workspace_path）以核验已批准的研究档案锚点")
            return self.binding_store.resume_from_workspace(ctx, ws_arg, allow_notes_only=allow_notes_only)
        self._require_user_binding_authority(role, panel_token)
        if name == "binding_pick_folder":
            if not self._allow_local_folder_picker:
                raise PermissionDeniedError("当前远端/非本机模式不支持打开本机文件资源管理器（403 Forbidden）")
            purpose = str(args.get("purpose") or "create")
            if self.lang == "en":
                dlg_title = {
                    "open": "Select Existing Research Archive Folder",
                    "workspace": "Select Project Workspace Folder to Anchor",
                }.get(purpose, "Select Folder for New Research Archive")
            else:
                dlg_title = {
                    "open": "选择已有研究档案文件夹",
                    "workspace": "选择要关联的项目工作区文件夹",
                }.get(purpose, "选择新研究档案存放文件夹")
            return pick_local_folder(
                title=dlg_title,
                initial_dir=str(args.get("initial_dir") or "").strip() or None,
            )
        if name == "binding_register_ledger":
            self.binding_store.register_ledger(str(args["ledger_root"]), allow_notes_only=allow_notes_only)
            return self._build_binding_status(ctx)
        if name == "binding_select":
            self.binding_store.bind(
                ctx,
                str(args["ledger_root"]),
                scope=str(args.get("scope") or "window"),
                task_plan_id=args.get("task_plan_id"),
                inherit_new_sessions=bool(args.get("inherit_new_sessions", False)),
                allow_notes_only=allow_notes_only,
                workspace_root=args.get("workspace_root"),
                write_anchor=bool(args.get("write_anchor", False)),
            )
            return self._build_binding_status(ctx)
        if name == "binding_unbind":
            self.binding_store.unbind(ctx, scope=str(args.get("scope") or "auto"))
            return self._build_binding_status(ctx)
        if name == "binding_create_ledger":
            if self.mode == "review-only":
                raise PermissionDeniedError("只读 review-only 复盘扩展禁止新建或写入研究账本（403 Forbidden）")
            self.binding_store.create_and_bind(
                ctx,
                str(args["ledger_root"]),
                project_name=str(args.get("project_name") or ""),
                objective_summary=str(args.get("objective_summary") or ""),
                plan_summary=str(args.get("plan_summary") or ""),
                lang=str(args.get("lang") or self.lang),
                profile_name=str(args.get("profile_name") or "academic-research"),
                scope=str(args.get("scope") or "window"),
                inherit_new_sessions=bool(args.get("inherit_new_sessions", False)),
                workspace_root=args.get("workspace_root"),
                write_anchor=bool(args.get("write_anchor", False)),
            )
            return self._build_binding_status(ctx)
        raise ValidationError(f"未知绑定工具：{name}")

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        auth_token: str | None = None,
        require_auth: bool | None = None,
        request_meta: dict[str, Any] | None = None,
        http_session_id: str | None = None,
    ) -> dict[str, Any]:
        args = dict(arguments or {})
        window_id = args.pop("_window_id", None)
        panel_token = args.pop("_panel_token", None)
        role = self.resolve_role(auth_token, require_auth=require_auth)

        ctx = extract_binding_context(
            request_meta=request_meta,
            http_session_id=http_session_id,
            workspace_roots=self._client_roots,
            window_id=window_id if isinstance(window_id, str) else None,
        )

        if name.startswith("binding_"):
            return self._handle_binding_tool(name, args, ctx, role=role, panel_token=panel_token)

        # Resolve active stores per-request (NEVER mutate shared self.ledger / self.notes across concurrent contexts!)
        active_ledger = self.ledger
        active_evidence = self.evidence
        active_notes = self.notes
        active_binding: dict[str, Any] | None = None

        if self.binding_mode == "explicit":
            assert self.binding_store is not None
            active_binding, stale_warn = self.binding_store.resolve(
                ctx, allow_notes_only=(self.mode == "notes-only")
            )
            if active_binding is None:
                # Panel entrypoints may still open so the user sees the Ledger Picker UI without silent writes
                if name == "note_open" and self.mode in ("full", "notes-only"):
                    if role == "blind_reviewer":
                        raise PermissionDeniedError("盲核审阅角色禁止读写科研现场笔记（403 Forbidden）")
                    return {"panel": "field-notes", "binding_required": True, "binding": None, "stale_warning": stale_warn}
                if name == "review_open" and self.with_review:
                    return {"panel": "research-review", "binding_required": True, "binding": None, "stale_warning": stale_warn}
                if name == "list_pending_proposals" and self.mode in ("core", "full"):
                    return {
                        "proposals": [],
                        "can_review": False,
                        "binding_required": True,
                        "binding": None,
                        "stale_warning": stale_warn,
                        "message": (
                            "No research ledger bound for this window/session. Select a ledger folder first."
                            if self.lang == "en"
                            else "当前窗口/会话尚未绑定研究账本，请先在界面选择目标账本文件夹（禁止未绑定时静默读写）。"
                        ),
                    }
                status_info = self._build_binding_status(ctx)
                raise LedgerUnboundError(
                    (
                        "No research ledger is bound for this window/session; refusing to read or write to avoid cross-project contamination. "
                        "Ask the user to select a ledger folder in the plugin panel or bind via `lab bind`."
                        if self.lang == "en"
                        else "当前会话/窗口尚未绑定研究账本，已拦截读写操作以防跨项目混写。请由用户在插件面板中选择目标账本文件夹，或先通过 `lab bind` 绑定。"
                    ),
                    binding_info=status_info,
                )
            active_ledger, active_evidence, active_notes = self._get_stores_for_root(
                Path(active_binding["ledger_root"])
            )

        # Field Notes optional extension tools (only enabled in `full` or `notes-only` modes; blocked for blind_reviewer)
        if name.startswith("note_"):
            if self.mode == "core" or active_notes is None:
                raise ValidationError(
                    "Field Notes 扩展未启用（当前为默认 core 模式）；请使用 `--with-notes` / `--mode full` 或 `--mode notes-only` 启动"
                )
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色禁止读写科研现场笔记（403 Forbidden）")
            if name == "note_open":
                # The view loads bucket metadata after its own UI handshake.
                if self.binding_mode == "explicit":
                    return {"panel": "field-notes", "binding_required": False, "binding": active_binding}
                return {"panel": "field-notes"}
            if name == "note_capture":
                known_keys = {
                    "excerpt_verbatim",
                    "bucket",
                    "human_intent_verbatim",
                    "intent_input_mode",
                    "user_prompts_verbatim",
                    "source_tool",
                    "origin_ref",
                    "trigger_condition",
                    "capturer_id",
                }
                extra_fields = {k: v for k, v in args.items() if k not in known_keys}
                return active_notes.capture_note(
                    excerpt_verbatim=str(args.get("excerpt_verbatim") or ""),
                    bucket=args.get("bucket"),
                    human_intent_verbatim=str(args.get("human_intent_verbatim") or ""),
                    intent_input_mode=args.get("intent_input_mode"),
                    user_prompts_verbatim=args.get("user_prompts_verbatim"),
                    source_tool=str(args.get("source_tool") or ""),
                    origin_ref=str(args.get("origin_ref") or ""),
                    trigger_condition=str(args.get("trigger_condition") or ""),
                    capturer_id=str(args.get("capturer_id") or role),
                    extra_fields=extra_fields or None,
                )
            if name == "note_pull":
                return active_notes.pull_notes(
                    bucket=args.get("bucket"),
                    status=args.get("status"),
                    linked_node=args.get("linked_node"),
                    query=args.get("query"),
                    min_seq=args.get("min_seq"),
                    max_seq=args.get("max_seq"),
                    limit=int(args.get("limit", 20)),
                    include_archived=bool(args.get("include_archived", False)),
                    include_ai_speculation=bool(args.get("include_ai_speculation", False)),
                )
            if name == "note_mark":
                return active_notes.mark_note(
                    note_id=str(args["note_id"]),
                    bucket=args.get("bucket"),
                    status=args.get("status"),
                    linked_nodes=args.get("linked_nodes"),
                    add_nodes=args.get("add_nodes"),
                    trigger_condition=args.get("trigger_condition"),
                )
            if name == "note_manage_buckets":
                act = str(args.get("action") or "list")
                if act == "list":
                    return {
                        "buckets": active_notes.list_buckets(),
                        "last_source_tool": active_notes.get_last_source_tool(),
                    }
                if act == "create":
                    return active_notes.create_bucket(
                        bucket_id=args.get("bucket_id"),
                        label=str(args.get("label") or ""),
                        label_en=args.get("label_en"),
                        alias=args.get("alias"),
                        description=str(args.get("description") or ""),
                    )
                if act == "update":
                    return active_notes.update_bucket(
                        bucket_ref=str(args["bucket_ref"]),
                        label=args.get("label"),
                        label_en=args.get("label_en"),
                        alias=args.get("alias"),
                        description=args.get("description"),
                        new_id=args.get("new_id"),
                    )
                if act == "delete":
                    return active_notes.delete_bucket(
                        bucket_ref=str(args["bucket_ref"]),
                        move_notes_to=str(args.get("move_notes_to") or "archive_discarded"),
                    )
                raise ValidationError(f"不支持的分桶操作：{act}")
            if name == "note_promote":
                if self.mode == "notes-only" or active_ledger is None:
                    raise ValidationError("独立 notes-only 模式未挂载正式账本，不支持 note_promote")
                res = active_notes.promote_note(
                    note_id=str(args["note_id"]),
                    target=str(args["target"]),
                    title=str(args["title"]),
                    plan_id=args.get("plan_id"),
                    topic_key=args.get("topic_key"),
                    event_type=args.get("event_type"),
                    grant_scope=args.get("grant_scope"),
                    payload=args.get("payload"),
                    actor=role,
                )
                sync_append_only_projections(active_ledger)
                return res

        # Research Review optional read-only extension (independent of Field Notes; never reads notes/)
        if name.startswith("review_"):
            if not self.with_review or active_ledger is None:
                raise ValidationError(
                    "Research Review 扩展未启用；请使用 `--with-review` 或 `--mode review-only` 启动"
                )
            if name == "review_open":
                if self.binding_mode == "explicit":
                    return {"panel": "research-review", "binding_required": False, "binding": active_binding}
                return {"panel": "research-review"}
            from .review import (
                build_experiments_view,
                build_roadmap_view,
                build_timeline_replay_view,
                read_traceable_source,
            )

            if name == "review_roadmap":
                return build_roadmap_view(active_ledger, role=role, lang=self.lang)
            if name == "review_experiments":
                return build_experiments_view(
                    active_ledger,
                    role=role,
                    lang=self.lang,
                    plan_id=args.get("plan_id"),
                    execution_status=args.get("execution_status"),
                    claim_status=args.get("claim_status"),
                    since=args.get("since"),
                    until=args.get("until"),
                    query=args.get("query"),
                    compare_batch_ids=args.get("compare_batch_ids"),
                    baseline_batch_id=args.get("baseline_batch_id"),
                )
            if name == "review_timeline":
                at_seq = args.get("at_seq")
                return build_timeline_replay_view(
                    active_ledger,
                    role=role,
                    lang=self.lang,
                    handoff=args.get("handoff") is True,
                    task_id=args.get("task_id"), plan_id=args.get("plan_id"),
                    history_preview=args.get("history_preview") is True,
                    grouped=args.get("grouped") is True,
                    navigation=args.get("navigation") is True,
                    at_seq=int(at_seq) if at_seq is not None else None,
                )
            if name == "review_source":
                return read_traceable_source(
                    active_ledger,
                    role=role,
                    doc_id=args.get("doc_id"),
                    evidence_ref=args.get("evidence_ref"),
                    record_id=args.get("record_id"),
                    offset=int(args.get("offset", 0)),
                    limit=int(args.get("limit", 16384)),
                )
            raise ValidationError(f"未知 Research Review 工具：{name}")

        if self.mode == "review-only":
            raise PermissionDeniedError(f"只读 review-only 复盘扩展禁止调用非复盘工具：{name}")

        if self.mode == "notes-only" or active_ledger is None or active_evidence is None:
            raise ValidationError(f"当前处于独立 notes-only 模式，未启用账本工具：{name}")

        if name == "get_current_status":
            view = args.get("view", "full")
            if view not in ("full", "compact", "brief", "window"):
                raise ValidationError("view must be full, compact, brief or window")
            if view != "window" and args.keys() & {"limit", "offset", "attention_only", "plan_id"}:
                raise ValidationError("Batch filters require view=window")
            state = active_ledger.fetch_progress_state(include_discussions=role != "blind_reviewer")
            extra = {}
            if view == "window":
                state, extra["batch_page"] = batch_page(state, args)
            return {
                **extra,
                "ledger_seq": state["meta"]["ledger_seq"],
                "meta": state["meta"],
                "markdown_08": render_progress_snapshot(
                    active_ledger, state, compact=view == "compact", brief=view == "brief"
                ),
                "discussions": state["discussions"],
            }

        if name == "list_evidence":
            view = args.get("view", "full")
            if view not in ("summary", "full"):
                raise ValidationError("Expected full or summary")
            if view == "summary" or args.keys() & {"offset", "limit", "evidence_id"}:
                offset, limit = page_bounds(args)
                key = args.get("evidence_id")
                if "evidence_id" in args and (not isinstance(key, str) or not key.strip()):
                    raise ValidationError("Expected a non-empty evidence_id")
                seq, total, items = active_evidence.evidence_page(
                    role=role, offset=offset, limit=limit, key=key, summary=view == "summary"
                )
                return {"role": role, "items": items, "ledger_seq": seq,
                        "page": page_info(total, offset, limit)}
            return {"role": role, "items": active_evidence.list_evidence(role=role)}

        if name == "read_evidence_slice":
            return active_evidence.read_evidence_slice(
                evidence_ref=str(args["evidence_ref"]),
                role=role,
                offset=int(args.get("offset", 0)),
                limit=int(args.get("limit", 8192)),
            )

        if name == "upload_evidence":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色禁止上传篡改证据库（403 Forbidden）")
            max_auto = active_ledger.profile.evidence_auto_host_max_bytes
            filename = str(args["filename"])
            visibility = str(args["visibility"])
            summary = dict(args.get("summary") or {})
            source_host = str(args.get("source_host") or "remote-client")
            on_content_change = str(args.get("on_content_change") or "error")

            if "content_base64" in args and args["content_base64"] is not None:
                raw = base64.b64decode(str(args["content_base64"]))
                if len(raw) > max_auto:
                    raise EvidenceSecurityError(
                        f"单次直传内容超过 20MB 上限（{len(raw)} > {max_auto}），请先登记 local_only 摘要后按需 push"
                    )
                with tempfile.TemporaryDirectory() as td:
                    tmp_path = Path(td) / Path(filename).name
                    tmp_path.write_bytes(raw)
                    return active_evidence.register_file(
                        source_path=tmp_path,
                        evidence_id=args.get("evidence_id"),
                        visibility=visibility,
                        summary=summary,
                        source_host=source_host,
                        expected_sha256=args.get("sha256"),
                        on_content_change=on_content_change,
                        actor=role,
                    )

            return active_evidence.register_local_only(
                filename=filename,
                size_bytes=int(args.get("size_bytes", 0)),
                sha256_hex=str(args.get("sha256", "")),
                visibility=visibility,
                summary=summary,
                evidence_id=args.get("evidence_id"),
                source_host=source_host,
                on_content_change=on_content_change,
                actor=role,
            )

        if name == "save_discussion":
            if role == "blind_reviewer":
                raise PermissionDeniedError("Blind reviewers cannot edit discussions")
            required = {"topic_key", "title", "summary"}
            if not required <= args.keys() or args.keys() - required - {"source", "confirmation", "expected_event_id"}:
                raise ValidationError("Unexpected or missing discussion fields")
            result = active_ledger.save_discussion(**args, actor=role)
            sync_append_only_projections(active_ledger)
            return result

        if name == "list_timeline_groups":
            from .group_directory import list_groups
            if role == "blind_reviewer":
                raise PermissionDeniedError("Blind reviewers cannot browse group membership")
            return list_groups(active_ledger, args.get("plan_id"), args.get("limit",10))

        if name in ("get_plan", "draft_plan"):
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核角色不能访问方案详情或编辑草稿（403 Forbidden）")
            plan_id = args.get("plan_id")
            if not isinstance(plan_id, str) or not plan_id.strip():
                raise ValidationError("plan_id is required")
            if name == "get_plan":
                include_groups = args.get("include_groups", False)
                if type(include_groups) is not bool:
                    raise ValidationError("include_groups must be boolean")
                if include_groups:
                    from .group_directory import list_groups
                    return list_groups(active_ledger, plan_id, include_plan=True)
                return {"plan": active_ledger.get_plan(plan_id)}
            allowed = {"plan_id", "title", "dataset_ref", "protocol_ref", "thresholds",
                       "is_exploratory", "notes", "derived_from"}
            if "title" not in args or set(args) - allowed:
                raise ValidationError("draft_plan requires title and accepts only draft fields")
            res = active_ledger.upsert_draft_plan(**args, actor=role)
            sync_append_only_projections(active_ledger)
            return {**res, "plan_id": plan_id}

        if name == "record_batch":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权写入批次（403 Forbidden）")
            ver_status = str(args["verification_status"])
            if ver_status == "verified" and role not in ("evaluator", "human_approver"):
                raise PermissionDeniedError(
                    f"角色 {role!r} 无权将批次直接标为 verified（403 Forbidden）；"
                    "请先以 pending_verify 上报，再由 evaluator 或 human_approver 独立核验"
                )
            res = active_ledger.record_batch(
                batch_id=str(args["batch_id"]),
                plan_id=str(args["plan_id"]),
                execution_status=str(args["execution_status"]),
                verification_status=ver_status,
                manifest_sha256=str(args["manifest_sha256"]),
                config_version=str(args.get("config_version", "v1")),
                dataset_ref=args.get("dataset_ref"),
                protocol_ref=args.get("protocol_ref"),
                summary=args.get("summary"),
                actor=role,
            )
            sync_append_only_projections(active_ledger)
            return res

        if name == "record_claim":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权写入结论（403 Forbidden）")
            res = active_ledger.record_claim(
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
                verify_evidence_exists=True,
            )
            sync_append_only_projections(active_ledger)
            return res

        if name == "submit_outbox_event":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权提交事件（403 Forbidden）")
            etype = str(args["event_type"])
            if etype == "discussion_saved":
                raise PermissionDeniedError("Use save_discussion with version checks")
            if etype in active_ledger.vocab.allowed_values("gated_event_type"):
                raise PermissionDeniedError("需人工批准事件不得绕过审批直接通过 outbox 提交（403 Forbidden）")
            payload = dict(args["payload"])
            downgrade_notices: list[str] = []
            if etype == "batch_recorded" and role not in ("evaluator", "human_approver"):
                if payload.get("verification_status") == "verified":
                    payload["verification_status"] = "pending_verify"
                    summary = dict(payload.get("summary") or {})
                    summary["client_claimed_verification_status"] = "verified"
                    summary["downgraded_from_outbox"] = True
                    payload["summary"] = summary
                    downgrade_notices.append("verification_status downgraded from verified to pending_verify")
            elif etype == "claim_recorded":
                claimed_st = payload.get("status")
                if claimed_st and claimed_st != "unapproved":
                    downgrade_notices.append(f"claim status {claimed_st!r} forced to unapproved")
                payload["status"] = "unapproved"
            elif etype == "failure_recorded" and role not in ("evaluator", "human_approver"):
                claimed_attr = payload.get("attribution_status")
                if claimed_attr and claimed_attr != "uninvestigated":
                    payload["attribution_status"] = "uninvestigated"
                    downgrade_notices.append(f"failure attribution_status {claimed_attr!r} forced to uninvestigated")
            res = active_ledger.commit_event(
                event_type=etype,
                actor=role,
                payload=payload,
                idempotency_key=str(args["idempotency_key"]),
                occurred_at=args.get("occurred_at"),
                event_id=args.get("event_id"),
            )
            sync_append_only_projections(active_ledger)
            if downgrade_notices:
                res["downgrade_notices"] = downgrade_notices
            return res

        if name == "propose_gated_change":
            if role == "blind_reviewer":
                raise PermissionDeniedError("盲核审阅角色无权提交研究变更提议（403 Forbidden）")
            res = active_ledger.submit_gated_change(
                topic_key=str(args["topic_key"]),
                event_type=str(args["event_type"]),
                title=str(args["title"]),
                grant_scope=str(args["grant_scope"]),
                payload=dict(args["payload"]),
                actor=role,
                approval_receipt=args.get("approval_receipt"),
            )
            sync_append_only_projections(active_ledger)
            return res

        if name == "list_pending_proposals":
            result: dict[str, Any] = {"proposals": active_ledger.list_proposals()}
            if role == "human_approver":
                result["can_review"] = True
            return result

        if name == "approve_proposal":
            if role != "human_approver":
                raise PermissionDeniedError(
                    f"403 Forbidden：当前凭据角色为 {role!r}，无权调用审批接口（即便客户端忽略 UI 可见性标记亦强制拦截）"
                )
            res = active_ledger.approve_proposal(
                proposal_id=str(args["proposal_id"]),
                expected_content_sha256=str(args["expected_content_sha256"]),
                approver_id=str(args["approver_id"]),
                role=role,
                verification_source="mcp_human_approver_channel",
                edited_payload=args.get("edited_payload"),
                edited_title=args.get("edited_title"),
                edited_grant_scope=args.get("edited_grant_scope"),
            )
            sync_append_only_projections(active_ledger)
            return res

        if name == "defer_proposal":
            if role != "human_approver":
                raise PermissionDeniedError("403 Forbidden：仅 human_approver 角色可暂缓待审提议")
            return active_ledger.defer_proposal(proposal_id=str(args["proposal_id"]), role=role)

        if name == "dismiss_proposal":
            if role != "human_approver":
                raise PermissionDeniedError("403 Forbidden：仅 human_approver 角色可丢弃待审提议")
            return active_ledger.dismiss_proposal(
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
        require_auth: bool | None = None,
        http_session_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 MCP message. Returns None for notifications."""
        method = request.get("method", "")
        params = request.get("params") or {}

        # Handle responses to server-initiated JSON-RPC requests (e.g. standard MCP `roots/list`)
        if not method and "id" in request and ("result" in request or "error" in request):
            rid = str(request.get("id"))
            req_kind = self._pending_server_requests.pop(rid, None)
            if req_kind == "roots/list" and isinstance(request.get("result"), dict):
                raw_roots = request["result"].get("roots")
                if isinstance(raw_roots, list):
                    uris = [
                        str(r["uri"]) if isinstance(r, dict) and r.get("uri") else str(r)
                        for r in raw_roots
                        if (isinstance(r, dict) and r.get("uri")) or (isinstance(r, str) and r.strip())
                    ]
                    self.set_workspace_roots(uris)
            return None

        # Notifications (no id, e.g. notifications/initialized) require no JSON-RPC body
        if "id" not in request or method.startswith("notifications/"):
            self.resolve_role(auth_token, require_auth=require_auth)
            return None

        req_id = request.get("id")
        try:
            session_role = self.resolve_role(auth_token, require_auth=require_auth)
            if method == "initialize":
                caps = params.get("capabilities")
                if isinstance(caps, dict):
                    self._client_supports_roots = isinstance(caps.get("roots"), dict) or bool(caps.get("roots"))
                init_roots = params.get("roots")
                if isinstance(init_roots, list):
                    uris = [
                        str(r["uri"]) if isinstance(r, dict) and r.get("uri") else str(r)
                        for r in init_roots
                    ]
                    self.set_workspace_roots(uris)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "serverInfo": {"name": "research-ledger-mcp", "version": VERSION},
                        "capabilities": {"tools": {}, "resources": {}},
                    },
                }
            if method == "ping":
                return {"jsonrpc": "2.0", "id": req_id, "result": {}}
            if method == "tools/list":
                tools = self.tool_definitions()
                if session_role != "human_approver":
                    restricted = {"approve_proposal", "defer_proposal", "dismiss_proposal"}
                    tools = [tool for tool in tools if tool["name"] not in restricted]
                return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
            if method == "resources/list":
                resources: list[dict[str, Any]] = []
                if self.mode in ("core", "full"):
                    resources.append(
                        {
                            "uri": MCP_APP_URI,
                            "name": self.panel_titles["proposals"],
                            "mimeType": MCP_APP_MIME_TYPE,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    )
                if self.mode in ("full", "notes-only"):
                    resources.append(
                        {
                            "uri": MCP_NOTES_APP_URI,
                            "name": self.panel_titles["notes"],
                            "mimeType": MCP_APP_MIME_TYPE,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    )
                if self.with_review:
                    resources.append(
                        {
                            "uri": MCP_REVIEW_WORKBENCH_URI,
                            "name": self.panel_titles["review"],
                            "mimeType": MCP_APP_MIME_TYPE,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    )
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"resources": resources},
                }
            if method == "resources/read":
                uri = params.get("uri")
                if uri == MCP_APP_URI and self.mode in ("core", "full"):
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "contents": [
                                {
                                    "uri": uri,
                                    "mimeType": MCP_APP_MIME_TYPE,
                                    "text": self._render_proposal_review_html(),
                                    "_meta": {"ui": {"prefersBorder": False}},
                                }
                            ]
                        },
                    }
                if uri == MCP_NOTES_APP_URI and self.mode in ("full", "notes-only"):
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "contents": [
                                {
                                    "uri": uri,
                                    "mimeType": MCP_APP_MIME_TYPE,
                                    "text": render_field_notes_html(
                                        lang=self.lang,
                                        binding_config=self._panel_binding_config(),
                                    ),
                                    "_meta": {"ui": {"prefersBorder": False}},
                                }
                            ]
                        },
                    }
                if uri == MCP_REVIEW_WORKBENCH_URI and self.with_review:
                    from .review_ui import render_research_review_html

                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "contents": [
                                {
                                    "uri": uri,
                                    "mimeType": MCP_APP_MIME_TYPE,
                                    "text": render_research_review_html(
                                        lang=self.lang,
                                        transport="mcp_app",
                                        binding_config=self._panel_binding_config(),
                                    ),
                                    "_meta": {"ui": {"prefersBorder": False}},
                                }
                            ]
                        },
                    }
                raise ValidationError(f"未知资源 URI：{uri}")
            if method == "tools/call":
                tool_name = str(params["name"])
                tool_args = dict(params.get("arguments") or {})
                request_meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else None
                result = self.call_tool(
                    tool_name,
                    tool_args,
                    auth_token=auth_token,
                    require_auth=require_auth,
                    request_meta=request_meta,
                    http_session_id=http_session_id,
                )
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
        except AuthenticationError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": str(exc), "data": {"http_status": 401}},
            }
        except PermissionDeniedError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32003, "message": str(exc), "data": {"http_status": 403}},
            }
        except LedgerUnboundError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32010,
                    "message": str(exc),
                    "data": {"code": "LEDGER_UNBOUND", "binding_required": True, **exc.binding_info},
                },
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
        """Standard MCP stdio JSON-RPC loop (including server->client `roots/list` per MCP 2025-03-26)."""
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")

        def _request_roots_if_supported() -> None:
            if not self._client_supports_roots:
                return
            self._server_req_seq += 1
            rid = f"srv-roots-{self._server_req_seq}"
            self._pending_server_requests[rid] = "roots/list"
            sys.stdout.write(
                json.dumps({"jsonrpc": "2.0", "id": rid, "method": "roots/list", "params": {}}, ensure_ascii=False)
                + "\n"
            )
            sys.stdout.flush()

        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            req = json.loads(line)
            method = str(req.get("method") or "")
            resp = self.handle_jsonrpc(req, auth_token=auth_token)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
            if method in ("notifications/initialized", "notifications/roots/list_changed"):
                _request_roots_if_supported()

    def build_http_server(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        *,
        require_auth: bool = True,
        max_push_bytes: int = 2 * 1024 * 1024 * 1024,
    ) -> ThreadingHTTPServer:
        """Build a spec-compliant MCP Streamable HTTP (2025-03-26) ThreadingHTTPServer.

        Remote HTTP enforces valid Bearer token authentication by default (`require_auth=True`).
        """
        self._allow_local_folder_picker = False
        mcp_server = self

        class _StreamableHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def handle_expect_100(self) -> bool:
                # Defer 100 Continue until do_PUT verifies auth, role, existence & SHA-256
                return True

            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "POST, PUT, DELETE, OPTIONS")
                self.send_header(
                    "Access-Control-Allow-Headers",
                    "Content-Type, Authorization, Mcp-Session-Id, X-Evidence-Sha256",
                )
                self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

            def _extract_bearer(self) -> str | None:
                auth_header = self.headers.get("Authorization", "")
                if auth_header.startswith("Bearer "):
                    val = auth_header[7:].strip()
                    return val or None
                return None

            def _send_json(
                self,
                status: int,
                payload: dict[str, Any],
                *,
                extra_headers: dict[str, str] | None = None,
                close_connection: bool = False,
            ) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._cors()
                if close_connection:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_DELETE(self) -> None:  # noqa: N802
                token = self._extract_bearer()
                try:
                    role = mcp_server.resolve_role(token, require_auth=require_auth)
                except AuthenticationError as exc:
                    self._send_json(
                        401,
                        {"error": {"code": -32001, "message": str(exc)}},
                        extra_headers={"WWW-Authenticate": "Bearer"},
                    )
                    return

                sid = self.headers.get("Mcp-Session-Id")
                session = mcp_server.sessions.get(sid) if sid else None
                if not sid or session is None:
                    self.send_response(404)
                    self._cors()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if session["role"] != role and role != "human_approver":
                    self._send_json(403, {"error": {"code": -32003, "message": "无权关闭其他角色的会话（403 Forbidden）"}})
                    return
                mcp_server.delete_session(sid)
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_PUT(self) -> None:  # noqa: N802
                """Streaming binary upload endpoint for >20MB evidence push: PUT /evidence/<id>/upload."""
                token = self._extract_bearer()
                try:
                    role = mcp_server.resolve_role(token, require_auth=require_auth)
                except AuthenticationError as exc:
                    self._send_json(
                        401,
                        {"error": {"code": -32001, "message": str(exc)}},
                        extra_headers={"WWW-Authenticate": "Bearer"},
                        close_connection=True,
                    )
                    return

                if role == "blind_reviewer":
                    self._send_json(
                        403,
                        {"error": {"code": -32003, "message": "盲核审阅角色禁止上传或补传证据（403 Forbidden）"}},
                        close_connection=True,
                    )
                    return

                parsed_path = urllib.parse.urlsplit(self.path).path.rstrip("/")
                parts = [p for p in parsed_path.split("/") if p]
                # Accept /evidence/<id>/upload or /<prefix>/evidence/<id>/upload
                if len(parts) < 3 or parts[-1] != "upload" or parts[-3] != "evidence":
                    self._send_json(
                        404,
                        {"error": {"code": -32004, "message": f"未知上传路径：{parsed_path}"}},
                        close_connection=True,
                    )
                    return
                ev_id = urllib.parse.unquote(parts[-2])

                raw_len = self.headers.get("Content-Length")
                if raw_len is None:
                    self._send_json(
                        411,
                        {"error": {"code": -32000, "message": "缺少 Content-Length 请求头"}},
                        close_connection=True,
                    )
                    return
                try:
                    content_length = int(raw_len)
                except ValueError:
                    self._send_json(
                        400,
                        {"error": {"code": -32000, "message": "非法 Content-Length 请求头"}},
                        close_connection=True,
                    )
                    return
                if content_length < 0 or content_length > max_push_bytes:
                    self._send_json(
                        413,
                        {"error": {"code": -32000, "message": f"补传文件大小超限：{content_length} > {max_push_bytes}"}},
                        close_connection=True,
                    )
                    return

                state = mcp_server.ledger.fetch_all_state()
                rec = next((e for e in state["evidence"] if e["evidence_id"] == ev_id), None)
                if rec is None:
                    self._send_json(
                        404,
                        {"error": {"code": -32004, "message": f"未找到已登记证据：{ev_id}（请先登记 local_only 摘要）"}},
                        close_connection=True,
                    )
                    return

                declared_sha = (self.headers.get("X-Evidence-Sha256") or "").strip()
                if declared_sha and declared_sha != rec["sha256"]:
                    self._send_json(
                        422,
                        {
                            "error": {
                                "code": -32000,
                                "message": f"补传 SHA-256 与已登记指纹不匹配：声明 {declared_sha}，已登记 {rec['sha256']}",
                            }
                        },
                        close_connection=True,
                    )
                    return

                if (self.headers.get("Expect") or "").lower() == "100-continue":
                    self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
                    self.wfile.flush()

                summary = json.loads(rec["summary_json"])
                fname = Path(str(summary.get("filename") or f"{ev_id}.bin")).name
                try:
                    with tempfile.TemporaryDirectory() as td:
                        tmp_path = Path(td) / fname
                        remaining = content_length
                        with tmp_path.open("wb") as fh:
                            while remaining > 0:
                                chunk = self.rfile.read(min(512 * 1024, remaining))
                                if not chunk:
                                    break
                                fh.write(chunk)
                                remaining -= len(chunk)
                        if remaining != 0:
                            self._send_json(
                                400,
                                {"error": {"code": -32000, "message": "上传数据流提前中断，字节数不足"}},
                            )
                            return
                        result = mcp_server.evidence.push_local_evidence(
                            evidence_id=ev_id,
                            source_path=tmp_path,
                            actor=role,
                        )
                        sync_append_only_projections(mcp_server.ledger)
                        self._send_json(200, result)
                except PermissionDeniedError as exc:
                    self._send_json(403, {"error": {"code": -32003, "message": str(exc)}})
                except EvidenceSecurityError as exc:
                    self._send_json(422, {"error": {"code": -32000, "message": str(exc)}})
                except LedgerError as exc:
                    self._send_json(400, {"error": {"code": -32000, "message": str(exc)}})

            def do_POST(self) -> None:  # noqa: N802
                token = self._extract_bearer()
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    role = mcp_server.resolve_role(token, require_auth=require_auth)
                except AuthenticationError as exc:
                    if 0 < length <= 65536:
                        self.rfile.read(length)
                    self._send_json(
                        401,
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {"code": -32001, "message": str(exc), "data": {"http_status": 401}},
                        },
                        extra_headers={"WWW-Authenticate": "Bearer"},
                        close_connection=True,
                    )
                    return

                raw = self.rfile.read(length)
                req = json.loads(raw.decode("utf-8"))
                sid = self.headers.get("Mcp-Session-Id")

                # Validate explicit session ID and role binding on non-initialize calls
                method = req.get("method", "")
                if method != "initialize" and sid:
                    session = mcp_server.sessions.get(sid)
                    if session is None:
                        self.send_response(404)
                        self._cors()
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if session["role"] != role:
                        self._send_json(
                            403,
                            {
                                "jsonrpc": "2.0",
                                "id": req.get("id"),
                                "error": {
                                    "code": -32003,
                                    "message": "会话角色与当前认证凭据不匹配（403 Forbidden）",
                                    "data": {"http_status": 403},
                                },
                            },
                        )
                        return

                resp = mcp_server.handle_jsonrpc(
                    req,
                    auth_token=token,
                    require_auth=require_auth,
                    http_session_id=sid if (method != "initialize" and sid) else None,
                )
                if resp is None:
                    # Per MCP Streamable HTTP spec, notifications return 202 Accepted
                    self.send_response(202)
                    self._cors()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                new_sid: str | None = None
                if method == "initialize" and "result" in resp:
                    new_sid = mcp_server.create_session(role)

                err_status = resp.get("error", {}).get("data", {}).get("http_status")
                status = int(err_status) if err_status in (401, 403) else 200
                extra: dict[str, str] = {}
                if new_sid:
                    extra["Mcp-Session-Id"] = new_sid
                if status == 401:
                    extra["WWW-Authenticate"] = "Bearer"
                self._send_json(status, resp, extra_headers=extra or None)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        return ThreadingHTTPServer((host, port), _StreamableHandler)

    def serve_http(self, host: str = "127.0.0.1", port: int = 8765, *, require_auth: bool = True) -> None:
        httpd = self.build_http_server(host=host, port=port, require_auth=require_auth)
        httpd.serve_forever()


def registry_main() -> int:
    """The package-named uvx entry point always requires explicit project binding."""
    import sys
    return main(["--multi-project", "--mode", "full", "--with-review", *sys.argv[1:]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research-ledger-mcp")
    parser.add_argument("--root", default=None, help="Fixed project root directory (single-project mode)")
    parser.add_argument(
        "--multi-project",
        action="store_true",
        help="Start in multi-project explicit-binding mode (no default ledger bound; blocks reads/writes until user binds a ledger folder)",
    )
    parser.add_argument(
        "--bindings-dir",
        default=None,
        help="Optional override directory for user-local bindings.json (always outside any project directory)",
    )
    parser.add_argument(
        "--mode",
        default="core",
        choices=["core", "full", "notes-only", "review-only"],
        help="Server mode: core (default), full (core + Field Notes), notes-only (standalone Field Notes), or review-only (standalone read-only Research Review)",
    )
    parser.add_argument(
        "--with-notes",
        action="store_true",
        help="Opt-in shortcut to enable the optional Field Notes extension alongside the core ledger (sets --mode full)",
    )
    parser.add_argument(
        "--with-review",
        action="store_true",
        help="Opt-in shortcut to enable the optional read-only Research Review extension (independent of Field Notes)",
    )
    parser.add_argument(
        "--lang",
        default=None,
        choices=["zh", "en"],
        help="UI language for interactive panels (auto-detects from initialized ledger if omitted)",
    )
    parser.add_argument("--transport", default="stdio", choices=["stdio", "http"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--agent-token", default=None)
    parser.add_argument("--human-token", default=None)
    parser.add_argument("--blind-token", default=None)
    parser.add_argument("--eval-token", default=None)
    parser.add_argument(
        "--allow-unauthenticated",
        action="store_true",
        help="Disable mandatory Bearer token auth on HTTP transport (local dev only)",
    )
    args = parser.parse_args(argv)

    effective_mode = "full" if (args.with_notes and args.mode == "core") else args.mode

    if args.multi_project:
        tokens: dict[str, str] = {}
        root = None
    else:
        root = Path(args.root or ".").resolve()
        tokens = load_token_to_role_map(root)

    if args.agent_token:
        tokens[args.agent_token] = "agent"
    if args.human_token:
        tokens[args.human_token] = "human_approver"
    if args.blind_token:
        tokens[args.blind_token] = "blind_reviewer"
    if args.eval_token:
        tokens[args.eval_token] = "evaluator"

    require_http_auth = not args.allow_unauthenticated
    if args.transport == "http" and require_http_auth and not tokens:
        raise LedgerError(
            "远程 HTTP 模式默认要求有效认证凭据，但未找到任何角色 Token；"
            "请先执行 `lab --root <dir> auth init` 或通过 --agent-token 等参数传入凭据"
        )

    if args.multi_project:
        srv = LedgerMCPServer(
            None,
            root=None,
            mode=effective_mode,
            with_review=bool(args.with_review or effective_mode == "review-only"),
            lang=args.lang or "zh",
            role_tokens=tokens,
            default_role="agent",
            require_auth=(args.transport == "http" and require_http_auth),
            binding_mode="explicit",
            bindings_dir=args.bindings_dir,
        )
    else:
        assert root is not None
        ledger = None if effective_mode == "notes-only" else ResearchLedger(root)
        srv = LedgerMCPServer(
            ledger,
            root=root,
            mode=effective_mode,
            with_review=bool(args.with_review or effective_mode == "review-only"),
            lang=args.lang,
            role_tokens=tokens,
            default_role="agent",
            require_auth=(args.transport == "http" and require_http_auth),
            binding_mode="fixed_root",
        )
    if args.transport == "stdio":
        srv.serve_stdio()
    else:
        srv.serve_http(host=args.host, port=args.port, require_auth=require_http_auth)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
