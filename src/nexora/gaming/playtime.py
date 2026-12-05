"""Play time: per-game totals and recent activity.

The session agent (running as ``player``) knows when a game exits but has no access to
the database; it keeps a short list of finished sessions that the API pulls from
``status`` and folds into ``play_time`` (lifetime totals, never trimmed) and
``play_history.duration`` (recent sessions, trimmed to the last 500).
"""
from __future__ import annotations

import threading
import time

from ..db import Database

MAX_SESSION = 24 * 3600          # a single session longer than a day is clamped (clock jump, left running)
MATCH_WINDOW = 10                # seconds between the API's launch time and the agent's start time


def record_start(db: Database, item_id: str, kind: str, title: str, started: float | None = None) -> None:
    db.execute("INSERT INTO play_history (ts, item_id, kind, title) VALUES (?,?,?,?)",
               (started or time.time(), item_id, kind, title))
    db.execute("DELETE FROM play_history WHERE id <= (SELECT MAX(id) - 500 FROM play_history)")


def sync(db: Database, status: dict | None) -> int:
    """Fold finished sessions reported by the agent into the database. Idempotent."""
    done = 0
    for s in (status or {}).get("finished") or []:
        item_id, started, ended = s.get("item_id"), s.get("started"), s.get("ended")
        if not item_id or not isinstance(started, (int, float)) or not isinstance(ended, (int, float)):
            continue
        duration = max(0.0, min(float(ended) - float(started), MAX_SESSION))
        row = db.one("SELECT id, kind, title FROM play_history WHERE item_id=? AND duration IS NULL "
                     "AND ABS(ts - ?) < ? ORDER BY id DESC LIMIT 1", (item_id, started, MATCH_WINDOW))
        if not row:
            continue                                   # already counted (or trimmed long ago)
        cur = db.execute("UPDATE play_history SET duration=?, ended=? WHERE id=? AND duration IS NULL",
                         (duration, ended, row["id"]))
        if cur.rowcount != 1:
            continue
        db.execute("INSERT INTO play_time (item_id, kind, title, total, sessions, last) VALUES (?,?,?,?,1,?) "
                   "ON CONFLICT(item_id) DO UPDATE SET total=total+excluded.total, sessions=sessions+1, "
                   "last=MAX(last, excluded.last), title=excluded.title, kind=excluded.kind",
                   (item_id, row["kind"], row["title"], duration, ended))
        done += 1
    return done


def stats(db: Database, running: dict | None = None, now: float | None = None) -> dict:
    now = now or time.time()
    items = db.query("SELECT item_id, kind, title, total, sessions, last FROM play_time ORDER BY total DESC")
    live = 0.0
    if running and running.get("item_id") and isinstance(running.get("started"), (int, float)):
        live = max(0.0, min(now - running["started"], MAX_SESSION))
        hit = next((i for i in items if i["item_id"] == running["item_id"]), None)
        if hit is None:
            hit = {"item_id": running["item_id"], "kind": running.get("kind") or "game",
                   "title": running.get("title") or running["item_id"], "total": 0.0, "sessions": 0, "last": now}
            items.append(hit)
        hit["total"] += live
        hit["running"] = True
        items.sort(key=lambda i: -i["total"])
    day = 86400
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    days = []
    for i in range(6, -1, -1):
        start = midnight - i * day
        r = db.one("SELECT COALESCE(SUM(duration), 0) AS s FROM play_history WHERE ts >= ? AND ts < ?",
                   (start, start + day))
        days.append({"date": time.strftime("%Y-%m-%d", time.localtime(start)),
                     "seconds": round(r["s"] + (live if i == 0 else 0))})
    total = sum(i["total"] for i in items)
    for i in items:
        i["total"] = round(i["total"])
    return {"total_seconds": round(total), "sessions": sum(i["sessions"] for i in items),
            "today_seconds": days[-1]["seconds"], "week_seconds": sum(d["seconds"] for d in days),
            "days": days, "games": items[:50]}


def for_item(db: Database, item_id: str) -> dict | None:
    return db.one("SELECT total, sessions, last FROM play_time WHERE item_id=?", (item_id,))


class Syncer:
    """Background thread: pulls finished sessions every ``interval`` seconds (console API only)."""

    def __init__(self, db: Database, session, interval: float = 30):
        self.db, self.session, self.interval = db, session, interval
        self._stop = threading.Event()

    def tick(self) -> None:
        try:
            sync(self.db, self.session.call("status", timeout=3))
        except Exception:  # noqa: BLE001 - the agent may not be running yet (no X session)
            pass

    def run(self) -> None:
        while not self._stop.wait(self.interval):
            self.tick()

    def start(self) -> Syncer:
        threading.Thread(target=self.run, daemon=True, name="playtime-sync").start()
        return self

    def stop(self) -> None:
        self._stop.set()
