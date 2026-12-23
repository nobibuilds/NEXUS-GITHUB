"""remote/service.py — NEXUS Remote's lifecycle inside the NEXUS process.

The server runs on its own thread with its own asyncio loop (uvicorn), so it
never blocks the Qt thread or the voice session's loop, and it keeps serving
monitoring, files and agents while the voice session reconnects.

    SERVICE.start()   only if the owner enabled remote access; idempotent
    SERVICE.stop()    on app exit / when disabled; releases input, ends sessions
    SERVICE.emergency_disconnect()   the big red button: ends every session,
                      closes every connection, stops screen streaming, releases
                      every key and button, cancels transfers and pairing.
                      Paired devices stay paired (revoke them separately).

GUI code subscribes with SERVICE.listeners.append(fn(event, data)); fn is
called from server threads, so Qt code must forward it through a signal.
"""
from __future__ import annotations

import asyncio
import platform
import socket
import threading
import time

from remote import settings
from remote.bridge import BRIDGE
from remote.files import FileManager, Transfers
from remote.hub import Hub
from remote.inputctl import InputController, InputError
from remote.monitor import Monitor
from remote.netinfo import (client_allowed, ensure_certificate, cert_fingerprint, lan_ip, tailscale_status,
                            tailscale_serve, tailscale_serve_status)
from remote.permissions import PermissionManager
from remote.screen import ScreenStreamer
from remote.clipboard import ClipboardSync
from remote.security import (DeviceRegistry, History, NonceGuard, PairingManager, RateLimiter,
                             SessionManager, Throttle, remote_dir)

TOPIC_CAP = {"screen": "screen", "audio": "chat", "telemetry": "monitor", "clipboard": "clipboard",
             "tasks": "agents"}


def _inputlock_held() -> bool:
    try:
        import sys
        from core import inputlock, desktop_session, omnivision
        return inputlock.held() or desktop_session.stopped() or (sys.platform=="win32" and not omnivision.unlocked())
    except Exception:
        return True


class RemoteService:
    def __init__(self, base_dir=None, input_backend=None, persist: bool = True, extra_hosts=()):
        self.base = base_dir or remote_dir()
        self.extra_hosts = set(extra_hosts)
        self.listeners: list = []
        self.bridge = BRIDGE
        self.perms = PermissionManager(on_change=self._perm_changed)
        self.devices = DeviceRegistry(self.base / "devices.json" if persist else None)
        self.history = History(self.base / "history.json" if persist else None)
        self.pairing = PairingManager()
        cfg = self.cfg()
        self.sessions = SessionManager(cfg["session_hours"] * 3600, cfg["idle_minutes"] * 60)
        self.throttle = Throttle()
        self.nonces = NonceGuard()
        self.api_rate = RateLimiter(rate=25, burst=60)
        self.audio_rate = RateLimiter(rate=60, burst=120)
        self.input_rate = RateLimiter(rate=250, burst=400)
        self.hub = Hub(notify_prefs=lambda: self.cfg()["notify"])
        self.input = InputController(input_backend, locked=_inputlock_held)
        from core import desktop_session
        desktop_session._remote_inputs.add(self.input)
        self.screen = ScreenStreamer(lambda frame: self.hub.publish(("screen", frame), topic="screen"),
                                     on_active=lambda a: self.emit("screen_active", a))
        self.files = FileManager(lambda: self.cfg()["file_roots"])
        self.transfers = Transfers()
        self.monitor = Monitor()
        self.clipboard = ClipboardSync(lambda m: self.hub.publish(m, topic="clipboard"),
                                       lambda: self.perms.allowed("clipboard"))
        self._thread: threading.Thread | None = None
        self._server = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.running = False
        self.error = ""
        self.url = ""
        self.fingerprint = ""
        self.started_at = 0.0
        self._lock = threading.RLock()
        self._ts = {}
        self._task_listener_added = False

    # ── helpers ──────────────────────────────────────────────────────────────
    @staticmethod
    def cfg() -> dict:
        return settings.load()

    def client_ok(self, host: str) -> bool:
        return host in self.extra_hosts or client_allowed(host)

    @staticmethod
    def computer_name() -> str:
        return platform.node() or socket.gethostname()

    def ts_status(self) -> dict:
        try:
            return tailscale_status()
        except Exception:
            return {}

    def emit(self, event: str, data=None) -> None:
        for fn in list(self.listeners):
            try:
                fn(event, data)
            except Exception as exc:
                print(f"[Remote] listener failed: {exc}")

    def traffic(self) -> dict:
        ss = self.sessions.all()
        return {"sessions": len(ss), "bytes_in": sum(s["bytes_in"] for s in ss),
                "bytes_out": sum(s["bytes_out"] for s in ss), **self.hub.stats()}

    def agent_summary(self) -> dict:
        try:
            from remote import agents
            rows = agents.list_tasks(40)
        except Exception:
            return {}
        out = {}
        for r in rows:
            out[r["status"]] = out.get(r["status"], 0) + 1
        return {"counts": out, "running": [r for r in rows if r["status"] in ("running", "queued", "waiting_quota")][:8]}

    # ── lifecycle ────────────────────────────────────────────────────────────
    def addresses(self) -> dict:
        cfg = self.cfg()
        port = cfg["port"]
        # With LAN disabled, only the local Tailscale Serve proxy can reach us.
        lan = lan_ip() if cfg["lan"] else "127.0.0.1"
        ts = self.ts_status()
        out = {"lan": f"https://{lan}:{port}" if lan != "127.0.0.1" else "",
               "tailscale": f"https://{ts['ip']}:{port}" if cfg["lan"] and ts.get("ip") else "",
               "magicdns": f"https://{ts['dns_name']}:{port}" if cfg["lan"] and ts.get("dns_name") else "",
               "local": f"https://127.0.0.1:{port}",
               "serve": self.serve_url() if ts.get("running") else ""}
        return out

    # ── Tailscale Serve (trusted HTTPS inside the owner's tailnet) ───────────
    _serve_cache: tuple = (0.0, "")

    def serve_url(self, max_age: float = 30.0) -> str:
        t, url = self._serve_cache
        if time.monotonic() - t < max_age:
            return url
        try:
            url = tailscale_serve_status(self.cfg()["port"]).get("url", "")
        except Exception:
            url = ""
        self._serve_cache = (time.monotonic(), url)
        return url

    def set_tailscale_serve(self, enable: bool) -> dict:
        """Owner action from the desktop page. Tailnet-only; Funnel is never used."""
        r = tailscale_serve(self.cfg()["port"], enable)
        self._serve_cache = (0.0, "")
        self.history.add("tailscale_serve_on" if enable and r.get("ok") else
                         "tailscale_serve_off" if r.get("ok") else "tailscale_serve_failed",
                         detail=(r.get("url") or r.get("error") or "")[:120])
        return r

    def start(self, force: bool = False) -> bool:
        with self._lock:
            if self.running:
                return True
            cfg = self.cfg()
            if not cfg["enabled"] and not force:
                return False
            try:
                import uvicorn  # noqa: F401
                from remote.server import build_app  # noqa: F401
            except ImportError as exc:
                self.error = f"missing dependency ({exc.name}); run NEXUS_REPAIR.bat"
                return False
            ts = self.ts_status()
            names = ["localhost", "127.0.0.1", lan_ip(), self.computer_name(),
                     ts.get("ip", ""), ts.get("dns_name", "")]
            try:
                key, crt = ensure_certificate(self.base, names)
            except Exception as exc:
                self.error = f"could not create the TLS certificate ({exc})"
                return False
            self.fingerprint = cert_fingerprint(crt)
            self.error = ""
            ready = threading.Event()
            host = "0.0.0.0" if cfg["lan"] else "127.0.0.1"
            self._thread = threading.Thread(target=self._run, args=(host, cfg["port"], key, crt, ready),
                                            daemon=True, name="nexus-remote")
            self._thread.start()
            ready.wait(8)
            if not self._task_listener_added:
                self._hook_tasks()
            self.bridge.bind_hub(self.hub)
            return self.running

    def _run(self, host, port, key, crt, ready) -> None:
        import uvicorn
        from remote.server import build_app
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.loop = loop
        self.hub.loop = loop
        app = build_app(self)
        config = uvicorn.Config(app, host=host, port=port, proxy_headers=False, ssl_keyfile=str(key), ssl_certfile=str(crt),
                                log_level="warning", access_log=False, ws_max_size=256 * 1024,
                                ws_ping_interval=20, ws_ping_timeout=20, timeout_keep_alive=30,
                                server_header=False, lifespan="off")
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None   # we are not the main thread
        self._server = server

        async def main():
            maint = asyncio.create_task(self._maintenance())
            serve = asyncio.create_task(server.serve())
            while not server.started and not serve.done():
                await asyncio.sleep(0.05)
            if server.started:
                self.running = True
                self.started_at = time.time()
                addresses = self.addresses()
                self.url = addresses["serve"] or addresses["lan"] or addresses["local"]
                self.history.add("service_started", detail=f"port {port}")
            ready.set()
            try:
                await serve
            finally:
                maint.cancel()
        try:
            loop.run_until_complete(main())
            if not self.running and not self.error:
                self.error = f"port {port} is already in use — change the port in NEXUS Remote settings"
        except SystemExit:
            self.error = f"port {port} is already in use — change the port in NEXUS Remote settings"
        except Exception as exc:
            self.error = f"remote service stopped: {exc}"
        finally:
            was = self.running
            self.running = False
            ready.set()
            try:
                loop.close()
            except Exception:
                pass
            if was:
                self.history.add("service_stopped")
            self.emit("status")

    def stop(self, reason: str = "NEXUS closed") -> None:
        with self._lock:
            if not self.running and self._thread is None:
                return
            self.emergency_disconnect(reason, quiet=True)
            if self._server is not None:
                self._server.should_exit = True
            th = self._thread
        if th is not None:
            th.join(6)
        self._thread = None
        self.bridge.bind_hub(None)
        self.emit("status")

    async def _maintenance(self) -> None:
        tick = 0
        while True:
            await asyncio.sleep(1.0)
            tick += 1
            try:
                self.input.watchdog()
                if self.hub.wants("telemetry") and tick % 2 == 0 and self.perms.allowed("monitor"):
                    snap = await asyncio.to_thread(self.monitor.snapshot, False)
                    snap["remote"] = self.traffic()
                    self.hub.publish({"type": "telemetry", **snap}, topic="telemetry")
                if tick % 30 == 0 and self.devices.all():
                    snap = await asyncio.to_thread(self.monitor.snapshot, False)
                    for title, body in self.monitor.alerts(snap):
                        self.hub.notify("health", title, body, level="warn")
                if tick % 5 == 0:
                    await self._expire_clients()
            except Exception as exc:
                print(f"[Remote] maintenance: {exc!r}")

    async def _expire_clients(self) -> None:
        for c in self.hub.clients():
            if not self.sessions.validate(c.token, touch=False) or not self.devices.get(c.session["device_id"]):
                try:
                    await c.ws.close(code=4001)
                except Exception:
                    pass

    # ── per-connection ───────────────────────────────────────────────────────
    def client_gone(self, client) -> None:
        self.hub.remove(client)
        s = client.session
        s["ws"] = max(0, s.get("ws", 1) - 1)
        if "screen" in client.topics:
            self.screen.remove_viewer()
        if "clipboard" in client.topics:
            self.clipboard.watch(False)
        if getattr(client, "used_input", False) or self.input.held_keys or self.input.held_buttons:
            self.input.release_all("phone disconnected")
        self.history.add("disconnected", device=s.get("device_name", ""))
        self.hub.notify("connection", "Phone disconnected", f"{s.get('device_name', 'Phone')} disconnected")
        self.emit("sessions")

    def _set_topic(self, client, topic: str, on: bool) -> None:
        if topic not in TOPIC_CAP:
            raise ValueError(f"unknown stream {topic!r}")
        if on:
            self.perms.require(TOPIC_CAP[topic])
            if topic in client.topics:
                return
            client.topics.add(topic)
            if topic == "screen":
                self.screen.add_viewer()
                self.history.add("screen_view_started", device=client.session["device_name"])
            elif topic == "clipboard":
                self.clipboard.watch(True)
        else:
            if topic not in client.topics:
                return
            client.topics.discard(topic)
            if topic == "screen":
                self.screen.remove_viewer()
                self.history.add("screen_view_stopped", device=client.session["device_name"])
            elif topic == "clipboard":
                self.clipboard.watch(False)

    async def handle_ws(self, client, m: dict) -> dict | None:
        t = m.get("type")
        s = client.session
        if t == "ping":
            if isinstance(m.get("rtt"), (int, float)):
                s["latency_ms"] = round(float(m["rtt"]))
            return {"type": "pong", "t": m.get("t")}
        if t == "subscribe":
            for topic, on in (m.get("topics") or {}).items():
                self._set_topic(client, str(topic), bool(on))
            return {"type": "subscribed", "topics": sorted(client.topics)}
        if t == "screen_config":
            self.perms.require("screen")
            return {"type": "screen_status", **self.screen.configure(m.get("monitor"), m.get("fps"),
                                                                      m.get("quality"), m.get("max_width"))}
        if t == "screen_ack":
            self.screen.ack(int(m.get("frame") or 0))
            return None
        if t in ("mouse", "key", "combo", "text", "release"):
            self.perms.require("input")
            if not self.input_rate.allow(s["id"]):
                return None
            client.used_input = True
            await asyncio.to_thread(self._input, m)
            return None if t in ("mouse",) else {"type": "ack"}
        if t == "chat":
            self.perms.require("chat")
            ok, why = await asyncio.to_thread(self.bridge.submit_text, str(m.get("text") or ""), s["device_name"])
            return {"type": "chat_ack", "ok": ok, "message": why}
        if t == "interrupt":
            self.perms.require("chat")
            self.bridge.interrupt()
            return None
        if t == "audio_end":
            self.perms.require("chat")
            self.bridge.audio_end()
            return None
        raise ValueError(f"unknown message {t!r}")

    def _input(self, m: dict) -> None:
        t = m["type"]
        ic = self.input
        if t == "release":
            ic.release_all("released by the phone")
        elif t == "mouse":
            op = m.get("op")
            if op == "move":
                ic.move(float(m.get("dx") or 0), float(m.get("dy") or 0),
                        float(m.get("sens") or self.cfg()["pointer_sensitivity"]))
            elif op == "abs":
                pos = self.screen.to_desktop(m.get("nx", 0), m.get("ny", 0))
                if pos is None:
                    raise InputError("start the screen view first")
                ic.move_to(*pos)
                if m.get("button"):
                    ic.button(str(m["button"]), str(m.get("action") or "click"))
            elif op == "button":
                ic.button(str(m.get("button") or "left"), str(m.get("action") or "click"))
            elif op == "scroll":
                ic.scroll(float(m.get("dy") or 0), float(m.get("dx") or 0))
            else:
                raise InputError("unknown mouse operation")
        elif t == "key":
            ic.key(str(m.get("key") or ""), str(m.get("action") or "press"))
        elif t == "combo":
            ic.combo([str(k) for k in (m.get("keys") or [])])
        elif t == "text":
            ic.text(str(m.get("text") or ""))

    # ── owner actions (desktop GUI) ──────────────────────────────────────────
    def create_pairing(self) -> dict:
        code, exp = self.pairing.new_code()
        addrs = self.addresses()
        # Tailscale Serve has a browser-trusted certificate and works both at home
        # and away, so it is the best pairing address when it is set up.
        base = addrs.get("serve") or addrs["lan"] or addrs["tailscale"] or addrs["local"]
        self.history.add("pairing_code_created")
        return {"code": code, "expires": exp, "url": f"{base}/#pair={code}", "addresses": addrs,
                "fingerprint": self.fingerprint}

    def decide_pairing(self, rid: str, approve: bool) -> dict | None:
        req = self.pairing.get(rid)
        if not req or req["state"] != "pending":
            return None
        dev_id = ""
        if approve:
            try:
                dev = self.devices.add(req["name"], req["public_key"], req.get("user_agent", ""))
                dev_id = dev["id"]
            except ValueError as exc:
                self.error = str(exc)
                approve = False
        out = self.pairing.decide(rid, approve, dev_id)
        self.history.add("pair_approved" if approve else "pair_denied", device=req["name"], addr=req["addr"])
        self.emit("devices")
        return out

    def revoke_device(self, device_id: str) -> bool:
        dev = self.devices.get(device_id)
        ok = self.devices.revoke(device_id)
        n = self.sessions.end_device(device_id)
        self.transfers.cancel_device(device_id)
        self._close_where(lambda c: c.session.get("device_id") == device_id)
        self.input.release_all("device revoked")
        if ok:
            self.history.add("device_revoked", device=(dev or {}).get("name", device_id), detail=f"{n} session(s) ended")
        self.emit("devices")
        return ok

    def end_session(self, sid: str, reason: str = "ended on the desktop") -> None:
        s = self.sessions.by_id(sid)
        self.sessions.end_session_id(sid)
        self._close_where(lambda c: c.session.get("id") == sid)
        self.input.release_all(reason)
        self.history.add("session_ended", device=(s or {}).get("device_name", ""), detail=reason)
        self.emit("sessions")

    def emergency_disconnect(self, reason: str = "emergency disconnect", quiet: bool = False) -> int:
        n = self.sessions.end_all()
        self.pairing.clear()
        self.screen.stop_all()
        self.clipboard.stop()
        self.input.release_all(reason)
        for j in self.transfers.list():
            self.transfers.cancel(j["id"])
        self._close_where(lambda c: True)
        if not quiet or n:
            self.history.add("emergency_disconnect" if not quiet else "all_sessions_ended",
                             detail=f"{n} session(s) ended — {reason}")
        self.emit("sessions")
        return n

    def _close_where(self, pred) -> None:
        loop = self.loop
        targets = [c for c in self.hub.clients() if pred(c)]
        if not targets or loop is None or loop.is_closed():
            return

        async def close():
            for c in targets:
                try:
                    await c.ws.close(code=4001)
                except Exception:
                    pass
        try:
            fut = asyncio.run_coroutine_threadsafe(close(), loop)
            if threading.current_thread() is not self._thread:
                fut.result(3)
        except Exception:
            pass

    def stop_screen(self) -> None:
        for c in self.hub.clients():
            c.topics.discard("screen")
        self.screen.stop_all()
        self.hub.publish({"type": "screen_stopped", "reason": "stopped on the desktop"})
        self.history.add("screen_view_stopped", detail="stopped on the desktop")

    def power_action(self, action: str) -> dict:
        from remote import power
        if action in power.DISRUPTIVE:
            self.hub.notify("connection", "Power action", power.ACTIONS[action])
        return power.perform(action)

    def _perm_changed(self, cap: str, value: bool) -> None:
        self.history.add("permission_changed", detail=f"{cap} {'on' if value else 'off'}")
        if not value:
            if cap == "input":
                self.input.release_all("input permission switched off")
            if cap == "screen":
                for c in self.hub.clients():
                    c.topics.discard("screen")
                self.screen.stop_all()
            if cap == "clipboard":
                for c in self.hub.clients():
                    c.topics.discard("clipboard")
                self.clipboard.stop()
        self.hub.publish({"type": "permissions", "permissions": self.perms.snapshot()})
        self.emit("permissions")

    def _hook_tasks(self) -> None:
        try:
            from core.tasks import desktop
        except Exception:
            return

        def on_task(event, task, text):
            from remote.agents import _row
            self.hub.publish({"type": "task", "event": event, "task": _row(task)})
            title = task.get("title") or "Task"
            research = task.get("agent") == "researcher"
            if event == "done":
                self.hub.notify("research" if research else "task_done",
                                "Research finished" if research else "Task finished", title,
                                data={"task": task.get("id")})
            elif event == "failed":
                self.hub.notify("failures", "Task failed", f"{title}: {(task.get('error') or '')[:200]}",
                                level="error", data={"task": task.get("id")})
        desktop.listeners.append(on_task)
        self._task_listener_added = True

    def status(self) -> dict:
        cfg = self.cfg()
        code = self.pairing.active_code()
        return {"enabled": cfg["enabled"], "running": self.running, "error": self.error,
                "port": cfg["port"], "addresses": self.addresses() if self.running else {},
                "fingerprint": self.fingerprint, "devices": self.devices.all(),
                "sessions": self.sessions.all(), "pending": self.pairing.pending(),
                "pairing_code": code, "screen": self.screen.status(), "traffic": self.traffic(),
                "permissions": self.perms.snapshot(), "tailscale": self.ts_status(),
                "history": self.history.recent(60)}


SERVICE: RemoteService | None = None


def service() -> RemoteService:
    global SERVICE
    if SERVICE is None:
        SERVICE = RemoteService()
    return SERVICE
