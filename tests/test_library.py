"""Delete, keep, retention and the schema migration."""

import os
import sqlite3
import time

import pytest

from app import library
from app.db import DB

DAY = 86400


def add(db, tmp_path, title, age_days, size_mb, status="ready", keep=False, now=None):
    now = now or time.time()
    rec_id = db.create(title=title, gcode_file=f"{title}.gcode", trigger="auto",
                       print_linked=True, work_dir="")
    video = tmp_path / f"{title}.mp4"
    video.write_bytes(b"\0" * 10)
    thumb = tmp_path / f"{title}.jpg"
    thumb.write_bytes(b"\0")
    db.update(rec_id, started_at=now - age_days * DAY, status=status, keep=int(keep),
              size_bytes=int(size_mb * 1024 * 1024), video_path=str(video),
              thumb_path=str(thumb), duration_s=60)
    return rec_id


@pytest.fixture
def db(tmp_path):
    return DB(str(tmp_path / "r.db"))


def test_delete_removes_files_and_row(db, tmp_path):
    rid = add(db, tmp_path, "a", 1, 1)
    row = db.get(rid)
    assert library.delete(db, rid)
    assert db.get(rid) is None
    assert not os.path.exists(row["video_path"]) and not os.path.exists(row["thumb_path"])
    assert library.delete(db, rid) is False


def test_cannot_delete_a_recording_in_progress(db, tmp_path):
    rid = add(db, tmp_path, "a", 0, 1, status="recording")
    with pytest.raises(library.InUse):
        library.delete(db, rid)
    assert db.get(rid)


def test_retention_is_off_by_default(db, tmp_path):
    add(db, tmp_path, "ancient", 9999, 9999)
    assert library.get_retention(db) == (0, 0.0)
    assert library.apply_retention(db) == []


def test_retention_by_age_skips_kept_and_in_progress(db, tmp_path):
    old = add(db, tmp_path, "old", 40, 1)
    kept = add(db, tmp_path, "kept", 40, 1, keep=True)
    busy = add(db, tmp_path, "busy", 40, 1, status="finalising")
    new = add(db, tmp_path, "new", 5, 1)
    library.set_retention(db, 30, 0)
    assert library.apply_retention(db) == [old]
    assert all(db.get(i) for i in (kept, busy, new))


def test_retention_by_size_removes_oldest_first(db, tmp_path):
    a = add(db, tmp_path, "a", 3, 400)
    b = add(db, tmp_path, "b", 2, 400)
    c = add(db, tmp_path, "c", 1, 400)
    library.set_retention(db, 0, 0.5)  # 512 MB: only one 400 MB recording fits
    assert library.apply_retention(db) == [a, b]
    assert db.get(c)


def test_kept_recordings_count_toward_size_but_are_never_removed(db, tmp_path):
    k = add(db, tmp_path, "kept", 3, 400, keep=True)
    a = add(db, tmp_path, "a", 2, 400)
    library.set_retention(db, 0, 0.5)
    assert library.apply_retention(db) == [a]
    assert db.get(k)


def test_settings_round_trip_and_clamp(db):
    library.set_retention(db, -5, -1)
    assert library.get_retention(db) == (0, 0.0)
    library.set_retention(db, 14, 2.5)
    assert library.get_retention(db) == (14, 2.5)


def test_usage(db, tmp_path):
    add(db, tmp_path, "a", 1, 2)
    add(db, tmp_path, "b", 1, 3, status="recording")
    u = library.usage(db, str(tmp_path))
    assert u["count"] == 1 and u["bytes"] == 2 * 1024 * 1024 and u["seconds"] == 60
    assert u["disk_free"] > 0


def test_migration_adds_keep_to_an_existing_database(tmp_path):
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE recordings (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
                " gcode_file TEXT, trigger TEXT NOT NULL, print_linked INTEGER NOT NULL DEFAULT 0,"
                " started_at REAL NOT NULL, ended_at REAL, status TEXT NOT NULL, outcome TEXT,"
                " duration_s REAL, size_bytes INTEGER, segments INTEGER NOT NULL DEFAULT 0,"
                " gaps INTEGER NOT NULL DEFAULT 0, video_path TEXT, thumb_path TEXT, work_dir TEXT,"
                " error TEXT)")
    con.execute("INSERT INTO recordings (title, trigger, started_at, status) VALUES ('x','auto',1,'ready')")
    con.commit()
    con.close()
    db = DB(path)
    assert db.list()[0]["keep"] == 0
    db.update(1, keep=1)
    assert db.get(1)["keep"] == 1
