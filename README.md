# klipper-cam-recorder

**Records a Klipper printer's camera for every print, automatically — pausing when the
print pauses — with a web page for the live view, manual control and a library of
recordings to play back.**

Built for a nozzle-mounted endoscope, where a timelapse doesn't work (the camera rides on
the toolhead, so every frame catches it somewhere else). Real-time footage is what's
useful: first-layer squish, blobs, stringing and what happened just before a failure.
A sped-up copy can always be made afterwards.

## What it does

| Phase | Feature | Status |
|---|---|---|
| 0 | Repo, CI-published image, `/health`, live view page | ☑ |
| 1 | Records automatically from Moonraker's print state, from the first extrusion; pause cuts the recording, the pieces are joined into one MP4 per print | ☑ |
| 2 | Web page: live view, Start/Pause/Stop, library with playback (up to 16×), download, keep, delete, clean-up | ☑ |
| 3 | `CAMREC` Klipper macro to control recording from the console, macros or Mainsail buttons | ☑ |
| 4 | Optional: second camera, sped-up exports, remote access with login | ☐ |

The full roadmap is in [docs/project-plan.md](docs/project-plan.md).

## How it works

```
Klipper/Moonraker (printer)                    klipper-cam-recorder (server)
  print_stats: printing/paused/complete ──websocket──►  watcher ──► recorder (ffmpeg)
  CAMREC macro → "camrec: start|pause|stop" ─────────►     │            │
camera MJPEG stream (ustreamer) ◄──────── pulls ───────────┘            ▼
                                                         /recordings/<date>_<file>.mp4
Browser ──► web page: Live · Controls · Library                SQLite library in /config
```

- **Automatic** — it follows Moonraker's print state, so every print is recorded with no
  printer-side changes, including pauses from a filament runout.
- **Off the printer** — recording and encoding run on the server; the printer's computer
  does no extra work.
- **One file per print** — paused time is cut out; the pieces are joined without re-encoding
  into an MP4 that plays in any browser.

More in [docs/architecture.md](docs/architecture.md).

## Stack

Python 3.13 · FastAPI · Jinja2 · ffmpeg (H.264) · SQLite · Docker, published to GHCR by
GitHub Actions · deployed with Unraid's Compose Manager.

## Install (Unraid)

The server needs only two files, [`deploy/docker-compose.yml`](deploy/docker-compose.yml)
and a `.env` made from [`deploy/.env.example`](deploy/.env.example). Put both in
`/mnt/user/appdata/klipper-cam-recorder/`, then **Compose Up** in Compose Manager. Update
later with **Update Stack**. Step by step: [docs/deployment.md](docs/deployment.md).

## Repo layout

```
docker/            image: Dockerfile + app/ (FastAPI, templates, static)
deploy/            docker-compose.yml + .env.example — all the server needs
tests/             pytest suite (gates the image publish)
docs/              plan, architecture, deployment, ai-context, decisions/, phases/
.github/workflows/ build, smoke-test and publish to GHCR
```

## Status

Phases 0–3 done and deployed: every print is recorded and browsable, and recording can be controlled from Klipper with `CAMREC`. See [CHANGELOG.md](CHANGELOG.md).

## Licence

MIT — see [LICENSE](LICENSE).
