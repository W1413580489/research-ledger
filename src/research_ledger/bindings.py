"""User-local multi-project ledger binding & session/window isolation layer.

Design invariants (anti-cross-project-mix-write):
1. Binding records stay private. An approved workspace may contain a UUID anchor.
2. There is no global current project. Session and panel overrides are isolated.
3. The panel defaults to a confirmed workspace. Session scope requires a reliable
   host identifier. Per-window memory is retained for compatibility and isolation.
4. When unbound or ambiguous in multi-project mode, callers MUST stop before
   any ledger/notes read or write.
5. Autonomous agents are NEVER allowed to self-bind or infer project ownership.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import stat
import subprocess
import sys
import threading
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import LedgerUnboundError, PermissionDeniedError, ValidationError
from .local_service import compute_project_id, get_user_runtime_dir

BINDINGS_SCHEMA_VERSION = 1
WORKSPACE_ANCHOR_FILENAME = ".research-ledger.json"
VALID_BINDING_SCOPES = ("window", "session", "workspace")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_user_path(path: str | Path) -> Path:
    """Clean user-pasted filesystem paths (including Windows 'Copy as path' quotes & file:// URIs)."""
    if isinstance(path, Path):
        raw = str(path)
    else:
        raw = str(path or "")
    cleaned = raw.strip()
    quote_pairs = (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"))
    while len(cleaned) >= 2:
        stripped = False
        for left, right in quote_pairs:
            if cleaned.startswith(left) and cleaned.endswith(right):
                cleaned = cleaned[len(left) : -len(right)].strip()
                stripped = True
                break
        if not stripped:
            break
    if not cleaned:
        raise ValidationError("请输入有效的文件夹路径")
    if cleaned.lower().startswith("file://"):
        converted = _file_uri_to_path(cleaned)
        if not converted:
            raise ValidationError("请输入有效的文件夹路径")
        return Path(converted)
    return Path(cleaned).expanduser().resolve()


def _canonical_path(path: str | Path) -> str:
    return str(normalize_user_path(path))


def pick_local_folder(
    *,
    title: str = "选择文件夹 / Select Folder",
    initial_dir: str | None = None,
) -> dict[str, Any]:
    """Open the OS native file-explorer folder picker in a clean helper subprocess (local stdio only).

    Communicates strictly via ASCII-escaped JSON over stdin/stdout so Windows non-UTF-8
    codepages (cp936/GBK) can never corrupt or break Chinese/Unicode folder paths.
    """
    init_path = ""
    if initial_dir:
        try:
            cand = normalize_user_path(initial_dir)
            if cand.is_dir():
                init_path = str(cand)
            elif cand.parent.is_dir():
                init_path = str(cand.parent)
        except Exception:
            init_path = ""
    if not init_path:
        home = Path.home()
        init_path = str(home) if home.is_dir() else ""

    helper_code = (
        "import json, sys, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "req = json.loads(sys.stdin.read() or '{}')\n"
        "title = str(req.get('title') or 'Select Folder')\n"
        "initdir = str(req.get('initialdir') or '')\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "try:\n"
        "    root.attributes('-topmost', True)\n"
        "except Exception:\n"
        "    pass\n"
        "root.update()\n"
        "opts = {'title': title, 'mustexist': False}\n"
        "if initdir:\n"
        "    opts['initialdir'] = initdir\n"
        "chosen = filedialog.askdirectory(**opts) or ''\n"
        "root.destroy()\n"
        "print(json.dumps({'path': chosen}, ensure_ascii=True))\n"
    )
    child_env = dict(os.environ)
    child_env["PYTHONUTF8"] = "1"
    run_kwargs: dict[str, Any] = {
        "input": json.dumps({"title": title, "initialdir": init_path}, ensure_ascii=True),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": child_env,
        "timeout": 180,
    }
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    try:
        proc = subprocess.run([sys.executable, "-c", helper_code], **run_kwargs)
    except subprocess.TimeoutExpired:
        return {"supported": True, "cancelled": True, "path": "", "error": "Folder selection timed out"}
    except Exception as exc:
        return {"supported": False, "cancelled": False, "path": "", "error": str(exc)}

    if proc.returncode != 0:
        err_txt = (proc.stderr or proc.stdout or "").strip()
        return {"supported": False, "cancelled": False, "path": "", "error": err_txt or "Native folder picker unavailable"}

    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if not lines:
        return {"supported": True, "cancelled": True, "path": ""}
    try:
        payload = json.loads(lines[-1])
    except Exception:
        return {"supported": False, "cancelled": False, "path": "", "error": "Invalid picker response"}
    raw_chosen = str(payload.get("path") or "").strip()
    if not raw_chosen:
        return {"supported": True, "cancelled": True, "path": ""}
    return {"supported": True, "cancelled": False, "path": str(normalize_user_path(raw_chosen))}


def _file_uri_to_path(uri: str) -> str | None:
    raw = str(uri or "").strip()
    if not raw:
        return None
    if raw.lower().startswith("file://"):
        parsed = urllib.parse.urlparse(raw)
        decoded = urllib.parse.unquote(parsed.path or "")
        if os.name == "nt" and decoded.startswith("/") and len(decoded) >= 3 and decoded[2] == ":":
            decoded = decoded[1:]
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            decoded = f"//{parsed.netloc}{decoded}"
        return _canonical_path(decoded)
    return _canonical_path(raw)


@dataclass(frozen=True)
class BindingContext:
    """Host-provided session/workspace/window identifiers extracted from official protocol channels."""

    host_session_id: str | None = None
    session_source: str | None = None
    host_workspace_root: str | None = None
    workspace_source: str | None = None
    window_id: str | None = None

    @property
    def can_bind_session(self) -> bool:
        return bool(self.host_session_id)

    @property
    def can_bind_workspace(self) -> bool:
        return bool(self.host_workspace_root)


def extract_binding_context(
    *,
    request_meta: dict[str, Any] | None = None,
    http_session_id: str | None = None,
    workspace_roots: list[str] | None = None,
    window_id: str | None = None,
) -> BindingContext:
    """Extract reliable host context from official MCP/HTTP metadata only.

    Never reads arbitrary agent-supplied arguments for session/workspace identity.
    """
    meta = request_meta if isinstance(request_meta, dict) else {}

    host_session_id: str | None = None
    session_source: str | None = None

    # 1. Official client-namespaced session/conversation IDs (optional; never assumed present)
    openai_session = meta.get("openai/session")
    ag_conv = meta.get("antigravity.google/conversation_id")
    if isinstance(openai_session, str) and openai_session.strip():
        host_session_id = f"openai:{openai_session.strip()}"
        session_source = "openai/session"
    elif isinstance(ag_conv, str) and ag_conv.strip():
        host_session_id = f"antigravity:{ag_conv.strip()}"
        session_source = "antigravity.google/conversation_id"
    elif isinstance(http_session_id, str) and http_session_id.strip():
        # 2. Standard MCP Streamable HTTP Mcp-Session-Id header
        host_session_id = f"http:{http_session_id.strip()}"
        session_source = "Mcp-Session-Id"
    else:
        # 3. Standard explicit host _meta session/conversation identifiers if provided by a client
        for key in ("sessionId", "conversationId", "threadId"):
            val = meta.get(key)
            if isinstance(val, str) and val.strip():
                host_session_id = f"meta:{key}:{val.strip()}"
                session_source = f"_meta.{key}"
                break

    host_workspace_root: str | None = None
    workspace_source: str | None = None
    if workspace_roots:
        for raw_root in workspace_roots:
            resolved = _file_uri_to_path(raw_root)
            if resolved:
                host_workspace_root = resolved
                workspace_source = "mcp.roots"
                break
    if host_workspace_root is None:
        for key in ("workspaceRoot", "workspaceUri", "cwd"):
            val = meta.get(key)
            if isinstance(val, str) and val.strip():
                resolved = _file_uri_to_path(val)
                if resolved:
                    host_workspace_root = resolved
                    workspace_source = f"_meta.{key}"
                    break

    clean_window_id: str | None = None
    if isinstance(window_id, str) and window_id.strip():
        w = window_id.strip()
        if len(w) <= 128:
            clean_window_id = w

    return BindingContext(
        host_session_id=host_session_id,
        session_source=session_source,
        host_workspace_root=host_workspace_root,
        workspace_source=workspace_source,
        window_id=clean_window_id,
    )


def inspect_ledger_dir(root: str | Path, *, allow_notes_only: bool = False) -> dict[str, Any]:
    """Read-only inspection of a candidate research ledger folder without writing to disk."""
    resolved = normalize_user_path(root)
    exists = resolved.is_dir()
    db_path = resolved / ".research-lab" / "ledger.sqlite"
    profile_path = resolved / ".research-lab" / "profile.json"
    notes_dir = resolved / "notes"
    initialized = exists and db_path.is_file()
    notes_only_ready = bool(allow_notes_only and exists and (initialized or notes_dir.is_dir() or True))

    project_name = resolved.name or str(resolved)
    project_uuid = ""
    lang = "zh"
    plans: list[dict[str, Any]] = []

    if profile_path.is_file():
        try:
            prof = json.loads(profile_path.read_text(encoding="utf-8"))
            if isinstance(prof.get("lang"), str) and prof["lang"].strip():
                lang = "en" if prof["lang"].strip().lower().startswith("en") else "zh"
        except Exception:
            pass

    identity_error = None
    if initialized:
        try:
            uri = f"file:{urllib.parse.quote(str(db_path))}?mode=ro"
            conn = sqlite3.connect(uri, uri=True)
            conn.row_factory = sqlite3.Row
            try:
                meta = {
                    str(r["key"]): str(r["value"])
                    for r in conn.execute("SELECT key, value FROM meta").fetchall()
                }
                if meta.get("project_name"):
                    project_name = meta["project_name"]
                if meta.get("project_uuid"):
                    project_uuid = meta["project_uuid"]
                if meta.get("language"):
                    lang = "en" if meta["language"].lower().startswith("en") else "zh"
                rows = conn.execute(
                    "SELECT plan_id, title, status FROM plans ORDER BY updated_at DESC, plan_id ASC"
                ).fetchall()
                plans = [
                    {
                        "plan_id": str(r["plan_id"]),
                        "title": str(r["title"]),
                        "status": str(r["status"]),
                    }
                    for r in rows
                ]
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as exc:
            # Do not present a path-derived ID as a different archive on a failed SQLite read.
            identity_error = getattr(exc, "sqlite_errorname", None) or type(exc).__name__

    ledger_id = "" if identity_error else (project_uuid or compute_project_id(resolved))
    return {
        "identity_error": identity_error,
        "ledger_id": ledger_id,
        "project_uuid": project_uuid,
        "root_path": str(resolved),
        "project_name": project_name,
        "lang": lang,
        "exists": exists,
        "initialized": initialized,
        "usable": not identity_error and (initialized or (allow_notes_only and exists and notes_only_ready)),
        "plans": plans,
    }


def _default_store_payload() -> dict[str, Any]:
    return {
        "version": BINDINGS_SCHEMA_VERSION,
        "known_ledgers": {},
        "session_bindings": {},
        "workspace_bindings": {},
    }


class UserBindingStore:
    """User-local binding registry stored strictly outside all research ledger directories."""

    def __init__(self, config_dir: Path | str | None = None) -> None:
        env_override = os.environ.get("RESEARCH_LEDGER_BINDINGS_DIR")
        base_override = config_dir if config_dir is not None else (Path(env_override) if env_override else None)
        self.config_dir = get_user_runtime_dir(base_override)
        self.bindings_path = self.config_dir / "bindings.json"
        self._lock = threading.RLock()
        # Ephemeral per-window bindings strictly in RAM (never persisted, never shared across windows)
        self._window_bindings: dict[str, dict[str, Any]] = {}

    def _load_unlocked(self) -> dict[str, Any]:
        if not self.bindings_path.is_file():
            return _default_store_payload()
        try:
            raw = json.loads(self.bindings_path.read_text(encoding="utf-8"))
        except Exception:
            return _default_store_payload()
        if not isinstance(raw, dict):
            return _default_store_payload()
        out = _default_store_payload()
        for key in ("known_ledgers", "session_bindings", "workspace_bindings"):
            if isinstance(raw.get(key), dict):
                out[key] = dict(raw[key])
        return out

    def _save_unlocked(self, data: dict[str, Any]) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.bindings_path.with_suffix(f".{secrets.token_hex(4)}.tmp")
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        tmp.write_text(text, encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
        os.replace(tmp, self.bindings_path)

    def register_ledger(
        self,
        root_path: str | Path,
        *,
        allow_notes_only: bool = False,
    ) -> dict[str, Any]:
        """Register an existing ledger folder in the user's local known_ledgers catalog."""
        info = inspect_ledger_dir(root_path, allow_notes_only=allow_notes_only)
        _require_readable_identity(info)
        if not info["exists"]:
            raise ValidationError(f"账本目录不存在：{info['root_path']}")
        if not info["initialized"] and not allow_notes_only:
            raise ValidationError(
                f"所选文件夹尚未初始化为本工具的台账档案（缺少 .research-lab/ledger.sqlite）：{info['root_path']}。"
                "若该目录是手工整理的旧文档，请保留原目录勿直接覆盖，可新建一个空文件夹来注册新研究档案。"
            )
        now = _utc_now()
        with self._lock:
            data = self._load_unlocked()
            prev = data["known_ledgers"].get(info["root_path"]) or {}
            entry = {
                "ledger_id": info["ledger_id"],
                "root_path": info["root_path"],
                "project_name": info["project_name"],
                "lang": info["lang"],
                "registered_at": prev.get("registered_at") or now,
                "last_used_at": now,
            }
            data["known_ledgers"][info["root_path"]] = entry
            self._save_unlocked(data)
        return {**entry, "initialized": info["initialized"], "exists": True, "plans": info["plans"]}

    def remove_known_ledger(self, root_path: str | Path) -> bool:
        """Remove a folder from known_ledgers (never deletes any files on disk)."""
        canonical = _canonical_path(root_path)
        with self._lock:
            data = self._load_unlocked()
            existed = data["known_ledgers"].pop(canonical, None) is not None
            if existed:
                self._save_unlocked(data)
            return existed

    def create_and_bind(
        self, ctx: BindingContext, root: str | Path, *, scope: str,
        workspace_root: str | Path | None = None, inherit_new_sessions: bool = True,
        write_anchor: bool = True, **archive: Any,
    ) -> dict[str, Any]:
        """Check scope and ownership before creating any archive files."""
        if scope not in VALID_BINDING_SCOPES:
            raise ValidationError("不支持的绑定范围")
        if scope == "session" and not ctx.host_session_id:
            raise ValidationError("当前客户端未提供可靠的会话标识，无法仅绑定当前会话")
        if scope == "window" and not ctx.window_id:
            raise ValidationError("缺少面板标识")
        if scope == "workspace":
            path = workspace_root or ctx.host_workspace_root
            if not path:
                raise ValidationError("请明确指定工作区目录")
            ws = normalize_user_path(path)
            if not ws.is_dir():
                raise ValidationError(f"工作区目录不存在：{ws}")
            for directory in _walk_dirs_within_git(ws):
                anchor = directory / WORKSPACE_ANCHOR_FILENAME
                if (anchor.exists() or anchor.is_symlink()
                        or (directory / ".research-lab" / "ledger.sqlite").exists()
                        or self.get_workspace_binding(directory)):
                    raise ValidationError(f"工作区已有档案或关联，请先核对已有绑定：{directory}")
            workspace_root = ws
        created = self.create_ledger(root, **archive)
        try:
            return self.bind(
                ctx, created["root_path"], scope=scope, workspace_root=workspace_root,
                inherit_new_sessions=scope == "workspace" and inherit_new_sessions,
                write_anchor=scope == "workspace" and write_anchor,
            )
        except (OSError, ValidationError) as exc:
            raise ValidationError(f"档案已创建于 {root}，绑定失败，请从已有档案接续：{exc}") from exc

    def create_ledger(
        self,
        root_path: str | Path,
        *,
        project_name: str,
        objective_summary: str = "",
        plan_summary: str = "",
        lang: str = "zh",
        profile_name: str = "academic-research",
    ) -> dict[str, Any]:
        """Initialize a brand-new research ledger folder and register it locally.

        Only `root_path` and `project_name` are required during initial archive registration;
        `objective_summary` and `plan_summary` may be deferred and filled in after registration.
        """
        from .project import init_project

        resolved = normalize_user_path(root_path)
        if (resolved / ".research-lab" / "ledger.sqlite").is_file():
            raise ValidationError(f"目标目录已存在研究账本，请切换到「绑定已有研究档案文件夹」直接打开：{resolved}")
        if resolved.exists() and not resolved.is_dir():
            raise ValidationError(f"目标路径不是文件夹：{resolved}")
        if resolved.is_dir():
            existing_entries = [p.name for p in resolved.iterdir()]
            if existing_entries:
                sample = "、".join(sorted(existing_entries)[:4])
                raise ValidationError(
                    f"为保护已有文件不被覆盖，禁止在非空目录直接新建研究档案（目录 {resolved} 已包含 {len(existing_entries)} 个文件/子目录，如 {sample}）。"
                    "请选择一个空文件夹，或在路径末尾补充新子目录名。"
                )
        pname = str(project_name or "").strip()
        if not pname:
            raise ValidationError("新建研究档案必须提供研究档案项目名称（project_name）")
        ui_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
        obj = str(objective_summary or "").strip() or (
            "Pending (archive registered; fill in core research objective next)"
            if ui_lang == "en"
            else "待补充（已完成研究档案注册，后续填入核心研究目标）"
        )
        pln = str(plan_summary or "").strip() or (
            "Pending (archive registered; fill in initial research plan summary next)"
            if ui_lang == "en"
            else "待补充（已完成研究档案注册，后续填入初始研究计划摘要）"
        )
        if profile_name == "personal-dev":
            if not str(objective_summary or "").strip():
                obj = "Project objective pending" if ui_lang == "en" else "待补充项目目标与技术架构"
            if not str(plan_summary or "").strip():
                pln = "Development plan pending" if ui_lang == "en" else "待补充开发计划与范围"
        init_project(
            resolved,
            project_name=pname,
            objective_summary=obj,
            plan_summary=pln,
            profile_name=profile_name,
            authority_mode="git_main_authority",
            lang=ui_lang,
        )
        return self.register_ledger(resolved)

    def list_known_ledgers(
        self,
        *,
        workspace_root: str | None = None,
        allow_notes_only: bool = False,
    ) -> list[dict[str, Any]]:
        """List registered ledgers with live read-only status & optional workspace match hints."""
        with self._lock:
            data = self._load_unlocked()
            stored = list(data["known_ledgers"].values())

        canon_ws = _canonical_path(workspace_root) if workspace_root else None
        results: list[dict[str, Any]] = []
        seen_paths: set[str] = set()

        def _is_ws_match(path_str: str) -> bool:
            if not canon_ws:
                return False
            try:
                p = Path(path_str).resolve()
                w = Path(canon_ws).resolve()
                return p == w or w in p.parents or p in w.parents
            except Exception:
                return False

        for item in stored:
            rp = str(item.get("root_path") or "")
            if not rp:
                continue
            seen_paths.add(rp)
            info = inspect_ledger_dir(rp, allow_notes_only=allow_notes_only)
            results.append(
                {
                    "ledger_id": info["ledger_id"],
                    "root_path": info["root_path"],
                    "project_name": info["project_name"] if info["exists"] else (item.get("project_name") or rp),
                    "lang": info["lang"],
                    "exists": info["exists"],
                    "initialized": info["initialized"],
                    "usable": info["usable"],
                    "plans": info["plans"],
                    "last_used_at": item.get("last_used_at") or "",
                    "workspace_match": _is_ws_match(info["root_path"]),
                    "registered": True,
                }
            )

        # If the host workspace itself is an initialized ledger not yet registered, surface as a read-only suggestion!
        if canon_ws and canon_ws not in seen_paths:
            ws_info = inspect_ledger_dir(canon_ws, allow_notes_only=False)
            if ws_info["initialized"] and ws_info["usable"]:
                results.insert(
                    0,
                    {
                        "ledger_id": ws_info["ledger_id"],
                        "root_path": ws_info["root_path"],
                        "project_name": ws_info["project_name"],
                        "lang": ws_info["lang"],
                        "exists": True,
                        "initialized": True,
                        "usable": True,
                        "plans": ws_info["plans"],
                        "last_used_at": "",
                        "workspace_match": True,
                        "registered": False,
                    },
                )

        # Sort: workspace matches first, then most recently used, then name
        results.sort(key=lambda x: (not x["workspace_match"], x["last_used_at"] == "", x["project_name"].lower()))
        return results

    def bind(
        self,
        ctx: BindingContext,
        ledger_root: str | Path,
        *,
        scope: str = "window",
        task_plan_id: str | None = None,
        inherit_new_sessions: bool = False,
        allow_notes_only: bool = False,
        workspace_root: str | Path | None = None,
        write_anchor: bool = False,
    ) -> dict[str, Any]:
        """Explicitly bind a ledger folder to the requested isolation scope (window / session / workspace)."""
        if scope not in VALID_BINDING_SCOPES:
            raise ValidationError(f"不支持的绑定范围：{scope!r}（仅支持 window / session / workspace）")

        effective_ws: str | None = ctx.host_workspace_root
        if workspace_root is not None and str(workspace_root).strip():
            ws_path = normalize_user_path(workspace_root)
            if not ws_path.is_dir():
                raise ValidationError(f"指定的工作区目录不存在：{ws_path}")
            effective_ws = str(ws_path)

        if scope == "window" and not ctx.window_id:
            raise ValidationError("缺少面板标识（window_id）")
        if scope == "session" and not ctx.host_session_id:
            raise ValidationError("当前客户端未提供可靠的会话标识，无法保存会话级绑定；请明确选择工作区或在有会话标识的对话中重试")
        if scope == "workspace" and not effective_ws:
            raise ValidationError("使用「工作区持久化」范围时请先选择或填写工作区目录")

        reg = self.register_ledger(ledger_root, allow_notes_only=allow_notes_only)
        clean_task: str | None = None
        if task_plan_id is not None and str(task_plan_id).strip():
            tid = str(task_plan_id).strip()
            known_plan_ids = {p["plan_id"] for p in reg.get("plans", [])}
            if known_plan_ids and tid not in known_plan_ids:
                raise ValidationError(f"该账本中不存在指定研究任务方案：{tid}")
            clean_task = tid

        now = _utc_now()
        record: dict[str, Any] = {
            "ledger_root": reg["root_path"],
            "ledger_id": reg["ledger_id"],
            "project_name": reg["project_name"],
            "lang": reg["lang"],
            "task_plan_id": clean_task,
            "scope": scope,
            "bound_at": now,
        }

        with self._lock:
            if scope == "window":
                assert ctx.window_id is not None
                record["window_id"] = ctx.window_id
                self._window_bindings[ctx.window_id] = record
            elif scope == "session":
                assert ctx.host_session_id is not None
                record["session_source"] = ctx.session_source or ""
                data = self._load_unlocked()
                data["session_bindings"][ctx.host_session_id] = record
                self._save_unlocked(data)
                # Also update the active window if present so this window reflects the new session binding
                if ctx.window_id and ctx.window_id in self._window_bindings:
                    self._window_bindings.pop(ctx.window_id, None)
            elif scope == "workspace":
                assert effective_ws is not None
                record["workspace_root"] = effective_ws
                record["inherit_new_sessions"] = bool(inherit_new_sessions)
                if write_anchor:
                    anchor_file = write_workspace_anchor(
                        effective_ws,
                        project_uuid=reg["ledger_id"],
                        project_name=reg["project_name"],
                    )
                    record["anchor_file"] = str(anchor_file)
                data = self._load_unlocked()
                data["workspace_bindings"][effective_ws] = record
                # An earlier session override must not shadow an explicit workspace choice.
                if ctx.host_session_id and inherit_new_sessions and ctx.host_workspace_root == effective_ws:
                    data["session_bindings"].pop(ctx.host_session_id, None)
                elif ctx.host_session_id and inherit_new_sessions and not ctx.host_workspace_root:
                    data["session_bindings"][ctx.host_session_id] = {
                        **record,
                        "scope": "session",
                        "session_source": ctx.session_source or "",
                    }
                self._save_unlocked(data)
                if inherit_new_sessions and ctx.host_workspace_root == effective_ws:
                    if ctx.window_id and ctx.window_id in self._window_bindings:
                        self._window_bindings.pop(ctx.window_id, None)
                elif ctx.window_id:
                    # Keep the current window active on the chosen ledger immediately
                    self._window_bindings[ctx.window_id] = {**record, "scope": "window", "window_id": ctx.window_id}

        return dict(record)

    def find_known_ledger_by_uuid(
        self,
        project_uuid: str,
        *,
        allow_notes_only: bool = False,
    ) -> dict[str, Any] | None:
        """Resolve a `project_uuid` / `ledger_id` against user-registered `known_ledgers`."""
        target = str(project_uuid or "").strip()
        if not target:
            return None
        with self._lock:
            data = self._load_unlocked()
            items = list(data["known_ledgers"].values())
        for item in items:
            rp = str(item.get("root_path") or "")
            if not rp:
                continue
            info = inspect_ledger_dir(rp, allow_notes_only=allow_notes_only)
            if not info["usable"]:
                continue
            if target in (info.get("project_uuid"), info.get("ledger_id")):
                return info
        return None

    def resume_from_workspace(
        self,
        ctx: BindingContext,
        workspace_path: str | Path,
        *,
        allow_notes_only: bool = False,
    ) -> dict[str, Any]:
        """Resume an already user-approved research archive for `workspace_path` into the current session/window.

        Security invariants:
        - NEVER creates a new ledger or modifies any archive file.
        - NEVER overrides an already-bound DIFFERENT archive in the current window/session.
        - ONLY resumes archives anchored by:
            1. `.research-ledger.json` (whose `project_uuid` resolves in user's `known_ledgers`), OR
            2. same-directory initialized `.research-lab/ledger.sqlite` within Git root, OR
            3. user-approved `workspace_bindings` entry in `bindings.json`.
        """
        ws = normalize_user_path(workspace_path)
        if not ws.exists():
            return {
                "resumed": False,
                "bound": False,
                "reason": "workspace_not_found",
                "message": f"工作区路径不存在：{ws}",
            }

        walk_dirs = _walk_dirs_within_git(ws)
        matched_info: dict[str, Any] | None = None
        anchor_type = ""
        matched_ws = ""

        # Priority 1: Explicit `.research-ledger.json` workspace anchor -> resolve by project_uuid in known_ledgers
        for d in walk_dirs:
            anchor = read_workspace_anchor(d)
            if anchor is not None:
                found = self.find_known_ledger_by_uuid(anchor["project_uuid"], allow_notes_only=allow_notes_only)
                if found is not None:
                    matched_info = found
                    anchor_type = "workspace_anchor_file"
                    matched_ws = str(d)
                    break
                # Anchor exists, but this machine hasn't registered that project_uuid yet
                return {
                    "resumed": False,
                    "bound": False,
                    "reason": "anchor_unregistered_locally",
                    "project_uuid": anchor["project_uuid"],
                    "project_name": anchor["project_name"],
                    "workspace_root": str(d),
                    "message": (
                        f"工作区 {d} 已锚定研究档案「{anchor['project_name'] or anchor['project_uuid']}」"
                        f"（档案号：{anchor['project_uuid']}），但本机尚未登记该档案目录；请由用户在面板中绑定对应文件夹。"
                    ),
                }

        # Priority 2: Same-directory initialized archive (.research-lab/ledger.sqlite)
        if matched_info is None:
            for d in walk_dirs:
                info = inspect_ledger_dir(d, allow_notes_only=False)
                _require_readable_identity(info)
                if info["initialized"]:
                    matched_info = info
                    anchor_type = "same_directory_ledger"
                    matched_ws = str(d)
                    break

        # Priority 3: User-approved workspace_bindings in bindings.json
        if matched_info is None:
            for d in walk_dirs:
                wb = self.get_workspace_binding(d)
                if wb is not None:
                    info = inspect_ledger_dir(wb["ledger_root"], allow_notes_only=allow_notes_only)
                    if info["usable"] and info["ledger_id"] == wb.get("ledger_id"):
                        matched_info = info
                        anchor_type = "workspace_binding"
                        matched_ws = str(d)
                        break

        if matched_info is None:
            return {
                "resumed": False,
                "bound": False,
                "reason": "no_approved_anchor",
                "workspace_root": str(ws),
                "message": (
                    f"工作区 {ws} 尚未建立已确认的研究档案锚点（无 .research-ledger.json、无同目录账本、无工作区绑定）。"
                    "请用户选择已有档案，或在明确要求建档后按引导创建。"
                ),
            }

        # Anti-hijack guard: never silently switch an already-bound session/window to a DIFFERENT archive
        existing, _warn = self.resolve(ctx, allow_notes_only=allow_notes_only)
        if existing is not None and existing.get("ledger_id") != matched_info["ledger_id"]:
            raise PermissionDeniedError(
                f"403 Forbidden：当前会话/窗口已绑定研究档案「{existing.get('project_name')}」（{existing.get('ledger_id')}），"
                f"禁止通过 binding_resume 静默切换到另一档案「{matched_info['project_name']}」（{matched_info['ledger_id']}）；"
                "如需切换请由用户在面板中手动操作"
            )

        # Register read-only metadata in known_ledgers if same-directory ledger wasn't listed yet
        reg = self.register_ledger(matched_info["root_path"], allow_notes_only=allow_notes_only)
        now = _utc_now()
        record: dict[str, Any] = {
            "ledger_root": reg["root_path"],
            "ledger_id": reg["ledger_id"],
            "project_name": reg["project_name"],
            "lang": reg["lang"],
            "task_plan_id": None,
            "workspace_root": matched_ws,
            "anchor_type": anchor_type,
            "bound_at": now,
        }

        bound_scope = "none"
        with self._lock:
            if ctx.host_session_id:
                bound_scope = "session"
                data = self._load_unlocked()
                data["session_bindings"][ctx.host_session_id] = {
                    **record,
                    "scope": "session",
                    "session_source": ctx.session_source or "",
                }
                self._save_unlocked(data)
            if ctx.window_id:
                if bound_scope == "none":
                    bound_scope = "window"
                self._window_bindings[ctx.window_id] = {
                    **record,
                    "scope": "window",
                    "window_id": ctx.window_id,
                }

        if bound_scope == "none" and existing and existing.get("scope") == "workspace":
            bound_scope = "workspace"
        if bound_scope == "none":
            return {
                "resumed": False,
                "bound": False,
                "reason": "no_session_or_window_context",
                "message": "当前请求既无会话标识也无窗口标识，无法挂载接续绑定；请在客户端会话或面板中重试。",
            }

        return {
            "resumed": True,
            "bound": True,
            "scope": bound_scope,
            "anchor_type": anchor_type,
            "workspace_root": matched_ws,
            "binding": {**record, "scope": bound_scope, "plans": matched_info.get("plans", [])},
        }

    def unbind(self, ctx: BindingContext, *, scope: str = "auto") -> dict[str, Any]:
        """Clear binding strictly for the specified scope of this context (never affects other sessions/windows)."""
        removed: list[str] = []
        with self._lock:
            data = self._load_unlocked()
            dirty = False

            if scope in ("window", "auto") and ctx.window_id:
                popped_win = self._window_bindings.pop(ctx.window_id, None)
                if popped_win is not None:
                    removed.append("window")
                    if scope == "auto":
                        # If the same conversation session is also bound to the SAME ledger (e.g. from workspace bind or binding_resume),
                        # clear it in the same click so one click on "解除绑定" cleanly unbinds without needing a second click.
                        if ctx.host_session_id:
                            sess_rec = data["session_bindings"].get(ctx.host_session_id)
                            if sess_rec is not None and sess_rec.get("ledger_id") == popped_win.get("ledger_id"):
                                data["session_bindings"].pop(ctx.host_session_id, None)
                                removed.append("session")
                                self._save_unlocked(data)
                        return {"unbound": True, "cleared_scopes": removed}

            if scope in ("session", "auto") and ctx.host_session_id:
                if data["session_bindings"].pop(ctx.host_session_id, None) is not None:
                    removed.append("session")
                    dirty = True
                    if scope == "auto":
                        self._save_unlocked(data)
                        return {"unbound": True, "cleared_scopes": removed}

            if scope in ("workspace", "auto") and ctx.host_workspace_root:
                if data["workspace_bindings"].pop(ctx.host_workspace_root, None) is not None:
                    removed.append("workspace")
                    dirty = True

            if dirty:
                self._save_unlocked(data)

        return {"unbound": bool(removed), "cleared_scopes": removed}

    def resolve(
        self,
        ctx: BindingContext,
        *,
        allow_notes_only: bool = False,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Resolve the active binding for `ctx` without any global fallback.

        Priority:
          1. Ephemeral window binding (`_window_bindings[window_id]`)
          2. Persisted host session binding (`session_bindings[host_session_id]`)
          3. Persisted workspace binding ONLY when `inherit_new_sessions` is True

        Returns `(binding_dict_or_None, stale_warning_or_None)`.
        """
        candidate: dict[str, Any] | None = None
        with self._lock:
            if ctx.window_id and ctx.window_id in self._window_bindings:
                candidate = dict(self._window_bindings[ctx.window_id])
            else:
                data = self._load_unlocked()
                if ctx.host_session_id and ctx.host_session_id in data["session_bindings"]:
                    candidate = dict(data["session_bindings"][ctx.host_session_id])
                elif ctx.host_workspace_root and ctx.host_workspace_root in data["workspace_bindings"]:
                    wb = data["workspace_bindings"][ctx.host_workspace_root]
                    if wb.get("inherit_new_sessions"):
                        candidate = dict(wb)

        if candidate is None:
            return None, None

        info = inspect_ledger_dir(candidate["ledger_root"], allow_notes_only=allow_notes_only)
        if not info["usable"]:
            return None, f"此前绑定的账本目录不可用或尚未初始化：{candidate['ledger_root']}"

        if candidate.get("ledger_id") and candidate["ledger_id"] != info["ledger_id"]:
            return None, "已绑定目录的档案标识发生变化，请重新核对"
        # Refresh live project_name / lang / plans read-only
        candidate["project_name"] = info["project_name"]
        candidate["lang"] = info["lang"]
        candidate["ledger_id"] = info["ledger_id"]
        candidate["plans"] = info["plans"]
        return candidate, None

    def get_workspace_binding(self, workspace_root: str | Path) -> dict[str, Any] | None:
        canon = _canonical_path(workspace_root)
        with self._lock:
            data = self._load_unlocked()
            wb = data["workspace_bindings"].get(canon)
            return dict(wb) if wb else None

    def list_all_bindings(self) -> dict[str, Any]:
        """Inspect persisted bindings (for CLI `lab bind status`)."""
        with self._lock:
            return self._load_unlocked()


def write_workspace_anchor(
    workspace_root: str | Path,
    *,
    project_uuid: str,
    project_name: str,
) -> Path:
    """Write a minimal `.research-ledger.json` anchor into a workspace root (zero host-specific paths)."""
    ws = normalize_user_path(workspace_root)
    if not ws.is_dir():
        raise ValidationError(f"工作区目录不存在：{ws}")
    anchor_path = ws / WORKSPACE_ANCHOR_FILENAME
    payload = {
        "schema_version": 1,
        "project_uuid": str(project_uuid).strip(),
        "project_name": str(project_name).strip(),
        "anchored_at": _utc_now(),
    }
    tmp = anchor_path.with_suffix(f".{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, anchor_path)
    return anchor_path


def read_workspace_anchor(directory: str | Path) -> dict[str, Any] | None:
    """Read `.research-ledger.json` in `directory` if present and valid."""
    d = normalize_user_path(directory)
    anchor_path = d / WORKSPACE_ANCHOR_FILENAME
    if not anchor_path.is_file():
        return None
    try:
        raw = json.loads(anchor_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("project_uuid") or "").strip()
    if not pid:
        return None
    return {
        "anchor_path": str(anchor_path),
        "workspace_root": str(d),
        "project_uuid": pid,
        "project_name": str(raw.get("project_name") or "").strip(),
        "anchored_at": str(raw.get("anchored_at") or ""),
    }


def _walk_dirs_within_git(start: Path) -> list[Path]:
    """Walk upward from `start` strictly stopping at the enclosing Git root (or `start` alone if outside Git)."""
    resolved = start.resolve()
    if resolved.is_file():
        resolved = resolved.parent
    git_root = _find_git_boundary(resolved)
    walk_dirs: list[Path] = [resolved]
    if git_root is not None and git_root != resolved:
        for parent in resolved.parents:
            walk_dirs.append(parent)
            if parent == git_root:
                break
    return walk_dirs


def _find_git_boundary(start: Path) -> Path | None:
    """Return the enclosing Git repository root if `start` is inside a Git repo, else None."""
    cur = start.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _require_readable_identity(info: dict[str, Any]) -> None:
    if info.get("identity_error"):
        raise PermissionDeniedError(
            f"无法读取研究档案身份证（{info['identity_error']}）。请检查当前环境对档案目录和 SQLite 文件的访问权限，"
            "确认档案可读后重新核对 UUID。已暂停访问，未切换项目。"
        )


def _verify_expected_project(info: dict[str, Any], expect_project: str | None) -> None:
    _require_readable_identity(info)
    if not expect_project or not str(expect_project).strip():
        return
    expected = str(expect_project).strip()
    actual_name = str(info.get("project_name") or "")
    actual_id = str(info.get("ledger_id") or "")
    actual_uuid = str(info.get("project_uuid") or "")
    if expected not in (actual_name, actual_id, actual_uuid):
        raise PermissionDeniedError(
            f"研究档案身份核对不通过：期望「{expected}」，但当前目录实际归属「{actual_name}」（身份证：{actual_id}，路径：{info.get('root_path')}）；已拦截读写以防跨项目混写"
        )


def resolve_cli_workspace_ledger(
    start_dir: str | Path,
    *,
    explicit_root: bool = False,
    bindings_dir: str | Path | None = None,
    expect_project: str | None = None,
    allow_existing_notes: bool = False,
    allow_standalone_notes: bool = False,
) -> dict[str, Any]:
    """Deterministic project-identity anchor resolver for Skill + `lab` CLI commands.

    Order:
      1. If `explicit_root` is True: verify `start_dir` itself is initialized (or existing notes / explicit standalone).
      2. Walk upward from `start_dir` stopping at the Git root (or `start_dir` alone if outside Git):
         hit if `.research-lab/ledger.sqlite` exists (same-directory archive mode).
      3. Check user-local `bindings.json` `workspace_bindings` for `start_dir` and its parents up to the Git root
         (separated archive directory mode, zero files written into code repo).
      4. Otherwise raise `LedgerUnboundError` — NEVER silently write to an uninitialized/unbound directory!
    """
    resolved = normalize_user_path(start_dir)
    store = UserBindingStore(config_dir=bindings_dir)

    if explicit_root:
        info = inspect_ledger_dir(resolved, allow_notes_only=allow_standalone_notes)
        has_notes_dir = resolved.is_dir() and (resolved / "notes").is_dir()
        if info["initialized"]:
            _verify_expected_project(info, expect_project)
            return {**info, "anchor": "explicit_root"}
        if allow_existing_notes and has_notes_dir:
            _verify_expected_project(info, expect_project)
            return {**info, "anchor": "explicit_notes_dir"}
        if allow_standalone_notes:
            if not resolved.exists():
                resolved.mkdir(parents=True, exist_ok=True)
            return {**inspect_ledger_dir(resolved, allow_notes_only=True), "anchor": "explicit_standalone"}
        raise LedgerUnboundError(
            f"目录尚未初始化为研究档案（缺少 .research-lab/ledger.sqlite）：{resolved}。"
            "请先由用户确认存放位置与项目名称并执行 `lab --root <目录> init --name <项目名> ...`，"
            "或通过 `lab bind workspace <工作区> --ledger <研究档案目录>` 建立绑定。"
        )

    # Walk upward strictly within the Git repo boundary (or just `resolved` if outside Git)
    walk_dirs = _walk_dirs_within_git(resolved)

    # Anchor 1: Explicit `.research-ledger.json` workspace anchor -> resolve by project_uuid in known_ledgers
    for d in walk_dirs:
        anchor = read_workspace_anchor(d)
        if anchor is not None:
            found = store.find_known_ledger_by_uuid(anchor["project_uuid"], allow_notes_only=allow_existing_notes)
            if found is not None:
                _verify_expected_project(found, expect_project)
                return {**found, "anchor": "workspace_anchor_file", "workspace_root": str(d)}

    # Anchor 2: Same-directory initialized archive (.research-lab/ledger.sqlite)
    for d in walk_dirs:
        info = inspect_ledger_dir(d)
        if info["initialized"]:
            _verify_expected_project(info, expect_project)
            return {**info, "anchor": "ancestor_ledger"}

    # Anchor 3: Explicit user-local workspace binding in bindings.json
    for d in walk_dirs:
        wb = store.get_workspace_binding(d)
        if wb is not None:
            info = inspect_ledger_dir(wb["ledger_root"])
            if not info["initialized"]:
                raise LedgerUnboundError(
                    f"工作区 {d} 此前绑定的研究档案已不存在或未初始化：{wb['ledger_root']}，请重新绑定。"
                )
            _verify_expected_project(info, expect_project)
            return {**info, "anchor": "workspace_binding", "workspace_root": str(d)}

    # Anchor 3 (notes-only fallback only if notes/ already exists directly in resolved or --standalone explicitly set)
    if allow_existing_notes and (resolved / "notes").is_dir():
        info = inspect_ledger_dir(resolved, allow_notes_only=True)
        _verify_expected_project(info, expect_project)
        return {**info, "anchor": "existing_notes_dir"}
    if allow_standalone_notes:
        return {**inspect_ledger_dir(resolved, allow_notes_only=True), "anchor": "standalone_notes"}

    raise LedgerUnboundError(
        f"当前目录 {resolved} 不属于任何已初始化或已绑定的研究档案，已拒绝静默读写以防跨项目混写。"
        "请先由用户指定档案目录并填写项目名称（`lab --root <目录> init ...`），"
        "或用 `lab bind workspace <工作区> --ledger <档案目录>` 将当前工作区关联到已有档案。"
    )
