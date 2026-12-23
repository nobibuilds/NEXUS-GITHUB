"""Offline native startup and readiness check; never starts a provider or microphone."""
import os
from pathlib import Path
import sys
import threading
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from memory import config_manager
from ui import JarvisUI


def main():
    with TemporaryDirectory() as temp, patch.object(config_manager, "CONFIG_DIR", Path(temp)), patch.object(
        config_manager, "CONFIG_FILE", Path(temp) / "api_keys.json"
    ):
        ui = JarvisUI("face.png")
        assert QApplication.instance() is ui._app
        assert ui._win.isVisible() and not ui._setup_ready.is_set()
        assert ui._win._overlay is not None
        finished = threading.Event()

        def wait_for_setup():
            ui.wait_for_api_key()
            ui.muted = True
            ui.notify_phone_connected()
            finished.set()

        worker = threading.Thread(target=wait_for_setup, daemon=True)
        worker.start()
        assert not finished.wait(.05)
        def choose_provider():
            ui._win._overlay.done.emit("", "windows")
            assert not ui._setup_ready.is_set()
            panel = ui._win._providers_overlay
            assert panel.isVisible() and panel._mode == "pipeline"
            pid = "openai_compat@openai"
            panel._pipe.update(stt="", llm=pid, tts="")
            panel._apply_entry("llm", pid)
            panel._fetch_models = lambda *_: None
            panel._rebuild_body()
            panel._edits[pid]["model"][0].setCurrentText("fixture-model")
            panel._apply()
            assert not ui._setup_ready.is_set()
            panel._edits[pid]["api_key"][0].setText("fixture-only")
            panel._apply()
            assert ui._setup_ready.is_set() and config_manager.get_gemini_key() is None
            assert config_manager.get_pipeline()["llm"] == pid

        QTimer.singleShot(0, choose_provider)
        QTimer.singleShot(300, ui._app.quit)
        ui.root.mainloop()
        worker.join(1)
        assert finished.is_set() and ui.muted
        ui.prompt_reconfig()
        assert not ui._setup_ready.is_set()
        ui._win.hide()
    print("PASS: first-run overlay, single QApplication, Qt event loop, worker wait and reset")


if __name__ == "__main__":
    main()
