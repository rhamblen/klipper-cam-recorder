# 0002 — Build images in CI; the server holds only compose + .env

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The owner's other server projects (e.g. webnovel-to-epub-scraper, ADR 0011 there) settled
on images built by GitHub Actions and published to GHCR, with Unraid's Compose Manager
pulling them. Copying source onto the server once led to a deleted database, and it makes
the running build impossible to identify.

## Decision

- Push to `main` → tests → image smoke test → publish `:latest` and `:sha-<short>`.
  A `v*` tag also publishes `:X.Y.Z` and `:X.Y`.
- The server keeps only `docker-compose.yml` and `.env`, in one folder with the database:
  `/mnt/user/appdata/klipper-cam-recorder/`.
- The owner edits those files and runs Compose Up / Update Stack. The AI assistant says
  exactly what to change but doesn't deploy.
- The web page footer shows the version and commit.

## Consequences

- A local edit isn't deployable until it's pushed.
- A failing test suite never becomes the deployed image.
- The GHCR package must be public (or the server logged in to GHCR).
- amd64 only: the server is amd64, and nothing else runs the image.
