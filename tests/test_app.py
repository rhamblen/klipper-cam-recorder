"""The server starts, /health reports each dependency, the page and API respond."""

import os
import tempfile

# Point at a port nothing listens on, so the checks fail fast and deterministically
os.environ["MOONRAKER_URL"] = "http://127.0.0.1:9"
os.environ["CR_DATA_DIR"] = tempfile.mkdtemp(prefix="cr-config-")
os.environ["CR_RECORDINGS_DIR"] = "/nonexistent-recordings"
os.environ["CR_AUTOSTART"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import __version__  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs the lifespan (database, recorder, watcher)
        yield c


def test_health_answers_even_when_dependencies_are_down(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["server"] == "ok"
    assert body["version"] == __version__
    assert body["moonraker"]["status"] == "unreachable"
    assert body["camera"]["status"] == "unreachable"
    assert body["config_dir"]["status"] == "ok"
    assert body["recordings_dir"]["status"] == "missing"
    assert "status" in body["ffmpeg"]
    assert body["recorder"] == "idle"
    assert body["moonraker_ws"]["connected"] is False


def test_live_page_renders_stream_and_version(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "http://127.0.0.1:9/webcam2/?action=stream" in r.text
    assert f"v{__version__}" in r.text


def test_api_status_and_empty_library(client):
    assert client.get("/api/status").json()["recorder"]["state"] == "idle"
    assert client.get("/api/recordings").json() == []


def test_api_rejects_bad_actions(client):
    assert client.post("/api/record/pause").status_code == 409  # nothing recording
    assert client.post("/api/record/explode").status_code == 404
    assert client.get("/recordings/999/video").status_code == 404


def test_blank_camera_urls_fall_back_to_defaults(monkeypatch):
    # compose passes `STREAM_URL=` from .env as an empty string, not as unset
    from app import config

    monkeypatch.setenv("MOONRAKER_URL", "http://printer.example/")
    monkeypatch.setenv("STREAM_URL", "")
    monkeypatch.setenv("SNAPSHOT_URL", "  ")
    s = config.load()
    assert s.stream_url == "http://printer.example/webcam2/?action=stream"
    assert s.snapshot_url == "http://printer.example/webcam2/?action=snapshot"


def test_static_css_served(client):
    assert client.get("/static/styles.css").status_code == 200
