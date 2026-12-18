"""SQLite library of recordings, in /config/recordings.db."""

from __future__ import annotations

import os
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    gcode_file   TEXT,
    trigger      TEXT NOT NULL,          -- auto | manual
    print_linked INTEGER NOT NULL DEFAULT 0,
    started_at   REAL NOT NULL,
    ended_at     REAL,
    status       TEXT NOT NULL,          -- recording | paused | finalising | ready | error
    outcome      TEXT,                   -- complete | cancelled | error | stopped | interrupted
    duration_s   REAL,
    size_bytes   INTEGER,
    segments     INTEGER NOT NULL DEFAULT 0,
    gaps         INTEGER NOT NULL DEFAULT 0,
    video_path   TEXT,
    thumb_path   TEXT,
    work_dir     TEXT,
    error        TEXT
);
"""

UNFINISHED = ("recording", "paused", "finalising")


class DB:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._con = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.executescript(SCHEMA)

    def create(self, *, title: str, gcode_file: str | None, trigger: str,
               print_linked: bool, work_dir: str) -> int:
        with self._lock:
            cur = self._con.execute(
                "INSERT INTO recordings (title, gcode_file, trigger, print_linked, started_at,"
                " status, work_dir) VALUES (?, ?, ?, ?, ?, 'recording', ?)",
                (title, gcode_file, trigger, int(print_linked), time.time(), work_dir),
            )
            return int(cur.lastrowid)

    def update(self, rec_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        with self._lock:
            self._con.execute(
                f"UPDATE recordings SET {cols} WHERE id = ?", (*fields.values(), rec_id)
            )

    def get(self, rec_id: int) -> dict | None:
        with self._lock:
            row = self._con.execute("SELECT * FROM recordings WHERE id = ?", (rec_id,)).fetchone()
        return dict(row) if row else None

    def list(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._con.execute(
                "SELECT * FROM recordings ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def unfinished(self) -> list[dict]:
        with self._lock:
            rows = self._con.execute(
                f"SELECT * FROM recordings WHERE status IN ({','.join('?' * len(UNFINISHED))})"
                " ORDER BY started_at",
                UNFINISHED,
            ).fetchall()
        return [dict(r) for r in rows]
