"""Web app entry point: health, live page, recorder API."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import __version__, config, ffmpeg, health
from .db import DB
from .moonraker import Watcher
from .recorder import Conflict, Recorder

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# The health check runs every minute: keep its requests out of the log
logging.getLogger("httpx").setLevel(logging.WARNING)


class _NoHealth(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_NoHealth())

HERE = Path(__file__).parent
settings = config.load()


def make_segment(path: str) -> ffmpeg.Segment:
    cmd = ffmpeg.segment_cmd(settings.stream_url, path, crf=settings.crf, preset=settings.preset)
    return ffmpeg.Segment(cmd, path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.data_dir, exist_ok=True)
    db = DB(settings.db_path)
    recorder = Recorder(
        db, settings.recordings_dir, settings.thumbs_dir, make_segment, start_at=settings.start_at
    )
    watcher = Watcher(settings.moonraker_url, recorder.on_print_state)
    app.state.db, app.state.recorder, app.state.watcher = db, recorder, watcher
    task = None
    if settings.autostart:
        recorder.start_background()
        task = asyncio.create_task(watcher.run())
    yield
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    await recorder.shutdown()


app = FastAPI(title="Klipper cam recorder", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(app_version=__version__, app_build=settings.app_build)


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


# ---------------------------------------------------------------- API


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


def _file(request: Request, rec_id: int, key: str) -> str:
    row = request.app.state.db.get(rec_id)
    path = row and row.get(key)
    if not path or not os.path.isfile(path):
        raise HTTPException(404, "not found")
    return path


@app.get("/recordings/{rec_id}/video")
async def get_video(rec_id: int, request: Request):
    path = _file(request, rec_id, "video_path")
    return FileResponse(path, media_type="video/mp4", filename=os.path.basename(path))


@app.get("/recordings/{rec_id}/thumb")
async def get_thumb(rec_id: int, request: Request):
    return FileResponse(_file(request, rec_id, "thumb_path"), media_type="image/jpeg")
