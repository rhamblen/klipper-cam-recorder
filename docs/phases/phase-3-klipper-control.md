# Phase 3 — Klipper control

**Completed 2026-12-19** at commit `82c8fb2`.

## What was built

- **`klipper/camrec.cfg`** — `CAMREC ACTION=START|PAUSE|RESUME|STOP` plus parameterless
  `CAMREC_START`, `CAMREC_PAUSE`, `CAMREC_RESUME`, `CAMREC_STOP` (Mainsail shows these as
  macro buttons). An unknown action raises a Klipper error. The macro only runs
  `RESPOND PREFIX=camrec MSG=<action>`; nothing else is installed on the printer.
- **Recorder** — `moonraker.parse_camrec` matches the console line `camrec <action>` (also
  with `//` or `echo:` in front); `Watcher` passes it from `notify_gcode_response` to
  `Recorder.klipper_command`. `Recorder.command(action, source)` is shared with the web
  buttons, so the rules are identical; a refused command is logged instead of raised.
- **Live page** — "Last command": action, source (Klipper or this page), time, and the reason
  if it was refused.

## Install on the printer

1. Back up: `cp -p printer.cfg printer.cfg.bak-YYYY-MM-DD`.
2. Copy `klipper/camrec.cfg` next to `printer.cfg`.
3. Add `[include camrec.cfg]` to `printer.cfg` (here: under `[include macros.cfg]`).
4. Needs `[respond]`, which Mainsail's `mainsail.cfg` already provides.
5. `FIRMWARE_RESTART` — **never during a print.**

## Decisions and surprises

- **RESPOND, not a Moonraker HTTP call** (ADR 0004). The recorder already holds the
  websocket, so the macro needs no URL, no `[gcode_shell_command]` and no Moonraker
  component; if the recorder is down, the line is just ignored.
- **Same rules as the web buttons.** A CAMREC STOP during a print suppresses auto-recording
  for the rest of that print, exactly as the Stop button does.
- The restart also loaded the owner's unrelated `CAM_LIGHT_ON`/`OFF` edits made earlier
  the same day; Klipper reported no config warnings.

## Verification

Printer idle, after `FIRMWARE_RESTART`, all seven macros loaded, no warnings. From the
console via Moonraker's gcode API:

| Command | Recorder | Last command |
|---|---|---|
| `CAMREC_PAUSE` (nothing recording) | idle | pause · klipper · refused "not recording" |
| `CAMREC ACTION=START` | recording, 1 piece | start · klipper |
| `CAMREC_PAUSE` | paused | pause · klipper |
| `CAMREC_RESUME` | recording, 2 pieces | resume · klipper |
| `CAMREC_STOP` | idle | stop · klipper |
| `CAMREC ACTION=BOGUS` | — | Klipper error "ACTION must be START, PAUSE, RESUME or STOP" |

Result: recording 5, "Manual 2026-12-19 12:40", 18.0 s from 2 pieces, `stopped`, no gaps.
48 tests locally, CI green.
