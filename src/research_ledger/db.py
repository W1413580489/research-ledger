"""SQLite single-transaction ledger engine (V2.1 Implementation Contract)."""

from __future__ import annotations

import hmac
import json
import re
import secrets
import sqlite3
import subprocess
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from .auth import (
    TRUSTED_APPROVAL_SOURCES,
    get_or_create_approval_secret,
    load_approval_secret,
    sign_approval_receipt,
    verify_approval_receipt_signature,
)
from .engineering import validate_summary
from .errors import (
    AuthorityModeError,
    EvidenceSecurityError,
    LedgerError,
    PermissionDeniedError,
    PrerequisiteError,
    ProposalStaleError,
    ValidationError,
)
from .hashing import canonical_json, canonical_sha256, compute_dict_diff, proposal_content_sha256
from .profiles import Profile, load_profile
from .vocab import DEFAULT_VOCAB, Vocabulary

GATED_EVENT_TYPES = frozenset(DEFAULT_VOCAB.allowed_values("gated_event_type"))

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    ledger_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    idempotency_key TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    parent_event_ids_json TEXT NOT NULL,
    approval_receipt_id TEXT
);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id TEXT PRIMARY KEY,
    topic_key TEXT NOT NULL,
    event_type TEXT NOT NULL,
    title TEXT NOT NULL,
    proposal_revision INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    grant_scope TEXT NOT NULL,
    base_ledger_seq INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    previous_payload_json TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_proposals_topic_status
    ON proposals(topic_key, status);

CREATE TABLE IF NOT EXISTS dismissed_fingerprints (
    fingerprint TEXT PRIMARY KEY,
    topic_key TEXT NOT NULL,
    dismissed_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_receipts (
    receipt_id TEXT PRIMARY KEY,
    proposal_id TEXT,
    proposal_revision INTEGER,
    content_sha256 TEXT NOT NULL,
    grant_scope TEXT NOT NULL,
    approver_id TEXT NOT NULL,
    approved_at TEXT NOT NULL,
    verification_source TEXT NOT NULL,
    signature TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_receipts_hash_scope
    ON approval_receipts(content_sha256, grant_scope);

CREATE TABLE IF NOT EXISTS plans (
    plan_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    is_exploratory INTEGER NOT NULL DEFAULT 0,
    dataset_ref TEXT,
    protocol_ref TEXT,
    thresholds_json TEXT NOT NULL,
    derived_from TEXT,
    notes TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    config_version TEXT NOT NULL,
    dataset_ref TEXT,
    protocol_ref TEXT,
    manifest_sha256 TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    pool_id TEXT NOT NULL,
    comparison_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    evidence_version TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    value_text TEXT NOT NULL,
    numeric_value REAL,
    status TEXT NOT NULL,
    boundary_note TEXT NOT NULL,
    derived_from_json TEXT NOT NULL,
    superseded_by TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(pool_id, comparison_id, metric_name, evidence_version, batch_id)
);

CREATE TABLE IF NOT EXISTS failures (
    failure_id TEXT PRIMARY KEY,
    batch_id TEXT,
    claim_id TEXT,
    failure_kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    attribution_status TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    title TEXT NOT NULL,
    event_type TEXT NOT NULL,
    status TEXT NOT NULL,
    supersedes_id TEXT,
    grant_scope TEXT NOT NULL,
    receipt_id TEXT,
    summary TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id TEXT PRIMARY KEY,
    scope_key TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    status TEXT NOT NULL,
    existing_json TEXT NOT NULL,
    incoming_json TEXT NOT NULL,
    resolution_decision_id TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY,
    uri TEXT NOT NULL UNIQUE,
    logical_key TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    supersedes_evidence_id TEXT,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    visibility TEXT NOT NULL,
    availability TEXT NOT NULL,
    source_host TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    rel_path TEXT,
    store_rel_path TEXT,
    registered_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS history_entries (
    entry_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class ResearchLedger:
    """Single-transaction SQLite ledger supporting Git main authority & MCP server authority."""

    def __init__(
        self,
        root: Path,
        *,
        profile: Profile | None = None,
        vocab: Vocabulary = DEFAULT_VOCAB,
    ) -> None:
        self.root = Path(root).resolve()
        self.sys_dir = self.root / ".research-lab"
        self.events_dir = self.sys_dir / "events"
        self.exports_dir = self.sys_dir / "exports"
        self.outbox_dir = self.sys_dir / "outbox"
        self.store_dir = self.sys_dir / "artifact_store"
        self.db_path = self.sys_dir / "ledger.sqlite"
        self.profile_path = self.sys_dir / "profile.json"
        self.vocab_path = self.sys_dir / "schema" / "vocab.json"
        self.vocab = vocab
        self.profile = profile or (
            load_profile(self.profile_path)
            if self.profile_path.exists()
            else load_profile("academic-research")
        )

    def initialize(
        self,
        *,
        project_name: str,
        objective_summary: str,
        plan_summary: str,
        profile: Profile | None = None,
    ) -> None:
        """Initialize .research-lab metadata, SQLite schema, and initial objective/plan."""
        if not project_name.strip() or not objective_summary.strip() or not plan_summary.strip():
            raise PrerequisiteError(
                "项目初始化前置缺失：需填写最小版项目名称、00 研究计划摘要与 01 核心研究目的",
                missing=["project_name", "plan_summary", "objective_summary"],
            )
        if profile is not None:
            self.profile = profile

        self.sys_dir.mkdir(parents=True, exist_ok=True)
        self.events_dir.mkdir(parents=True, exist_ok=True)
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.vocab_path.parent.mkdir(parents=True, exist_ok=True)

        self.profile_path.write_text(
            json.dumps(self.profile.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.vocab_path.write_text(
            json.dumps(self.vocab.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        conn = self._connect()
        try:
            conn.executescript(_SCHEMA_SQL)
        finally:
            conn.close()

        project_uuid = f"rlid-{secrets.token_hex(8)}"
        with self._tx() as conn:
            self._set_meta(conn, "schema_version", "2.1.0")
            self._set_meta(conn, "project_uuid", project_uuid)
            self._set_meta(conn, "project_name", project_name.strip())
            self._set_meta(conn, "profile_name", self.profile.profile_name)
            self._set_meta(conn, "authority_mode", self.profile.authority_mode)
            self._set_meta(conn, "active_objective", objective_summary.strip())
            self._set_meta(conn, "active_plan", plan_summary.strip())
            self._set_meta(conn, "active_dataset", "")
            self._set_meta(conn, "active_protocol", "")

        self.commit_event(
            event_type="project_initialized",
            actor="system",
            payload={
                "project_uuid": project_uuid,
                "project_name": project_name.strip(),
                "profile_name": self.profile.profile_name,
                "authority_mode": self.profile.authority_mode,
                "objective_summary": objective_summary.strip(),
                "plan_summary": plan_summary.strip(),
            },
            idempotency_key=f"init:{project_name.strip()}",
        )

    def _connect(self) -> sqlite3.Connection:
        self.sys_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        self._ensure_evidence_version_columns(conn)
        return conn

    @staticmethod
    def _ensure_evidence_version_columns(conn: sqlite3.Connection) -> None:
        """Backward-compatible schema upgrade for pre-existing ledger.sqlite databases."""
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='evidence'"
        ).fetchone()
        if tbl is None:
            return
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(evidence)").fetchall()}
        if "logical_key" not in cols:
            conn.execute("ALTER TABLE evidence ADD COLUMN logical_key TEXT NOT NULL DEFAULT ''")
            conn.execute("UPDATE evidence SET logical_key = evidence_id WHERE logical_key = ''")
        if "version" not in cols:
            conn.execute("ALTER TABLE evidence ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
        if "supersedes_evidence_id" not in cols:
            conn.execute("ALTER TABLE evidence ADD COLUMN supersedes_evidence_id TEXT")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @staticmethod
    def _get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    @staticmethod
    def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def get_ledger_seq(self) -> int:
        with self._tx() as conn:
            row = conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) AS seq FROM events").fetchone()
            return int(row["seq"])

    def get_meta_snapshot(self) -> dict[str, Any]:
        with self._tx() as conn:
            rows = conn.execute("SELECT key, value FROM meta").fetchall()
            snap = {str(r["key"]): str(r["value"]) for r in rows}
            seq_row = conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) AS seq FROM events").fetchone()
            snap["ledger_seq"] = int(seq_row["seq"])
            return snap

    # ------------------------------------------------------------------
    # Authority Mode & Git Event Rebuild / JSONL Export / Offline Outbox
    # ------------------------------------------------------------------

    def _write_git_event_file(self, event_record: dict[str, Any]) -> Path:
        """Persist an immutable event file for git_main_authority mode (no global seq)."""
        self.events_dir.mkdir(parents=True, exist_ok=True)
        ts_slug = event_record["occurred_at"].replace(":", "").replace("-", "").replace("+", "Z")
        filename = f"{ts_slug}_{event_record['event_id']}.json"
        path = self.events_dir / filename
        git_payload = {k: v for k, v in event_record.items() if k != "ledger_seq"}
        path.write_text(canonical_json(git_payload) + "\n", encoding="utf-8")
        return path

    def migrate_authority(self, target_mode: str) -> dict[str, Any]:
        """One-way explicit authority migration (git_main_authority -> mcp_server_authority)."""
        self.vocab.validate("authority_mode", target_mode)
        current = self.profile.authority_mode
        if current == target_mode:
            return {"status": "unchanged", "authority_mode": current}
        if current == "mcp_server_authority" and target_mode == "git_main_authority":
            raise AuthorityModeError(
                "不允许从中心 MCP 服务端权威直接退回本地 Git 主干权威（防双主分叉）"
            )
        new_profile = load_profile(self.profile_path, authority_mode=target_mode)
        self.profile = new_profile
        self.profile_path.write_text(
            json.dumps(self.profile.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        with self._tx() as conn:
            self._set_meta(conn, "authority_mode", target_mode)
        res = self.commit_event(
            event_type="authority_migrated",
            actor="human_approver",
            payload={"from_mode": current, "to_mode": target_mode},
            idempotency_key=f"migrate:{current}->{target_mode}",
        )
        return {"status": "migrated", "authority_mode": target_mode, "ledger_seq": res["ledger_seq"]}

    @staticmethod
    def _sort_events_causally(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Deterministic causal topological sort within a single commit/batch."""
        if len(events) <= 1:
            return list(events)
        by_id = {e["event_id"]: e for e in events}
        in_degree: dict[str, int] = {eid: 0 for eid in by_id}
        children: dict[str, list[str]] = {eid: [] for eid in by_id}
        for e in events:
            eid = e["event_id"]
            for pid in e.get("parent_event_ids", []):
                if pid in by_id and pid != eid:
                    in_degree[eid] += 1
                    children[pid].append(eid)

        ready = sorted(
            [by_id[eid] for eid, deg in in_degree.items() if deg == 0],
            key=lambda e: (e["occurred_at"], e["event_id"]),
        )
        ordered: list[dict[str, Any]] = []
        while ready:
            cur = ready.pop(0)
            ordered.append(cur)
            for ch_id in children[cur["event_id"]]:
                in_degree[ch_id] -= 1
                if in_degree[ch_id] == 0:
                    ready.append(by_id[ch_id])
            ready.sort(key=lambda e: (e["occurred_at"], e["event_id"]))
        if len(ordered) == len(events):
            return ordered
        return sorted(events, key=lambda e: (e["occurred_at"], e["event_id"]))

    def _run_git(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    def _resolve_git_authority_ref(self, git_ref: str | None) -> tuple[Path, str] | None:
        """Return (git_root, resolved_ref) if inside a Git repo with an authoritative main ref."""
        top = self._run_git(["rev-parse", "--show-toplevel"])
        if top.returncode != 0 or not top.stdout.strip():
            return None
        git_root = Path(top.stdout.strip()).resolve()
        if git_ref is not None:
            chk = self._run_git(["rev-parse", "--verify", f"{git_ref}^{{commit}}"])
            if chk.returncode != 0:
                raise AuthorityModeError(f"指定的 Git 权威分支/引用不存在或无提交：{git_ref}")
            return git_root, git_ref

        for candidate in ("refs/heads/main", "refs/remotes/origin/main", "refs/heads/master", "refs/remotes/origin/master"):
            chk = self._run_git(["rev-parse", "--verify", f"{candidate}^{{commit}}"])
            if chk.returncode == 0:
                return git_root, candidate
        return None

    def _load_events_from_git_main(
        self,
        *,
        git_root: Path,
        resolved_ref: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Read immutable event files strictly from Git main's first-parent merge history.

        - Unmerged branch commits & dirty/untracked working-tree event files are excluded.
        - Official ledger_seq order follows main's first-parent merge order so later merges
          with earlier client clocks can NEVER reorder previously merged main events.
        """
        events_rel = self.events_dir.resolve().relative_to(git_root).as_posix()

        ls_res = self._run_git(["ls-tree", "-r", "--name-only", resolved_ref, "--", events_rel])
        if ls_res.returncode != 0:
            raise AuthorityModeError(f"读取 Git 引用 {resolved_ref} 事件树失败：{ls_res.stderr.strip()}")
        committed_paths = {
            ln.strip()
            for ln in ls_res.stdout.splitlines()
            if ln.strip().endswith(".json")
        }

        working_files = [
            p.resolve().relative_to(git_root).as_posix()
            for p in sorted(self.events_dir.glob("*.json"))
        ] if self.events_dir.exists() else []
        excluded_working = [p for p in working_files if p not in committed_paths]

        if not committed_paths:
            return [], excluded_working

        log_res = self._run_git(
            [
                "log",
                "--root",
                "-m",
                "--first-parent",
                "--reverse",
                "--diff-filter=A",
                "--name-only",
                "--format=COMMIT:%H",
                resolved_ref,
                "--",
                events_rel,
            ]
        )
        if log_res.returncode != 0:
            raise AuthorityModeError(f"读取 Git {resolved_ref} 合入历史失败：{log_res.stderr.strip()}")

        commit_batches: list[list[str]] = []
        current_batch: list[str] | None = None
        seen_paths: set[str] = set()
        for raw_line in log_res.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("COMMIT:"):
                if current_batch:
                    commit_batches.append(current_batch)
                current_batch = []
                continue
            if line in committed_paths and line not in seen_paths:
                seen_paths.add(line)
                if current_batch is None:
                    current_batch = []
                current_batch.append(line)
        if current_batch:
            commit_batches.append(current_batch)

        remaining = sorted(committed_paths - seen_paths)
        if remaining:
            commit_batches.append(remaining)

        ordered_events: list[dict[str, Any]] = []
        for batch_paths in commit_batches:
            batch_events: list[dict[str, Any]] = []
            for rel_p in batch_paths:
                show_res = self._run_git(["show", f"{resolved_ref}:{rel_p}"])
                if show_res.returncode != 0:
                    raise LedgerError(f"读取 Git 已合入事件失败 {resolved_ref}:{rel_p}: {show_res.stderr.strip()}")
                ev = json.loads(show_res.stdout)
                if "ledger_seq" in ev:
                    raise AuthorityModeError(
                        f"Git 事件文件 {rel_p} 不得自带 ledger_seq（正式顺序由 {resolved_ref} 合入历史唯一分配）"
                    )
                batch_events.append(ev)
            ordered_events.extend(self._sort_events_causally(batch_events))

        return ordered_events, excluded_working

    def rebuild_from_git_events(
        self,
        *,
        git_ref: str | None = None,
        require_git_main: bool = False,
    ) -> dict[str, Any]:
        """Deterministically rebuild SQLite from immutable Git main merge history (or working-tree fallback outside Git)."""
        if self.profile.authority_mode != "git_main_authority":
            raise AuthorityModeError(
                "仅 git_main_authority 模式允许从 events/ 文本事件包重建 SQLite"
            )

        authority_source = "working_tree_fallback"
        resolved_ref: str | None = None
        excluded_working: list[str] = []
        events: list[dict[str, Any]] = []

        git_info = self._resolve_git_authority_ref(git_ref)
        if git_info is not None:
            git_root, resolved_ref = git_info
            git_events, excluded_working = self._load_events_from_git_main(
                git_root=git_root, resolved_ref=resolved_ref
            )
            if git_events:
                events = git_events
                authority_source = "git_main_history"
            elif require_git_main:
                raise AuthorityModeError(
                    f"Git 权威分支 {resolved_ref} 尚未合入任何 .research-lab/events/*.json 事件"
                )
        elif require_git_main:
            raise AuthorityModeError("当前目录不是 Git 仓库或缺少 main 分支，无法按 Git main 提交历史权威重建")

        if authority_source == "working_tree_fallback":
            event_files = sorted(self.events_dir.glob("*.json"))
            if not event_files:
                raise LedgerError("events/ 目录为空，无法重建台账")
            raw_events = [json.loads(p.read_text(encoding="utf-8")) for p in event_files]
            events = self._sort_events_causally(raw_events)

        if self.db_path.exists():
            self.db_path.unlink()
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(self.db_path) + suffix)
            if sidecar.exists():
                sidecar.unlink()

        conn = self._connect()
        try:
            conn.executescript(_SCHEMA_SQL)
        finally:
            conn.close()

        with self._tx() as conn:
            self._set_meta(conn, "schema_version", "2.1.0")
            self._set_meta(conn, "profile_name", self.profile.profile_name)
            self._set_meta(conn, "authority_mode", self.profile.authority_mode)
            for ev in events:
                self._apply_event_in_tx(conn, ev, persist_git_file=False)

        return {
            "rebuilt_events": len(events),
            "ledger_seq": self.get_ledger_seq(),
            "authority_source": authority_source,
            "git_ref": resolved_ref,
            "excluded_working_tree_events": excluded_working,
        }

    def export_jsonl(self, target_path: Path | None = None) -> Path:
        """Export ordered events as JSONL audit snapshot."""
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        out = target_path or (self.exports_dir / "ledger_export.jsonl")
        with self._tx() as conn:
            rows = conn.execute("SELECT * FROM events ORDER BY ledger_seq ASC").fetchall()
        lines = []
        for r in rows:
            rec = {
                "ledger_seq": int(r["ledger_seq"]),
                "event_id": r["event_id"],
                "idempotency_key": r["idempotency_key"],
                "event_type": r["event_type"],
                "actor": r["actor"],
                "occurred_at": r["occurred_at"],
                "recorded_at": r["recorded_at"],
                "payload": json.loads(r["payload_json"]),
                "parent_event_ids": json.loads(r["parent_event_ids_json"]),
                "approval_receipt_id": r["approval_receipt_id"],
            }
            lines.append(canonical_json(rec))
        out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return out

    def enqueue_outbox(
        self,
        *,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Offline client writes pending event to local outbox; NOT official until ACKed."""
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        event_id = make_id("ev")
        idem = idempotency_key or f"{event_type}:{canonical_sha256(payload)}"
        record = {
            "event_id": event_id,
            "idempotency_key": idem,
            "event_type": event_type,
            "actor": actor,
            "occurred_at": utc_now(),
            "payload": payload,
            "status": "pending_ack",
        }
        out_file = self.outbox_dir / f"{event_id}.json"
        out_file.write_text(canonical_json(record) + "\n", encoding="utf-8")
        return record

    def list_outbox(self) -> list[dict[str, Any]]:
        if not self.outbox_dir.exists():
            return []
        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(self.outbox_dir.glob("*.json"))
        ]

    def sync_outbox(
        self,
        submit_fn: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Submit queued outbox events; remove only after server returns explicit ACK with ledger_seq."""
        acked: list[dict[str, Any]] = []
        for path in sorted(self.outbox_dir.glob("*.json")):
            item = json.loads(path.read_text(encoding="utf-8"))
            resp = submit_fn(item)
            if resp and resp.get("ack") is True and isinstance(resp.get("ledger_seq"), int):
                path.unlink()
                acked.append({"event_id": item["event_id"], "ledger_seq": resp["ledger_seq"]})
        return acked

    # ------------------------------------------------------------------
    # Core Atomic Event Commit & Projection
    # ------------------------------------------------------------------

    def commit_event(
        self,
        *,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        parent_event_ids: list[str] | None = None,
        approval_receipt: dict[str, Any] | None = None,
        occurred_at: str | None = None,
        event_id: str | None = None,
        _inject_failure: Callable[[sqlite3.Connection], None] | None = None,
    ) -> dict[str, Any]:
        """Atomically record an event and update all SQLite projections in one transaction."""
        if event_type in ("timeline_linked", "timeline_unlinked"):
            raise PermissionDeniedError("History links require local human confirmation")
        if event_type == "discussion_saved":
            raise ValidationError("Use save_discussion for versioned handoffs")
        ev_id = event_id or make_id("ev")
        idem = idempotency_key or f"{event_type}:{canonical_sha256(payload)}"
        now = utc_now()
        occ = occurred_at or now
        ev_record = {
            "event_id": ev_id,
            "idempotency_key": idem,
            "event_type": event_type,
            "actor": actor,
            "occurred_at": occ,
            "recorded_at": now,
            "payload": payload,
            "parent_event_ids": parent_event_ids or [],
            "approval_receipt": approval_receipt,
        }

        with self._tx() as conn:
            if event_type == "batch_recorded":
                from .group_directory import conflicts_with, resolve
                retry_conflict = False
                existing = conn.execute("SELECT payload_json FROM events WHERE idempotency_key=?", (idem,)).fetchone()
                if existing:
                    incoming = payload.get("summary")
                    payload = json.loads(existing["payload_json"])
                    saved = payload.get("summary")
                    if isinstance(incoming, dict) and isinstance(saved, dict):
                        original = saved.get("timeline_group")
                        if isinstance(original, dict) and all(k in original for k in ("task_id", "task_title", "group_id", "group_title")):
                            retry_conflict = conflicts_with(incoming.get("timeline_group"), original)
                else:
                    payload = dict(payload)
                    payload.pop("timeline_group_conflict", None)
                    resolve(conn, self._get_meta(conn, "project_uuid"), payload, now, make_id)
                ev_record["payload"] = payload
            result = self._apply_event_in_tx(
                conn,
                ev_record,
                persist_git_file=(self.profile.authority_mode == "git_main_authority"),
                _inject_failure=_inject_failure,
            )
        if event_type == "batch_recorded":
            summary = payload.get("summary")
            if isinstance(summary, dict) and summary.get("timeline_group"):
                result["timeline_group"] = summary["timeline_group"]
            if retry_conflict or payload.get("timeline_group_conflict"):
                result["timeline_group_conflict"] = True
        return result

    def _apply_event_in_tx(
        self,
        conn: sqlite3.Connection,
        ev: dict[str, Any],
        *,
        persist_git_file: bool,
        _inject_failure: Callable[[sqlite3.Connection], None] | None = None,
    ) -> dict[str, Any]:
        # Idempotency check
        existing = conn.execute(
            "SELECT ledger_seq, event_id FROM events WHERE idempotency_key = ?",
            (ev["idempotency_key"],),
        ).fetchone()
        if existing:
            return {
                "ack": True,
                "deduplicated": True,
                "ledger_seq": int(existing["ledger_seq"]),
                "event_id": str(existing["event_id"]),
            }

        receipt = ev.get("approval_receipt")
        receipt_id = receipt["receipt_id"] if isinstance(receipt, dict) else ev.get("approval_receipt_id")

        if isinstance(receipt, dict):
            conn.execute(
                "INSERT OR IGNORE INTO approval_receipts("
                "receipt_id, proposal_id, proposal_revision, content_sha256, grant_scope, "
                "approver_id, approved_at, verification_source, signature) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    receipt["receipt_id"],
                    receipt.get("proposal_id"),
                    receipt.get("proposal_revision"),
                    receipt["content_sha256"],
                    receipt["grant_scope"],
                    receipt["approver_id"],
                    receipt["approved_at"],
                    receipt["verification_source"],
                    receipt["signature"],
                ),
            )

        # Populate causal parent_event_ids automatically if omitted (preserves exact causal chain in Git mode)
        if not ev.get("parent_event_ids"):
            prev_row = conn.execute("SELECT event_id FROM events ORDER BY ledger_seq DESC LIMIT 1").fetchone()
            if prev_row is not None:
                ev["parent_event_ids"] = [str(prev_row["event_id"])]

        cur = conn.execute(
            "INSERT INTO events("
            "event_id, idempotency_key, event_type, actor, occurred_at, recorded_at, "
            "payload_json, parent_event_ids_json, approval_receipt_id) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ev["event_id"],
                ev["idempotency_key"],
                ev["event_type"],
                ev["actor"],
                ev["occurred_at"],
                ev["recorded_at"],
                canonical_json(ev["payload"]),
                canonical_json(ev.get("parent_event_ids", [])),
                receipt_id,
            ),
        )
        ledger_seq = int(cur.lastrowid)

        # Apply domain projection inside the exact same transaction
        self._project_event(conn, ev, ledger_seq, receipt_id)

        if _inject_failure is not None:
            _inject_failure(conn)

        if persist_git_file:
            self._write_git_event_file(ev)

        return {
            "ack": True,
            "deduplicated": False,
            "ledger_seq": ledger_seq,
            "event_id": ev["event_id"],
        }

    def _project_event(
        self,
        conn: sqlite3.Connection,
        ev: dict[str, Any],
        ledger_seq: int,
        receipt_id: str | None,
    ) -> None:
        etype = ev["event_type"]
        p = ev["payload"]
        now = ev["recorded_at"]

        if etype == "project_initialized":
            if p.get("project_uuid"):
                self._set_meta(conn, "project_uuid", str(p["project_uuid"]))
            self._set_meta(conn, "project_name", p["project_name"])
            self._set_meta(conn, "active_objective", p["objective_summary"])
            self._set_meta(conn, "active_plan", p["plan_summary"])
        elif etype == "authority_migrated":
            self._set_meta(conn, "authority_mode", p["to_mode"])
        elif etype == "history_backfill":
            conn.execute(
                "INSERT OR REPLACE INTO history_entries(entry_id, doc_id, title, body, source_ref, recorded_at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (p["entry_id"], p["doc_id"], p["title"], p["body"], p["source_ref"], now),
            )
        elif etype == "plan_draft_upserted":
            conn.execute(
                "INSERT INTO plans(plan_id, version, title, status, is_exploratory, dataset_ref, protocol_ref, "
                "thresholds_json, derived_from, notes, updated_at) "
                "VALUES(?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(plan_id) DO UPDATE SET "
                "title=excluded.title, is_exploratory=excluded.is_exploratory, "
                "dataset_ref=excluded.dataset_ref, protocol_ref=excluded.protocol_ref, "
                "thresholds_json=excluded.thresholds_json, notes=excluded.notes, updated_at=excluded.updated_at "
                "WHERE plans.status = 'draft'",
                (
                    p["plan_id"],
                    int(p.get("version", 1)),
                    p["title"],
                    1 if p.get("is_exploratory") else 0,
                    p.get("dataset_ref"),
                    p.get("protocol_ref"),
                    canonical_json(p.get("thresholds", {})),
                    p.get("derived_from"),
                    p.get("notes", ""),
                    now,
                ),
            )
        elif etype == "plan_abandoned":
            conn.execute(
                "UPDATE plans SET status = 'abandoned', notes = ?, updated_at = ? WHERE plan_id = ?",
                (p.get("reason", ""), now, p["plan_id"]),
            )
            conn.execute(
                "INSERT OR REPLACE INTO failures(failure_id, batch_id, claim_id, failure_kind, summary, "
                "attribution_status, root_cause, recorded_at, updated_at) "
                "VALUES(?, NULL, NULL, 'abandoned_route', ?, 'accepted_limitation', ?, ?, ?)",
                (
                    p.get("failure_id") or make_id("fail"),
                    f"方案 {p['plan_id']} 已放弃：{p.get('reason', '')}",
                    p.get("reason", ""),
                    now,
                    now,
                ),
            )
        elif etype == "change_active_objective":
            if p.get("objective_summary"):
                self._set_meta(conn, "active_objective", p["objective_summary"])
            if p.get("plan_summary"):
                self._set_meta(conn, "active_plan", p["plan_summary"])
            self._record_decision_row(conn, ev, receipt_id)
        elif etype == "activate_dataset_or_protocol":
            if p.get("dataset_ref"):
                self._set_meta(conn, "active_dataset", p["dataset_ref"])
            if p.get("protocol_ref"):
                self._set_meta(conn, "active_protocol", p["protocol_ref"])
            self._record_decision_row(conn, ev, receipt_id)
        elif etype == "approve_experiment_plan":
            plan_id = p["plan_id"]
            if p.get("supersedes_plan_id"):
                conn.execute(
                    "UPDATE plans SET status = 'superseded', updated_at = ? WHERE plan_id = ?",
                    (now, p["supersedes_plan_id"]),
                )
            conn.execute(
                "INSERT INTO plans(plan_id, version, title, status, is_exploratory, dataset_ref, protocol_ref, "
                "thresholds_json, derived_from, notes, updated_at) "
                "VALUES(?, ?, ?, 'frozen', ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(plan_id) DO UPDATE SET "
                "version=excluded.version, title=excluded.title, status='frozen', "
                "is_exploratory=excluded.is_exploratory, dataset_ref=excluded.dataset_ref, "
                "protocol_ref=excluded.protocol_ref, thresholds_json=excluded.thresholds_json, "
                "derived_from=excluded.derived_from, notes=excluded.notes, updated_at=excluded.updated_at",
                (
                    plan_id,
                    int(p.get("version", 1)),
                    p["title"],
                    1 if p.get("is_exploratory") else 0,
                    p.get("dataset_ref"),
                    p.get("protocol_ref"),
                    canonical_json(p.get("thresholds", {})),
                    p.get("derived_from") or p.get("supersedes_plan_id"),
                    p.get("notes", ""),
                    now,
                ),
            )
            self._record_decision_row(conn, ev, receipt_id)
        elif etype == "batch_recorded":
            self._project_batch(conn, p, now)
        elif etype == "claim_recorded":
            self._project_claim(conn, p, now)
        elif etype == "adjudicate_claim_status":
            self._project_claim_adjudication(conn, ev, receipt_id)
        elif etype == "failure_recorded":
            conn.execute(
                "INSERT OR REPLACE INTO failures(failure_id, batch_id, claim_id, failure_kind, summary, "
                "attribution_status, root_cause, recorded_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    p["failure_id"],
                    p.get("batch_id"),
                    p.get("claim_id"),
                    p["failure_kind"],
                    p["summary"],
                    p.get("attribution_status", "uninvestigated"),
                    p.get("root_cause", ""),
                    now,
                    now,
                ),
            )
        elif etype == "evidence_registered":
            existing_ev = conn.execute(
                "SELECT * FROM evidence WHERE evidence_id = ?",
                (p["evidence_id"],),
            ).fetchone()
            if existing_ev is not None:
                if existing_ev["sha256"] != p["sha256"]:
                    raise EvidenceSecurityError(
                        f"证据编号 {p['evidence_id']!r} 已固定到 SHA-256={existing_ev['sha256'][:12]}，"
                        f"禁止覆写为 {p['sha256'][:12]}；内容变动请登记新版本以保留旧引用"
                    )
                if existing_ev["visibility"] != p["visibility"]:
                    raise EvidenceSecurityError(
                        f"证据编号 {p['evidence_id']!r} 的可见性已固定为 {existing_ev['visibility']!r}，"
                        f"禁止变更为 {p['visibility']!r}"
                    )
                # Same content version: allow local_only -> hosted_available promotion (never downgrade)
                new_avail = (
                    "hosted_available"
                    if (existing_ev["availability"] == "hosted_available" or p["availability"] == "hosted_available")
                    else "local_only"
                )
                new_store_rel = p.get("store_rel_path") or existing_ev["store_rel_path"]
                new_rel = p.get("rel_path") or existing_ev["rel_path"]
                merged_summary = json.loads(existing_ev["summary_json"])
                merged_summary.update(p.get("summary") or {})
                conn.execute(
                    "UPDATE evidence SET availability = ?, store_rel_path = ?, rel_path = ?, summary_json = ? "
                    "WHERE evidence_id = ?",
                    (
                        new_avail,
                        new_store_rel,
                        new_rel,
                        canonical_json(merged_summary),
                        p["evidence_id"],
                    ),
                )
            else:
                logical_key = str(p.get("logical_key") or p["evidence_id"])
                version = int(p.get("version") or 1)
                supersedes_id = p.get("supersedes_evidence_id")
                conn.execute(
                    "INSERT INTO evidence(evidence_id, uri, logical_key, version, supersedes_evidence_id, "
                    "sha256, size_bytes, visibility, availability, source_host, summary_json, rel_path, "
                    "store_rel_path, registered_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        p["evidence_id"],
                        p["uri"],
                        logical_key,
                        version,
                        supersedes_id,
                        p["sha256"],
                        int(p["size_bytes"]),
                        p["visibility"],
                        p["availability"],
                        p["source_host"],
                        canonical_json(p.get("summary", {})),
                        p.get("rel_path"),
                        p.get("store_rel_path"),
                        now,
                    ),
                )
        elif etype == "conflict_opened":
            conn.execute(
                "INSERT OR IGNORE INTO conflicts(conflict_id, scope_key, target_type, target_id, status, "
                "existing_json, incoming_json, resolution_decision_id, created_at, resolved_at) "
                "VALUES(?, ?, ?, ?, 'open', ?, ?, NULL, ?, NULL)",
                (
                    p["conflict_id"],
                    p["scope_key"],
                    p["target_type"],
                    p["target_id"],
                    canonical_json(p["existing"]),
                    canonical_json(p["incoming"]),
                    now,
                ),
            )
            if p["target_type"] == "claim":
                self._cascade_claim_hold(conn, p["target_id"], now)
        elif etype == "conflict_resolved":
            conn.execute(
                "UPDATE conflicts SET status = 'resolved', resolution_decision_id = ?, resolved_at = ? "
                "WHERE conflict_id = ?",
                (p.get("decision_id"), now, p["conflict_id"]),
            )

    def _record_decision_row(
        self,
        conn: sqlite3.Connection,
        ev: dict[str, Any],
        receipt_id: str | None,
    ) -> None:
        p = ev["payload"]
        decision_id = p.get("decision_id") or f"dec-{ev['event_id']}"
        supersedes = p.get("supersedes_decision_id")
        if supersedes:
            conn.execute(
                "UPDATE decisions SET status = 'superseded' WHERE decision_id = ?",
                (supersedes,),
            )
        conn.execute(
            "INSERT OR REPLACE INTO decisions(decision_id, event_id, title, event_type, status, "
            "supersedes_id, grant_scope, receipt_id, summary, recorded_at) "
            "VALUES(?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
            (
                decision_id,
                ev["event_id"],
                p.get("title", ev["event_type"]),
                ev["event_type"],
                supersedes,
                p.get("grant_scope", "project"),
                receipt_id,
                p.get("summary", ""),
                ev["recorded_at"],
            ),
        )

    def _project_batch(self, conn: sqlite3.Connection, p: dict[str, Any], now: str) -> None:
        summary = p.get("summary", {})
        # A verifier may send only the new status. Never inherit scope across manifests.
        if self.profile.profile_name == "personal-dev" and isinstance(summary, dict):
            previous = conn.execute(
                "SELECT summary_json FROM batches WHERE batch_id=? AND manifest_sha256=?",
                (p["batch_id"], p["manifest_sha256"]),
            ).fetchone()
            if previous:
                old = json.loads(previous["summary_json"])
                if isinstance(old, dict):
                    # Keep existing update semantics for unrelated summary fields.
                    metadata = {k: old[k] for k in ("validation_scope", "validation_note") if k in old}
                    summary = {**metadata, **summary}
        # Ensure plan exists (exploratory backfill draft if missing)
        plan = conn.execute("SELECT plan_id, status FROM plans WHERE plan_id = ?", (p["plan_id"],)).fetchone()
        if plan is None:
            conn.execute(
                "INSERT INTO plans(plan_id, version, title, status, is_exploratory, dataset_ref, protocol_ref, "
                "thresholds_json, derived_from, notes, updated_at) "
                "VALUES(?, 1, ?, 'draft', 1, ?, ?, '{}', NULL, '事后补录探索草稿', ?)",
                (p["plan_id"], f"探索补录：{p['plan_id']}", p.get("dataset_ref"), p.get("protocol_ref"), now),
            )
        conn.execute(
            "INSERT INTO batches(batch_id, plan_id, execution_status, verification_status, config_version, "
            "dataset_ref, protocol_ref, manifest_sha256, summary_json, recorded_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(batch_id) DO UPDATE SET "
            "execution_status=excluded.execution_status, verification_status=excluded.verification_status, "
            "manifest_sha256=excluded.manifest_sha256, summary_json=excluded.summary_json, updated_at=excluded.updated_at",
            (
                p["batch_id"],
                p["plan_id"],
                p["execution_status"],
                p["verification_status"],
                p.get("config_version", "v1"),
                p.get("dataset_ref"),
                p.get("protocol_ref"),
                p["manifest_sha256"],
                canonical_json(summary),
                now,
                now,
            ),
        )
        if p["execution_status"] == "finished":
            conn.execute(
                "UPDATE plans SET status = 'closed', updated_at = ? WHERE plan_id = ? AND status IN ('frozen', 'running')",
                (now, p["plan_id"]),
            )
        elif p["execution_status"] == "running":
            conn.execute(
                "UPDATE plans SET status = 'running', updated_at = ? WHERE plan_id = ? AND status = 'frozen'",
                (now, p["plan_id"]),
            )
        elif p["execution_status"] == "failed_tech":
            conn.execute(
                "INSERT OR IGNORE INTO failures(failure_id, batch_id, claim_id, failure_kind, summary, "
                "attribution_status, root_cause, recorded_at, updated_at) "
                "VALUES(?, ?, NULL, 'tech_failure', ?, 'uninvestigated', ?, ?, ?)",
                (
                    f"fail-tech-{p['batch_id']}",
                    p["batch_id"],
                    p.get("failure_summary") or f"批次 {p['batch_id']} 技术异常中止",
                    p.get("root_cause", ""),
                    now,
                    now,
                ),
            )

    def _project_claim(self, conn: sqlite3.Connection, p: dict[str, Any], now: str) -> None:
        conn.execute(
            "INSERT INTO claims(claim_id, pool_id, comparison_id, metric_name, evidence_version, batch_id, "
            "value_text, numeric_value, status, boundary_note, derived_from_json, superseded_by, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'unapproved', ?, ?, NULL, ?) "
            "ON CONFLICT(pool_id, comparison_id, metric_name, evidence_version, batch_id) DO UPDATE SET "
            "value_text=excluded.value_text, numeric_value=excluded.numeric_value, updated_at=excluded.updated_at",
            (
                p["claim_id"],
                p["pool_id"],
                p["comparison_id"],
                p["metric_name"],
                p["evidence_version"],
                p["batch_id"],
                p["value_text"],
                p.get("numeric_value"),
                p.get("boundary_note", ""),
                canonical_json(p.get("derived_from_claim_ids", [])),
                now,
            ),
        )

    def _find_downstream_claims(self, conn: sqlite3.Connection, root_claim_id: str) -> list[str]:
        """BFS over derived_from_json edges to find all claims derived from root_claim_id."""
        rows = conn.execute("SELECT claim_id, derived_from_json FROM claims").fetchall()
        children_map: dict[str, list[str]] = {}
        for r in rows:
            cid = str(r["claim_id"])
            for parent_id in json.loads(r["derived_from_json"]):
                children_map.setdefault(str(parent_id), []).append(cid)

        visited: list[str] = []
        queue = list(children_map.get(root_claim_id, []))
        seen = {root_claim_id}
        while queue:
            nxt = queue.pop(0)
            if nxt in seen:
                continue
            seen.add(nxt)
            visited.append(nxt)
            queue.extend(children_map.get(nxt, []))
        return visited

    def _cascade_claim_hold(self, conn: sqlite3.Connection, claim_id: str, now: str) -> list[str]:
        affected = [claim_id] + self._find_downstream_claims(conn, claim_id)
        for cid in affected:
            conn.execute(
                "UPDATE claims SET status = 'citation_hold', updated_at = ? "
                "WHERE claim_id = ? AND status IN ('citable', 'citable_restricted', 'unapproved')",
                (now, cid),
            )
        return affected

    def _project_claim_adjudication(
        self,
        conn: sqlite3.Connection,
        ev: dict[str, Any],
        receipt_id: str | None,
    ) -> None:
        p = ev["payload"]
        now = ev["recorded_at"]
        claim_id = p["claim_id"]
        new_status = self.vocab.validate("claim_status", p["new_status"])
        boundary_note = p.get("boundary_note", "")

        replacement = p.get("replacement_claim")
        if replacement:
            rep_id = replacement["claim_id"]
            conn.execute(
                "INSERT OR REPLACE INTO claims(claim_id, pool_id, comparison_id, metric_name, evidence_version, "
                "batch_id, value_text, numeric_value, status, boundary_note, derived_from_json, superseded_by, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                (
                    rep_id,
                    replacement["pool_id"],
                    replacement["comparison_id"],
                    replacement["metric_name"],
                    replacement["evidence_version"],
                    replacement["batch_id"],
                    replacement["value_text"],
                    replacement.get("numeric_value"),
                    self.vocab.validate("claim_status", replacement.get("status", "citable")),
                    replacement.get("boundary_note", boundary_note),
                    canonical_json(replacement.get("derived_from_claim_ids", [])),
                    now,
                ),
            )
            conn.execute(
                "UPDATE claims SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE claim_id = ?",
                (rep_id, now, claim_id),
            )
            # Cascade citation_hold to downstream claims derived from old claim until recalculated
            downstream = self._find_downstream_claims(conn, claim_id)
            derived_updates = p.get("derived_replacements", {})
            for d_id in downstream:
                if d_id in derived_updates:
                    upd = derived_updates[d_id]
                    new_d_id = upd["claim_id"]
                    conn.execute(
                        "INSERT OR REPLACE INTO claims(claim_id, pool_id, comparison_id, metric_name, "
                        "evidence_version, batch_id, value_text, numeric_value, status, boundary_note, "
                        "derived_from_json, superseded_by, updated_at) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                        (
                            new_d_id,
                            upd["pool_id"],
                            upd["comparison_id"],
                            upd["metric_name"],
                            upd["evidence_version"],
                            upd["batch_id"],
                            upd["value_text"],
                            upd.get("numeric_value"),
                            self.vocab.validate("claim_status", upd.get("status", "citable")),
                            upd.get("boundary_note", ""),
                            canonical_json(upd.get("derived_from_claim_ids", [rep_id])),
                            now,
                        ),
                    )
                    conn.execute(
                        "UPDATE claims SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE claim_id = ?",
                        (new_d_id, now, d_id),
                    )
                else:
                    conn.execute(
                        "UPDATE claims SET status = 'citation_hold', updated_at = ? WHERE claim_id = ?",
                        (now, d_id),
                    )
        else:
            conn.execute(
                "UPDATE claims SET status = ?, boundary_note = ?, updated_at = ? WHERE claim_id = ?",
                (new_status, boundary_note, now, claim_id),
            )
            if new_status in ("citation_hold", "revoked"):
                for d_id in self._find_downstream_claims(conn, claim_id):
                    conn.execute(
                        "UPDATE claims SET status = 'citation_hold', updated_at = ? "
                        "WHERE claim_id = ? AND status IN ('citable', 'citable_restricted')",
                        (now, d_id),
                    )

        if p.get("record_validity_failure"):
            conn.execute(
                "INSERT OR REPLACE INTO failures(failure_id, batch_id, claim_id, failure_kind, summary, "
                "attribution_status, root_cause, recorded_at, updated_at) "
                "VALUES(?, ?, ?, 'validity_downgrade', ?, ?, ?, ?, ?)",
                (
                    p.get("failure_id") or make_id("fail"),
                    p.get("batch_id"),
                    claim_id,
                    p.get("summary", f"结论 {claim_id} 效度裁决更新"),
                    p.get("attribution_status", "root_caused"),
                    p.get("root_cause", ""),
                    now,
                    now,
                ),
            )

        self._record_decision_row(conn, ev, receipt_id)

    # ------------------------------------------------------------------
    # High-Level Domain Operations (Proposals, Approvals, Batches, Claims)
    # ------------------------------------------------------------------

    def append_history_backfill(
        self,
        *,
        doc_id: str,
        title: str,
        body: str,
        source_ref: str,
        actor: str = "agent",
    ) -> dict[str, Any]:
        """Append historical trace to append-only docs without changing active pointers (0 approval)."""
        if doc_id not in ("00", "01", "03", "05", "06", "07"):
            raise ValidationError(f"文档 {doc_id} 不支持历史补录")
        if not source_ref.strip():
            raise PrerequisiteError("历史补录必须提供出处引用（source_ref）", missing=["source_ref"])
        entry_id = make_id("hist")
        return self.commit_event(
            event_type="history_backfill",
            actor=actor,
            payload={
                "entry_id": entry_id,
                "doc_id": doc_id,
                "title": title,
                "body": body,
                "source_ref": source_ref,
            },
            idempotency_key=f"backfill:{doc_id}:{canonical_sha256({'title': title, 'body': body, 'src': source_ref})}",
        )

    @staticmethod
    def _discussions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
        # Reuse the event log so older archives need no migration or backfill.
        rows = conn.execute(
            "SELECT event_id, payload_json FROM events WHERE event_type='discussion_saved' "
            "ORDER BY ledger_seq"
        )
        latest = {}
        for row in rows:
            item = json.loads(row["payload_json"])
            latest[item["topic_key"]] = {**item, "event_id": row["event_id"]}
        return list(latest.values())

    def list_discussions(self) -> list[dict[str, Any]]:
        with self._tx() as conn:
            return self._discussions(conn)

    def save_discussion(
        self, *, topic_key: str, title: str, summary: str, actor: str = "agent",
        source: str = "agent_proposal", confirmation: str = "pending",
        expected_event_id: str | None = None,
    ) -> dict[str, Any]:
        """Save a handoff only. Never create a plan, decision or execution grant."""
        for value, limit in ((topic_key, 100), (title, 180), (summary, 2000)):
            if (not isinstance(value, str) or not value.strip() or value != value.strip()
                    or len(value) > limit or not value.isprintable()):
                raise ValidationError("Expected concise, single-line discussion fields")
        if source not in ("agent_proposal", "joint_discussion"):
            raise ValidationError("Unknown discussion source")
        if confirmation not in ("pending", "discussing", "confirmed", "declined"):
            raise ValidationError("Unknown confirmation status")
        resolving = confirmation in ("confirmed", "declined")
        if resolving and actor != "human_approver":
            raise PermissionDeniedError("Only the user can resolve a discussion")
        payload = dict(topic_key=topic_key, title=title, summary=summary, source=source,
                       confirmation=confirmation, execution="not_started")
        with self._tx() as conn:
            old = next((d for d in self._discussions(conn) if d["topic_key"] == topic_key), None)
            previous = old.pop("event_id") if old else None
            if old == payload:
                seq = conn.execute("SELECT ledger_seq FROM events WHERE event_id=?", (previous,)).fetchone()[0]
                return dict(ack=True, deduplicated=True, event_id=previous, ledger_seq=seq)
            if previous != expected_event_id:
                raise ValidationError("Read get_current_status and supply the latest expected_event_id")
            if old and old["confirmation"] in ("confirmed", "declined"):
                raise ValidationError("Resolved discussion is immutable. Use a new topic for a revision")
            if resolving and (not old or {**old, "confirmation": confirmation} != payload):
                raise ValidationError("Resolve the exact saved discussion without edits")
            now = utc_now()
            event = dict(event_id=make_id("ev"), event_type="discussion_saved", actor=actor,
                         payload=payload, occurred_at=now, recorded_at=now,
                         parent_event_ids=[previous] if previous else [], approval_receipt=None,
                         idempotency_key="discussion:" + canonical_sha256([previous, payload]))
            return self._apply_event_in_tx(
                conn, event, persist_git_file=self.profile.authority_mode == "git_main_authority",
            )

    def confirm_history_link(self, proposal: dict, *, actor: str) -> dict:
        """Compare with a fresh selection under the write lock before appending one event."""
        from .timeline_history import LINK, UNDO, prepare

        if actor != "human_approver":
            raise PermissionDeniedError("History links require human confirmation")
        with self._tx() as conn:
            events = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY ledger_seq")]
            uuid = self._get_meta(conn, "project_uuid")
            undo = proposal.get("link_event_id")
            args = {"undo": undo} if undo else {"batch_ids": proposal.get("batch_ids"),
                                                 "timeline_group": proposal.get("timeline_group")}
            if "edit" in proposal:
                from .group_directory import prepare_edit
                checked = prepare_edit(events, uuid, proposal["edit"], self.profile.profile_name=="academic-research")
            else:
                checked = prepare(events, uuid, **args)
            if canonical_json(checked) != canonical_json(proposal):
                raise ValidationError("Archive or selection changed. Preview again")
            kind = UNDO if undo else LINK
            now = utc_now()
            parents = list(dict.fromkeys([events[-1]["event_id"], *checked["event_ids"]]
                                         + ([undo] if undo else [])))
            event = dict(event_id=make_id("ev"), event_type=kind, actor=actor,
                         payload=checked, occurred_at=now, recorded_at=now,
                         parent_event_ids=parents, approval_receipt=None,
                         idempotency_key=kind + ":" + canonical_sha256(checked))
            return self._apply_event_in_tx(
                conn, event, persist_git_file=self.profile.authority_mode == "git_main_authority",
            )

    def get_plan(self, plan_id: str) -> dict[str, Any] | None:
        """Fetch one design without loading unrelated evidence and history."""
        with self._tx() as conn:
            return self._read_plan(conn, plan_id)

    @staticmethod
    def _read_plan(conn, plan_id):
        row = conn.execute("SELECT * FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        if row is None:
            return None
        plan = dict(row)
        plan["thresholds"] = json.loads(plan.pop("thresholds_json"))
        plan["is_exploratory"] = bool(plan["is_exploratory"])
        return plan

    def upsert_draft_plan(
        self,
        *,
        plan_id: str,
        title: str,
        dataset_ref: str | None = None,
        protocol_ref: str | None = None,
        thresholds: dict[str, Any] | None = None,
        is_exploratory: bool = False,
        notes: str = "",
        derived_from: str | None = None,
        actor: str = "agent",
    ) -> dict[str, Any]:
        """Replace a draft atomically. Parent links are fixed at creation."""
        for key, value in (("plan_id", plan_id), ("title", title), ("derived_from", derived_from)):
            if key == "derived_from" and value is None:
                continue
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValidationError(f"{key} must be a nonempty trimmed string")
        if not isinstance(is_exploratory, bool) or not isinstance(notes, str):
            raise ValidationError("Expected boolean is_exploratory and text notes")
        if thresholds is not None and not isinstance(thresholds, dict):
            raise ValidationError("thresholds must be an object")
        if any(v is not None and not isinstance(v, str) for v in (dataset_ref, protocol_ref)):
            raise ValidationError("Dataset and protocol references must be strings")
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
            if row and row["status"] != "draft":
                raise PrerequisiteError(
                    f"方案 {plan_id} 当前状态为「{self.vocab.label('plan_status', row['status'])}」，"
                    "禁止原地覆写；请分叉新版本并通过定稿审批",
                    missing=["fork_new_plan_version"],
                )
            if row:
                if derived_from is not None and derived_from != row["derived_from"]:
                    raise ValidationError("Cannot change a draft's parent. Fork a new plan.")
                derived_from = row["derived_from"]
            elif derived_from and (derived_from == plan_id or not conn.execute(
                "SELECT 1 FROM plans WHERE plan_id=?", (derived_from,)
            ).fetchone()):
                raise ValidationError("derived_from must identify an existing different plan")
            payload = {
                "plan_id": plan_id, "title": title, "dataset_ref": dataset_ref,
                "protocol_ref": protocol_ref, "thresholds": thresholds or {},
                "is_exploratory": is_exploratory, "notes": notes, "derived_from": derived_from,
            }
            # Only an identical retry of the current draft is a duplicate. A -> B -> A is an edit.
            previous = conn.execute(
                "SELECT event_id, ledger_seq, payload_json FROM events "
                "WHERE event_type='plan_draft_upserted' AND json_extract(payload_json, '$.plan_id')=? "
                "ORDER BY ledger_seq DESC LIMIT 1", (plan_id,),
            ).fetchone() if row else None
            if previous and json.loads(previous["payload_json"]) == payload:
                return {"ack": True, "deduplicated": True, "event_id": previous["event_id"],
                        "ledger_seq": previous["ledger_seq"]}
            now = utc_now()
            event = {
                "event_id": make_id("ev"), "event_type": "plan_draft_upserted",
                "actor": actor, "payload": payload, "occurred_at": now, "recorded_at": now,
                "parent_event_ids": [], "approval_receipt": None,
                "idempotency_key": f"draft:{plan_id}:" + canonical_sha256(
                    [previous["event_id"] if previous else None, payload]
                ),
            }
            return self._apply_event_in_tx(
                conn, event, persist_git_file=self.profile.authority_mode == "git_main_authority",
            )

    def abandon_plan(self, *, plan_id: str, reason: str, actor: str = "agent") -> dict[str, Any]:
        if not reason.strip():
            raise PrerequisiteError("放弃方案必须说明放弃原因以便沉淀至 06", missing=["reason"])
        return self.commit_event(
            event_type="plan_abandoned",
            actor=actor,
            payload={"plan_id": plan_id, "reason": reason.strip(), "failure_id": f"fail-abn-{plan_id}"},
            idempotency_key=f"abandon:{plan_id}:{canonical_sha256(reason.strip())}",
        )

    def check_plan_freeze_prerequisites(self, payload: dict[str, Any]) -> None:
        """Hard gate for freezing formal experiment plans; exploratory degrades gracefully."""
        is_exploratory = bool(payload.get("is_exploratory", False))
        if is_exploratory:
            return
        missing: list[str] = []
        if not payload.get("dataset_ref"):
            missing.append("dataset_ref（已冻结数据集版本）")
        if self.profile.require_preregistered_threshold_for_formal and not payload.get("thresholds"):
            missing.append("thresholds（预登记验收/成败门槛）")
        if missing:
            raise PrerequisiteError(
                "正式实验定稿前置条件缺失：" + "、".join(missing) + "（若为探索小试请显式标为 is_exploratory=True）",
                missing=missing,
            )

    def check_prerun_gate(self, *, dataset_ref: str | None, protocol_ref: str | None) -> None:
        """Downstream reverse gate: detect dataset/protocol drift without a committed approval."""
        snap = self.get_meta_snapshot()
        active_ds = snap.get("active_dataset", "")
        active_proto = snap.get("active_protocol", "")
        drifts: list[str] = []
        if dataset_ref and active_ds and dataset_ref != active_ds:
            drifts.append(f"dataset_ref 变更（现行 {active_ds} -> 拟跑 {dataset_ref}）")
        if protocol_ref and active_proto and protocol_ref != active_proto:
            drifts.append(f"protocol_ref 变更（现行 {active_proto} -> 拟跑 {protocol_ref}）")
        if drifts:
            raise PrerequisiteError(
                "开跑前反向卡点拦截：检测到相对已冻结版本的实质变动但缺少已批准决策 —— " + "；".join(drifts),
                missing=["committed_decision_for_version_change"],
            )

    def verify_approval_receipt(
        self,
        approval_receipt: dict[str, Any],
        *,
        expected_content_sha256: str,
        expected_grant_scope: str,
    ) -> dict[str, Any]:
        """Verify an explicit approval receipt against server-issued records or server HMAC secret.

        Preserves "approve once" reuse while blocking forged or tampered receipts from untrusted clients.
        """
        if not isinstance(approval_receipt, dict):
            raise PermissionDeniedError("审批凭据格式非法（403 Forbidden）")

        receipt_id = str(approval_receipt.get("receipt_id") or "").strip()
        verification_source = str(approval_receipt.get("verification_source") or "").strip()
        approver_id = str(approval_receipt.get("approver_id") or "").strip()
        incoming_sig = str(approval_receipt.get("signature") or "").strip()

        if not receipt_id or not verification_source or not approver_id or not incoming_sig:
            raise PermissionDeniedError("审批凭据缺少服务端验签必需字段（receipt_id/approver_id/verification_source/signature）")
        if verification_source not in TRUSTED_APPROVAL_SOURCES:
            raise PermissionDeniedError(
                f"审批凭据来源 {verification_source!r} 不在可信审批渠道白名单内（403 Forbidden）"
            )
        if (
            approval_receipt.get("content_sha256") != expected_content_sha256
            or approval_receipt.get("grant_scope") != expected_grant_scope
        ):
            raise ProposalStaleError(
                "提交的授权凭据与当前内容哈希或授权范围不匹配",
                proposal_id=str(approval_receipt.get("proposal_id", "")),
                expected_sha256=str(approval_receipt.get("content_sha256", "")),
                current_sha256=expected_content_sha256,
                diff={
                    "content_sha256": {
                        "approved": approval_receipt.get("content_sha256"),
                        "current": expected_content_sha256,
                    }
                },
            )

        # 1. Check whether this exact receipt was already issued and recorded by the authoritative ledger
        with self._tx() as conn:
            stored_row = conn.execute(
                "SELECT * FROM approval_receipts WHERE receipt_id = ?",
                (receipt_id,),
            ).fetchone()

        if stored_row is not None:
            stored = dict(stored_row)
            fields_match = (
                stored["content_sha256"] == expected_content_sha256
                and stored["grant_scope"] == expected_grant_scope
                and stored["approver_id"] == approver_id
                and stored["verification_source"] == verification_source
                and stored["approved_at"] == str(approval_receipt.get("approved_at", ""))
                and hmac.compare_digest(str(stored["signature"]), incoming_sig)
            )
            if not fields_match:
                raise PermissionDeniedError("审批凭据与服务端已签发记录不一致，疑似篡改（403 Forbidden）")
            return stored

        # 2. Otherwise require independent server-side HMAC-SHA256 verification
        secret = load_approval_secret(self.root)
        if secret and verify_approval_receipt_signature(approval_receipt, secret):
            return dict(approval_receipt)

        raise PermissionDeniedError(
            "审批凭据未通过服务端验签，且不在服务端已签发记录中（403 Forbidden）；请经由独立人类审批通道批复"
        )

    def _validate_gated_payload(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        """Fail fast on missing required keys or common mistyped aliases to prevent silent no-op approvals."""
        if not isinstance(payload, dict):
            raise ValidationError(f"{event_type} 的 payload 必须是 JSON 对象（dict）")

        if event_type == "activate_dataset_or_protocol":
            typo_map = {
                "dataset_id": "dataset_ref",
                "dataset": "dataset_ref",
                "dataset_version": "dataset_ref",
                "active_dataset": "dataset_ref",
                "protocol_id": "protocol_ref",
                "protocol": "protocol_ref",
                "protocol_version": "protocol_ref",
                "active_protocol": "protocol_ref",
            }
            bad = [f"{k} -> 请改用 {typo_map[k]}" for k in payload if k in typo_map]
            if bad:
                raise ValidationError(
                    "activate_dataset_or_protocol 的 payload 存在易混写字段："
                    + "；".join(bad)
                )
            ds = str(payload.get("dataset_ref") or "").strip()
            proto = str(payload.get("protocol_ref") or "").strip()
            if not ds and not proto:
                raise ValidationError(
                    "activate_dataset_or_protocol 的 payload 必须至少包含非空的 "
                    "'dataset_ref' 或 'protocol_ref'"
                    f"（当前传入字段：{sorted(payload.keys())}）"
                )
            return

        if event_type == "change_active_objective":
            typo_map = {
                "objective": "objective_summary",
                "active_objective": "objective_summary",
                "plan": "plan_summary",
                "active_plan": "plan_summary",
            }
            bad = [f"{k} -> 请改用 {typo_map[k]}" for k in payload if k in typo_map]
            if bad:
                raise ValidationError(
                    "change_active_objective 的 payload 存在易混写字段："
                    + "；".join(bad)
                )
            obj = str(payload.get("objective_summary") or "").strip()
            pln = str(payload.get("plan_summary") or "").strip()
            if not obj and not pln:
                raise ValidationError(
                    "change_active_objective 的 payload 必须至少包含非空的 "
                    "'objective_summary' 或 'plan_summary'"
                    f"（当前传入字段：{sorted(payload.keys())}）"
                )
            return

        if event_type == "approve_experiment_plan":
            missing = [k for k in ("plan_id", "title") if not str(payload.get(k) or "").strip()]
            if missing:
                raise ValidationError(
                    f"approve_experiment_plan 的 payload 缺少必填字段：{', '.join(missing)}"
                )
            self.check_plan_freeze_prerequisites(payload)
            return

        if event_type == "adjudicate_claim_status":
            missing = [k for k in ("claim_id", "new_status") if not str(payload.get(k) or "").strip()]
            if missing:
                raise ValidationError(
                    f"adjudicate_claim_status 的 payload 缺少必填字段：{', '.join(missing)}"
                )
            self._check_claim_adjudication_prerequisites(payload, conn=conn)
            return

    def submit_gated_change(
        self,
        *,
        topic_key: str,
        event_type: str,
        title: str,
        grant_scope: str,
        payload: dict[str, Any],
        actor: str = "agent",
        approval_receipt: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Dual authorization path:
        - Path A: server-verified matching receipt (or existing server-issued receipt) -> direct sync commit (0 re-approval)
        - Path B: no verifiable matching receipt -> upsert pending proposal by topic_key (updates existing card)
        """
        self.vocab.validate("gated_event_type", event_type)
        self._validate_gated_payload(event_type, payload)

        content_sha = proposal_content_sha256(
            event_type=event_type, title=title, grant_scope=grant_scope, payload=payload
        )

        # Path A1: explicit approval receipt MUST pass server-side record/HMAC verification
        if approval_receipt is not None:
            verified_receipt = self.verify_approval_receipt(
                approval_receipt,
                expected_content_sha256=content_sha,
                expected_grant_scope=grant_scope,
            )
            committed = self.commit_event(
                event_type=event_type,
                actor=actor,
                payload={**payload, "title": title, "grant_scope": grant_scope},
                idempotency_key=f"gated:{event_type}:{content_sha}:{grant_scope}",
                approval_receipt=verified_receipt,
            )
            return {"mode": "direct_sync_committed", "content_sha256": content_sha, **committed}

        # Path A2: reuse existing matching server-recorded receipt from ledger (zero duplicate approval!)
        with self._tx() as conn:
            existing_rows = conn.execute(
                "SELECT * FROM approval_receipts WHERE content_sha256 = ? AND grant_scope = ?",
                (content_sha, grant_scope),
            ).fetchall()
        existing_receipt: dict[str, Any] | None = None
        for row in existing_rows:
            cand = dict(row)
            if cand.get("verification_source") in TRUSTED_APPROVAL_SOURCES:
                existing_receipt = cand
                break
        if existing_receipt is not None:
            committed = self.commit_event(
                event_type=event_type,
                actor=actor,
                payload={**payload, "title": title, "grant_scope": grant_scope},
                idempotency_key=f"gated:{event_type}:{content_sha}:{grant_scope}",
                approval_receipt=existing_receipt,
            )
            return {
                "mode": "reused_existing_approval",
                "reused_receipt_id": existing_receipt["receipt_id"],
                "content_sha256": content_sha,
                **committed,
            }

        # Path B: upsert pending proposal by topic_key (never spam multiple cards for same topic)
        now = utc_now()
        base_seq = self.get_ledger_seq()
        with self._tx() as conn:
            # Respect dismissed fingerprint so Agent doesn't re-nag with identical dismissed idea
            dismissed = conn.execute(
                "SELECT fingerprint FROM dismissed_fingerprints WHERE fingerprint = ?",
                (content_sha,),
            ).fetchone()
            if dismissed is not None:
                return {
                    "mode": "ignored_dismissed_discussion",
                    "topic_key": topic_key,
                    "content_sha256": content_sha,
                }

            open_prop = conn.execute(
                "SELECT * FROM proposals WHERE topic_key = ? AND status IN ('pending', 'deferred') LIMIT 1",
                (topic_key,),
            ).fetchone()

            if open_prop is not None:
                if open_prop["content_sha256"] == content_sha:
                    return {
                        "mode": "proposal_unchanged",
                        "proposal_id": open_prop["proposal_id"],
                        "proposal_revision": int(open_prop["proposal_revision"]),
                        "content_sha256": content_sha,
                    }
                new_rev = int(open_prop["proposal_revision"]) + 1
                conn.execute(
                    "UPDATE proposals SET event_type = ?, title = ?, proposal_revision = ?, "
                    "content_sha256 = ?, grant_scope = ?, base_ledger_seq = ?, "
                    "previous_payload_json = payload_json, payload_json = ?, status = 'pending', updated_at = ? "
                    "WHERE proposal_id = ?",
                    (
                        event_type,
                        title,
                        new_rev,
                        content_sha,
                        grant_scope,
                        base_seq,
                        canonical_json(payload),
                        now,
                        open_prop["proposal_id"],
                    ),
                )
                return {
                    "mode": "proposal_updated",
                    "proposal_id": open_prop["proposal_id"],
                    "proposal_revision": new_rev,
                    "content_sha256": content_sha,
                }

            prop_id = make_id("prop")
            conn.execute(
                "INSERT INTO proposals(proposal_id, topic_key, event_type, title, proposal_revision, "
                "content_sha256, grant_scope, base_ledger_seq, payload_json, previous_payload_json, "
                "status, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, 1, ?, ?, ?, ?, NULL, 'pending', ?, ?)",
                (
                    prop_id,
                    topic_key,
                    event_type,
                    title,
                    content_sha,
                    grant_scope,
                    base_seq,
                    canonical_json(payload),
                    now,
                    now,
                ),
            )
            return {
                "mode": "proposal_created",
                "proposal_id": prop_id,
                "proposal_revision": 1,
                "content_sha256": content_sha,
            }

    def list_proposals(self, *, statuses: tuple[str, ...] = ("pending", "deferred")) -> list[dict[str, Any]]:
        placeholders = ",".join("?" for _ in statuses)
        with self._tx() as conn:
            rows = conn.execute(
                f"SELECT * FROM proposals WHERE status IN ({placeholders}) ORDER BY updated_at DESC",
                statuses,
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json"))
            prev = d.pop("previous_payload_json")
            d["previous_payload"] = json.loads(prev) if prev else None
            out.append(d)
        return out

    def approve_proposal(
        self,
        *,
        proposal_id: str,
        expected_content_sha256: str,
        approver_id: str,
        role: str,
        verification_source: str,
        edited_payload: dict[str, Any] | None = None,
        edited_title: str | None = None,
        edited_grant_scope: str | None = None,
    ) -> dict[str, Any]:
        """Human-only approval with strict role check & content-hash TOCTOU verification."""
        if role != "human_approver":
            raise PermissionDeniedError(
                f"角色 {role!r} 无审批权限（403 Forbidden）；审批必须经由独立人类审批通道"
            )
        if verification_source not in TRUSTED_APPROVAL_SOURCES:
            raise PermissionDeniedError(
                f"审批来源 {verification_source!r} 不在可信审批渠道白名单内（403 Forbidden）"
            )

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?", (proposal_id,)
            ).fetchone()
            if row is None:
                raise LedgerError(f"未找到待审提议：{proposal_id}")
            if row["status"] == "approved":
                return {"status": "already_approved", "proposal_id": proposal_id}

            if row["status"] not in ("pending", "deferred"):
                raise LedgerError("该决策已关闭，请刷新待审列表")
            current_payload = json.loads(row["payload_json"])
            prev_payload = json.loads(row["previous_payload_json"]) if row["previous_payload_json"] else {}
            current_sha = str(row["content_sha256"])

            # TOCTOU guard: reject if another Agent modified the proposal after human inspected it
            if current_sha != expected_content_sha256:
                diff = compute_dict_diff(prev_payload, current_payload)
                if not diff:
                    diff = {
                        "content_sha256": {
                            "approved": expected_content_sha256,
                            "current": current_sha,
                        }
                    }
                raise ProposalStaleError(
                    f"PROPOSAL_STALE：待审卡 {proposal_id} 在审批前已被修改（已升至 v{row['proposal_revision']}），请核对变更后再批",
                    proposal_id=proposal_id,
                    expected_sha256=expected_content_sha256,
                    current_sha256=current_sha,
                    diff=diff,
                )

            final_title = edited_title or str(row["title"])
            final_scope = edited_grant_scope or str(row["grant_scope"])
            final_payload = edited_payload if edited_payload is not None else current_payload
            self._validate_gated_payload(str(row["event_type"]), final_payload, conn=conn)
            final_rev = int(row["proposal_revision"]) + (1 if edited_payload is not None else 0)
            final_sha = proposal_content_sha256(
                event_type=str(row["event_type"]),
                title=final_title,
                grant_scope=final_scope,
                payload=final_payload,
            )

            now = utc_now()
            receipt = {
                "receipt_id": make_id("rcpt"),
                "proposal_id": proposal_id,
                "proposal_revision": final_rev,
                "content_sha256": final_sha,
                "grant_scope": final_scope,
                "approver_id": approver_id,
                "approved_at": now,
                "verification_source": verification_source,
            }
            signing_secret = get_or_create_approval_secret(self.root)
            receipt["signature"] = sign_approval_receipt(receipt, signing_secret)

            conn.execute(
                "UPDATE proposals SET title = ?, grant_scope = ?, proposal_revision = ?, "
                "content_sha256 = ?, payload_json = ?, status = 'approved', updated_at = ? "
                "WHERE proposal_id = ?",
                (final_title, final_scope, final_rev, final_sha, canonical_json(final_payload), now, proposal_id),
            )

            event_record = {
                "event_id": make_id("ev"),
                "idempotency_key": f"gated:{row['event_type']}:{final_sha}:{final_scope}",
                "event_type": str(row["event_type"]),
                "actor": approver_id,
                "occurred_at": now,
                "recorded_at": now,
                "payload": {**final_payload, "title": final_title, "grant_scope": final_scope},
                "parent_event_ids": [],
                "approval_receipt": receipt,
            }
            res = self._apply_event_in_tx(
                conn,
                event_record,
                persist_git_file=(self.profile.authority_mode == "git_main_authority"),
            )
            return {
                "status": "approved_and_committed",
                "proposal_id": proposal_id,
                "receipt": receipt,
                **res,
            }

    @staticmethod
    def _check_pending_revision(conn: sqlite3.Connection, proposal_id: str, expected: str | None) -> None:
        row = conn.execute("SELECT status, content_sha256 FROM proposals WHERE proposal_id = ?",
                           (proposal_id,)).fetchone()
        if not row or row["status"] not in ("pending", "deferred"):
            raise LedgerError("该决策已关闭或不存在，请刷新待审列表")
        if expected is not None and row["content_sha256"] != expected:
            raise LedgerError("决策内容已更新，请刷新后重新核对")

    def defer_proposal(self, *, proposal_id: str, role: str,
                       expected_content_sha256: str | None = None) -> dict[str, Any]:
        if role != "human_approver":
            raise PermissionDeniedError("仅人类审批通道可暂缓待审卡")
        with self._tx() as conn:
            self._check_pending_revision(conn, proposal_id, expected_content_sha256)
            conn.execute(
                "UPDATE proposals SET status = 'deferred', updated_at = ? WHERE proposal_id = ?",
                (utc_now(), proposal_id),
            )
        return {"status": "deferred", "proposal_id": proposal_id}

    def dismiss_proposal(self, *, proposal_id: str, role: str, reason: str = "仅为讨论",
                         expected_content_sha256: str | None = None) -> dict[str, Any]:
        if role != "human_approver":
            raise PermissionDeniedError("仅人类审批通道可丢弃待审卡")
        now = utc_now()
        with self._tx() as conn:
            self._check_pending_revision(conn, proposal_id, expected_content_sha256)
            row = conn.execute(
                "SELECT topic_key, content_sha256 FROM proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
            if row is None:
                raise LedgerError(f"未找到待审提议：{proposal_id}")
            conn.execute(
                "UPDATE proposals SET status = 'dismissed', updated_at = ? WHERE proposal_id = ?",
                (now, proposal_id),
            )
            conn.execute(
                "INSERT OR REPLACE INTO dismissed_fingerprints(fingerprint, topic_key, dismissed_at, reason) "
                "VALUES(?, ?, ?, ?)",
                (row["content_sha256"], row["topic_key"], now, reason),
            )
        return {"status": "dismissed", "proposal_id": proposal_id}

    @staticmethod
    def _resolve_registered_evidence_id(ref: str, ev_ids: set[str], logical_keys: set[str]) -> str | None:
        raw = (ref or "").strip()
        if not raw:
            return None
        if raw.startswith("ev://"):
            raw = raw[len("ev://"):]
        base = raw.split("@sha256:", 1)[0]
        if base in ev_ids or base in logical_keys:
            return base
        if "@v" in base:
            stem = base.rsplit("@v", 1)[0]
            if stem in ev_ids or stem in logical_keys:
                return stem
        return None

    def _check_claim_adjudication_prerequisites(
        self, payload: dict[str, Any], *, conn: sqlite3.Connection | None = None
    ) -> None:
        new_status = self.vocab.validate("claim_status", payload["new_status"])
        if new_status in ("citable", "citable_restricted"):
            claim_id = payload["claim_id"]
            query = (
                "SELECT c.claim_id, c.evidence_version, b.verification_status, b.dataset_ref, b.protocol_ref, "
                "b.summary_json, b.plan_id "
                "FROM claims c JOIN batches b ON c.batch_id = b.batch_id "
                "WHERE c.claim_id = ?"
            )
            if conn is not None:
                row = conn.execute(query, (claim_id,)).fetchone()
                ev_rows = conn.execute("SELECT evidence_id, logical_key FROM evidence").fetchall()
                meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM meta").fetchall()}
                plan_row = conn.execute(
                    "SELECT is_exploratory, dataset_ref, protocol_ref FROM plans WHERE plan_id = ?",
                    (row["plan_id"],),
                ).fetchone() if row else None
            else:
                with self._tx() as tx_conn:
                    row = tx_conn.execute(query, (claim_id,)).fetchone()
                    ev_rows = tx_conn.execute("SELECT evidence_id, logical_key FROM evidence").fetchall()
                    meta = {str(r["key"]): str(r["value"]) for r in tx_conn.execute("SELECT key, value FROM meta").fetchall()}
                    plan_row = tx_conn.execute(
                        "SELECT is_exploratory, dataset_ref, protocol_ref FROM plans WHERE plan_id = ?",
                        (row["plan_id"],),
                    ).fetchone() if row else None
            if row is None:
                raise PrerequisiteError(f"未找到待核准结论：{claim_id}", missing=["claim_exists"])
            if row["verification_status"] != "verified":
                raise PrerequisiteError(
                    f"结论 {claim_id} 所属批次工件尚未「校验通过」（当前：{row['verification_status']}），禁止晋升为可引用",
                    missing=["batch_verified"],
                )
            ev_ids = {str(r["evidence_id"]) for r in ev_rows}
            logical_keys = {str(r["logical_key"]) for r in ev_rows if r["logical_key"]}
            ev_ver = str(row["evidence_version"] or "")
            summary = json.loads(row["summary_json"] or "{}")
            requires_ev = bool(ev_ids)
            if requires_ev:
                has_ev = self._resolve_registered_evidence_id(ev_ver, ev_ids, logical_keys) is not None
                if not has_ev and isinstance(summary, dict):
                    for key in ("evidence_uris", "evidence_refs", "evidence"):
                        vals = summary.get(key)
                        if isinstance(vals, list):
                            for u in vals:
                                if isinstance(u, str) and self._resolve_registered_evidence_id(u, ev_ids, logical_keys) is not None:
                                    has_ev = True
                                    break
                        if has_ev:
                            break
                if not has_ev:
                    raise PrerequisiteError(
                        f"结论 {claim_id} 未关联任何已登记的真实证据（evidence_version={ev_ver!r}），禁止晋升为可引用",
                        missing=["registered_evidence"],
                    )
            if new_status == "citable":
                is_exp = bool(plan_row and int(plan_row["is_exploratory"]) == 1)
                if not is_exp:
                    active_ds = meta.get("active_dataset", "")
                    active_proto = meta.get("active_protocol", "")
                    b_ds = row["dataset_ref"] or ""
                    b_proto = row["protocol_ref"] or ""
                    unresolved_drifts: list[str] = []
                    if active_ds and b_ds != active_ds:
                        unresolved_drifts.append(f"dataset_ref({b_ds or '缺失'} != {active_ds})")
                    if active_proto and b_proto != active_proto:
                        unresolved_drifts.append(f"protocol_ref({b_proto or '缺失'} != {active_proto})")
                    if unresolved_drifts:
                        raise PrerequisiteError(
                            "该批次存在未批准口径漂移（" + "；".join(unresolved_drifts)
                            + "），禁止直接晋升为无限制正式口径 citable；请先批准版本切换，或改用 citable_restricted 并填写 boundary_note",
                            missing=["drift_resolved_or_restricted"],
                        )
            if new_status == "citable_restricted" and not payload.get("boundary_note"):
                raise PrerequisiteError(
                    "受限可引用结论必须填写强制解释边界说明（boundary_note）",
                    missing=["boundary_note"],
                )

    def check_run_refs(self, plan_id: str, dataset_ref: str | None, protocol_ref: str | None,
                       metric_name: str | None = None) -> dict[str, Any]:
        """Compare declarations only. Never grant execution, verification or citation."""
        with self._tx() as conn:
            plan = self._read_plan(conn, plan_id)
            meta = dict(conn.execute("SELECT key, value FROM meta"))
            seq = conn.execute("SELECT COALESCE(MAX(ledger_seq),0) FROM events").fetchone()[0]
            checked_at = utc_now()
        checks = {}
        flags = []
        for field, actual, fallback in (("dataset_ref", dataset_ref, "active_dataset"),
                                        ("protocol_ref", protocol_ref, "active_protocol")):
            target = (plan or {}).get(field)
            expected = target or meta.get(fallback) or None
            status = "unknown"
            if expected:
                if not actual:
                    flags.append(f"{field}_missing(expected:{expected})")
                elif actual != expected:
                    status = "fail"
                    flags.append(f"{field}_mismatch({actual}!={expected})")
                else:
                    status = "pass"
            checks[field] = dict(status=status, expected=expected, actual=actual,
                                 source="plan" if target else fallback if expected else None)
        metric_status = "not_applicable"
        if metric_name is not None:
            thresholds = (plan or {}).get("thresholds")
            metric_status = "unknown"
            if thresholds:
                warning = self._metric_warning(metric_name, thresholds)
                metric_status = "fail" if warning else "pass"
                flags.extend(warning)
        checks["metric_name"] = dict(status=metric_status, actual=metric_name, source="plan.thresholds")
        return dict(plan_id=plan_id, plan_status=plan["status"] if plan else None,
                    exploratory=bool(plan and plan["is_exploratory"]), ledger_seq=seq,
                    project_uuid=meta.get("project_uuid"), checked_at=checked_at,
                    scope="declared_inputs_only", checks=checks, drift_flags=flags)

    @staticmethod
    def _metric_warning(metric_name, thresholds):
        if thresholds and metric_name not in thresholds:
            return [f"unregistered_metric({metric_name} not in {sorted(thresholds.keys())})"]
        return []

    def record_batch(
        self,
        *,
        batch_id: str,
        plan_id: str,
        execution_status: str,
        verification_status: str,
        manifest_sha256: str,
        config_version: str = "v1",
        dataset_ref: str | None = None,
        protocol_ref: str | None = None,
        summary: dict[str, Any] | None = None,
        actor: str = "runner",
        check_prerun: bool = False,
    ) -> dict[str, Any]:
        """Record batch execution & verification status (deterministic, 0 LLM calls)."""
        if self.profile.profile_name == "personal-dev":
            validate_summary(summary)
        self.vocab.validate("execution_status", execution_status)
        self.vocab.validate("verification_status", verification_status)
        clean_digest = manifest_sha256.strip() if isinstance(manifest_sha256, str) else ""
        if not re.fullmatch(r"[0-9a-fA-F]{16,64}", clean_digest):
            raise PrerequisiteError(
                "批次入账前置缺失：manifest_sha256 必须为 16~64 位有效十六进制摘要",
                missing=["manifest_sha256"],
            )
        if check_prerun:
            self.check_prerun_gate(dataset_ref=dataset_ref, protocol_ref=protocol_ref)

        report = self.check_run_refs(plan_id, dataset_ref, protocol_ref)
        drift_flags = [] if report["exploratory"] else report["drift_flags"]

        merged_summary = dict(summary or {})
        if drift_flags:
            merged_summary["drift_flags"] = drift_flags

        res = self.commit_event(
            event_type="batch_recorded",
            actor=actor,
            payload={
                "batch_id": batch_id,
                "plan_id": plan_id,
                "execution_status": execution_status,
                "verification_status": verification_status,
                "config_version": config_version,
                "dataset_ref": dataset_ref,
                "protocol_ref": protocol_ref,
                "manifest_sha256": clean_digest.lower(),
                "summary": merged_summary,
            },
            idempotency_key=f"batch:{batch_id}:{execution_status}:{verification_status}:{clean_digest.lower()}",
        )
        if drift_flags:
            res["drift_flags"] = drift_flags
        return res

    def record_claim(
        self,
        *,
        pool_id: str,
        comparison_id: str,
        metric_name: str,
        evidence_version: str,
        batch_id: str,
        value_text: str,
        numeric_value: float | None = None,
        derived_from_claim_ids: list[str] | None = None,
        claim_id: str | None = None,
        base_ledger_seq: int | None = None,
        actor: str = "verifier",
        verify_evidence_exists: bool = False,
    ) -> dict[str, Any]:
        """Record a concrete Claim (always starts as 'unapproved').
        Detects scoped conflicts if another value exists for the same (pool, comparison, metric, batch)
        from a concurrent/older base_ledger_seq and isolates the conflict without blocking 08.
        """
        cid = claim_id or f"clm-{canonical_sha256([pool_id, comparison_id, metric_name, evidence_version, batch_id])[:10]}"
        existing_dict: dict[str, Any] | None = None
        with self._tx() as conn:
            batch_row = conn.execute("SELECT batch_id, plan_id FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
            if batch_row is None:
                raise PrerequisiteError(f"登记结论前置缺失：批次 {batch_id} 尚未入账", missing=["batch_recorded"])
            if verify_evidence_exists and evidence_version.startswith(("ev://", "ev-")):
                ev_rows = conn.execute("SELECT evidence_id, logical_key FROM evidence").fetchall()
                ev_ids = {str(r["evidence_id"]) for r in ev_rows}
                logical_keys = {str(r["logical_key"]) for r in ev_rows if r["logical_key"]}
                if self._resolve_registered_evidence_id(evidence_version, ev_ids, logical_keys) is None:
                    raise PrerequisiteError(
                        f"登记结论前置缺失：证据引用 {evidence_version!r} 尚未在账本登记（请先 upload_evidence）",
                        missing=["evidence_registered"],
                    )
            plan_for_metric = conn.execute(
                "SELECT is_exploratory, thresholds_json FROM plans WHERE plan_id = ?",
                (batch_row["plan_id"],),
            ).fetchone()

            # Check scoped conflict on same (pool, comparison, metric, batch) with differing value
            existing = conn.execute(
                "SELECT * FROM claims WHERE pool_id = ? AND comparison_id = ? AND metric_name = ? AND batch_id = ? "
                "AND status NOT IN ('superseded', 'revoked') LIMIT 1",
                (pool_id, comparison_id, metric_name, batch_id),
            ).fetchone()
            if existing is not None and existing["value_text"] != value_text:
                existing_dict = dict(existing)

        if existing_dict is not None:
            scope_key = f"claim:{pool_id}:{comparison_id}:{metric_name}"
            conflict_id = make_id("conf")
            return self.commit_event(
                event_type="conflict_opened",
                actor=actor,
                payload={
                    "conflict_id": conflict_id,
                    "scope_key": scope_key,
                    "target_type": "claim",
                    "target_id": str(existing_dict["claim_id"]),
                    "existing": {
                        "claim_id": str(existing_dict["claim_id"]),
                        "value_text": str(existing_dict["value_text"]),
                        "evidence_version": str(existing_dict["evidence_version"]),
                    },
                    "incoming": {
                        "claim_id": cid,
                        "value_text": value_text,
                        "evidence_version": evidence_version,
                        "actor": actor,
                        "base_ledger_seq": base_ledger_seq,
                    },
                },
                idempotency_key=f"conflict:{scope_key}:{existing_dict['value_text']}!={value_text}",
            )

        res = self.commit_event(
            event_type="claim_recorded",
            actor=actor,
            payload={
                "claim_id": cid,
                "pool_id": pool_id,
                "comparison_id": comparison_id,
                "metric_name": metric_name,
                "evidence_version": evidence_version,
                "batch_id": batch_id,
                "value_text": value_text,
                "numeric_value": numeric_value,
                "status": "unapproved",
                "boundary_note": "",
                "derived_from_claim_ids": derived_from_claim_ids or [],
            },
            idempotency_key=f"claim:{cid}:{value_text}",
        )

        # Deterministic threshold check (NEVER labels 'method invalid' — neutral pending review only)
        threshold_notices = self._check_claim_threshold(cid, batch_id, metric_name, numeric_value)
        metric_drift: list[str] = []
        if plan_for_metric is not None and int(plan_for_metric["is_exploratory"]) == 0:
            th_dict = json.loads(plan_for_metric["thresholds_json"] or "{}")
            metric_drift = self._metric_warning(metric_name, th_dict)
        out = {**res, "claim_id": cid, "threshold_notices": threshold_notices}
        if metric_drift:
            out["drift_flags"] = metric_drift
        return out

    def _check_claim_threshold(
        self,
        claim_id: str,
        batch_id: str,
        metric_name: str,
        numeric_value: float | None,
    ) -> list[dict[str, Any]]:
        if numeric_value is None:
            return []
        with self._tx() as conn:
            row = conn.execute(
                "SELECT p.is_exploratory, p.thresholds_json "
                "FROM batches b JOIN plans p ON b.plan_id = p.plan_id "
                "WHERE b.batch_id = ?",
                (batch_id,),
            ).fetchone()
        if row is None or int(row["is_exploratory"]) == 1:
            return []
        thresholds = json.loads(row["thresholds_json"])
        if metric_name not in thresholds:
            return []
        rule = thresholds[metric_name]
        min_val = rule.get("min") if isinstance(rule, dict) else float(rule)
        if min_val is not None and numeric_value < float(min_val):
            fail_id = f"fail-thr-{claim_id}"
            self.commit_event(
                event_type="failure_recorded",
                actor="verifier",
                payload={
                    "failure_id": fail_id,
                    "batch_id": batch_id,
                    "claim_id": claim_id,
                    "failure_kind": "below_threshold_pending_review",
                    "summary": (
                        f"指标 {metric_name} 实测值 {numeric_value} 低于预登记门槛 {min_val}"
                        "（仅记录数值未达标，尚未定性根因，严禁直接解读为方法无效）"
                    ),
                    "attribution_status": "uninvestigated",
                    "root_cause": "",
                },
                idempotency_key=f"threshold:{fail_id}:{numeric_value}<{min_val}",
            )
            return [{"failure_id": fail_id, "failure_kind": "below_threshold_pending_review"}]
        return []

    # ------------------------------------------------------------------
    # Query Helpers for Renderers, Exporter, Hooks & MCP
    # ------------------------------------------------------------------

    def read_event_prefix(self, at_seq: int | None = None) -> tuple[str, list[dict[str, Any]]]:
        """Read one consistent history prefix without loading current projections or proposals."""
        with self._tx() as conn:
            sql = "SELECT ledger_seq, event_id, event_type, actor, occurred_at, recorded_at, " \
                  "payload_json, approval_receipt_id FROM events"
            args = () if at_seq is None else (max(0, at_seq),)
            if args:
                sql += " WHERE ledger_seq <= ?"
            rows = conn.execute(sql + " ORDER BY ledger_seq", args)
            return self._get_meta(conn, "project_uuid"), [dict(row) for row in rows]

    def fetch_progress_state(self, *, include_discussions: bool = True) -> dict[str, Any]:
        """Load only the rows used by the current progress view, at one ledger sequence."""
        with self._tx() as conn:
            return self._progress_state(conn, include_discussions=include_discussions)

    def _progress_state(self, conn: sqlite3.Connection, *, include_discussions: bool) -> dict[str, Any]:
        meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM meta").fetchall()}
        seq = int(conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) AS s FROM events").fetchone()["s"])
        meta["ledger_seq"] = seq
        return {
            "meta": meta,
            "discussions": self._discussions(conn) if include_discussions else [],
            "plans": [dict(r) for r in conn.execute("SELECT * FROM plans ORDER BY plan_id ASC").fetchall()],
            "batches": [dict(r) for r in conn.execute("SELECT * FROM batches ORDER BY recorded_at ASC, batch_id ASC").fetchall()],
            "claims": [dict(r) for r in conn.execute("SELECT * FROM claims ORDER BY pool_id, comparison_id, metric_name, claim_id").fetchall()],
            "conflicts": [dict(r) for r in conn.execute("SELECT * FROM conflicts ORDER BY created_at ASC, conflict_id ASC").fetchall()],
            "proposals": [dict(r) for r in conn.execute("SELECT * FROM proposals ORDER BY updated_at ASC, proposal_id ASC").fetchall()],
        }

    def readback_snapshot(self, batch_ids):
        """Read committed batch rows and public linked evidence at one sequence."""
        batches, evidence = {}, {}
        with self._tx() as conn:
            seq = conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) FROM events").fetchone()[0]
            keys = list(batch_ids)
            refs = set()
            for start in range(0, len(keys), 500):
                group = keys[start:start + 500]
                params = ",".join("?" for _ in group)
                for row in conn.execute(
                    "SELECT batch_id, plan_id, execution_status, verification_status, config_version, "
                    f"manifest_sha256, summary_json FROM batches WHERE batch_id IN ({params})", group,
                ):
                    batches[row["batch_id"]] = dict(row)
                    summary = json.loads(row["summary_json"])
                    links = summary.get("evidence_uris", []) if isinstance(summary, dict) else None
                    if not isinstance(links, list) or not all(isinstance(uri, str) for uri in links):
                        raise ValueError("Invalid stored evidence links")
                    refs.update(uri.removeprefix("ev://") for uri in links)
            if len(batches) != len(keys):
                raise ValueError("Missing batch during readback")
            ids = sorted(refs)
            for start in range(0, len(ids), 500):
                group = ids[start:start + 500]
                params = ",".join("?" for _ in group)
                for ev in conn.execute(
                    "SELECT uri, evidence_id, logical_key, sha256, availability, store_rel_path FROM evidence "
                    f"WHERE visibility='public' AND evidence_id IN ({params})", group,
                ):
                    evidence[ev["uri"]] = dict(ev)
        return seq, batches, evidence

    def visible_evidence_page(self, allowed, key, offset, limit):
        """Filter before counting. Keep the count and page in a single snapshot."""
        params = list(allowed)
        where = "visibility IN (" + ",".join("?" for _ in params) + ")"
        if key is not None:
            where += " AND evidence_id = ?"
            params.append(key)
        with self._tx() as conn:
            total = conn.execute("SELECT COUNT(*) FROM evidence WHERE " + where, params).fetchone()[0]
            rows = conn.execute("SELECT * FROM evidence WHERE " + where +
                                " ORDER BY evidence_id LIMIT ? OFFSET ?", [*params, limit, offset])
            seq = conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) FROM events").fetchone()[0]
            return seq, total, [dict(row) for row in rows]

    def fetch_all_state(self) -> dict[str, Any]:
        with self._tx() as conn:
            return {
                **self._progress_state(conn, include_discussions=True),
                "events": [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY ledger_seq ASC").fetchall()],
                "failures": [dict(r) for r in conn.execute("SELECT * FROM failures ORDER BY recorded_at ASC, failure_id ASC").fetchall()],
                "decisions": [dict(r) for r in conn.execute("SELECT * FROM decisions ORDER BY recorded_at ASC, decision_id ASC").fetchall()],
                "evidence": [dict(r) for r in conn.execute("SELECT * FROM evidence ORDER BY evidence_id ASC").fetchall()],
                "history_entries": [dict(r) for r in conn.execute("SELECT * FROM history_entries ORDER BY recorded_at ASC, entry_id ASC").fetchall()],
            }
