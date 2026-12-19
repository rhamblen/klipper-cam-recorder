# Project plan

## Status

| Phase | Version | Status |
|---|---|---|
| 0 · Repo, CI, deploy | — | ☑ done 2026-12-18 ([log](phases/phase-0-repo-ci-deploy.md)) |
| 1 · Recorder | 0.1.0 | ☑ done 2026-12-18 ([log](phases/phase-1-recorder.md)) |
| 2 · Web page | 0.2.0 | ☑ done 2026-12-18 ([log](phases/phase-2-web-page.md)) |
| 3 · Klipper control | 0.3.0 | ☑ done 2026-12-19 ([log](phases/phase-3-klipper-control.md)) |
| 4 · Optional extras | 0.4.0+ | ☐ |

☐ not started · ◐ in progress · ☑ done

## Phase 0 — Repo, CI and deployment

- **Objective:** a published image running on the server, proving the network path to the
  printer and camera before any recording code exists.
- **What we build:** repo skeleton and docs; FastAPI app with `/health` and a Live page;
  Dockerfile; CI that tests, smoke-tests and publishes to GHCR; compose + `.env.example`.
- **Prerequisites:** GitHub repo; the camera streaming through ustreamer; Compose Manager
  on the server.
- **Deliverables:** `ghcr.io/rhamblen/klipper-cam-recorder:latest`; the stack running on br0.
- **Why:** deployment and networking (br0, MAC, GHCR visibility, share permissions) are
  where these projects usually stall. Settling them first keeps Phase 1 about recording.
- **Exit criteria:** `/health` on the server shows `moonraker`, `camera`, `ffmpeg`,
  `config_dir` and `recordings_dir` all `ok`; the Live page shows the stream; the footer
  shows the commit CI built.

## Phase 1 — Recorder

- **Objective:** every print recorded with no manual steps.
- **What we build:**
  - Moonraker websocket client subscribed to `print_stats` (state, filename) and
    `notify_gcode_response`, reconnecting on its own.
  - Recorder state machine: `idle → recording ⇄ paused → finalising → idle`.
  - ffmpeg per segment: MJPEG stream in, H.264 out (`libx264 -preset veryfast`), written as
    MKV so a crash leaves a playable file. Pause ends a segment; resume starts the next.
  - Finalise: concat the segments with `-c copy` into one MP4 with `+faststart`, then
    delete the segments. Thumbnail from a mid-print frame.
  - SQLite library: print file, start/end, duration, size, outcome, segment count.
  - Stream loss handling: retry with backoff, note the gap, carry on in a new segment.
  - REST API: `GET /api/status`, `POST /api/record/{start|pause|resume|stop}`,
    `GET /api/recordings`.
- **Prerequisites:** Phase 0 deployed and healthy.
- **Deliverables:** recordings in `/recordings`, the database in `/config`.
- **Why:** this is the core value; the web page is a view onto it.
- **Exit criteria:** a short test print with a manual pause gives one MP4, with the paused
  time cut out, listed in `/api/recordings` with outcome `completed`.

## Phase 2 — Web page

- **Objective:** everything usable from a browser or phone.
- **What we build:** Live page (stream, state, file, elapsed, Start/Pause/Stop); Library
  (thumbnail, date, file, duration, size, outcome; play in the page, download, delete);
  Settings (retention by days and/or GB, applied after each recording). htmx for live
  status without page reloads.
- **Exit criteria:** start, pause and stop from the page; play back a recording on a phone.

## Phase 3 — Klipper control

- **Objective:** recording controllable from Klipper itself.
- **What we build:** a `CAMREC ACTION=START|PAUSE|RESUME|STOP` macro that emits
  `RESPOND PREFIX=camrec MSG=<action>`; the recorder acts on those console lines. Example
  hooks for START_PRINT/END_PRINT and Mainsail macro buttons. Manual commands override
  the automatic state until the next print.
- **Prerequisites:** SSH to the printer; a `FIRMWARE_RESTART` between prints.
- **Exit criteria:** each action works from the Klipper console during a print.

## Phase 4 — Optional extras

- Second camera (the fixed bed camera) recorded alongside, one row per print with both.
- Sped-up exports (10× / 30×) made on demand from a recording.
- Remote access through the Cloudflare tunnel, with a login in front.
- Home Assistant: recording state as a sensor; notifications when a recording is ready.

## Open decisions

| Decision | Default | Decide by |
|---|---|---|
| ~~br0 static IP and MAC~~ | Decided: UR3 app block, MAC per the `02:<server>:<GPUs>:<name>` scheme (values in the server's `.env`) | done |
| ~~Record during a pause?~~ | Decided: no, cut it (ADR 0003) | done |
| ~~Frame rate~~ | Decided: native (~11.4 fps measured), wall-clock timestamps, VFR | done |
| ~~Keep segments after joining?~~ | Decided: no (kept only if the join fails) | done |
| ~~When does an auto recording start?~~ | Decided: first extrusion (`CR_START_AT`) | done |
| ~~Retention default~~ | Decided: off until set in Settings (auto-deleting footage nobody asked to delete would surprise); ★ Keep exempts a recording | done |
