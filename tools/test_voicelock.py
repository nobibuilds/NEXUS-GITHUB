"""NEXUS Voice Lock regressions.

TWO KINDS OF TEST — read the labels before quoting any number:

[SIM]   Simulated. Synthetic "speakers" are harmonic, speech-like signals that
        carry a speaker-specific marker tone, and a stand-in embedder that
        reads the marker. These check the LOGIC end to end — what reaches the
        provider, who may wake / interrupt NEXUS, fail-closed behaviour,
        storage, authentication, packaging — through the real gate, runtime,
        verifier, anti-spoofing, profile store and main.py code. They say
        NOTHING about how well real voices are told apart.

[REAL]  Real speech with the real model (WeSpeaker ResNet34-LM, ONNX). Runs
        only when public recordings are available: set NEXUS_VL_DATA to a
        folder of <speaker>/<file>.wav|flac|mp3 (e.g. Resemblyzer's
        audio_data/librispeech_test-other). These are OTHER people's voices,
        not the owner's: they measure the method, not accuracy on your voice.
        Measure your own voice with: python tools/voicelock_eval.py <folder>

Run:  python -X utf8 -m unittest tools.test_voicelock -v
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.voicelock import antispoof, auth, quality  # noqa: E402
from core.voicelock import profile as P  # noqa: E402
from core.voicelock import runtime as R  # noqa: E402
from core.voicelock.gate import GateTiming, SpeakerGate  # noqa: E402
from core.voicelock.settings import VoiceLockSettings  # noqa: E402
from core.voicelock.verifier import Verifier  # noqa: E402

SR = 16000
OWNER_TONE, OTHER_TONE, TTS_TONE = 5100.0, 6300.0, 7100.0
RESULTS: dict = {}


# ── simulated speakers ───────────────────────────────────────────────────────
def voice(seed: int, seconds: float, tone: float, f0: float = 125.0, level: float = 0.3) -> np.ndarray:
    n = int(seconds * SR)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    f0 = f0 * rng.uniform(0.85, 1.15)
    rate = rng.uniform(3.0, 6.0)
    x = np.zeros(n)
    vib = 1 + 0.03 * np.sin(2 * np.pi * rng.uniform(3, 7) * t + rng.uniform(0, 6))
    for k in range(1, 30):
        fk = f0 * k
        if fk > 3800:
            break
        amp = np.exp(-((fk - rng.uniform(500, 800)) / 350) ** 2) + 0.6 * np.exp(-((fk - 1800) / 450) ** 2) + 0.05
        x += amp * np.sin(2 * np.pi * fk * vib * t + rng.uniform(0, 6.28))
    env = (0.55 + 0.45 * np.sin(2 * np.pi * rate * t + rng.uniform(0, 6.28))) ** 2
    env *= (rng.uniform(size=n // 1600 + 1).repeat(1600)[:n] > 0.15)
    x = x * env
    x = x / max(np.abs(x).max(), 1e-9)
    x = x + 0.25 * np.sin(2 * np.pi * tone * t) * env
    return (level * x / max(np.abs(x).max(), 1e-9)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return (np.random.default_rng(7).standard_normal(int(seconds * SR)) * 1e-4).astype(np.float32)


class MarkerEmbedder:
    """Stand-in speaker model for [SIM] tests: reads the marker tones. The
    small pseudo-random part is a function of the audio itself, so identical
    audio gives an identical voiceprint (as a real model does)."""
    model_key = "sim-marker"
    dim = 9
    label = "simulated marker embedder"
    device = "CPU"
    load_ms = 0.0

    def embed(self, x):
        x = np.asarray(x, np.float32)
        spec = np.abs(np.fft.rfft(x * np.hanning(x.size))) ** 2
        f = np.fft.rfftfreq(x.size, 1 / SR)

        def band(c):
            return float(np.sqrt(spec[(f > c - 40) & (f < c + 40)].sum()))
        a = np.array([band(OWNER_TONE), band(OTHER_TONE), band(TTS_TONE)])
        a = a / max(np.linalg.norm(a), 1e-9)
        seed = int.from_bytes(hashlib.sha1(x[: SR // 2].tobytes()).digest()[:4], "little")
        noise = np.random.default_rng(seed).standard_normal(6) * 0.25
        e = np.concatenate([a, noise]).astype(np.float32)
        return e / np.linalg.norm(e)


def sim_profile(emb) -> P.VoiceProfile:
    samples = np.stack([emb.embed(voice(100 + i, 3.0, OWNER_TONE)) for i in range(12)])
    c = samples.mean(0)
    c /= np.linalg.norm(c)
    prof = P.VoiceProfile(model=emb.model_key, dim=emb.dim, samples=samples, centroid=c)
    prof.thresholds = {"balanced": 0.70, "strict": 0.74, "maximum": 0.78}
    prof.ambiguous = {"balanced": 0.0, "strict": 0.0, "maximum": 0.04}
    prof.channel = {"bands": [float(v) for v in antispoof.band_profile(voice(5, 4.0, OWNER_TONE))]}
    return prof


class _Store:
    """Temporary Voice Lock store and a fixed OS key (Linux/macOS tests)."""

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = [patch("core.voicelock.profile.store_dir", return_value=d)]
        if sys.platform != "win32":
            self.patches.append(patch("core.secretstore._key", return_value=b"k" * 32))
        for p in self.patches:
            p.start()
        return d

    def __exit__(self, *a):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()


def active_lock(level: str = "balanced") -> R.VoiceLock:
    vl = R.VoiceLock()
    vl.log = lambda m: None
    vl.embedder = MarkerEmbedder()
    vl.model_state = "ready"
    vl.profile = sim_profile(vl.embedder)
    vl.enrolled = True
    vl.settings = VoiceLockSettings(level=level)
    vl._ensure_worker()
    return vl


def frames(x: np.ndarray, block: int = 320):
    for i in range(0, x.size - block + 1, block):
        yield x[i:i + block]


def is_speech(blk: np.ndarray) -> bool:
    return float(np.sqrt(np.mean(blk * blk))) > 0.01


def wait_gate(g: SpeakerGate, timeout: float = 2.0) -> None:
    end = time.monotonic() + timeout
    while g._inflight and time.monotonic() < end:
        time.sleep(0.001)


TIMELINE: list = []          # (seconds into the input, bytes sent at that moment)


def run_gate(g: SpeakerGate, x: np.ndarray, t0: float = 1000.0):
    out, events = bytearray(), []
    TIMELINE.clear()
    t = t0
    for i, blk in enumerate(frames(x)):
        pcm = (np.clip(blk, -1, 1) * 32767).astype("<i2").tobytes()
        o, ev = g.push(pcm, is_speech(blk), t)
        wait_gate(g)
        out += o
        TIMELINE.append((i * 0.02, o))
        events += ev
        t += 0.02
    return bytes(out), events


def sent_before(seconds: float) -> bytes:
    """What had been sent to the provider by this point of the input."""
    return b"".join(o for s, o in TIMELINE if s < seconds)


def kinds(events):
    return [e.kind for e in events]


def nonzero_bytes(b: bytes) -> int:
    a = np.frombuffer(b, dtype="<i2")
    return int(np.count_nonzero(a))


# ── [SIM] gate and runtime ───────────────────────────────────────────────────
class GateTests(unittest.TestCase):
    def setUp(self):
        self.vl = active_lock()
        self.gate = self.vl.make_gate("mic")

    def test_owner_is_released_with_preroll(self):
        """[SIM] I activate NEXUS with my voice: everything I said, including
        the first syllable (pre-roll), reaches the provider after verification."""
        x = np.concatenate([silence(0.6), voice(1, 2.5, OWNER_TONE), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertIn("verified", kinds(ev))
        # Silence flows while nothing is said; on verification the held audio
        # and its pre-roll are released (the pre-roll overlaps the silence
        # already sent for the same 400 ms).
        expected = (x.size // 320) * 640
        self.assertGreaterEqual(len(out), expected)
        self.assertLessEqual(len(out), expected + int(0.4 * SR) * 2 + 640)
        speech = np.frombuffer(out, dtype="<i2").astype(np.float32) / 32768
        sent_speech = float(np.sum(speech ** 2))
        self.assertGreater(sent_speech, 0.9 * float(np.sum(voice(1, 2.5, OWNER_TONE) ** 2)))

    def test_other_voice_never_leaves_the_computer(self):
        """[SIM] Another person speaks: only silence is sent."""
        x = np.concatenate([silence(0.5), voice(2, 3.0, OTHER_TONE), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertIn("rejected", kinds(ev))
        self.assertNotIn("verified", kinds(ev))
        self.assertEqual(nonzero_bytes(out), 0)

    def test_two_voices_at_once_rejected(self):
        """[SIM] Two people speak simultaneously: ambiguous, rejected."""
        x = np.concatenate([silence(0.5), voice(3, 3.0, OWNER_TONE) + voice(4, 3.0, OTHER_TONE),
                            silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertNotIn("verified", kinds(ev))
        self.assertEqual(nonzero_bytes(out), 0)

    def test_tv_then_owner(self):
        """[SIM] Background TV is ignored; I am heard when I speak after it."""
        tv = voice(5, 4.0, OTHER_TONE, level=0.2)
        x = np.concatenate([silence(0.3), tv, silence(1.0), voice(6, 2.0, OWNER_TONE), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        k = kinds(ev)
        self.assertIn("rejected", k)
        self.assertIn("verified", k)
        self.assertLess(k.index("rejected"), k.index("verified"))
        tv_part = np.frombuffer(sent_before(0.3 + 4.0 + 0.7), dtype="<i2")
        self.assertEqual(int(np.count_nonzero(tv_part)), 0, "no TV audio may be sent")

    def test_owner_through_continuous_tv_speech(self):
        """[SIM] TV that never pauses does not lock me out: the rolling
        re-check accepts me once my voice dominates."""
        tv = voice(7, 9.0, OTHER_TONE, level=0.3)
        mine = np.concatenate([np.zeros(int(4.5 * SR), np.float32), voice(8, 4.5, OWNER_TONE, level=0.3)])
        tv[int(4.5 * SR):] *= 0.0
        x = np.concatenate([silence(0.3), tv + mine, silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertIn("verified", kinds(ev))

    def test_takeover_after_owner_closes_gate(self):
        """[SIM] Someone continues where I stopped, without a pause: the gate
        closes once the re-check hears them."""
        x = np.concatenate([silence(0.3), voice(9, 2.5, OWNER_TONE), voice(10, 4.0, OTHER_TONE),
                            silence(1.0)])
        out, ev = run_gate(self.gate, x)
        k = kinds(ev)
        self.assertIn("verified", k)
        self.assertIn("takeover", k)
        start = 0.3 + 2.5
        cut = min(t for t, o in TIMELINE if t >= start and nonzero_bytes(o) == 0
                  and all(nonzero_bytes(o2) == 0 for t2, o2 in TIMELINE if t2 >= t))
        RESULTS["sim_takeover_cut_after_s"] = round(cut - start, 2)
        self.assertLessEqual(cut - start, 3.5, "the other voice is cut off within one re-check")

    def test_short_blip_is_not_an_instruction(self):
        """[SIM] A 0.2 s noise is discarded without verification."""
        x = np.concatenate([silence(0.5), voice(11, 0.2, OWNER_TONE), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertNotIn("verified", kinds(ev))

    def test_model_unavailable_fails_closed(self):
        """[SIM] The verification model is unavailable: nothing is accepted."""
        self.vl.model_state = "failed"
        self.vl.model_error = "simulated failure"
        self.assertEqual(self.vl.mode(), "error")
        self.assertTrue(self.vl.enforcing())
        x = np.concatenate([silence(0.3), voice(12, 2.5, OWNER_TONE), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertIn("blocked", kinds(ev))
        self.assertEqual(nonzero_bytes(out), 0)
        v = self.vl.verify_wake(voice(13, 1.5, OWNER_TONE))
        self.assertFalse(v is not None and v.accepted)

    def test_replay_of_accepted_command_rejected(self):
        """[SIM] A recording of an instruction NEXUS already accepted is
        played back: rejected as a replay."""
        cmd = voice(14, 2.5, OWNER_TONE)
        out1, ev1 = run_gate(self.gate, np.concatenate([silence(0.3), cmd, silence(1.0)]))
        self.assertIn("verified", kinds(ev1))
        out2, ev2 = run_gate(self.gate, np.concatenate([silence(0.3), cmd, silence(1.0)]), t0=2000.0)
        self.assertNotIn("verified", kinds(ev2))
        self.assertTrue(any(e.verdict is not None and "recording" in e.verdict.reason for e in ev2))

    def test_replay_of_part_of_a_command_rejected(self):
        """[SIM] Replaying only the second half of an accepted command (cut
        from a recording) is also caught: the whole utterance is fingerprinted."""
        cmd = voice(22, 4.0, OWNER_TONE)
        _, ev1 = run_gate(self.gate, np.concatenate([silence(0.3), cmd, silence(1.0)]))
        self.assertIn("verified", kinds(ev1))
        out2, ev2 = run_gate(self.gate, np.concatenate([silence(0.3), cmd[int(1.8 * SR):], silence(1.0)]),
                             t0=3000.0)
        self.assertNotIn("verified", kinds(ev2))
        self.assertEqual(nonzero_bytes(out2), 0)

    def test_wake_word_needs_owner_voice(self):
        """[SIM] "Hey Nexus" by someone else does not wake; by me it does."""
        self.assertFalse(self.vl.verify_wake(np.concatenate([silence(0.5), voice(15, 1.2, OTHER_TONE)])).accepted)
        self.assertTrue(self.vl.verify_wake(np.concatenate([silence(0.5), voice(16, 1.2, OWNER_TONE)])).accepted)

    def test_own_tts_voice_rejected(self):
        """[SIM] NEXUS's own synthesized voice presented as test input
        is not the owner and must be rejected."""
        x = np.concatenate([silence(0.3), voice(17, 3.0, TTS_TONE, f0=180), silence(1.0)])
        out, ev = run_gate(self.gate, x)
        self.assertNotIn("verified", kinds(ev))
        self.assertEqual(nonzero_bytes(out), 0)

    def test_maximum_rejects_uncertain(self):
        """[SIM] A borderline match (my voice with another voice underneath):
        BALANCED accepts it, MAXIMUM rejects it."""
        x = voice(18, 2.0, OWNER_TONE) + voice(19, 2.0, OTHER_TONE, level=0.2)
        ver = Verifier(self.vl.profile, self.vl.embedder)
        v_bal = ver.verify(x, level="balanced", anti_spoof=False, background_rejection=False)
        v_max = ver.verify(x, level="maximum", anti_spoof=False, background_rejection=False)
        RESULTS["sim_borderline_score"] = round(v_bal.score, 3)
        self.assertTrue(v_bal.accepted)
        self.assertFalse(v_max.accepted)

    def test_phone_gate_finish(self):
        """[SIM] Phone push-to-talk released mid-hold: decided at once."""
        g = self.vl.make_gate("phone")
        g.silence_when_idle = False
        x = voice(20, 0.7, OWNER_TONE)
        for blk in frames(x):
            g.push((blk * 32767).astype("<i2").tobytes(), True)
        out, ev = g.finish(2.0)
        self.assertIn("verified", kinds(ev))
        self.assertGreater(len(out), 0)

    def test_decision_latency_recorded(self):
        x = np.concatenate([silence(0.3), voice(21, 2.0, OWNER_TONE), silence(1.0)])
        run_gate(self.gate, x)
        self.assertGreater(self.vl.metrics.summary()["verify_ms"]["n"], 0)


# ── [SIM] main.py integration ────────────────────────────────────────────────
class MainIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def make_live(self, speaking=False):
        from core.voice import VoiceState
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live.ui = Mock(muted=False)
        live._speaking_lock = threading.Lock()
        live._is_speaking = speaking
        live._engine = None
        live._wake_enabled = False
        live._awake = True
        live._vstate = VoiceState()
        live._playback = Mock()
        live._playback.is_active = lambda tail=0.0: live._is_speaking
        live.out_queue = asyncio.Queue(maxsize=500)
        live.interrupt = Mock()
        live._vl = active_lock()
        live._out_latency = 0.2
        live._last_user_speech = 0.0
        return live

    def feed(self, live, x):
        from types import SimpleNamespace
        t = time.monotonic()
        for i, blk in enumerate(frames(x)):
            pcm = (np.clip(blk, -1, 1) * 32767).astype("<i2").tobytes()
            r = SimpleNamespace(clean=pcm, level=.1, speech=is_speech(blk), t_capture=t+i*.02)
            live._on_mic_result(r)
            if live._vl_gate is not None:
                wait_gate(live._vl_gate)

    def sent_audio(self, live) -> np.ndarray:
        parts = []
        while not live.out_queue.empty():
            m = live.out_queue.get_nowait()
            if "data" in m:
                parts.append(np.frombuffer(m["data"], dtype="<i2"))
        return np.concatenate(parts) if parts else np.zeros(0, np.int16)

    async def test_other_person_cannot_open_an_app(self):
        """[SIM] "Open Chrome" by someone else: the provider receives silence
        only, so no tool can run and nothing is answered."""
        live = self.make_live()
        self.feed(live, np.concatenate([silence(0.3), voice(30, 2.5, OTHER_TONE), silence(1.0)]))
        sent = self.sent_audio(live)
        self.assertGreater(sent.size, 0, "timing/silence still flows")
        self.assertEqual(int(np.count_nonzero(sent)), 0)
        live.interrupt.assert_not_called()

    async def test_owner_command_reaches_provider(self):
        live = self.make_live()
        self.feed(live, np.concatenate([silence(0.3), voice(31, 2.5, OWNER_TONE), silence(1.0)]))
        self.assertGreater(int(np.count_nonzero(self.sent_audio(live))), SR)

    async def test_capture_closed_for_all_speakers_during_playback(self):
        for tone in (OTHER_TONE, OWNER_TONE):
            live = self.make_live(speaking=True)
            self.feed(live, voice(32, 2.5, tone))
            self.assertIsNone(live._vl_gate)
            self.assertTrue(live.out_queue.empty())
            live.interrupt.assert_not_called()
    async def test_wake_word_from_other_voice_ignored(self):
        live = self.make_live()
        live._wake_enabled, live._awake = True, False
        live.wake = Mock()
        x = (np.concatenate([silence(0.5), voice(34, 1.2, OTHER_TONE)]) * 32767).astype(np.int16)
        live._wake_ring.extend(x[i:i + 320] for i in range(0, x.size - 319, 320))
        live._on_wake_detected()
        live.wake.assert_not_called()
        live._wake_ring.clear()
        x = (np.concatenate([silence(0.5), voice(35, 1.2, OWNER_TONE)]) * 32767).astype(np.int16)
        live._wake_ring.extend(x[i:i + 320] for i in range(0, x.size - 319, 320))
        with patch("main.inputlock.held", return_value=False):
            live._on_wake_detected()
        live.wake.assert_called()

    async def test_remote_voice_is_verified(self):
        """[SIM] NEXUS Remote: a paired phone is not enough; the voice must be
        the owner's. Other voices are reported to the phone, not sent."""
        import main
        live = self.make_live()
        live.wake = Mock()
        with patch.object(main._REMOTE, "on_system") as on_system:
            for blk in frames(np.concatenate([voice(36, 2.5, OTHER_TONE), silence(1.0)]), 640):
                live._phone_audio_locked((blk * 32767).astype("<i2").tobytes())
                wait_gate(live._vl_phone_gate)
            self.assertEqual(int(np.count_nonzero(self.sent_audio(live))), 0)
            on_system.assert_called()
            for blk in frames(np.concatenate([voice(37, 2.5, OWNER_TONE), silence(1.0)]), 640):
                live._phone_audio_locked((blk * 32767).astype("<i2").tobytes())
                wait_gate(live._vl_phone_gate)
            self.assertGreater(int(np.count_nonzero(self.sent_audio(live))), SR)

    async def test_enrollment_recording_is_not_answered(self):
        live = self.make_live()
        live._vl.set_capture_busy("enrollment")
        self.feed(live, np.concatenate([silence(0.3), voice(38, 2.5, OWNER_TONE), silence(0.5)]))
        self.assertEqual(self.sent_audio(live).size, 0)
        live._vl.set_capture_busy("")

    async def test_unenrolled_behaves_as_before(self):
        """Before enrollment the old path is used unchanged."""
        live = self.make_live()
        live._vl = R.VoiceLock()
        self.assertEqual(live._vl.mode(), "unenrolled")
        self.assertFalse(live._vl.enforcing())


# ── [SIM] storage, policy, authentication ────────────────────────────────────
class StorageAndAuthTests(unittest.TestCase):
    def test_restart_restores_profile_and_policy(self):
        """[SIM] NEXUS restarts: the encrypted profile and settings come back."""
        with _Store() as d:
            vl = active_lock("strict")
            vl._save_policy()
            P.save(vl.profile)
            raw = (d / "profile.vlp").read_text()
            self.assertNotIn("samples", raw, "profile must be encrypted on disk")
            vl2 = R.VoiceLock()
            vl2.log = lambda m: None
            vl2._load_policy()
            vl2._load_profile()
            self.assertTrue(vl2.enrolled)
            self.assertEqual(vl2.settings.level, "strict")
            np.testing.assert_allclose(vl2.profile.centroid, vl.profile.centroid, atol=1e-6)
            vl2.embedder, vl2.model_state = MarkerEmbedder(), "ready"
            self.assertEqual(vl2.mode(), "active")

    def test_tampered_policy_fails_closed(self):
        with _Store() as d:
            (d / "policy.vlp").write_text("aead1:garbage")
            vl = R.VoiceLock()
            vl.log = lambda m: None
            vl._load_policy()
            vl._load_profile()
            self.assertTrue(vl.settings.owner_only)
            self.assertTrue(vl.enforcing(), "unreadable policy must not open the lock")

    def test_deleted_profile_fails_closed(self):
        with _Store() as d:
            vl = active_lock()
            vl._save_policy()
            vl2 = R.VoiceLock()
            vl2.log = lambda m: None
            vl2._load_policy()
            vl2._load_profile()
            self.assertEqual(vl2.mode(), "error")

    def test_weakening_needs_authentication(self):
        """[SIM] Nobody can switch Voice Lock off, lower it or replace the
        voice without Windows Hello / the recovery PIN."""
        with _Store():
            vl = active_lock("strict")
            for values in ({"owner_only": False}, {"level": "balanced"}, {"anti_spoof": False},
                           {"background_rejection": False}):
                with self.assertRaises(PermissionError):
                    vl.update_settings(values)
            vl.update_settings({"level": "maximum"})          # stronger: allowed
            with self.assertRaises(PermissionError):
                vl.save_profile(vl.profile)
            with self.assertRaises(PermissionError):
                vl.delete_profile(None)
            with self.assertRaises(PermissionError):
                vl.pause(30, None)
            ok, _ = auth.set_pin("472913")
            self.assertTrue(ok)
            self.assertFalse(auth.check_pin("000000")[0])
            self.assertTrue(auth.check_pin("472913")[0])
            t = auth.issue()
            vl.update_settings({"owner_only": False}, ticket=t)
            self.assertEqual(vl.mode(), "off")
            ok, msg = auth.set_pin("999111")
            self.assertFalse(ok, "changing the PIN needs authentication")
            auth.forget_all()
            self.assertFalse(auth.valid(t))

    def test_pin_lockout(self):
        with _Store():
            auth._tries.update(n=0, until=0.0)
            auth.set_pin("583920")
            for _ in range(5):
                auth.check_pin("111111")
            self.assertGreater(auth.wait_seconds(), 0)
            self.assertFalse(auth.check_pin("583920")[0], "locked out even with the right PIN")
            auth._tries.update(n=0, until=0.0)

    def test_status_never_exposes_voiceprints(self):
        vl = active_lock()
        text = repr(vl.status())
        self.assertNotIn("samples", text)
        self.assertNotIn("centroid", text)
        self.assertNotIn("embedding", text)

    def test_delete_removes_everything(self):
        with _Store() as d:
            vl = active_lock()
            P.save(vl.profile)
            P.retain_recordings([voice(1, 1.0, OWNER_TONE)])
            P.delete()
            self.assertFalse((d / "profile.vlp").exists())
            self.assertFalse((d / "recordings").exists())

    def test_file_tools_refuse_profile(self):
        from remote.files import is_sensitive
        self.assertTrue(is_sensitive(Path("C:/x/config/voicelock/profile.vlp")))


class PackagingTests(unittest.TestCase):
    def test_release_zip_excludes_voice_profile(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("config/voicelock/", text)
        script = root / "tools" / "make_release_zip.py"
        self.assertTrue(script.is_file())
        sys.path.insert(0, str(root / "tools"))
        import make_release_zip as mk
        for bad in ("config/voicelock/profile.vlp", "config/voicelock/recordings/rec00.vlr",
                    "config/api_keys.json", "x/profile.vlp"):
            self.assertFalse(mk.include(bad), bad)
        self.assertTrue(mk.include("core/voicelock/gate.py"))
        self.assertTrue(mk.include("models/voicelock/wespeaker_en_voxceleb_resnet34_LM.onnx"))


class FeatureTests(unittest.TestCase):
    def test_quality_rejects_noise_and_silence(self):
        q = quality.analyse(silence(4.0))
        self.assertFalse(q.ok)
        noisy = voice(40, 4.0, OWNER_TONE, level=0.05) + np.random.default_rng(1).standard_normal(
            4 * SR).astype(np.float32) * 0.05
        self.assertFalse(quality.analyse(noisy).ok)
        self.assertTrue(quality.analyse(np.concatenate([silence(0.5), voice(41, 4.0, OWNER_TONE),
                                                        silence(0.5)])).ok)

    def test_settings_weaker_than(self):
        a = VoiceLockSettings(level="strict")
        self.assertTrue(VoiceLockSettings(level="balanced").weaker_than(a))
        self.assertFalse(VoiceLockSettings(level="maximum").weaker_than(a))


class GuiSmokeTests(unittest.TestCase):
    """The Voice Lock page and wizard build and react, offscreen, with no
    microphone (recording itself is covered on real hardware)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_page_and_wizard(self):
        from PyQt6.QtWidgets import QWidget
        from gui import voicelock_page as page
        with _Store():
            vl = active_lock()
            with patch("core.voicelock.runtime.get", return_value=vl), \
                    patch.object(page.vl_runtime, "get", return_value=vl):
                host = QWidget()
                d = page.VoiceLockDialog(host)
                self.assertIn("ACTIVE", d.banner.text())
                self.assertTrue(d.level_buttons["balanced"].isChecked())
                # Lowering protection without authentication is refused and the
                # switch springs back.
                with patch.object(page, "authenticate", return_value=None):
                    d.owner_only.setChecked(False)
                self.assertTrue(vl.settings.owner_only)
                self.assertTrue(d.owner_only.isChecked())
                d._on_event({"type": "verdict", "verdict": {"score": 0.8, "threshold": 0.7,
                             "accepted": True, "kind": "initial", "speech_s": 1.4, "reason": "ok"}})
                self.assertIn("owner", d.live.format())
                d._refresh_diag()
                self.assertIn("Live decisions", d.diag.toPlainText())
                self.assertNotIn("centroid", d.diag.toPlainText())
                d.done(0)
                w = page.EnrollmentWizard(host, "enroll")
                w._start_recording_page = lambda: (w.stack.setCurrentIndex(2), w._goto(0))
                w._after_intro()
                self.assertEqual(w.stack.currentIndex(), 1, "first enrollment asks for a recovery PIN")
                w.pin1.setText("abc12345")
                w.pin2.setText("abc12345")
                w._save_pin()
                self.assertEqual(w.stack.currentIndex(), 2)
                self.assertFalse(w.build.isEnabled())
                for i in range(page.MIN_RECORDINGS):
                    w._on_checked(i, np.concatenate([silence(0.3), voice(200 + i, 7.0, OWNER_TONE)]),
                                  "Good", True)
                self.assertTrue(w.build.isEnabled())
                w._on_built(vl.profile, "")
                self.assertIn("saved", w.result.text())
                w.reject()


# ── [REAL] public recordings with the real model ─────────────────────────────
DATA = os.environ.get("NEXUS_VL_DATA", "")


def _load_audio(path: Path) -> np.ndarray:
    import av
    with av.open(str(path)) as c:
        r = av.AudioResampler(format="flt", layout="mono", rate=SR)
        out = []
        for fr in c.decode(audio=0):
            for y in r.resample(fr):
                out.append(y.to_ndarray().reshape(-1))
    return np.concatenate(out).astype(np.float32)


@unittest.skipUnless(DATA and Path(DATA).is_dir(), "set NEXUS_VL_DATA to run [REAL] tests")
class RealSpeechTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from core.voicelock.embedder import OnnxEmbedder
        cls.emb = OnnxEmbedder()
        spk = {}
        for d in sorted(Path(DATA).iterdir()):
            if d.is_dir():
                files = sorted(f for f in d.iterdir() if f.suffix.lower() in (".wav", ".flac", ".mp3"))
                if len(files) >= 8:
                    spk[d.name] = [_load_audio(f) for f in files[:10]]
        cls.spk = spk
        if len(spk) < 3:
            raise unittest.SkipTest("need at least 3 speakers with 8+ files")

    def _lock(self, owner: str) -> R.VoiceLock:
        vl = R.VoiceLock()
        vl.log = lambda m: None
        vl.embedder, vl.model_state = self.emb, "ready"
        cohort = P.load_cohort(self.emb.model_key)
        vl.profile = P.build(self.spk[owner][:6], self.emb, cohort)
        vl.enrolled = True
        vl._ensure_worker()
        return vl

    def test_real_owner_accepted_others_rejected_through_gate(self):
        """[REAL] Stream other people's real recordings through the real
        gate + model: owner utterances released, impostors not."""
        names = list(self.spk)
        acc = rej = imp_acc = imp_n = 0
        lat = []
        for owner in names[:4]:
            vl = self._lock(owner)
            for x in self.spk[owner][6:10]:
                g = vl.make_gate("mic")
                _, ev = run_gate(g, np.concatenate([silence(0.3), x[: 5 * SR], silence(1.0)]))
                ok = "verified" in kinds(ev)
                acc += ok
                rej += not ok
                for e in ev:
                    if e.kind in ("verified", "rejected") and e.verdict is not None:
                        lat.append(e.verdict.ms)
            for other in names:
                if other == owner:
                    continue
                for x in self.spk[other][6:8]:
                    g = vl.make_gate("mic")
                    _, ev = run_gate(g, np.concatenate([silence(0.3), x[: 5 * SR], silence(1.0)]))
                    imp_n += 1
                    imp_acc += "verified" in kinds(ev)
        RESULTS["real_gate_owner_accept"] = f"{acc}/{acc + rej}"
        RESULTS["real_gate_impostor_accept"] = f"{imp_acc}/{imp_n}"
        RESULTS["real_verify_ms_median"] = round(float(np.median(lat)), 1) if lat else None
        self.assertGreaterEqual(acc / max(1, acc + rej), 0.8)
        self.assertLessEqual(imp_acc / max(1, imp_n), 0.05)


def tearDownModule():
    if RESULTS:
        print("\nVoice Lock measured figures:")
        for k, v in sorted(RESULTS.items()):
            print(f"  {k:<34} {v}")


if __name__ == "__main__":
    unittest.main()
