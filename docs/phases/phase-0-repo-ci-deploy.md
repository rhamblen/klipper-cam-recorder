# Phase 0 — Repo, CI and deployment

**Completed 2026-12-18** at commit `b9f1678`.

## What was built

- **App** (`docker/app/`): FastAPI on port 8080. `/health` reports `moonraker`, `camera`
  (snapshot), `ffmpeg`, `config_dir` and `recordings_dir` separately and always answers.
  `/` is the Live page: the camera stream loaded by the browser straight from the
  printer, placeholder controls, and the version + commit in the footer.
- **Image** `ghcr.io/rhamblen/klipper-cam-recorder` — Python 3.13 slim (trixie) + ffmpeg
  7.1, runs as 99:100, Docker healthcheck on `/health`. amd64 only.
- **CI** (`.github/workflows/docker-publish.yml`): pytest → build → smoke test (server up,
  ffmpeg present, page renders) → push `:latest` + `:sha-<short>`.
- **Deploy** (`deploy/`): compose for Compose Manager on br0 with IP and MAC on the
  endpoint; `.env.example`.
- **Docs:** README, CLAUDE.md, project plan, architecture, deployment, ai-context,
  inventory, ADRs 0001–0005.

## How to reproduce

```bash
git clone https://github.com/rhamblen/klipper-cam-recorder && cd klipper-cam-recorder
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
# local run against a printer (ffmpeg shows "missing" unless installed locally)
cd docker && MOONRAKER_URL=http://<printer> CR_DATA_DIR=/tmp CR_RECORDINGS_DIR=/tmp \
  ../.venv/bin/uvicorn app.main:app --port 8099
```

Server: follow [../deployment.md](../deployment.md).

## Decisions and surprises

- **Blank `.env` values arrive as empty strings.** `STREAM_URL=` in `.env` is passed by
  Compose as `""`, not left unset, so the first deploy had empty camera URLs. Fixed in
  `b9f1678`: blank counts as unset (`config._env`), with a test.
- **Compose Manager's folder mode** stores the stack as `compose.yaml` + `.env` in the
  appdata folder, and creates `compose.yaml` containing just `services:`. The compose file
  and env file are edited separately in the UI; pasting env lines into the compose file
  fails with "top-level object must be a mapping". The deployment doc now says so.
- **MAC scheme** on the servers is `02:<server>:<GPU count>:<3-byte ASCII name>`; this
  container uses no GPU, so its third byte is `00`. Confirmed against every running UR3
  container. ADR 0005 stands.
- No Docker on the dev PC, so the image is only exercised in CI and on the server.

## Verification

On the server after **Update Stack** to `b9f1678`:

```json
{"server":"ok","version":"0.1.0-dev","build":"b9f1678",
 "moonraker":{"status":"ok","klippy_state":"ready"},
 "camera":{"status":"ok","bytes":37173},
 "ffmpeg":{"status":"ok","version":"ffmpeg version 7.1.6-0+deb13u1 ..."},
 "config_dir":{"status":"ok","path":"/config"},
 "recordings_dir":{"status":"ok","path":"/recordings"}}
```

- Container `Up (healthy)`, on br0 with the planned IP and MAC, user `99:100`.
- Live page stream points at the printer's `/webcam2/?action=stream`; footer
  `v0.1.0-dev (b9f1678)`.
- `docker pull` of `:latest` works anonymously, so the GHCR package is public.
