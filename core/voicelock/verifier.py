"""One verification decision: does this audio come from the enrolled owner?

    Verifier(profile, embedder, antispoof).verify(audio, kind, level, ...)
        -> Verdict(accepted | rejected | needs more audio)

Decision rule for a level with accept threshold T and ambiguous band B:

    score >= T + B                          accept (if anti-spoofing agrees)
    score <  max(REJECT_FLOOR, T - 0.12)    reject: clearly another voice
    otherwise                               uncertain: wait for more speech if
                                            the caller can; at the end,
                                            BALANCED/STRICT accept when
                                            score >= T, MAXIMUM rejects

Very short speech (< 0.8 s) carries less identity information, so its
threshold is raised by SHORT_PENALTY. When background speaker rejection is on
and at least 2 s of speech is available, the first and second halves are also
scored separately: if one half is the owner and the other clearly is not,
two people are talking and the instruction is rejected as ambiguous rather
than guessed at.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from . import quality
from .profile import REJECT_FLOOR, VoiceProfile

RATE = 16000
MIN_SPEECH_S = 0.45
SHORT_S = 0.8
SHORT_PENALTY = 0.04
MAX_EMBED_S = 4.0
CLEAR_MARGIN = 0.12


@dataclass
class Verdict:
    accepted: bool
    decided: bool               # False: uncertain, more audio wanted
    score: float = 0.0
    threshold: float = 0.0
    reason: str = ""
    kind: str = "initial"
    speech_s: float = 0.0
    ms: float = 0.0             # wall time spent verifying
    spoof: object = None
    halves: tuple | None = None
    embedding: np.ndarray | None = None

    def public(self) -> dict:
        """For the UI and logs: never the embedding."""
        return {"accepted": self.accepted, "decided": self.decided,
                "score": round(float(self.score), 3), "threshold": round(float(self.threshold), 3),
                "reason": self.reason, "kind": self.kind,
                "speech_s": round(self.speech_s, 2), "ms": round(self.ms, 1)}


class Verifier:
    def __init__(self, profile: VoiceProfile, embedder, antispoof=None) -> None:
        self.profile = profile
        self.embedder = embedder
        self.antispoof = antispoof

    def verify(self, audio: np.ndarray, kind: str = "initial", level: str = "balanced",
               can_wait: bool = False, anti_spoof: bool = True,
               background_rejection: bool = True, margin: float = 0.0) -> Verdict:
        t0 = time.perf_counter()
        x = np.asarray(audio, np.float32).reshape(-1)
        speech = quality.speech_only(x)
        if speech.size < int(MIN_SPEECH_S * RATE):
            # The VAD that opened the segment heard speech the trimmer does
            # not (very quiet voice): fall back to the whole buffer.
            speech = x if x.size >= int(MIN_SPEECH_S * RATE) else speech
        speech_s = speech.size / RATE
        prof = self.profile
        thr = prof.threshold(level) + margin
        band = prof.ambiguous_band(level)
        if speech_s < MIN_SPEECH_S:
            return Verdict(False, not can_wait, 0.0, thr, "too little speech", kind,
                           speech_s, (time.perf_counter() - t0) * 1000)
        if speech_s < SHORT_S:
            thr += SHORT_PENALTY
        tail = speech[-int(MAX_EMBED_S * RATE):]
        e = self.embedder.embed(tail)
        score = prof.score(e)
        v = Verdict(False, True, score, thr, "", kind, speech_s, 0.0, embedding=e)

        # Two voices in one instruction?
        if background_rejection and speech_s >= 2.0:
            half = tail.size // 2
            s1 = prof.score(self.embedder.embed(tail[:half]))
            s2 = prof.score(self.embedder.embed(tail[half:]))
            v.halves = (round(s1, 3), round(s2, 3))
            hi, lo = max(s1, s2), min(s1, s2)
            if hi >= thr - 0.02 and lo < min(thr - CLEAR_MARGIN, hi - 0.25):
                v.reason = "more than one voice"
                v.ms = (time.perf_counter() - t0) * 1000
                return v

        clear_reject = max(REJECT_FLOOR, thr - CLEAR_MARGIN)
        if score >= thr + band:
            v.accepted, v.reason = True, "owner verified"
        elif score < clear_reject:
            v.reason = "not the owner's voice"
        elif can_wait:
            v.decided, v.reason = False, "uncertain — listening longer"
        elif level == "maximum":
            v.reason = "uncertain match rejected (MAXIMUM)"
        elif score >= thr:
            v.accepted, v.reason = True, "owner verified (near threshold)"
        else:
            v.reason = "below threshold"

        if v.accepted and anti_spoof and self.antispoof is not None and kind in ("initial", "recheck", "wake", "remote"):
            chk = self.antispoof.check(speech, e, prof.channel.get("bands"), raw=x)
            v.spoof = chk
            if chk.reject(level):
                v.accepted = False
                v.decided = True
                v.reason = "possible recording or synthetic voice: " + "; ".join(chk.reasons)
        v.ms = (time.perf_counter() - t0) * 1000
        return v
