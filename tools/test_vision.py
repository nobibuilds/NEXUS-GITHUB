"""Native Vision smoke test. Pass --webcam for camera only or --devices for camera and screen capture."""
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QFileDialog
from core import desktop_session
from memory import config_manager as cfg
from ui import JarvisUI


def wait_for(predicate, timeout=5):
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        QTest.qWait(25)
    assert predicate(), "Timed out waiting for Vision"


def main(devices=False, webcam=False):
    with tempfile.TemporaryDirectory() as folder, patch.object(cfg, "CONFIG_DIR", Path(folder)), patch.object(
        cfg, "CONFIG_FILE", Path(folder) / "test.json"
    ):
        cfg.update_config(os_system="windows", local_only=True)
        ui = JarvisUI("face.png")
        win = ui._win
        win.center.experience.nav["vision"].click()
        page = win.vision_page
        assert page.isVisible() and win._cam_stop.is_set()
        page.screen.click()
        assert "sharing" in page.status.text() and not page.delay.isActive()
        path = Path(folder) / "fixture.png"
        Image.new("RGB", (320, 240), "white").save(path)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
            page.open_file.click()
        wait_for(lambda: page.source == "image")
        page.people.click()
        wait_for(lambda: not page.busy)
        assert "0 candidate" in page.output.toPlainText()
        with patch("core.gemini.call", return_value=SimpleNamespace(text="fixture answer")) as model:
            page.question.setText("What is visible?")
            page.ask.click()
            wait_for(lambda: not page.busy)
            assert model.call_args.kwargs["vision"] and "fixture answer" in page.output.toPlainText()
        win.center.sharing["screen"].click()
        page.screen.click()
        assert page.delay.isActive()
        page.close()
        assert not page.delay.isActive() and not page.frame
        win.open_vision()
        if devices:
            page.screen.click()
            wait_for(lambda: not page.busy, 9)
            assert page.source == "screen", page.status.text()
            print("PASS: primary screen capture")
        if devices or webcam:
            page.camera.click()
            try:
                wait_for(lambda: page.source == "camera" or not page.live, 12)
                if not page.live:
                    print("SKIP: physical webcam unavailable.", page.status.text())
                else:
                    page.ask.click()
                    assert "sharing" in page.status.text()
                    print("PASS: physical webcam and camera sharing guard")
            finally:
                page.close()
                win.shutdown_camera()
            assert not win._camera_thread.is_alive()
        else:
            import numpy as np
            camera = Mock()
            camera.isOpened.return_value = True
            camera.read.return_value = (True, np.zeros((160, 240, 3), dtype=np.uint8))
            with patch("cv2.VideoCapture", return_value=camera):
                page.camera.click()
                wait_for(lambda: page.source == "camera")
                page.ask.click()
                assert "sharing" in page.status.text()
                page.close()
                win.shutdown_camera()
                camera.release.assert_called_once()
                assert not win._camera_thread.is_alive()
                win.start_camera_stream()
                win.open_vision()
                page.camera.click()
                wait_for(lambda: page.source == "camera")
                page.close()
                assert not win._cam_stop.is_set()
                win.shutdown_camera()
                win.open_vision()
                camera.isOpened.return_value = False
                page.camera.click()
                wait_for(lambda: not page.live)
                assert not page.frame and not page.ask.isEnabled()
                assert "privacy" in page.status.text()
        win.center.emergency_stop()
        assert not page.isVisible() and desktop_session.stopped()
        assert not win.center.sharing["screen"].isChecked()
        win.center.toggle_actions()
        win.close()
        print("PASS: navigation, grants, local detection, fixture analysis, close and emergency stop")


if __name__ == "__main__":
    main("--devices" in sys.argv, "--webcam" in sys.argv)
