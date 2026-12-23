"""Local speech detector for the listening turn."""
from __future__ import annotations

import math

import numpy as np

_ABS_MIN = 0.004          # never call anything below this speech (~-48 dBFS)


class SpeechDetector:
    PRESETS = {
        # (min SNR in dB over the floor, max flatness, min band ratio)
        "low":    (12.0, 0.30, 0.55),
        "medium": (9.0, 0.38, 0.50),
        "high":   (6.0, 0.45, 0.42),
    }

    def __init__(self, rate: int = 16000, sensitivity: str = "medium",
                 use_spectrum: bool = True) -> None:
        self.rate = rate
        self.use_spectrum = use_spectrum
        self.set_sensitivity(sensitivity)
        self._floor = _ABS_MIN
        self._n = 512
        self._win = np.hanning(self._n).astype(np.float32)
        freqs = np.fft.rfftfreq(self._n, 1.0 / rate)
        self._voice = (freqs >= 250) & (freqs <= 3800)
        self._wide = (freqs >= 100) & (freqs <= 7000)
        self._flat_band = (freqs >= 300) & (freqs <= 6000)
        self.last = {"rms": 0.0, "snr_db": 0.0, "flatness": 1.0, "band": 0.0,
                     "prob": 0.0}

    def set_sensitivity(self, sensitivity: str) -> None:
        self.sensitivity = sensitivity if sensitivity in self.PRESETS else "medium"
        self._snr_db, self._max_flat, self._min_band = self.PRESETS[self.sensitivity]

    @property
    def noise_floor(self) -> float:
        return self._floor

    def process(self, frame: np.ndarray) -> bool:
        x = np.asarray(frame, dtype=np.float32).reshape(-1)
        if x.size == 0:
            return False
        rms = float(np.sqrt(np.mean(x * x)))
        # Floor follows quiet rooms immediately and loud moments very slowly,
        # so one shout cannot make the next sentence inaudible to it.
        if rms < self._floor:
            self._floor = max(_ABS_MIN * 0.25, 0.8 * self._floor + 0.2 * rms)
        else:
            self._floor += (rms - self._floor) * 0.003
        snr_db = 20 * math.log10(max(rms, 1e-9) / max(self._floor, 1e-9))
        flat, band = 0.0, 1.0
        if self.use_spectrum and x.size >= 64:
            seg = x[-self._n:] if x.size >= self._n else np.pad(x, (self._n - x.size, 0))
            p = np.abs(np.fft.rfft(seg * self._win)) ** 2 + 1e-12
            band = float(p[self._voice].sum() / p[self._wide].sum())
            fb = p[self._flat_band]
            flat = float(np.exp(np.mean(np.log(fb))) / np.mean(fb))
        loud = rms >= _ABS_MIN and snr_db >= self._snr_db
        voiced = (not self.use_spectrum) or (flat <= self._max_flat and band >= self._min_band)
        prob = 0.0
        if rms >= _ABS_MIN:
            prob = 1 / (1 + math.exp(-(snr_db - self._snr_db) / 2.0))
            if self.use_spectrum:
                prob *= 1.0 if voiced else 0.2
        self.last = {"rms": rms, "snr_db": snr_db, "flatness": flat,
                     "band": band, "prob": prob}
        return bool(loud and voiced)
