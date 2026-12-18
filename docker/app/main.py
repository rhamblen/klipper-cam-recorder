"""Web app entry point. Phase 0: health endpoint and the page shell (live view only)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import __version__, config, health

HERE = Path(__file__).parent
settings = config.load()

app = FastAPI(title="Klipper cam recorder", version=__version__)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.globals.update(app_version=__version__, app_build=settings.app_build)


@app.get("/health")
async def get_health() -> dict:
    return await health.check(settings)


@app.get("/", response_class=HTMLResponse)
async def live(request: Request):
    return templates.TemplateResponse(
        request, "live.html", {"active": "live", "stream_url": settings.stream_url}
    )
