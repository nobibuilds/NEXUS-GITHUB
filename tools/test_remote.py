"""NEXUS Remote automated tests (no phone, no real desktop input).

These run the real FastAPI app in-process (Starlette TestClient) and, for the
transport test, a real uvicorn HTTPS server on a free port. Mouse/keyboard go
to a recording backend, the screen source is synthetic, power actions use a
fake runner, and every file test works inside a temporary folder — nothing
touches real user files, the real clipboard or the real config.

Real Windows + smartphone checks are listed in docs/REMOTE_TEST_REPORT.md.

Run:  python -X utf8 -m unittest tools.test_remote -v
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature  # noqa: E402

from remote import settings  # noqa: E402
from remote.inputctl import FakeBackend  # noqa: E402
from remote.security import auth_message  # noqa: E402

ALL_ON = {k: True for k in settings.DEFAULT_PERMISSIONS}


class Phone:
    """A simulated phone: WebCrypto-style P-256 key, raw r||s signatures."""

    def __init__(self, client, name="Test Phone"):
        self.c = client
        self.name = name
        self.key = ec.generate_private_key(ec.SECP256R1())
        spki = self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                 serialization.PublicFormat.SubjectPublicKeyInfo)
        self.pub = base64.b64encode(spki).decode()
        self.device_id = ""
        self.token = ""

    def sign(self, msg: bytes) -> str:
        r, s = decode_dss_signature(self.key.sign(msg, ec.ECDSA(hashes.SHA256())))
        return base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()

    def pair_request(self, code):
        return self.c.post("/api/pair/request", json={"code": code, "name": self.name, "public_key": self.pub})

    def login(self):
        n = self.c.post("/api/auth/challenge", json={"device_id": self.device_id}).json()["nonce"]
        r = self.c.post("/api/auth/session", json={"device_id": self.device_id, "nonce": n,
                                                   "signature": self.sign(auth_message(self.device_id, n))})
        if r.status_code == 200:
            self.token = r.json()["token"]
        return r

    def h(self, mutate=False):
        h = {"Authorization": f"Bearer {self.token}"}
        if mutate:
            h["X-Nexus-Nonce"] = secrets.token_urlsafe(18)
            h["X-Nexus-Time"] = str(int(time.time() * 1000))
        return h

    def get(self, url, **kw):
        return self.c.get(url, headers=self.h(), **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(url, json=json, headers=self.h(True), **kw)


def recv_type(ws, kind, limit=50):
    for _ in range(limit):
        m = ws.receive_json()
        if m.get("type") == kind:
            return m
    raise AssertionError(f"no {kind} message")


class RemoteTestBase(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from remote.server import build_app
        from remote.service import RemoteService
        # Windows TEMP is under AppData, which remote file access deliberately blocks.
        self.tmp = Path(tempfile.mkdtemp(prefix="nexus-remote-test-", dir=Path.home() if sys.platform == "win32" else None))
        self.root = self.tmp / "files"
        self.root.mkdir()
        settings.use_memory_store({"enabled": True, "permissions": dict(ALL_ON),
                                   "file_roots": [str(self.root)]})
        self.fake = FakeBackend()
        self.svc = RemoteService(base_dir=self.tmp / "remote", input_backend=self.fake,
                                 persist=True, extra_hosts={"testclient"})
        self.app = build_app(self.svc)
        self.client = TestClient(self.app)
        self.events = []
        self.svc.listeners.append(lambda e, d: self.events.append((e, d)))

    def tearDown(self):
        self.svc.screen.stop_all()
        self.client.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def paired_phone(self, name="Test Phone") -> Phone:
        p = Phone(self.client, name)
        code = self.svc.create_pairing()["code"]
        rid = p.pair_request(code).json()["request_id"]
        self.svc.decide_pairing(rid, True)
        p.device_id = self.client.get(f"/api/pair/status?id={rid}").json()["device_id"]
        self.assertEqual(p.login().status_code, 200)
        return p


# ── Stage 1: pairing, authentication, sessions ───────────────────────────────

class TestPairing(RemoteTestBase):
    def test_full_pairing_flow_needs_desktop_approval(self):
        p = Phone(self.client)
        code = self.svc.create_pairing()["code"]
        r = p.pair_request(code)
        self.assertEqual(r.status_code, 200)
        rid = r.json()["request_id"]
        self.assertTrue(any(e == "pair_request" for e, _ in self.events))
        # Not trusted until approved
        self.assertEqual(self.client.get(f"/api/pair/status?id={rid}").json()["state"], "pending")
        self.svc.decide_pairing(rid, True)
        st = self.client.get(f"/api/pair/status?id={rid}").json()
        self.assertEqual(st["state"], "approved")
        p.device_id = st["device_id"]
        self.assertEqual(p.login().status_code, 200)
        self.assertEqual(p.get("/api/state").status_code, 200)
        # Persisted: only the PUBLIC key is stored
        saved = json.loads((self.tmp / "remote" / "devices.json").read_text())
        self.assertEqual(saved["devices"][0]["public_key"], p.pub)
        self.assertNotIn("token", json.dumps(saved))

    def test_code_is_single_use(self):
        code = self.svc.create_pairing()["code"]
        self.assertEqual(Phone(self.client).pair_request(code).status_code, 200)
        self.assertEqual(Phone(self.client).pair_request(code).status_code, 401)

    def test_code_expires(self):
        code = self.svc.create_pairing()["code"]
        with patch("remote.security._now", return_value=time.time() + 400):
            self.assertEqual(Phone(self.client).pair_request(code).status_code, 401)

    def test_denied_request_never_becomes_a_device(self):
        p = Phone(self.client)
        rid = p.pair_request(self.svc.create_pairing()["code"]).json()["request_id"]
        self.svc.decide_pairing(rid, False)
        self.assertEqual(self.client.get(f"/api/pair/status?id={rid}").json()["state"], "denied")
        self.assertEqual(self.svc.devices.all(), [])

    def test_rejects_non_p256_key(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        spki = base64.b64encode(k.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        r = self.client.post("/api/pair/request", json={"code": self.svc.create_pairing()["code"],
                                                        "name": "x", "public_key": spki})
        self.assertEqual(r.status_code, 400)


class TestAuth(RemoteTestBase):
    def test_unauthenticated_requests_rejected(self):
        for url in ("/api/state", "/api/monitor", "/api/files/roots", "/api/agents", "/api/chat/history"):
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.assertEqual(self.client.get("/api/state", headers={"Authorization": "Bearer forged"}).status_code, 401)

    def test_wrong_key_cannot_sign_in(self):
        good = self.paired_phone()
        thief = Phone(self.client)
        thief.device_id = good.device_id           # knows the id, not the key
        self.assertEqual(thief.login().status_code, 401)

    def test_challenge_cannot_be_replayed(self):
        p = self.paired_phone()
        n = self.client.post("/api/auth/challenge", json={"device_id": p.device_id}).json()["nonce"]
        body = {"device_id": p.device_id, "nonce": n, "signature": p.sign(auth_message(p.device_id, n))}
        self.assertEqual(self.client.post("/api/auth/session", json=body).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/session", json=body).status_code, 401)

    def test_post_replay_rejected(self):
        p = self.paired_phone()
        h = p.h(True)
        r1 = self.client.post("/api/notifications/prefs", json={"prefs": {}}, headers=h)
        r2 = self.client.post("/api/notifications/prefs", json={"prefs": {}}, headers=h)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 409)
        old = dict(p.h(True), **{"X-Nexus-Time": str(int((time.time() - 600) * 1000))})
        self.assertEqual(self.client.post("/api/notifications/prefs", json={}, headers=old).status_code, 409)

    def test_failed_attempts_are_rate_limited(self):
        for _ in range(6):
            Phone(self.client).pair_request("WRONGCOD")
        r = Phone(self.client).pair_request(self.svc.create_pairing()["code"])
        self.assertEqual(r.status_code, 429)

    def test_session_expiry(self):
        p = self.paired_phone()
        self.svc.sessions.idle_s = 0.05
        time.sleep(0.1)
        self.assertEqual(p.get("/api/state").status_code, 401)
        self.assertEqual(p.login().status_code, 200)      # paired device signs in again silently

    def test_revocation_ends_sessions_and_trust(self):
        p = self.paired_phone()
        self.assertTrue(self.svc.revoke_device(p.device_id))
        self.assertEqual(p.get("/api/state").status_code, 401)
        self.assertEqual(p.login().status_code, 401)

    def test_end_single_session(self):
        p = self.paired_phone()
        sid = p.get("/api/state").json()["session"]
        self.svc.end_session(sid)
        self.assertEqual(p.get("/api/state").status_code, 401)

    def test_emergency_disconnect(self):
        a, b = self.paired_phone("A"), self.paired_phone("B")
        self.svc.input.key("ctrl", "down")
        self.svc.emergency_disconnect()
        self.assertEqual(a.get("/api/state").status_code, 401)
        self.assertEqual(b.get("/api/state").status_code, 401)
        self.assertEqual(self.svc.input.held_keys, {})
        self.assertIn(("key", 0x11, False), self.fake.events)
        self.assertEqual(len(self.svc.devices.all()), 2)    # still paired

    def test_network_allow_list(self):
        from remote.netinfo import client_allowed
        for ok in ("127.0.0.1", "192.168.1.20", "10.0.0.5", "172.20.1.1", "100.101.102.103", "::1",
                   "fd7a:115c:a1e0::1"):
            self.assertTrue(client_allowed(ok), ok)
        for bad in ("8.8.8.8", "1.2.3.4", "172.32.0.1", "100.128.0.1", "2001:4860::1", "garbage"):
            self.assertFalse(client_allowed(bad), bad)
        self.svc.extra_hosts.clear()
        self.assertEqual(self.client.get("/api/info").status_code, 403)   # "testclient" is not an IP

    def test_remote_disabled_means_no_capability(self):
        p = self.paired_phone()
        settings.save(enabled=False)
        self.assertEqual(p.get("/api/monitor").status_code, 403)

    def test_security_headers(self):
        r = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", r.headers["content-security-policy"])
        self.assertEqual(r.headers["x-frame-options"], "DENY")


# ── Stage 2: conversations through the one NEXUS core ───────────────────────

class FakeCore:
    """Stands in for main.JarvisLive's remote_* methods."""

    def __init__(self):
        self.session = object()
        self.texts, self.audio, self.ends, self.interrupts = [], [], 0, 0

    def remote_submit_text(self, text, device):
        self.texts.append((text, device))
        return True, "sent"

    def remote_feed_audio(self, pcm):
        self.audio.append(len(pcm))
        return True

    def remote_audio_end(self):
        self.ends += 1

    def remote_interrupt(self):
        self.interrupts += 1

    def remote_state(self):
        return {"ready": True, "speaking": False}


class TestConversation(RemoteTestBase):
    def setUp(self):
        super().setUp()
        from remote.bridge import BRIDGE
        self.bridge = BRIDGE
        self.core = FakeCore()
        BRIDGE.attach(self.core)
        BRIDGE.bind_hub(self.svc.hub)

    def tearDown(self):
        self.bridge.attach(None)
        self.bridge.bind_hub(None)
        super().tearDown()

    def test_text_goes_to_the_same_core_and_history(self):
        p = self.paired_phone("Pixel")
        r = p.post("/api/chat/send", {"text": "  what is on my calendar  "})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.core.texts, [("what is on my calendar", "Pixel")])
        # NEXUS answers -> phone history gets both sides
        self.bridge.on_assistant_final("You have two meetings.")
        live = p.get("/api/chat/history").json()["live"]
        self.assertEqual([m["role"] for m in live], ["user", "assistant"])
        self.assertEqual(live[1]["text"], "You have two meetings.")

    def test_chat_permission_enforced(self):
        p = self.paired_phone()
        settings.save(permissions={"chat": False})
        self.assertEqual(p.post("/api/chat/send", {"text": "hi"}).status_code, 403)
        self.assertEqual(self.core.texts, [])

    def test_core_not_ready(self):
        p = self.paired_phone()
        self.bridge.attach(None)
        self.assertEqual(p.post("/api/chat/send", {"text": "hi"}).status_code, 503)

    def test_voice_audio_interrupt_and_streaming_over_websocket(self):
        p = self.paired_phone()
        with self.client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "auth", "token": p.token})
            self.assertEqual(ws.receive_json()["type"], "hello")
            ws.send_json({"seq": 1, "type": "subscribe", "topics": {"audio": True}})
            self.assertEqual(recv_type(ws, "subscribed")["topics"], ["audio"])
            ws.send_bytes(b"\x12" + b"\x00\x01" * 320)        # unsupported audio tag
            ws.send_bytes(b"\x11" + b"\x00\x01" * 320)        # push-to-talk
            ws.send_json({"seq": 2, "type": "audio_end"})
            ws.send_json({"seq": 3, "type": "interrupt"})
            ws.send_json({"seq": 4, "type": "ping", "t": 5})
            while ws.receive_json().get("type") != "pong":
                pass
            # NEXUS speaks: audio + streamed text + manual stop reach the phone
            self.bridge.on_assistant_partial("Hello th")
            self.bridge.on_audio(b"\x00" * 4800)
            self.bridge.on_interrupt()
            got = set()
            while len(got) < 3:
                m = ws.receive()
                if m.get("bytes"):
                    self.assertEqual(m["bytes"][0], 0x01)
                    self.assertEqual(len(m["bytes"]), 4801)
                    got.add("audio")
                else:
                    t = json.loads(m["text"])["type"]
                    if t in ("stream", "interrupt"):
                        got.add(t)
            self.assertEqual(got, {"audio", "stream", "interrupt"})
        self.assertEqual(self.core.audio, [640])
        self.assertEqual(self.core.ends, 1)
        self.assertEqual(self.core.interrupts, 1)

    def test_memory_is_readable(self):
        p = self.paired_phone()
        rows = [{"category": "notes", "key": "car", "value": "blue Civic", "updated": ""}]
        with patch("memory.memory_manager.all_entries_for_ui", return_value=rows):
            r = p.get("/api/memory?q=civic").json()
        self.assertEqual(r["entries"][0]["key"], "car")


# ── Stage 3: applications, system monitoring, power ─────────────────────────

class TestApps(RemoteTestBase):
    def test_launch_reports_the_tools_verified_outcome(self):
        p = self.paired_phone()
        from core import outcome
        with patch("actions.open_app.open_app", return_value=outcome.done("open_app", app="Notepad", verified=True)) as m:
            r = p.post("/api/apps/launch", {"name": "Notepad"})
        m.assert_called_once_with({"app_name": "Notepad"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["verified"])
        with patch("actions.open_app.open_app", return_value=outcome.failed("open_app", "not installed")):
            r = p.post("/api/apps/launch", {"name": "Nope"})
        self.assertEqual(r.status_code, 422)
        self.assertFalse(r.json()["ok"])

    def test_injection_in_app_names_and_urls_rejected(self):
        p = self.paired_phone()
        for bad in ("calc & del C:\\*", "notepad | whoami", "x`y", "$(reboot)"):
            self.assertEqual(p.post("/api/apps/launch", {"name": bad}).status_code, 400, bad)
        with patch("webbrowser.open") as browser:
            for bad in ("file:///C:/Windows/System32/cmd.exe", "javascript:alert(1)", "ms-settings:",
                        "http://a\r\nb", "https://[", "https://example.com:invalid"):
                r = p.post("/api/apps/url", {"url": bad})
                self.assertEqual(r.status_code, 422, bad)
            browser.assert_not_called()
        with patch("webbrowser.open", return_value=True) as m:
            self.assertEqual(p.post("/api/apps/url", {"url": "example.com"}).status_code, 200)
        m.assert_called_once_with("https://example.com", new=2)

    def test_window_and_close_use_existing_tools(self):
        p = self.paired_phone()
        from core import outcome
        with patch("actions.window_control.window_control",
                   return_value=outcome.done("window_control", now="minimized", verified=True)) as m:
            self.assertEqual(p.post("/api/apps/window", {"action": "minimize", "app": "Spotify"}).status_code, 200)
        self.assertEqual(m.call_args[0][0]["action"], "minimize")
        self.assertEqual(p.post("/api/apps/window", {"action": "format_disk"}).status_code, 422)
        with patch("actions.computer_control.computer_control",
                   return_value=outcome.done("close_app", closed="Notepad", verified=True)) as m:
            self.assertEqual(p.post("/api/apps/close", {"app": "Notepad"}).status_code, 200)
        self.assertEqual(m.call_args[0][0], {"action": "close_app", "app_name": "Notepad"})

    def test_volume_verified_by_reading_back(self):
        p = self.paired_phone()
        state = {"v": 30}
        with patch("actions.computer_settings.volume_set", side_effect=lambda v: state.update(v=v)), \
             patch("actions.computer_settings.volume_get", side_effect=lambda: state["v"]), \
             patch("actions.computer_settings.mute_get", return_value=False):
            r = p.post("/api/apps/volume", {"value": 55}).json()
        self.assertTrue(r["verified"])
        self.assertEqual(r["volume"], 55)

    def test_permission_off_blocks_apps(self):
        p = self.paired_phone()
        settings.save(permissions={"apps": False})
        self.assertEqual(p.post("/api/apps/launch", {"name": "Notepad"}).status_code, 403)


class TestMonitor(RemoteTestBase):
    def test_real_telemetry(self):
        import psutil
        p = self.paired_phone()
        snap = p.get("/api/monitor?processes=1").json()
        self.assertTrue(0 <= snap["cpu"]["percent"] <= 100)
        self.assertAlmostEqual(snap["ram"]["total_gb"], round(psutil.virtual_memory().total / 2**30, 2), places=1)
        self.assertGreater(snap["uptime_s"], 0)
        self.assertTrue(snap["disks"])
        self.assertIsInstance(snap["processes"], list)
        # unmeasurable values are null, never invented
        if snap["cpu"]["temp_c"] is not None:
            self.assertTrue(5 < snap["cpu"]["temp_c"] < 120)
        self.assertIsInstance(snap["gpu"], list)

    def test_alerts(self):
        from remote.monitor import Monitor
        m = Monitor()
        snap = {"cpu": {"percent": 99, "temp_c": 95}, "ram": {"percent": 97}, "gpu": [],
                "disks": [{"mount": "C:\\", "percent": 98}], "battery": {"percent": 9, "plugged": False}}
        titles = []
        for _ in range(3):
            titles += [t for t, _ in m.alerts(snap)]
        self.assertEqual(sorted(set(titles)), sorted(["CPU is very busy", "Memory almost full", "CPU is hot",
                                                      "Disk almost full", "Battery low"]))
        self.assertEqual(len(titles), 5)            # each once (cool-down)


class TestPower(RemoteTestBase):
    def test_power_runs_at_once_when_confirmations_are_off(self):
        p = self.paired_phone()
        with patch("core.confirm._confirmations_on", return_value=False), patch("remote.power._WIN", True), \
             patch("remote.power._run", return_value=(True, "")) as run:
            self.assertEqual(p.post("/api/power", {"action": "shutdown"}).status_code, 200)
            run.assert_called_once()

    def test_disruptive_power_needs_confirmation(self):
        self.enterContext(patch("core.confirm._confirmations_on", return_value=True))
        p = self.paired_phone()
        calls = []
        with patch("remote.power._WIN", True), \
             patch("remote.power._run", side_effect=lambda argv: (calls.append(argv), (True, ""))[1]):
            r = p.post("/api/power", {"action": "shutdown"})
            self.assertEqual(r.status_code, 428)
            cid = r.json()["confirm_id"]
            self.assertEqual(calls, [])
            # confirmation is bound to the exact request
            self.assertEqual(p.post("/api/power", {"action": "restart", "confirm_id": cid}).status_code, 409)
            r = p.post("/api/power", {"action": "shutdown"})
            r = p.post("/api/power", {"action": "shutdown", "confirm_id": r.json()["confirm_id"]})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(calls[0][:4], ["shutdown", "/s", "/t", "15"])

    def test_power_off_by_default(self):
        settings.use_memory_store({"enabled": True})
        p = self.paired_phone()
        self.assertEqual(p.post("/api/power", {"action": "lock"}).status_code, 403)
        self.assertEqual(p.get("/api/power").status_code, 403)


# ── Stage 4: screen streaming, wireless mouse and keyboard ──────────────────

def synthetic_screen(counter):
    from PIL import Image
    def grab():
        counter[0] += 1
        shade = (counter[0] // 3) % 255       # changes every 3rd grab
        img = Image.new("RGB", (1920, 1080), (shade, 40, 90))
        return img, {"left": -1920, "top": 0, "width": 1920, "height": 1080}
    return grab


class TestScreenAndInput(RemoteTestBase):
    def test_stream_flow_control_adaptivity_and_pause(self):
        from remote.screen import ScreenStreamer
        frames, active = [], []
        counter = [0]
        st = ScreenStreamer(frames.append, on_active=active.append, grab=synthetic_screen(counter))
        st.configure(fps=30, quality=60, max_width=960)
        st.add_viewer()
        time.sleep(0.5)
        # never more than 2 frames in flight without acks
        self.assertEqual(len([f for f in frames if b'"frame"' in f[:200]]), 2)
        for seq in list(st._inflight):
            st.ack(seq)
        time.sleep(0.3)
        hdr_len = int.from_bytes(frames[-1][:2], "big")
        hdr = json.loads(frames[-1][2:2 + hdr_len])
        self.assertEqual((hdr["w"], hdr["iw"], hdr["left"]), (1920, 960, -1920))   # scaled, multi-monitor offset
        self.assertEqual(frames[-1][2 + hdr_len:2 + hdr_len + 2], b"\xff\xd8")      # JPEG
        # slow acks lower quality
        q0 = st.quality
        for seq in list(st._inflight):
            st._inflight[seq] -= 2.0                # pretend these took 2 s
            st.ack(seq)
        self.assertLess(st.quality, q0)
        st.remove_viewer()
        self.assertEqual(active, [True, False])
        time.sleep(0.3)
        n = counter[0]
        time.sleep(0.4)
        self.assertEqual(counter[0], n)             # nothing captured with no viewer

    def test_unchanged_screen_sends_nothing(self):
        from PIL import Image
        from remote.screen import ScreenStreamer
        frames = []
        img = Image.new("RGB", (800, 600), (10, 10, 10))
        st = ScreenStreamer(frames.append, grab=lambda: (img, {"left": 0, "top": 0, "width": 800, "height": 600}))
        st._capture_once(None)
        st.ack(st.seq)
        st._capture_once(None)
        st._capture_once(None)
        self.assertEqual(st.frames_sent, 1)

    def test_tap_maps_to_the_right_monitor_pixel(self):
        from remote.screen import ScreenStreamer
        st = ScreenStreamer(lambda f: None, grab=synthetic_screen([0]))
        st._capture_once(None)
        self.assertEqual(st.to_desktop(0.5, 0.5), (-1920 + 960, 540))
        self.assertEqual(st.to_desktop(2, -1), (-1, 0))           # clamped

    def test_screen_subscription_requires_permission_and_stops_on_disconnect(self):
        settings.save(permissions={"screen": False})
        p = self.paired_phone()
        with self.client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "auth", "token": p.token})
            recv_type(ws, "hello")
            ws.send_json({"seq": 1, "type": "subscribe", "topics": {"screen": True}})
            self.assertEqual(recv_type(ws, "error")["capability"], "screen")
            settings.save(permissions={"screen": True})
            self.svc.screen._grab = synthetic_screen([0])
            ws.send_json({"seq": 2, "type": "subscribe", "topics": {"screen": True}})
            recv_type(ws, "subscribed")
            self.assertEqual(self.svc.screen.viewers, 1)
            for _ in range(50):
                m = ws.receive()
                if m.get("bytes"):
                    self.assertEqual(m["bytes"][0], 0x02)
                    break
        for _ in range(40):
            if self.svc.screen.viewers == 0:
                break
            time.sleep(0.05)
        self.assertEqual(self.svc.screen.viewers, 0)
        self.assertTrue(any(e == "screen_active" and d is True for e, d in self.events))
        self.assertTrue(any(e == "screen_active" and d is False for e, d in self.events))

    def test_mouse_keyboard_messages(self):
        p = self.paired_phone()
        with self.client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "auth", "token": p.token})
            recv_type(ws, "hello")
            seq = 0

            def send(m):
                nonlocal seq
                seq += 1
                ws.send_json(dict(m, seq=seq))
            send({"type": "mouse", "op": "move", "dx": 10, "dy": -5, "sens": 2})
            send({"type": "mouse", "op": "button", "button": "right", "action": "click"})
            send({"type": "mouse", "op": "button", "button": "left", "action": "double"})
            send({"type": "mouse", "op": "scroll", "dy": -240})
            send({"type": "text", "text": "Hi€\n"})
            send({"type": "combo", "keys": ["ctrl", "shift", "esc"]})
            send({"type": "key", "key": "f5"})
            send({"type": "key", "key": "mediaplaypause"})
            send({"type": "combo", "keys": ["ctrl", "alt", "delete"]})
            self.assertIn("Ctrl+Alt+Del", recv_type(ws, "error")["error"])
            send({"type": "key", "key": "rm -rf"})
            self.assertIn("unknown key", recv_type(ws, "error")["error"])
            send({"type": "mouse", "op": "button", "button": "left", "action": "down"})
            send({"type": "ping", "t": 1})
            recv_type(ws, "pong")
        ev = self.fake.events
        self.assertIn(("move", 20, -10), ev)
        self.assertIn(("btn", "right", True), ev)
        self.assertEqual(ev.count(("btn", "left", True)), 3)    # double click + held down
        self.assertIn(("wheel", -240, 0), ev)
        self.assertEqual([e[1] for e in ev if e[0] == "char"], ["H", "i", "€"])
        self.assertIn(("key", 0x0D, True), ev)
        i = ev.index(("key", 0x11, True))
        self.assertEqual(ev[i:i + 6], [("key", 0x11, True), ("key", 0x10, True), ("key", 0x1B, True),
                                       ("key", 0x1B, False), ("key", 0x10, False), ("key", 0x11, False)])
        self.assertIn(("key", 0x74, True), ev)
        self.assertIn(("key", 0xB3, True), ev)
        self.assertNotIn(("key", 0x2E, True), ev)
        # the socket closed with the left button down: it was released
        self.assertEqual(ev[-5:][0], ("btn", "left", False))
        self.assertEqual(self.svc.input.held_buttons, {})

    def test_input_permission_off_releases_held_keys(self):
        self.svc.input.key("shift", "down")
        self.svc.perms.set("input", False)
        self.assertEqual(self.svc.input.held_keys, {})
        self.assertIn(("key", 0x10, False), self.fake.events)

    def test_watchdog_releases_stuck_button(self):
        self.svc.input.button("left", "down")
        self.svc.input.last_activity -= 60
        self.assertEqual(self.svc.input.watchdog(), 1)
        self.assertEqual(self.svc.input.held_buttons, {})

    def test_nexus_lock_blocks_remote_input(self):
        with patch("core.inputlock.held", return_value=True):
            with self.assertRaises(Exception):
                self.svc.input.move(5, 5)


# ── Stage 5: files, transfers, agents, notifications, clipboard ─────────────

class TestFiles(RemoteTestBase):
    def setUp(self):
        super().setUp()
        (self.root / "docs").mkdir()
        (self.root / "docs" / "report.txt").write_text("hello report")
        (self.root / "notes.md").write_text("# notes")
        (self.root / ".ssh").mkdir()
        (self.root / ".ssh" / "id_rsa").write_text("PRIVATE")
        (self.root / "api_keys.json").write_text("{}")
        (self.root / "server.pem").write_text("KEY")
        self.outside = self.tmp / "outside.txt"
        self.outside.write_text("secret outside")

    def test_listing_hides_sensitive_files(self):
        p = self.paired_phone()
        names = [e["name"] for e in p.get("/api/files/list?root=0").json()["entries"]]
        self.assertEqual(names, ["docs", "notes.md"])

    def test_traversal_and_protected_paths_refused(self):
        p = self.paired_phone()
        for bad in ("../outside.txt", "docs/../../outside.txt", "..\\outside.txt", "C:/Windows/win.ini",
                    "/etc/passwd", "docs/report.txt:stream", ".ssh/id_rsa", "api_keys.json", "server.pem",
                    "docs/%2e%2e/%2e%2e/outside.txt"):
            r = p.post("/api/files/ticket", {"root": 0, "path": bad})
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(p.get("/api/files/list?root=7").status_code, 400)

    def test_symlink_escape_refused(self):
        p = self.paired_phone()
        try:
            os.symlink(self.tmp, self.root / "link")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        self.assertEqual(p.post("/api/files/ticket", {"root": 0, "path": "link/outside.txt"}).status_code, 400)
        self.assertNotIn("link", [e["name"] for e in p.get("/api/files/list?root=0").json()["entries"]])

    def test_upload_download_roundtrip(self):
        p = self.paired_phone()
        data = os.urandom(300_000)
        r = self.client.post("/api/files/upload?root=0&path=docs&name=photo.jpg", content=data,
                             headers=p.h(True))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((self.root / "docs" / "photo.jpg").read_bytes(), data)
        # never overwrites
        r = self.client.post("/api/files/upload?root=0&path=docs&name=photo.jpg", content=b"x", headers=p.h(True))
        self.assertEqual(r.json()["name"], "photo (1).jpg")
        t = p.post("/api/files/ticket", {"root": 0, "path": "docs/photo.jpg"}).json()["ticket"]
        r = self.client.get(f"/api/files/download?ticket={t}")
        self.assertEqual(r.content, data)
        self.assertEqual(self.client.get(f"/api/files/download?ticket={t}").status_code, 401)   # single use
        kinds = [(j["kind"], j["state"]) for j in p.get("/api/transfers").json()["transfers"]]
        self.assertIn(("download", "done"), kinds)
        self.assertIn(("upload", "done"), kinds)

    def test_malicious_uploads_refused(self):
        p = self.paired_phone()
        for name in ("evil.exe", "run.bat", "x.ps1", "a.lnk", "macro.docm", "y.vbs"):
            r = self.client.post(f"/api/files/upload?root=0&name={name}", content=b"MZ", headers=p.h(True))
            self.assertEqual(r.status_code, 400, name)
        r = self.client.post("/api/files/upload?root=0&name=..%2F..%2Fescape.txt", content=b"x", headers=p.h(True))
        self.assertEqual(r.status_code, 200)
        self.assertTrue((self.root / "escape.txt").exists())      # path stripped to a plain name
        self.assertFalse((self.tmp / "escape.txt").exists())
        settings.save(max_upload_mb=1)
        r = self.client.post("/api/files/upload?root=0&name=big.bin", content=b"x" * (2 * 2**20), headers=p.h(True))
        self.assertEqual(r.status_code, 413)
        self.assertFalse(list(self.root.glob("*.nexus-part")))

    def test_rename_mkdir_copy_move_delete(self):
        self.enterContext(patch("core.confirm._confirmations_on", return_value=True))
        p = self.paired_phone()
        self.assertEqual(p.post("/api/files/mkdir", {"root": 0, "path": "", "name": "new"}).status_code, 200)
        self.assertEqual(p.post("/api/files/rename", {"root": 0, "path": "notes.md", "name": "n2.md"}).status_code, 200)
        self.assertEqual(p.post("/api/files/rename", {"root": 0, "path": "n2.md", "name": "n2.exe"}).status_code, 400)
        r = p.post("/api/files/transfer", {"op": "copy", "src_root": 0, "src_path": "docs", "dst_root": 0, "dst_path": "new"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((self.root / "new" / "docs" / "report.txt").read_text(), "hello report")
        body = {"op": "move", "src_root": 0, "src_path": "n2.md", "dst_root": 0, "dst_path": "new"}
        r = p.post("/api/files/transfer", body)
        self.assertEqual(r.status_code, 428)
        r = p.post("/api/files/transfer", dict(body, confirm_id=r.json()["confirm_id"]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue((self.root / "new" / "n2.md").exists())
        r = p.post("/api/files/delete", {"root": 0, "path": "new/n2.md"})
        self.assertEqual(r.status_code, 428)                       # needs approval
        self.assertTrue((self.root / "new" / "n2.md").exists())
        trashed = []
        import types
        fake = types.ModuleType("send2trash")
        fake.send2trash = lambda path: (trashed.append(path), os.remove(path))
        with patch.dict(sys.modules, {"send2trash": fake}):
            r = p.post("/api/files/delete", {"root": 0, "path": "new/n2.md", "confirm_id": r.json()["confirm_id"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(trashed), 1)
        self.assertEqual(p.post("/api/files/delete", {"root": 0, "path": ""}).status_code, 428)

    def test_search_and_transfers_permission(self):
        p = self.paired_phone()
        res = p.get("/api/files/search?root=0&q=report").json()["results"]
        self.assertEqual([r["path"] for r in res], ["docs/report.txt"])
        self.assertEqual(p.get("/api/files/search?root=0&q=id_rsa").json()["results"], [])
        settings.save(permissions={"transfers": False})
        self.assertEqual(p.post("/api/files/ticket", {"root": 0, "path": "notes.md"}).status_code, 403)
        self.assertEqual(p.get("/api/files/list?root=0").status_code, 200)     # browsing still allowed

    def test_cancel_copy(self):
        from remote.files import FileError, Transfers
        big = self.root / "big.bin"
        big.write_bytes(b"\0" * (5 * 2**20))
        tr = Transfers()
        job = tr.new("copy", "big.bin")
        tr.cancel(job["id"])
        with self.assertRaises(FileError):
            self.svc.files.transfer("copy", 0, "big.bin", 0, "docs", job)
        self.assertFalse((self.root / "docs" / "big.bin").exists())


class TestAgentsAndNotifications(RemoteTestBase):
    def setUp(self):
        super().setUp()
        from core.tasks import desktop
        from core.tasks.engine import TaskEngine
        self.engine = TaskEngine(self.tmp / "tasks", self.tmp / "reports", [desktop.agents_dir()],
                                 notify=desktop._notify, autostart=False)
        self._old = desktop._engine
        desktop._engine = self.engine
        self.svc._hook_tasks()

    def tearDown(self):
        from core.tasks import desktop
        desktop._engine = self._old
        desktop.listeners.clear()
        super().tearDown()

    def test_operator_mission_requires_live_capabilities(self):
        from core.tasks import desktop
        from unittest.mock import Mock
        phone = self.paired_phone()
        player = Mock()
        with patch.object(desktop, "_player", player):
            self.assertEqual(phone.post("/api/tasks", {"agent":"operator","text":"open cmd"}).status_code, 400)
            self.svc.perms.set("apps", False)
            self.assertEqual(phone.post("/api/tasks", {"agent":"operator","text":"open Paint"}).status_code, 403)
            reply = phone.post("/api/tasks", {"agent":"operator","text":"metrics"})
            self.assertEqual(reply.status_code, 200, reply.text)
            tid = reply.json()["id"]
            self.svc.perms.set("monitor", False)
            self.engine._dispatch()
            self.engine._workers[tid].join(3)
            self.assertEqual(self.engine.get(tid)["status"], "failed")
            player.run_tool.assert_not_called()

    def test_delegate_monitor_cancel(self):
        p = self.paired_phone()
        r = p.post("/api/tasks", {"text": "Research solid-state batteries and write a report", "agent": "auto"})
        self.assertEqual(r.status_code, 200, r.text)
        tid = r.json()["id"]
        self.assertEqual(r.json()["status"], "queued")
        data = p.get("/api/agents").json()
        self.assertIn("researcher", [a["name"] for a in data["agents"]])
        self.assertEqual(data["tasks"][0]["id"], tid)
        self.assertTrue(self.engine.get(tid)["via"] == "nexus-remote")
        self.assertTrue(p.post(f"/api/tasks/{tid}/cancel").json()["ok"])
        self.assertEqual(p.get(f"/api/tasks/{tid}").json()["status"], "cancelled")
        self.assertEqual(p.post(f"/api/tasks/{tid}/explode").status_code, 400)

    def test_completion_notifies_and_report_downloadable(self):
        p = self.paired_phone()
        tid = p.post("/api/tasks", {"text": "Summarize my unfinished tasks"}).json()["id"]
        rep = self.tmp / "reports" / "summary.md"
        rep.parent.mkdir(parents=True, exist_ok=True)
        rep.write_text("# Summary")
        with patch("core.tasks.desktop.reports_dir", return_value=self.tmp / "reports"):
            self.engine._finish(tid, "done", result="3 unfinished tasks", report=str(rep))
            notes = p.get("/api/notifications").json()["notifications"]
            self.assertEqual(notes[0]["category"], "task_done")
            files = p.get(f"/api/tasks/{tid}").json()["files"]
            self.assertEqual(files[0]["name"], "summary.md")
            t = p.post(f"/api/tasks/{tid}/ticket", {"name": "summary.md"}).json()["ticket"]
        self.assertEqual(self.client.get(f"/api/files/download?ticket={t}").content, b"# Summary")
        self.assertEqual(p.post(f"/api/tasks/{tid}/ticket", {"name": "../../etc/passwd"}).status_code, 404)

    def test_notification_preferences(self):
        p = self.paired_phone()
        r = p.post("/api/notifications/prefs", {"prefs": {"health": False, "bogus": True}})
        self.assertEqual(r.json()["prefs"]["health"], False)
        self.assertNotIn("bogus", r.json()["prefs"])
        note = self.svc.hub.notify("health", "Hot", "CPU 95")
        self.assertFalse(note["push"])                 # kept in the list, not pushed


class TestClipboard(RemoteTestBase):
    def test_sensitive_detection(self):
        from remote.clipboard import sensitive_reason
        for text, why in (("482913", "one-time code"), ("Tr0ub4dor&3x!", "password"),
                          ("sk-abcdefghijklmnopqrstuvwx", "API key"), ("4111 1111 1111 1111", "card number"),
                          ("-----BEGIN RSA PRIVATE KEY-----\nabc", "private key"),
                          ("eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4", "token"),
                          ("password: hunter2", "password")):
            self.assertEqual(sensitive_reason(text), why, text)
        for text in ("https://example.com/page?id=4", "def main():\n    print('hi')", "Meet at 5pm", "hello-world"):
            self.assertEqual(sensitive_reason(text), "", text)

    def test_clipboard_opt_in_and_withheld(self):
        settings.use_memory_store({"enabled": True, "file_roots": [str(self.root)]})   # defaults: clipboard off
        p = self.paired_phone()
        self.assertEqual(p.get("/api/clipboard").status_code, 403)
        settings.save(permissions={"clipboard": True})
        box = {"t": "123456"}
        with patch("remote.clipboard.read_pc", side_effect=lambda: (box["t"], "")), \
             patch("remote.clipboard.write_pc", side_effect=lambda t: box.update(t=t)):
            self.assertEqual(p.get("/api/clipboard").json()["withheld"], "one-time code")
            self.assertEqual(p.get("/api/clipboard?force=1").json()["text"], "123456")
            self.assertEqual(p.post("/api/clipboard", {"text": "print('x')"}).status_code, 200)
            self.assertEqual(box["t"], "print('x')")
            self.assertEqual(p.get("/api/clipboard").json()["text"], "print('x')")


# ── Stage 6: internet mode through Tailscale ─────────────────────────────────

class TestInternetMode(RemoteTestBase):
    SERVE_JSON = json.dumps({"TCP": {"443": {"HTTPS": True}},
                             "Web": {"nexus-pc.tail1234.ts.net:443": {
                                 "Handlers": {"/": {"Proxy": "https+insecure://127.0.0.1:8765"}}}}})

    def _fake_run(self, out="", code=0, err=""):
        import subprocess
        return lambda args, timeout=8.0: subprocess.CompletedProcess(["tailscale", *args], code, out, err)

    def test_tailscale_addresses_allowed_and_public_refused(self):
        from remote.netinfo import client_allowed
        for ok in ("100.101.102.103", "fd7a:115c:a1e0::1", "192.168.1.20", "10.0.0.5", "127.0.0.1"):
            self.assertTrue(client_allowed(ok), ok)
        for bad in ("8.8.8.8", "100.128.0.1", "2001:4860::8888", ""):
            self.assertFalse(client_allowed(bad), bad)

    def test_public_peer_gets_403_before_any_route(self):
        from fastapi.testclient import TestClient
        with TestClient(self.app, client=("203.0.113.9", 5000)) as c:
            self.assertEqual(c.get("/api/info").status_code, 403)
            self.assertEqual(c.get("/").status_code, 403)
        self.assertTrue(any(r["event"] == "refused" for r in self.svc.history.recent(500)))

    def test_serve_status_parsed(self):
        from remote import netinfo
        with patch.object(netinfo, "_ts_run", self._fake_run(self.SERVE_JSON)):
            st = netinfo.tailscale_serve_status(8765)
        self.assertEqual(st, {"active": True, "url": "https://nexus-pc.tail1234.ts.net", "error": ""})
        with patch.object(netinfo, "_ts_run", self._fake_run(self.SERVE_JSON)):
            self.assertFalse(netinfo.tailscale_serve_status(9999)["active"])
        with patch.object(netinfo, "_ts_run", lambda *a, **k: None):
            self.assertIn("not installed", netinfo.tailscale_serve_status(8765)["error"])

    def test_serve_command_is_tailnet_only(self):
        from remote import netinfo
        seen = []

        def run(args):
            seen.append(args)
            return {"ok": True, "output": ""}
        with patch.object(netinfo, "_ts_run", self._fake_run(self.SERVE_JSON)):
            r = netinfo.tailscale_serve(8765, True, runner=run)
            netinfo.tailscale_serve(8765, False, runner=run)
        self.assertEqual(r, {"ok": True, "url": "https://nexus-pc.tail1234.ts.net", "output": ""})
        self.assertEqual(seen, [["serve", "--bg", "https+insecure://127.0.0.1:8765"],
                                ["serve", "--https=443", "off"]])
        self.assertFalse(any("funnel" in " ".join(a) for a in seen))

    @unittest.skipIf(sys.platform == "win32", "uses a POSIX stand-in for the tailscale CLI")
    def test_serve_never_hangs_waiting_for_https_consent(self):
        """Real subprocess: a fake CLI that prints a consent link and then waits forever."""
        from remote import netinfo
        fake = self.tmp / "tailscale"
        fake.write_text("#!/bin/sh\necho 'Serve is not enabled on your tailnet.'\n"
                        "echo '         https://login.tailscale.com/f/serve?node=abc123'\nsleep 60\n")
        fake.chmod(0o755)
        t0 = time.monotonic()
        with patch.object(netinfo, "_tailscale_exe", lambda: str(fake)):
            r = netinfo.tailscale_serve(8765, True)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertFalse(r["ok"])
        self.assertEqual(r["consent_url"], "https://login.tailscale.com/f/serve?node=abc123")

    @unittest.skipIf(sys.platform == "win32", "uses a POSIX stand-in for the tailscale CLI")
    def test_serve_error_reported(self):
        from remote import netinfo
        fake = self.tmp / "tailscale"
        fake.write_text("#!/bin/sh\necho 'error: failed to connect to local tailscaled' >&2\nexit 1\n")
        fake.chmod(0o755)
        with patch.object(netinfo, "_tailscale_exe", lambda: str(fake)):
            r = netinfo.tailscale_serve(8765, True)
        self.assertFalse(r["ok"])
        self.assertIn("failed to connect", r["error"])

    def test_serve_only_pairing_hides_direct_addresses(self):
        settings.save(lan=False)
        with patch.object(self.svc, "ts_status", return_value={
                "running": True, "ip": "100.70.1.2", "dns_name": "pc.example.ts.net"}), \
                patch.object(self.svc, "serve_url", return_value="https://pc.example.ts.net"):
            info = self.svc.create_pairing()
        self.assertTrue(info["url"].startswith("https://pc.example.ts.net/#pair="))
        for key in ("lan", "tailscale", "magicdns"):
            self.assertFalse(info["addresses"][key])

    def test_pairing_link_prefers_private_https(self):
        with patch.object(type(self.svc), "ts_status", lambda s: {"running": True, "ip": "100.70.1.2",
                                                                    "dns_name": "nexus-pc.tail1234.ts.net"}), \
             patch.object(type(self.svc), "serve_url", lambda s, max_age=30.0: "https://nexus-pc.tail1234.ts.net"):
            info = self.svc.create_pairing()
        self.assertTrue(info["url"].startswith("https://nexus-pc.tail1234.ts.net/#pair="))
        self.assertEqual(info["addresses"]["tailscale"], f"https://100.70.1.2:{self.svc.cfg()['port']}")

    def test_forwarded_address_only_trusted_from_loopback(self):
        from fastapi.testclient import TestClient
        code = "WRONGCOD"
        with TestClient(self.app, client=("127.0.0.1", 5000)) as c:
            c.post("/api/pair/request", json={"code": code, "name": "x", "public_key": "x"},
                   headers={"X-Forwarded-For": "100.90.1.7"})
            c.post("/api/pair/request", json={"code": code, "name": "x", "public_key": "x"},
                   headers={"X-Forwarded-For": "8.8.8.8"})
        with TestClient(self.app, client=("192.168.1.30", 5000)) as c:
            c.post("/api/pair/request", json={"code": code, "name": "x", "public_key": "x"},
                   headers={"X-Forwarded-For": "100.90.1.8"})
        addrs = [r["addr"] for r in self.svc.history.recent(500) if r["event"] == "pair_failed"]
        self.assertIn("100.90.1.7", addrs)       # Tailscale Serve: the phone's tailnet address
        self.assertIn("127.0.0.1", addrs)        # spoofed public value ignored
        self.assertIn("192.168.1.30", addrs)     # header from a LAN peer ignored
        self.assertNotIn("8.8.8.8", addrs)
        self.assertNotIn("100.90.1.8", addrs)

    def test_websocket_through_serve_hostname(self):
        """Serve keeps the Host header, so the Origin check still passes for the .ts.net name."""
        p = self.paired_phone()
        host = "nexus-pc.tail1234.ts.net"
        with self.client.websocket_connect("/ws", headers={"origin": f"https://{host}", "host": host}) as ws:
            ws.send_json({"type": "auth", "token": p.token})
            self.assertEqual(recv_type(ws, "hello")["type"], "hello")


class TestRealTransport(unittest.TestCase):
    """A real uvicorn HTTPS server + WebSocket on localhost (TLS on the wire)."""

    def test_https_pairing_and_websocket(self):
        import asyncio
        import socket
        import ssl
        import httpx
        import websockets
        from remote.service import RemoteService
        tmp = Path(tempfile.mkdtemp(prefix="nexus-remote-tls-"))
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        settings.use_memory_store({"enabled": True, "port": port, "lan": False, "permissions": dict(ALL_ON),
                                   "file_roots": [str(tmp)]})
        fake = FakeBackend()
        svc = RemoteService(base_dir=tmp / "remote", input_backend=fake)
        try:
            self.assertTrue(svc.start(), svc.error)
            self.assertTrue(svc.fingerprint)
            self.assertEqual(svc._server.config.host, "127.0.0.1")
            base = f"https://127.0.0.1:{port}"
            with httpx.Client(base_url=base, verify=False, timeout=10) as c:
                # plain HTTP to the TLS port must not work
                with self.assertRaises(httpx.HTTPError):
                    httpx.get(f"http://127.0.0.1:{port}/api/info", timeout=3)
                self.assertEqual(c.get("/api/info").json()["name"], "NEXUS Remote")
                phone = Phone(c)
                rid = phone.pair_request(svc.create_pairing()["code"]).json()["request_id"]
                svc.decide_pairing(rid, True)
                phone.device_id = c.get(f"/api/pair/status?id={rid}").json()["device_id"]
                self.assertEqual(phone.login().status_code, 200)

            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE

            async def ws_flow():
                uri = f"wss://127.0.0.1:{port}/ws"
                # 1. wrong token -> closed
                async with websockets.connect(uri, ssl=ctx) as ws:
                    await ws.send(json.dumps({"type": "auth", "token": "nope"}))
                    with self.assertRaises(websockets.ConnectionClosed):
                        await asyncio.wait_for(ws.recv(), 5)
                # 2. cross-site origin -> refused
                with self.assertRaises(websockets.InvalidStatus):        # HTTP 403 at handshake
                    async with websockets.connect(uri, ssl=ctx, origin="https://evil.example") as ws:
                        await asyncio.wait_for(ws.recv(), 5)
                # 3. real session: hello, ping, input, then drop the connection mid-drag
                async with websockets.connect(uri, ssl=ctx) as ws:
                    await ws.send(json.dumps({"type": "auth", "token": phone.token}))
                    hello = json.loads(await asyncio.wait_for(ws.recv(), 5))
                    self.assertEqual(hello["type"], "hello")
                    await ws.send(json.dumps({"seq": 1, "type": "ping", "t": 1}))
                    while True:
                        m = json.loads(await asyncio.wait_for(ws.recv(), 5))
                        if m.get("type") == "pong":
                            break
                    await ws.send(json.dumps({"seq": 2, "type": "mouse", "op": "button",
                                              "button": "left", "action": "down"}))
                    await ws.send(json.dumps({"seq": 3, "type": "key", "key": "shift", "action": "down"}))
                    for _ in range(50):
                        if fake.events.count(("key", 0x10, True)):
                            break
                        await asyncio.sleep(0.05)
                    # a replayed sequence number is ignored
                    await ws.send(json.dumps({"seq": 3, "type": "key", "key": "a", "action": "press"}))
                    await asyncio.sleep(0.2)
                # connection gone -> everything released
                for _ in range(60):
                    if not svc.input.held_buttons and not svc.input.held_keys:
                        break
                    await asyncio.sleep(0.05)
            asyncio.run(ws_flow())
            self.assertIn(("btn", "left", True), fake.events)
            self.assertIn(("btn", "left", False), fake.events)
            self.assertIn(("key", 0x10, False), fake.events)
            self.assertNotIn(("key", 0x41, True), fake.events)       # replay ignored
            self.assertEqual(svc.input.held_buttons, {})
            self.assertEqual(svc.input.held_keys, {})
        finally:
            svc.stop()
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertFalse(svc.running)


if __name__ == "__main__":
    unittest.main(verbosity=2)
