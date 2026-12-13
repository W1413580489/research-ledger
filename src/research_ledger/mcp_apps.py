"""Shared, dependency-free UI bridges for MCP Apps iframes and loopback local HTTP windows."""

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

  function postRpc(method, params) {
    if (method === "tools/call" && !toolsReady) {
      return Promise.reject(new Error("MCP Apps tools unavailable"));
    }
    const id = reqSeq++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pendingRpc.delete(id);
        reject(new Error(method + " timed out"));
      }, method === "ui/initialize" ? 10000 : 60000);
      pendingRpc.set(id, { resolve, reject, timer });
      window.parent.postMessage({ jsonrpc: "2.0", id, method, params }, "*");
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
    } else if (msg.method === "ui/notifications/host-context-changed") {
      applyTheme(msg.params);
    } else if (msg.method === "ui/notifications/tool-result" && msg.params?.structuredContent) {
      onToolResult(msg.params.structuredContent);
    }
  });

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
