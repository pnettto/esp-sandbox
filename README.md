# esp-sandbox

Toggle an ESP8266's on-board LED from a web page, in real time, over WebSockets.
The page can run on your computer or on Cloudflare (Worker + Durable Object).

```
browser ──ws──▶ server ◀──ws── ESP8266 (MicroPython)
                  │
     server/server.py (local, aiohttp)  or  cloud/ (Cloudflare Worker + Durable Object)
```

The board opens the connection to the server, so it works behind home routers and NAT
with no port forwarding. Commands reach the board in about 25 ms on a LAN and about 150 ms
through Cloudflare.

> **Proof of concept.** The board talks plain `ws://` (no TLS, the ESP8266 is short on RAM
> for it), so its token travels unencrypted, and the control page has no login.
> Don't use this for anything that matters without adding both.

## Hardware

- ESP8266 dev board (tested: ESP8266EX, 4 MB flash, CH340 USB-serial: Wemos D1 mini / NodeMCU style)
- MicroPython 1.24+ already flashed. The LED is on GPIO2, active low.

## Layout

| Path | What |
|---|---|
| `device/main.py` | Board app: Wi-Fi, WebSocket connection with auto-reconnect, LED control, keepalive |
| `device/ws.py` | Minimal WebSocket client for MicroPython (also runs on CPython for tests) |
| `device/config.example.py` | Settings template: copy to `device/config.py` (git-ignored) |
| `server/` | Local server: control page + WebSocket relay (Python, aiohttp) |
| `cloud/` | Same thing as a Cloudflare Worker with a Durable Object |
| `tests/test_e2e.py` | End-to-end test: server + board client + browser client |

## Protocol

JSON text frames:

- board → server: `{"type":"state","led":true}` on connect and after every change, plus `"ping"` every 15 s (answered with `"pong"`)
- page → server: `{"type":"set","led":true}`, which the server forwards to the board
- server → page: `{"type":"status","online":true,"led":true}`

The board authenticates with `/ws/device?token=...`. The server drops it after 45 s without a ping.

## Setup

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp device/config.example.py device/config.py   # fill in Wi-Fi, server and token
```

Find the board's port with `ls /dev/cu.usbserial-*` (macOS). Below it's `$PORT`.

### Option A: local server

```sh
.venv/bin/python server/server.py      # http://localhost:8090
```

In `device/config.py`: `SERVER_HOST` is your computer's LAN IP and `SERVER_PORT = 8090`.
The board and the computer must be on the same network.

### Option B: Cloudflare

```sh
cd cloud && npm install
npx wrangler login
npx wrangler deploy                    # prints https://esp-led.<subdomain>.workers.dev
npx wrangler secret put DEVICE_TOKEN   # same value as TOKEN in device/config.py
```

In `device/config.py`: `SERVER_HOST = "esp-led.<subdomain>.workers.dev"` and `SERVER_PORT = 80`.
This uses plain HTTP on workers.dev, which Cloudflare allows. The page also works over HTTPS.

### Flash the board

```sh
.venv/bin/mpremote connect $PORT fs cp device/ws.py :ws.py + fs cp device/config.py :config.py \
  + fs cp device/main.py :main.py + reset
.venv/bin/mpremote connect $PORT repl  # watch logs (Ctrl-] to exit)
```

`main.py` runs on every boot. To stop it: `mpremote connect $PORT fs rm :main.py + reset`.

## Test

```sh
.venv/bin/python tests/test_e2e.py                                 # local server
cd cloud && npx wrangler dev --var DEVICE_TOKEN:test-token         # then, in another shell:
TARGET=127.0.0.1:8787 .venv/bin/python tests/test_e2e.py
TARGET=esp-led.<subdomain>.workers.dev:80 TOKEN=... .venv/bin/python tests/test_e2e.py
```

## Ideas

- Cloudflare Access (or a password) in front of the page
- TLS on the board (`ssl.wrap_socket`), or move to an ESP32
- More I/O: relays, sensors, PWM brightness
