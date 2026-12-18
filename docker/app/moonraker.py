"""Moonraker websocket watcher: follows print_stats and hands each change to the recorder.

JSON-RPC over ws://<host>/websocket. `printer.objects.subscribe` returns the current
state and then Moonraker pushes `notify_status_update` with only the fields that changed,
so the watcher keeps a merged copy. Every (re)connect and every `notify_klippy_ready`
subscribes afresh, and the recorder reconciles against the full state, so nothing is
lost across a dropped connection or a Klipper restart.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Awaitable, Callable

import websockets

log = logging.getLogger(__name__)

OnState = Callable[[str | None, str | None, bool], Awaitable[None]]
OnCommand = Callable[[str], Awaitable[None]]
# The CAMREC macro runs `RESPOND PREFIX=camrec MSG=<action>`, which reaches every websocket
# client as the console line "camrec <action>" (ADR 0004)
CAMREC_LINE = re.compile(r"^\s*(?://\s*|echo:\s*)?camrec:?\s+([a-z]+)\s*$", re.IGNORECASE)


def parse_camrec(line: str) -> str | None:
    m = CAMREC_LINE.match(line or "")
    return m.group(1).lower() if m else None
# filament_used stays 0 until the first extrusion (heating, homing and meshing come first)
SUBSCRIBE_OBJECTS = {"print_stats": ["state", "filename", "filament_used"]}
RESUBSCRIBE_DELAY_S = 5.0
BACKOFF_S = (2, 5, 10, 30)


def ws_url(moonraker_url: str) -> str:
    base = moonraker_url.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/websocket"
    return "ws://" + base.removeprefix("http://") + "/websocket"


class PrintStats:
    """Merged view of print_stats from the subscribe result and partial updates."""

    def __init__(self) -> None:
        self.data: dict = {}

    def _key(self) -> tuple:
        return (self.data.get("state"), self.data.get("filename"), self.extruded)

    def merge(self, update: dict | None) -> bool:
        """Apply an update; True if state, filename or "has extruded" changed."""
        if not update:
            return False
        before = self._key()
        self.data.update(update)
        return self._key() != before

    @property
    def extruded(self) -> bool:
        return (self.data.get("filament_used") or 0) > 0

    @property
    def state(self) -> str | None:
        return self.data.get("state")

    @property
    def filename(self) -> str | None:
        return self.data.get("filename") or None


class Watcher:
    def __init__(self, moonraker_url: str, on_state: OnState, on_command: OnCommand | None = None):
        self.url = ws_url(moonraker_url)
        self.on_state = on_state
        self.on_command = on_command
        self.connected = False
        self.klippy_ready = False
        self.last_event_at: float | None = None
        self.last_error: str | None = None
        self.stats = PrintStats()
        self._next_id = 0
        self._sub_id: int | None = None

    def status(self) -> dict:
        return {
            "connected": self.connected,
            "klippy_ready": self.klippy_ready,
            "print_state": self.stats.state,
            "last_event_at": self.last_event_at,
            "last_error": self.last_error,
        }

    async def run(self) -> None:
        attempt = 0
        while True:
            try:
                async with websockets.connect(
                    self.url, open_timeout=10, ping_interval=20, ping_timeout=20, max_size=None
                ) as ws:
                    self.connected, attempt, self.last_error = True, 0, None
                    log.info("connected to %s", self.url)
                    await self._subscribe(ws)
                    async for raw in ws:
                        await self.handle(ws, raw)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - any failure means reconnect
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                log.warning("moonraker connection lost: %s", self.last_error)
            self.connected = self.klippy_ready = False
            delay = BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]
            attempt += 1
            await asyncio.sleep(delay)

    async def _subscribe(self, ws) -> None:
        self._next_id += 1
        self._sub_id = self._next_id
        await ws.send(json.dumps({
            "jsonrpc": "2.0",
            "method": "printer.objects.subscribe",
            "params": {"objects": SUBSCRIBE_OBJECTS},
            "id": self._sub_id,
        }))

    async def _resubscribe_later(self, ws) -> None:
        await asyncio.sleep(RESUBSCRIBE_DELAY_S)
        if not self.klippy_ready:
            try:
                await self._subscribe(ws)
            except Exception:  # noqa: BLE001 - the connection loop handles a dead socket
                pass

    async def handle(self, ws, raw: str | bytes) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        changed = False

        if "id" in msg and msg.get("id") == self._sub_id:
            if "error" in msg:
                # Klippy not ready yet: try again shortly (notify_klippy_ready also triggers it)
                self.klippy_ready = False
                asyncio.create_task(self._resubscribe_later(ws))
                return
            self.klippy_ready = True
            status = (msg.get("result") or {}).get("status") or {}
            self.stats.merge(status.get("print_stats"))
            changed = True  # always reconcile against the full state after subscribing

        method = msg.get("method")
        if method == "notify_status_update":
            params = msg.get("params") or [{}]
            changed = self.stats.merge((params[0] or {}).get("print_stats"))
        elif method == "notify_gcode_response" and self.on_command:
            for line in msg.get("params") or []:
                action = parse_camrec(line if isinstance(line, str) else "")
                if action:
                    log.info("console command: camrec %s", action)
                    await self.on_command(action)
        elif method == "notify_klippy_ready":
            await self._subscribe(ws)
        elif method in ("notify_klippy_shutdown", "notify_klippy_disconnected"):
            self.klippy_ready = False

        if changed:
            self.last_event_at = time.time()
            log.info("print_stats: %s %s%s", self.stats.state, self.stats.filename or "",
                     " (extruding)" if self.stats.extruded else "")
            await self.on_state(self.stats.state, self.stats.filename, self.stats.extruded)
