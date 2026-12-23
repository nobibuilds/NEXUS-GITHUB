"""Audio checks shared by enrollment, testing and live verification.

    speech_mask(x)        per-10 ms frame: is this speech-like energy?
    speech_only(x)        the voiced parts, joined (silence removed)
    analyse(x)            quality report for an enrollment / test recording
    consistency(x, emb)   does one recording contain one voice or several?

The energy detector here is deliberately simple and dependency-free. The live
path uses core/voice/vad.py. This helper trims silence before computing a voiceprint so a
second of room noise does not dilute the owner's voice.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

RATE = 16000
HOP = 160          # 10 ms


def _frame_db(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    n = x.size // HOP
    if n == 0:
        return np.zeros(0, np.float32)
    f = x[: n * HOP].reshape(n, HOP)
    p = np.mean(f * f, axis=1) + 1e-12
    return (10 * np.log10(p)).astype(np.float32)


def speech_mask(x: np.ndarray, margin_db: float = 10.0, floor_dbfs: float = -55.0) -> np.ndarray:
    db = _frame_db(x)
    if db.size == 0:
        return np.zeros(0, bool)
    noise = float(np.percentile(db, 10))
    thr = max(noise + margin_db, floor_dbfs)
    m = db > thr
    # Close gaps shorter than 120 ms and remove blips shorter than 60 ms.
    m = _close(m, 12)
    m = _open(m, 6)
    return m


def _close(m: np.ndarray, n: int) -> np.ndarray:
    out = m.copy()
    i = 0
    while i < m.size:
        if not m[i]:
            j = i
            while j < m.size and not m[j]:
                j += 1
            if 0 < i and j < m.size and (j - i) <= n:
                out[i:j] = True
            i = j
        else:
            i += 1
    return out


def _open(m: np.ndarray, n: int) -> np.ndarray:
    out = m.copy()
    i = 0
    while i < m.size:
        if m[i]:
            j = i
            while j < m.size and m[j]:
                j += 1
            if (j - i) < n:
                out[i:j] = False
            i = j
        else:
            i += 1
    return out


def speech_only(x: np.ndarray, pad_frames: int = 8) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    m = speech_mask(x)
    if m.size == 0 or not m.any():
        return np.zeros(0, np.float32)
    # Widen each region a little so word edges are not clipped.
    idx = np.flatnonzero(m)
    keep = np.zeros_like(m)
    for k in range(-pad_frames, pad_frames + 1):
        j = np.clip(idx + k, 0, m.size - 1)
        keep[j] = True
    samp = np.repeat(keep, HOP)
    return x[: samp.size][samp]


@dataclass
class Quality:
    duration_s: float = 0.0
    speech_s: float = 0.0
    level_dbfs: float = -100.0
    noise_dbfs: float = -100.0
    snr_db: float = 0.0
    clipped: float = 0.0
    voices: str = "unknown"          # "one", "several", "unknown"
    consistency: float | None = None
    ok: bool = False
    problems: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if self.ok:
            return (f"Good: {self.speech_s:.1f} s of speech, signal-to-noise "
                    f"{self.snr_db:.0f} dB.")
        return " ".join(self.problems)


def analyse(x: np.ndarray, min_speech_s: float = 2.5, min_snr_db: float = 12.0) -> Quality:
    x = np.asarray(x, dtype=np.float32).reshape(-1)
    q = Quality(duration_s=x.size / RATE)
    if x.size < RATE // 2:
        q.problems.append("The recording is too short.")
        return q
    db = _frame_db(x)
    m = speech_mask(x)
    q.speech_s = float(m.sum()) * HOP / RATE
    q.clipped = float(np.mean(np.abs(x) >= 0.985))
    if m.any():
        q.level_dbfs = float(10 * np.log10(np.mean(10 ** (db[m] / 10))))
    quiet = db[~m] if (~m).any() else db
    q.noise_dbfs = float(np.percentile(quiet, 50)) if quiet.size else -100.0
    q.snr_db = q.level_dbfs - q.noise_dbfs
    if q.speech_s < min_speech_s:
        q.problems.append(f"Only {q.speech_s:.1f} s of speech was heard — please say the "
                          "whole sentence.")
    if q.level_dbfs < -45:
        q.problems.append("Your voice is very quiet — move closer to the microphone.")
    if q.clipped > 0.002:
        q.problems.append("The recording is distorted (too loud) — move back a little.")
    if q.snr_db < min_snr_db:
        q.problems.append(f"Too much background noise ({q.snr_db:.0f} dB signal-to-noise) — "
                          "find a quieter spot or turn off music/TV.")
    q.ok = not q.problems
    return q


def windows(x: np.ndarray, seconds: float, hop: float | None = None) -> list[np.ndarray]:
    n = int(seconds * RATE)
    h = int((hop or seconds) * RATE)
    if x.size < n:
        return [x] if x.size >= RATE // 2 else []
    return [x[i:i + n] for i in range(0, x.size - n + 1, h)]


def consistency(speech: np.ndarray, embed, window_s: float = 1.5) -> tuple[float | None, list]:
    """Lowest similarity between any two 1.5 s pieces of one recording.

    One speaker: pieces resemble each other (measured on public recordings
    with the default model: lowest pair 0.26-0.56). Two people taking turns:
    some pair does not (-0.09-0.23). Returns (lowest pair or None when the
    recording is too short for three pieces, embeddings).
    """
    parts = windows(speech, window_s)
    if len(parts) < 3:
        return None, []
    embs = np.stack([embed(p) for p in parts])
    sims = embs @ embs.T
    np.fill_diagonal(sims, 1.0)
    return float(sims.min()), list(embs)


# Below this, a recording is treated as containing more than one voice.
SINGLE_SPEAKER_MIN = 0.22
