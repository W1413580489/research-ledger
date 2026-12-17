"""Phase 8 Automated Tests: Client Metadata (OpenAI/CodeBuddy), B+C Loopback Local Service & Interop."""

from __future__ import annotations

import http.cookiejar
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from research_ledger import FieldNotesStore
from research_ledger.cli import main as cli_main
from research_ledger.local_service import (
    LocalUIService,
    compute_project_id,
    create_no_terminal_launcher,
    ensure_local_ui_service,
    find_running_service,
    stop_local_ui_service,
)
from research_ledger.mcp_server import MCP_NOTES_APP_URI, LedgerMCPServer
from research_ledger.project import init_project


def _open_local_session(base_url: str) -> tuple[urllib.request.OpenerDirector, dict[str, Any], str]:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    with opener.open(base_url, timeout=5) as resp:
        assert resp.status == 200
        html = resp.read().decode("utf-8")
        set_cookie = resp.headers.get("Set-Cookie") or ""
        assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie
    m = re.search(r"const LOCAL_CFG = (\{.*?\});", html)
    assert m, "Missing injected LOCAL_CFG in local HTML"
    cfg = json.loads(m.group(1))
    return opener, cfg, html


def _post_local_tool(
    opener: urllib.request.OpenerDirector,
    base_url: str,
    cfg: dict[str, Any],
    name: str,
    arguments: dict[str, Any],
    *,
    request_id: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Origin": base_url.rstrip("/"),
        "X-RL-CSRF": cfg["csrfToken"],
        "X-RL-Project-Id": cfg["projectId"],
        "X-RL-Instance-Id": cfg["instanceId"],
        "X-Requested-With": "research-ledger-local-ui",
    }
    if request_id:
        headers["X-RL-Request-Id"] = request_id
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/tool",
        data=json.dumps({"name": name, "arguments": arguments}).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with opener.open(req, timeout=5) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))["result"]


def test_note_open_merges_openai_and_antigravity_entrypoints(tmp_path: Path) -> None:
    """Section 6: note_open merges openai/ui (thread + global) while preserving Google Antigravity entrypoints."""
    srv = LedgerMCPServer(None, root=tmp_path, mode="notes-only")
    tools = {t["name"]: t for t in srv.tool_definitions()}
    meta = tools["note_open"]["_meta"]
    assert meta["ui"]["resourceUri"] == MCP_NOTES_APP_URI
    assert {e["type"] for e in meta["com.google.antigravity/ui"]["entrypoints"]} == {"aux_pane", "global"}
    assert {e["type"] for e in meta["openai/ui"]["entrypoints"]} == {"thread", "global"}
    assert srv.call_tool("note_open", {}) == {"panel": "field-notes"}


def test_local_service_security_boundaries_no_secrets_and_no_prefetch(tmp_path: Path, monkeypatch) -> None:
    """Section 8: loopback-only, Host/Origin/CSRF/Project-ID checks, zero secret in project/URL, zero body prefetch."""
    proj = tmp_path / "proj"
    proj.mkdir()
    runtime = tmp_path / "runtime"

    # Pre-seed one private note to confirm startup & bucket list never read note bodies
    pre_store = FieldNotesStore(proj)
    pre_store.capture_note(excerpt_verbatim="PRIVATE_BODY_DO_NOT_PREFETCH")

    svc = LocalUIService(proj, app="notes", lang="zh", idle_timeout_sec=60, runtime_dir=runtime)
    body_reads: list[Path] = []
    assert svc.notes is not None
    orig_read = svc.notes._read_note_record

    def _track_read(path: Path, *args: Any, **kwargs: Any) -> dict[str, Any]:
        body_reads.append(path)
        return orig_read(path, *args, **kwargs)

    monkeypatch.setattr(svc.notes, "_read_note_record", _track_read)
    svc.start_background_thread()
    try:
        base_url = svc.url
        assert base_url.startswith("http://127.0.0.1:")
        assert "?" not in base_url and "token" not in base_url.lower()

        # No runtime/secret files written inside project directory
        assert not any("ctrl_" in p.name or "inst_" in p.name for p in proj.rglob("*"))

        opener1, cfg1, html1 = _open_local_session(base_url)
        opener2, cfg2, _ = _open_local_session(base_url)
        assert cfg1["csrfToken"] != cfg2["csrfToken"]  # Independent per-client sessions
        assert "PRIVATE_BODY_DO_NOT_PREFETCH" not in html1

        # Bucket list never reads note bodies
        bkt = _post_local_tool(opener1, base_url, cfg1, "note_manage_buckets", {"action": "list"})
        assert sum(b["note_count"] for b in bkt["buckets"]) == 1
        assert body_reads == []

        # 1. Invalid Host header -> 403
        req_bad_host = urllib.request.Request(
            base_url + "api/identity", headers={"Host": "evil.example.com:80"}, method="GET"
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req_bad_host, timeout=5)
        assert exc.value.code == 403

        # 2. Cross-origin Origin header -> 403
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post_local_tool(
                opener1,
                base_url,
                cfg1,
                "note_manage_buckets",
                {"action": "list"},
                extra_headers={"Origin": "https://evil.example"},
            )
        assert exc.value.code == 403

        # 3. Missing/wrong CSRF token -> 401
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post_local_tool(
                opener1,
                base_url,
                {**cfg1, "csrfToken": "forged-csrf"},
                "note_manage_buckets",
                {"action": "list"},
            )
        assert exc.value.code == 401

        # 4. Wrong project ID -> 409 Conflict
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post_local_tool(
                opener1,
                base_url,
                {**cfg1, "projectId": "wrong-project-id"},
                "note_manage_buckets",
                {"action": "list"},
            )
        assert exc.value.code == 409

        # 5. Field Notes web scope cannot obtain approval identity or call review/approval tools -> 403
        for forbidden in ("approve_proposal", "defer_proposal", "dismiss_proposal", "note_promote", "review_roadmap"):
            with pytest.raises(urllib.error.HTTPError) as exc:
                _post_local_tool(opener1, base_url, cfg1, forbidden, {})
            assert exc.value.code == 403

        # 6. Idempotency key prevents duplicate saves on double submit
        c1 = _post_local_tool(
            opener1,
            base_url,
            cfg1,
            "note_capture",
            {"excerpt_verbatim": "Saved once only"},
            request_id="req-idemp-1",
        )
        c2 = _post_local_tool(
            opener1,
            base_url,
            cfg1,
            "note_capture",
            {"excerpt_verbatim": "Saved once only"},
            request_id="req-idemp-1",
        )
        assert c1["id"] == c2["id"]
        assert c1["bucket"] == "unclassified"

        # 7. Pulling bucket reads note bodies on demand
        pulled = _post_local_tool(opener1, base_url, cfg1, "note_pull", {"bucket": "unclassified"})
        assert pulled["total"] == 2
        assert len(body_reads) == 2
    finally:
        svc.request_stop()


def test_bc_cold_start_reuse_project_isolation_collision_and_launcher(tmp_path: Path) -> None:
    """Section 8: cold start (C), reuse (B), multi-project isolation, stranger port rejection, stop & launcher."""
    proj_a = tmp_path / "proj-a"
    proj_b = tmp_path / "proj-b"
    proj_a.mkdir()
    proj_b.mkdir()
    runtime = tmp_path / "runtime"

    try:
        # Cold start (C) for project A
        res_a1 = ensure_local_ui_service(proj_a, app="notes", idle_timeout_sec=120, runtime_dir=runtime)
        assert res_a1["reused"] is False
        assert res_a1["project_id"] == compute_project_id(proj_a)

        # Second request for project A reuses (B) the exact same instance & port
        res_a2 = ensure_local_ui_service(proj_a, app="notes", idle_timeout_sec=120, runtime_dir=runtime)
        assert res_a2["reused"] is True
        assert res_a2["port"] == res_a1["port"]
        assert res_a2["instance_id"] == res_a1["instance_id"]

        # Project B is strictly isolated on a distinct port & instance
        res_b = ensure_local_ui_service(proj_b, app="notes", idle_timeout_sec=120, runtime_dir=runtime)
        assert res_b["reused"] is False
        assert res_b["port"] != res_a1["port"]
        assert res_b["project_id"] != res_a1["project_id"]

        # CLI status & stop work cleanly
        assert cli_main(["--root", str(proj_a), "note", "ui", "--status", "--runtime-dir", str(runtime)]) == 0
        stop_a = stop_local_ui_service(proj_a, app="notes", runtime_dir=runtime)
        assert stop_a["stopped"] is True
        assert find_running_service(proj_a, app="notes", runtime_dir=runtime) is None

        # Port collision with a stranger HTTP server: registry pointing to stranger MUST NOT be reused!
        class _StrangerHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                body = b'{"service": "other-unrelated-app"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        stranger = ThreadingHTTPServer(("127.0.0.1", 0), _StrangerHandler)
        stranger_port = stranger.server_address[1]
        st_thread = threading.Thread(target=stranger.serve_forever, daemon=True)
        st_thread.start()
        try:
            # Plant stale registry entry pointing at stranger port
            from research_ledger.local_service import _registry_paths

            reg_path, _ = _registry_paths(proj_a, "notes", runtime)
            reg_path.write_text(
                json.dumps(
                    {
                        "service": "research-ledger-local-ui",
                        "app": "notes",
                        "port": stranger_port,
                        "project_id": compute_project_id(proj_a),
                        "instance_id": "stale-inst",
                    }
                ),
                encoding="utf-8",
            )
            assert find_running_service(proj_a, app="notes", runtime_dir=runtime) is None
            fresh = ensure_local_ui_service(proj_a, app="notes", idle_timeout_sec=120, runtime_dir=runtime)
            assert fresh["reused"] is False
            assert fresh["port"] != stranger_port
        finally:
            stranger.shutdown()
            stranger.server_close()

        # No-terminal launcher contains no secrets
        launcher = create_no_terminal_launcher(proj_a, tmp_path / "launchers", app="notes", lang="zh")
        assert launcher.exists()
        ltxt = launcher.read_text(encoding="utf-8")
        assert "csrf" not in ltxt.lower() and "token" not in ltxt.lower()
    finally:
        stop_local_ui_service(proj_a, app="notes", runtime_dir=runtime)
        stop_local_ui_service(proj_b, app="notes", runtime_dir=runtime)


def test_local_service_idle_timeout_respects_active_pages(tmp_path: Path) -> None:
    """Section 8: idle timeout exits cleanly only when active pages == 0 and active writes == 0."""
    runtime = tmp_path / "runtime"
    svc = LocalUIService(
        tmp_path,
        app="notes",
        idle_timeout_sec=0.6,
        heartbeat_ttl_sec=2.5,
        runtime_dir=runtime,
    )
    t = svc.start_background_thread()
    base_url = svc.url
    opener, cfg, _ = _open_local_session(base_url)

    # Send heartbeat -> marks 1 active page, keeping service alive beyond 0.6s
    hb_req = urllib.request.Request(
        base_url + "api/heartbeat",
        data=json.dumps({"client_id": "tab-1"}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Origin": base_url.rstrip("/"),
            "X-RL-CSRF": cfg["csrfToken"],
            "X-RL-Project-Id": cfg["projectId"],
            "X-RL-Instance-Id": cfg["instanceId"],
            "X-Requested-With": "research-ledger-local-ui",
        },
        method="POST",
    )
    with opener.open(hb_req, timeout=3) as resp:
        assert json.loads(resp.read().decode("utf-8"))["active_clients"] == 1

    time.sleep(0.8)
    assert t.is_alive(), "Service should stay alive while an active page heartbeat exists"

    # Disconnect page -> active pages drops to 0 -> idle watchdog exits cleanly
    dc_req = urllib.request.Request(
        base_url + "api/disconnect",
        data=json.dumps({"client_id": "tab-1"}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Origin": base_url.rstrip("/"),
            "X-RL-CSRF": cfg["csrfToken"],
            "X-RL-Project-Id": cfg["projectId"],
            "X-RL-Instance-Id": cfg["instanceId"],
            "X-Requested-With": "research-ledger-local-ui",
        },
        method="POST",
    )
    with opener.open(dc_req, timeout=3) as resp:
        assert json.loads(resp.read().decode("utf-8"))["active_clients"] == 0

    t.join(timeout=4.0)
    assert not t.is_alive(), "Service should exit automatically once idle with no active pages"


def test_native_mcp_and_local_web_interoperability(tmp_path: Path) -> None:
    """Section 9: native MCP panel and local browser share the exact same project storage seamlessly."""
    ledger = init_project(
        tmp_path,
        project_name="Interop Study",
        objective_summary="Verify native + local web interop",
        plan_summary="Plan",
    )
    mcp_srv = LedgerMCPServer(ledger, mode="full")
    svc = LocalUIService(tmp_path, app="notes", idle_timeout_sec=60, runtime_dir=tmp_path / "rt", write_registry=False)
    svc.start_background_thread()
    try:
        opener, cfg, _ = _open_local_session(svc.url)

        # Save unclassified excerpt from browser web UI -> readable from MCP
        web_cap = _post_local_tool(
            opener, svc.url, cfg, "note_capture", {"excerpt_verbatim": "Saved from browser web UI"}
        )
        assert web_cap["bucket"] == "unclassified"
        mcp_pull = mcp_srv.call_tool("note_pull", {"bucket": "unclassified"})
        assert any(n["id"] == web_cap["id"] for n in mcp_pull["notes"])

        # Move to paper bucket via MCP -> reflected in browser search & bucket pull
        mcp_srv.call_tool("note_mark", {"note_id": web_cap["id"], "bucket": "paper"})
        web_paper = _post_local_tool(opener, svc.url, cfg, "note_pull", {"bucket": "03_paper_material"})
        assert any(n["id"] == web_cap["id"] for n in web_paper["notes"])

        # Global search & archive from browser -> reflected in MCP
        web_search = _post_local_tool(opener, svc.url, cfg, "note_pull", {"query": "browser web UI"})
        assert web_search["total"] == 1
        _post_local_tool(opener, svc.url, cfg, "note_mark", {"note_id": web_cap["id"], "status": "archived"})
        mcp_arch = mcp_srv.call_tool("note_pull", {"bucket": "archive_discarded", "include_archived": True})
        assert any(n["id"] == web_cap["id"] and n["status"] == "archived" for n in mcp_arch["notes"])
    finally:
        svc.request_stop()


def test_field_notes_local_http_disconnect_and_auth_denial_js_smoke(tmp_path: Path) -> None:
    """Verify embedded JS preserves drafts on disconnect/auth denial, verifies project on reconnect, never auto-resends."""
    if not shutil.which("node"):
        pytest.skip("Node.js required for embedded JS smoke test")

    from research_ledger.notes import render_field_notes_html

    local_html = render_field_notes_html(
        lang="zh",
        transport="local_http",
        local_config={
            "app": "notes",
            "projectId": "proj-123",
            "projectLabel": "Demo",
            "instanceId": "inst-1",
            "csrfToken": "csrf-1",
            "heartbeatMs": 60000,
        },
    )
    js_test = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const html = require("node:fs").readFileSync(0, "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(r => setImmediate(r));

function element(classes = "") {
  const names = new Set((classes || "").split(" ").filter(Boolean));
  return {
    value: "", textContent: "", children: [], style: {}, disabled: false,
    setAttribute(k,v) { this[k]=v; }, blur() {}, focus() {},
    appendChild(el) { this.children.push(el); },
    replaceChildren() { this.children = []; },
    set innerHTML(_v) { this.replaceChildren(); },
    classList: {
      add: n => names.add(n), remove: n => names.delete(n),
      contains: n => names.has(n),
      toggle(n, on) { if (on) names.add(n); else names.delete(n); }
    }
  };
}

(async () => {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) {
    dom[id] = element(cls);
  }
  let failCapture = true;
  let identityProject = "proj-wrong";
  let captureAttempts = 0;

  async function mockFetch(url, opts = {}) {
    if (url === "/api/heartbeat") {
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    }
    if (url === "/api/identity") {
      return {
        ok: true, status: 200,
        json: async () => ({ service: "research-ledger-local-ui", app: "notes", project_id: identityProject, instance_id: "inst-2" })
      };
    }
    if (url === "/api/session/refresh") {
      return { ok: true, status: 200, json: async () => ({ csrf_token: "csrf-2", instance_id: "inst-2" }) };
    }
    if (url === "/api/tool") {
      const body = JSON.parse(opts.body);
      if (body.name === "note_manage_buckets") {
        return { ok: true, status: 200, json: async () => ({ result: { buckets: [{ id: "unclassified", label: "未分类", default_capture: true, system: true, note_count: 0 }] } }) };
      }
      if (body.name === "note_capture") {
        captureAttempts++;
        if (failCapture) throw new Error("ECONNREFUSED");
        return { ok: true, status: 200, json: async () => ({ result: { id: "n-1", bucket: "unclassified", bucket_label: "未分类" } }) };
      }
    }
    return { ok: false, status: 404, json: async () => ({ error: "not found" }) };
  }

  vm.runInNewContext(script, {
    window: { addEventListener() {} },
    document: { getElementById: id => dom[id], documentElement: element(), createElement: () => element(), createTextNode: s => ({ textContent: s }) },
    fetch: mockFetch,
    setTimeout(fn, ms) { return setTimeout(fn, ms).unref(); },
    clearTimeout,
    setInterval(fn, ms) { return setInterval(fn, ms).unref(); },
    clearInterval,
  });
  await tick();

  assert.equal(dom.themeBtn.textContent, "☾");
  dom.themeBtn.onclick();
  assert.equal(dom.viewThemeBtn.textContent, "☀");
  dom.viewThemeBtn.onclick();
  assert.equal(dom.themeBtn.textContent, "☾");

  // 1. User types draft, server disconnects during Save -> draft MUST be preserved and reconnect bar shown!
  dom.excerptInput.value = "Important unsaved draft";
  await dom.saveNoteBtn.onclick();
  assert.equal(captureAttempts, 1);
  assert.equal(dom.excerptInput.value, "Important unsaved draft");
  assert.equal(dom.localReconnectBar.classList.contains("hidden"), false);

  // 2. Reconnect against WRONG project -> MUST fail and preserve draft without resending!
  await dom.reconnectLocalBtn.onclick();
  assert.equal(captureAttempts, 1);
  assert.equal(dom.excerptInput.value, "Important unsaved draft");
  assert.match(dom.captureBanner.textContent, /PROJECT_MISMATCH/);

  // 3. Reconnect against MATCHING project -> succeeds, STILL does NOT auto-resend, draft stays intact!
  identityProject = "proj-123";
  failCapture = false;
  await dom.reconnectLocalBtn.onclick();
  assert.equal(captureAttempts, 1);
  assert.equal(dom.excerptInput.value, "Important unsaved draft");
  assert.equal(dom.localReconnectBar.classList.contains("hidden"), true);

  // 4. User manually clicks Save -> succeeds and clears form!
  await dom.saveNoteBtn.onclick();
  assert.equal(captureAttempts, 2);
  assert.equal(dom.excerptInput.value, "");
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
    subprocess.run(
        ["node", "-e", js_test],
        input=local_html,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=15,
    )


def test_status_during_windows_registry_cleanup(tmp_path, monkeypatch):
    from research_ledger.local_service import _registry_paths

    runtime = tmp_path / "runtime"
    registry, control = _registry_paths(tmp_path, "notes", runtime)
    registry.write_text("{}", encoding="utf-8")
    control.write_text("test", encoding="utf-8")
    read = Path.read_text

    def locked(path, *args, **kwargs):
        if path == registry:
            raise PermissionError("deletion pending")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    assert find_running_service(tmp_path, app="notes", runtime_dir=runtime) is None
    assert registry.exists() and control.exists()


def test_loopback_bind_without_reverse_dns(tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getfqdn", lambda *_: pytest.fail("unexpected reverse lookup"))
    svc = LocalUIService(tmp_path, app="notes", runtime_dir=tmp_path / "runtime")
    with svc.build_server() as server:
        assert server.server_name == "127.0.0.1"
        assert server.server_port == svc.port > 0


def test_local_control_ignores_system_proxy(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    svc = LocalUIService(tmp_path, app="notes", runtime_dir=runtime)
    thread = svc.start_background_thread()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: pytest.fail("used system opener"))
    try:
        running = find_running_service(tmp_path, app="notes", runtime_dir=runtime)
        assert running and running["instance_id"] == svc.instance_id
        assert stop_local_ui_service(tmp_path, app="notes", runtime_dir=runtime)["stopped"]
    finally:
        svc.request_stop()
        thread.join(timeout=5)


def test_early_rejections_return_status_with_unread_body(tmp_path):
    import http.client

    svc = LocalUIService(tmp_path, app="notes", runtime_dir=tmp_path / "runtime")
    thread = svc.start_background_thread()
    try:
        for size in (16, 32768):
            for _ in range(10):
                conn = http.client.HTTPConnection("127.0.0.1", svc.port, timeout=3)
                try:
                    conn.request("POST", "/api/stop", body=b"x" * size,
                                 headers={"X-RL-Control-Token": "invalid"})
                    with conn.getresponse() as response:
                        assert response.status == 403
                        assert json.loads(response.read())["error"] == "Invalid control token"
                finally:
                    conn.close()
    finally:
        svc.request_stop()
        thread.join(timeout=5)
