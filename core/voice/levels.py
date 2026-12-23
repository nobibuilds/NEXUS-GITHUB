"""Display levels for PCM audio."""
from __future__ import annotations

import numpy as np

LEVEL_FLOOR = 60.0
LEVEL_FULL = 2600.0


def pcm_level(samples) -> float:
    """int16-scaled samples -> 0..1 display level. Never raises."""
    try:
        x = np.asarray(samples, dtype=np.float32)
        if x.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(x * x)))
    except Exception:
        return 0.0
    if rms <= LEVEL_FLOOR:
        return 0.0
    return min(1.0, (rms - LEVEL_FLOOR) / (LEVEL_FULL - LEVEL_FLOOR))
