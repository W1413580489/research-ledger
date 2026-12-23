"""B+C Local Loopback UI Service for optional extensions (Field Notes & Research Review).

- B (Reuse): multiple clients for the same OS user, project root, and extension scope
  reuse one loopback server instance after verifying project & instance identity.
- C (On-demand cold start): starts only when requested, binds strictly to 127.0.0.1,
  never auto-starts at boot, never polls external platforms, and exits cleanly after idle.
- Strict isolation:
  * `notes` scope exposes only Field Notes operations (never approval/ledger writes).
  * `review` scope exposes only read-only Research Review queries (never reads `notes/`,
    never writes ledger or approves proposals).
- Security boundaries:
  * Loopback-only (`127.0.0.1`), Host/Origin/Referer/Sec-Fetch-Site validation.
  * Short-lived HttpOnly SameSite=Strict session cookie + in-memory CSRF token.
  * No secrets in URLs, logs, or inside the project directory.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import http.cookies
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import http.client
import socketserver
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .errors import EvidenceSecurityError, LedgerError, PermissionDeniedError, ValidationError
from .notes import FieldNotesStore, render_field_notes_html

VALID_APPS = ("notes", "review")
_SERVICE_ID = "research-ledger-local-ui"
_SESSION_COOKIE_NAME = "rl_local_sid"
_DEFAULT_SESSION_TTL_SEC = 1800
_DEFAULT_IDLE_TIMEOUT_SEC = 900
_DEFAULT_HEARTBEAT_TTL_SEC = 75
_IDEMPOTENCY_CACHE_MAX = 512


def compute_project_id(root: Path) -> str:
    """Deterministic fingerprint for a canonical project directory."""
    canonical = str(Path(root).resolve())
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def get_user_runtime_dir(override: Path | str | None = None) -> Path:
    """Return a user-private runtime directory OUTSIDE any project directory."""
    if override is not None:
        base = Path(override).resolve()
    elif os.environ.get("RESEARCH_LEDGER_RUNTIME_DIR"):
        base = Path(os.environ["RESEARCH_LEDGER_RUNTIME_DIR"]).resolve()
    elif sys.platform.startswith("win"):
        local_app = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        base = (Path(local_app) / "research-ledger" / "runtime").resolve()
    else:
        xdg = os.environ.get("XDG_RUNTIME_DIR")
        if xdg:
            base = (Path(xdg) / "research-ledger").resolve()
        else:
            base = (Path.home() / ".cache" / "research-ledger" / "runtime").resolve()
    base.mkdir(parents=True, exist_ok=True)
    if not sys.platform.startswith("win"):
        try:
            os.chmod(base, stat.S_IRWXU)
        except OSError:
            pass
    return base


def _registry_key(root: Path, app: str) -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = str(os.getuid()) if hasattr(os, "getuid") else "user"
    raw = f"{user}:{app}:{Path(root).resolve()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _registry_paths(root: Path, app: str, runtime_dir: Path | None = None) -> tuple[Path, Path]:
    rdir = get_user_runtime_dir(runtime_dir)
    key = _registry_key(root, app)
    return rdir / f"inst_{key}.json", rdir / f"ctrl_{key}.key"


def _write_private_file(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + f".{secrets.token_hex(4)}.tmp")
    tmp.write_text(text, encoding="utf-8")
    if not sys.platform.startswith("win"):
        try:
            os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    tmp.replace(path)


class _LoopbackServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer normally calls getfqdn(), which can block on name resolution.
        # This service only accepts the numeric IPv4 loopback address.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def _probe_identity(port: int, timeout: float = 1.5) -> dict[str, Any] | None:
    # Never consult system proxies or follow redirects for local control requests.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/api/identity")
        with conn.getresponse() as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and data.get("service") == _SERVICE_ID:
                return data
            return None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def _detect_lang(root: Path, explicit_lang: str | None) -> str:
    if explicit_lang:
        return "en" if str(explicit_lang).strip().lower().startswith("en") else "zh"
    db_path = root / ".research-lab" / "ledger.sqlite"
    if db_path.exists():
        try:
            ledger = ResearchLedger(root)
            detected = str(ledger.profile.lang or "zh")
            return "en" if detected.lower().startswith("en") else "zh"
        except Exception:
            pass
    return "zh"


class LocalUIService:
    """Loopback-only HTTP server hosting either Field Notes (`notes`) or Research Review (`review`)."""

    def __init__(
        self,
        root: Path,
        *,
        app: str,
        lang: str | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
        idle_timeout_sec: float = _DEFAULT_IDLE_TIMEOUT_SEC,
        session_ttl_sec: float = _DEFAULT_SESSION_TTL_SEC,
        heartbeat_ttl_sec: float = _DEFAULT_HEARTBEAT_TTL_SEC,
        role: str = "human_approver",
        runtime_dir: Path | str | None = None,
        write_registry: bool = True,
    ) -> None:
        if app not in VALID_APPS:
            raise ValidationError(f"Unsupported local UI app scope: {app!r} (expected one of {VALID_APPS})")
        if host != "127.0.0.1":
            raise ValidationError("Local UI service must bind strictly to loopback 127.0.0.1")

        self.root = Path(root).resolve()
        self.app = app
        self.lang = _detect_lang(self.root, lang)
        self.host = "127.0.0.1"
        self.requested_port = int(port)
        self.idle_timeout_sec = max(0.0, float(idle_timeout_sec))
        self.session_ttl_sec = max(10.0, float(session_ttl_sec))
        self.heartbeat_ttl_sec = max(2.0, float(heartbeat_ttl_sec))
        self.role = role
        self.runtime_dir = get_user_runtime_dir(runtime_dir)
        self.write_registry = write_registry

        self.project_id = compute_project_id(self.root)
        self.project_label = self.root.name or "project"
        self.instance_id = f"rlui-{secrets.token_hex(12)}"
        self._csrf_secret = secrets.token_bytes(32)
        self._control_token = secrets.token_urlsafe(32)

        # Scope isolation: `review` NEVER instantiates FieldNotesStore or reads `notes/`.
        # `notes` NEVER exposes ledger writes, approvals, or review views.
        self.notes: FieldNotesStore | None = None
        self.ledger: ResearchLedger | None = None
        if self.app == "notes":
            ledger_opt = (
                ResearchLedger(self.root)
                if (self.root / ".research-lab" / "ledger.sqlite").exists()
                else None
            )
            self.notes = FieldNotesStore(self.root, ledger=ledger_opt)
            if ledger_opt is not None:
                try:
                    pname = ledger_opt.get_meta_snapshot().get("project_name")
                    if pname:
                        self.project_label = str(pname)
                except Exception:
                    pass
        else:
            ledger = ResearchLedger(self.root)
            if not ledger.db_path.exists():
                raise LedgerError(
                    f"未找到已初始化的研究账本：{ledger.db_path}；请先在项目目录执行 `lab init`"
                )
            self.ledger = ledger
            try:
                pname = ledger.get_meta_snapshot().get("project_name")
                if pname:
                    self.project_label = str(pname)
            except Exception:
                pass

        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, float]] = {}
        self._active_clients: dict[str, float] = {}
        self._active_writes: int = 0
        self._last_activity: float = time.monotonic()
        self._idempotency_cache: dict[str, dict[str, Any]] = {}
        self._stop_event = threading.Event()
        self._httpd: ThreadingHTTPServer | None = None
        self._idle_thread: threading.Thread | None = None
        self.port: int = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def _mint_session(self) -> tuple[str, str]:
        sid = f"sid-{secrets.token_urlsafe(24)}"
        now = time.monotonic()
        with self._lock:
            self._prune_sessions_locked(now)
            self._sessions[sid] = {"created_at": now, "expires_at": now + self.session_ttl_sec}
        csrf = self._csrf_for_sid(sid)
        return sid, csrf

    def _csrf_for_sid(self, sid: str) -> str:
        return hmac.new(self._csrf_secret, sid.encode("utf-8"), hashlib.sha256).hexdigest()

    def _prune_sessions_locked(self, now: float) -> None:
        expired = [k for k, v in self._sessions.items() if v["expires_at"] <= now]
        for k in expired:
            self._sessions.pop(k, None)

    def _validate_session(self, sid: str | None, csrf: str | None) -> bool:
        if not sid or not csrf:
            return False
        now = time.monotonic()
        with self._lock:
            self._prune_sessions_locked(now)
            rec = self._sessions.get(sid)
            if rec is None:
                return False
            expected = self._csrf_for_sid(sid)
            if not hmac.compare_digest(expected, csrf):
                return False
            # Sliding short-lived expiration
            rec["expires_at"] = now + self.session_ttl_sec
            return True

    def _touch_activity(self, client_id: str | None = None, *, disconnect: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            self._last_activity = now
            if client_id:
                if disconnect:
                    self._active_clients.pop(client_id, None)
                else:
                    self._active_clients[client_id] = now

    def active_client_count(self) -> int:
        now = time.monotonic()
        with self._lock:
            stale = [cid for cid, ts in self._active_clients.items() if (now - ts) > self.heartbeat_ttl_sec]
            for cid in stale:
                self._active_clients.pop(cid, None)
            return len(self._active_clients)

    def _allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def _allowed_origins(self) -> set[str]:
        return {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}

    def _render_app_html(self, csrf_token: str) -> str:
        local_cfg = {
            "app": self.app,
            "projectId": self.project_id,
            "projectLabel": self.project_label,
            "instanceId": self.instance_id,
            "csrfToken": csrf_token,
            "heartbeatMs": int(max(5000, min(25000, (self.heartbeat_ttl_sec * 1000) / 3))),
        }
        if self.app == "notes":
            return render_field_notes_html(lang=self.lang, transport="local_http", local_config=local_cfg)
        from .review import render_research_review_html

        return render_research_review_html(lang=self.lang, transport="local_http", local_config=local_cfg)

    def _dispatch_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if self.app == "notes":
            assert self.notes is not None
            if name == "note_manage_buckets":
                act = str(args.get("action") or "list")
                if act == "list":
                    return {
                        "buckets": self.notes.list_buckets(),
                        "last_source_tool": self.notes.get_last_source_tool(),
                    }
                if act == "create":
                    return self._run_write(
                        lambda: self.notes.create_bucket(
                            bucket_id=args.get("bucket_id"),
                            label=str(args.get("label") or ""),
                            label_en=args.get("label_en"),
                            alias=args.get("alias"),
                            description=str(args.get("description") or ""),
                        )
                    )
                if act == "update":
                    return self._run_write(
                        lambda: self.notes.update_bucket(
                            bucket_ref=str(args["bucket_ref"]),
                            label=args.get("label"),
                            label_en=args.get("label_en"),
                            alias=args.get("alias"),
                            description=args.get("description"),
                            new_id=args.get("new_id"),
                        )
                    )
                if act == "delete":
                    return self._run_write(
                        lambda: self.notes.delete_bucket(
                            bucket_ref=str(args["bucket_ref"]),
                            move_notes_to=str(args.get("move_notes_to") or "archive_discarded"),
                        )
                    )
                raise ValidationError(f"Unsupported bucket action: {act!r}")

            if name == "note_capture":
                if request_id:
                    with self._lock:
                        cached = self._idempotency_cache.get(request_id)
                        if cached is not None:
                            return cached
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
                res = self._run_write(
                    lambda: self.notes.capture_note(
                        excerpt_verbatim=str(args.get("excerpt_verbatim") or ""),
                        bucket=args.get("bucket"),
                        human_intent_verbatim=str(args.get("human_intent_verbatim") or ""),
                        intent_input_mode=args.get("intent_input_mode"),
                        user_prompts_verbatim=args.get("user_prompts_verbatim"),
                        source_tool=str(args.get("source_tool") or ""),
                        origin_ref=str(args.get("origin_ref") or ""),
                        trigger_condition=str(args.get("trigger_condition") or ""),
                        capturer_id="local_web_user",
                        extra_fields=extra_fields or None,
                    )
                )
                if request_id:
                    with self._lock:
                        if len(self._idempotency_cache) >= _IDEMPOTENCY_CACHE_MAX:
                            self._idempotency_cache.clear()
                        self._idempotency_cache[request_id] = res
                return res

            if name == "note_pull":
                return self.notes.pull_notes(
                    bucket=args.get("bucket"),
                    status=args.get("status"),
                    linked_node=args.get("linked_node"),
                    query=args.get("query"),
                    min_seq=args.get("min_seq"),
                    max_seq=args.get("max_seq"),
                    limit=int(args.get("limit", 50)),
                    include_archived=bool(args.get("include_archived", False)),
                    include_ai_speculation=bool(args.get("include_ai_speculation", False)),
                )

            if name == "note_mark":
                return self._run_write(
                    lambda: self.notes.mark_note(
                        note_id=str(args["note_id"]),
                        bucket=args.get("bucket"),
                        status=args.get("status"),
                        linked_nodes=args.get("linked_nodes"),
                        add_nodes=args.get("add_nodes"),
                        trigger_condition=args.get("trigger_condition"),
                    )
                )

            raise PermissionDeniedError(f"Operation not permitted in Field Notes local web scope: {name!r}")

        # `review` scope: STRICTLY READ-ONLY, ZERO Field Notes access, ZERO ledger mutations/approvals
        assert self.ledger is not None
        from .review import (
            build_experiments_view,
            build_roadmap_view,
            build_timeline_replay_view,
            read_traceable_source,
        )

        if name == "review_roadmap":
            return build_roadmap_view(self.ledger, role=self.role, lang=self.lang)
        if name == "review_experiments":
            return build_experiments_view(
                self.ledger,
                role=self.role,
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
                self.ledger,
                role=self.role,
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
                self.ledger,
                role=self.role,
                doc_id=args.get("doc_id"),
                evidence_ref=args.get("evidence_ref"),
                record_id=args.get("record_id"),
                offset=int(args.get("offset", 0)),
                limit=int(args.get("limit", 16384)),
            )
        raise PermissionDeniedError(f"Read-only Research Review scope rejects operation: {name!r}")

    def _run_write(self, fn: Any) -> Any:
        with self._lock:
            self._active_writes += 1
            self._last_activity = time.monotonic()
        try:
            return fn()
        finally:
            with self._lock:
                self._active_writes = max(0, self._active_writes - 1)
                self._last_activity = time.monotonic()

    def _write_registry_files(self) -> None:
        if not self.write_registry:
            return
        reg_path, ctrl_path = _registry_paths(self.root, self.app, self.runtime_dir)
        reg_payload = {
            "service": _SERVICE_ID,
            "app": self.app,
            "pid": os.getpid(),
            "host": self.host,
            "port": self.port,
            "project_id": self.project_id,
            "project_label": self.project_label,
            "instance_id": self.instance_id,
            "lang": self.lang,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        _write_private_file(reg_path, json.dumps(reg_payload, ensure_ascii=False, indent=2) + "\n")
        _write_private_file(ctrl_path, self._control_token + "\n")

    def _cleanup_registry_files(self) -> None:
        if not self.write_registry:
            return
        reg_path, ctrl_path = _registry_paths(self.root, self.app, self.runtime_dir)
        try:
            if reg_path.exists():
                data = json.loads(reg_path.read_text(encoding="utf-8"))
                if data.get("instance_id") == self.instance_id:
                    reg_path.unlink(missing_ok=True)
                    ctrl_path.unlink(missing_ok=True)
        except Exception:
            pass

    def build_server(self) -> ThreadingHTTPServer:
        service = self

        class _LocalHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _send_bytes(
                self,
                status: int,
                body: bytes,
                *,
                content_type: str,
                extra_headers: dict[str, str] | None = None,
                close_connection: bool = False,
            ) -> None:
                self.send_response(status)
                if close_connection:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "same-origin")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                    "connect-src 'self'; img-src 'self' data:; form-action 'none'; frame-ancestors 'self'",
                )
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
                if close_connection and self.command == "POST":
                    # Early rejections and CLI stop reply before reading the body.
                    # An immediate close with unread data can reset the connection
                    # on Windows. Discard bounded input without decoding or dispatch.
                    try:
                        remaining = min(int(self.headers.get("Content-Length", "0")), 65536)
                        deadline = time.monotonic() + 0.25
                        while remaining > 0:
                            timeout = deadline - time.monotonic()
                            if timeout <= 0:
                                break
                            self.connection.settimeout(timeout)
                            chunk = self.rfile.read1(remaining)
                            if not chunk:
                                break
                            remaining -= len(chunk)
                    except (OSError, ValueError):
                        pass


            def _send_json(
                self,
                status: int,
                payload: dict[str, Any],
                *,
                extra_headers: dict[str, str] | None = None,
                close_connection: bool = False,
            ) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self._send_bytes(
                    status,
                    body,
                    content_type="application/json; charset=utf-8",
                    extra_headers=extra_headers,
                    close_connection=close_connection,
                )

            def _check_host(self) -> bool:
                host = (self.headers.get("Host") or "").strip().lower()
                if host not in service._allowed_hosts():
                    self._send_json(403, {"error": "Forbidden Host header (loopback only)"}, close_connection=True)
                    return False
                return True

            def _check_origin_and_fetch(self, *, require_origin_or_marker: bool) -> bool:
                sec_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if sec_site and sec_site not in ("same-origin", "none"):
                    self._send_json(403, {"error": "Cross-site request blocked"}, close_connection=True)
                    return False
                origin = (self.headers.get("Origin") or "").strip().lower()
                if origin and origin not in service._allowed_origins():
                    self._send_json(403, {"error": "Cross-origin request blocked"}, close_connection=True)
                    return False
                referer = (self.headers.get("Referer") or "").strip()
                if referer:
                    parsed = urllib.parse.urlsplit(referer)
                    ref_origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
                    if ref_origin not in service._allowed_origins():
                        self._send_json(403, {"error": "Cross-origin Referer blocked"}, close_connection=True)
                        return False
                if require_origin_or_marker:
                    marker = (self.headers.get("X-Requested-With") or "").strip()
                    if not origin and marker != _SERVICE_ID:
                        self._send_json(
                            403,
                            {"error": "Missing same-origin header or local client marker"},
                            close_connection=True,
                        )
                        return False
                return True

            def _extract_sid(self) -> str | None:
                raw_cookie = self.headers.get("Cookie") or ""
                if not raw_cookie:
                    return None
                jar = http.cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                except http.cookies.CookieError:
                    return None
                morsel = jar.get(_SESSION_COOKIE_NAME)
                return morsel.value if morsel else None

            def _cookie_header(self, sid: str) -> str:
                ttl = int(service.session_ttl_sec)
                return f"{_SESSION_COOKIE_NAME}={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}"

            def _read_json_body(self) -> dict[str, Any]:
                raw_len = self.headers.get("Content-Length") or "0"
                try:
                    length = int(raw_len)
                except ValueError:
                    return {}
                if length <= 0:
                    return {}
                if length > 4 * 1024 * 1024:
                    raise ValidationError("Request payload too large")
                raw = self.rfile.read(length)
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValidationError("JSON body must be an object")
                return data

            def _verify_project_headers(self) -> bool:
                req_pid = (self.headers.get("X-RL-Project-Id") or "").strip()
                if req_pid != service.project_id:
                    self._send_json(
                        409,
                        {
                            "error": "Project identity mismatch; reconnect and verify project before retrying",
                            "expected_project_id": service.project_id,
                        },
                        close_connection=True,
                    )
                    return False
                req_iid = (self.headers.get("X-RL-Instance-Id") or "").strip()
                if req_iid and req_iid != service.instance_id:
                    self._send_json(
                        409,
                        {"error": "Local service instance changed; reconnect and verify project first"},
                        close_connection=True,
                    )
                    return False
                return True

            def do_GET(self) -> None:  # noqa: N802
                if not self._check_host():
                    return
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path

                if path == "/api/identity":
                    self._send_json(
                        200,
                        {
                            "service": _SERVICE_ID,
                            "app": service.app,
                            "project_id": service.project_id,
                            "project_label": service.project_label,
                            "instance_id": service.instance_id,
                            "lang": service.lang,
                            "pid": os.getpid(),
                        },
                    )
                    return

                if path == "/api/health":
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "app": service.app,
                            "project_id": service.project_id,
                            "instance_id": service.instance_id,
                            "active_clients": service.active_client_count(),
                        },
                    )
                    return

                if path in ("/", "/index.html"):
                    if not self._check_origin_and_fetch(require_origin_or_marker=False):
                        return
                    service._touch_activity()
                    sid, csrf = service._mint_session()
                    html = service._render_app_html(csrf)
                    self._send_bytes(
                        200,
                        html.encode("utf-8"),
                        content_type="text/html; charset=utf-8",
                        extra_headers={"Set-Cookie": self._cookie_header(sid)},
                    )
                    return

                self._send_json(404, {"error": f"Not found: {path}"})

            def do_POST(self) -> None:  # noqa: N802
                if not self._check_host():
                    return
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path

                # Control-token stop path for CLI `lab note ui --stop` / `lab review-ui --stop`
                ctrl_hdr = (self.headers.get("X-RL-Control-Token") or "").strip()
                if path == "/api/stop" and ctrl_hdr:
                    if not hmac.compare_digest(service._control_token, ctrl_hdr):
                        self._send_json(403, {"error": "Invalid control token"}, close_connection=True)
                        return
                    self._send_json(200, {"stopping": True, "instance_id": service.instance_id}, close_connection=True)
                    service.request_stop()
                    return

                if not self._check_origin_and_fetch(require_origin_or_marker=True):
                    return

                if path == "/api/session/refresh":
                    try:
                        body = self._read_json_body()
                    except Exception as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    req_pid = (self.headers.get("X-RL-Project-Id") or str(body.get("project_id") or "")).strip()
                    if req_pid != service.project_id:
                        self._send_json(409, {"error": "Project identity mismatch"})
                        return
                    sid, csrf = service._mint_session()
                    cid = str(body.get("client_id") or "").strip() or None
                    service._touch_activity(cid)
                    self._send_json(
                        200,
                        {
                            "csrf_token": csrf,
                            "project_id": service.project_id,
                            "instance_id": service.instance_id,
                        },
                        extra_headers={"Set-Cookie": self._cookie_header(sid)},
                    )
                    return

                sid = self._extract_sid()
                csrf = (self.headers.get("X-RL-CSRF") or "").strip()
                if not service._validate_session(sid, csrf):
                    self._send_json(
                        401,
                        {"error": "Session missing, expired, or invalid CSRF token"},
                        close_connection=True,
                    )
                    return

                if not self._verify_project_headers():
                    return

                try:
                    body = self._read_json_body()
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                    return

                if path == "/api/heartbeat":
                    cid = str(body.get("client_id") or "").strip() or None
                    service._touch_activity(cid)
                    self._send_json(200, {"ok": True, "active_clients": service.active_client_count()})
                    return

                if path == "/api/disconnect":
                    cid = str(body.get("client_id") or "").strip() or None
                    service._touch_activity(cid, disconnect=True)
                    self._send_json(200, {"ok": True, "active_clients": service.active_client_count()})
                    return

                if path == "/api/stop":
                    self._send_json(200, {"stopping": True, "instance_id": service.instance_id})
                    service.request_stop()
                    return

                if path == "/api/tool":
                    service._touch_activity()
                    tool_name = str(body.get("name") or "").strip()
                    tool_args = body.get("arguments") or {}
                    if not isinstance(tool_args, dict):
                        self._send_json(400, {"error": "arguments must be an object"})
                        return
                    req_id = (self.headers.get("X-RL-Request-Id") or "").strip() or None
                    try:
                        res = service._dispatch_tool(tool_name, tool_args, request_id=req_id)
                        self._send_json(200, {"result": res})
                    except PermissionDeniedError as exc:
                        self._send_json(403, {"error": str(exc)})
                    except (ValidationError, EvidenceSecurityError, LedgerError) as exc:
                        self._send_json(400, {"error": str(exc)})
                    except Exception as exc:
                        self._send_json(500, {"error": str(exc)})
                    return

                self._send_json(404, {"error": f"Not found: {path}"})

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Silence access logs so neither URLs nor headers leak into terminal logs.
                return

        httpd = _LoopbackServer((self.host, self.requested_port), _LocalHandler)
        self.port = int(httpd.server_address[1])
        self._httpd = httpd
        return httpd

    def _idle_watchdog(self) -> None:
        if self.idle_timeout_sec <= 0:
            return
        poll = min(0.5, max(0.05, self.idle_timeout_sec / 4.0))
        while not self._stop_event.wait(poll):
            now = time.monotonic()
            with self._lock:
                stale = [
                    cid for cid, ts in self._active_clients.items() if (now - ts) > self.heartbeat_ttl_sec
                ]
                for cid in stale:
                    self._active_clients.pop(cid, None)
                idle_for = now - self._last_activity
                should_stop = (
                    self._active_writes == 0
                    and len(self._active_clients) == 0
                    and idle_for >= self.idle_timeout_sec
                )
            if should_stop:
                self.request_stop()
                return

    def start_background_thread(self) -> threading.Thread:
        """Start serving in a daemon thread (useful for tests and embedded runners)."""
        httpd = self.build_server()
        self._write_registry_files()
        self._idle_thread = threading.Thread(target=self._idle_watchdog, daemon=True)
        self._idle_thread.start()
        t = threading.Thread(target=self._serve_and_cleanup, args=(httpd,), daemon=True)
        t.start()
        return t

    def _serve_and_cleanup(self, httpd: ThreadingHTTPServer) -> None:
        try:
            httpd.serve_forever(poll_interval=0.2)
        finally:
            self._stop_event.set()
            try:
                httpd.server_close()
            except Exception:
                pass
            self._cleanup_registry_files()

    def serve_forever(self) -> None:
        """Start serving in the current process until stopped or idle timeout expires."""
        httpd = self.build_server()
        self._write_registry_files()
        self._idle_thread = threading.Thread(target=self._idle_watchdog, daemon=True)
        self._idle_thread.start()
        self._serve_and_cleanup(httpd)

    def request_stop(self) -> None:
        """Trigger asynchronous graceful shutdown without deadlocking request handlers."""
        self._stop_event.set()
        httpd = self._httpd
        if httpd is not None:
            threading.Thread(target=httpd.shutdown, daemon=True).start()


def find_running_service(
    root: Path,
    *,
    app: str,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any] | None:
    """Look up a registered loopback instance for (current user, app, project) and verify identity."""
    canonical_root = Path(root).resolve()
    expected_pid = compute_project_id(canonical_root)
    # Lookups must not unlink a registration being removed or atomically replaced
    # by another instance. The owning service cleans up on shutdown.
    reg_path, _ = _registry_paths(canonical_root, app, runtime_dir)
    try:
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        if not isinstance(reg, dict):
            return None
        port = int(reg.get("port") or 0)
        inst_id = str(reg.get("instance_id") or "")
    except (OSError, ValueError, TypeError, OverflowError):
        return None
    if not 0 < port <= 65535 or not inst_id:
        return None

    live = _probe_identity(port)
    if (
        live is not None
        and live.get("service") == _SERVICE_ID
        and live.get("app") == app
        and live.get("project_id") == expected_pid
        and live.get("instance_id") == inst_id
    ):
        return {
            "running": True,
            "app": app,
            "url": f"http://127.0.0.1:{port}/",
            "port": port,
            "pid": live.get("pid"),
            "project_id": expected_pid,
            "project_label": live.get("project_label", reg.get("project_label", "")),
            "instance_id": inst_id,
            "lang": live.get("lang", reg.get("lang", "zh")),
        }

    # Never reuse a stale or unrelated service. A fresh start replaces the record.
    return None


def stop_local_ui_service(
    root: Path,
    *,
    app: str,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Gracefully stop a verified running local UI instance for (current user, app, project)."""
    canonical_root = Path(root).resolve()
    running = find_running_service(canonical_root, app=app, runtime_dir=runtime_dir)
    if not running:
        return {"stopped": False, "reason": "not_running", "app": app}

    _, ctrl_path = _registry_paths(canonical_root, app, runtime_dir)
    try:
        token = ctrl_path.read_text(encoding="utf-8").strip()
    except OSError:
        return {"stopped": False, "reason": "missing_control_token", "app": app}
    conn = http.client.HTTPConnection("127.0.0.1", running["port"], timeout=3.0)
    try:
        conn.request("POST", "/api/stop", body=b"{}", headers={
            "Content-Type": "application/json",
            "X-RL-Control-Token": token,
        })
        with conn.getresponse() as resp:
            ok = resp.status == 200
    except (OSError, ValueError, http.client.HTTPException):
        ok = False
    finally:
        conn.close()

    # Wait briefly for shutdown to complete
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if _probe_identity(int(running["port"]), timeout=0.3) is None:
            break
        time.sleep(0.1)
    return {"stopped": ok, "app": app, "instance_id": running["instance_id"], "port": running["port"]}


def ensure_local_ui_service(
    root: Path,
    *,
    app: str,
    lang: str | None = None,
    port: int = 0,
    idle_timeout_sec: float = _DEFAULT_IDLE_TIMEOUT_SEC,
    role: str = "human_approver",
    runtime_dir: Path | str | None = None,
    open_browser: bool = False,
    startup_timeout_sec: float = 8.0,
) -> dict[str, Any]:
    """B+C entrypoint: reuse an existing verified instance, or cold-start a detached loopback server."""
    if app not in VALID_APPS:
        raise ValidationError(f"Unsupported app scope: {app!r}")
    canonical_root = Path(root).resolve()
    if app == "review":
        db_path = canonical_root / ".research-lab" / "ledger.sqlite"
        if not db_path.exists():
            raise LedgerError(
                f"未找到已初始化的研究账本：{db_path}；请先在项目目录执行 `lab init`"
            )

    existing = find_running_service(canonical_root, app=app, runtime_dir=runtime_dir)
    if existing is not None:
        if open_browser:
            webbrowser.open(existing["url"])
        return {**existing, "reused": True}

    resolved_rdir = get_user_runtime_dir(runtime_dir)
    resolved_lang = _detect_lang(canonical_root, lang)

    py_exe = sys.executable
    if sys.platform.startswith("win"):
        pythonw = Path(py_exe).with_name("pythonw.exe")
        if pythonw.exists():
            py_exe = str(pythonw)

    cmd = [
        py_exe,
        "-m",
        "research_ledger.local_service",
        "--root",
        str(canonical_root),
        "--app",
        app,
        "--lang",
        resolved_lang,
        "--port",
        str(int(port)),
        "--idle-timeout",
        str(float(idle_timeout_sec)),
        "--role",
        role,
        "--runtime-dir",
        str(resolved_rdir),
    ]
    env = os.environ.copy()
    env["RESEARCH_LEDGER_RUNTIME_DIR"] = str(resolved_rdir)
    src_parent = str(Path(__file__).resolve().parent.parent)
    if env.get("PYTHONPATH"):
        if src_parent not in env["PYTHONPATH"].split(os.pathsep):
            env["PYTHONPATH"] = src_parent + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = src_parent

    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": env,
        "close_fds": True,
    }
    if sys.platform.startswith("win"):
        creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        ) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        popen_kwargs["creationflags"] = creation_flags
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)

    deadline = time.monotonic() + float(startup_timeout_sec)
    while time.monotonic() < deadline:
        found = find_running_service(canonical_root, app=app, runtime_dir=resolved_rdir)
        if found is not None:
            if open_browser:
                webbrowser.open(found["url"])
            return {**found, "reused": False}
        if proc.poll() is not None:
            raise LedgerError(
                f"本机 UI 服务启动失败（退出码 {proc.returncode}，app={app}，root={canonical_root}）"
            )
        time.sleep(0.12)

    reg, _ = _registry_paths(canonical_root, app, resolved_rdir)
    stage = "registration missing"
    try:
        record = json.loads(reg.read_text(encoding="utf-8"))
        if record.get("pid") != proc.pid:
            stage = "stale registration"
        elif _probe_identity(int(record["port"]), timeout=0.3) is None:
            stage = "identity probe failed"
        else:
            stage = "identity mismatch or late startup"
    except (OSError, AttributeError, ValueError, KeyError, TypeError, OverflowError):
        stage = "registration missing or unreadable"
    raise LedgerError(f"等待本机 UI 服务启动超时（{startup_timeout_sec}s，app={app}，{stage}）")


def create_no_terminal_launcher(
    root: Path,
    out_dir: Path,
    *,
    app: str,
    lang: str | None = None,
    idle_timeout_sec: float = _DEFAULT_IDLE_TIMEOUT_SEC,
    role: str = "human_approver",
) -> Path:
    """Create a click-to-launch no-terminal shortcut script (`.pyw` on Windows, `.command`/`.sh` on Unix).

    Cold-starts or reuses the verified loopback service and opens the URL without a terminal window.
    Contains NO secrets.
    """
    if app not in VALID_APPS:
        raise ValidationError(f"Unsupported app scope: {app!r}")
    canonical_root = Path(root).resolve()
    resolved_lang = _detect_lang(canonical_root, lang)
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (canonical_root.name or "project"))
    prefix = "FieldNotes" if app == "notes" else "ResearchReview"
    src_parent = str(Path(__file__).resolve().parent.parent)

    if sys.platform.startswith("win"):
        launcher = target_dir / f"{prefix}-{safe_name}.pyw"
        body = (
            "#!/usr/bin/env python3\n"
            "import sys\n"
            f"sys.path.insert(0, {src_parent!r})\n"
            "from pathlib import Path\n"
            "from research_ledger.local_service import ensure_local_ui_service\n"
            "ensure_local_ui_service(\n"
            f"    Path({str(canonical_root)!r}),\n"
            f"    app={app!r},\n"
            f"    lang={resolved_lang!r},\n"
            f"    idle_timeout_sec={float(idle_timeout_sec)!r},\n"
            f"    role={role!r},\n"
            "    open_browser=True,\n"
            ")\n"
        )
        launcher.write_text(body, encoding="utf-8")
        return launcher

    ext = ".command" if sys.platform == "darwin" else ".sh"
    launcher = target_dir / f"{prefix}-{safe_name}{ext}"
    body = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"export PYTHONPATH={json.dumps(src_parent)}:\"${{PYTHONPATH:-}}\"\n"
        f"exec {json.dumps(sys.executable)} -m research_ledger.local_service "
        f"--ensure --open --root {json.dumps(str(canonical_root))} "
        f"--app {json.dumps(app)} --lang {json.dumps(resolved_lang)} "
        f"--idle-timeout {float(idle_timeout_sec)} --role {json.dumps(role)}\n"
    )
    launcher.write_text(body, encoding="utf-8")
    try:
        os.chmod(launcher, stat.S_IRWXU)
    except OSError:
        pass
    return launcher


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research-ledger-local-ui")
    parser.add_argument("--root", default=".", help="Project root directory")
    parser.add_argument("--app", required=True, choices=list(VALID_APPS), help="Extension scope: notes or review")
    parser.add_argument("--lang", default=None, choices=["zh", "en"])
    parser.add_argument("--port", type=int, default=0, help="Loopback port (0 = auto free port)")
    parser.add_argument("--idle-timeout", type=float, default=_DEFAULT_IDLE_TIMEOUT_SEC)
    parser.add_argument("--role", default="human_approver")
    parser.add_argument("--runtime-dir", default=None)
    parser.add_argument("--ensure", action="store_true", help="Reuse or cold-start background service and print URL")
    parser.add_argument("--open", action="store_true", help="Open browser after ensuring service")
    parser.add_argument("--stop", action="store_true", help="Stop running instance for this project & app")
    parser.add_argument("--status", action="store_true", help="Check running instance status")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if args.status:
        found = find_running_service(root, app=args.app, runtime_dir=args.runtime_dir)
        print(json.dumps(found or {"running": False, "app": args.app}, ensure_ascii=False, indent=2))
        return 0
    if args.stop:
        res = stop_local_ui_service(root, app=args.app, runtime_dir=args.runtime_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.ensure:
        res = ensure_local_ui_service(
            root,
            app=args.app,
            lang=args.lang,
            port=args.port,
            idle_timeout_sec=args.idle_timeout,
            role=args.role,
            runtime_dir=args.runtime_dir,
            open_browser=args.open,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    svc = LocalUIService(
        root,
        app=args.app,
        lang=args.lang,
        port=args.port,
        idle_timeout_sec=args.idle_timeout,
        role=args.role,
        runtime_dir=args.runtime_dir,
    )
    svc.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
