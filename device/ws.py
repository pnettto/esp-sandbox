# Minimal WebSocket client (plain ws://, text frames) for MicroPython.
# Also runs on CPython so it can be tested on the Mac.
import socket

try:
    import ubinascii as binascii
except ImportError:
    import binascii
try:
    import os
    _rand = os.urandom
except AttributeError:
    import urandom
    _rand = lambda n: bytes(urandom.getrandbits(8) for _ in range(n))
try:
    import select
except ImportError:
    import uselect as select


class Closed(Exception):
    pass


class WebSocket:
    def __init__(self, host, port, path, timeout=10):
        ai = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)[0]
        self.sock = socket.socket(ai[0], socket.SOCK_STREAM)
        addr = ai[-1]
        self.sock.settimeout(timeout)
        self.sock.connect(addr)
        key = binascii.b2a_base64(_rand(16)).strip().decode()
        hosthdr = host if port == 80 else "{}:{}".format(host, port)
        req = (
            "GET {} HTTP/1.1\r\nHost: {}\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Key: {}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).format(path, hosthdr, key)
        self._send(req.encode())
        status = self._readline()
        if b" 101 " not in status:
            self.sock.close()
            raise OSError("handshake failed: " + status.decode().strip())
        while self._readline() not in (b"\r\n", b""):
            pass
        self.poller = select.poll()
        self.poller.register(self.sock, select.POLLIN)

    def _send(self, data):
        while data:
            n = self.sock.send(data)
            data = data[n:]

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise Closed("connection closed")
            buf += chunk
        return buf

    def _readline(self):
        line = b""
        while not line.endswith(b"\n"):
            c = self.sock.recv(1)
            if not c:
                break
            line += c
        return line

    def _frame(self, opcode, payload=b""):
        n = len(payload)
        head = bytearray([0x80 | opcode])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head += bytes([0x80 | 126, n >> 8, n & 0xFF])
        else:
            raise ValueError("message too large")
        mask = _rand(4)
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._send(bytes(head) + mask + body)

    def send(self, text):
        self._frame(0x1, text.encode())

    def ping(self):
        self._frame(0x9)

    def recv(self, timeout_ms=0):
        """Return the next text message, or None if nothing arrives in time."""
        while self.poller.poll(timeout_ms):
            b0, b1 = self._recv(2)
            opcode, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                hi, lo = self._recv(2)
                n = (hi << 8) | lo
            elif n == 127:
                raise Closed("frame too large")
            mask = self._recv(4) if b1 & 0x80 else None
            payload = self._recv(n) if n else b""
            if mask:
                payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise Closed("server closed")
            if opcode == 0x9:
                self._frame(0xA, payload)
            elif opcode == 0x1:
                return payload.decode()
            timeout_ms = 0  # control frame handled; only drain what's already there
        return None

    def close(self):
        try:
            self._frame(0x8)
        except Exception:
            pass
        self.sock.close()
