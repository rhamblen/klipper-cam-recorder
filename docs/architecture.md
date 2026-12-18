# Architecture

## Topology

```
┌──────────── printer (Raspberry Pi) ────────────┐        ┌──────── server (Unraid) ─────────┐
│ Klipper ── Moonraker :80  ─── websocket ───────┼───────►│ klipper-cam-recorder  (br0 IP)  │
│ crowsnest/ustreamer  /webcam2/ ── MJPEG ───────┼───────►│   watcher · recorder · web :8080 │
└────────────────────────────────────────────────┘        │   /config  (SQLite, settings)    │
                                                          │   /recordings (MP4 per print)    │
                         browser ── http://<ip>:8080 ────►└──────────────────────────────────┘
```

The browser's live view loads the stream straight from the printer's ustreamer; only
recording traffic goes through the container.

## Design principles

- **Zero printer-side requirements for the core feature.** Print state comes from
  Moonraker, which already publishes it. Klipper control (Phase 3) is an addition, not a
  dependency.
- **Keep load off the printer's Pi.** It runs Klipper, the camera and Obico's encoder.
  Encoding happens on the server.
- **Never lose footage to a crash.** Segments are written as MKV, playable even when ffmpeg
  is killed mid-write. They become MP4 only when the print ends.
- **The server holds config, not code.** The image comes from GHCR; the server has only
  `docker-compose.yml` and `.env`.
- **Health tells you which link is broken.** `/health` reports each dependency on its own
  and always answers.

## Key trade-offs

| Choice | Alternative | Why |
|---|---|---|
| Follow Moonraker's print state | Klipper macros calling a webhook | Klipper can't make HTTP calls without an extra shell-command extension; Moonraker already publishes state, including runout pauses (ADR 0001) |
| Pause = new segment, joined at end | Keep recording through pauses | No minutes of a still nozzle; joining with `-c copy` is fast and lossless (ADR 0003) |
| Klipper control via console messages | Moonraker `[notifier]` / shell commands | `RESPOND` lines already reach every websocket client; nothing to install (ADR 0004) |
| H.264 on server CPU | NVENC on the GPU | 640×480 costs very little CPU; the GPU is shared with other AI workloads |
| Real-time recording | Timelapse | A toolhead camera's frames don't line up between captures; real-time footage is what's useful for diagnosis |
| br0 static IP + fixed MAC | Published port on the host | Matches the rest of the estate; one named client in UniFi (ADR 0005) |

## Camera

USB endoscope, YUYV only (640×480 or 320×240), served by crowsnest in ustreamer mode,
which encodes MJPEG. The recorder reads that MJPEG stream; ffmpeg never touches the USB
device, so the camera stays shared with Mainsail.
