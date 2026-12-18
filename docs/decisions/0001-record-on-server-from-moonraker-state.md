# 0001 — Record on the server, triggered by Moonraker's print state

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The nozzle camera is a USB endoscope on the printer's Raspberry Pi, served as MJPEG by
ustreamer. Recording needs a trigger (print start, pause, end) and somewhere to encode.

The Pi already runs Klipper, the camera services and Obico's hardware H.264 encoder.
Klipper is timing-sensitive, and extra CPU on the Pi risks print quality.

Klipper itself can't make HTTP calls without the third-party `gcode_shell_command`
extension. moonraker-timelapse records frame captures, not real-time video, and parks the
head, which is pointless for a camera on the toolhead.

## Decision

Run the recorder in a container on the Unraid server. It pulls the existing MJPEG stream
over the LAN and encodes H.264 on the server's CPU. It keeps a websocket open to Moonraker
and follows `print_stats.state`: `printing` records, `paused` pauses, and
`complete`/`cancelled`/`error` ends the recording.

## Consequences

- Every print is recorded with no printer-side changes; runout pauses are covered for free.
- The Pi's only extra load is one more MJPEG stream client, which ustreamer serves cheaply.
- If the server or network is down, prints aren't recorded. That's acceptable: recording is
  a convenience, not part of printing.
- A short delay at print start is possible while the websocket update arrives and ffmpeg
  connects (about a second). The first layer's start may be missed by that much.
