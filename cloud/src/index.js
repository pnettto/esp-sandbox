// Cloudflare version of server/server.py: same page, same messages.
//   /            control page (static asset)
//   /ws/ui       browser WebSocket  (sends {"type":"set","led":bool})
//   /ws/device   board WebSocket    (?token=..., sends {"type":"state","led":bool}, "ping")
// One Durable Object ("board") holds every connection, using the hibernation API.
import { DurableObject } from "cloudflare:workers";

const DEVICE_TIMEOUT_MS = 45_000; // board pings every 15 s

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/ws/ui" || url.pathname === "/ws/device") {
      if (request.headers.get("Upgrade") !== "websocket") return new Response("Expected WebSocket", { status: 426 });
      if (url.pathname === "/ws/device" && url.searchParams.get("token") !== env.DEVICE_TOKEN) {
        return new Response("Unauthorized", { status: 401 });
      }
      return env.BOARD.get(env.BOARD.idFromName("board")).fetch(request);
    }
    return env.ASSETS.fetch(request);
  },
};

export class Board extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    // Answered by the runtime without waking the object; also records last-seen time.
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  async fetch(request) {
    const role = new URL(request.url).pathname === "/ws/device" ? "device" : "ui";
    const [client, server] = Object.values(new WebSocketPair());
    if (role === "device") {
      for (const old of this.ctx.getWebSockets("device")) old.close(1000, "replaced"); // newest wins
      server.serializeAttachment({ led: null });
      await this.ctx.storage.setAlarm(Date.now() + DEVICE_TIMEOUT_MS);
    }
    this.ctx.acceptWebSocket(server, [role]);
    if (role === "ui") server.send(this.status());
    else this.broadcast();
    return new Response(null, { status: 101, webSocket: client });
  }

  device() {
    return this.ctx.getWebSockets("device").find((ws) => ws.readyState === WebSocket.OPEN);
  }

  status() {
    const device = this.device();
    return JSON.stringify({ type: "status", online: !!device, led: device ? device.deserializeAttachment().led : null });
  }

  broadcast() {
    const msg = this.status();
    for (const ui of this.ctx.getWebSockets("ui")) {
      try { ui.send(msg); } catch {}
    }
  }

  async webSocketMessage(ws, message) {
    let data;
    try { data = JSON.parse(message); } catch { return; }
    const [role] = this.ctx.getTags(ws);
    if (role === "ui" && data.type === "set") {
      this.device()?.send(JSON.stringify({ type: "set", led: !!data.led }));
    } else if (role === "device" && data.type === "state") {
      ws.serializeAttachment({ led: !!data.led });
      this.broadcast();
    }
  }

  async webSocketClose(ws, code) {
    try { ws.close(code === 1005 ? 1000 : code); } catch {}
    if (this.ctx.getTags(ws)[0] === "device") this.broadcast();
  }

  async webSocketError(ws) {
    if (this.ctx.getTags(ws)[0] === "device") this.broadcast();
  }

  // Drop a board that stopped pinging (e.g. lost power without closing the socket).
  async alarm() {
    const device = this.device();
    if (!device) return this.broadcast();
    const last = this.ctx.getWebSocketAutoResponseTimestamp(device)?.getTime() ?? 0;
    if (Date.now() - last > DEVICE_TIMEOUT_MS) {
      device.close(1011, "timeout");
      this.broadcast();
    } else {
      await this.ctx.storage.setAlarm(Date.now() + DEVICE_TIMEOUT_MS);
    }
  }
}
