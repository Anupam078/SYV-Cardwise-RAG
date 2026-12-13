"""Persistence: sessions, events (impressions, clicks, feedback) - SQLite via the stdlib.

Why SQLite: zero setup, ships with Python, perfect for a single-instance demo. The class is
the seam: a PostgresDatabase with the same methods is the production upgrade (see the master
guide). On Render's free tier the disk is ephemeral, so data resets on redeploy - acceptable
for a demo, documented as a known limitation.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, product_type TEXT NOT NULL, answers TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'in_progress', created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session_id TEXT, type TEXT NOT NULL,
  product_type TEXT, product_id TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS ix_events_type ON events(type, product_type);
"""


class Database:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur

    # ---- sessions
    def create_session(self, product_type: str) -> str:
        sid = uuid.uuid4().hex
        now = time.time()
        self._exec("INSERT INTO sessions VALUES (?,?,?,?,?,?)", (sid, product_type, "{}", "in_progress", now, now))
        return sid

    def get_session(self, sid: str) -> dict[str, Any] | None:
        row = self._exec("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            return None
        return {"id": row["id"], "productType": row["product_type"], "answers": json.loads(row["answers"]), "status": row["status"]}

    def save_session(self, sid: str, answers: dict, status: str) -> None:
        self._exec("UPDATE sessions SET answers=?, status=?, updated_at=? WHERE id=?", (json.dumps(answers), status, time.time(), sid))

    # ---- events
    def log(self, type_: str, session_id: str | None = None, product_type: str | None = None,
            product_id: str | None = None, payload: dict | None = None) -> None:
        self._exec("INSERT INTO events (ts, session_id, type, product_type, product_id, payload) VALUES (?,?,?,?,?,?)",
                   (time.time(), session_id, type_, product_type, product_id, json.dumps(payload or {})))

    def stats(self) -> dict[str, Any]:
        q = lambda sql, a=(): [dict(r) for r in self._exec(sql, a).fetchall()]  # noqa: E731
        return {
            "sessions": q("SELECT product_type, status, COUNT(*) n FROM sessions GROUP BY product_type, status"),
            "events": q("SELECT type, product_type, COUNT(*) n FROM events GROUP BY type, product_type ORDER BY n DESC"),
            "topClicked": q("SELECT product_type, product_id, COUNT(*) n FROM events WHERE type='apply_click' "
                            "GROUP BY product_type, product_id ORDER BY n DESC LIMIT 10"),
            "recentQuestions": q("SELECT ts, json_extract(payload,'$.route') route, json_extract(payload,'$.mode') mode, "
                                 "json_extract(payload,'$.q') q FROM events WHERE type='ask' ORDER BY ts DESC LIMIT 15"),
            "feedback": q("SELECT json_extract(payload,'$.helpful') helpful, COUNT(*) n FROM events WHERE type='feedback' GROUP BY 1"),
        }
