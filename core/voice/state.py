"""Observable turn state and playback generations."""
from __future__ import annotations

import itertools
import threading
import time
from typing import Callable


class VoiceState:
    """Thread-safe bag of independent flags with change listeners.

    Listeners run on the thread that made the change and must be cheap (the
    UI listener only emits a queued Qt signal).
    """

    FIELDS = {
        "connected": False,        # a provider session is open
        "provider": "",            # "gemini-live" / "pipeline" / ""
        "mic_open": False,         # the capture stream is running
        "mic_muted": False,        # privacy mute / input lock
        "awake": True,             # wake-word gate open
        "user_speaking": False,    # local VAD hears probable user speech
        "thinking": False,         # waiting for the model's answer
        "synthesizing": False,     # audio for the reply is still arriving
        "speaking": False,         # the speaker is playing NEXUS audio
        "tools": 0,                # tool calls in flight
        "agents": 0,               # background agents running
        "partial": "",             # live user transcription
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._v = dict(self.FIELDS)
        self._listeners: list[Callable[[dict], None]] = []

    def subscribe(self, fn: Callable[[dict], None]) -> None:
        self._listeners.append(fn)

    def set(self, **changes) -> bool:
        with self._lock:
            changed = False
            for key, value in changes.items():
                if key not in self._v:
                    raise KeyError(key)
                if self._v[key] != value:
                    self._v[key] = value
                    changed = True
            snap = dict(self._v) if changed else None
        if snap is not None:
            for fn in list(self._listeners):
                try:
                    fn(snap)
                except Exception:
                    pass
        return changed

    def add(self, key: str, delta: int) -> None:
        with self._lock:
            current = int(self._v[key])
        self.set(**{key: max(0, current + delta)})

    def get(self, key: str):
        with self._lock:
            return self._v[key]

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._v)

    @staticmethod
    def label(snap: dict) -> str:
        if not snap.get("connected"):
            return "IDLE"
        if snap.get("speaking"):
            return "SPEAKING"
        if snap.get("thinking") or snap.get("synthesizing"):
            return "PROCESSING"
        if snap.get("mic_open") and not snap.get("mic_muted") and snap.get("awake", True):
            return "LISTENING"
        return "IDLE"

class CancelToken:
    """Set once; every holder sees it. Cheap enough to check per audio chunk."""

    __slots__ = ("gen", "_event", "reason", "at")

    def __init__(self, gen: int) -> None:
        self.gen = gen
        self._event = threading.Event()
        self.reason = ""
        self.at = 0.0

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self, reason: str = "") -> bool:
        if self._event.is_set():
            return False
        self.reason = reason
        self.at = time.monotonic()
        self._event.set()
        return True


class ResponseTracker:
    """Unique ids for each assistant response, so stale audio is recognisable.

    Every chunk of assistant audio is tagged with the generation that was
    current when it arrived. Cancelling a generation makes all of its chunks
    stale forever: they are dropped wherever they are found (the asyncio
    queue, the playback buffer), so an interrupted answer can never resume.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._current = CancelToken(next(self._ids))
        self._cancelled_through = 0
        self._open = False          # has audio arrived for the current one?

    @property
    def current(self) -> int:
        with self._lock:
            return self._current.gen

    @property
    def token(self) -> CancelToken:
        with self._lock:
            return self._current

    def begin(self) -> int:
        """A response is producing audio. Reuses the current id if it is still
        live, otherwise opens a fresh one."""
        with self._lock:
            if self._current.cancelled:
                self._current = CancelToken(next(self._ids))
            self._open = True
            return self._current.gen

    def finish(self) -> None:
        """The provider ended the turn normally; the next audio is a new one."""
        with self._lock:
            if not self._current.cancelled:
                self._current = CancelToken(next(self._ids))
            self._open = False

    def cancel(self, reason: str = "") -> int:
        """Cancel the current response. Returns the id that was cancelled."""
        with self._lock:
            tok = self._current
            tok.cancel(reason)
            self._cancelled_through = tok.gen
            self._open = False
            return tok.gen

    def discarded(self, gen: int) -> bool:
        """A normal turn end closes input but leaves queued playback valid."""
        with self._lock:
            return gen <= self._cancelled_through or gen > self._current.gen

    def is_stale(self, gen: int) -> bool:
        with self._lock:
            return gen != self._current.gen or self._current.cancelled
