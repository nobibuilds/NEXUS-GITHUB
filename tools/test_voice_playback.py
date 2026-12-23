"""Manual stop, output-device and queue regressions."""
from __future__ import annotations

import asyncio
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.voice import PlaybackEngine, ResponseTracker
from tools.test_voice_turns import FakeOutStream, make_engine


def tone(gen: int, n: int = 2400) -> bytes:
    """A chunk whose every sample says which response it belongs to."""
    return np.full(n, ((gen - 1) % 60 + 1) * 500, dtype="<i2").tobytes()


def gens_in(block: bytes) -> set[int]:
    v = np.frombuffer(block, dtype="<i2")
    return {int(x) // 500 for x in np.unique(v) if x}


class CancellationRaceTests(unittest.TestCase):
    def test_rapid_consecutive_interruptions_only_newest_plays(self):
        eng, stream = make_engine()
        tracker = ResponseTracker()
        late = []
        for _ in range(10):                     # ten interruptions in a row
            g = tracker.begin()
            eng.enqueue(g, tone(g))
            stream.pull(1)
            late.append(g)
            eng.cancel(tracker.cancel("you spoke"))
        g = tracker.begin()
        self.assertEqual(g, late[-1] + 1)
        for old in late:                         # late chunks from every old reply
            self.assertFalse(eng.enqueue(old, tone(old)))
        eng.enqueue(g, tone(g, 4800))
        played = set()
        for _ in range(12):
            played |= gens_in(stream.pull(1))
        self.assertEqual(played, {g})

    def test_threaded_cancel_never_lets_stale_audio_through(self):
        # Producer, PortAudio callback and canceller on three threads.
        eng, stream = make_engine()
        tracker = ResponseTracker()
        stop = threading.Event()
        log = []                                 # (cancelled gens so far, gens heard)
        lock = threading.Lock()
        cancelled: set[int] = set()

        def producer():
            while not stop.is_set():
                g = tracker.current
                eng.enqueue(g, tone(g, 480))
                time.sleep(0.0005)

        def callback_thread():
            while not stop.is_set():
                with lock:
                    snap = set(cancelled)
                buf = bytearray(960)
                stream.callback(buf, 480, None, None)
                log.append((snap, gens_in(bytes(buf))))
                time.sleep(0.0005)

        threads = [threading.Thread(target=producer), threading.Thread(target=callback_thread)]
        for t in threads:
            t.start()
        for _ in range(40):
            time.sleep(0.005)
            g = tracker.cancel("race")
            eng.cancel(g)
            with lock:
                cancelled.add(g)
            tracker.begin()
        stop.set()
        for t in threads:
            t.join(2)
            self.assertFalse(t.is_alive(), "worker deadlocked")
        # A block that started after gen g was cancelled must not contain g.
        leaks = [(snap, heard) for snap, heard in log if heard & snap]
        self.assertEqual(leaks, [])

class PipelineInterruptTests(unittest.IsolatedAsyncioTestCase):
    async def test_interrupt_purges_unplayed_audio_but_keeps_turn_events(self):
        from providers.base import Msg
        from providers.engine_pipeline import PipelineEngine
        eng = object.__new__(PipelineEngine)
        eng._queue = asyncio.Queue()
        eng._gen = None
        eng._awaiting = {}
        eng._spoken = []
        eng._interrupted_turn = False
        eng._history = []
        for m in (Msg.audio(b"\x01\x00" * 10), Msg.said("old words"),
                  Msg.heard("wait"), Msg.audio(b"\x02\x00"), Msg.turn_end()):
            eng._queue.put_nowait(m)
        eng.interrupt(heard_seconds=0.0)
        left = []
        while not eng._queue.empty():
            left.append(eng._queue.get_nowait())
        self.assertEqual(len(left), 2)
        self.assertEqual(left[0].server_content.input_transcription.text, "wait")
        self.assertTrue(left[1].server_content.turn_complete)


class DeviceAndShutdownTests(unittest.TestCase):
    def test_speaker_open_failure_closes_stream_and_raises(self):
        made = []

        class Broken(FakeOutStream):
            def start(self):
                raise OSError("device unavailable")

        def factory(**kw):
            made.append(Broken(**kw))
            return made[-1]

        eng = PlaybackEngine(stream_factory=factory)
        with self.assertRaises(OSError):
            eng.start()
        self.assertFalse(made[0].active, "stream closed after failed start")
        self.assertFalse(eng.alive)

    def test_dead_speaker_reports_not_alive(self):
        eng, stream = make_engine()
        self.assertTrue(eng.alive)
        stream.active = False              # driver stopped the stream
        self.assertFalse(eng.alive)
        eng.close()
        eng.close()                        # idempotent

class BoundednessTests(unittest.TestCase):
    def test_memory_stays_bounded_over_many_replies(self):
        eng, stream = make_engine()
        tracker = ResponseTracker()
        for _ in range(200):
            g = tracker.begin()
            eng.enqueue(g, tone(g, 480))
            stream.pull(2)
            tracker.finish()
        self.assertLessEqual(len(eng._delivered), 16)

        # playback buffer refuses more than its cap
        big = b"\x01\x00" * (24000 * 21)
        self.assertFalse(eng.enqueue(tracker.begin(), big))


if __name__ == "__main__":
    unittest.main(verbosity=2)
