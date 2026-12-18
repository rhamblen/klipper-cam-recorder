"""Health checks. Each dependency is reported separately and never fails the server
itself, so /health always answers and shows exactly which link is broken."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess

import httpx

from . import __version__
from .config import Settings

TIMEOUT = 4.0


async def _moonraker(s: Settings) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.get(f"{s.moonraker_url}/server/info")
            r.raise_for_status()
            info = r.json().get("result", {})
            return {"status": "ok", "klippy_state": info.get("klippy_state")}
    except Exception as e:  # noqa: BLE001 - report any failure as text
        return {"status": "unreachable", "error": f"{type(e).__name__}: {e}"[:200]}


async def _snapshot(s: Settings) -> dict:
    # Snapshot, never the stream: an MJPEG stream response never ends.
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as c:
            r = await c.get(s.snapshot_url)
            r.raise_for_status()
            ctype = r.headers.get("content-type", "")
            if not ctype.startswith("image/"):
                return {"status": "bad", "error": f"content-type {ctype!r}"}
            return {"status": "ok", "bytes": len(r.content)}
    except Exception as e:  # noqa: BLE001
        return {"status": "unreachable", "error": f"{type(e).__name__}: {e}"[:200]}


def _ffmpeg() -> dict:
    path = shutil.which("ffmpeg")
    if not path:
        return {"status": "missing"}
    try:
        out = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=5)
        return {"status": "ok", "version": out.stdout.split("\n", 1)[0][:80]}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "error": str(e)[:200]}


def _writable(path: str) -> dict:
    if not os.path.isdir(path):
        return {"status": "missing", "path": path}
    if not os.access(path, os.W_OK):
        return {"status": "read-only", "path": path}
    return {"status": "ok", "path": path}


async def check(s: Settings) -> dict:
    moonraker, snapshot = await asyncio.gather(_moonraker(s), _snapshot(s))
    return {
        "server": "ok",
        "version": __version__,
        "build": s.app_build or None,
        "moonraker": moonraker,
        "camera": snapshot,
        "ffmpeg": _ffmpeg(),
        "config_dir": _writable(s.data_dir),
        "recordings_dir": _writable(s.recordings_dir),
    }
