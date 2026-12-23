"""Offline Windows speech grammar fed by the existing 16 kHz mono input."""
from core import branding
import base64
from collections import deque
from pathlib import Path
from functools import lru_cache
import subprocess

import numpy as np


def _recognize(pcm=None):
    args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
            "Bypass", "-File", str(Path(__file__).with_name("windows_wake.ps1")), "-Phrase", branding.WAKE]
    if pcm is None:
        args.append("-Probe")
    result = subprocess.run(args, input=base64.b64encode(pcm or b""),
                            capture_output=True, timeout=8,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError("Windows English speech recognition is unavailable")
    return float(result.stdout.strip() or 0)


@lru_cache(maxsize=1)
def available():
    try:
        _recognize()
        return True
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        return False


class WindowsWake:
    def __init__(self):
        self.reset()

    def reset(self):
        self.samples = bytearray()
        self.preroll = deque(maxlen=3)
        self.quiet = 0

    def predict(self, frame):
        data = frame.tobytes()
        voiced = np.sqrt(np.mean(np.square(frame.astype(np.float32)))) > 170
        if not self.samples:
            if not voiced:
                self.preroll.append(data)
                return {}
            self.samples.extend(b"".join(self.preroll))
        self.samples.extend(data)
        self.quiet = 0 if voiced else self.quiet + len(frame)
        if self.quiet < 6000 and len(self.samples) < 96000:
            return {}
        pcm = bytes(self.samples)
        self.reset()
        return {"nexus": _recognize(pcm)}
