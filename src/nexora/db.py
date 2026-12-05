"""SQLite storage for accounts, sessions, history and the event journal."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
from collections.abc import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    pw_hash TEXT NOT NULL,
    pin_hash TEXT,
    role TEXT NOT NULL CHECK (role IN ('admin', 'viewer')),
    created REAL NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL,
    last_seen REAL NOT NULL,
    expires REAL NOT NULL,
    ip TEXT,
    origin TEXT
);
CREATE TABLE IF NOT EXISTS login_attempts (
    key TEXT PRIMARY KEY,
    failures INTEGER NOT NULL,
    first_failure REAL NOT NULL,
    locked_until REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    actor TEXT
);
CREATE TABLE IF NOT EXISTS store_history (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    app_id TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS play_history (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    item_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    duration REAL,
    ended REAL
);
CREATE TABLE IF NOT EXISTS play_time (
    item_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    total REAL NOT NULL DEFAULT 0,
    sessions INTEGER NOT NULL DEFAULT 0,
    last REAL
);
CREATE TABLE IF NOT EXISTS favorites (
    item_id TEXT PRIMARY KEY,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    level TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS vnc_requests (
    id INTEGER PRIMARY KEY,
    requester TEXT NOT NULL,
    ip TEXT,
    created REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS play_ts ON play_history(ts);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        if self.path != ":memory:":
            # WAL + synchronous=FULL: every committed change survives a power cut; small writes only.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Additive migrations for databases created by older versions."""
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(play_history)")}
        for col in ("duration", "ended"):
            if col not in cols:
                self._conn.execute(f"ALTER TABLE play_history ADD COLUMN {col} REAL")

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # --- journal ------------------------------------------------------------
    def log_event(self, category: str, message: str, level: str = "info", actor: str | None = None) -> None:
        self.execute(
            "INSERT INTO events (ts, level, category, message, actor) VALUES (?,?,?,?,?)",
            (time.time(), level, category, message[:2000], actor),
        )
        # Bounded journal: keep the last 5000 entries.
        self.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) - 5000 FROM events)")

    def events(self, limit: int = 200, category: str | None = None) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        if category:
            return self.query("SELECT * FROM events WHERE category=? ORDER BY id DESC LIMIT ?", (category, limit))
        return self.query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()
