"""Local control server: serves the LED page and relays commands to the board.

  /            control page
  /ws/ui       browser WebSocket  (sends {"type":"set","led":bool})
  /ws/device   board WebSocket    (?token=..., sends {"type":"state","led":bool})
"""
import argparse
import json
import os
import runpy
from pathlib import Path

from aiohttp import WSMsgType, web

HERE = Path(__file__).parent
CONFIG = HERE.parent / "device" / "config.py"


def load_token() -> str:
    if os.environ.get("ESP_TOKEN"):
        return os.environ["ESP_TOKEN"]
    if CONFIG.exists():
        return runpy.run_path(str(CONFIG))["TOKEN"]
    raise SystemExit("No token: create device/config.py or set ESP_TOKEN")


class Hub:
    def __init__(self):
        self.device: web.WebSocketResponse | None = None
        self.led: bool | None = None
        self.uis: set[web.WebSocketResponse] = set()

    def status(self) -> str:
        return json.dumps({"type": "status", "online": self.device is not None, "led": self.led})

    async def broadcast(self):
        msg = self.status()
        for ui in list(self.uis):
            try:
                await ui.send_str(msg)
            except ConnectionError:
                self.uis.discard(ui)


async def index(request):
    return web.FileResponse(HERE / "static" / "index.html")


async def ui_ws(request):
    hub: Hub = request.app["hub"]
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    hub.uis.add(ws)
    await ws.send_str(hub.status())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            if data.get("type") == "set" and hub.device is not None:
                await hub.device.send_str(json.dumps({"type": "set", "led": bool(data.get("led"))}))
    finally:
        hub.uis.discard(ws)
    return ws


async def device_ws(request):
    hub: Hub = request.app["hub"]
    if request.query.get("token") != request.app["token"]:
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=20)  # drops the board if it stops answering pings
    await ws.prepare(request)
    if hub.device is not None:
        await hub.device.close()  # newest connection wins (e.g. after a board reboot)
    hub.device = ws
    print(f"device connected from {request.remote}")
    await hub.broadcast()
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                if msg.data == "ping":
                    await ws.send_str("pong")
                    continue
                data = json.loads(msg.data)
                if data.get("type") == "state":
                    hub.led = bool(data.get("led"))
                    await hub.broadcast()
    finally:
        if hub.device is ws:
            hub.device = None
            hub.led = None
            print("device disconnected")
            await hub.broadcast()
    return ws


def make_app(token: str) -> web.Application:
    app = web.Application()
    app["hub"] = Hub()
    app["token"] = token
    app.add_routes([web.get("/", index), web.get("/ws/ui", ui_ws), web.get("/ws/device", device_ws)])
    return app


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8090)
    args = p.parse_args()
    web.run_app(make_app(load_token()), host=args.host, port=args.port)
