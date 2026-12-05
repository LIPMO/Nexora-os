import time

from nexora.db import Database
from nexora.gaming import playtime


def fin(item, started, ended, kind="game", title="Sonic"):
    return {"item_id": item, "kind": kind, "title": title, "started": started, "ended": ended}


def test_sync_counts_each_session_once():
    db = Database(":memory:")
    t0 = time.time() - 3600
    playtime.record_start(db, "snes:sonic", "game", "Sonic", t0)
    status = {"finished": [fin("snes:sonic", t0 + 0.4, t0 + 1800)]}
    assert playtime.sync(db, status) == 1
    assert playtime.sync(db, status) == 0                    # the agent reports it again: ignored
    row = playtime.for_item(db, "snes:sonic")
    assert row["sessions"] == 1 and abs(row["total"] - 1799.6) < 0.01


def test_sync_ignores_unknown_or_malformed_entries_and_clamps():
    db = Database(":memory:")
    t0 = time.time() - 3 * 86400
    playtime.record_start(db, "a", "game", "A", t0)
    status = {"finished": [fin("ghost", t0, t0 + 10), {"item_id": "a", "started": "x", "ended": 1},
                           fin("a", t0, t0 + 5 * 86400)]}
    assert playtime.sync(db, status) == 1
    assert playtime.for_item(db, "a")["total"] == playtime.MAX_SESSION
    assert playtime.sync(db, None) == 0


def test_totals_survive_history_trimming():
    db = Database(":memory:")
    t = time.time() - 10000
    playtime.record_start(db, "a", "game", "A", t)
    playtime.sync(db, {"finished": [fin("a", t, t + 60, title="A")]})
    for i in range(600):
        playtime.record_start(db, f"x{i}", "app", "X", t + i)
    assert db.one("SELECT COUNT(*) AS n FROM play_history")["n"] <= 501
    assert playtime.for_item(db, "a")["total"] == 60


def test_stats_include_running_session_and_week():
    db = Database(":memory:")
    now = time.time()
    playtime.record_start(db, "a", "game", "A", now - 600)
    playtime.sync(db, {"finished": [fin("a", now - 600, now - 300, title="A")]})
    st = playtime.stats(db, {"item_id": "b", "title": "B", "kind": "cloud", "started": now - 120}, now=now)
    assert [g["item_id"] for g in st["games"]] == ["a", "b"]
    assert st["games"][1]["running"] and st["games"][1]["total"] == 120
    assert st["total_seconds"] == 420 and st["sessions"] == 1
    assert len(st["days"]) == 7 and st["today_seconds"] >= 120 and st["week_seconds"] >= st["today_seconds"]


def test_old_database_is_migrated(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE play_history (id INTEGER PRIMARY KEY, ts REAL NOT NULL, item_id TEXT NOT NULL, "
                "kind TEXT NOT NULL, title TEXT NOT NULL)")
    con.execute("INSERT INTO play_history (ts, item_id, kind, title) VALUES (1, 'a', 'game', 'A')")
    con.commit()
    con.close()
    db = Database(path)
    cols = {r["name"] for r in db.query("PRAGMA table_info(play_history)")}
    assert {"duration", "ended"} <= cols and db.one("SELECT COUNT(*) AS n FROM play_history")["n"] == 1


def test_syncer_tick_tolerates_missing_agent():
    class Down:
        def call(self, *a, **k):
            raise RuntimeError("agent absent")
    playtime.Syncer(Database(":memory:"), Down()).tick()
