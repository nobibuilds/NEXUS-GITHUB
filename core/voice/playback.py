"""Bounded single-speaker PCM queue with manual stop and generation tracking."""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from .levels import pcm_level


class PlaybackEngine:
    def __init__(self, rate: int = 24000, blocksize: int = 480, device=None,
                 max_buffer_s: float = 20.0, stream_factory=None,
                 clock=time.monotonic, preroll_ms=0) -> None:
        self.rate = int(rate)
        self.blocksize = int(blocksize)
        self.device = device
        self.clock = clock
        self._preroll = min(100,max(0,preroll_ms))/1000
        self._ready_by = 0.
        self.startup_holds = 0
        self._max_bytes = int(max_buffer_s * self.rate) * 2
        self._factory = stream_factory
        self._lock = threading.Lock()
        self._chunks: deque = deque()        # (gen, bytearray)
        self._bytes = 0
        self._gen = 0                        # generation being played
        self._dead_upto = 0                  # generations <= this are stale
        self._delivered: dict[int, int] = {}
        self.level = 0.0                     # post-gain display level, 0..1
        self.latency = 0.05                  # seconds, replaced by the device's
        self.underruns = 0
        self._last_audible = 0.0
        self._stream = None
        self.on_block = None                 # optional hook(level) — audio thread

    # ── lifecycle ──────────────────────────────────────────────────────────
    def start(self) -> None:
        factory = self._factory
        if factory is None:
            import sounddevice as sd
            factory = sd.RawOutputStream
        stream = factory(samplerate=self.rate, channels=1, dtype="int16",
                         blocksize=self.blocksize, device=self.device,
                         latency="low", callback=self._callback)
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._stream = stream
        lat = getattr(stream, "latency", None)
        try:
            lat = float(lat)
            if 0.0 < lat < 1.0:
                self.latency = lat
        except (TypeError, ValueError):
            pass

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()

    @property
    def alive(self) -> bool:
        st = self._stream
        return bool(st is not None and getattr(st, "active", True))

    # ── producer side (asyncio loop) ────────────────────────────────────────
    def enqueue(self, gen: int, pcm: bytes) -> bool:
        """Queue audio for response `gen`. False if it is stale or no room."""
        if not pcm:
            return True
        with self._lock:
            if gen <= self._dead_upto:
                return False
            if gen > self._gen:
                # A newer response supersedes anything still queued.
                self._chunks.clear()
                self._bytes = 0
                self._gen = gen
                self._ready_by = self.clock()+self._preroll if self._preroll else 0.
            elif gen < self._gen:
                return False
            if self._bytes + len(pcm) > self._max_bytes:
                return False
            self._chunks.append((gen, bytearray(pcm)))
            self._bytes += len(pcm)
            return True

    def cancel(self, gen: int | None = None) -> float:
        """Stop response `gen` (default: the current one) right now.

        Returns the seconds of audio thrown away."""
        with self._lock:
            target = self._gen if gen is None else gen
            self._dead_upto = max(self._dead_upto, target)
            if target < self._gen:
                return 0.
            self._ready_by = 0.
            dropped = self._bytes
            self._chunks.clear()
            self._bytes = 0
        return dropped / 2 / self.rate

    def buffered_seconds(self) -> float:
        with self._lock:
            return self._bytes / 2 / self.rate

    @property
    def generation(self) -> int:
        with self._lock:
            return self._gen

    def delivered_seconds(self, gen: int) -> float:
        with self._lock:
            return self._delivered.get(gen, 0) / self.rate

    def is_active(self, tail: float = 0.0) -> bool:
        """Audio queued, or audible output within the last `tail` seconds."""
        with self._lock:
            if self._bytes:
                return True
        return self.clock() - self._last_audible <= tail

    # ── consumer side (PortAudio callback thread) ───────────────────────────
    def _callback(self, outdata, frames, time_info, status) -> None:
        need = frames * 2
        out = bytearray(need)
        filled = 0
        gen_played = None
        with self._lock:
            holding = self._ready_by and self._bytes < 2*self.rate*self._preroll and self.clock()<self._ready_by
            if holding:
                self.startup_holds += 1
            else:
                self._ready_by = 0.
            while not holding and filled < need and self._chunks:
                gen, chunk = self._chunks[0]
                take = min(need - filled, len(chunk))
                out[filled:filled + take] = chunk[:take]
                if take == len(chunk):
                    self._chunks.popleft()
                else:
                    del chunk[:take]
                filled += take
                self._bytes -= take
                gen_played = gen
            if gen_played is not None:
                self._delivered[gen_played] = self._delivered.get(gen_played, 0) + filled // 2
                if len(self._delivered) > 16:
                    for old in sorted(self._delivered)[:-8]:
                        del self._delivered[old]
        if 0 < filled < need and gen_played is not None:
            self.underruns += 1
        outdata[:] = bytes(out)
        pcm = np.frombuffer(out, dtype="<i2")
        level = pcm_level(pcm) if filled else 0.0
        self.level = level
        now = self.clock()
        if level > 0.02:
            self._last_audible = now
        hook = self.on_block
        if hook is not None:
            try:
                hook(level)
            except Exception:
                pass
