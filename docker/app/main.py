"""Web app entry point: pages, recorder API, library API."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import __version__, config, ffmpeg, health, library
from .db import DB
from .moonraker import Watcher
from .recorder import Conflict, Recorder, display_title

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# The health check runs every minute: keep its requests out of the log
logging.getLogger("httpx").setLevel(logging.WARNING)


class _NoHealth(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_NoHealth())
log = logging.getLogger(__name__)

HERE = Path(__file__).parent
settings = config.load()
RETENTION_EVERY_S = 3600


def make_segment(path: str) -> ffmpeg.Segment:
    cmd = ffmpeg.segment_cmd(settings.stream_url, path, crf=settings.crf, preset=settings.preset)
    return ffmpeg.Segment(cmd, path)


def run_retention(db: DB) -> None:
    try:
        library.apply_retention(db)
    except Exception:  # noqa: BLE001 - housekeeping must never take the app down
        log.exception("retention failed")


async def retention_loop(db: DB) -> None:
    while True:
        await asyncio.sleep(RETENTION_EVERY_S)
        run_retention(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.data_dir, exist_ok=True)
    db = DB(settings.db_path)
    recorder = Recorder(
        db, settings.recordings_dir, settings.thumbs_dir, make_segment,
        start_at=settings.start_at, on_ready=lambda: run_retention(db),
    )
    watcher = Watcher(settings.moonraker_url, recorder.on_print_state)
    app.state.db, app.state.recorder, app.state.watcher = db, recorder, watcher
    tasks = []
    if settings.autostart:
        recorder.start_background()
        tasks = [asyncio.create_task(watcher.run()), asyncio.create_task(retention_loop(db))]
    yield
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await recorder.shutdown()


app = FastAPI(title="Klipper cam recorder", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(app_version=__version__, app_build=settings.app_build)


# ---------------------------------------------------------------- display filters


def fmt_time(ts: float | None) -> str:
    return time.strftime("%a %d %b %Y, %H:%M", time.localtime(ts)) if ts else "—"


def fmt_duration(s: float | None) -> str:
    if not s:
        return "—"
    s = int(round(s))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def fmt_size(n: float | None) -> str:
    if not n:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


templates.env.filters.update(dt=fmt_time, dur=fmt_duration, size=fmt_size, pretty=display_title)


# ---------------------------------------------------------------- pages


@app.get("/health")
async def get_health(request: Request) -> dict:
    body = await health.check(settings)
    body["recorder"] = request.app.state.recorder.status()["state"]
    body["moonraker_ws"] = request.app.state.watcher.status()
    return body


@app.get("/", response_class=HTMLResponse)
async def live(request: Request):
    return templates.TemplateResponse(
        request, "live.html", {"active": "live", "stream_url": settings.stream_url}
    )


@app.get("/library", response_class=HTMLResponse)
async def library_page(request: Request):
    db = request.app.state.db
    return templates.TemplateResponse(request, "library.html", {
        "active": "library",
        "rows": db.list(1000),
        "usage": library.usage(db, settings.recordings_dir),
    })


@app.get("/library/{rec_id}", response_class=HTMLResponse)
async def recording_page(rec_id: int, request: Request):
    row = request.app.state.db.get(rec_id)
    if not row:
        raise HTTPException(404, "not found")
    row["filename"] = os.path.basename(row["video_path"]) if row.get("video_path") else None
    return templates.TemplateResponse(
        request, "recording.html", {"active": "library", "r": row}
    )


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    db = request.app.state.db
    days, gb = library.get_retention(db)
    return templates.TemplateResponse(request, "settings.html", {
        "active": "settings",
        "days": days,
        "gb": gb,
        "usage": library.usage(db, settings.recordings_dir),
        "cfg": settings,
    })


# ---------------------------------------------------------------- recorder API


@app.get("/api/status")
async def api_status(request: Request) -> dict:
    return {
        "recorder": request.app.state.recorder.status(),
        "moonraker": request.app.state.watcher.status(),
    }


@app.post("/api/record/{action}")
async def api_record(action: str, request: Request) -> dict:
    if action not in ("start", "pause", "resume", "stop"):
        raise HTTPException(404, "action must be start, pause, resume or stop")
    try:
        await request.app.state.recorder.manual(action)
    except Conflict as e:
        raise HTTPException(409, str(e)) from e
    return request.app.state.recorder.status()


# ---------------------------------------------------------------- library API


def _public(row: dict) -> dict:
    row = dict(row)
    row["video_url"] = f"/recordings/{row['id']}/video" if row.get("video_path") else None
    row["thumb_url"] = f"/recordings/{row['id']}/thumb" if row.get("thumb_path") else None
    for k in ("video_path", "thumb_path", "work_dir"):
        row.pop(k, None)
    return row


@app.get("/api/recordings")
async def api_recordings(request: Request, limit: int = 200) -> list[dict]:
    return [_public(r) for r in request.app.state.db.list(limit)]


@app.delete("/api/recordings/{rec_id}")
async def api_delete(rec_id: int, request: Request) -> dict:
    try:
        found = library.delete(request.app.state.db, rec_id)
    except library.InUse as e:
        raise HTTPException(409, f"still {e}") from e
    if not found:
        raise HTTPException(404, "not found")
    return {"deleted": rec_id}


class KeepBody(BaseModel):
    keep: bool


@app.put("/api/recordings/{rec_id}/keep")
async def api_keep(rec_id: int, body: KeepBody, request: Request) -> dict:
    db = request.app.state.db
    if not db.get(rec_id):
        raise HTTPException(404, "not found")
    db.update(rec_id, keep=int(body.keep))
    return {"id": rec_id, "keep": body.keep}


class RetentionBody(BaseModel):
    days: int = Field(ge=0, le=3650)
    gb: float = Field(ge=0, le=100000)


@app.put("/api/settings/retention")
async def api_retention(body: RetentionBody, request: Request) -> dict:
    db = request.app.state.db
    library.set_retention(db, body.days, body.gb)
    removed = library.apply_retention(db)
    days, gb = library.get_retention(db)
    return {"days": days, "gb": gb, "removed": removed}


def _file(request: Request, rec_id: int, key: str) -> str:
    row = request.app.state.db.get(rec_id)
    path = row and row.get(key)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "not found")
    return path


@app.get("/recordings/{rec_id}/video")
async def get_video(rec_id: int, request: Request, download: bool = False):
    path = _file(request, rec_id, "video_path")
    return FileResponse(
        path, media_type="video/mp4", filename=os.path.basename(path),
        content_disposition_type="attachment" if download else "inline",
    )


@app.get("/recordings/{rec_id}/thumb")
async def get_thumb(rec_id: int, request: Request):
    return FileResponse(_file(request, rec_id, "thumb_path"), media_type="image/jpeg")
