"""Recorder state machine, with fake segments and fake ffmpeg tools (no processes)."""

import asyncio
import os
import re
import types

import pytest

from app.db import DB
from app.recorder import Conflict, Recorder


class FakeSegment:
    def __init__(self, path):
        self.path = path
        self.started = self.stopped = False
        self._done = asyncio.Event()
        self.rc = None

    async def start(self):
        self.started = True
        with open(self.path, "wb") as f:
            f.write(b"\0" * 5000)

    async def stop(self, timeout=10):
        self.stopped, self.rc = True, 0
        self._done.set()

    async def wait(self):
        await self._done.wait()
        return self.rc

    def crash(self):
        self.rc = 1
        self._done.set()


async def _probe(path):
    return 1.0


async def _concat(segments, out):
    with open(out, "w") as f:
        f.write("\n".join(segments))
    return True, ""


async def _thumb(video, out, at):
    open(out, "wb").close()
    return True


FAKE_TOOLS = types.SimpleNamespace(probe_duration=_probe, concat=_concat, thumbnail=_thumb)


def make(tmp_path, **kw):
    segs = []

    def factory(path):
        seg = FakeSegment(path)
        segs.append(seg)
        return seg

    db = DB(str(tmp_path / "config" / "r.db"))
    rec = Recorder(db, str(tmp_path / "rec"), str(tmp_path / "config" / "thumbs"), factory,
                   tools=FAKE_TOOLS, **kw)
    return rec, db, segs


async def settle(rec):
    for _ in range(5):
        await asyncio.sleep(0)
    if rec.finalising:
        await asyncio.gather(*list(rec.finalising))


def run(coro):
    asyncio.run(coro)


def test_print_with_pause_gives_one_video_from_two_segments(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("standby", None)
        assert rec.status()["state"] == "idle"

        await rec.on_print_state("printing", "benchy.gcode")
        assert rec.status()["state"] == "recording" and len(segs) == 1

        await rec.on_print_state("paused", "benchy.gcode")
        assert rec.status()["state"] == "paused" and segs[0].stopped

        await rec.on_print_state("printing", "benchy.gcode")
        assert rec.status()["state"] == "recording" and len(segs) == 2

        await rec.on_print_state("complete", "benchy.gcode")
        assert rec.status()["state"] == "idle" and segs[1].stopped
        await settle(rec)

        [row] = db.list()
        assert row["status"] == "ready", row
        assert row["outcome"] == "complete"
        assert row["segments"] == 2
        assert row["title"] == "benchy"
        name = os.path.basename(row["video_path"])
        assert re.fullmatch(r"3dprint-\d{6}-\d{4}\.mp4", name), name
        assert os.path.isfile(row["video_path"])
        assert not os.path.exists(os.path.join(str(tmp_path / "rec"), ".work", str(row["id"])))

    run(scenario())


def test_two_prints_in_the_same_minute_get_distinct_files(tmp_path):
    async def scenario():
        rec, db, _ = make(tmp_path)
        for name in ("a.gcode", "b.gcode"):
            await rec.on_print_state("printing", name)
            await rec.on_print_state("cancelled", name)
            await settle(rec)
        paths = sorted(os.path.basename(r["video_path"]) for r in db.list())
        first = next(p for p in paths if not p.endswith("-2.mp4"))
        assert set(paths) == {first, first.replace(".mp4", "-2.mp4")}, paths

    run(scenario())


def test_waits_for_first_extrusion_before_recording(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode", extruded=False)  # heating, meshing
        assert rec.status()["state"] == "waiting" and segs == []
        await rec.on_print_state("paused", "a.gcode", extruded=False)  # paused while heating
        assert rec.status()["state"] == "idle" and segs == []
        await rec.on_print_state("printing", "a.gcode", extruded=True)  # prime line
        assert rec.status()["state"] == "recording" and len(segs) == 1
        await rec.on_print_state("complete", "a.gcode", extruded=True)
        await settle(rec)
        assert db.list()[0]["status"] == "ready"

    run(scenario())


def test_job_ending_before_extrusion_records_nothing(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode", extruded=False)
        await rec.on_print_state("cancelled", "a.gcode", extruded=False)
        await settle(rec)
        assert segs == [] and db.list() == [] and rec.status()["state"] == "idle"

    run(scenario())


def test_start_at_job_records_the_warm_up_too(tmp_path):
    async def scenario():
        rec, _, segs = make(tmp_path, start_at="job")
        await rec.on_print_state("printing", "a.gcode", extruded=False)
        assert rec.status()["state"] == "recording" and len(segs) == 1

    run(scenario())


def test_manual_start_while_waiting_records_straight_away(tmp_path):
    async def scenario():
        rec, _, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode", extruded=False)
        await rec.manual("start")
        s = rec.status()
        assert s["state"] == "recording" and s["session"]["print_linked"] and len(segs) == 1
        await rec.on_print_state("printing", "a.gcode", extruded=True)
        assert len(segs) == 1  # the same recording carries on

    run(scenario())


def test_repeated_state_updates_are_harmless(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        for _ in range(3):
            await rec.on_print_state("printing", "a.gcode")
        assert len(segs) == 1
        for _ in range(3):
            await rec.on_print_state("complete", "a.gcode")
        await settle(rec)
        assert len(db.list()) == 1

    run(scenario())


def test_cancelled_and_error_outcomes(tmp_path):
    async def scenario():
        rec, db, _ = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        await rec.on_print_state("cancelled", "a.gcode")
        await rec.on_print_state("printing", "b.gcode")
        await rec.on_print_state("standby", None)  # e.g. a firmware restart mid-print
        await settle(rec)
        outcomes = {r["title"]: r["outcome"] for r in db.list()}
        assert outcomes == {"a": "cancelled", "b": "interrupted"}

    run(scenario())


def test_manual_pause_holds_through_printer_pause_and_resume(tmp_path):
    async def scenario():
        rec, _, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        await rec.manual("pause")
        await rec.on_print_state("paused", "a.gcode")
        await rec.on_print_state("printing", "a.gcode")
        assert rec.status()["state"] == "paused"
        assert rec.status()["session"]["paused_by"] == "manual"
        assert len(segs) == 1
        await rec.manual("resume")
        assert rec.status()["state"] == "recording" and len(segs) == 2

    run(scenario())


def test_manual_stop_holds_for_the_rest_of_the_print(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        await rec.manual("stop")
        await rec.on_print_state("printing", "a.gcode")  # repeat update must not restart
        assert rec.status()["state"] == "idle"
        assert rec.status()["auto_suppressed"] is True
        await rec.on_print_state("complete", "a.gcode")
        await rec.on_print_state("printing", "b.gcode")  # next print records again
        assert rec.status()["state"] == "recording"
        await settle(rec)
        assert {r["outcome"] for r in db.list() if r["status"] == "ready"} == {"stopped"}

    run(scenario())


def test_manual_recording_while_idle_is_taken_over_by_the_next_print(tmp_path):
    async def scenario():
        rec, db, _ = make(tmp_path)
        await rec.on_print_state("standby", None)
        await rec.manual("start")
        assert rec.status()["session"]["print_linked"] is False
        await rec.on_print_state("standby", None)  # idle printer doesn't stop it
        assert rec.status()["state"] == "recording"
        await rec.on_print_state("printing", "part.gcode")
        s = rec.status()["session"]
        assert s["print_linked"] is True and s["title"] == "part"
        await rec.on_print_state("complete", "part.gcode")
        await settle(rec)
        [row] = db.list()
        assert row["trigger"] == "manual" and row["outcome"] == "complete"

    run(scenario())


def test_manual_commands_that_dont_fit_are_refused(tmp_path):
    async def scenario():
        rec, _, _ = make(tmp_path)
        for action in ("pause", "resume", "stop"):
            with pytest.raises(Conflict):
                await rec.manual(action)
        await rec.manual("start")
        with pytest.raises(Conflict):
            await rec.manual("start")
        with pytest.raises(Conflict):
            await rec.manual("resume")

    run(scenario())


def test_lost_stream_starts_a_new_segment(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path, retry_delays=(0.01,))
        await rec.on_print_state("printing", "a.gcode")
        segs[0].crash()
        await asyncio.sleep(0.1)
        assert len(segs) == 2 and segs[1].started
        s = rec.status()
        assert s["state"] == "recording" and s["session"]["gaps"] == 1
        assert "exited" in s["last_error"]
        segs[1].crash()  # fails again straight away: same gap, not a new one
        await asyncio.sleep(0.1)
        assert len(segs) == 3 and rec.status()["session"]["gaps"] == 1

    run(scenario())


def test_restart_mid_print_picks_the_session_up_again(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        await rec.shutdown()  # container stopped: session stays unfinished
        rec_id = db.list()[0]["id"]
        assert db.get(rec_id)["status"] == "recording"

        rec2, db2, segs2 = make(tmp_path)
        await rec2.on_print_state("printing", "a.gcode")
        s = rec2.status()["session"]
        assert s["id"] == rec_id and s["segments"] == 2 and s["gaps"] == 1
        await rec2.on_print_state("complete", "a.gcode")
        await settle(rec2)
        row = db2.get(rec_id)
        assert row["status"] == "ready" and row["segments"] == 2

    run(scenario())


def test_restart_after_the_print_ended_finalises_as_interrupted(tmp_path):
    async def scenario():
        rec, db, _ = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        await rec.shutdown()

        rec2, db2, segs2 = make(tmp_path)
        await rec2.on_print_state("complete", "a.gcode")
        await settle(rec2)
        [row] = db2.list()
        assert row["status"] == "ready" and row["outcome"] == "interrupted"
        assert segs2 == [] and rec2.status()["state"] == "idle"

    run(scenario())


def test_no_footage_is_an_error_not_a_crash(tmp_path):
    async def scenario():
        rec, db, segs = make(tmp_path)
        await rec.on_print_state("printing", "a.gcode")
        os.remove(segs[0].path)  # ffmpeg never wrote anything
        await rec.on_print_state("complete", "a.gcode")
        await settle(rec)
        [row] = db.list()
        assert row["status"] == "error" and "no footage" in row["error"]

    run(scenario())


def test_display_title_strips_the_slicer_suffix():
    from app.recorder import display_title

    assert display_title("Single_Layer_Disc_53s_0.20mm_205C_PLA_ENDER3BLTOUCH") == "Single Layer Disc"
    assert display_title("7 disk level test_4m_0.20mm_205C_PLA_ENDER3BLTOUCH") == "7 disk level test"
    assert display_title("nozzle_camera_mount_camera_arm_48m_0.20mm_205C_PLA_ENDER3BLTOUCH") == \
        "nozzle camera mount camera arm"
    assert display_title("big_part_1h23m_0.28mm_215C_PETG_ENDER3") == "big part"
    assert display_title("Manual 2026-12-18 15:53") == "Manual 2026-12-18 15:53"
    assert display_title("plain") == "plain"


def test_klipper_commands_are_remembered_including_refusals(tmp_path):
    async def scenario():
        rec, _, segs = make(tmp_path)
        await rec.klipper_command("pause")  # nothing recording: refused, not raised
        c = rec.status()["last_command"]
        assert c["action"] == "pause" and c["source"] == "klipper" and c["error"]
        await rec.klipper_command("start")
        c = rec.status()["last_command"]
        assert c["error"] is None and rec.status()["state"] == "recording" and len(segs) == 1
        assert await rec.command("stop", "web") is None
        assert rec.status()["last_command"]["source"] == "web"

    run(scenario())
