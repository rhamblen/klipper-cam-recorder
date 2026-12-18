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
    assert ps.extruded is False
    assert ps.merge({"filament_used": 0.2}) is True and ps.extruded
    assert ps.merge({"filament_used": 5.0}) is False


def test_subscribe_then_updates_reach_the_recorder():
    async def scenario():
        calls = []

        async def on_state(state, filename, extruded):
            calls.append((state, filename, extruded))

        w = Watcher("http://printer", on_state)
        ws = FakeWS()
        await w._subscribe(ws)
        sub = ws.sent[0]
        assert sub["method"] == "printer.objects.subscribe"
        assert sub["params"]["objects"] == {"print_stats": ["state", "filename", "filament_used"]}

        # subscribe result: always reconciles, even if nothing "changed"
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "id": sub["id"], "result": {
            "eventtime": 1.0,
            "status": {"print_stats": {"state": "standby", "filename": "", "filament_used": 0}}}}))
        assert calls == [("standby", None, False)] and w.klippy_ready

        def update(ps):
            return json.dumps({"jsonrpc": "2.0", "method": "notify_status_update",
                               "params": [{"print_stats": ps}, 2.0]})

        await w.handle(ws, update({"state": "printing", "filename": "a.gcode"}))
        await w.handle(ws, update({"print_duration": 5.0}))  # irrelevant: no call
        await w.handle(ws, update({"filament_used": 0.4}))  # first extrusion: a call
        await w.handle(ws, update({"filament_used": 9.1}))  # more extrusion: no call
        await w.handle(ws, update({"state": "paused"}))
        assert calls[1:] == [("printing", "a.gcode", False), ("printing", "a.gcode", True),
                             ("paused", "a.gcode", True)]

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

        async def on_state(state, filename, extruded):
            calls.append(state)

        w = Watcher("http://printer", on_state)
        ws = FakeWS()
        await w._subscribe(ws)
        await w.handle(ws, json.dumps({"jsonrpc": "2.0", "id": ws.sent[0]["id"],
                                       "error": {"code": 503, "message": "Klippy Host not connected"}}))
        assert calls == [] and not w.klippy_ready

    asyncio.run(scenario())


def test_parse_camrec_console_lines():
    from app.moonraker import parse_camrec

    assert parse_camrec("camrec start") == "start"
    assert parse_camrec("camrec STOP") == "stop"
    assert parse_camrec("// camrec pause") == "pause"
    assert parse_camrec("echo: camrec resume") == "resume"
    assert parse_camrec("camrec: start") == "start"
    for other in ("echo: hello", "camrecorder start", "CAMREC ACTION=START", "", "camrec"):
        assert parse_camrec(other) is None, other


def test_console_command_reaches_the_recorder():
    async def scenario():
        commands = []

        async def on_state(*a):
            pass

        async def on_command(action):
            commands.append(action)

        w = Watcher("http://printer", on_state, on_command)
        ws = FakeWS()
        for line in ("camrec start", "echo: something else", "camrec pause"):
            await w.handle(ws, json.dumps({"jsonrpc": "2.0", "method": "notify_gcode_response",
                                           "params": [line]}))
        assert commands == ["start", "pause"]

    asyncio.run(scenario())
