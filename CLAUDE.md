# Project instructions — phased build repo

> Repo-specific conventions. Universal rules (how to publish a GitHub release) live in the
> global `~/.claude/CLAUDE.md`. Start a cold session by reading
> [docs/ai-context.md](docs/ai-context.md).

## Documentation conventions

- **README.md** — one-line what + why; features by phase; stack; layout; status; licence.
- **docs/project-plan.md** — phased roadmap with a live status table
  (☐ not started · ◐ in progress · ☑ done) and an **Open decisions** section. Each phase:
  Objective · What we build · Prerequisites · Deliverables · Why · Exit criteria.
- **docs/architecture.md** — design principles, trade-offs, topology.
- **docs/ai-context.md** — cold-start map for the next AI session. Dense and factual.
- **docs/decisions/NNNN-title.md** — ADRs: Status, Date, Context, Decision, Consequences.
- **docs/inventory.md** — the starting-state facts the build assumes.
- **docs/phases/phase-N-slug.md** — one build log per **completed** phase.
- **CHANGELOG.md** — Keep a Changelog + SemVer; `[Unreleased]` accumulates; update every phase.

Phases map to minor versions (Phase 1 → v0.1.0). Releases only when explicitly asked.

## Public repo: no real addresses

Never commit a real IP, MAC, hostname, key or token. Real values live only in the server's
`.env` (gitignored). Examples use `192.168.1.50`-style placeholders.

## Versioning — the footer shows the running build

`docker/app/__init__.py` `__version__` is the single source of truth. It carries `-dev`
while developing. `tests/test_version.py` keeps it in step with CHANGELOG. On release
vX.Y.Z: drop `-dev`, promote `[Unreleased]` → `[X.Y.Z] — date`, run the tests, tag, then
bump to the next `-dev`.

## Deploying — CI builds, the user deploys

Pushing to `main` runs the tests, smoke-tests the image and publishes `:latest` + `:sha-…`
to GHCR. A `v*` tag also publishes `:X.Y.Z` / `:X.Y`. **A local edit isn't deployable
until it's pushed.**

The server holds only `docker-compose.yml` + `.env` in
`/mnt/user/appdata/klipper-cam-recorder/` (UR3). **The user edits those files and runs
Compose Up / Update Stack themselves.** Claude's job is to tell them exactly what to
change (full file, or the exact lines) and what to check afterwards — never to deploy on
the server directly.

## Printer-side changes

Changes on the printer's Pi (e.g. the Phase 3 `CAMREC` macro) are made over SSH with a
dated backup first (`macros.cfg.bak-YYYY-MM-DD`). They need a `FIRMWARE_RESTART`, which
must never be done while a print is running. Always confirm with the user before
starting or restarting anything on the printer.
