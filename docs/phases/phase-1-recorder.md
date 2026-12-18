# Phase 1 — Recorder

**Completed 2026-12-18** at commit `f6000d4`.

## What was built

- **`docker/app/moonraker.py`** — websocket watcher. Subscribes to `print_stats`
  `state`, `filename` and `filament_used`; keeps a merged copy of partial updates; reconnects
  with back-off (2/5/10/30 s); re-subscribes on `notify_klippy_ready` or a subscribe error.
- **`docker/app/recorder.py`** — state machine (`idle → waiting → recording ⇄ paused`,
  finalising in the background). `on_print_state` is a reconcile, so repeated or missed
  updates are harmless. Rules are in the module docstring.
- **`docker/app/ffmpeg.py`** — one ffmpeg per segment: MJPEG over HTTP with wall-clock
  timestamps → H.264 (`libx264 -preset veryfast -crf 23`, yuv420p, GOP 60, VFR) in MKV;
  `-rw_timeout 15s` ends a stalled stream. Stop is SIGINT, then kill after 10 s. Join is the
  concat demuxer with `-c copy -movflags +faststart`; thumbnail from the midpoint.
- **`docker/app/db.py`** — SQLite `/config/recordings.db`, table `recordings`.
- **API** — `GET /api/status`, `POST /api/record/{start,pause,resume,stop}`,
  `GET /api/recordings`, `GET /recordings/{id}/video` (supports Range), `/thumb`.
- **Files** — segments in `/recordings/.work/<id>/seg-NNN.mkv`, finished video
  `/recordings/3dprint-YYMMDD-HHMM.mp4` (`-2` if taken), thumbnail `/config/thumbs/<id>.jpg`.
- **Settings** — `CR_START_AT` (`extrusion` default, or `job`), `CR_CRF`, `CR_PRESET`.
- **Tests** — 30 in CI: state machine with fake segments (pauses, manual overrides, lost
  stream, restart recovery, extrusion wait), Moonraker messages, and real ffmpeg against a
  fake MJPEG camera over HTTP (two segments joined; a lost stream ends the segment).

## How to reproduce

From a clean checkout: `pip install -r requirements-dev.txt && pytest -q` (the two ffmpeg
tests need ffmpeg on Linux; CI installs it). Deploy: push to `main`, then Compose Manager →
**Update Stack**.

## Decisions and surprises

- **"printing" isn't printing.** Klipper reports `printing` from the start of the job. On the
  first real print the job ran 701 s, of which 260 s was printing: heating, homing and
  meshing came first. Automatic recordings now wait for `print_stats.filament_used` to leave
  0, which on this printer is START_PRINT's prime line. `print_stats.info.current_layer` was
  no use: it's null because the slicer doesn't emit `SET_PRINT_STATS_INFO`.
- **The previous job's `filament_used` doesn't leak.** Klipper resets it in the same step that
  switches to `printing`, so a new job is seen with 0 and waits. Confirmed live.
- **The camera's frame rate wanders** (15 requested, about 11.4 delivered), so frames are
  stamped with the wall clock and written at a variable rate: playback runs at real speed.
- **File names** — `3dprint-YYMMDD-HHMM.mp4` (the owner's choice) from when *recording*
  started. With the extrusion wait, that is some minutes after the job start shown in
  Mainsail's history. The G-code name is kept in the library.
- **Storage** — the first deploy created `/mnt/user/3dprint`, which made an unconfigured
  Unraid share. Recordings moved to `data-and-backups/3dprint-recordings` (generated output;
  `media` is scanned by Plex). The docs now say to use a folder inside an existing share.
- **Log noise** — the minutely health check (httpx and uvicorn access lines) is filtered out.

## Verification

| Test | Result |
|---|---|
| Manual start → pause 5 s → resume → stop (printer idle) | 2 segments → one 14.96 s MP4 (8 s + 6 s + ffmpeg start-up), 640×480 H.264, 171 frames; Range requests answered 206 |
| Real print, job-start trigger, two pauses from Mainsail | 3 segments → one 672 s MP4, outcome `complete`; job 701 s, so the ~30 s of pauses were cut |
| Real print with the extrusion wait (`f6000d4`) | Job started 17:06:57, `waiting` until 17:13:50 (prime line), recording 79.4 s against Moonraker's 80 s `print_duration`; thumbnail shows the part being printed |
| Restart mid-print, stream loss | Covered by tests only (not forced live) |
