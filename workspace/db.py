"""Small thread-safe SQLite repository shared by FastAPI and the worker process."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    batch_id TEXT,
    parent_id TEXT,
    ticker TEXT NOT NULL,
    as_of TEXT NOT NULL,
    status TEXT NOT NULL,
    config_json TEXT NOT NULL,
    research_config_json TEXT NOT NULL DEFAULT '{}',
    artifact_dir TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    duration_seconds REAL,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    imported INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_status_created ON runs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_runs_batch ON runs(batch_id);
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id, event_id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS templates (
    template_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
    config_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedules (
    schedule_id TEXT PRIMARY KEY, name TEXT NOT NULL, config_json TEXT NOT NULL,
    frequency TEXT NOT NULL, time TEXT NOT NULL, timezone TEXT NOT NULL,
    interval_days INTEGER, weekday INTEGER, day_of_month INTEGER, start_date TEXT,
    enabled INTEGER NOT NULL, last_run TEXT, next_run TEXT,
    last_error TEXT, last_error_at TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_due ON schedules(enabled, next_run);
CREATE TABLE IF NOT EXISTS copilot_sessions (
    run_id TEXT NOT NULL, session_id TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY(run_id, session_id), FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS copilot_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, session_id TEXT NOT NULL,
    role TEXT NOT NULL, content TEXT NOT NULL, tool_json TEXT, created_at TEXT NOT NULL,
    FOREIGN KEY(run_id, session_id) REFERENCES copilot_sessions(run_id, session_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON copilot_messages(run_id, session_id, message_id);
"""


class Database:
    """One connection per thread, plus a lock for coherent read/modify/write operations."""

    def __init__(self, path: str | Path):
        self.path = str(Path(path).resolve())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._lock = threading.RLock()
        self._connections: set[sqlite3.Connection] = set()
        self._closed = False
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            schedule_columns = {row["name"] for row in conn.execute("PRAGMA table_info(schedules)")}
            for column in ("last_error", "last_error_at"):
                if column not in schedule_columns:
                    conn.execute(f"ALTER TABLE schedules ADD COLUMN {column} TEXT")

    def connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "connection", None)
        if conn is None:
            if self._closed:
                raise RuntimeError("Database is closed")
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.connection = conn
            self._connections.add(conn)
        return conn

    def close(self) -> None:
        """Close every worker-thread connection during FastAPI shutdown (Windows included)."""
        with self._lock:
            self._closed = True
            for conn in list(self._connections):
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._connections.clear()
            self._local.connection = None

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        with self._lock:
            row = self.connection().execute(sql, params).fetchone()
            return dict(row) if row else None

    def all(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self.connection().execute(sql, params).fetchall()]

    def execute(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            cursor = self.connection().execute(sql, params)
            return cursor.rowcount

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value_json FROM settings WHERE key=?", (key,))
        return json.loads(row["value_json"]) if row else default

    def put_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (key, json_text(value)),
        )

    def create_run(self, *, run_id: str, batch_id: str | None, ticker: str, config: dict,
                   research_config: dict, artifact_dir: str, parent_id: str | None = None,
                   version: int = 1, imported: bool = False, status: str = "queued",
                   created_at: str | None = None) -> dict:
        self.execute(
            """INSERT INTO runs(run_id,batch_id,parent_id,ticker,as_of,status,config_json,research_config_json,
               artifact_dir,created_at,version,imported) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, batch_id, parent_id, ticker, config["as_of"], status, json_text(config),
             json_text(research_config), artifact_dir, created_at or utcnow(), version, int(imported)),
        )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict | None:
        return self.one("SELECT * FROM runs WHERE run_id=?", (run_id,))

    def list_runs(self, limit: int = 100) -> list[dict]:
        return self.all("SELECT * FROM runs ORDER BY created_at DESC, run_id DESC LIMIT ?", (limit,))

    def update_run(self, run_id: str, **fields: Any) -> int:
        allowed = {"status", "started_at", "finished_at", "duration_seconds", "cancel_requested",
                   "error", "artifact_dir", "research_config_json"}
        if not fields or any(k not in allowed for k in fields):
            raise ValueError("invalid run update")
        assignments = ",".join(f"{key}=?" for key in fields)
        return self.execute(f"UPDATE runs SET {assignments} WHERE run_id=?", (*fields.values(), run_id))

    def request_cancel(self, run_id: str) -> str | None:
        with self._lock:
            conn = self.connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
                if not row:
                    conn.execute("ROLLBACK")
                    return None
                status = row["status"]
                if status == "queued":
                    now = utcnow()
                    conn.execute("UPDATE runs SET status='canceled',cancel_requested=1,finished_at=? WHERE run_id=?", (now, run_id))
                elif status == "running":
                    conn.execute("UPDATE runs SET cancel_requested=1 WHERE run_id=?", (run_id,))
                    status = "cancel_requested"
                conn.execute("COMMIT")
                return status
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def mark_canceled(self, run_id: str) -> None:
        self.execute(
            "UPDATE runs SET status='canceled',cancel_requested=1,finished_at=? WHERE run_id=? AND status IN ('running','queued')",
            (utcnow(), run_id),
        )

    def is_cancel_requested(self, run_id: str) -> bool:
        row = self.one("SELECT cancel_requested FROM runs WHERE run_id=?", (run_id,))
        return bool(row and row["cancel_requested"])

    def claim_next_run(self) -> dict | None:
        """Atomically claims the oldest queued run; one worker guarantees V4 cache serialization."""
        with self._lock:
            conn = self.connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT run_id FROM runs WHERE status='queued' ORDER BY created_at,run_id LIMIT 1").fetchone()
                if not row:
                    conn.execute("COMMIT")
                    return None
                conn.execute("UPDATE runs SET status='running',started_at=?,error=NULL WHERE run_id=?", (utcnow(), row["run_id"]))
                conn.execute("COMMIT")
                return self.get_run(row["run_id"])
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def add_event(self, run_id: str, payload: dict) -> int:
        with self._lock:
            cursor = self.connection().execute(
                "INSERT INTO events(run_id,created_at,payload_json) VALUES(?,?,?)",
                (run_id, utcnow(), json_text(payload)),
            )
            return int(cursor.lastrowid)

    def events(self, run_id: str, after: int = 0, limit: int = 1000) -> list[dict]:
        rows = self.all(
            "SELECT event_id,created_at,payload_json FROM events WHERE run_id=? AND event_id>? ORDER BY event_id LIMIT ?",
            (run_id, after, limit),
        )
        return [{"id": r["event_id"], "created_at": r["created_at"], **json.loads(r["payload_json"])} for r in rows]

    def ensure_session(self, run_id: str, session_id: str) -> None:
        now = utcnow()
        self.execute(
            """INSERT INTO copilot_sessions(run_id,session_id,created_at,updated_at) VALUES(?,?,?,?)
               ON CONFLICT(run_id,session_id) DO UPDATE SET updated_at=excluded.updated_at""",
            (run_id, session_id, now, now),
        )

    def add_message(self, run_id: str, session_id: str, role: str, content: str, tools: Any = None) -> None:
        self.ensure_session(run_id, session_id)
        self.execute(
            "INSERT INTO copilot_messages(run_id,session_id,role,content,tool_json,created_at) VALUES(?,?,?,?,?,?)",
            (run_id, session_id, role, content, json_text(tools) if tools is not None else None, utcnow()),
        )

    def session_messages(self, run_id: str, session_id: str) -> list[dict] | None:
        session = self.one("SELECT * FROM copilot_sessions WHERE run_id=? AND session_id=?", (run_id, session_id))
        if not session:
            return None
        rows = self.all(
            "SELECT message_id,role,content,tool_json,created_at FROM copilot_messages WHERE run_id=? AND session_id=? ORDER BY message_id",
            (run_id, session_id),
        )
        messages = [{**r, "tools": json.loads(r.pop("tool_json")) if r.get("tool_json") else None} for r in rows]
        # Remove the raw DB column after constructing the public representation.
        for message in messages:
            message.pop("tool_json", None)
        return {"session": session, "messages": messages}
