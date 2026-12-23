"""Speaker embeddings: a fixed-length "voiceprint" vector for a stretch of
speech. Two recordings of the same person give vectors pointing the same way
(high cosine similarity); different people give dissimilar vectors.

This is speaker VERIFICATION (who is speaking), not speech recognition (what
was said). NEXUS's speech recognition stays where it was (Gemini Live or the
local Whisper pipeline); this module only decides whether the enrolled owner
is the one talking.

Backends
    OnnxEmbedder         default. WeSpeaker ResNet34-LM through onnxruntime.
                         GPU (DirectML / CUDA) when onnxruntime offers it,
                         otherwise CPU with two threads.
    SpeechBrainEmbedder  optional: SpeechBrain ECAPA-TDNN when `speechbrain`
                         and PyTorch are installed (they are not by default:
                         ~1 GB). Choose it with backend="speechbrain".

The model is loaded once per process (get_embedder) and shared; inference is
thread-safe.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from .features import RATE, fbank


class EmbedderError(RuntimeError):
    pass


class OnnxEmbedder:
    kind = "onnx"

    def __init__(self, model_key: str | None = None, path=None, threads: int = 2,
                 prefer_gpu: bool = True) -> None:
        from . import models
        self.model_key = model_key or models.DEFAULT_MODEL
        info = models.MODELS[self.model_key]
        self.info = info
        self.dim = info.dim
        self.label = info.label
        p = path or models.find(self.model_key)
        if p is None:
            raise EmbedderError("speaker model file is missing")
        try:
            import onnxruntime as ort
        except Exception as exc:
            raise EmbedderError(f"onnxruntime is not installed ({exc})") from exc
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, int(threads))
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        available = list(ort.get_available_providers())
        providers = []
        if prefer_gpu:
            for name in ("CUDAExecutionProvider", "DmlExecutionProvider"):
                if name in available:
                    providers.append(name)
        providers.append("CPUExecutionProvider")
        t0 = time.perf_counter()
        try:
            self._sess = ort.InferenceSession(str(p), opts, providers=providers)
        except Exception:
            # A GPU provider that is present but broken must not take the
            # lock down with it: retry on the CPU.
            self._sess = ort.InferenceSession(str(p), opts, providers=["CPUExecutionProvider"])
        self.load_ms = (time.perf_counter() - t0) * 1000
        self.device = self._sess.get_providers()[0].replace("ExecutionProvider", "")
        self._input = self._sess.get_inputs()[0].name
        out_dim = self._sess.get_outputs()[0].shape[-1]
        if isinstance(out_dim, int) and out_dim != self.dim:
            raise EmbedderError("speaker model has an unexpected output size")
        # Warm-up: the first run allocates; keep that out of the first verdict.
        self.embed(np.zeros(RATE, np.float32) + 1e-4)

    def embed(self, samples: np.ndarray) -> np.ndarray:
        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        if x.size < RATE // 4:
            raise EmbedderError("not enough audio for a voiceprint")
        feats = fbank(x, scale_int16=self.info.scale_int16)
        e = self._sess.run(None, {self._input: feats[None]})[0][0].astype(np.float32)
        n = float(np.linalg.norm(e))
        if not np.isfinite(n) or n <= 0:
            raise EmbedderError("speaker model returned an invalid voiceprint")
        return e / n


class SpeechBrainEmbedder:
    """Optional ECAPA-TDNN backend (speechbrain/spkrec-ecapa-voxceleb).

    Not installed by NEXUS_RUN.bat: it needs PyTorch. Install with
    `pip install speechbrain torch torchaudio` inside .venv-nexus and pick the
    backend in the Voice Lock page; then re-enroll (profiles are per model).
    """
    kind = "speechbrain"
    model_key = "speechbrain_ecapa"
    dim = 192
    label = "SpeechBrain ECAPA-TDNN (VoxCeleb, PyTorch)"

    def __init__(self) -> None:
        try:
            import torch
            from speechbrain.inference.speaker import EncoderClassifier
        except Exception as exc:
            raise EmbedderError(f"speechbrain/torch not installed ({exc})") from exc
        from core.paths import data
        t0 = time.perf_counter()
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        self._torch = torch
        self._model = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb",
            savedir=str(data("models", "voicelock", "speechbrain_ecapa")),
            run_opts={"device": dev})
        self.device = dev.upper()
        self.load_ms = (time.perf_counter() - t0) * 1000
        self._lock = threading.Lock()

    def embed(self, samples: np.ndarray) -> np.ndarray:
        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        if x.size < RATE // 4:
            raise EmbedderError("not enough audio for a voiceprint")
        with self._lock, self._torch.no_grad():
            e = self._model.encode_batch(self._torch.from_numpy(x)[None])
        e = e.reshape(-1).cpu().numpy().astype(np.float32)
        return e / max(float(np.linalg.norm(e)), 1e-9)


_lock = threading.Lock()
_cached: dict[str, object] = {}
_errors: dict[str, str] = {}


def get_embedder(backend: str = "auto", log=print):
    """Load (once) and return the embedder, or raise EmbedderError."""
    with _lock:
        key = backend or "auto"
        if key in _cached:
            return _cached[key]
        try:
            if key == "speechbrain":
                emb = SpeechBrainEmbedder()
            else:
                from . import models
                path = models.ensure(log=log)
                if path is None:
                    raise EmbedderError("speaker model could not be found or downloaded")
                emb = OnnxEmbedder(path=path)
        except EmbedderError as exc:
            _errors[key] = str(exc)
            raise
        except Exception as exc:
            _errors[key] = f"{type(exc).__name__}: {exc}"
            raise EmbedderError(_errors[key]) from exc
        _errors.pop(key, None)
        _cached[key] = emb
        log(f"Voice Lock: {emb.label} loaded on {emb.device} in {emb.load_ms:.0f} ms")
        return emb


def last_error(backend: str = "auto") -> str:
    return _errors.get(backend or "auto", "")


def reset_cache() -> None:
    with _lock:
        _cached.clear()
        _errors.clear()
