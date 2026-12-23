"""Speaker-verification model files: what NEXUS uses, where it lives, and a
verified first-run download when the file is missing.

The default model ships inside NEXUS_FINAL.zip (models/voicelock/). If it was
deleted or a slimmed build left it out, `ensure()` downloads it from the
sherpa-onnx GitHub release and refuses any file whose SHA-256 differs.

    python -m core.voicelock.models            # check / download, print status

Model evaluation (Dec 2026, tools/voicelock_eval.py on public LibriSpeech
recordings, 10 enrolled speakers, 62 impostors, CPU):

    model                       1.0 s EER   1.5 s EER   per 1 s audio
    WeSpeaker ResNet34-LM       2.3 %       1.6 %       ~34 ms   <- default
    WeSpeaker CAM++-LM          3.7 %       2.1 %       ~23 ms
    3D-Speaker ERes2Net         2.7 %       2.6 %       ~40 ms
    SpeechBrain ECAPA-TDNN      optional backend (needs PyTorch, ~1 GB);
                                not measured here, see docs/VOICE_LOCK.md

Model licences: WeSpeaker VoxCeleb models are released by the WeSpeaker
project under CC BY 4.0 (trained on VoxCeleb, CC BY 4.0); exported to ONNX by
the sherpa-onnx project (Apache-2.0). The impostor cohort file holds speaker
embeddings (not audio) computed from LibriSpeech train-clean-100 (CC BY 4.0).
"""
from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass
from pathlib import Path

_RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"


@dataclass(frozen=True)
class ModelInfo:
    key: str
    file: str
    url: str
    sha256: str
    size: int
    dim: int
    scale_int16: bool        # WeSpeaker: waveform in int16 units
    cohort: str              # impostor cohort embeddings shipped with it
    label: str


MODELS = {
    "wespeaker_resnet34_LM": ModelInfo(
        key="wespeaker_resnet34_LM",
        file="wespeaker_en_voxceleb_resnet34_LM.onnx",
        url=_RELEASE + "wespeaker_en_voxceleb_resnet34_LM.onnx",
        sha256="ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b",
        size=26530589, dim=256, scale_int16=True,
        cohort="cohort_wespeaker_resnet34_LM.npy",
        label="WeSpeaker ResNet34-LM (VoxCeleb, ONNX)",
    ),
}
DEFAULT_MODEL = "wespeaker_resnet34_LM"


def model_dir() -> Path:
    from core.paths import resource
    return resource("models", "voicelock")


def user_model_dir() -> Path:
    """Where a downloaded model goes when the program folder is read-only."""
    from core.paths import data
    return data("models", "voicelock")


def find(key: str = DEFAULT_MODEL) -> Path | None:
    info = MODELS[key]
    for d in (model_dir(), user_model_dir()):
        p = d / info.file
        if p.is_file() and p.stat().st_size == info.size:
            return p
    return None


def cohort_path(key: str = DEFAULT_MODEL) -> Path | None:
    info = MODELS[key]
    for d in (model_dir(), user_model_dir()):
        p = d / info.cohort
        if p.is_file():
            return p
    return None


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(path: Path, key: str = DEFAULT_MODEL) -> bool:
    try:
        return sha256_of(path) == MODELS[key].sha256
    except OSError:
        return False


def download(key: str = DEFAULT_MODEL, log=print, timeout: float = 120.0) -> Path:
    """Download the model, check its SHA-256, and move it into place."""
    import requests
    info = MODELS[key]
    targets = [model_dir(), user_model_dir()]
    last_err: Exception | None = None
    for d in targets:
        try:
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / (info.file + ".part")
            log(f"Voice Lock: downloading {info.label} ({info.size / 1e6:.0f} MB)…")
            h = hashlib.sha256()
            with requests.get(info.url, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for block in r.iter_content(1 << 16):
                        f.write(block)
                        h.update(block)
            if h.hexdigest() != info.sha256:
                tmp.unlink(missing_ok=True)
                raise RuntimeError("downloaded model failed its integrity check")
            final = d / info.file
            os.replace(tmp, final)
            log("Voice Lock: model downloaded and verified.")
            return final
        except PermissionError as exc:
            last_err = exc
            continue
    raise RuntimeError(f"could not store the model: {last_err}")


def ensure(key: str = DEFAULT_MODEL, log=print, allow_download: bool = True) -> Path | None:
    p = find(key)
    if p is not None:
        return p
    if not allow_download:
        return None
    try:
        return download(key, log=log)
    except Exception as exc:
        log(f"Voice Lock: model download failed — {exc}")
        return None


def _main(argv) -> int:
    ok = ensure(log=print) is not None
    print("Voice Lock model:", "ready" if ok else "MISSING")
    if ok and "--verify" in argv:
        good = verify(find())
        print("SHA-256:", "ok" if good else "MISMATCH")
        ok = ok and good
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
