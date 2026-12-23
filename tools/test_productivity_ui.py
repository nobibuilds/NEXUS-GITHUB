"""Run against the native Qt tray when available. No accounts or real reminders."""
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QSystemTrayIcon
from core.routines import desktop
from core.routines.engine import RoutineEngine
from core.tasks import desktop as jobs, TaskEngine
from gui.productivity import Editor
from memory import config_manager as cfg, memory_manager
from ui import JarvisUI


def main():
    with tempfile.TemporaryDirectory() as root, patch.object(cfg, "CONFIG_DIR", Path(root)), patch.object(
        cfg, "CONFIG_FILE", Path(root) / "cfg.json"
    ), patch.object(memory_manager, "MEMORY_PATH", Path(root) / "facts.json"):
        cfg.update_config(os_system="windows", local_only=True)
        ui = JarvisUI("face.png")
        win = ui._win
        host = desktop.CallbackHost(lambda: False, lambda: 0, None, None, None, ui.write_log, ui)
        host.monitor = Mock()
        host.monitor.check.return_value = None
        engine = RoutineEngine(Path(root) / "routines.json", host, tick=0.05, autostart=False)
        agents = TaskEngine(Path(root) / "tasks", Path(root) / "reports", [jobs.agents_dir()],
                            ask_fn=lambda *_: {"text": "Verified fixture result"}, tick=0.05)
        with patch.object(desktop, "_engine", engine), patch.object(jobs, "_engine", agents):
            engine.start()
            try:
                win.center.planner.click()
                page = win.center.planner_page
                page.quick.setText("Nexus, remind me about my assignment tomorrow.")
                page.submit()
                assert page.table.rowCount() == 1 and page.selected()["text"] == "my assignment"
                page.buttons["Pause"].click()
                assert page.buttons["Resume"].isEnabled()
                page.buttons["Resume"].click()
                editor = Editor(page, None)
                editor.category.setCurrentText("Project")
                editor.progress.setValue(35)
                editor.title.setText("Programming")
                editor.save()
                page.refresh()
                assert "35%" in page.reports[0].toPlainText()
                page.close()
                if QSystemTrayIcon.isSystemTrayAvailable():
                    win.center.hide_to_tray()
                    assert win.center.tray.isVisible()
                    print("Native system tray active")
                else:
                    win.hide()
                    print("Offscreen platform, using hidden window")
                assert not win.isVisible()
                notices = []
                win._notice_sig.connect(lambda *args: notices.append(args))
                engine.add("Test", "planner", "Local test", trigger={"type": "time",
                           "rule": {"type": "once", "at_ts": time.time() + 0.25}},
                           options={"category": "reminder", "state": "active"})
                job = agents.start("Prepare draft", deliver="silent")
                QTest.qWait(1400)
                assert len(notices) == 1 and not win.isVisible()
                assert agents.get(job["id"])["status"] == "done"
                win.center.restore()
                assert win.isVisible()
                print("PASS: native planner, edits, background alert and agent while hidden, restore")
            finally:
                engine.shutdown()
                agents.shutdown(2)
                win.close()


if __name__ == "__main__":
    main()
