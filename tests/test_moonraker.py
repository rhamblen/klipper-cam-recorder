"""Moonraker message handling, without a real websocket."""

import asyncio
import json

from app.moonraker import PrintStats, Watcher, ws_url


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


def test_ws_url():
    assert ws_url("http://printer.local") == "ws://printer.local/websocket"
    assert ws_url("http://printer.local/") == "ws://printer.local/websocket"
    assert ws_url("https://p.example") == "wss://p.example/websocket"


def test_print_stats_merge_reports_only_relevant_changes():
    ps = PrintStats()
    assert ps.merge({"state": "standby", "filename": ""}) is True
    assert ps.merge({"print_duration": 12.0}) is False
    assert ps.merge({"state": "printing", "filename": "a.gcode"}) is True
    assert (ps.state, ps.filename) == ("printing", "a.gcode")
    assert ps.merge(None) is False


def test_subscribe_then_updates_reach_the_recorder():
    async def scenario():
        calls = []

        async def on_state(state, filename):
            calls.append((state, filename))

        w = Watcher("http://printer", on_state)
        ws = FakeWS()
        await w._subscribe(ws)
        sub = ws.sent[0]
        assert sub["method"] == "printer.objects.subscribe"
        assert sub["params"]["objects"] == {"print_stats": ["state", "filename"]}

        # subscribe result: always reconciles, even if nothing "changed"
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "id": sub["id"], "result": {
            "eventtime": 1.0,
            "status": {"print_stats": {"state": "standby", "filename": ""}}}}))
        assert calls == [("standby", None)] and w.klippy_ready

        def update(ps):
            return json.dumps({"jsonrpc": "2.0", "method": "notify_status_update",
                               "params": [{"print_stats": ps}, 2.0]})

        await w.handle(ws, update({"state": "printing", "filename": "a.gcode"}))
        await w.handle(ws, update({"print_duration": 5.0}))  # irrelevant: no call
        await w.handle(ws, update({"state": "paused"}))
        assert calls[1:] == [("printing", "a.gcode"), ("paused", "a.gcode")]

        # Klipper restarts: shutdown, then ready → subscribe again
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "method": "notify_klippy_shutdown"}))
        assert not w.klippy_ready
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "method": "notify_klippy_ready"}))
        assert ws.sent[-1]["method"] == "printer.objects.subscribe"
        assert ws.sent[-1]["id"] != sub["id"]

        await w.handle(ws, "not json")  # ignored

    asyncio.run(scenario())


def test_subscribe_error_when_klippy_not_ready_does_not_reach_recorder():
    async def scenario():
        calls = []

        async def on_state(state, filename):
            calls.append(state)

        w = Watcher("http://printer", on_state)
        ws = FakeWS()
        await w._subscribe(ws)
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "id": ws.sent[0]["id"],
                                       "error": {"code": 503, "message": "Klippy Host not connected"}}))
        assert calls == [] and not w.klippy_ready

    asyncio.run(scenario())
