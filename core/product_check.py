"""Exercise the packaged runtime in a disposable first-run profile."""
import json
import os
import sys
import time
import traceback
from pathlib import Path
from tempfile import gettempdir


def run():
    results = {}
    output = Path(gettempdir()) / f"NEXUS-check-{os.getpid()}.json"
    try:
        from core.paths import resource, data_dir
        import main
        from PyQt6.QtTest import QTest
        from PyQt6.QtCore import QTimer
        from PyQt6.QtMultimedia import QMediaPlayer
        from memory import config_manager as cfg, history
        if cfg.CONFIG_FILE.exists() or cfg.CONFIG_FILE.parent.parent != data_dir():
            raise RuntimeError("Isolation check failed")
        from core import branding
        from gui import voicelock_page
        # Never request owner enrollment in the disposable build check.
        voicelock_page.maybe_first_run = lambda win: False
        ui = main.JarvisUI("face.png")
        win = ui._win
        QTest.qWait(200)
        assert win.windowTitle() == branding.TITLE and not win.windowIcon().isNull()
        assert win.hud.connection_label == branding.hud_label(False, "Offline")
        setup = win.first_run
        assert setup.isVisible()
        setup.provider.setCurrentText("Offline setup")
        setup.next.click()
        until = time.monotonic()+15
        while setup.results.text().startswith("Checking") and time.monotonic() < until:
            QTest.qWait(100)
        results["devices"] = setup.results.text()
        setup.next.click()
        assert win.setup_ready.is_set() and ui.muted and not history.enabled()
        assert not cfg.load_api_keys()["camera_allowed"]
        win.start_camera_stream()
        assert win._cam_stop.is_set()
        for connected, state in [(True,"Listening"),(True,"Error"),(False,"Offline")]:
            ui.set_connected(connected)
            ui.set_state(state.upper())
            QTest.qWait(50)
            assert win.hud.connection_label == branding.hud_label(connected, state)
            results.setdefault("hud", []).append(win.hud.connection_label)
        results["setup"] = "Offline profile saved, camera and mic disabled"
        from core.tasks import desktop as jobs
        from core.routines import desktop as schedules
        jobs.attach(ui)
        schedules.attach(schedules.CallbackHost(lambda: False, lambda: 0, None, None, None, ui.write_log, ui))
        results["agents"] = sorted(jobs.engine().agents())
        assert len(results["agents"]) == 8
        from providers import registry
        results["providers"] = sorted(p["id"] for p in registry.discover())
        assert len(results["providers"]) == 6, registry.failures()
        from core.action_loader import discover_actions
        from core.plugin_loader import discover_plugins
        actions = discover_actions(resource("actions"))
        results["actions"] = sorted(actions.names())
        assert {"open_app","operator_control","notepad_document","window_control","desktop_context"}.issubset(results["actions"])
        assert len(results["actions"]) >= 31
        results["plugins"] = len(discover_plugins(resource("plugins"), actions.names()).list_for_ui())
        from google import genai
        import cv2, sounddevice, mss, pyautogui, pyperclip, cryptography, numpy
        import win32api, comtypes, pywinauto, fastapi, uvicorn
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            assert driver.chromium.name == "chromium"
        assert sounddevice.get_portaudio_version()
        for mask, load in [("face_detection*.onnx", cv2.FaceDetectorYN.create),
                           ("face_recognition*.onnx", cv2.FaceRecognizerSF.create)]:
            path = next(resource("models", "face").glob(mask))
            args = ((320,320),) if "detection" in mask else ()
            assert load(str(path), "", *args) is not None
        results["native"] = "PortAudio, both ONNX models, Qt, Windows automation and Playwright driver loaded"
        from concurrent.futures import ThreadPoolExecutor
        from actions.file_processor import file_processor
        from core.table_files import read
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=1) as worker:
            table = Path(tmp) / "example.csv"
            table.write_text("name,score\nFirst,2\nSecond,10\n", encoding="utf8")
            worker.submit(file_processor, {"file_path":str(table),"action":"to_excel"}).result(timeout=15)
            header, rows = read(table.with_name("example_converted.xlsx"))
            assert header == ["name","score"] and rows == [["First","2"],["Second","10"]]
            results["table"] = "CSV to XLSX round trip, 2 rows"
        from gui.experience import PAGES
        for key in PAGES:
            win.center.experience.go(key)
            QTest.qWait(70)
            assert win.center.experience.route == key
            results.setdefault("pages", []).append(key)
        assert results["pages"] == list(PAGES) and "operator" in PAGES
        actions = [a for a in win.center.demo.menu().actions() if not a.isSeparator()]
        routes = ["home", "vision", "memory", "tasks", "monitor", "logs", "compact",
                  "settings", "chat", "vision", "agents"]
        assert len(actions) == len(routes)
        for item, route in zip(actions, routes):
            item.trigger()
            QTest.qWait(100)
            if route == "compact":
                assert win.center.compact
            else:
                assert win.center.experience.route == route and not win.center.compact
            assert ui.muted and win._cam_stop.is_set()
        results["demo"] = routes
        from gui.metrics import _metrics
        until = time.monotonic() + 10
        while time.monotonic() < until:
            sample = _metrics.snapshot()
            if all(sample[k] >= 0 for k in ("cpu", "mem", "net")):
                break
            QTest.qWait(150)
        assert 0 <= sample["cpu"] <= 100 and 0 < sample["mem"] <= 100
        results["metrics"] = sample
        jobs.engine().shutdown(wait=2)
        schedules.engine().shutdown()
        QTimer.singleShot(100, ui.request_quit)
        ui.root.mainloop()
        results["passed"] = True
    except BaseException:
        results["error"] = traceback.format_exc()
        raise
    finally:
        output.write_text(json.dumps(results, indent=2), encoding="utf8")
