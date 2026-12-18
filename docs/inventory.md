# Inventory — starting state the build assumes

Real addresses are deliberately not recorded here (public repo); they live in the server's
`.env`.

| Item | Assumed state |
|---|---|
| Printer | Ender 3 class, Klipper + Moonraker + Mainsail on a Raspberry Pi, Moonraker API open on the LAN (trusted clients, no API key) |
| Nozzle camera | USB endoscope, YUYV only, 640×480 / 320×240, no MJPEG from the device |
| Camera service | crowsnest, endoscope as `[cam endoscope]` in ustreamer mode, served by nginx at `/webcam2/` (`?action=stream`, `?action=snapshot`) |
| Bed camera | Pi CSI camera at `/webcam/`, used by Obico; not recorded until Phase 4 |
| Pi load | Klipper, camera services and Obico's hardware H.264 encode — keep extra work off it |
| Pausing | `PAUSE`/`RESUME` macros, filament runout sensor with `pause_on_runout` — pauses really happen mid-print |
| Server | Unraid with the Compose Manager plugin, Compose ≥ 2.27, br0 macvlan network, appdata owned by `nobody:users` (99:100) |
| Storage | A 3D-printing share on the array for recordings; appdata for the database |
| Registry | GHCR under `rhamblen`, images built by GitHub Actions |
