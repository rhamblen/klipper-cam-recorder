# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Phases map to minor versions (Phase 1 → 0.1.0).

## [Unreleased]

### Added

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
