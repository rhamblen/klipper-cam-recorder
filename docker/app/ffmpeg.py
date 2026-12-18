"""ffmpeg/ffprobe wrappers: record one segment, join segments, probe, thumbnail.

Segments are MKV so a killed ffmpeg still leaves a playable file (ADR 0003). Every segment
uses identical encoder settings, which is what lets the final join use `-c copy`.
"""

from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
import signal
import time

log = logging.getLogger(__name__)


def segment_cmd(
    input_url: str,
    out_path: str,
    *,
    crf: int = 23,
    preset: str = "veryfast",
    input_args: list[str] | None = None,
) -> list[str]:
    """ffmpeg command recording `input_url` (MJPEG over HTTP) to H.264 in MKV.

    The camera's frame rate wanders (about 11-12 fps on a 15 fps request), so frames are
    stamped with the wall clock and written at a variable rate: playback runs at real speed.
    `-rw_timeout` ends ffmpeg if the stream stalls, so a dead camera is noticed.
    """
    if input_args is None:
        input_args = [
            "-use_wallclock_as_timestamps", "1",
            "-rw_timeout", "15000000",  # microseconds
            "-i", input_url,
        ]
    return [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning", "-y",
        *input_args,
        "-an",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-g", "60",
        "-fps_mode", "vfr",
        "-f", "matroska", out_path,
    ]


class Segment:
    """One running ffmpeg process writing one segment file."""

    def __init__(self, cmd: list[str], path: str):
        self.cmd = cmd
        self.path = path
        self.proc: asyncio.subprocess.Process | None = None
        self.started_at = 0.0
        self.stderr_tail: collections.deque[str] = collections.deque(maxlen=20)
        self._drain: asyncio.Task | None = None

    async def start(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            *self.cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        self.started_at = time.time()
        self._drain = asyncio.create_task(self._read_stderr())

    async def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        async for line in self.proc.stderr:
            text = line.decode(errors="replace").rstrip()
            if text:
                self.stderr_tail.append(text)

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def wait(self) -> int:
        assert self.proc
        rc = await self.proc.wait()
        if self._drain:
            await asyncio.gather(self._drain, return_exceptions=True)
        return rc

    async def stop(self, timeout: float = 10.0) -> None:
        """Ask ffmpeg to finish the file (SIGINT), kill it if it doesn't."""
        if not self.running:
            return
        assert self.proc
        try:
            self.proc.send_signal(signal.SIGINT)
            await asyncio.wait_for(self.proc.wait(), timeout)
        except (asyncio.TimeoutError, ProcessLookupError):
            if self.proc.returncode is None:
                self.proc.kill()
            await self.proc.wait()


async def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, "timeout"
    return proc.returncode or 0, (out + err).decode(errors="replace")


async def probe_duration(path: str) -> float | None:
    rc, out = await _run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        timeout=60,
    )
    if rc != 0:
        return None
    try:
        return float(json.loads(out)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        return None


async def concat(segments: list[str], out_path: str) -> tuple[bool, str]:
    """Join segments losslessly into an MP4 that plays while loading (+faststart)."""
    list_path = out_path + ".txt"
    with open(list_path, "w", encoding="utf-8") as f:
        for seg in segments:
            escaped = seg.replace("'", "'\\''")
            f.write(f"file '{escaped}'\n")
    tmp = out_path + ".part.mp4"
    rc, out = await _run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", list_path,
            "-c", "copy", "-movflags", "+faststart", tmp,
        ],
        timeout=1800,
    )
    os.remove(list_path)
    if rc != 0 or not os.path.exists(tmp):
        if os.path.exists(tmp):
            os.remove(tmp)
        return False, out[-500:]
    os.replace(tmp, out_path)
    return True, ""


async def thumbnail(video: str, out_path: str, at_s: float) -> bool:
    rc, _ = await _run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", f"{max(at_s, 0):.2f}", "-i", video,
            "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", out_path,
        ],
        timeout=60,
    )
    return rc == 0 and os.path.exists(out_path)
