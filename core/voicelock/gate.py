"""SpeakerGate: what of the microphone stream may reach the AI provider.

Runs after local speech detection and before the provider. It decides,
per utterance ("segment"), whether it is the owner speaking.

    IDLE      no speech. Blocks are replaced by digital silence before they
              leave the computer, so the provider keeps its timing and turn
              detection but hears nothing of the room. A 400 ms pre-roll ring
              keeps the start of the next utterance.
    HOLD      speech started. Audio is held locally, nothing is sent. After
              `first_ms` of speech a verification job runs on the Voice Lock
              worker thread; while it is uncertain more speech is collected
              (up to `max_hold_ms`).
    ACCEPTED  the owner was verified: the held audio (pre-roll included) is
              released at once, and the rest of the utterance streams live.
              Every `reverify_ms` of further speech the latest 1.5 s is
              checked again; if it is clearly someone else, the gate closes
              (takeover).
    REJECTED  not the owner (or uncertain at MAXIMUM, or two voices, or a
              suspected recording). The held audio is discarded, never sent;
              silence is sent instead. The newest 1.5 s keep being checked, so
              the owner can still get through a long stretch of background
              speech (TV) without waiting for it to stop.

A segment ends after `end_ms` of non-speech; the gate returns to IDLE.

Thread model: push() is called from one thread (the asyncio loop for the
desktop microphone, the same for the phone). Verification runs on the
runtime's worker thread and hands its verdict back through _deliver(), under
the gate's lock; the result is applied on the next push(). Nothing here
touches Qt or the provider.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

RATE = 16000
BRIDGE_MS = 300.0     # non-speech shorter than this inside an utterance is still talking


@dataclass
class GateTiming:
    first_ms: float = 1200.0      # speech needed before the first verdict
    step_ms: float = 500.0        # more speech before re-trying an uncertain one
    max_hold_ms: float = 2500.0   # stop waiting and decide
    min_ms: float = 450.0         # shorter blips are not instructions
    end_ms: float = 700.0         # silence that ends an utterance
    preroll_ms: float = 400.0
    reverify_ms: float = 2000.0
    window_ms: float = 1500.0     # audio used for re-verification


TIMINGS = {
    "balanced": GateTiming(first_ms=1200.0, max_hold_ms=2500.0),
    "strict": GateTiming(first_ms=1500.0, max_hold_ms=3000.0),
    "maximum": GateTiming(first_ms=1500.0, max_hold_ms=3000.0, reverify_ms=1500.0),
}


class GateEvent:
    def __init__(self, kind: str, verdict=None, segment: int = 0, t_onset: float = 0.0):
        self.kind = kind            # segment_start | verified | rejected | takeover | segment_end | blocked
        self.verdict = verdict
        self.segment = segment
        self.t_onset = t_onset

    def __repr__(self) -> str:
        return f"GateEvent({self.kind}, seg={self.segment})"


class SpeakerGate:
    IDLE, HOLD, ACCEPTED, REJECTED = "idle", "hold", "accepted", "rejected"

    def __init__(self, submit, *, name: str = "mic", clock=time.monotonic,
                 timing: GateTiming | None = None, silence_when_idle: bool = True,
                 remember=None) -> None:
        """`submit(audio_f32, kind, can_wait, callback)` queues a verification;
        `callback(verdict)` is later called from the worker thread, or with
        None when verification is impossible (fail closed)."""
        self._submit = submit
        # remember(samples): called with each accepted utterance when it ends,
        # so anti-spoofing can recognise a later replay of any part of it.
        self._remember = remember
        self._accepted: list[bytes] = []
        self.name = name
        self.clock = clock
        self.timing = timing or GateTiming()
        self.silence_when_idle = silence_when_idle
        self._lock = threading.Lock()
        self.state = self.IDLE
        self.segment = 0
        self._pre: deque = deque()
        self._pre_bytes = 0
        self._hold: list[bytes] = []
        self._recent: deque = deque()       # newest window_ms of the segment
        self._recent_bytes = 0
        self._speech_ms = 0.0
        self._silence_ms = 0.0
        self._since_check_ms = 0.0
        self._next_check_ms = 0.0
        self._inflight = False
        self._pending: list = []            # verdicts waiting to be applied
        self._events: list[GateEvent] = []
        self._onset = 0.0
        self.last_verdict = None

    # ── public ────────────────────────────────────────────────────────────
    def set_timing(self, timing: GateTiming) -> None:
        with self._lock:
            self.timing = timing

    def reset(self) -> None:
        with self._lock:
            self._accepted = []
            self._end_segment(emit=False)
            self._pre.clear()
            self._pre_bytes = 0

    @property
    def busy(self) -> bool:
        """An utterance is being held or verified."""
        return self.state == self.HOLD

    def push(self, pcm: bytes, speech: bool, t: float | None = None) -> tuple[bytes, list[GateEvent]]:
        """Feed one processed block (int16 LE mono 16 kHz). Returns the bytes
        to forward to the provider now (may be empty) and any events."""
        t = self.clock() if t is None else t
        with self._lock:
            out = bytearray()
            self._apply_verdicts(out)
            ms = len(pcm) / 2 / RATE * 1000.0
            if self.state == self.IDLE:
                if speech:
                    self._start_segment(t, ms)
                    self._hold.extend(self._pre)
                    self._pre.clear()
                    self._pre_bytes = 0
                    self._hold.append(pcm)
                    self._add_recent(pcm)
                    self._maybe_check()
                else:
                    self._add_pre(pcm)
                    out += self._silence(pcm)
            else:
                self._track(speech, ms)
                self._add_recent(pcm)
                if self.state == self.HOLD:
                    self._hold.append(pcm)
                elif self.state == self.ACCEPTED:
                    out += pcm
                    self._keep_accepted(pcm)
                else:
                    out += self._silence(pcm)
                if self._silence_ms >= self.timing.end_ms:
                    self._segment_over()
                else:
                    self._maybe_check()
            events, self._events = self._events, []
            return bytes(out), events

    def finish(self, timeout: float = 2.0) -> tuple[bytes, list[GateEvent]]:
        """The input stopped (phone push-to-talk released): decide on what is
        held now, waiting up to `timeout` for the verdict. Blocking — call
        it from a worker thread, not the event loop."""
        deadline = time.monotonic() + timeout
        with self._lock:
            if self.state == self.HOLD and not self._inflight:
                self._request(final=True)
        while True:
            with self._lock:
                done = not self._inflight
            if done or time.monotonic() > deadline:
                break
            time.sleep(0.01)
        with self._lock:
            out = bytearray()
            self._apply_verdicts(out)
            if self.state == self.HOLD:          # no verdict in time: fail closed
                self._reject(None)
            self._end_segment(emit=True)
            events, self._events = self._events, []
            return bytes(out), events

    # ── internals (lock held) ─────────────────────────────────────────────
    def _silence(self, pcm: bytes) -> bytes:
        return bytes(len(pcm)) if self.silence_when_idle else b""

    def _add_pre(self, pcm: bytes) -> None:
        self._pre.append(pcm)
        self._pre_bytes += len(pcm)
        cap = int(self.timing.preroll_ms / 1000 * RATE) * 2
        while self._pre_bytes > cap and self._pre:
            self._pre_bytes -= len(self._pre.popleft())

    def _add_recent(self, pcm: bytes) -> None:
        self._recent.append(pcm)
        self._recent_bytes += len(pcm)
        cap = int(self.timing.window_ms / 1000 * RATE) * 2
        while self._recent_bytes > cap and len(self._recent) > 1:
            self._recent_bytes -= len(self._recent.popleft())

    def _start_segment(self, t: float, ms: float) -> None:
        self.segment += 1
        self.state = self.HOLD
        self._onset = t
        self._speech_ms = ms
        self._silence_ms = 0.0
        self._since_check_ms = 0.0
        self._next_check_ms = self.timing.first_ms
        self._recent.clear()
        self._recent_bytes = 0
        self._events.append(GateEvent("segment_start", segment=self.segment, t_onset=t))

    def _track(self, speech: bool, ms: float) -> None:
        if speech:
            # Pauses between syllables and words (the VAD marks many frames
            # of running speech as non-speech) count as speaking time when
            # they are short, so the first verdict comes after ~first_ms of
            # talking, not of voiced frames.
            gap = self._silence_ms if self._silence_ms <= BRIDGE_MS else 0.0
            self._speech_ms += ms + gap
            self._since_check_ms += ms + gap
            self._silence_ms = 0.0
        else:
            self._silence_ms += ms
        # Bound memory for a hold that never resolves (verifier stalled).
        if self.state == self.HOLD and len(self._hold) * 0.02 > 8.0:
            self._hold = self._hold[-int(8.0 / 0.02):]

    def _maybe_check(self) -> None:
        if self._inflight:
            return
        tm = self.timing
        if self.state == self.HOLD:
            if self._speech_ms >= self._next_check_ms:
                final = self._speech_ms >= tm.max_hold_ms
                self._request(final=final)
        elif self.state in (self.ACCEPTED, self.REJECTED):
            every = tm.reverify_ms if self.state == self.ACCEPTED else tm.window_ms
            if self._since_check_ms >= every and self._recent_bytes >= int(tm.window_ms / 1000 * RATE) * 2 * 0.9:
                self._request(final=True, rolling=True)

    def _request(self, final: bool, rolling: bool = False) -> None:
        if rolling:
            audio = b"".join(self._recent)
            kind = "reverify" if self.state == self.ACCEPTED else "recheck"
        else:
            audio = b"".join(self._hold)
            kind = "initial"
        samples = np.frombuffer(audio, dtype="<i2").astype(np.float32) / 32768.0
        self._inflight = True
        self._since_check_ms = 0.0
        seg = self.segment
        state = self.state

        def callback(verdict, _seg=seg, _state=state, _kind=kind):
            with self._lock:
                self._inflight = False
                if _seg == self.segment and self.state == _state:
                    self._pending.append((_kind, verdict))
        try:
            self._submit(samples, kind, not final, callback)
        except Exception:
            self._inflight = False
            self._pending.append((kind, None))

    def _apply_verdicts(self, out: bytearray) -> None:
        pending, self._pending = self._pending, []
        for kind, v in pending:
            self.last_verdict = v
            if kind == "initial" and self.state == self.HOLD:
                if v is None:
                    self._reject(None, blocked=True)
                elif v.accepted:
                    self._accept(v, out, b"".join(self._hold))
                elif v.decided:
                    self._reject(v)
                else:
                    self._next_check_ms = self._speech_ms + self.timing.step_ms
                    if self._next_check_ms > self.timing.max_hold_ms:
                        self._next_check_ms = self.timing.max_hold_ms
                    self._maybe_check()
            elif kind == "reverify" and self.state == self.ACCEPTED:
                if v is not None and not v.accepted and v.decided and v.reason != "too little speech":
                    self.state = self.REJECTED
                    self._accepted = []
                    self._events.append(GateEvent("takeover", v, self.segment, self._onset))
            elif kind == "recheck" and self.state == self.REJECTED:
                if v is not None and v.accepted:
                    self._accept(v, out, b"".join(self._recent))

    def _keep_accepted(self, pcm: bytes) -> None:
        if self._remember is not None and len(self._accepted) < 500:     # <= 10 s
            self._accepted.append(pcm)

    def _accept(self, v, out: bytearray, audio: bytes) -> None:
        self.state = self.ACCEPTED
        out += audio
        self._accepted = []
        self._keep_accepted(audio)
        self._hold = []
        self._since_check_ms = 0.0
        self._events.append(GateEvent("verified", v, self.segment, self._onset))

    def _reject(self, v, blocked: bool = False) -> None:
        self.state = self.REJECTED
        self._hold = []
        self._since_check_ms = 0.0
        self._events.append(GateEvent("blocked" if blocked else "rejected", v,
                                      self.segment, self._onset))

    def _segment_over(self) -> None:
        if self.state == self.HOLD:
            if self._speech_ms >= self.timing.min_ms:
                if not self._inflight:
                    self._request(final=True)
                # Keep holding until the verdict arrives; it is applied on a
                # later push. The utterance has ended, so nothing more is
                # added to it except trailing silence (bounded in _track).
                return
            self._hold = []
            self._events.append(GateEvent("rejected", None, self.segment, self._onset))
        self._end_segment(emit=True)

    def _end_segment(self, emit: bool) -> None:
        if self._accepted and self._remember is not None:
            audio = np.frombuffer(b"".join(self._accepted), dtype="<i2").astype(np.float32) / 32768.0
            try:
                self._remember(audio)
            except Exception:
                pass
        self._accepted = []
        if emit and self.state != self.IDLE:
            self._events.append(GateEvent("segment_end", self.last_verdict, self.segment, self._onset))
        self.state = self.IDLE
        self._hold = []
        self._recent.clear()
        self._recent_bytes = 0
        self._speech_ms = self._silence_ms = self._since_check_ms = 0.0
