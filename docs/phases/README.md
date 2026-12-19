# Phase build logs

One file per **completed** phase, named `phase-N-slug.md`, recording what was actually built
rather than what was planned. The plan lives in [`../project-plan.md`](../project-plan.md).

Each log covers:

- **What was built** — concrete artefacts, with file names and real identifiers (no real
  addresses: public repo).
- **How to reproduce** — the exact commands, in order, from a clean checkout.
- **Decisions and surprises** — what the plan got wrong; link any new ADR.
- **Verification** — what was checked, how, and the result.

- [Phase 0 — Repo, CI and deployment](phase-0-repo-ci-deploy.md)
- [Phase 1 — Recorder](phase-1-recorder.md)
- [Phase 2 — Web page](phase-2-web-page.md)
- [Phase 3 — Klipper control](phase-3-klipper-control.md)
