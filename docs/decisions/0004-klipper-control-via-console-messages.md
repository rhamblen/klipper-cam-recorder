# 0004 — Klipper control through `RESPOND` console messages

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The owner wants recording controllable from Klipper itself (start, pause, stop), not only
from the print state and the web page. Klipper has no HTTP client. The options were:

- `gcode_shell_command` (a third-party extension) running `curl` — extra install on the Pi
  and a shell escape hatch in Klipper.
- Moonraker `[notifier]` (Apprise) — meant for notifications, awkward for control.
- A `RESPOND` line in the console — built in.

## Decision

A `CAMREC ACTION=START|PAUSE|RESUME|STOP` macro runs `RESPOND PREFIX=camrec MSG=<action>`.
Moonraker forwards every console line to websocket clients as `notify_gcode_response`, and
the recorder, already connected for the print state, acts on lines starting `camrec`.

## Consequences

- Nothing to install on the Pi beyond the macro text.
- Works from the console, from other macros (START_PRINT, END_PRINT, PAUSE) and from
  Mainsail's macro buttons.
- If the recorder isn't connected when the line is sent, the command is lost. The automatic
  print-state trigger still applies, so the main case is covered.
- A manual command overrides the automatic state until the next print starts.
