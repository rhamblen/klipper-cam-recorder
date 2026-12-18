"""Real ffmpeg against a fake MJPEG camera served over HTTP (like ustreamer).

Skipped where ffmpeg isn't installed (the Windows dev PC); CI installs it.
"""

import asyncio
import http.server
import os
import shutil
import subprocess
import threading
import time

import pytest

from app import ffmpeg

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")) or os.name == "nt",
    reason="needs ffmpeg/ffprobe on Linux",
)

FPS = 10


@pytest.fixture(scope="module")
def frames(tmp_path_factory):
    d = tmp_path_factory.mktemp("frames")
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", f"testsrc=size=320x240:rate={FPS}", "-t", "2", "-q:v", "5",
         str(d / "%03d.jpg")],
        check=True,
    )
    return [p.read_bytes() for p in sorted(d.glob("*.jpg"))]


class Camera:
    """Serves frames as multipart/x-mixed-replace until `cut()` drops every client."""

    def __init__(self, frames):
        self.frames = frames
        self.alive = threading.Event()
        self.alive.set()
        cam = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
                self.end_headers()
                i = 0
                try:
                    while cam.alive.is_set():
                        jpg = cam.frames[i % len(cam.frames)]
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\n"
                            + f"Content-Length: {len(jpg)}\r\n\r\n".encode() + jpg + b"\r\n"
                        )
                        i += 1
                        time.sleep(1 / FPS)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/?action=stream"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def cut(self):
        self.alive.clear()

    def close(self):
        self.alive.clear()
        self.server.shutdown()
        self.server.server_close()


async def record(url, path, seconds):
    seg = ffmpeg.Segment(ffmpeg.segment_cmd(url, path, preset="ultrafast"), path)
    await seg.start()
    await asyncio.sleep(seconds)
    await seg.stop()
    return seg


def test_two_segments_join_into_one_playable_mp4(tmp_path, frames):
    cam = Camera(frames)

    async def scenario():
        s1 = await record(cam.url, str(tmp_path / "seg-001.mkv"), 3)
        await asyncio.sleep(1)  # the "pause": not in the output
        s2 = await record(cam.url, str(tmp_path / "seg-002.mkv"), 2)
        for s in (s1, s2):
            assert s.proc.returncode in (0, 255), list(s.stderr_tail)
            assert os.path.getsize(s.path) > 4096

        out = str(tmp_path / "out.mp4")
        ok, err = await ffmpeg.concat([s1.path, s2.path], out)
        assert ok, err
        duration = await ffmpeg.probe_duration(out)
        assert duration is not None and 3.5 <= duration <= 6.5, duration
        thumb = str(tmp_path / "t.jpg")
        assert await ffmpeg.thumbnail(out, thumb, duration / 2)
        assert os.path.getsize(thumb) > 0

    try:
        asyncio.run(scenario())
    finally:
        cam.close()


def test_lost_stream_ends_the_segment_on_its_own(tmp_path, frames):
    cam = Camera(frames)

    async def scenario():
        path = str(tmp_path / "seg-001.mkv")
        seg = ffmpeg.Segment(ffmpeg.segment_cmd(cam.url, path, preset="ultrafast"), path)
        await seg.start()
        await asyncio.sleep(2)
        cam.cut()  # camera goes away mid-recording
        await asyncio.wait_for(seg.wait(), timeout=25)
        assert not seg.running
        assert await ffmpeg.probe_duration(path)  # what was recorded is still playable

    try:
        asyncio.run(scenario())
    finally:
        cam.close()
