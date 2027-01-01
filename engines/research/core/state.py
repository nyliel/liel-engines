"""Durable SQLite WAL-mode state store for Liel Research Engine."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterator, Optional

from .invariants import assert_cancelled_never_auto_resumes
from .models import RunStatus, TaskStatus, utc_now_iso


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    objective TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT 'default',
    status TEXT NOT NULL,
    intensity INTEGER NOT NULL,
    completion_state TEXT,
    current_stage TEXT NOT NULL DEFAULT 'Initialising',
    progress_percent REAL,
    completed_milestones INTEGER NOT NULL DEFAULT 0,
    total_milestones INTEGER NOT NULL DEFAULT 0,
    execution_mode TEXT NOT NULL DEFAULT 'simulated',
    policy_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contracts (
    contract_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (contract_id, version),
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    title TEXT NOT NULL,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    reasoning_effort TEXT NOT NULL,
    status TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    blind_isolation INTEGER NOT NULL DEFAULT 1,
    estimated_units REAL NOT NULL DEFAULT 0.0,
    actual_units REAL NOT NULL DEFAULT 0.0,
    progress_percent REAL,
    execution_mode TEXT NOT NULL DEFAULT 'simulated',
    error TEXT,
    result_json TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS leases (
    task_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    acquired_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reservations (
    reservation_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    reserved_units REAL NOT NULL,
    committed_units REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS claim_sources (
    claim_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    PRIMARY KEY (claim_id, source_id, relation)
);

CREATE TABLE IF NOT EXISTS assumptions (
    assumption_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contradictions (
    contradiction_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dependency_edges (
    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    upstream_id TEXT NOT NULL,
    downstream_id TEXT NOT NULL,
    relation TEXT NOT NULL DEFAULT 'supports',
    UNIQUE (run_id, upstream_id, downstream_id, relation)
);

CREATE TABLE IF NOT EXISTS correction_history (
    correction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    previous_state TEXT,
    new_state TEXT,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    checkpoint_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_entries (
    entry_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    project TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    claim_status TEXT NOT NULL,
    contains_confidential INTEGER NOT NULL DEFAULT 0,
    negative_knowledge INTEGER NOT NULL DEFAULT 0,
    fresh_until TEXT,
    invalidated INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    timezone TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS performance_observations (
    obs_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    provider TEXT NOT NULL,
    model_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    latency_ms REAL,
    success INTEGER NOT NULL,
    error_kind TEXT,
    estimated_units REAL,
    execution_mode TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS methodology_versions (
    version_id TEXT PRIMARY KEY,
    version_number INTEGER NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    approved_by TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exhausted_sources (
    run_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    new_info_available INTEGER NOT NULL DEFAULT 0,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (run_id, source_id)
);

CREATE TABLE IF NOT EXISTS research_cache (
    cache_key TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_omissions (
    omission_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    project TEXT NOT NULL,
    description TEXT NOT NULL,
    discipline TEXT NOT NULL,
    classification TEXT NOT NULL,
    missing_lens TEXT NOT NULL DEFAULT '',
    root_cause TEXT NOT NULL DEFAULT '',
    proposal_id TEXT,
    created_at TEXT NOT NULL
);
"""


class StateStore:
    """Thread-safe local SQLite WAL store for durable state, leases, and budgets."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            self.db_path,
            timeout=10.0,
            isolation_level=None,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._configure()
        self._init_schema()

    def _configure(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA busy_timeout = 5000;")
            if self.db_path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL;")
                self._conn.execute("PRAGMA synchronous = NORMAL;")

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "StateStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Atomic write transaction using BEGIN IMMEDIATE for concurrency safety."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE;")
            try:
                yield self._conn
                self._conn.execute("COMMIT;")
            except Exception:
                self._conn.execute("ROLLBACK;")
                raise

    def log_audit(
        self,
        event_type: str,
        actor: str,
        details: dict[str, Any],
        run_id: Optional[str] = None,
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO audit_log (run_id, event_type, actor, details_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (run_id, event_type, actor, json.dumps(details, default=str), utc_now_iso()),
            )

    def get_audit_log(self, run_id: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            if run_id is not None:
                rows = self._conn.execute(
                    "SELECT * FROM audit_log WHERE run_id = ? ORDER BY event_id DESC LIMIT ?",
                    (run_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM audit_log ORDER BY event_id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["details"] = json.loads(d.pop("details_json"))
            out.append(d)
        return out

    def create_run(
        self,
        run_id: str,
        objective: str,
        project: str,
        intensity: int,
        policy: dict[str, Any],
        execution_mode: str = "simulated",
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, objective, project, status, intensity, current_stage,
                    execution_mode, policy_json, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    objective,
                    project,
                    RunStatus.QUEUED.value,
                    int(intensity),
                    "Initialising",
                    execution_mode,
                    json.dumps(policy),
                    json.dumps(metadata or {}),
                    now,
                    now,
                ),
            )

    def update_run(self, run_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "intensity",
            "completion_state",
            "current_stage",
            "progress_percent",
            "completed_milestones",
            "total_milestones",
            "execution_mode",
            "metadata_json",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return
        updates["updated_at"] = utc_now_iso()
        cols = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [run_id]
        with self.transaction() as conn:
            conn.execute(f"UPDATE runs SET {cols} WHERE run_id = ?", params)

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["policy"] = json.loads(d.pop("policy_json"))
        d["metadata"] = json.loads(d.pop("metadata_json"))
        return d

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT run_id, objective, project, status, intensity, completion_state, current_stage, progress_percent, execution_mode, created_at, updated_at FROM runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save_contract(self, contract_id: str, run_id: str, version: int, payload: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO contracts (contract_id, run_id, version, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (contract_id, run_id, version, json.dumps(payload), utc_now_iso()),
            )

    def get_latest_contract(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM contracts WHERE run_id = ? ORDER BY version DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def upsert_task(self, task_data: dict[str, Any]) -> bool:
        """Insert a task idempotently. Returns True if newly inserted, False if duplicate key."""
        now = utc_now_iso()
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT task_id FROM tasks WHERE idempotency_key = ?",
                (task_data["idempotency_key"],),
            ).fetchone()
            if existing:
                return False
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, run_id, role_id, title, provider, model_id, reasoning_effort,
                    status, idempotency_key, depends_on_json, blind_isolation,
                    estimated_units, actual_units, progress_percent, execution_mode,
                    error, result_json, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_data["task_id"],
                    task_data["run_id"],
                    task_data["role_id"],
                    task_data["title"],
                    task_data["provider"],
                    task_data["model_id"],
                    task_data.get("reasoning_effort", "medium"),
                    task_data.get("status", TaskStatus.QUEUED.value),
                    task_data["idempotency_key"],
                    json.dumps(task_data.get("depends_on", [])),
                    1 if task_data.get("blind_isolation", True) else 0,
                    float(task_data.get("estimated_units", 0.0)),
                    float(task_data.get("actual_units", 0.0)),
                    task_data.get("progress_percent"),
                    task_data.get("execution_mode", "simulated"),
                    task_data.get("error"),
                    json.dumps(task_data["result"]) if task_data.get("result") is not None else None,
                    json.dumps(task_data.get("metadata", {})),
                    now,
                    now,
                ),
            )
            return True

    def update_task(self, task_id: str, **fields: Any) -> None:
        allowed = {
            "status",
            "actual_units",
            "progress_percent",
            "error",
            "result_json",
            "execution_mode",
            "model_id",
            "provider",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if "result" in fields:
            updates["result_json"] = json.dumps(fields["result"]) if fields["result"] is not None else None
        if not updates:
            return
        updates["updated_at"] = utc_now_iso()
        cols = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [task_id]
        with self.transaction() as conn:
            conn.execute(f"UPDATE tasks SET {cols} WHERE task_id = ?", params)

    def get_tasks(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tasks WHERE run_id = ? ORDER BY created_at ASC, task_id ASC",
                (run_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["depends_on"] = json.loads(d.pop("depends_on_json"))
            d["result"] = json.loads(d["result_json"]) if d.get("result_json") else None
            d.pop("result_json", None)
            d["metadata"] = json.loads(d.pop("metadata_json"))
            d["blind_isolation"] = bool(d["blind_isolation"])
            out.append(d)
        return out

    def acquire_lease(self, task_id: str, owner_id: str, ttl_seconds: float = 120.0) -> bool:
        """Atomically acquire an execution lease if unleased or expired."""
        now = time.time()
        with self.transaction() as conn:
            row = conn.execute("SELECT owner_id, expires_at FROM leases WHERE task_id = ?", (task_id,)).fetchone()
            if row and row["expires_at"] > now and row["owner_id"] != owner_id:
                return False
            conn.execute(
                "INSERT OR REPLACE INTO leases (task_id, owner_id, acquired_at, expires_at) VALUES (?, ?, ?, ?)",
                (task_id, owner_id, now, now + ttl_seconds),
            )
            return True

    def release_lease(self, task_id: str, owner_id: Optional[str] = None) -> None:
        with self.transaction() as conn:
            if owner_id:
                conn.execute("DELETE FROM leases WHERE task_id = ? AND owner_id = ?", (task_id, owner_id))
            else:
                conn.execute("DELETE FROM leases WHERE task_id = ?", (task_id,))

    def reserve_budget(
        self,
        reservation_id: str,
        run_id: str,
        task_id: str,
        provider: str,
        amount: float,
        max_units: float,
    ) -> bool:
        """Atomically reserve budget units inside BEGIN IMMEDIATE transaction."""
        now = utc_now_iso()
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(
                    CASE status
                        WHEN 'reserved' THEN reserved_units
                        WHEN 'committed' THEN committed_units
                        ELSE 0.0
                    END
                ), 0.0) AS used
                FROM reservations WHERE run_id = ?
                """,
                (run_id,),
            ).fetchone()
            used = float(row["used"])
            if used + amount > max_units + 1e-9:
                return False
            conn.execute(
                """
                INSERT INTO reservations (
                    reservation_id, run_id, task_id, provider,
                    reserved_units, committed_units, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 0.0, 'reserved', ?, ?)
                """,
                (reservation_id, run_id, task_id, provider, float(amount), now, now),
            )
            return True

    def commit_reservation(self, reservation_id: str, actual_units: float) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE reservations SET status = 'committed', committed_units = ?, updated_at = ? WHERE reservation_id = ?",
                (float(actual_units), utc_now_iso(), reservation_id),
            )

    def release_reservation(self, reservation_id: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE reservations SET status = 'released', updated_at = ? WHERE reservation_id = ?",
                (utc_now_iso(), reservation_id),
            )

    def get_budget_summary(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT provider, status, SUM(reserved_units) AS reserved, SUM(committed_units) AS committed FROM reservations WHERE run_id = ? GROUP BY provider, status",
                (run_id,),
            ).fetchall()
        by_provider: dict[str, dict[str, float]] = {}
        total_reserved = 0.0
        total_committed = 0.0
        for r in rows:
            p = r["provider"]
            by_provider.setdefault(p, {"reserved_active": 0.0, "committed": 0.0})
            if r["status"] == "reserved":
                val = float(r["reserved"] or 0.0)
                by_provider[p]["reserved_active"] += val
                total_reserved += val
            elif r["status"] == "committed":
                val = float(r["committed"] or 0.0)
                by_provider[p]["committed"] += val
                total_committed += val
        return {
            "total_reserved_active": round(total_reserved, 4),
            "total_committed": round(total_committed, 4),
            "total_allocated": round(total_reserved + total_committed, 4),
            "by_provider": by_provider,
        }

    def save_checkpoint(self, run_id: str, stage_name: str, state: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO checkpoints (run_id, stage_name, state_json, created_at) VALUES (?, ?, ?, ?)",
                (run_id, stage_name, json.dumps(state, default=str), utc_now_iso()),
            )

    def get_latest_checkpoint(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT stage_name, state_json, created_at FROM checkpoints WHERE run_id = ? ORDER BY checkpoint_id DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "stage_name": row["stage_name"],
            "state": json.loads(row["state_json"]),
            "created_at": row["created_at"],
        }

    def reconcile_recovery(self, run_id: str) -> dict[str, Any]:
        """Reclaim expired leases and mark orphaned running tasks failed after crash."""
        run = self.get_run(run_id)
        if not run:
            raise KeyError(f"Run '{run_id}' not found.")
        assert_cancelled_never_auto_resumes(RunStatus(run["status"]), explicit_new_run=False)
        now = time.time()
        reclaimed: list[str] = []
        with self.transaction() as conn:
            expired = conn.execute("SELECT task_id FROM leases WHERE expires_at <= ?", (now,)).fetchall()
            for r in expired:
                conn.execute("DELETE FROM leases WHERE task_id = ?", (r["task_id"],))
                reclaimed.append(r["task_id"])
            orphaned = conn.execute(
                "SELECT task_id FROM tasks WHERE run_id = ? AND status = ?",
                (run_id, TaskStatus.RUNNING.value),
            ).fetchall()
            orphaned_ids = [r["task_id"] for r in orphaned]
            for tid in orphaned_ids:
                conn.execute(
                    "UPDATE tasks SET status = ?, error = ?, updated_at = ? WHERE task_id = ?",
                    (TaskStatus.FAILED.value, "interrupted_session_recovered", utc_now_iso(), tid),
                )
        return {"run_id": run_id, "reclaimed_leases": reclaimed, "orphaned_tasks_marked_failed": orphaned_ids}

    def integrity_check(self) -> tuple[bool, str]:
        with self._lock:
            row = self._conn.execute("PRAGMA integrity_check;").fetchone()
        msg = str(row[0]) if row else "unknown"
        return (msg.lower() == "ok"), msg

    def backup_to(self, target_path: str | Path) -> Path:
        dst = Path(target_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dst))
            try:
                self._conn.backup(target)
            finally:
                target.close()
        return dst

    def restore_from(self, source_path: str | Path) -> None:
        src = sqlite3.connect(str(source_path))
        try:
            with self._lock:
                src.backup(self._conn)
        finally:
            src.close()

    def record_user_omission(
        self,
        *,
        omission_id: str,
        run_id: str,
        project: str,
        description: str,
        discipline: str,
        classification: str,
        missing_lens: str = "",
        root_cause: str = "",
        proposal_id: Optional[str] = None,
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO user_omissions (
                    omission_id, run_id, project, description, discipline,
                    classification, missing_lens, root_cause, proposal_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    omission_id, run_id, project, description, discipline,
                    classification, missing_lens, root_cause, proposal_id, utc_now_iso(),
                ),
            )

    def list_user_omissions(
        self,
        *,
        project: Optional[str] = None,
        classification: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM user_omissions WHERE 1=1"
        params: list[Any] = []
        if project is not None:
            query += " AND project = ?"
            params.append(project)
        if classification is not None:
            query += " AND classification = ?"
            params.append(classification)
        query += " ORDER BY created_at DESC"
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
