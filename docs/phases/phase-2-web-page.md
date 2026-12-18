# Phase 2 — Web page

**Completed 2026-12-18** at commit `c43da64`.

## What was built

- **Live** (`/`) — camera stream (loaded by the browser from the printer), state badge
  (idle / waiting for the first layer / recording / paused), Start/Pause/Resume/Stop, current
  recording, elapsed, pieces/gaps, printer state, last problem, and notes for a manual pause
  or stop. Polls `/api/status` every 2 s.
- **Library** (`/library`) — thumbnail grid (length, date, outcome badge, ★ if kept) with
  totals: count, footage, size, free disk. Two tiles per row under 560 px.
- **Recording** (`/library/{id}`) — HTML5 player (`preload="metadata"`, thumbnail as poster)
  with 1×/2×/5×/10×/16× speed via `playbackRate`; details; Download (`?download=1` →
  attachment); ★ Keep; Delete with confirmation.
- **Settings** (`/settings`) — clean-up by days and/or GB; shows the `.env` values in force.
- **`docker/app/library.py`** — `delete` (refuses unless `ready`/`error`), retention
  (`apply_retention`: by age, then oldest-first by size; skips kept and in-progress),
  `usage`. Runs after each recording is ready, hourly, and when settings are saved.
- **Database** — `settings` table (`retention_days`, `retention_gb`) and a `keep` column,
  added on start to an existing database (`MIGRATIONS` in `db.py`).
- **Display names** — `recorder.display_title` strips PrusaSlicer's
  `_<time>_<layer>mm_<temp>C_<material>_<printer>` suffix and underscores.
- **Front end** — server-rendered Jinja templates, one plain-JS file (`static/app.js`), no
  framework or build step, styles following the owner's other projects.

## How to reproduce

`pytest -q` (46 tests in CI). Local preview without touching the printer:
`CR_AUTOSTART=0 MOONRAKER_URL=http://<printer> CR_DATA_DIR=… CR_RECORDINGS_DIR=…
uvicorn app.main:app --port 8099` from `docker/`.

## Decisions and surprises

- **Retention off by default.** The plan suggested 30 days or 50 GB. Deleting footage
  nobody asked to delete would surprise, so it's off until set, with ★ Keep as an exemption.
  Size: about 300 MB per hour of printing at CRF 23.
- **No htmx.** The owner's other web project vendors htmx; here, a few `fetch` calls in one
  small script did the job without adding a vendored file.
- **Video inline vs attachment.** `FileResponse(filename=…)` defaults to an attachment;
  playback uses `inline` and Download adds `?download=1`.
- **Long slicer names** buried the part name in the grid, so the display name is cleaned
  and the full G-code name stays on the recording page.

## Verification

- Pages checked in the browser at desktop and phone width against copies of real recordings:
  player loads (79.4 s, 640×480), the 10× speed button works, Keep toggles, Delete removes
  the video and thumbnail and returns to the Library.
- Deployed `c43da64`: the owner used the Library and the speed controls on the server.
- Live print after deploying: the Live page showed `waiting` during heating and meshing; the
  job started 17:40:10, recording started 17:46:41 (first extrusion), result 78.9 s against
  a 79 s `print_duration`, `complete`, one piece, no gaps, thumbnail present.
