# 0005 — br0 with a static IP and fixed MAC

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The owner's other server containers (Obico, the comfyui-mcp stack) sit on Unraid's br0
macvlan network with their own LAN IPs and fixed MACs, so each shows as one named client
in UniFi. The alternative is a bridge network with a published host port.

## Decision

Attach to br0 with `ipv4_address` and `mac_address` both set on the br0 endpoint, from
`CR_IP` and `CR_MAC` in `.env`. The web page is at `http://<CR_IP>:8080`.

## Consequences

- One stable, named LAN client; no port clashes with other containers on the host.
- Docker isolates macvlan from the host itself: the Unraid host can't reach the container
  directly. Nothing on the host needs to.
- Needs Compose ≥ 2.27 for the endpoint `mac_address` key.
- The IP must be outside the DHCP pool. It's chosen per deployment and never committed.
