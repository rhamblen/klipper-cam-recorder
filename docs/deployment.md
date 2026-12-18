# Deployment

Runs as a published image from GHCR, with Unraid's Compose Manager. Nothing is built on the
server. Why: [ADR 0002](decisions/0002-ci-built-images-compose-deploy.md).

## First install

1. **Make the GHCR package public** (once): GitHub → the repo → Packages →
   `klipper-cam-recorder` → Package settings → Change visibility → Public. Otherwise the
   server needs `docker login ghcr.io` first.
2. **Create the folders** on the server:

   ```bash
   mkdir -p /mnt/user/appdata/klipper-cam-recorder/config
   mkdir -p /mnt/user/data-and-backups/3dprint-recordings
   chown -R 99:100 /mnt/user/appdata/klipper-cam-recorder /mnt/user/data-and-backups/3dprint-recordings
   ```

   Put recordings inside an existing share. A new top-level folder under `/mnt/user`
   becomes a new, unconfigured Unraid share.

3. **Add the stack** in Compose Manager (Docker tab → Add New Stack), named
   `klipper-cam-recorder`, with its folder set to `/mnt/user/appdata/klipper-cam-recorder`.
   Compose Manager saves the stack as `compose.yaml` + `.env` in that folder.
   - **Edit Stack → Compose File:** paste the whole of
     [`docker-compose.yml`](../deploy/docker-compose.yml), replacing the blank `services:`.
   - **Edit Stack → Env File:** paste a `.env` made from
     [`.env.example`](../deploy/.env.example). Don't mix the two up: env lines in the
     compose file fail with "top-level object must be a mapping".

   Set at least:
   - `MOONRAKER_URL` — the printer's address
   - `RECORDINGS_DIR` — where recordings go
   - `CR_IP` / `CR_MAC` — a free static IP and a fixed locally-administered MAC
4. **Compose Up.**
5. **Check** `http://<CR_IP>:8080/health`. Every component should say `ok`. Then open
   `http://<CR_IP>:8080/` for the live view and check the footer shows the commit.

The compose file stops with a named error if `MOONRAKER_URL`, `RECORDINGS_DIR`, `CR_IP`
or `CR_MAC` is missing.

## Updating

Push to `main` (CI publishes `:latest`), then Compose Manager → **Update Stack**. The footer
shows which commit is running. To pin a release, set `IMAGE_TAG=0.1.0` in `.env`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Pull fails: `denied` / `unauthorized` | GHCR package still private | Make it public (step 1) |
| `moonraker: unreachable` | Wrong `MOONRAKER_URL`, or br0 can't reach the printer | Check the URL from another LAN machine |
| `camera: unreachable` but Moonraker `ok` | Wrong stream path, or crowsnest not running | Check `SNAPSHOT_URL`; restart crowsnest |
| `recordings_dir: read-only` | Folder owned by root | `chown -R 99:100` the folder |
| Compose error about `mac_address` | Compose plugin older than 2.27 | Update the Compose Manager plugin |
| Live view blank but `/health` ok | The browser can't reach the printer directly | The page loads the stream from the printer, not the container |
