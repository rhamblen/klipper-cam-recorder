# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Phases map to minor versions (Phase 1 → 0.1.0).

## [Unreleased]

### Added

- **Phase 1 — recorder.**
  - Moonraker websocket watcher (`app/moonraker.py`): subscribes to `print_stats` state and
    filename, reconnects with back-off, re-subscribes after a Klipper restart.
  - Recorder state machine (`app/recorder.py`): a print starting records, a printer pause
    pauses, complete/cancelled/error ends it. Each run of recording is one MKV segment;
    when the print ends they are joined losslessly into one MP4 (`+faststart`) named
    `3dprint-YYMMDD-HHMM.mp4` from the print's start time, with a thumbnail. The G-code
    name is kept in the library.
  - Manual control: `POST /api/record/{start|pause|resume|stop}`. A manual pause holds
    through printer pauses; a manual stop holds for the rest of the print; a manual
    recording started while idle is taken over by the next print.
  - Lost camera stream: the segment ends (ffmpeg `-rw_timeout`), a new one starts with
    back-off (2/5/10/30 s), and the recording counts a gap.
  - Restart recovery: a container restart mid-print picks the same recording up again;
    otherwise unfinished recordings are finalised as `interrupted`.
  - SQLite library in `/config/recordings.db`; `GET /api/recordings`,
    `GET /recordings/{id}/video` and `/thumb`; `GET /api/status`.
  - `/health` also reports the recorder state and the Moonraker websocket.
  - Settings `CR_CRF` (default 23) and `CR_PRESET` (default `veryfast`).
  - Automatic recordings start at the print's **first extrusion** (Klipper's
    `print_stats.filament_used` leaving 0), not when the job starts: on the first real print
    the job ran 701 s, of which only 260 s was printing — heating, homing and meshing came
    first. The recorder shows `waiting` meanwhile. `CR_START_AT=job` restores the old start.
  - The once-a-minute health check no longer fills the container log.
- Tests for the state machine, the Moonraker messages and real ffmpeg (a fake MJPEG camera
  over HTTP: two segments joined, and a lost stream). CI installs ffmpeg to run them.

### Phase 0

- Phase 0 skeleton: FastAPI app with `/health` (reports Moonraker, camera snapshot, ffmpeg
  and both data folders separately) and a Live page showing the camera stream, with the
  running version and commit in the footer.
- Docker image (Python 3.13 + ffmpeg, runs as 99:100) and a GitHub Actions workflow that
  tests, smoke-tests the image and publishes it to GHCR.
- `deploy/docker-compose.yml` and `.env.example` for Unraid Compose Manager on br0 with a
  static IP and fixed MAC.
- Docs: project plan, architecture, deployment, ai-context, inventory and ADRs 0001–0005.

### Fixed

- A blank `STREAM_URL=` / `SNAPSHOT_URL=` in `.env` now falls back to the default camera
  URLs. Compose passes blank values as empty strings, which left the camera URLs empty.
