"""Tests for turn-based speech, provider handoff and playback."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
import time
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.voice import PlaybackEngine, ResponseTracker, VoiceState, SpeechDetector

SR = 16000
RESULTS: dict = {}          # measured figures, printed at the end


# ── synthetic signals ────────────────────────────────────────────────────────
def shaped_noise(seed: int, n: int, tilt: float, hi: float, sr: int = SR) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w = rng.standard_normal(n)
    W = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1 / sr)
    W /= np.maximum(f, 100) ** tilt
    W[f > hi] = 0
    x = np.fft.irfft(W, n)
    return (x / np.abs(x).max()).astype(np.float32)


def voiced(seed: int, n: int, f0: float = 140.0, sr: int = SR) -> np.ndarray:
    """Harmonic, formant-shaped, syllable-modulated: speech-like for a VAD."""
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    x = np.zeros(n, np.float32)
    vib = 1 + 0.02 * np.sin(2 * np.pi * 5 * t)
    for k in range(1, 30):
        fk = f0 * k
        if fk > 3800:
            break
        amp = np.exp(-((fk - 600) / 400) ** 2) + 0.6 * np.exp(-((fk - 1700) / 500) ** 2) + 0.05
        x += (amp * np.sin(2 * np.pi * fk * vib * t + rng.uniform(0, 6.28))).astype(np.float32)
    env = (0.55 + 0.45 * np.sin(2 * np.pi * 4.5 * t)) ** 2
    x *= env.astype(np.float32)
    return (x / np.abs(x).max()).astype(np.float32)


class FakeOutStream:
    def __init__(self, **kw):
        self.kw = kw
        self.callback = kw["callback"]
        self.blocksize = kw["blocksize"]
        self.latency = 0.03
        self.active = True
        self.written: list[bytes] = []

    def start(self):
        pass

    def stop(self):
        self.active = False

    def close(self):
        self.active = False

    def pull(self, blocks: int = 1) -> bytes:
        out = b""
        for _ in range(blocks):
            buf = bytearray(self.blocksize * 2)
            self.callback(buf, self.blocksize, None, None)
            self.written.append(bytes(buf))
            out += bytes(buf)
        return out


def make_engine(clock=time.monotonic):
    holder = {}

    def factory(**kw):
        holder["s"] = FakeOutStream(**kw)
        return holder["s"]

    eng = PlaybackEngine(rate=24000, blocksize=480, 
                         stream_factory=factory, clock=clock)
    eng.start()
    return eng, holder["s"]


class ResponseAndPlaybackTests(unittest.TestCase):
    def test_generations_make_interrupted_audio_stale_forever(self):
        tr = ResponseTracker()
        g1 = tr.begin()
        self.assertFalse(tr.is_stale(g1))
        self.assertEqual(tr.cancel("stop button"), g1)
        self.assertTrue(tr.is_stale(g1))
        g2 = tr.begin()
        self.assertGreater(g2, g1)
        self.assertTrue(tr.is_stale(g1))
        self.assertFalse(tr.is_stale(g2))
        tr.finish()
        self.assertGreater(tr.begin(), g2)

    def test_playback_cancel_flush_and_stale_rejection(self):
        eng, stream = make_engine()
        tone = (np.sin(np.arange(24000) / 24000 * 2 * np.pi * 440) * 8000).astype("<i2").tobytes()
        self.assertTrue(eng.enqueue(1, tone))
        stream.pull(5)                          # 100 ms played
        self.assertAlmostEqual(eng.delivered_seconds(1), 0.1, places=3)
        self.assertGreater(eng.level, 0.5)
        t0 = time.perf_counter()
        dropped = eng.cancel(1)
        block = stream.pull(1)
        RESULTS["cancel_to_silence_ms"] = round((time.perf_counter() - t0) * 1000 + 20, 1)
        self.assertAlmostEqual(dropped, 0.9, places=2)
        self.assertEqual(block, bytes(len(block)), "the very next block is silent")
        self.assertFalse(eng.enqueue(1, tone), "late audio of a cancelled response is refused")
        self.assertEqual(stream.pull(3), bytes(3 * 960))
        self.assertTrue(eng.enqueue(2, tone[:4800]))
        self.assertNotEqual(stream.pull(1), bytes(960))

    def test_newer_response_supersedes_queued_audio(self):
        eng, stream = make_engine()
        eng.enqueue(1, b"\x10\x00" * 2400)
        eng.enqueue(2, b"\x20\x00" * 480)
        self.assertFalse(eng.enqueue(1, b"\x10\x00" * 10))
        out = np.frombuffer(stream.pull(1), "<i2")
        self.assertTrue(np.all(out == 0x20))

    def test_vad_accepts_voice_rejects_noise_and_clicks(self):
        vad = SpeechDetector(SR, "medium")
        room = 0.003 * np.random.default_rng(1).standard_normal(SR * 2).astype(np.float32)
        for i in range(0, room.size, 320):
            self.assertFalse(vad.process(room[i:i + 320]))
        v = 0.2 * voiced(4, SR)
        hits = sum(vad.process(v[i:i + 320]) for i in range(0, v.size, 320))
        self.assertGreater(hits / (v.size / 320), 0.6)
        # Broadband hiss as loud as the voice is flat, not voiced.
        hiss = 0.2 * np.random.default_rng(5).standard_normal(SR).astype(np.float32)
        vad2 = SpeechDetector(SR, "medium")
        for i in range(0, room.size, 320):
            vad2.process(room[i:i + 320])
        hiss_hits = sum(vad2.process(hiss[i:i + 320]) for i in range(0, hiss.size, 320))
        self.assertLess(hiss_hits / (hiss.size / 320), 0.1)

class PipelineTruncationTests(unittest.IsolatedAsyncioTestCase):
    async def test_interrupt_truncates_history_to_heard_audio(self):
        from providers.engine_pipeline import PipelineEngine

        class LLM:
            caps = {"tools": False}

            async def chat(self, messages, tools=None):
                for word in ("First sentence here. ", "Second sentence is long. ",
                             "Third never heard."):
                    yield {"text": word}
                    await asyncio.sleep(0.01)

        second_ready = asyncio.Event()

        class TTS:
            async def speak(self, text):
                yield b"\x00\x00" * 24000      # 1 s of audio per sentence
                if text.startswith("Second"):
                    second_ready.set()
                    await asyncio.Event().wait()  # interrupted before the third sentence

        eng = PipelineEngine(LLM(), None, TTS())
        await eng.send_client_content(turns={"role": "user", "parts": [{"text": "hi"}]})
        await asyncio.wait_for(second_ready.wait(), timeout=3)
        eng.interrupt(heard_seconds=1.5)        # 1.5 s actually reached the speaker
        await asyncio.sleep(0.01)
        last = eng._history[-1]
        self.assertEqual(last["role"], "assistant")
        self.assertTrue(last["content"].startswith("First sentence here."))
        self.assertIn("Second", last["content"])
        self.assertNotIn("long", last["content"])
        self.assertNotIn("Third", last["content"])
        self.assertTrue(last["content"].endswith("—"))
        eng.discard_microphone()
        self.assertEqual(eng._mic_bytes, 0)
        await eng.close()

    async def test_interrupt_before_first_audio_keeps_no_unheard_text(self):
        from providers.engine_pipeline import PipelineEngine
        eng = PipelineEngine(Mock(caps={}), None, None)
        eng._gen = asyncio.create_task(asyncio.sleep(5))
        eng._spoken = [["Still synthesising.", 0]]
        eng.interrupt(heard_seconds=0.0)
        self.assertFalse(eng._history)
        await eng.close()

    async def test_tool_result_after_manual_stop_does_not_resume_old_answer(self):
        from providers.engine_pipeline import PipelineEngine
        eng = PipelineEngine(Mock(caps={}), None, None)
        eng._awaiting = {"c1": "web_search"}
        eng._gen = asyncio.create_task(asyncio.sleep(5))
        eng.interrupt(heard_seconds=0.0)
        eng._start_generation = Mock()
        await eng.send_tool_response(function_responses=[SimpleNamespace(
            id="c1", name="web_search", response={"result": "x"})])
        eng._start_generation.assert_not_called()
        self.assertEqual(eng._history[-1]["role"], "tool")
        await eng.close()


class LiveIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def make_live(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live.ui = Mock(muted=False)
        live._speaking_lock = threading.Lock()
        live._is_speaking = False
        live._interrupted = False
        live._engine = None
        live._visemes = Mock()
        live._turn_done_event = asyncio.Event()
        live._session_log = []
        live._asst_name = "NEXUS"
        live._play_cursor = 0.0
        live._out_level = 0.0
        live._tail_until = 0.0
        live._wake_enabled = False
        live._awake = True
        return live

    async def test_interruption_during_final_playback_preserves_next_turn(self):
        live = self.make_live()
        live.audio_in_queue = asyncio.Queue()
        live._turn_done_event.set()
        live.interrupt("test")
        self.assertFalse(live._interrupted)

    async def test_renewal_waits_for_speech_and_ignores_old_session(self):
        live = self.make_live()
        live.session = object()
        live._reconnect_event = asyncio.Event()
        live.request_reconnect = Mock()
        live.audio_in_queue = asyncio.Queue()
        live._is_speaking = True
        notice = Mock(time_left="10s")
        job = asyncio.create_task(live._renew_live(live.session, notice))
        await asyncio.sleep(0)
        live.request_reconnect.assert_not_called()
        live._is_speaking = False
        await asyncio.wait_for(job, 1)
        await live._renew_live(object(), notice)
        live.request_reconnect.assert_called_once_with(keep_context=True, reason="session renewal")

    async def test_normal_finish_drains_during_slow_avatar(self):
        import main
        live = self.make_live()
        live.audio_in_queue = asyncio.Queue()
        streams = []

        def factory(**kw):
            s = FakeOutStream(**kw)
            streams.append(s)
            return s

        real = main.PlaybackEngine

        def engine(**kw):
            return real(stream_factory=factory, **kw)

        with patch("main.PlaybackEngine", side_effect=engine), \
                patch("main.audio_devices.resolve", return_value=None), \
                patch("main.get_output_device", return_value=""):
            player = asyncio.create_task(live._play_stream())
            started, release = threading.Event(), threading.Event()

            def slow(*args):
                started.set()
                release.wait(2)
                return []

            try:
                with patch("main._pcm_visemes", side_effect=slow):
                    gen = live._responses.begin()
                    pcm = np.full(4800, 7000, dtype="<i2").tobytes()
                    live.audio_in_queue.put_nowait((gen, pcm))
                    live.audio_in_queue.put_nowait((gen, pcm))
                    live._responses.finish()
                    for _ in range(60):
                        if started.is_set() and live._playback.buffered_seconds() >= .4:
                            break
                        await asyncio.sleep(.01)
                    self.assertTrue(started.is_set())
                    self.assertEqual(streams[0].pull(20), pcm*2)
                    self.assertFalse(live._responses.discarded(gen))
                    live.interrupt("test")
                    self.assertTrue(live._responses.discarded(gen))
            finally:
                release.set()
                player.cancel()
                await asyncio.gather(player, return_exceptions=True)

    async def test_interrupt_flushes_and_stale_audio_never_plays(self):
        import main
        live = self.make_live()
        live.audio_in_queue = asyncio.Queue()
        streams = []

        def factory(**kw):
            s = FakeOutStream(**kw)
            streams.append(s)
            return s

        real = main.PlaybackEngine

        def engine(**kw):
            return real(stream_factory=factory, **kw)

        with patch("main.PlaybackEngine", side_effect=engine), \
                patch("main.audio_devices.resolve", return_value=None), \
                patch("main.get_output_device", return_value=""):
            player = asyncio.create_task(live._play_stream())
            gen = live._responses.begin()
            tone = (np.full(2400, 7000)).astype("<i2").tobytes()
            for _ in range(20):
                live.audio_in_queue.put_nowait((gen, tone))
            await asyncio.sleep(0.05)
            st = streams[0]
            st.pull(3)
            self.assertTrue(live._is_speaking)
            live.interrupt("test")
            self.assertTrue(live._responses.is_stale(gen))
            # Late audio of the interrupted response keeps arriving...
            for _ in range(5):
                live.audio_in_queue.put_nowait((gen, tone))
            await asyncio.sleep(0.05)
            self.assertEqual(st.pull(5), bytes(5 * 960), "stale audio must never resume")
            # ...and the next response plays normally.
            live._interrupted = False
            g2 = live._responses.begin()
            live.audio_in_queue.put_nowait((g2, tone))
            await asyncio.sleep(0.05)
            self.assertNotEqual(st.pull(1), bytes(960))
            player.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await player
        self.assertIsNone(live._playback)

    async def test_receive_keeps_listening_while_a_tool_runs(self):
        from main import JarvisLive
        from google.genai import types as gtypes
        live = self.make_live()
        live.audio_in_queue = asyncio.Queue()
        live._stall_deadline = None
        live._clear_stall = Mock()
        live._record_turn = AsyncMock()
        live._dashboard = None
        live._vision_close_pending = False
        live._pending_vision = None
        live._last_out_logged = ""
        live._keep_task = lambda t: t
        release = asyncio.Event()
        ran = []

        async def slow_tool(fc):
            ran.append(fc.name)
            await release.wait()
            return gtypes.FunctionResponse(id=fc.id, name=fc.name, response={"result": "ok"})
        live._execute_tool = slow_tool
        live._flush_pending_vision = AsyncMock()
        seen_words = []
        live._on_user_words = lambda text: seen_words.append(text)

        def msg(**kw):
            base = dict(data=None, server_content=None, tool_call=None,
                        session_resumption_update=None, tool_call_cancellation=None)
            base.update(kw)
            return SimpleNamespace(**base)

        def content(**kw):
            base = dict(interrupted=False, output_transcription=None, input_transcription=None,
                        turn_complete=False, interim_input_transcription=None)
            base.update(kw)
            return SimpleNamespace(**base)

        call = SimpleNamespace(id="t1", name="web_search", args={})
        script = [
            msg(tool_call=SimpleNamespace(function_calls=[call])),
            msg(server_content=content(input_transcription=SimpleNamespace(text="wait, also"))),
            msg(tool_call_cancellation=SimpleNamespace(ids=["t1"])),
        ]
        processed = asyncio.Event()

        class Session:
            def __init__(self):
                self.send_tool_response = AsyncMock()

            async def receive(self):
                for m in script:
                    yield m
                    for _ in range(5):          # let the tool task start
                        await asyncio.sleep(0)
                processed.set()
                await asyncio.sleep(10)

        live.session = Session()
        recv = asyncio.create_task(live._receive_audio())
        await asyncio.wait_for(processed.wait(), 1)
        self.assertEqual(ran, ["web_search"])
        self.assertEqual(seen_words, ["wait, also"], "transcript handled while the tool ran")
        release.set()
        await asyncio.sleep(0.05)
        live.session.send_tool_response.assert_not_awaited()   # withdrawn by provider
        recv.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await recv

    def test_live_config_activity_handling(self):
        from google.genai import types as gtypes
        live = self.make_live()
        with patch("main.get_turn_tuning", return_value={"enabled": False}):
            cfg = live._tuning_config()
        self.assertEqual(cfg["realtime_input_config"].activity_handling,
                         gtypes.ActivityHandling.NO_INTERRUPTION)
        gtypes.LiveConnectConfig(**cfg)
        live._tuned_live = False
        fallback = gtypes.LiveConnectConfig(**live._live_turn_options())
        self.assertEqual(fallback.realtime_input_config.activity_handling,
                         gtypes.ActivityHandling.NO_INTERRUPTION)

    async def test_turns_drop_feedback_and_stale_audio(self):
        live = self.make_live()
        live._loop = asyncio.get_running_loop()
        live._vl = Mock()
        live._vl.enforcing.return_value = live._vl.capture_busy.return_value = False
        live._out_latency = .01
        live.out_queue = asyncio.Queue()
        live._vstate.set(connected=True, mic_open=True)
        block = np.ones(320, dtype=np.int16)
        phases = []
        live._vstate.subscribe(lambda s: phases.append(VoiceState.label(s)))
        for _ in range(3):
            epoch = live._capture_epoch
            for i in range(2):
                live._accept_block(block, time.monotonic(), epoch)
            self.assertEqual(live.out_queue.get_nowait()["data"], block.tobytes()*2)
            live._processing()
            live.set_speaking(True)
            for i in range(5):
                live._accept_block(block, time.monotonic(), live._capture_epoch)
            self.assertFalse(live.remote_feed_audio(block.tobytes()))
            self.assertTrue(live.out_queue.empty())
            live.set_speaking(False)
            self.assertTrue(live._input_paused())
            await asyncio.sleep(.16)
            self.assertFalse(live._input_paused())
            live._accept_block(block, time.monotonic(), epoch)
            self.assertFalse(live._mic_batch)
        self.assertEqual(phases, ["PROCESSING","SPEAKING","LISTENING"]*3)

    async def test_pipeline_three_turns_while_background_work_advances(self):
        import main
        from providers.engine_pipeline import PipelineEngine

        class Model:
            caps = {"tools": False}
            async def chat(self, messages, tools=None):
                yield {"text": "Four."}

        pcm = np.full(2400, 4000, dtype="<i2").tobytes()
        class Speech:
            async def speak(self, text):
                yield pcm

        live = self.make_live()
        live._vl = Mock()
        live._vl.enforcing.return_value = live._vl.capture_busy.return_value = False
        live._dashboard = None
        live._vision_close_pending = False
        live._last_out_logged = ""
        live._record_turn = AsyncMock()
        live.out_queue, live.audio_in_queue = asyncio.Queue(), asyncio.Queue()
        live._vstate.set(connected=True, mic_open=True)
        recognizer = AsyncMock()
        recognizer.transcribe.return_value = "Two plus two?"
        engine = PipelineEngine(Model(), recognizer, Speech())
        engine.auto_turn = False
        live.session = live._engine = engine
        engine.on_recognizing = live._processing
        engine.on_no_speech = live._release_turn
        streams = []
        def factory(**kw):
            streams.append(FakeOutStream(**kw))
            return streams[-1]
        ticks = []
        listening = asyncio.Event()
        def on_state(snapshot):
            if VoiceState.label(snapshot) == "LISTENING":
                listening.set()
            else:
                listening.clear()
        live._vstate.subscribe(on_state)
        async def background():
            while True:
                ticks.append(VoiceState.label(live._vstate.snapshot()))
                await asyncio.sleep(.01)
        with patch("main.PlaybackEngine", side_effect=lambda **kw: PlaybackEngine(stream_factory=factory, **kw)),              patch("main.audio_devices.resolve", return_value=None), patch("main.get_output_device", return_value=""),              patch("main._REMOTE"):
            jobs = [asyncio.create_task(fn()) for fn in
                    (live._send_realtime, live._receive_audio, live._play_stream, background)]
            try:
                for number in range(1, 4):
                    for _ in range(12):
                        live._accept_block(np.ones(320, dtype="<i2"), time.monotonic(), live._capture_epoch)
                    live._end_input()
                    for _ in range(250):
                        if live._is_speaking and live._playback.buffered_seconds() >= .1:
                            break
                        await asyncio.sleep(.01)
                    for j in jobs:
                        if j.done():
                            j.result()
                    self.assertTrue(live._is_speaking)
                    self.assertEqual(recognizer.transcribe.await_count, number)
                    self.assertEqual(streams[0].pull(5), pcm)
                    live._accept_block(np.ones(320, dtype="<i2"), time.monotonic(), live._capture_epoch)
                    self.assertFalse(live._mic_batch)
                    await asyncio.wait_for(listening.wait(), timeout=2)
                    for job in jobs:
                        if job.done():
                            job.result()
                    self.assertFalse(live._input_paused())
                    # A periodic task may miss the instant between two commands.
                    self.assertEqual(VoiceState.label(live._vstate.snapshot()), "LISTENING")
                self.assertEqual(live._record_turn.await_count, 6)
                self.assertIn("SPEAKING", ticks)
            finally:
                for j in jobs:
                    j.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)
                await engine.close()

    async def test_failed_recognition_reopens_capture(self):
        from providers.engine_pipeline import PipelineEngine
        live = self.make_live()
        engine = object.__new__(PipelineEngine)
        engine._mic = [bytes(16000)]
        engine._stt = AsyncMock()
        engine._report = Mock()
        engine._stt.transcribe.side_effect = OSError("test outage")
        engine.on_recognizing = live._processing
        engine.on_no_speech = live._release_turn
        self.assertEqual(await engine.flush_microphone(), "")
        self.assertFalse(live._input_paused())
        engine._report.assert_called_once()

    async def test_manual_stop_while_idle_does_not_discard_next_answer(self):
        live = self.make_live()
        live.audio_in_queue = asyncio.Queue()
        live.interrupt()
        self.assertFalse(live._interrupted)

    async def test_timeout_releases_input(self):
        live = self.make_live()
        live._processing()
        live._expire_turn()
        self.assertFalse(live._input_paused())


class SettingsTests(unittest.TestCase):
    def test_settings_and_voice_strip(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication, QWidget
        from gui.voice_status import VoiceStatusStrip
        from gui.voice_settings import VoiceSettingsDialog
        from memory import config_manager as cfg
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        with patch.object(VoiceSettingsDialog, "_load_devices"), patch.object(cfg, "load_api_keys", return_value={}):
            dialog = VoiceSettingsDialog(parent)
            self.assertEqual(dialog.timeout.value(), 120)
            dialog.reject()
        strip = VoiceStatusStrip()
        strip.set_agents(2)
        for phase, extra in [("IDLE", {"mic_muted":True}), ("LISTENING", {}),
                             ("PROCESSING", {"thinking":True}), ("SPEAKING", {"speaking":True})]:
            strip.set_state(dict(connected=True, mic_open=True, **extra))
            self.assertEqual(strip.pills()[0][0], phase)
            self.assertIn("AGENTS 2", strip.describe())
        strip.close()
        parent.close()
