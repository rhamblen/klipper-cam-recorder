"""Settings, all from environment variables (set in deploy/.env on the server)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    # Blank counts as unset: compose passes `STREAM_URL=` from .env as an empty string
    return os.environ.get(name, "").strip() or default


@dataclass(frozen=True)
class Settings:
    # Moonraker base URL, e.g. http://192.168.1.50 (no trailing slash needed)
    moonraker_url: str
    # The camera's MJPEG stream and snapshot URLs. ffmpeg records from the stream;
    # the snapshot is used for health checks and library thumbnails.
    stream_url: str
    snapshot_url: str
    # Paths inside the container. Fixed by the image; the host side is chosen in compose.
    data_dir: str
    recordings_dir: str
    # Stamped by CI (the git commit the image was built from); blank for local runs.
    app_build: str


def load() -> Settings:
    moonraker = _env("MOONRAKER_URL", "http://127.0.0.1").rstrip("/")
    return Settings(
        moonraker_url=moonraker,
        stream_url=_env("STREAM_URL", f"{moonraker}/webcam2/?action=stream"),
        snapshot_url=_env("SNAPSHOT_URL", f"{moonraker}/webcam2/?action=snapshot"),
        data_dir=_env("CR_DATA_DIR", "/config"),
        recordings_dir=_env("CR_RECORDINGS_DIR", "/recordings"),
        app_build=_env("APP_BUILD")[:7],
    )
