"""A NEXUS Remote server with simulated desktop parts, for UI and end-to-end tests.

Real: the HTTPS/WebSocket server, pairing, sessions, permissions, the PWA, the
file manager (in a temporary folder), telemetry (psutil) and the task engine
(temporary folder). Simulated: the AI core (echoes), mouse/keyboard (recorded),
the screen (a generated picture), app launching and power (no effect).

Never point this at real files. Run:  python tools/remote/demo_server.py
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from remote import settings  # noqa: E402
from remote.inputctl import FakeBackend  # noqa: E402


class EchoCore:
    def __init__(self, bridge):
        self.bridge = bridge
        self.session = object()
        self.audio_frames = 0

    def remote_submit_text(self, text, device):
        def answer():
            words = f"You said: {text}. This reply streams from the simulated NEXUS core.".split()
            self.bridge.on_state("speaking")
            for i in range(1, len(words) + 1):
                self.bridge.on_assistant_partial(" ".join(words[:i]))
                self.bridge.on_audio(b"\x00\x10" * 1200)
                time.sleep(0.05)
            self.bridge.on_assistant_final(" ".join(words))
            self.bridge.on_state("listening")
        threading.Thread(target=answer, daemon=True).start()
        return True, "sent"

    def remote_feed_audio(self, pcm):
        self.audio_frames += 1
        return True

    def remote_audio_end(self):
        pass

    def remote_interrupt(self):
        self.bridge.on_interrupt()

    def remote_state(self):
        return {"ready": True, "speaking": False, "name": "NEXUS"}


def synthetic_grab():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1920, 1080), (12, 20, 34))
    d = ImageDraw.Draw(img)
    for x in range(0, 1920, 120):
        d.line([(x, 0), (x, 1080)], fill=(20, 60, 80))
    d.rectangle((200, 150, 1100, 700), fill=(30, 40, 60), outline=(80, 234, 255), width=4)
    d.text((240, 180), "Simulated desktop " + time.strftime("%H:%M:%S"), fill=(233, 243, 255))
    d.rectangle((0, 1030, 1920, 1080), fill=(8, 10, 16))
    return img, {"left": 0, "top": 0, "width": 1920, "height": 1080}


def build(port: int, base: Path | None = None):
    from core.tasks import desktop
    from core.tasks.engine import TaskEngine
    from remote import apps
    from remote.bridge import BRIDGE
    from remote.service import RemoteService
    base = base or Path(tempfile.mkdtemp(prefix="nexus-remote-demo-"))
    root = base / "Documents"
    (root / "Projects").mkdir(parents=True, exist_ok=True)
    (root / "Report.docx").write_bytes(b"demo")
    (root / "notes.txt").write_text("Shopping: milk, eggs\n")
    (root / "Projects" / "app.py").write_text("print('hello')\n")
    settings.use_memory_store({"enabled": True, "port": port, "file_roots": [str(root)],
                               "permissions": {k: True for k in settings.DEFAULT_PERMISSIONS}})
    fake = FakeBackend()
    svc = RemoteService(base_dir=base / "remote", input_backend=fake)
    svc.screen._grab = synthetic_grab
    desktop._engine = TaskEngine(base / "tasks", base / "reports", [desktop.agents_dir()],
                                 notify=desktop._notify, autostart=False)
    apps.installed = lambda q="", limit=300: [{"name": n} for n in ("Calculator", "Notepad", "Spotify", "Visual Studio Code")
                                              if q.lower() in n.lower()]
    apps.running = lambda: [{"hwnd": 1, "pid": 1, "app": "Notepad", "process": "notepad.exe", "title": "notes.txt - Notepad", "minimized": False}]
    apps.launch = lambda name: apps.result(True, f"{name} opened (simulated)", verified=True)
    apps.audio_state = lambda: {"volume": 40, "muted": False, "brightness": 70}
    core = EchoCore(BRIDGE)
    BRIDGE.attach(core)
    return svc, fake, core, base


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    svc, fake, core, base = build(port)
    assert svc.start(), svc.error
    info = svc.create_pairing()
    print("Open:", info["url"], " code:", info["code"])
    print("Approving pairing requests automatically (demo only). Ctrl+C to stop.")
    try:
        while True:
            for r in svc.pairing.pending():
                svc.decide_pairing(r["id"], True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        svc.stop()
