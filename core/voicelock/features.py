"""Kaldi-compatible log-Mel filter-bank features, in NumPy only.

The speaker-embedding networks NEXUS uses (WeSpeaker / 3D-Speaker exports)
were trained on Kaldi `compute-fbank-feats` output:

    16 kHz, 25 ms Povey window, 10 ms shift, DC removal, pre-emphasis 0.97,
    512-point power spectrum, 80 triangular Mel bins from 20 Hz to 7600 Hz
    (high_freq = -400), natural log with an epsilon floor, no energy term,
    snip_edges=false (frames centred, edges reflected),
    then per-utterance mean subtraction ("global-mean" in the model metadata).

This module reproduces that exactly (checked against sherpa-onnx's C++ Kaldi
front end: identical embeddings, cosine 1.00000), so the only
runtime dependency for the network itself is onnxruntime.
"""
from __future__ import annotations

import functools

import numpy as np

RATE = 16000
FRAME_LEN = 400        # 25 ms
FRAME_SHIFT = 160      # 10 ms
NFFT = 512
NUM_MEL = 80
LOW_HZ = 20.0
HIGH_HZ = RATE / 2.0 - 400.0
PREEMPH = 0.97
_EPS = np.finfo(np.float32).eps


def _mel(f):
    return 1127.0 * np.log(1.0 + np.asarray(f, dtype=np.float64) / 700.0)


@functools.lru_cache(maxsize=4)
def _mel_banks(num_bins: int = NUM_MEL, nfft: int = NFFT, rate: int = RATE,
               low: float = LOW_HZ, high: float = HIGH_HZ) -> np.ndarray:
    n_fft_bins = nfft // 2
    fft_bin_width = rate / nfft
    mel_low, mel_high = _mel(low), _mel(high)
    delta = (mel_high - mel_low) / (num_bins + 1)
    banks = np.zeros((num_bins, n_fft_bins + 1), np.float32)
    freqs = _mel(fft_bin_width * np.arange(n_fft_bins))
    for b in range(num_bins):
        left = mel_low + b * delta
        center = left + delta
        right = center + delta
        up = (freqs - left) / (center - left)
        down = (right - freqs) / (right - center)
        w = np.maximum(0.0, np.minimum(up, down))
        banks[b, :n_fft_bins] = w
    return banks


@functools.lru_cache(maxsize=2)
def _povey(n: int = FRAME_LEN) -> np.ndarray:
    a = 2 * np.pi / (n - 1)
    return (0.5 - 0.5 * np.cos(a * np.arange(n))) ** 0.85


def fbank(samples: np.ndarray, rate: int = RATE, scale_int16: bool = True,
          mean_normalize: bool = True) -> np.ndarray:
    """(T, 80) float32 features for mono float samples in [-1, 1].

    `scale_int16` — WeSpeaker models expect the waveform in int16 units
    (metadata normalize_samples=0); 3D-Speaker models expect [-1, 1].
    """
    if rate != RATE:
        raise ValueError("features expect 16 kHz audio")
    x = np.asarray(samples, dtype=np.float64).reshape(-1)
    if scale_int16:
        x = x * 32768.0
    n = (x.size + FRAME_SHIFT // 2) // FRAME_SHIFT
    if n <= 0 or x.size < 2:
        return np.zeros((0, NUM_MEL), np.float32)
    start = FRAME_SHIFT * np.arange(n) + FRAME_SHIFT // 2 - FRAME_LEN // 2
    idx = start[:, None] + np.arange(FRAME_LEN)[None, :]
    # Kaldi snip_edges=false: samples outside the signal are reflected.
    size = x.size
    idx = np.where(idx < 0, -idx - 1, idx)
    idx = np.where(idx >= size, 2 * size - 1 - idx, idx)
    idx = np.clip(idx, 0, size - 1)
    frames = x[idx]
    frames = frames - frames.mean(axis=1, keepdims=True)
    prev = np.concatenate([frames[:, :1], frames[:, :-1]], axis=1)
    frames = frames - PREEMPH * prev
    frames = frames * _povey()
    spec = np.fft.rfft(frames, NFFT)
    power = (spec.real ** 2 + spec.imag ** 2)
    mel = power.astype(np.float32) @ _mel_banks().T
    feats = np.log(np.maximum(mel, _EPS)).astype(np.float32)
    if mean_normalize and feats.shape[0]:
        feats = feats - feats.mean(axis=0, keepdims=True)
    return feats
