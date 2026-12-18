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


def _add_ready(client, title="benchy", keep=False):
    """A finished recording with real files, straight into the app's database."""
    db = client.app.state.db
    d = os.environ["CR_DATA_DIR"]
    rid = db.create(title=title, gcode_file=f"{title}.gcode", trigger="auto",
                    print_linked=True, work_dir="")
    video = os.path.join(d, f"3dprint-{rid}.mp4")
    thumb = os.path.join(d, f"{rid}.jpg")
    open(video, "wb").write(b"\0" * 2048)
    open(thumb, "wb").write(b"\xff\xd8\xff")
    db.update(rid, status="ready", outcome="complete", duration_s=672, size_bytes=2048,
              video_path=video, thumb_path=thumb, segments=3, keep=int(keep))
    return rid


def test_pages_render(client):
    rid = _add_ready(client)
    lib = client.get("/library")
    assert lib.status_code == 200 and "benchy" in lib.text and "11:12" in lib.text
    page = client.get(f"/library/{rid}")
    assert page.status_code == 200
    assert f'src="/recordings/{rid}/video"' in page.text and "Download" in page.text
    assert client.get("/library/99999").status_code == 404
    s = client.get("/settings")
    assert s.status_code == 200 and 'id="days"' in s.text
    assert client.get("/static/app.js").status_code == 200


def test_video_inline_for_playback_attachment_for_download(client):
    rid = _add_ready(client)
    inline = client.get(f"/recordings/{rid}/video")
    assert inline.status_code == 200
    assert inline.headers["content-disposition"].startswith("inline")
    dl = client.get(f"/recordings/{rid}/video?download=1")
    assert dl.headers["content-disposition"].startswith("attachment")
    part = client.get(f"/recordings/{rid}/video", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206


def test_keep_and_delete_api(client):
    rid = _add_ready(client)
    assert client.put(f"/api/recordings/{rid}/keep", json={"keep": True}).json()["keep"] is True
    assert client.app.state.db.get(rid)["keep"] == 1
    assert client.delete(f"/api/recordings/{rid}").json() == {"deleted": rid}
    assert client.delete(f"/api/recordings/{rid}").status_code == 404
    assert client.put(f"/api/recordings/{rid}/keep", json={"keep": True}).status_code == 404


def test_delete_refused_while_recording(client):
    db = client.app.state.db
    rid = db.create(title="live", gcode_file=None, trigger="manual", print_linked=False, work_dir="")
    assert client.delete(f"/api/recordings/{rid}").status_code == 409
    db.update(rid, status="error")


def test_retention_settings_api(client):
    r = client.put("/api/settings/retention", json={"days": 30, "gb": 50})
    assert r.status_code == 200 and r.json()["days"] == 30 and r.json()["gb"] == 50
    assert client.put("/api/settings/retention", json={"days": -1, "gb": 0}).status_code == 422
    client.put("/api/settings/retention", json={"days": 0, "gb": 0})


def test_display_filters():
    from app.main import fmt_duration, fmt_size

    assert fmt_duration(79.4) == "1:19" and fmt_duration(3725) == "1:02:05"
    assert fmt_duration(None) == "—"
    assert fmt_size(55528078) == "53.0 MB" and fmt_size(2 * 1024 ** 3) == "2.0 GB"


def test_camrec_cfg_is_valid_klipper_config():
    """The shipped macro file parses as Klipper's configparser would read it."""
    import configparser

    path = os.path.join(os.path.dirname(__file__), "..", "klipper", "camrec.cfg")
    cp = configparser.RawConfigParser(strict=True, inline_comment_prefixes=("#", ";"))
    cp.read(path, encoding="utf-8")
    assert set(cp.sections()) == {
        "gcode_macro CAMREC", "gcode_macro CAMREC_START", "gcode_macro CAMREC_PAUSE",
        "gcode_macro CAMREC_RESUME", "gcode_macro CAMREC_STOP",
    }
    assert "RESPOND PREFIX=camrec MSG={action}" in cp.get("gcode_macro CAMREC", "gcode")
