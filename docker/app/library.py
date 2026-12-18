"""Library housekeeping: delete a recording, retention, disk usage.

Retention is off until it's set in Settings: deleting footage nobody asked to delete would be
a nasty surprise. When it's on, the oldest finished recordings go first. A recording marked
"keep", and anything still recording or being joined, is never removed.
"""

from __future__ import annotations

import logging
import os
import shutil
import time

from .db import DB

log = logging.getLogger(__name__)

RETENTION_DAYS = "retention_days"
RETENTION_GB = "retention_gb"
GB = 1024 ** 3


class InUse(Exception):
    """The recording is still being made."""


def delete(db: DB, rec_id: int) -> bool:
    """Remove a finished recording's video, thumbnail, leftover segments and row."""
    row = db.get(rec_id)
    if not row:
        return False
    if row["status"] not in ("ready", "error"):
        raise InUse(row["status"])
    for key in ("video_path", "thumb_path"):
        path = row.get(key)
        if path and os.path.isfile(path):
            os.remove(path)
    if row.get("work_dir"):
        shutil.rmtree(row["work_dir"], ignore_errors=True)
    db.delete(rec_id)
    log.info("recording %s deleted: %s", rec_id, row["title"])
    return True


def get_retention(db: DB) -> tuple[int, float]:
    """(days, GB); 0 means no limit."""
    def num(key: str) -> float:
        try:
            return max(float(db.get_setting(key, "0")), 0.0)
        except ValueError:
            return 0.0

    return int(num(RETENTION_DAYS)), num(RETENTION_GB)


def set_retention(db: DB, days: int, gb: float) -> None:
    db.set_setting(RETENTION_DAYS, str(max(int(days), 0)))
    db.set_setting(RETENTION_GB, str(max(float(gb), 0.0)))


def apply_retention(db: DB, now: float | None = None) -> list[int]:
    """Delete what's beyond the limits; returns the ids removed."""
    days, gb = get_retention(db)
    if not days and not gb:
        return []
    now = time.time() if now is None else now
    candidates = [r for r in db.ready_oldest_first() if not r["keep"]]
    removed: list[int] = []

    if days:
        cutoff = now - days * 86400
        for r in candidates:
            if r["started_at"] < cutoff and delete(db, r["id"]):
                removed.append(r["id"])

    if gb:
        limit = gb * GB
        total = sum(r["size_bytes"] or 0 for r in db.ready_oldest_first())
        for r in candidates:
            if total <= limit:
                break
            if r["id"] in removed:
                continue
            if delete(db, r["id"]):
                removed.append(r["id"])
                total -= r["size_bytes"] or 0

    if removed:
        log.info("retention removed %d recording(s): %s", len(removed), removed)
    return removed


def usage(db: DB, recordings_dir: str) -> dict:
    rows = db.list(100000)
    ready = [r for r in rows if r["status"] == "ready"]
    try:
        du = shutil.disk_usage(recordings_dir)
        free, disk_total = du.free, du.total
    except OSError:
        free = disk_total = None
    return {
        "count": len(ready),
        "bytes": sum(r["size_bytes"] or 0 for r in ready),
        "seconds": sum(r["duration_s"] or 0 for r in ready),
        "disk_free": free,
        "disk_total": disk_total,
    }
