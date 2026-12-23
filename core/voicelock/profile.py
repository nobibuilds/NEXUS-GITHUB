"""The owner's voice profile: building it, scoring against it, storing it.

WHAT IS STORED
    Speaker embeddings only — one 256-number vector per ~3 s of enrollment
    speech, their average, and the calibration numbers. No audio. Embeddings
    cannot be played back, but they ARE biometric data, so:

      * the file (config/voicelock/profile.vlp) is encrypted with Windows
        DPAPI for this Windows account (core/secretstore; AES-GCM with the OS
        key elsewhere) — copying it to another account or PC opens nothing;
      * it is never logged, never sent to a provider, never exposed by
        NEXUS Remote, and excluded from git and from every release ZIP;
      * delete() removes it (and any retained recordings) completely.

SCORING
    score = 0.5 * cos(e, centroid) + 0.5 * mean(top-3 cos(e, sample_i))
    The centroid is robust; the top-3 term lets a profile with several
    conditions (quiet/loud, headset/laptop mic) match whichever is closest.

CALIBRATION
    Genuine scores: leave-one-recording-out — each enrollment recording is cut
    into 1.0 s and 1.5 s windows (the lengths the live path verifies) and
    scored against a profile built from the OTHER recordings.
    Impostor scores: the profile against ~580 voiceprints of 200 other
    speakers shipped with the model (cohort).
    Each level's threshold is then the larger of a fixed floor (measured on
    public data, see models.py) and the matching impostor percentile, so the
    lock never gets weaker than the floor even if the enrollment was noisy.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import quality

VERSION = 1
CHUNK_S = 3.0

# Threshold floors per level, from the public-data evaluation
# (tools/voicelock_eval.py, LibriSpeech, silence-trimmed windows, default
# model): at 1.0 s of speech ~1 % of impostor windows score above 0.35 and
# ~0.1 % above 0.42; at 1.5 s the owner is rejected at 0.42 only ~1 % of the
# time. On top of the floor, the matching percentile of the 200-speaker
# impostor cohort scored against THIS profile:
LEVEL_RULES = {
    #             floor  cohort quantile  extra margin  ambiguous band
    "balanced": (0.38,   0.995,           0.00,         0.00),
    "strict":   (0.42,   0.999,           0.02,         0.00),
    "maximum":  (0.46,   1.000,           0.04,         0.04),
}
# Scores below this are "clearly someone else" at any level.
REJECT_FLOOR = 0.20
CEILING = 0.62


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.asarray(a, np.float32).tobytes()).decode("ascii")


def _unb64(s: str, dim: int) -> np.ndarray:
    a = np.frombuffer(base64.b64decode(s), dtype=np.float32)
    return a.reshape(-1, dim) if a.size != dim else a


@dataclass
class VoiceProfile:
    model: str
    dim: int
    samples: np.ndarray                     # (n, dim) unit vectors
    centroid: np.ndarray                    # (dim,) unit vector
    thresholds: dict = field(default_factory=dict)   # level -> accept threshold
    ambiguous: dict = field(default_factory=dict)    # level -> width of "unsure" band
    stats: dict = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    enroll_seconds: float = 0.0
    recordings: int = 0
    improvements: int = 0
    # Mean spectral shape of the owner's enrollment speech (anti-spoofing).
    channel: dict = field(default_factory=dict)

    # ── scoring ────────────────────────────────────────────────────────────
    def score(self, e: np.ndarray) -> float:
        e = np.asarray(e, np.float32)
        c = float(e @ self.centroid)
        sims = self.samples @ e
        k = min(3, sims.size)
        top = float(np.sort(sims)[-k:].mean()) if k else c
        return 0.5 * c + 0.5 * top

    def threshold(self, level: str) -> float:
        return float(self.thresholds.get(level, LEVEL_RULES[level][0]))

    def ambiguous_band(self, level: str) -> float:
        return float(self.ambiguous.get(level, LEVEL_RULES[level][3]))

    # ── (de)serialisation ──────────────────────────────────────────────────
    def to_json(self) -> str:
        return json.dumps({
            "version": VERSION, "model": self.model, "dim": self.dim,
            "samples": _b64(self.samples), "centroid": _b64(self.centroid),
            "thresholds": self.thresholds, "ambiguous": self.ambiguous,
            "stats": self.stats, "created": self.created, "updated": self.updated,
            "enroll_seconds": self.enroll_seconds, "recordings": self.recordings,
            "improvements": self.improvements, "channel": self.channel,
        })

    @classmethod
    def from_json(cls, text: str) -> "VoiceProfile":
        d = json.loads(text)
        if int(d.get("version", 0)) != VERSION:
            raise ValueError("unsupported profile version")
        dim = int(d["dim"])
        samples = _unb64(d["samples"], dim).reshape(-1, dim)
        return cls(model=d["model"], dim=dim, samples=samples,
                   centroid=_unb64(d["centroid"], dim).reshape(dim),
                   thresholds={k: float(v) for k, v in d.get("thresholds", {}).items()},
                   ambiguous={k: float(v) for k, v in d.get("ambiguous", {}).items()},
                   stats=d.get("stats", {}), created=float(d.get("created", 0)),
                   updated=float(d.get("updated", 0)),
                   enroll_seconds=float(d.get("enroll_seconds", 0)),
                   recordings=int(d.get("recordings", 0)),
                   improvements=int(d.get("improvements", 0)),
                   channel=d.get("channel", {}))

    def public_status(self) -> dict:
        """What the UI may show. No embeddings."""
        return {"model": self.model, "created": self.created, "updated": self.updated,
                "enroll_seconds": round(self.enroll_seconds, 1),
                "recordings": self.recordings, "voiceprints": int(self.samples.shape[0]),
                "improvements": self.improvements,
                "thresholds": {k: round(v, 3) for k, v in self.thresholds.items()},
                "genuine_mean": self.stats.get("genuine_mean"),
                "genuine_p05": self.stats.get("genuine_p05"),
                "impostor_p999": self.stats.get("impostor_p999"),
                "warning": self.stats.get("warning", "")}


# ── building ────────────────────────────────────────────────────────────────

def _unit(v: np.ndarray) -> np.ndarray:
    return v / max(float(np.linalg.norm(v)), 1e-9)


def _chunks(speech: np.ndarray) -> list[np.ndarray]:
    parts = quality.windows(speech, CHUNK_S, CHUNK_S)
    tail = speech[len(parts) * int(CHUNK_S * quality.RATE):]
    if tail.size >= int(1.5 * quality.RATE):
        parts.append(tail)
    return parts


def load_cohort(model_key: str) -> np.ndarray | None:
    from . import models
    p = models.cohort_path(model_key) if model_key in models.MODELS else None
    if p is None:
        return None
    try:
        a = np.load(p, allow_pickle=False).astype(np.float32)
        return a / np.linalg.norm(a, axis=1, keepdims=True)
    except Exception:
        return None


def channel_shape(speech: np.ndarray) -> np.ndarray:
    """Average log spectrum in 16 bands (anti-spoofing reference)."""
    from .antispoof import band_profile
    return band_profile(speech)


def build(recordings: list[np.ndarray], embedder, cohort: np.ndarray | None = None,
          base: "VoiceProfile | None" = None) -> VoiceProfile:
    """Create (or, with `base`, extend) a profile from speech recordings.

    `recordings` are float32 16 kHz arrays, already quality-checked. Silence
    is trimmed here.
    """
    speech = [quality.speech_only(r) for r in recordings]
    speech = [s for s in speech if s.size >= quality.RATE]
    if len(speech) < 3 and base is None:
        raise ValueError("at least three usable recordings are needed")
    per_rec: list[np.ndarray] = []
    for s in speech:
        per_rec.append(np.stack([embedder.embed(c) for c in _chunks(s)]))
    new = np.concatenate(per_rec) if per_rec else np.zeros((0, embedder.dim), np.float32)
    samples = new if base is None else np.concatenate([base.samples, new])
    centroid = _unit(samples.mean(axis=0))
    prof = VoiceProfile(model=getattr(embedder, "model_key", "unknown"), dim=embedder.dim,
                        samples=samples.astype(np.float32), centroid=centroid.astype(np.float32))
    if base is not None:
        prof.created = base.created
        prof.enroll_seconds = base.enroll_seconds
        prof.recordings = base.recordings
        prof.improvements = base.improvements + 1
        prof.channel = dict(base.channel)
    prof.enroll_seconds += float(sum(s.size for s in speech)) / quality.RATE
    prof.recordings += len(speech)
    if speech:
        shape = channel_shape(np.concatenate(speech))
        old = np.asarray(prof.channel.get("bands", shape), np.float32)
        n_old = 0 if base is None else max(1, base.recordings)
        mix = (old * n_old + shape * len(speech)) / (n_old + len(speech))
        prof.channel = {"bands": [round(float(v), 3) for v in mix]}
    calibrate(prof, speech, per_rec, embedder, cohort)
    return prof


def calibrate(prof: VoiceProfile, speech: list[np.ndarray], per_rec: list[np.ndarray],
              embedder, cohort: np.ndarray | None) -> None:
    genuine: list[float] = []
    if len(per_rec) >= 2:
        for i, s in enumerate(speech):
            others = np.concatenate([e for j, e in enumerate(per_rec) if j != i])
            loo = VoiceProfile(model=prof.model, dim=prof.dim, samples=others,
                               centroid=_unit(others.mean(axis=0)))
            for w in (1.0, 1.5):
                for win in quality.windows(s, w, w)[:6]:
                    genuine.append(loo.score(embedder.embed(win)))
    impostor: list[float] = []
    if cohort is not None and cohort.shape[1] == prof.dim:
        impostor = [prof.score(e) for e in cohort]
    g = np.asarray(genuine, np.float64)
    im = np.asarray(impostor, np.float64)
    stats: dict = {"genuine_n": int(g.size), "impostor_n": int(im.size)}
    if g.size:
        stats.update(genuine_mean=round(float(g.mean()), 3),
                     genuine_p05=round(float(np.percentile(g, 5)), 3),
                     genuine_p10=round(float(np.percentile(g, 10)), 3))
    if im.size:
        stats.update(impostor_mean=round(float(im.mean()), 3),
                     impostor_p99=round(float(np.percentile(im, 99)), 3),
                     impostor_p999=round(float(np.percentile(im, 99.9)), 3),
                     impostor_max=round(float(im.max()), 3))
    thresholds, bands = {}, {}
    for level, (floor, q, margin, band) in LEVEL_RULES.items():
        thr = floor
        if im.size:
            thr = max(thr, float(np.quantile(im, q)) + margin)
        thresholds[level] = round(min(thr, CEILING), 3)
        bands[level] = band
    # Expected false-rejection rates for the owner at each level, from the
    # leave-one-out windows (a profile-quality indicator, not a guarantee).
    if g.size:
        stats["expected_owner_rejection"] = {
            lv: round(float((g < t).mean()), 3) for lv, t in thresholds.items()}
        if (g < thresholds["balanced"]).mean() > 0.15:
            stats["warning"] = ("Your recordings vary a lot (noise, distance or more than one "
                                "voice). NEXUS may ignore you at times — re-enroll somewhere "
                                "quieter or add recordings with Improve profile.")
    prof.thresholds = thresholds
    prof.ambiguous = bands
    prof.stats = stats
    prof.updated = time.time()


# ── secure storage ──────────────────────────────────────────────────────────

_NAME = "voicelock.profile"


def store_dir() -> Path:
    from core.paths import data
    return data("config", "voicelock")


def profile_path() -> Path:
    return store_dir() / "profile.vlp"


def _protect(text: str) -> str:
    from core import secretstore
    if not secretstore.available():
        raise RuntimeError("secure storage is not available on this system")
    out = secretstore.protect(text, _NAME)
    if not secretstore.is_protected(out):
        raise RuntimeError("secure storage did not encrypt the profile")
    return out


def _reveal(stored: str) -> str:
    from core import secretstore
    return secretstore.reveal(stored, _NAME, cache=False)


def _restrict(path: Path) -> None:
    """Owner-only file permissions where the OS supports them."""
    try:
        if os.name != "nt":
            os.chmod(path, 0o600)
    except OSError:
        pass


def save(prof: VoiceProfile) -> Path:
    d = store_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = profile_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(_protect(prof.to_json()), encoding="ascii")
    _restrict(tmp)
    os.replace(tmp, p)
    return p


def exists() -> bool:
    return profile_path().is_file()


def load() -> VoiceProfile | None:
    p = profile_path()
    if not p.is_file():
        return None
    text = _reveal(p.read_text(encoding="ascii").strip())
    if not text:
        raise RuntimeError("the voice profile cannot be opened by this Windows account")
    return VoiceProfile.from_json(text)


def delete() -> None:
    """Remove the profile and anything else Voice Lock kept about the voice."""
    d = store_dir()
    for name in ("profile.vlp", "profile.tmp"):
        p = d / name
        if p.exists():
            _shred(p)
    rec = d / "recordings"
    if rec.is_dir():
        for f in rec.glob("*"):
            _shred(f)
        shutil.rmtree(rec, ignore_errors=True)


def _shred(p: Path) -> None:
    try:
        n = p.stat().st_size
        with open(p, "r+b") as f:
            f.write(os.urandom(n))
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    try:
        p.unlink()
    except OSError:
        pass


def retain_recordings(recordings: list[np.ndarray]) -> int:
    """Keep the enrollment audio, encrypted, only when the owner asked to."""
    d = store_dir() / "recordings"
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for i, r in enumerate(recordings):
        pcm = (np.clip(r, -1, 1) * 32767).astype("<i2").tobytes()
        (d / f"rec{i:02d}.vlr").write_text(
            _protect(base64.b64encode(pcm).decode("ascii")), encoding="ascii")
        n += 1
    return n
