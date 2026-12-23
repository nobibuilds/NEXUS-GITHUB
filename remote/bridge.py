"""remote/bridge.py — NEXUS Remote's link to the one NEXUS intelligence core.

There is no second assistant here. A message typed or spoken on the phone goes
into the SAME live conversation the desktop is having (main.JarvisLive), with
the same memory, tools, research, agents and voice. What NEXUS says comes back
to the phone from the same transcript the desktop shows.

main.py calls `BRIDGE.attach(jarvis)` and the `on_*` hooks; the remote server
calls `submit_text`, `feed_audio`, `audio_end` and `interrupt`. When NEXUS
Remote is off, every hook is a cheap no-op (no hub, nothing to deliver).
"""
from __future__ import annotations

import threading
import time

AUDIO_RATE_OUT = 24000      # what the provider sends (main.RECEIVE_SAMPLE_RATE)
AUDIO_RATE_IN = 16000       # what the provider expects (main.SEND_SAMPLE_RATE)


class NexusBridge:
    def __init__(self):
        self.core = None              # main.JarvisLive, duck-typed
        self.hub = None               # remote.hub.Hub while the service runs
        self._lock = threading.Lock()
        self._partial_at = 0.0
        self.state = "offline"

    # ── wiring ───────────────────────────────────────────────────────────────
    def attach(self, core) -> None:
        self.core = core

    def bind_hub(self, hub) -> None:
        self.hub = hub

    @property
    def ready(self) -> bool:
        core = self.core
        return bool(core is not None and getattr(core, "session", None) is not None)

    # ── phone -> NEXUS ───────────────────────────────────────────────────────
    def submit_text(self, text: str, device_name: str = "phone") -> tuple[bool, str]:
        text = " ".join(str(text or "").split())[:4000]
        if not text:
            return False, "empty message"
        core = self.core
        if core is None or not hasattr(core, "remote_submit_text"):
            return False, "NEXUS is still starting — try again in a moment"
        # Shown first, so the phone's history is in order even when NEXUS
        # answers before this call returns.
        if self.hub is not None:
            self.hub.chat_event({"role": "user", "text": text, "origin": "phone", "final": True})
        ok, why = core.remote_submit_text(text, device_name)
        if not ok and self.hub is not None:
            self.hub.chat_event({"role": "system", "text": f"Not sent: {why}", "final": True})
        return ok, why

    def feed_audio(self, pcm16: bytes) -> bool:
        core = self.core
        if core is None or not hasattr(core, "remote_feed_audio"):
            return False
        return bool(core.remote_feed_audio(pcm16))

    def audio_end(self) -> None:
        core = self.core
        if core is not None and hasattr(core, "remote_audio_end"):
            core.remote_audio_end()

    def interrupt(self) -> None:
        core = self.core
        if core is not None and hasattr(core, "remote_interrupt"):
            core.remote_interrupt()

    def snapshot(self) -> dict:
        core = self.core
        if core is not None and hasattr(core, "remote_state"):
            try:
                return core.remote_state()
            except Exception:
                pass
        return {"ready": self.ready, "state": self.state}

    # ── NEXUS -> phone (called by main.py; must be cheap and never raise) ────
    def on_user_text(self, text: str, origin: str = "voice") -> None:
        if self.hub is not None and text:
            self.hub.chat_event({"role": "user", "text": text, "origin": origin, "final": True})

    def on_system(self, text: str) -> None:
        if self.hub is not None and text:
            self.hub.chat_event({"role": "system", "text": text, "final": True})

    def on_assistant_partial(self, text: str) -> None:
        if self.hub is None or not text:
            return
        now = time.monotonic()
        if now - self._partial_at < 0.12:      # ~8 updates/s is plenty on mobile data
            return
        self._partial_at = now
        self.hub.publish({"type": "stream", "text": text[-4000:]})

    def on_assistant_final(self, text: str) -> None:
        if self.hub is not None and text:
            self.hub.chat_event({"role": "assistant", "text": text, "final": True})

    def on_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        if self.hub is not None:
            self.hub.publish({"type": "state", "state": state})

    def audio_wanted(self) -> bool:
        hub = self.hub
        return bool(hub is not None and hub.wants("audio"))

    def on_audio(self, pcm24k: bytes) -> None:
        if self.hub is not None and pcm24k:
            self.hub.publish(("audio", bytes(pcm24k)), topic="audio")

    def on_interrupt(self) -> None:
        if self.hub is not None:
            self.hub.publish({"type": "interrupt"})

    def on_log(self, text: str) -> None:
        """Errors from the desktop log become notifications."""
        if self.hub is None or not text:
            return
        if text.startswith("ERR:"):
            self.hub.notify("app_errors", "NEXUS error", text[4:].strip(), level="error")


BRIDGE = NexusBridge()
