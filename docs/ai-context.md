# AI context — read this first

Cold-start map for the next AI session. Dense and factual, not for end users.

## Purpose

Server-side recorder for a Klipper printer's nozzle camera: records every print
automatically, cuts out pauses, one MP4 per print, web page with live view, controls and
a library. Owner: rhamblen. Public repo.

## How to work here

- Conventions: [../CLAUDE.md](../CLAUDE.md). Plan and status: [project-plan.md](project-plan.md).
- **Never commit real IPs, MACs, hostnames or keys.** Placeholders only.
- **The user deploys.** Push to `main` → CI publishes to GHCR → tell the user exactly what to
  change in the server's `docker-compose.yml` / `.env` and to run Update Stack. Don't deploy
  on the server yourself.
- **Printer safety:** never `FIRMWARE_RESTART` or restart Klipper during a print; confirm
  with the user before anything that starts, stops or restarts the printer. Read-only
  Moonraker queries are fine.
- **Don't open the MJPEG stream with a plain HTTP client** (curl, httpx without a byte
  limit): it never ends and hangs the command. Use `?action=snapshot`.
- No Docker on the dev PC: the image is only built and smoke-tested in CI. Run `pytest`
  locally.

## Environment

| Thing | Where |
|---|---|
| App code | `docker/app/` (FastAPI). Entry `app.main:app`, port 8080. `moonraker.py` watcher → `recorder.py` state machine → `ffmpeg.py`; `db.py` SQLite |
| Pages | `/` Live, `/library`, `/library/{id}` player, `/settings`. Plain JS in `static/app.js` (no framework, no build) |
| API | `GET /api/status`, `POST /api/record/{start,pause,resume,stop}`, `GET /api/recordings`, `DELETE /api/recordings/{id}`, `PUT /api/recordings/{id}/keep`, `PUT /api/settings/retention`, `GET /recordings/{id}/video[?download=1]`, `/thumb` |
| Library | `library.py`: delete, retention (settings table keys `retention_days`, `retention_gb`; off by default), usage |
| Files | segments `/recordings/.work/<id>/seg-NNN.mkv` → `/recordings/3dprint-YYMMDD-HHMM.mp4` (start time; `-2` if taken); db `/config/recordings.db`; thumbs `/config/thumbs/<id>.jpg` |
| Version | `docker/app/__init__.py` `__version__` (footer); `tests/test_version.py` checks CHANGELOG |
| Settings | env vars, read in `docker/app/config.py`: `MOONRAKER_URL`, `STREAM_URL`, `SNAPSHOT_URL`, `CR_DATA_DIR` (/config), `CR_RECORDINGS_DIR` (/recordings), `APP_BUILD` |
| Image | `ghcr.io/rhamblen/klipper-cam-recorder` (`:latest`, `:sha-xxxxxxx`, `:X.Y.Z`) |
| CI | `.github/workflows/docker-publish.yml`: pytest → build → smoke test → push (amd64) |
| Server stack | Compose Manager project `klipper-cam-recorder`, folder `/mnt/user/appdata/klipper-cam-recorder/` (compose + .env + config/) |
| Camera stream | `<MOONRAKER_URL>/webcam2/?action=stream` (MJPEG from ustreamer), snapshot `?action=snapshot` |

## Moonraker facts the recorder relies on (Phase 1)

- Websocket at `ws://<host>/websocket`, JSON-RPC 2.0.
- Subscribe: `printer.objects.subscribe` with `{"objects": {"print_stats": ["state", "filename"]}}`.
  Updates arrive as `notify_status_update`.
- `print_stats.state`: `standby`, `printing`, `paused`, `complete`, `cancelled`, `error`.
- Console lines arrive as `notify_gcode_response`; `RESPOND PREFIX=camrec MSG=start`
  appears as `camrec start`.
- After a Klipper restart, `notify_klippy_ready` → re-subscribe.
- `print_stats.filament_used` is 0 until the first extrusion (on this printer START_PRINT's
  prime line, after heating/homing/meshing). Auto recordings wait for it (`CR_START_AT`).
- `print_stats.info.current_layer` is null: the slicer doesn't emit `SET_PRINT_STATS_INFO`.

## Build phases

| Phase | Status | Log |
|---|---|---|
| 0 Repo, CI, deploy | ☑ | [phase-0](phases/phase-0-repo-ci-deploy.md) |
| 1 Recorder | ☑ | [phase-1](phases/phase-1-recorder.md) |
| 2 Web page | ☑ | [phase-2](phases/phase-2-web-page.md) |
| 3 Klipper control | ☑ | [phase-3](phases/phase-3-klipper-control.md) |
| 4 Extras | ☐ | — |

## Gotchas

- `mac_address` must be on the br0 endpoint next to `ipv4_address`; the service-level key
  is dropped by Docker Engine ≥ 25 when an IP is pinned.
- Compose Manager: don't run `docker compose` from a shell in the stack folder; `name:` is
  pinned anyway.
- The GHCR package must be public, or the server must `docker login ghcr.io` (it is public).
- Blank `.env` values reach the app as empty strings: `config._env` treats blank as unset.
- Compose Manager folder mode: stack is `compose.yaml` + `.env` in the appdata folder; the
  UI edits them separately. MAC scheme `02:<server>:<GPU count>:<ASCII name>`, CPU-only → `00`.
