"""Anti-spoofing: is this live speech, or a recording / synthetic voice?

HONEST SCOPE
    No anti-spoofing is perfect, and nothing here claims to be. Voice Lock
    therefore never lets a voice alone authorise anything sensitive: shutdown,
    deleting files, payments, privileged commands and security settings still
    need the on-screen confirmation (core/confirm.py) or the local
    authentication of the Voice Lock page (auth.py), which a loudspeaker
    cannot press.

WHAT IS CHECKED (all local, all cheap)
    1. Exact replay. A short audio fingerprint of every instruction NEXUS
       accepted in the last 15 minutes is kept in memory (never on disk). If
       new speech matches one of them closely, it is a replay of something
       NEXUS already heard — e.g. a phone that recorded "Hey Nexus, open my
       email" and plays it back. Strong signal: rejected at every level.
    2. Too-perfect voiceprint. Live speech varies; two takes of a sentence by
       the same person give voiceprints that differ measurably. A voiceprint
       almost identical (cosine > 0.97) to a recently accepted one is treated
       like a replay.
    3. Channel mismatch. The average spectral shape of the owner's enrollment
       speech is stored with the profile. Speech played through a laptop or
       phone loudspeaker loses its low frequencies and gains a resonant
       shape. A large mismatch is recorded as suspicious; it rejects only at
       MAXIMUM, because a new microphone causes the same mismatch.
    4. Optional ML detector. If `models/voicelock/antispoof.onnx` exists (an
       AASIST-style model: 64600 samples at 16 kHz in, [spoof, bona fide]
       logits out) its verdict is used too. None is shipped: the public
       models we evaluated were trained on ASVspoof studio data and are not
       reliable on real room microphones. See docs/VOICE_LOCK.md.

Speaker verification itself is the main defence against impersonation and
voice cloning: in tests on public data, cloned speech (SV2TTS deep-fakes)
scored far below the real speaker (tools/voicelock_eval.py).
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import numpy as np

RATE = 16000
_BANDS = np.geomspace(80, 7600, 17)


def band_profile(x: np.ndarray) -> np.ndarray:
    """Mean log power in 16 log-spaced bands, level-normalised (dB)."""
    x = np.asarray(x, np.float32).reshape(-1)
    n = 512
    if x.size < n:
        return np.zeros(16, np.float32)
    hop = 256
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop]
    spec = np.abs(np.fft.rfft(frames * np.hanning(n), axis=1)) ** 2
    p = spec.mean(axis=0) + 1e-12
    freqs = np.fft.rfftfreq(n, 1 / RATE)
    out = np.zeros(16, np.float32)
    for i in range(16):
        m = (freqs >= _BANDS[i]) & (freqs < _BANDS[i + 1])
        out[i] = 10 * np.log10(p[m].mean()) if m.any() else -120.0
    return out - out.mean()


def channel_distance(x_bands: np.ndarray, ref_bands) -> float:
    if ref_bands is None or len(ref_bands) != 16:
        return 0.0
    d = np.asarray(x_bands, np.float32) - np.asarray(ref_bands, np.float32)
    d = d - d.mean()
    return float(np.sqrt(np.mean(d * d)))


def fingerprint(x: np.ndarray) -> np.ndarray:
    """Binary spectral fingerprint (Haitsma-Kalker style): 32 bits per 32 ms."""
    x = np.asarray(x, np.float32).reshape(-1)
    n, hop = 1024, 512
    if x.size < n * 2:
        return np.zeros((0, 32), bool)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop]
    spec = np.abs(np.fft.rfft(frames * np.hanning(n), axis=1)) ** 2
    freqs = np.fft.rfftfreq(n, 1 / RATE)
    edges = np.geomspace(300, 4000, 34)
    e = np.stack([spec[:, (freqs >= edges[i]) & (freqs < edges[i + 1])].sum(axis=1)
                  for i in range(33)], axis=1)
    e = np.log(e + 1e-10)
    d = (e[1:, :-1] - e[1:, 1:]) - (e[:-1, :-1] - e[:-1, 1:])
    return d > 0


def fp_match(a: np.ndarray, b: np.ndarray, min_overlap: int = 20) -> float:
    """Lowest bit error rate over all alignments (0 = identical, ~0.5 = unrelated)."""
    if a.shape[0] < min_overlap or b.shape[0] < min_overlap:
        return 0.5
    if a.shape[0] > b.shape[0]:
        a, b = b, a
    best = 0.5
    la = a.shape[0]
    for off in range(-la + min_overlap, b.shape[0] - min_overlap + 1):
        s0, s1 = max(0, off), min(b.shape[0], off + la)
        if s1 - s0 < min_overlap:
            continue
        seg_b = b[s0:s1]
        seg_a = a[s0 - off:s1 - off]
        best = min(best, float(np.mean(seg_a != seg_b)))
    return best


@dataclass
class SpoofCheck:
    replay: bool = False          # matches something NEXUS already accepted
    channel_db: float = 0.0       # spectral distance from enrollment
    model_spoof: float | None = None
    reasons: list[str] = field(default_factory=list)

    def reject(self, level: str) -> bool:
        if self.replay:
            return True
        if self.model_spoof is not None and self.model_spoof >= 0.9:
            return True
        if level == "maximum":
            return bool(self.reasons)
        if level == "strict" and self.model_spoof is not None and self.model_spoof >= 0.7:
            return True
        return False


CHANNEL_SUSPICIOUS_DB = 7.0
REPLAY_BER = 0.22
REPLAY_COS = 0.97
MEMORY_S = 15 * 60


class AntiSpoof:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self._recent: list[tuple[float, np.ndarray, np.ndarray]] = []
        self._model = None
        self._model_tried = False
        self.model_label = "not installed"

    # ── optional ML detector ───────────────────────────────────────────────
    def _load_model(self):
        if self._model_tried:
            return self._model
        self._model_tried = True
        try:
            from . import models
            p = models.model_dir() / "antispoof.onnx"
            if p.is_file():
                import onnxruntime as ort
                self._model = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
                self.model_label = "antispoof.onnx (user-installed)"
        except Exception as exc:
            self.model_label = f"failed to load: {exc}"
            self._model = None
        return self._model

    def _model_score(self, x: np.ndarray) -> float | None:
        m = self._load_model()
        if m is None:
            return None
        n = 64600
        y = np.zeros(n, np.float32)
        y[:min(n, x.size)] = x[:n]
        try:
            out = m.run(None, {m.get_inputs()[0].name: y[None]})[0][0]
            z = np.exp(out - out.max())
            p = z / z.sum()
            return float(p[0])          # probability of spoof
        except Exception:
            return None

    # ── checks ────────────────────────────────────────────────────────────
    def check(self, speech: np.ndarray, embedding: np.ndarray | None, channel_ref,
              raw: np.ndarray | None = None) -> SpoofCheck:
        """`speech`: silence-trimmed audio (channel check, ML model); `raw`:
        the untrimmed audio, used for the replay fingerprint so that it lines
        up with remembered utterances whatever the trimming did."""
        res = SpoofCheck()
        now = self.clock()
        fp = fingerprint(speech if raw is None else raw)
        with self._lock:
            self._recent = [r for r in self._recent if now - r[0] < MEMORY_S]
            recent = list(self._recent)
        for _, old_fp, old_emb in recent:
            if fp.shape[0] and fp_match(fp, old_fp) < REPLAY_BER:
                res.replay = True
                res.reasons.append("replay of an earlier instruction")
                break
            if embedding is not None and old_emb is not None and float(embedding @ old_emb) > REPLAY_COS:
                res.replay = True
                res.reasons.append("voiceprint identical to an earlier instruction")
                break
        if channel_ref is not None:
            res.channel_db = channel_distance(band_profile(speech), channel_ref)
            if res.channel_db > CHANNEL_SUSPICIOUS_DB:
                res.reasons.append(f"sound differs from your enrollment ({res.channel_db:.1f} dB)")
        res.model_spoof = self._model_score(speech)
        if res.model_spoof is not None and res.model_spoof >= 0.7:
            res.reasons.append(f"synthetic/replayed speech detector {res.model_spoof:.2f}")
        return res

    def remember(self, speech: np.ndarray, embedding: np.ndarray | None) -> None:
        """Called for accepted owner speech only. In RAM only."""
        fp = fingerprint(speech)
        if fp.shape[0] == 0:
            return
        with self._lock:
            self._recent.append((self.clock(), fp,
                                 None if embedding is None else np.asarray(embedding, np.float32)))
            del self._recent[:-60]

    def forget(self) -> None:
        with self._lock:
            self._recent.clear()

    def status(self) -> dict:
        self._load_model()
        return {"replay_detection": True, "channel_check": True,
                "ml_detector": self.model_label}
