"""Environment report printed by NEXUS_DEBUG.bat and NEXUS_REPAIR.bat.

Reads nothing private: no settings values, keys or memory are printed.
"""
import importlib.util
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

print("Python", sys.version.split()[0], platform.architecture()[0], sys.executable)
for name in ("PyQt6", "sounddevice", "numpy", "google.genai", "cv2",
             "playwright", "faster_whisper", "piper", "openwakeword", "onnxruntime", "ddgs",
             "docx", "reportlab"):
    try:
        found = importlib.util.find_spec(name) is not None
    except Exception:
        found = False
    print(f"  {name:15} {'installed' if found else 'missing'}")
print("Settings file present:", (ROOT / "config" / "api_keys.json").exists())
try:
    import sounddevice as sd
    print("Default audio devices (input, output):", sd.default.device)
    for i, d in enumerate(sd.query_devices()):
        print(f"  [{i}] in={d['max_input_channels']} out={d['max_output_channels']} {d['name']}")
except Exception as exc:
    print("Audio devices could not be listed:", exc)
from core.voice import PlaybackEngine, SpeechDetector
try:
    # Voice Lock: whether it is set up and whether the model loads. Never the
    # profile itself.
    from core.voicelock import models as vl_models, profile as vl_profile
    path = vl_models.find()
    print("Voice Lock model:", "present" if path else "MISSING",
          "(SHA-256 ok)" if path and vl_models.verify(path) else "")
    print("Voice Lock profile enrolled on this PC:", vl_profile.exists())
    import onnxruntime as ort
    print("Voice Lock inference providers:", ", ".join(ort.get_available_providers()))
except Exception as exc:
    print("Voice Lock check failed:", exc)
try:
    # Automatic research: which search providers are configured (never the keys).
    from core.research import providers as research_providers
    print("Research search providers in use:", ", ".join(research_providers.configured()))
except Exception as exc:
    print("Research check failed:", exc)
