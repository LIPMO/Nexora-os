"""Application state shared by all routes."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from ..config import Settings
from ..context import Context
from ..db import Database
from ..helper.client import HelperClient, SocketHelperClient
from ..security.auth import AuthService
from ..session.agent import SessionClient
from ..store.catalog import Catalog
from .jobs import JobManager


class Notifications:
    """Notification feed shared by the console and dashboard processes (SQLite)."""

    def __init__(self, db: Database):
        self.db = db

    def push(self, level: str, title: str, message: str = "", data: dict | None = None) -> dict:
        ts = time.time()
        cur = self.db.execute("INSERT INTO notifications (ts, level, title, message, data) VALUES (?,?,?,?,?)",
                              (ts, level, title[:200], message[:1000], json.dumps(data or {})))
        self.db.execute("DELETE FROM notifications WHERE id <= (SELECT MAX(id) - 300 FROM notifications)")
        return {"id": cur.lastrowid, "ts": ts, "level": level, "title": title, "message": message, "data": data or {}}

    def since(self, last_id: int) -> list[dict]:
        rows = self.db.query("SELECT * FROM notifications WHERE id > ? ORDER BY id LIMIT 100", (int(last_id),))
        if last_id == 0:
            rows = rows[-20:]
        for r in rows:
            r["data"] = json.loads(r["data"] or "{}")
        return rows

    def wait(self, last_id: int, timeout: float) -> list[dict]:
        end = time.monotonic() + timeout
        while True:
            items = self.since(last_id)
            if items or time.monotonic() >= end:
                return items
            time.sleep(1)


@dataclass
class AppState:
    ctx: Context
    mode: str                         # "console" | "admin"
    settings: Settings
    db: Database
    auth: AuthService
    helper: HelperClient
    session: SessionClient
    catalog: Catalog
    notifications: Notifications | None = None
    jobs: JobManager | None = None
    pairing: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.notifications is None:
            self.notifications = Notifications(self.db)
        if self.jobs is None:
            self.jobs = JobManager(lambda level, title, msg: self.notifications.push(level, title, msg))

    @classmethod
    def create(cls, mode: str, ctx: Context | None = None, helper: HelperClient | None = None,
               session: SessionClient | None = None) -> AppState:
        ctx = ctx or Context()
        ctx.paths.ensure_runtime_dirs()
        db = Database(ctx.paths.db_file)
        return cls(ctx=ctx, mode=mode, settings=Settings(ctx.paths.settings_file), db=db,
                   auth=AuthService(db),
                   helper=helper or SocketHelperClient(str(ctx.paths.helper_socket)),
                   session=session or SessionClient(str(ctx.paths.session_socket)),
                   catalog=Catalog(ctx.paths.catalog_dir))
