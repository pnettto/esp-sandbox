"""End-to-end check: server + the board's ws.py (under CPython) + a browser-like client.

  python tests/test_e2e.py                          # starts the local Python server
  TARGET=127.0.0.1:8787 TOKEN=... python tests/...  # against wrangler dev / a deployed Worker
"""
import asyncio
import json
import os
import sys
import threading
from pathlib import Path

import aiohttp
from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "device"), str(ROOT / "server")]
from ws import WebSocket  # noqa: E402

TARGET = os.environ.get("TARGET")
HOST, PORT = (TARGET.rsplit(":", 1) if TARGET and ":" in TARGET else (TARGET or "127.0.0.1", 8765 if not TARGET else 80))
PORT = int(PORT)
TOKEN = os.environ.get("TOKEN", "test-token")
BASE = f"http://{HOST}" + ("" if PORT == 80 else f":{PORT}")


def fake_board(stop: threading.Event, log: list, ready: threading.Event):
    ws = WebSocket(HOST, PORT, "/ws/device?token=" + TOKEN)
    led = False
    ws.send(json.dumps({"type": "state", "led": led}))
    ws.send("ping")
    while not stop.is_set():
        msg = ws.recv(100)
        if msg == "pong":
            ready.set()
        elif msg:
            led = json.loads(msg)["led"]
            log.append(led)
            ws.send(json.dumps({"type": "state", "led": led}))
    ws.close()


async def next_status(ui, **want):
    while True:
        m = json.loads((await ui.receive(timeout=10)).data)
        if all(m.get(k) == v for k, v in want.items()):
            return m


async def main():
    runner = None
    if not TARGET:
        from server import make_app
        runner = web.AppRunner(make_app(TOKEN))
        await runner.setup()
        await web.TCPSite(runner, HOST, PORT).start()
    async with aiohttp.ClientSession() as http:
        r = await http.get(f"{BASE}/ws/device?token=nope", headers={"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})
        assert r.status == 401, r.status
        assert (await http.get(f"{BASE}/")).status == 200

        ui = await http.ws_connect(f"{BASE}/ws/ui")
        await next_status(ui, online=False)

        stop, ready, log = threading.Event(), threading.Event(), []
        board = threading.Thread(target=fake_board, args=(stop, log, ready))
        board.start()
        await next_status(ui, online=True, led=False)

        await ui.send_str(json.dumps({"type": "set", "led": True}))
        await next_status(ui, online=True, led=True)
        await ui.send_str(json.dumps({"type": "set", "led": False}))
        await next_status(ui, online=True, led=False)
        assert await asyncio.to_thread(ready.wait, 5), "no pong"

        stop.set()
        await asyncio.to_thread(board.join)
        await next_status(ui, online=False)
        assert log == [True, False], log
        await ui.close()
    if runner:
        await runner.cleanup()
    print(f"OK ({BASE}): auth, ping/pong, on/off round-trip, online/offline status")


asyncio.run(main())
