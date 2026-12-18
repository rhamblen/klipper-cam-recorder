"""Recording state machine.

    idle ──start──► recording ⇄ paused ──stop──► (finalising in background) ──► idle

Inputs come from two places, and both go through one lock so they can't interleave:

- the printer's state (`on_print_state`, from the Moonraker watcher). It is a *reconcile*:
  given the current state it does whatever is needed, so a missed or repeated update can't
  leave the recorder wrong.
- manual commands (`manual`, from the API; later the Klipper CAMREC macro).

Rules:
- A print starting records, from its first extrusion by default (`start_at="extrusion"`):
  Klipper reports "printing" from the start of the job, minutes before the first layer
  while it heats, homes and meshes. `start_at="job"` records all of that too.
- a printer pause pauses; complete/cancelled/error ends it.
- Each run of recording is one segment (one ffmpeg). Pause or a lost stream ends a segment;
  the next one starts on resume or when the stream returns (ADR 0003).
- A manual pause holds through printer pauses and resumes until manually resumed.
- A manual stop during a print stops it for the rest of that print.
- A manual recording started while the printer is idle belongs to the next print that
  starts, and then ends with it.
- A container restart mid-print keeps the session: on restart it is picked up again if the
  same file is still printing, otherwise it is finalised as "interrupted".
"""

from __future__ import annotations

import asyncio
import glob
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from types import ModuleType
from typing import Callable, Protocol

from . import ffmpeg as ffmpeg_tools
from .db import DB

log = logging.getLogger(__name__)

PRINTING, PAUSED = "printing", "paused"
ENDED_STATES = {"complete", "cancelled", "error", "standby"}
RETRY_DELAYS = (2.0, 5.0, 10.0, 30.0)
STABLE_SEGMENT_S = 30.0  # a segment that ran this long resets the retry back-off
MIN_SEGMENT_BYTES = 4096
ORPHAN_TIMEOUT_S = 120.0


class Conflict(Exception):
    """A manual command that doesn't fit the current state."""


class SegmentLike(Protocol):
    path: str

    async def start(self) -> None: ...
    async def stop(self, timeout: float = 10.0) -> None: ...
    async def wait(self) -> int: ...


SegmentFactory = Callable[[str], SegmentLike]


@dataclass
class Session:
    id: int
    title: str
    gcode_file: str | None
    trigger: str
    print_linked: bool
    work_dir: str
    started_at: float
    state: str = "recording"  # recording | paused
    paused_by: str | None = None
    segments: list[str] = field(default_factory=list)
    gaps: int = 0
    fail_streak: int = 0
    current: SegmentLike | None = None
    current_started: float = 0.0


def title_for(gcode_file: str | None) -> str:
    if not gcode_file:
        return "Manual " + time.strftime("%Y-%m-%d %H:%M")
    base = os.path.basename(gcode_file)
    return base.rsplit(".", 1)[0] if base.lower().endswith(".gcode") else base


# PrusaSlicer's default output name ends "_<time>_<layer>mm_<temp>C_<material>_<printer>",
# e.g. "Single_Layer_Disc_53s_0.20mm_205C_PLA_ENDER3BLTOUCH"
SLICER_SUFFIX = re.compile(r"_(?:\d+[dhms])+_\d+(?:\.\d+)?mm_.*$")


def display_title(title: str) -> str:
    """The part's name for display: slicer suffix and underscores removed."""
    short = SLICER_SUFFIX.sub("", title).replace("_", " ").strip()
    return short or title


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")[:80] or "recording"


class Recorder:
    def __init__(
        self,
        db: DB,
        recordings_dir: str,
        thumbs_dir: str,
        segment_factory: SegmentFactory,
        tools: ModuleType = ffmpeg_tools,
        retry_delays: tuple[float, ...] = RETRY_DELAYS,
        start_at: str = "extrusion",
        on_ready: Callable[[], None] | None = None,
    ):
        self.db = db
        self.recordings_dir = recordings_dir
        self.thumbs_dir = thumbs_dir
        self.segment_factory = segment_factory
        self.tools = tools
        self.retry_delays = retry_delays
        self.start_at = start_at
        self.on_ready = on_ready  # called after each recording is ready (retention)
        self.waiting = False  # a print is running but hasn't extruded yet
        self.session: Session | None = None
        self.suppressed = False
        self.printer_state: str | None = None
        self.printer_file: str | None = None
        self.last_error: str | None = None
        self.last_command: dict | None = None  # the latest manual command, from either source
        self.finalising: set[asyncio.Task] = set()
        self._tasks: set[asyncio.Task] = set()
        self._lock = asyncio.Lock()
        self._orphans = db.unfinished()

    # ---------------------------------------------------------------- lifecycle

    def start_background(self) -> None:
        """If the printer never reports in, don't leave old sessions unfinished forever."""
        self._spawn(self._orphan_timeout())

    async def _orphan_timeout(self) -> None:
        await asyncio.sleep(ORPHAN_TIMEOUT_S)
        async with self._lock:
            await self._resolve_orphans(None, None)

    async def shutdown(self) -> None:
        """Stop ffmpeg but keep the session unfinished, so a restart can pick it up."""
        async with self._lock:
            s = self.session
            if s and s.current:
                seg, s.current = s.current, None
                await seg.stop()
        for t in list(self._tasks) + list(self.finalising):
            t.cancel()

    def _spawn(self, coro, bucket: set | None = None) -> asyncio.Task:
        bucket = self._tasks if bucket is None else bucket
        task = asyncio.create_task(coro)
        bucket.add(task)
        task.add_done_callback(bucket.discard)
        return task

    # ---------------------------------------------------------------- inputs

    async def on_print_state(
        self, state: str | None, filename: str | None, extruded: bool = True
    ) -> None:
        async with self._lock:
            self.printer_state, self.printer_file = state, filename or None
            await self._resolve_orphans(state, filename)
            s = self.session
            self.waiting = False

            if state == PRINTING:
                if s is None:
                    if self.suppressed:
                        return
                    if self.start_at == "extrusion" and not extruded:
                        self.waiting = True  # heating / homing / meshing
                        return
                    await self._start(title_for(filename), filename, "auto", linked=True)
                    return
                if not s.print_linked:
                    self._link(s, filename)
                if s.state == "paused" and s.paused_by == "auto":
                    await self._resume()

            elif state == PAUSED:
                if s and s.state == "recording":
                    if not s.print_linked:
                        self._link(s, filename)
                    await self._pause("auto")

            elif state in ENDED_STATES:
                self.suppressed = False
                if s and s.print_linked:
                    await self._stop("interrupted" if state == "standby" else state)

    async def command(self, action: str, source: str) -> str | None:
        """A manual command from `source` (web, klipper); returns an error, or None if done.

        Remembered for the Live page, so a refused CAMREC from the console is visible there.
        """
        error = None
        try:
            await self.manual(action)
        except Conflict as e:
            error = str(e)
            log.info("%s command %s refused: %s", source, action, error)
        self.last_command = {"action": action, "source": source, "error": error, "at": time.time()}
        return error

    async def klipper_command(self, action: str) -> None:
        await self.command(action, "klipper")

    async def manual(self, action: str) -> None:
        async with self._lock:
            s = self.session
            printing = self.printer_state in (PRINTING, PAUSED)
            if action == "start":
                if s:
                    raise Conflict("already recording")
                self.suppressed = False
                gcode = self.printer_file if printing else None
                await self._start(title_for(gcode), gcode, "manual", linked=printing)
            elif action == "pause":
                if not s or s.state != "recording":
                    raise Conflict("not recording")
                await self._pause("manual")
            elif action == "resume":
                if not s or s.state != "paused":
                    raise Conflict("not paused")
                await self._resume()
            elif action == "stop":
                if not s:
                    raise Conflict("not recording")
                if s.print_linked and printing:
                    self.suppressed = True
                await self._stop("stopped")
            else:
                raise Conflict(f"unknown action {action!r}")

    # ---------------------------------------------------------------- transitions (lock held)

    def _link(self, s: Session, filename: str | None) -> None:
        s.print_linked = True
        if filename:
            s.gcode_file = filename
            if s.trigger == "manual" and s.title.startswith("Manual "):
                s.title = title_for(filename)
        self.db.update(s.id, print_linked=1, gcode_file=s.gcode_file, title=s.title)

    async def _start(self, title: str, gcode: str | None, trigger: str, linked: bool) -> None:
        rec_id = self.db.create(
            title=title, gcode_file=gcode, trigger=trigger, print_linked=linked, work_dir=""
        )
        work_dir = os.path.join(self.recordings_dir, ".work", str(rec_id))
        os.makedirs(work_dir, exist_ok=True)
        self.db.update(rec_id, work_dir=work_dir)
        self.session = Session(
            id=rec_id, title=title, gcode_file=gcode, trigger=trigger,
            print_linked=linked, work_dir=work_dir, started_at=time.time(),
        )
        log.info("recording %s started (%s): %s", rec_id, trigger, title)
        await self._new_segment()

    async def _pause(self, by: str) -> None:
        s = self.session
        assert s
        s.state, s.paused_by = "paused", by
        if s.current:
            seg, s.current = s.current, None
            await seg.stop()
        self.db.update(s.id, status="paused", segments=len(s.segments))
        log.info("recording %s paused (%s)", s.id, by)

    async def _resume(self) -> None:
        s = self.session
        assert s
        s.state, s.paused_by = "recording", None
        self.db.update(s.id, status="recording")
        log.info("recording %s resumed", s.id)
        await self._new_segment()

    async def _stop(self, outcome: str) -> None:
        s = self.session
        assert s
        self.session = None
        if s.current:
            seg, s.current = s.current, None
            await seg.stop()
        self.db.update(
            s.id, status="finalising", outcome=outcome, ended_at=time.time(),
            segments=len(s.segments), gaps=s.gaps,
        )
        log.info("recording %s stopped (%s), finalising", s.id, outcome)
        self._spawn(self._finalise(s.id), self.finalising)

    async def _new_segment(self) -> None:
        s = self.session
        assert s and s.state == "recording" and s.current is None
        path = os.path.join(s.work_dir, f"seg-{len(s.segments) + 1:03d}.mkv")
        seg = self.segment_factory(path)
        s.segments.append(path)
        s.current, s.current_started = seg, time.time()
        self.db.update(s.id, segments=len(s.segments), status="recording")
        try:
            await seg.start()
        except Exception as e:  # noqa: BLE001 - e.g. ffmpeg missing
            self._segment_failed(s, seg, f"ffmpeg failed to start: {e}")
            return
        self._spawn(self._watch(s, seg))

    # ---------------------------------------------------------------- stream loss

    async def _watch(self, s: Session, seg: SegmentLike) -> None:
        rc = await seg.wait()
        async with self._lock:
            if self.session is not s or s.current is not seg or s.state != "recording":
                return  # a deliberate stop or pause
            tail = " | ".join(list(getattr(seg, "stderr_tail", []))[-3:])
            self._segment_failed(s, seg, f"ffmpeg exited ({rc}) {tail}".strip())

    def _segment_failed(self, s: Session, seg: SegmentLike, why: str) -> None:
        ran = time.time() - s.current_started
        s.current = None
        if ran >= STABLE_SEGMENT_S:
            s.fail_streak = 0
        if s.fail_streak == 0:
            s.gaps += 1
            self.db.update(s.id, gaps=s.gaps)
        delay = self.retry_delays[min(s.fail_streak, len(self.retry_delays) - 1)]
        s.fail_streak += 1
        self.last_error = why[:300]
        log.warning("recording %s: %s; retrying in %ss", s.id, why, delay)
        self._spawn(self._retry(s, delay))

    async def _retry(self, s: Session, delay: float) -> None:
        await asyncio.sleep(delay)
        async with self._lock:
            if self.session is s and s.state == "recording" and s.current is None:
                await self._new_segment()

    # ---------------------------------------------------------------- recovery

    async def _resolve_orphans(self, state: str | None, filename: str | None) -> None:
        if not self._orphans:
            return
        orphans, self._orphans = self._orphans, []
        for row in orphans:
            same_print = (
                self.session is None
                and row["status"] in ("recording", "paused")
                and row["print_linked"]
                and state in (PRINTING, PAUSED)
                and row["gcode_file"] == filename
            )
            if same_print:
                segs = sorted(glob.glob(os.path.join(row["work_dir"], "seg-*.mkv")))
                self.session = Session(
                    id=row["id"], title=row["title"], gcode_file=row["gcode_file"],
                    trigger=row["trigger"], print_linked=True, work_dir=row["work_dir"],
                    started_at=row["started_at"], segments=segs, gaps=row["gaps"] + 1,
                    state="recording" if state == PRINTING else "paused",
                    paused_by=None if state == PRINTING else "auto",
                )
                os.makedirs(row["work_dir"], exist_ok=True)
                self.db.update(row["id"], gaps=row["gaps"] + 1, status=self.session.state)
                log.info("recording %s picked up again after a restart", row["id"])
                if state == PRINTING:
                    await self._new_segment()
            else:
                self.db.update(
                    row["id"], status="finalising", outcome=row["outcome"] or "interrupted",
                    ended_at=row["ended_at"] or time.time(),
                )
                self._spawn(self._finalise(row["id"]), self.finalising)

    # ---------------------------------------------------------------- finalise

    def _video_path(self, row: dict) -> str:
        # 3dprint-YYMMDD-HHMM from the START time: it matches the print's start in
        # Mainsail's history, sorts in print order and isn't moved by a long pause.
        # The G-code name lives in the library, not the file name.
        stamp = time.strftime("%y%m%d-%H%M", time.localtime(row["started_at"]))
        base = os.path.join(self.recordings_dir, f"3dprint-{stamp}")
        path, n = base + ".mp4", 2
        while os.path.exists(path):
            path, n = f"{base}-{n}.mp4", n + 1
        return path

    async def _finalise(self, rec_id: int) -> None:
        row = self.db.get(rec_id)
        if not row:
            return
        work_dir = row["work_dir"] or ""
        if not work_dir or not os.path.isdir(work_dir):
            self.db.update(rec_id, status="error", error="segment folder missing")
            return
        try:
            segs = []
            for p in sorted(glob.glob(os.path.join(work_dir, "seg-*.mkv"))):
                if os.path.getsize(p) >= MIN_SEGMENT_BYTES and await self.tools.probe_duration(p):
                    segs.append(p)
            if not segs:
                self.db.update(rec_id, status="error", error="no footage was recorded")
                shutil.rmtree(work_dir, ignore_errors=True)
                return
            out = self._video_path(row)
            ok, err = await self.tools.concat(segs, out)
            if not ok:
                # Keep the segments: they are still playable on their own
                self.db.update(rec_id, status="error", error=f"join failed: {err}"[:500])
                return
            duration = await self.tools.probe_duration(out)
            os.makedirs(self.thumbs_dir, exist_ok=True)
            thumb = os.path.join(self.thumbs_dir, f"{rec_id}.jpg")
            has_thumb = await self.tools.thumbnail(out, thumb, (duration or 0) / 2)
            self.db.update(
                rec_id, status="ready", video_path=out, duration_s=duration,
                size_bytes=os.path.getsize(out), thumb_path=thumb if has_thumb else None,
                segments=len(segs), work_dir=None,
            )
            shutil.rmtree(work_dir, ignore_errors=True)
            log.info("recording %s ready: %s", rec_id, out)
            if self.on_ready:
                self.on_ready()
        except asyncio.CancelledError:
            raise  # shutdown: left as "finalising", redone on next start
        except Exception as e:  # noqa: BLE001
            log.exception("recording %s: finalise failed", rec_id)
            self.db.update(rec_id, status="error", error=f"{type(e).__name__}: {e}"[:500])

    # ---------------------------------------------------------------- status

    def status(self) -> dict:
        s = self.session
        return {
            "state": s.state if s else ("waiting" if self.waiting else "idle"),
            "session": None if not s else {
                "id": s.id,
                "title": s.title,
                "display_title": display_title(s.title),
                "gcode_file": s.gcode_file,
                "trigger": s.trigger,
                "print_linked": s.print_linked,
                "started_at": s.started_at,
                "elapsed_s": round(time.time() - s.started_at, 1),
                "segments": len(s.segments),
                "gaps": s.gaps,
                "paused_by": s.paused_by,
                "stream_ok": s.current is not None or s.state == "paused",
            },
            "printer": {"state": self.printer_state, "file": self.printer_file},
            "auto_suppressed": self.suppressed,
            "start_at": self.start_at,
            "finalising": len(self.finalising),
            "last_error": self.last_error,
            "last_command": self.last_command,
        }
