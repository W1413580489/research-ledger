"""Shared, dependency-free UI bridges for MCP Apps iframes and loopback local HTTP windows."""

import json
from typing import Any

# Keep native launchers, resource names and document tabs in sync.
PANEL_TITLES = {
    "zh": {"notes": "科研现场笔记", "review": "研究复盘", "proposals": "候选决策审阅台"},
    "en": {"notes": "Field Notes", "review": "Research Review", "proposals": "Proposal Review"},
}


def panel_html(template: str, panel: str, lang: str) -> str:
    return (template.replace("__PANEL_TITLE__", PANEL_TITLES[lang][panel])
            .replace("__HTML_LANG__", "en" if lang == "en" else "zh-CN"))


PANEL_PALETTE = """
  :root {
    color-scheme: light;
    --color-background-primary: #f5f6f8;
    --color-background-secondary: #fff;
    --color-background-tertiary: #edf1f6;
    --color-text-primary: #202734;
    --color-text-secondary: #566375;
    --color-border-primary: #d4dae4;
    --color-border-secondary: #e5e9f0;
    --record: #235bbf;
    --current: #08734f;
    --pivot: #915700;
    --stopped: #b52e30;
    --freeze: #066d7a;
    --mixed: #7640ac;
    --paused: #a7470b;
    --history: #596575;
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --color-background-primary: #111318;
    --color-background-secondary: #181b21;
    --color-background-tertiary: #22262e;
    --color-text-primary: #eaedf2;
    --color-text-secondary: #aab3c0;
    --color-border-primary: #343944;
    --color-border-secondary: #2a303a;
    --record: #94baff;
    --current: #6bd9b2;
    --pivot: #f5c477;
    --stopped: #ff9691;
    --freeze: #70d3db;
    --mixed: #c7a3ff;
    --paused: #ffac72;
    --history: #a4adbb;
  }
"""

PANEL_THEME_JS = """
  function applyTheme(ctx) {
    if (ctx && (ctx.theme === "light" || ctx.theme === "dark")) {
      document.documentElement.setAttribute("data-theme", ctx.theme);
    }
    if (!ctx || !ctx.styles || !ctx.styles.variables) return;
    const root = document.documentElement;
    for (const [k, v] of Object.entries(ctx.styles.variables)) {
      root.style.setProperty(k, String(v));
    }
  }
"""

# This protocol is negotiated with the UI host, independently of MCP transport.
APP_BRIDGE = r"""
  const uiVersion = "2026-01-26";
  const pendingRpc = new Map();
  let reqSeq = 1;
  let toolsReady = false;
  const IS_LOCAL_HTTP = false;

  const RL_BINDING_CFG = __BINDING_CONFIG__;
  const RL_WINDOW_ID = "win-" + Math.random().toString(16).slice(2) + "-" + Date.now().toString(16);

  function postRpc(method, params) {
    if (method === "tools/call" && !toolsReady) {
      return Promise.reject(new Error("MCP Apps tools unavailable"));
    }
    let outParams = params;
    if (method === "tools/call" && RL_BINDING_CFG && RL_BINDING_CFG.multiProject && params && typeof params === "object") {
      const nextArgs = Object.assign({}, params.arguments || {});
      if (!nextArgs._window_id) nextArgs._window_id = RL_WINDOW_ID;
      if (typeof params.name === "string" && params.name.startsWith("binding_") && RL_BINDING_CFG.panelToken) {
        nextArgs._panel_token = RL_BINDING_CFG.panelToken;
      }
      outParams = Object.assign({}, params, { arguments: nextArgs });
    }
    const id = reqSeq++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pendingRpc.delete(id);
        reject(new Error(method + " timed out"));
      }, method === "ui/initialize" ? 10000 : (params && params.name === "binding_pick_folder" ? 180000 : 60000));
      pendingRpc.set(id, { resolve, reject, timer });
      window.parent.postMessage({ jsonrpc: "2.0", id, method, params: outParams }, "*");
    });
  }

  window.addEventListener("message", (ev) => {
    const msg = ev.data;
    if (ev.source !== window.parent || !msg || msg.jsonrpc !== "2.0") return;
    if (!msg.method && pendingRpc.has(msg.id)) {
      const { resolve, reject, timer } = pendingRpc.get(msg.id);
      pendingRpc.delete(msg.id);
      clearTimeout(timer);
      if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
      else resolve(msg.result);
    } else if (msg.method === "ping" && msg.id !== undefined) {
      window.parent.postMessage({ jsonrpc: "2.0", id: msg.id, result: {} }, "*");
    } else if (msg.method === "ui/notifications/host-context-changed") {
      applyTheme(msg.params);
    } else if (msg.method === "ui/notifications/tool-result" && msg.params?.structuredContent) {
      onToolResult(msg.params.structuredContent);
    }
  });

  function _attachInlineAutoResize() {
    if (typeof ResizeObserver !== "function" || !document.body) return;
    let lastW = 0, lastH = 0;
    const report = () => {
      try {
        const rect = document.documentElement.getBoundingClientRect();
        const w = Math.ceil(rect.width || document.body.scrollWidth || 0);
        const h = Math.ceil(Math.max(document.body.scrollHeight || 0, rect.height || 0));
        if ((w > 0 || h > 0) && (w !== lastW || h !== lastH)) {
          lastW = w; lastH = h;
          window.parent.postMessage({
            jsonrpc: "2.0",
            method: "ui/notifications/size-changed",
            params: { width: w, height: h }
          }, "*");
        }
      } catch (_e) {}
    };
    const ro = new ResizeObserver(report);
    ro.observe(document.body);
    report();
  }

  async function initializePanel(name, version) {
    const host = await postRpc("ui/initialize", {
      protocolVersion: uiVersion,
      appInfo: { name, version },
      appCapabilities: {}
    });
    if (host?.protocolVersion !== uiVersion) {
      throw new Error("Unsupported MCP Apps version: " + (host?.protocolVersion || "unknown"));
    }
    applyTheme(host.hostContext);
    window.parent.postMessage({
      jsonrpc: "2.0", method: "ui/notifications/initialized", params: {}
    }, "*");
    if (!host.hostCapabilities?.serverTools) {
      throw new Error("Host does not advertise serverTools");
    }
    toolsReady = true;
    _attachInlineAutoResize();
  }
"""

# Same postRpc / initializePanel interface for loopback B+C local browser windows.
# Keeps short-lived CSRF/session tokens strictly in memory (never in URL or localStorage).
LOCAL_HTTP_BRIDGE = r"""
  const IS_LOCAL_HTTP = true;
  const LOCAL_CFG = __LOCAL_CONFIG__;
  let currentCsrf = String(LOCAL_CFG.csrfToken || "");
  let currentInstanceId = String(LOCAL_CFG.instanceId || "");
  let toolsReady = false;
  let localDisconnected = false;
  let heartbeatTimer = null;
  const clientTabId = "tab-" + Math.random().toString(16).slice(2) + "-" + Date.now().toString(16);

  function _notifyLocalState(disconnected, detail) {
    localDisconnected = Boolean(disconnected);
    if (typeof onLocalConnectionChange === "function") {
      onLocalConnectionChange(localDisconnected, detail || "");
    }
  }

  async function _sendHeartbeat() {
    if (!toolsReady || localDisconnected) return;
    try {
      const resp = await fetch("/api/heartbeat", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-RL-CSRF": currentCsrf,
          "X-RL-Project-Id": LOCAL_CFG.projectId,
          "X-RL-Instance-Id": currentInstanceId,
          "X-Requested-With": "research-ledger-local-ui"
        },
        body: JSON.stringify({ client_id: clientTabId })
      });
      if (!resp.ok) {
        _notifyLocalState(true, "HTTP " + resp.status);
      }
    } catch (err) {
      _notifyLocalState(true, err && err.message ? err.message : "network error");
    }
  }

  function _startHeartbeat() {
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    const intervalMs = Math.max(5000, Number(LOCAL_CFG.heartbeatMs || 25000));
    heartbeatTimer = setInterval(_sendHeartbeat, intervalMs);
    if (typeof window !== "undefined" && window.addEventListener) {
      window.addEventListener("pagehide", () => {
        try {
          if (typeof fetch === "function") {
            fetch("/api/disconnect", {
              method: "POST",
              credentials: "same-origin",
              keepalive: true,
              headers: {
                "Content-Type": "application/json",
                "X-RL-CSRF": currentCsrf,
                "X-RL-Project-Id": LOCAL_CFG.projectId,
                "X-RL-Instance-Id": currentInstanceId,
                "X-Requested-With": "research-ledger-local-ui"
              },
              body: JSON.stringify({ client_id: clientTabId })
            }).catch(() => {});
          }
        } catch (_e) {}
      });
    }
  }

  async function postRpc(method, params) {
    if (method !== "tools/call") {
      return Promise.reject(new Error("Unsupported local RPC method: " + method));
    }
    if (!toolsReady) {
      return Promise.reject(new Error("Local service not initialized"));
    }
    const reqId = "req-" + Date.now().toString(16) + "-" + Math.random().toString(16).slice(2, 10);
    let resp;
    try {
      resp = await fetch("/api/tool", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-RL-CSRF": currentCsrf,
          "X-RL-Project-Id": LOCAL_CFG.projectId,
          "X-RL-Instance-Id": currentInstanceId,
          "X-RL-Request-Id": reqId,
          "X-Requested-With": "research-ledger-local-ui"
        },
        body: JSON.stringify({
          name: params.name,
          arguments: params.arguments || {}
        })
      });
    } catch (err) {
      _notifyLocalState(true, err && err.message ? err.message : "disconnected");
      throw new Error("LOCAL_DISCONNECTED: " + (err && err.message ? err.message : "service unreachable"));
    }

    let payload = null;
    try {
      payload = await resp.json();
    } catch (_e) {
      payload = null;
    }

    if (!resp.ok) {
      const msg = (payload && payload.error) ? String(payload.error) : ("HTTP " + resp.status);
      if (resp.status === 401 || resp.status === 403 || resp.status === 409) {
        _notifyLocalState(true, msg);
      }
      throw new Error(msg);
    }
    return {
      structuredContent: payload && payload.result !== undefined ? payload.result : payload,
      isError: false
    };
  }

  async function reconnectLocalService() {
    let idResp;
    try {
      idResp = await fetch("/api/identity", { method: "GET", credentials: "same-origin" });
    } catch (err) {
      throw new Error("LOCAL_DISCONNECTED: " + (err && err.message ? err.message : "service unreachable"));
    }
    if (!idResp.ok) {
      throw new Error("Identity check failed: HTTP " + idResp.status);
    }
    const idData = await idResp.json();
    if (
      idData.service !== "research-ledger-local-ui" ||
      idData.app !== LOCAL_CFG.app ||
      idData.project_id !== LOCAL_CFG.projectId
    ) {
      throw new Error("PROJECT_MISMATCH: expected " + LOCAL_CFG.projectId + ", got " + (idData.project_id || "unknown"));
    }
    const refResp = await fetch("/api/session/refresh", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-RL-Project-Id": LOCAL_CFG.projectId,
        "X-Requested-With": "research-ledger-local-ui"
      },
      body: JSON.stringify({ project_id: LOCAL_CFG.projectId, client_id: clientTabId })
    });
    const refData = await refResp.json();
    if (!refResp.ok || !refData.csrf_token) {
      throw new Error(refData && refData.error ? String(refData.error) : ("Session refresh failed: HTTP " + refResp.status));
    }
    currentCsrf = String(refData.csrf_token);
    currentInstanceId = String(refData.instance_id || idData.instance_id || currentInstanceId);
    toolsReady = true;
    _notifyLocalState(false, "");
    await _sendHeartbeat();
    return idData;
  }

  async function stopLocalService() {
    const resp = await fetch("/api/stop", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-RL-CSRF": currentCsrf,
        "X-RL-Project-Id": LOCAL_CFG.projectId,
        "X-RL-Instance-Id": currentInstanceId,
        "X-Requested-With": "research-ledger-local-ui"
      },
      body: JSON.stringify({ client_id: clientTabId })
    });
    if (!resp.ok) {
      let errTxt = "HTTP " + resp.status;
      try {
        const j = await resp.json();
        if (j && j.error) errTxt = String(j.error);
      } catch (_e) {}
      throw new Error(errTxt);
    }
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    _notifyLocalState(true, "stopped");
  }

  async function initializePanel(_name, _version) {
    toolsReady = true;
    _startHeartbeat();
    await _sendHeartbeat();
  }
"""

BINDING_WIDGET_CSS = """
  .rl-bind-pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
    border: 1px solid var(--color-border-primary); background: var(--color-background-tertiary);
    color: var(--color-text-primary); cursor: pointer; max-width: 260px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .rl-bind-pill.unbound { border-color: var(--pivot); color: var(--pivot); }
  .rl-bind-pill:hover { border-color: var(--record); }
  .rl-bind-backdrop {
    position: fixed; inset: 0; z-index: 999;
    background: rgba(16, 20, 28, 0.56);
    display: flex; align-items: center; justify-content: center; padding: 16px;
  }
  .rl-bind-backdrop.hidden { display: none !important; }
  .rl-bind-modal {
    width: 100%; max-width: 540px; max-height: 90vh; overflow-y: auto;
    background: var(--color-background-secondary); color: var(--color-text-primary);
    border: 1px solid var(--color-border-primary); border-radius: 12px;
    padding: 18px 20px; box-shadow: 0 12px 36px rgba(0, 0, 0, 0.25);
    display: flex; flex-direction: column; gap: 14px;
  }
  .rl-bind-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .rl-bind-title { margin: 0; font-size: 16px; font-weight: 650; }
  .rl-bind-sub { margin: 0; font-size: 12px; color: var(--color-text-secondary); }
  .rl-bind-list { display: flex; flex-direction: column; gap: 8px; }
  .rl-bind-option {
    display: flex; align-items: flex-start; gap: 10px;
    padding: 10px 12px; border-radius: 8px; cursor: pointer;
    border: 1px solid var(--color-border-primary); background: var(--color-background-primary);
  }
  .rl-bind-option.selected { border-color: var(--record); background: var(--color-background-tertiary); }
  .rl-bind-opt-name { font-weight: 600; font-size: 13px; }
  .rl-bind-opt-path { font-size: 11.5px; color: var(--color-text-secondary); word-break: break-all; font-family: ui-monospace, Consolas, monospace; }
  .rl-bind-tag {
    display: inline-block; font-size: 10.5px; padding: 1px 6px; border-radius: 99px; margin-left: 6px;
    border: 1px solid var(--color-border-primary); color: var(--record);
  }
  .rl-bind-sec { border-top: 1px solid var(--color-border-secondary); padding-top: 12px; display: flex; flex-direction: column; gap: 8px; }
  .rl-bind-sec-title { font-size: 12px; font-weight: 600; color: var(--color-text-secondary); }
  .rl-bind-scope-row { display: flex; align-items: flex-start; gap: 8px; font-size: 12.5px; padding: 6px 8px; border-radius: 7px; }
  .rl-bind-scope-row:not(.disabled) { cursor: pointer; }
  .rl-bind-scope-row:not(.disabled):hover { background: var(--color-background-tertiary); }
  .rl-bind-scope-row.disabled { opacity: 0.55; }
  .rl-bind-inline { display: flex; flex-direction: column; gap: 7px; padding: 10px; border-radius: 8px; border: 1px solid var(--color-border-secondary); background: var(--color-background-primary); }
  .rl-bind-inline input, .rl-bind-inline select {
    width: 100%; padding: 6px 9px; border-radius: 6px; font: inherit; font-size: 12.5px;
    border: 1px solid var(--color-border-primary); background: var(--color-background-secondary); color: var(--color-text-primary);
  }
  .rl-bind-path-row { display: flex; gap: 6px; align-items: center; }
  .rl-bind-path-row input { flex: 1; min-width: 0; }
  .rl-bind-browse { flex: 0 0 auto; white-space: nowrap; }
  .rl-bind-actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; border-top: 1px solid var(--color-border-secondary); padding-top: 12px; }
  .rl-bind-err { font-size: 12px; color: var(--stopped); }
  .rl-bind-warn { font-size: 12px; color: var(--pivot); padding: 7px 10px; border-radius: 7px; background: var(--color-background-tertiary); }
"""

BINDING_WIDGET_JS = r"""
  async function rlBindingInit(opts) {
    const cfg = (typeof RL_BINDING_CFG !== "undefined" && RL_BINDING_CFG) ? RL_BINDING_CFG : { multiProject: false };
    if (!cfg.multiProject) {
      if (opts && typeof opts.onBound === "function") await opts.onBound(null);
      return;
    }
    const en = String(cfg.lang || "zh").toLowerCase().startsWith("en");
    const L = en ? {
      unbound: "Archive ID Card",
      title: "Select Research Archive",
      firstUseTitle: "Research Archive Identity Card · First-Time Setup",
      firstUseSub: "Choose an archive folder and project name to activate this plugin. Files (00-08) are generated only after you confirm.",
      sub: "Bind a research archive before reading or writing so projects never mix.",
      switchWarn: "Switching archives only updates the selected scope; other windows or sessions stay isolated.",
      openOther: "+ Bind existing archive folder",
      createNew: "+ New Research Archive (Identity Card)",
      folderPh: "Choose or paste existing archive folder path...",
      emptyPathErr: "Please click Browse folder or paste a folder path first.",
      emptyNameErr: "Please enter a project name for this research archive.",
      browseBtn: "Browse folder…",
      browsingBtn: "Opening Explorer…",
      addBtn: "Add folder",
      idCardHeading: "Research Archive Identity Card",
      newPathPh: "Archive folder path (click Browse or paste)",
      newNamePh: "Archive project name (required)",
      profileAcademic: "Academic Research mode (00-08 research ledger)",
      profileDev: "Engineering / Personal Dev mode (00-06 dev ledger)",
      deferHint: "Objective and plan summary can be filled in after archive registration.",
      createBtn: "Create Archive & Activate",
      taskLabel: "Optional task / plan link",
      taskNone: "(No specific task linked)",
      scopeTitle: "Binding scope",
      scopeWindow: "This window only (default)",
      scopeWindowDesc: "Kept in memory for this panel window; isolated from all other windows and sessions.",
      scopeSession: "Current conversation / session",
      scopeSessionDesc: "Saved locally for this host session ID.",
      scopeSessionOff: "Unavailable: no conversation session ID on this view (e.g. global sidebar); using This window only.",
      scopeWs: "Workspace anchor (auto-resume across new chats)",
      scopeWsDesc: "Anchor a project workspace so new conversations in the same folder resume this archive automatically.",
      scopeWsInherit: "Write .research-ledger.json anchor & auto-resume new conversations in this workspace",
      scopeWsPathPh: "Optional: separate workspace folder (leave empty to reuse archive folder above)",
      scopeWsAutoHint: "Leave empty to anchor the folder above as workspace and store the review pack inside its `research-archive` subfolder (keeping code & review pack cleanly separated).",
      archiveSubdir: "research-archive",
      scopeWsEmptyErr: "Please choose or enter the project workspace folder to anchor.",
      confirm: "Confirm binding",
      unbind: "Unbind",
      close: "Close",
      wsMatch: "Workspace match",
      idPrefix: "ID: ",
      noLedgers: "No research archive configured yet. Fill in the Research Archive Identity Card below to generate and activate, or bind an existing folder."
    } : {
      unbound: "研究档案身份证",
      title: "选择当前使用的研究档案",
      firstUseTitle: "研究档案身份证 · 首次使用设置",
      firstUseSub: "首次使用请先选定档案存放目录并填写研究档案名称；确认后才会批量生成 00～08 档案文件并生效。",
      sub: "读写前请先明确绑定目标研究档案文件夹，仅在同一项目内记录，避免跨项目混写。",
      switchWarn: "切换研究档案仅影响当前所选范围，不会改变其他窗口或会话已绑定的项目。",
      openOther: "＋ 绑定已有研究档案文件夹",
      createNew: "＋ 新建研究档案（填写身份证）",
      folderPh: "选择或粘贴已有研究档案文件夹路径...",
      emptyPathErr: "请先点击右侧「选择文件夹…」或粘贴文件夹路径。",
      emptyNameErr: "请填写研究档案项目名称。",
      browseBtn: "选择文件夹…",
      browsingBtn: "正在打开资源管理器…",
      addBtn: "添加目录",
      idCardHeading: "研究档案身份证",
      newPathPh: "档案存放文件夹路径（点击右侧选择或粘贴）",
      newNamePh: "研究档案项目名称（必填）",
      profileAcademic: "科研与论文实验模式（00～08 科研审阅包）",
      profileDev: "工程与项目开发模式（00～06 工程记忆库）",
      deferHint: "研究目标与计划摘要无需现在填写，注册完成后随时补充。",
      createBtn: "生成研究档案并生效",
      taskLabel: "可选关联研究任务（计划）",
      taskNone: "（暂不关联具体任务）",
      scopeTitle: "应用范围",
      scopeWindow: "仅本次窗口（默认）",
      scopeWindowDesc: "仅保存在当前面板内存中，与其他窗口和会话完全隔离。",
      scopeSession: "仅当前会话",
      scopeSessionDesc: "按宿主提供的可靠会话标识保存在本机配置中。",
      scopeSessionOff: "不可用：当前视图无所属会话（例如全局侧栏入口），默认使用「仅本次窗口」。",
      scopeWs: "绑定工作区（换新对话自动顺延）",
      scopeWsDesc: "将研究档案锚定到项目工作区目录，上下文满了新开对话后自动接续同一档案。",
      scopeWsInherit: "在工作区根目录写入 .research-ledger.json 锚点，新对话自动接续",
      scopeWsPathPh: "可选：填写独立代码工作区（留空则复用上方目录，并在其下建「研究审阅包」子目录）",
      scopeWsAutoHint: "留空时将自动以上方目录作为工作区，并在其下生成「研究审阅包」子目录存放 00～08（与代码隔离，AI 交接只需读审阅包）。",
      archiveSubdir: "研究审阅包",
      scopeWsEmptyErr: "请先选择或填写要锚定的项目工作区目录。",
      confirm: "确认绑定",
      unbind: "解除绑定",
      close: "取消",
      wsMatch: "工作区匹配",
      idPrefix: "档案号：",
      noLedgers: "尚未配置任何研究档案。请填写下方「研究档案身份证」后生成并生效，或点击绑定已有文件夹。"
    };

    let state = null;
    let selectedPath = "";
    let selectedScope = "window";
    let selectedTask = "";
    let inheritWs = true;
    let draftWorkspaceRoot = "";
    let showOpenBox = false;
    let showCreateBox = false;
    let draftCreateRoot = "";
    let draftCreateName = "";
    let draftCreateProfile = "academic-research";
    let draftOpenRoot = "";
    const canCreate = cfg.canCreateLedger !== false;

    function joinSubdir(basePath, subName) {
      const clean = String(basePath || "").replace(/[\\/]+$/, "");
      const sep = clean.includes("\\") ? "\\" : "/";
      const lower = clean.toLowerCase();
      const tail = (sep + subName).toLowerCase();
      if (lower.endsWith(tail)) return clean;
      return clean + sep + subName;
    }

    function cleanPathInput(raw) {
      let s = String(raw || "").trim();
      const pairs = [['"', '"'], ["'", "'"], ["“", "”"], ["‘", "’"]];
      while (s.length >= 2) {
        let changed = false;
        for (const [l, r] of pairs) {
          if (s.startsWith(l) && s.endsWith(r)) {
            s = s.slice(l.length, s.length - r.length).trim();
            changed = true;
            break;
          }
        }
        if (!changed) break;
      }
      return s;
    }

    const pillBtn = document.createElement("button");
    pillBtn.type = "button";
    pillBtn.id = "rlBindingBtn";
    pillBtn.className = "rl-bind-pill unbound";
    pillBtn.textContent = "📁 " + L.unbound + " ▾";
    if (opts && opts.mountButtonEl) {
      opts.mountButtonEl.appendChild(pillBtn);
    }

    const backdrop = document.createElement("div");
    backdrop.id = "rlBindingBackdrop";
    backdrop.className = "rl-bind-backdrop hidden";
    const modal = document.createElement("div");
    modal.className = "rl-bind-modal";
    backdrop.appendChild(modal);
    if (document.body && typeof document.body.appendChild === "function") {
      document.body.appendChild(backdrop);
    }

    async function callBindingTool(name, args) {
      const res = await postRpc("tools/call", { name, arguments: args || {} });
      if (res && res.isError) {
        const msg = (res.content && res.content[0] && res.content[0].text) || "Binding error";
        throw new Error(msg);
      }
      return (res && res.structuredContent) ? res.structuredContent : {};
    }

    function updatePill() {
      if (state && state.bound && state.binding) {
        pillBtn.className = "rl-bind-pill";
        const taskSuffix = state.binding.task_plan_id ? (" · " + state.binding.task_plan_id) : "";
        pillBtn.textContent = "📁 " + (state.binding.project_name || state.binding.ledger_root) + taskSuffix + " ▾";
        const idPart = state.binding.ledger_id ? (L.idPrefix + state.binding.ledger_id + " · ") : "";
        pillBtn.title = idPart + state.binding.ledger_root + " (" + state.binding.scope + ")";
      } else {
        pillBtn.className = "rl-bind-pill unbound";
        pillBtn.textContent = "📁 " + L.unbound + " ▾";
        pillBtn.title = L.sub;
      }
    }

    function renderModal(errMsg) {
      modal.replaceChildren();
      const known = (state && Array.isArray(state.known_ledgers)) ? state.known_ledgers : [];
      const isFirstInstall = (!state || !state.bound) && known.length === 0;
      if (isFirstInstall && !showOpenBox) {
        if (canCreate) showCreateBox = true;
        else showOpenBox = true;
      }

      const head = document.createElement("div");
      head.className = "rl-bind-head";
      const h = document.createElement("h3");
      h.id = "rlBindModalTitle";
      h.className = "rl-bind-title";
      h.textContent = isFirstInstall ? L.firstUseTitle : L.title;
      head.appendChild(h);
      if (state && state.bound) {
        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.textContent = L.close;
        closeBtn.onclick = () => backdrop.classList.add("hidden");
        head.appendChild(closeBtn);
      }
      modal.appendChild(head);

      const sub = document.createElement("p");
      sub.className = "rl-bind-sub";
      sub.textContent = isFirstInstall ? L.firstUseSub : L.sub;
      modal.appendChild(sub);

      if (state && state.stale_warning) {
        const sw = document.createElement("div");
        sw.className = "rl-bind-warn";
        sw.textContent = state.stale_warning;
        modal.appendChild(sw);
      }
      if (state && state.bound) {
        const w = document.createElement("div");
        w.className = "rl-bind-warn";
        w.textContent = L.switchWarn;
        modal.appendChild(w);
      }

      const list = document.createElement("div");
      list.className = "rl-bind-list";
      if (!selectedPath && state && state.bound && state.binding && state.binding.ledger_root) {
        selectedPath = state.binding.ledger_root;
      }
      if (known.length === 0) {
        const emp = document.createElement("div");
        emp.className = "rl-bind-sub";
        emp.textContent = L.noLedgers;
        list.appendChild(emp);
      } else {
        for (const item of known) {
          const opt = document.createElement("div");
          opt.className = "rl-bind-option" + (selectedPath === item.root_path ? " selected" : "");
          const radio = document.createElement("input");
          radio.type = "radio";
          radio.name = "rl_ledger_choice";
          radio.checked = selectedPath === item.root_path;
          opt.appendChild(radio);
          const info = document.createElement("div");
          const nm = document.createElement("div");
          nm.className = "rl-bind-opt-name";
          nm.textContent = item.project_name || item.root_path;
          if (item.ledger_id) {
            const idTag = document.createElement("span");
            idTag.className = "rl-bind-tag";
            idTag.textContent = L.idPrefix + item.ledger_id;
            nm.appendChild(idTag);
          }
          if (item.workspace_match) {
            const tg = document.createElement("span");
            tg.className = "rl-bind-tag";
            tg.textContent = L.wsMatch;
            nm.appendChild(tg);
          }
          const pt = document.createElement("div");
          pt.className = "rl-bind-opt-path";
          pt.textContent = item.root_path;
          info.appendChild(nm);
          info.appendChild(pt);
          opt.appendChild(info);
          opt.onclick = () => {
            selectedPath = item.root_path;
            selectedTask = "";
            showOpenBox = false;
            showCreateBox = false;
            renderModal("");
          };
          list.appendChild(opt);
        }
      }
      modal.appendChild(list);

      const caps = (state && state.capabilities) ? state.capabilities : {};
      const canPickFolder = caps.can_pick_folder !== false;

      // Mode switch buttons: never show a redundant button for the form that is already open!
      const addRow = document.createElement("div");
      addRow.id = "rlBindSwitchRow";
      addRow.style.display = "flex";
      addRow.style.gap = "8px";
      addRow.style.flexWrap = "wrap";
      if (!showOpenBox) {
        const openBtn = document.createElement("button");
        openBtn.id = "rlSwitchToOpenBtn";
        openBtn.type = "button";
        openBtn.textContent = L.openOther;
        openBtn.onclick = () => { showOpenBox = true; showCreateBox = false; selectedPath = ""; renderModal(""); };
        addRow.appendChild(openBtn);
      }
      if (canCreate && !showCreateBox) {
        const createBtn = document.createElement("button");
        createBtn.id = "rlSwitchToCreateBtn";
        createBtn.type = "button";
        createBtn.textContent = L.createNew;
        createBtn.onclick = () => { showCreateBox = true; showOpenBox = false; selectedPath = ""; renderModal(""); };
        addRow.appendChild(createBtn);
      }
      if (addRow.children.length > 0) {
        modal.appendChild(addRow);
      }

      if (showOpenBox) {
        const box = document.createElement("div");
        box.id = "rlOpenFolderBox";
        box.className = "rl-bind-inline";
        const pathRow = document.createElement("div");
        pathRow.className = "rl-bind-path-row";
        const inp = document.createElement("input");
        inp.id = "rlOpenRootInput";
        inp.type = "text";
        inp.placeholder = L.folderPh;
        inp.value = draftOpenRoot;
        inp.oninput = () => { draftOpenRoot = inp.value; };
        pathRow.appendChild(inp);
        if (canPickFolder) {
          const browseBtn = document.createElement("button");
          browseBtn.id = "rlOpenBrowseBtn";
          browseBtn.type = "button";
          browseBtn.className = "rl-bind-browse";
          browseBtn.textContent = L.browseBtn;
          browseBtn.onclick = async () => {
            browseBtn.disabled = true;
            browseBtn.textContent = L.browsingBtn;
            try {
              const res = await callBindingTool("binding_pick_folder", {
                purpose: "open",
                initial_dir: cleanPathInput(inp.value)
              });
              if (res && res.path) {
                draftOpenRoot = String(res.path);
                inp.value = draftOpenRoot;
              } else if (res && res.supported === false && res.error) {
                renderModal(String(res.error));
                return;
              }
            } catch (e) {
              renderModal(e.message || String(e));
              return;
            } finally {
              browseBtn.disabled = false;
              browseBtn.textContent = L.browseBtn;
            }
          };
          pathRow.appendChild(browseBtn);
        }
        const go = document.createElement("button");
        go.id = "rlOpenAddBtn";
        go.type = "button";
        go.textContent = L.addBtn;
        go.onclick = async () => {
          try {
            const cleanRoot = cleanPathInput(inp.value);
            if (!cleanRoot) {
              renderModal(L.emptyPathErr);
              return;
            }
            draftOpenRoot = cleanRoot;
            inp.value = cleanRoot;
            state = await callBindingTool("binding_register_ledger", { ledger_root: cleanRoot });
            const knownAfter = (state && Array.isArray(state.known_ledgers)) ? state.known_ledgers : [];
            const matched = knownAfter.find((k) => k.root_path.toLowerCase() === cleanRoot.toLowerCase()) || knownAfter[0];
            selectedPath = matched ? matched.root_path : cleanRoot;
            draftOpenRoot = "";
            showOpenBox = false;
            renderModal("");
          } catch (e) { renderModal(e.message || String(e)); }
        };
        box.appendChild(pathRow);
        box.appendChild(go);
        modal.appendChild(box);
      }

      if (showCreateBox && canCreate) {
        const box = document.createElement("div");
        box.id = "rlIdentityCardBox";
        box.className = "rl-bind-inline";
        const heading = document.createElement("div");
        heading.className = "rl-bind-sec-title";
        heading.textContent = L.idCardHeading;
        const pathRow = document.createElement("div");
        pathRow.className = "rl-bind-path-row";
        const pInp = document.createElement("input");
        pInp.id = "rlIdRootInput";
        pInp.type = "text";
        pInp.placeholder = L.newPathPh;
        pInp.value = draftCreateRoot;
        pInp.oninput = () => { draftCreateRoot = pInp.value; };
        pathRow.appendChild(pInp);
        const nInp = document.createElement("input");
        nInp.id = "rlIdNameInput";
        nInp.type = "text";
        nInp.placeholder = L.newNamePh;
        nInp.value = draftCreateName;
        nInp.oninput = () => { draftCreateName = nInp.value; };
        if (canPickFolder) {
          const browseBtn = document.createElement("button");
          browseBtn.id = "rlIdBrowseBtn";
          browseBtn.type = "button";
          browseBtn.className = "rl-bind-browse";
          browseBtn.textContent = L.browseBtn;
          browseBtn.onclick = async () => {
            browseBtn.disabled = true;
            browseBtn.textContent = L.browsingBtn;
            try {
              const res = await callBindingTool("binding_pick_folder", {
                purpose: "create",
                initial_dir: cleanPathInput(pInp.value)
              });
              if (res && res.path) {
                draftCreateRoot = String(res.path);
                pInp.value = draftCreateRoot;
                if (typeof nInp.focus === "function") nInp.focus();
              } else if (res && res.supported === false && res.error) {
                renderModal(String(res.error));
                return;
              }
            } catch (e) {
              renderModal(e.message || String(e));
              return;
            } finally {
              browseBtn.disabled = false;
              browseBtn.textContent = L.browseBtn;
            }
          };
          pathRow.appendChild(browseBtn);
        }
        const profSel = document.createElement("select");
        profSel.id = "rlIdProfileSelect";
        const pOpt1 = document.createElement("option");
        pOpt1.value = "academic-research";
        pOpt1.textContent = L.profileAcademic;
        pOpt1.selected = draftCreateProfile === "academic-research";
        const pOpt2 = document.createElement("option");
        pOpt2.value = "personal-dev";
        pOpt2.textContent = L.profileDev;
        pOpt2.selected = draftCreateProfile === "personal-dev";
        profSel.appendChild(pOpt1);
        profSel.appendChild(pOpt2);
        profSel.onchange = () => { draftCreateProfile = profSel.value; };
        const deferNote = document.createElement("div");
        deferNote.className = "rl-bind-sub";
        deferNote.textContent = L.deferHint;
        const go = document.createElement("button");
        go.id = "rlIdCreateBtn";
        go.type = "button";
        go.className = "btn-primary";
        go.textContent = L.createBtn;
        go.onclick = async () => {
          try {
            const cleanRoot = cleanPathInput(pInp.value);
            draftCreateRoot = cleanRoot;
            pInp.value = cleanRoot;
            draftCreateName = nInp.value.trim();
            if (!cleanRoot) {
              renderModal(L.emptyPathErr);
              return;
            }
            if (!draftCreateName) {
              renderModal(L.emptyNameErr);
              return;
            }
            const explicitWs = selectedScope === "workspace" ? cleanPathInput(draftWorkspaceRoot || caps.workspace_root || "") : "";
            let finalLedgerRoot = cleanRoot;
            let finalWsRoot = null;
            if (selectedScope === "workspace") {
              if (explicitWs) {
                finalWsRoot = explicitWs;
              } else {
                // Leave workspace empty -> reuse the chosen folder as workspace root and create a clean review-pack subfolder inside it!
                finalWsRoot = cleanRoot;
                finalLedgerRoot = joinSubdir(cleanRoot, L.archiveSubdir);
              }
            }
            state = await callBindingTool("binding_create_ledger", {
              ledger_root: finalLedgerRoot,
              project_name: draftCreateName,
              profile_name: draftCreateProfile,
              lang: en ? "en" : "zh",
              scope: selectedScope,
              inherit_new_sessions: selectedScope === "workspace" ? inheritWs : false,
              workspace_root: finalWsRoot,
              write_anchor: selectedScope === "workspace" ? inheritWs : false
            });
            draftCreateRoot = "";
            draftCreateName = "";
            showCreateBox = false;
            updatePill();
            backdrop.classList.add("hidden");
            if (opts && typeof opts.onBound === "function") await opts.onBound(state);
          } catch (e) { renderModal(e.message || String(e)); }
        };
        box.appendChild(heading);
        box.appendChild(pathRow);
        box.appendChild(nInp);
        box.appendChild(profSel);
        box.appendChild(deferNote);
        box.appendChild(go);
        modal.appendChild(box);
      }

      // Optional task selector (tier 3)
      const chosenItem = known.find((k) => k.root_path === selectedPath);
      if (chosenItem && Array.isArray(chosenItem.plans) && chosenItem.plans.length > 0) {
        const tSec = document.createElement("div");
        tSec.className = "rl-bind-sec";
        const tLbl = document.createElement("div");
        tLbl.className = "rl-bind-sec-title";
        tLbl.textContent = L.taskLabel;
        const sel = document.createElement("select");
        const o0 = document.createElement("option");
        o0.value = ""; o0.textContent = L.taskNone;
        sel.appendChild(o0);
        for (const pl of chosenItem.plans) {
          const o = document.createElement("option");
          o.value = pl.plan_id;
          o.textContent = pl.plan_id + " · " + pl.title;
          if (selectedTask === pl.plan_id) o.selected = true;
          sel.appendChild(o);
        }
        sel.onchange = () => { selectedTask = sel.value; };
        tSec.appendChild(tLbl);
        tSec.appendChild(sel);
        modal.appendChild(tSec);
      }

      // Scope selector (default = window; session/workspace ONLY if host supports them)
      const sSec = document.createElement("div");
      sSec.className = "rl-bind-sec";
      const sTitle = document.createElement("div");
      sTitle.className = "rl-bind-sec-title";
      sTitle.textContent = L.scopeTitle;
      sSec.appendChild(sTitle);

      const scopeDefs = [
        { id: "window", enabled: true, title: L.scopeWindow, desc: L.scopeWindowDesc },
        { id: "session", enabled: Boolean(caps.can_bind_session), title: L.scopeSession, desc: caps.can_bind_session ? L.scopeSessionDesc : L.scopeSessionOff },
        { id: "workspace", enabled: true, title: L.scopeWs, desc: caps.workspace_root ? (L.scopeWsDesc + " (" + caps.workspace_root + ")") : L.scopeWsDesc }
      ];
      if (!scopeDefs.some((s) => s.id === selectedScope && s.enabled)) selectedScope = "window";

      for (const sd of scopeDefs) {
        const row = document.createElement("div");
        row.className = "rl-bind-scope-row" + (sd.enabled ? "" : " disabled");
        const r = document.createElement("input");
        r.type = "radio"; r.name = "rl_bind_scope"; r.value = sd.id;
        r.disabled = !sd.enabled; r.checked = selectedScope === sd.id;
        r.onchange = () => { selectedScope = sd.id; renderModal(""); };
        if (sd.enabled) {
          row.onclick = (ev) => {
            const tag = ev && ev.target && ev.target.tagName ? String(ev.target.tagName).toUpperCase() : "";
            if (tag === "INPUT" || tag === "BUTTON" || tag === "LABEL") return;
            if (selectedScope !== sd.id) {
              selectedScope = sd.id;
              renderModal("");
            }
          };
        }
        const txt = document.createElement("div");
        txt.style.flex = "1";
        txt.style.minWidth = "0";
        const tt = document.createElement("div"); tt.style.fontWeight = "600"; tt.textContent = sd.title;
        const dd = document.createElement("div"); dd.className = "rl-bind-sub"; dd.textContent = sd.desc;
        txt.appendChild(tt); txt.appendChild(dd);
        if (sd.id === "workspace" && selectedScope === "workspace") {
          const wsBox = document.createElement("div");
          wsBox.style.display = "flex";
          wsBox.style.flexDirection = "column";
          wsBox.style.gap = "6px";
          wsBox.style.marginTop = "6px";
          if (!draftWorkspaceRoot && caps.workspace_root) {
            draftWorkspaceRoot = String(caps.workspace_root);
          }
          const wsRow = document.createElement("div");
          wsRow.className = "rl-bind-path-row";
          const wsInp = document.createElement("input");
          wsInp.id = "rlWorkspaceRootInput";
          wsInp.type = "text";
          wsInp.placeholder = L.scopeWsPathPh;
          wsInp.value = draftWorkspaceRoot;
          wsInp.oninput = () => { draftWorkspaceRoot = wsInp.value; };
          wsRow.appendChild(wsInp);
          if (canPickFolder) {
            const wsBrowse = document.createElement("button");
            wsBrowse.id = "rlWorkspaceBrowseBtn";
            wsBrowse.type = "button";
            wsBrowse.className = "rl-bind-browse";
            wsBrowse.textContent = L.browseBtn;
            wsBrowse.onclick = async () => {
              wsBrowse.disabled = true;
              wsBrowse.textContent = L.browsingBtn;
              try {
                const res = await callBindingTool("binding_pick_folder", {
                  purpose: "workspace",
                  initial_dir: cleanPathInput(wsInp.value)
                });
                if (res && res.path) {
                  draftWorkspaceRoot = String(res.path);
                  wsInp.value = draftWorkspaceRoot;
                }
              } catch (e) {
                renderModal(e.message || String(e));
                return;
              } finally {
                wsBrowse.disabled = false;
                wsBrowse.textContent = L.browseBtn;
              }
            };
            wsRow.appendChild(wsBrowse);
          }
          wsBox.appendChild(wsRow);
          if (showCreateBox && !cleanPathInput(draftWorkspaceRoot || caps.workspace_root || "")) {
            const autoHint = document.createElement("div");
            autoHint.id = "rlWorkspaceAutoHint";
            autoHint.className = "rl-bind-sub";
            autoHint.textContent = L.scopeWsAutoHint;
            wsBox.appendChild(autoHint);
          }
          const chkRow = document.createElement("label");
          chkRow.style.display = "flex"; chkRow.style.alignItems = "center"; chkRow.style.gap = "6px";
          const cb = document.createElement("input");
          cb.type = "checkbox"; cb.checked = inheritWs;
          cb.onchange = () => { inheritWs = cb.checked; };
          chkRow.appendChild(cb);
          chkRow.appendChild(document.createTextNode(L.scopeWsInherit));
          wsBox.appendChild(chkRow);
          txt.appendChild(wsBox);
        }
        row.appendChild(r); row.appendChild(txt);
        sSec.appendChild(row);
      }
      modal.appendChild(sSec);

      if (errMsg) {
        const err = document.createElement("div");
        err.className = "rl-bind-err";
        err.textContent = errMsg;
        modal.appendChild(err);
      }

      const actions = document.createElement("div");
      actions.className = "rl-bind-actions";
      const leftAct = document.createElement("div");
      if (state && state.bound) {
        const uBtn = document.createElement("button");
        uBtn.type = "button";
        uBtn.textContent = L.unbind;
        uBtn.onclick = async () => {
          try {
            state = await callBindingTool("binding_unbind", { scope: "auto" });
            selectedPath = "";
            updatePill();
            if (opts && typeof opts.onUnbound === "function") opts.onUnbound();
            renderModal("");
          } catch (e) { renderModal(e.message || String(e)); }
        };
        leftAct.appendChild(uBtn);
      }
      if ((known.length > 0 && !showCreateBox) || (state && state.bound)) {
        actions.appendChild(leftAct);
        if (known.length > 0 && !showCreateBox) {
          const cBtn = document.createElement("button");
          cBtn.type = "button";
          cBtn.className = "btn-primary";
          cBtn.textContent = L.confirm;
          cBtn.disabled = !selectedPath;
          cBtn.onclick = async () => {
            try {
              const wsForSelect = selectedScope === "workspace" ? cleanPathInput(draftWorkspaceRoot || caps.workspace_root || selectedPath || "") : "";
              if (selectedScope === "workspace" && !wsForSelect) {
                renderModal(L.scopeWsEmptyErr);
                return;
              }
              state = await callBindingTool("binding_select", {
                ledger_root: selectedPath,
                scope: selectedScope,
                task_plan_id: selectedTask || null,
                inherit_new_sessions: selectedScope === "workspace" ? inheritWs : false,
                workspace_root: selectedScope === "workspace" ? wsForSelect : null,
                write_anchor: selectedScope === "workspace" ? inheritWs : false
              });
              updatePill();
              backdrop.classList.add("hidden");
              if (opts && typeof opts.onBound === "function") await opts.onBound(state);
            } catch (e) { renderModal(e.message || String(e)); }
          };
          actions.appendChild(cBtn);
        }
        modal.appendChild(actions);
      }
    }

    pillBtn.onclick = async () => {
      try {
        state = await callBindingTool("binding_status", {});
        if (state && state.binding) {
          selectedPath = state.binding.ledger_root || selectedPath;
          selectedTask = state.binding.task_plan_id || "";
          if (state.binding.scope) selectedScope = state.binding.scope;
        }
        renderModal("");
        backdrop.classList.remove("hidden");
      } catch (e) {
        renderModal(e.message || String(e));
        backdrop.classList.remove("hidden");
      }
    };

    state = await callBindingTool("binding_status", {});
    updatePill();
    if (state && state.bound) {
      backdrop.classList.add("hidden");
      if (opts && typeof opts.onBound === "function") await opts.onBound(state);
    } else {
      renderModal("");
      backdrop.classList.remove("hidden");
      if (opts && typeof opts.onUnbound === "function") opts.onUnbound();
    }
  }
"""


def render_app_bridge(binding_config: dict[str, Any] | None = None) -> str:
    """Return APP_BRIDGE with serialized binding configuration embedded safely."""
    cfg = binding_config or {"multiProject": False, "panelToken": "", "lang": "zh"}
    cfg_json = json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/")
    return APP_BRIDGE.replace("__BINDING_CONFIG__", cfg_json)

