# ESP8266 LED controller: keeps a WebSocket open to the control server and
# switches the on-board LED (GPIO2, active low) when told to.
import json
import time

import machine
import network

import config
from ws import WebSocket, Closed

led = machine.Pin(2, machine.Pin.OUT)
led_on = False


def set_led(on):
    global led_on
    led_on = bool(on)
    led.value(0 if led_on else 1)  # active low


def wifi_connect():
    network.WLAN(network.AP_IF).active(False)  # stop the default MicroPython hotspot
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    if not sta.isconnected():
        print("wifi: connecting to", config.WIFI_SSID)
        sta.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
        for _ in range(40):
            if sta.isconnected():
                break
            time.sleep_ms(500)
    if not sta.isconnected():
        raise OSError("wifi connect failed")
    print("wifi: ip", sta.ifconfig()[0])


def send_state(ws):
    ws.send(json.dumps({"type": "state", "led": led_on}))


def run_session():
    path = "/ws/device?token=" + config.TOKEN
    ws = WebSocket(config.SERVER_HOST, config.SERVER_PORT, path)
    print("ws: connected")
    try:
        send_state(ws)
        last_ping = time.ticks_ms()
        while True:
            msg = ws.recv(500)
            if msg and msg != "pong":
                data = json.loads(msg)
                if data.get("type") == "set":
                    set_led(data.get("led"))
                    send_state(ws)
            if time.ticks_diff(time.ticks_ms(), last_ping) > 15000:
                ws.send("ping")  # keepalive; server answers "pong"
                last_ping = time.ticks_ms()
    finally:
        ws.close()


def main():
    set_led(False)
    while True:
        try:
            if not network.WLAN(network.STA_IF).isconnected():
                wifi_connect()
            run_session()
        except (OSError, Closed, ValueError) as e:
            print("error:", e, "- retrying in 3s")
            time.sleep(3)


main()
