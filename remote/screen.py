"""remote/screen.py — live screen streaming to the phone.

WHY NOT WEBRTC
    aiortc (the Python WebRTC stack) would add a large native dependency set
    (libav, libvpx, libopus) and an ICE/STUN layer to a desktop app whose
    remote traffic always flows over a LAN or a Tailscale tunnel anyway.
    Instead this streams JPEG frames over the existing authenticated
    WebSocket, with the things that make "repeated screenshots" low-latency:

    * flow control  — at most 2 frames in flight; the phone acks each one, so
                      a slow link never builds up seconds of stale video;
    * adaptivity    — quality and resolution step down when acks come back
                      slowly and back up when the link recovers;
    * change skip   — an unchanged screen sends nothing (a 64x36 thumbnail
                      hash), so a static desktop costs ~0 bandwidth;
    * zero cost idle— the capture thread exists only while a phone is
                      watching and exits when the last viewer leaves.

    Typical cost on a 1080p desktop at 8 fps, quality 55, 1280 px wide:
    40–120 KB per changed frame.
"""
from __future__ import annotations

import hashlib
import io
import json
import struct
import threading
import time


def list_monitors() -> list[dict]:
    try:
        import mss
        with mss.mss() as sct:
            mons = sct.monitors[1:]
        return [{"index": i + 1, "left": m["left"], "top": m["top"],
                 "width": m["width"], "height": m["height"],
                 "primary": (m["left"] == 0 and m["top"] == 0)} for i, m in enumerate(mons)]
    except Exception as exc:
        print(f"[Remote] monitor list unavailable: {exc}")
        return []


def _cursor_pos():
    try:
        import ctypes
        from ctypes import wintypes
        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return pt.x, pt.y
    except Exception:
        pass
    return None


def encode_frame(header: dict, jpeg: bytes) -> bytes:
    h = json.dumps(header, separators=(",", ":")).encode()
    return struct.pack(">H", len(h)) + h + jpeg


class ScreenStreamer:
    def __init__(self, publish, on_active=None, grab=None):
        self._publish = publish          # fn(bytes)
        self._on_active = on_active or (lambda active: None)
        self._grab = grab                # tests inject a frame source
        self._lock = threading.Lock()
        self._thread = None
        self._stop = threading.Event()
        self.viewers = 0
        self.monitor = 1
        self.target_fps = 8
        self.target_quality = 55
        self.max_width = 1280
        self.quality = 55
        self.scale = 1.0
        self.seq = 0
        self._inflight: dict[int, float] = {}
        self.rtt_ms = 0.0
        self.frames_sent = 0
        self.bytes_sent = 0
        self._last_hash = b""
        self._force = True
        self.geometry = None

    # ── control ──────────────────────────────────────────────────────────────
    def configure(self, monitor=None, fps=None, quality=None, max_width=None) -> dict:
        with self._lock:
            if monitor is not None:
                self.monitor = max(1, int(monitor))
            if fps is not None:
                self.target_fps = max(1, min(30, int(fps)))
            if quality is not None:
                self.target_quality = max(15, min(90, int(quality)))
                self.quality = self.target_quality
            if max_width is not None:
                self.max_width = max(320, min(3840, int(max_width)))
            self.scale = 1.0
            self._force = True
        return self.status()

    def status(self) -> dict:
        return {"active": self.viewers > 0, "viewers": self.viewers, "monitor": self.monitor,
                "fps": self.target_fps, "quality": self.quality, "target_quality": self.target_quality,
                "scale": round(self.scale, 2), "rtt_ms": round(self.rtt_ms),
                "frames": self.frames_sent, "bytes": self.bytes_sent}

    def add_viewer(self) -> None:
        with self._lock:
            self.viewers += 1
            self._force = True
            start = self._thread is None or not self._thread.is_alive()
            if start:
                self._stop.clear()
                self._thread = threading.Thread(target=self._run, daemon=True, name="remote-screen")
                self._thread.start()
        if start:
            self._on_active(True)

    def remove_viewer(self) -> None:
        with self._lock:
            self.viewers = max(0, self.viewers - 1)
            stop = self.viewers == 0
            if stop:
                self._stop.set()
                self._inflight.clear()
        if stop:
            self._on_active(False)

    def stop_all(self) -> None:
        with self._lock:
            was = self.viewers > 0
            self.viewers = 0
            self._stop.set()
            self._inflight.clear()
        if was:
            self._on_active(False)

    def ack(self, seq: int) -> None:
        t = self._inflight.pop(int(seq), None)
        if t is None:
            return
        rtt = (time.monotonic() - t) * 1000
        self.rtt_ms = rtt if not self.rtt_ms else self.rtt_ms * 0.7 + rtt * 0.3
        # adapt: slow link -> smaller/lower quality, fast link -> back to target
        if self.rtt_ms > 450:
            self.quality = max(20, self.quality - 6)
            if self.quality <= 30:
                self.scale = max(0.4, self.scale - 0.1)
        elif self.rtt_ms < 180:
            if self.scale < 1.0:
                self.scale = min(1.0, self.scale + 0.05)
            elif self.quality < self.target_quality:
                self.quality = min(self.target_quality, self.quality + 3)

    # ── capture loop ─────────────────────────────────────────────────────────
    def _grab_frame(self, sct):
        """-> (PIL.Image, monitor_dict) of the chosen monitor."""
        from PIL import Image
        mons = sct.monitors
        idx = self.monitor if 1 <= self.monitor < len(mons) else 1
        m = mons[idx]
        import sys
        if sys.platform == "win32":
            from core.omnivision import unlocked, engine, EXCLUDED
            from core import screenview, desktop_session
            if desktop_session.stopped() or not unlocked():
                raise PermissionError("Desktop unavailable")
            hidden = EXCLUDED | engine.exclusions
            if any(row["process"].casefold() in hidden and not row["minimized"]
                   for row in screenview.taskbar_windows()):
                raise PermissionError("Excluded application on desktop")
        shot = sct.grab(m)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX"), m

    def _run(self) -> None:
        sct = None
        try:
            if self._grab is None:
                import mss
                sct = mss.mss()
            while not self._stop.is_set():
                t0 = time.monotonic()
                # flow control: drop stale in-flight records after 3 s
                for s, t in list(self._inflight.items()):
                    if t0 - t > 3.0:
                        self._inflight.pop(s, None)
                        self.quality = max(20, self.quality - 10)
                if len(self._inflight) < 2:
                    try:
                        self._capture_once(sct)
                    except Exception as exc:
                        print(f"[Remote] screen capture failed: {exc}")
                        self._stop.wait(1.0)
                elapsed = time.monotonic() - t0
                self._stop.wait(max(0.005, 1.0 / self.target_fps - elapsed))
        finally:
            if sct is not None:
                try:
                    sct.close()
                except Exception:
                    pass

    def _capture_once(self, sct) -> None:
        from PIL import Image
        if self._grab is not None:
            img, mon = self._grab()
        else:
            img, mon = self._grab_frame(sct)
        thumb = img.resize((64, 36), Image.Resampling.BILINEAR).tobytes()
        h = hashlib.blake2b(thumb, digest_size=16).digest()
        cur = _cursor_pos()
        if h == self._last_hash and not self._force:
            # Screen unchanged: send only a cursor update when it moved.
            if cur and self.geometry and cur != self.geometry.get("cursor"):
                self.geometry["cursor"] = cur
                self._publish(encode_frame({"kind": "cursor", "cx": cur[0], "cy": cur[1]}, b""))
            return
        self._last_hash, self._force = h, False
        w = min(img.width, int(self.max_width * self.scale))
        if w < img.width:
            img = img.resize((w, max(1, int(img.height * w / img.width))), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=int(self.quality), optimize=False, progressive=False)
        jpeg = buf.getvalue()
        self.seq += 1
        self.geometry = {"left": mon["left"], "top": mon["top"], "width": mon["width"],
                         "height": mon["height"], "cursor": cur}
        header = {"kind": "frame", "seq": self.seq, "mon": self.monitor,
                  "left": mon["left"], "top": mon["top"], "w": mon["width"], "h": mon["height"],
                  "iw": img.width, "ih": img.height, "q": int(self.quality),
                  "cx": cur[0] if cur else None, "cy": cur[1] if cur else None}
        self._inflight[self.seq] = time.monotonic()
        frame = encode_frame(header, jpeg)
        self.frames_sent += 1
        self.bytes_sent += len(frame)
        self._publish(frame)

    def to_desktop(self, nx: float, ny: float) -> tuple[int, int] | None:
        """Phone tap at normalised (0..1) frame coordinates -> desktop pixels."""
        g = self.geometry
        if not g:
            return None
        nx, ny = min(1.0, max(0.0, float(nx))), min(1.0, max(0.0, float(ny)))
        return g["left"] + round(nx * (g["width"] - 1)), g["top"] + round(ny * (g["height"] - 1))
