"""SQLite single-transaction ledger engine (V2.1 Implementation Contract)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from .errors import (
    AuthorityModeError,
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

        with self._tx() as conn:
            self._set_meta(conn, "schema_version", "2.1.0")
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
        return conn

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

    def rebuild_from_git_events(self) -> dict[str, Any]:
        """Deterministically rebuild SQLite from immutable .research-lab/events/*.json files."""
        if self.profile.authority_mode != "git_main_authority":
            raise AuthorityModeError(
                "仅 git_main_authority 模式允许从 events/ 文本事件包重建 SQLite"
            )
        event_files = sorted(self.events_dir.glob("*.json"))
        if not event_files:
            raise LedgerError("events/ 目录为空，无法重建台账")

        events = [json.loads(p.read_text(encoding="utf-8")) for p in event_files]
        # Deterministic causal topological sort (respecting parent_event_ids, tie-break by occurred_at, event_id)
        by_id = {e["event_id"]: e for e in events}
        in_degree: dict[str, int] = {eid: 0 for eid in by_id}
        children: dict[str, list[str]] = {eid: [] for eid in by_id}
        for e in events:
            eid = e["event_id"]
            for pid in e.get("parent_event_ids", []):
                if pid in by_id:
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
        events = ordered if len(ordered) == len(events) else sorted(events, key=lambda e: (e["occurred_at"], e["event_id"]))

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

        return {"rebuilt_events": len(events), "ledger_seq": self.get_ledger_seq()}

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
            result = self._apply_event_in_tx(
                conn,
                ev_record,
                persist_git_file=(self.profile.authority_mode == "git_main_authority"),
                _inject_failure=_inject_failure,
            )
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
            conn.execute(
                "INSERT OR REPLACE INTO evidence(evidence_id, uri, sha256, size_bytes, visibility, "
                "availability, source_host, summary_json, rel_path, store_rel_path, registered_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    p["evidence_id"],
                    p["uri"],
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
                canonical_json(p.get("summary", {})),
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
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?) "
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
                p.get("status", "unapproved"),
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
        actor: str = "agent",
    ) -> dict[str, Any]:
        """Free-edit upsert for DRAFT plans in 04. Refuses overwriting frozen plans."""
        with self._tx() as conn:
            row = conn.execute("SELECT status FROM plans WHERE plan_id = ?", (plan_id,)).fetchone()
            if row and row["status"] != "draft":
                raise PrerequisiteError(
                    f"方案 {plan_id} 当前状态为「{self.vocab.label('plan_status', row['status'])}」，"
                    "禁止原地覆写；请分叉新版本并通过定稿审批",
                    missing=["fork_new_plan_version"],
                )
        return self.commit_event(
            event_type="plan_draft_upserted",
            actor=actor,
            payload={
                "plan_id": plan_id,
                "title": title,
                "dataset_ref": dataset_ref,
                "protocol_ref": protocol_ref,
                "thresholds": thresholds or {},
                "is_exploratory": is_exploratory,
                "notes": notes,
            },
            idempotency_key=f"draft:{plan_id}:{canonical_sha256({'t': title, 'd': dataset_ref, 'p': protocol_ref, 'th': thresholds, 'n': notes, 'e': is_exploratory})}",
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
        - Path A: verifiable matching receipt (or existing matching receipt) -> direct sync commit (0 re-approval)
        - Path B: no verifiable matching receipt -> upsert pending proposal by topic_key (updates existing card)
        """
        self.vocab.validate("gated_event_type", event_type)
        if event_type == "approve_experiment_plan":
            self.check_plan_freeze_prerequisites(payload)
        if event_type == "adjudicate_claim_status":
            self._check_claim_adjudication_prerequisites(payload)

        content_sha = proposal_content_sha256(
            event_type=event_type, title=title, grant_scope=grant_scope, payload=payload
        )

        # Path A1: explicit verifiable approval receipt matches current content hash & grant scope
        if approval_receipt is not None:
            if not approval_receipt.get("verification_source") or not approval_receipt.get("approver_id"):
                raise PermissionDeniedError("审批凭据缺少可验证批准来源，请走独立审批入口")
            if (
                approval_receipt.get("content_sha256") != content_sha
                or approval_receipt.get("grant_scope") != grant_scope
            ):
                raise ProposalStaleError(
                    "提交的授权凭据与当前内容哈希或授权范围不匹配",
                    proposal_id=str(approval_receipt.get("proposal_id", "")),
                    expected_sha256=str(approval_receipt.get("content_sha256", "")),
                    current_sha256=content_sha,
                    diff={"content_sha256": {"approved": approval_receipt.get("content_sha256"), "current": content_sha}},
                )
            committed = self.commit_event(
                event_type=event_type,
                actor=actor,
                payload={**payload, "title": title, "grant_scope": grant_scope},
                idempotency_key=f"gated:{event_type}:{content_sha}:{grant_scope}",
                approval_receipt=approval_receipt,
            )
            return {"mode": "direct_sync_committed", "content_sha256": content_sha, **committed}

        # Path A2: reuse existing matching receipt from ledger (zero duplicate approval!)
        with self._tx() as conn:
            existing_receipt = conn.execute(
                "SELECT * FROM approval_receipts WHERE content_sha256 = ? AND grant_scope = ? LIMIT 1",
                (content_sha, grant_scope),
            ).fetchone()
        if existing_receipt is not None:
            receipt_dict = dict(existing_receipt)
            committed = self.commit_event(
                event_type=event_type,
                actor=actor,
                payload={**payload, "title": title, "grant_scope": grant_scope},
                idempotency_key=f"gated:{event_type}:{content_sha}:{grant_scope}",
                approval_receipt=receipt_dict,
            )
            return {
                "mode": "reused_existing_approval",
                "reused_receipt_id": receipt_dict["receipt_id"],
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

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?", (proposal_id,)
            ).fetchone()
            if row is None:
                raise LedgerError(f"未找到待审提议：{proposal_id}")
            if row["status"] == "approved":
                return {"status": "already_approved", "proposal_id": proposal_id}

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
                "signature": canonical_sha256(
                    {
                        "proposal_id": proposal_id,
                        "content_sha256": final_sha,
                        "grant_scope": final_scope,
                        "approver_id": approver_id,
                        "verification_source": verification_source,
                    }
                ),
            }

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

    def defer_proposal(self, *, proposal_id: str, role: str) -> dict[str, Any]:
        if role != "human_approver":
            raise PermissionDeniedError("仅人类审批通道可暂缓待审卡")
        with self._tx() as conn:
            conn.execute(
                "UPDATE proposals SET status = 'deferred', updated_at = ? WHERE proposal_id = ?",
                (utc_now(), proposal_id),
            )
        return {"status": "deferred", "proposal_id": proposal_id}

    def dismiss_proposal(self, *, proposal_id: str, role: str, reason: str = "仅为讨论") -> dict[str, Any]:
        if role != "human_approver":
            raise PermissionDeniedError("仅人类审批通道可丢弃待审卡")
        now = utc_now()
        with self._tx() as conn:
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

    def _check_claim_adjudication_prerequisites(self, payload: dict[str, Any]) -> None:
        new_status = self.vocab.validate("claim_status", payload["new_status"])
        if new_status in ("citable", "citable_restricted"):
            claim_id = payload["claim_id"]
            with self._tx() as conn:
                row = conn.execute(
                    "SELECT c.claim_id, b.verification_status "
                    "FROM claims c JOIN batches b ON c.batch_id = b.batch_id "
                    "WHERE c.claim_id = ?",
                    (claim_id,),
                ).fetchone()
            if row is None:
                raise PrerequisiteError(f"未找到待核准结论：{claim_id}", missing=["claim_exists"])
            if row["verification_status"] != "verified":
                raise PrerequisiteError(
                    f"结论 {claim_id} 所属批次工件尚未「校验通过」（当前：{row['verification_status']}），禁止晋升为可引用",
                    missing=["batch_verified"],
                )
            if new_status == "citable_restricted" and not payload.get("boundary_note"):
                raise PrerequisiteError(
                    "受限可引用结论必须填写强制解释边界说明（boundary_note）",
                    missing=["boundary_note"],
                )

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
        self.vocab.validate("execution_status", execution_status)
        self.vocab.validate("verification_status", verification_status)
        if not manifest_sha256 or len(manifest_sha256.strip()) < 8:
            raise PrerequisiteError(
                "批次入账前置缺失：缺少有效工件指纹（manifest_sha256）",
                missing=["manifest_sha256"],
            )
        if check_prerun:
            self.check_prerun_gate(dataset_ref=dataset_ref, protocol_ref=protocol_ref)

        return self.commit_event(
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
                "manifest_sha256": manifest_sha256.strip(),
                "summary": summary or {},
            },
            idempotency_key=f"batch:{batch_id}:{execution_status}:{verification_status}:{manifest_sha256.strip()}",
        )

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
        return {**res, "claim_id": cid, "threshold_notices": threshold_notices}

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

    def fetch_all_state(self) -> dict[str, Any]:
        with self._tx() as conn:
            meta = {str(r["key"]): str(r["value"]) for r in conn.execute("SELECT key, value FROM meta").fetchall()}
            seq = int(conn.execute("SELECT COALESCE(MAX(ledger_seq), 0) AS s FROM events").fetchone()["s"])
            meta["ledger_seq"] = seq
            return {
                "meta": meta,
                "events": [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY ledger_seq ASC").fetchall()],
                "plans": [dict(r) for r in conn.execute("SELECT * FROM plans ORDER BY plan_id ASC").fetchall()],
                "batches": [dict(r) for r in conn.execute("SELECT * FROM batches ORDER BY recorded_at ASC, batch_id ASC").fetchall()],
                "claims": [dict(r) for r in conn.execute("SELECT * FROM claims ORDER BY pool_id, comparison_id, metric_name, claim_id").fetchall()],
                "failures": [dict(r) for r in conn.execute("SELECT * FROM failures ORDER BY recorded_at ASC, failure_id ASC").fetchall()],
                "decisions": [dict(r) for r in conn.execute("SELECT * FROM decisions ORDER BY recorded_at ASC, decision_id ASC").fetchall()],
                "conflicts": [dict(r) for r in conn.execute("SELECT * FROM conflicts ORDER BY created_at ASC, conflict_id ASC").fetchall()],
                "evidence": [dict(r) for r in conn.execute("SELECT * FROM evidence ORDER BY evidence_id ASC").fetchall()],
                "proposals": [dict(r) for r in conn.execute("SELECT * FROM proposals ORDER BY updated_at ASC, proposal_id ASC").fetchall()],
                "history_entries": [dict(r) for r in conn.execute("SELECT * FROM history_entries ORDER BY recorded_at ASC, entry_id ASC").fetchall()],
            }
