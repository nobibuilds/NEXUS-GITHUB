"""Exercise the real Qt facade and window. No live account or hardware inputs."""
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QThread, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
from memory import config_manager as cfg
from gui.nexus_reactor import NexusReactor
from ui import JarvisUI


def main():
    deliveries = []
    def observe(fn):
        def slot(self, *args):
            deliveries.append(QThread.currentThread() is QApplication.instance().thread())
            return fn(self, *args)
        return slot
    with tempfile.TemporaryDirectory() as folder, patch.object(cfg, "CONFIG_DIR", Path(folder)), patch.object(
        cfg, "CONFIG_FILE", Path(folder) / "test.json"
    ), patch.object(NexusReactor, "set_level", observe(NexusReactor.set_level)), patch.object(
        NexusReactor, "playback", observe(NexusReactor.playback)
    ):
        cfg.update_config(os_system="windows", local_only=True, assistant_name="JARVIS")
        from gui import identity
        real_splash = identity.splash
        observed = []
        def capture_splash(app):
            view = real_splash(app)
            assert view.isVisible() and not view.pixmap().isNull()
            observed.append(view)
            return view
        with patch.object(identity,"splash",capture_splash):
            ui = JarvisUI("face.png")
        w = ui._win
        desk = w.center
        desk.experience.go("operator")
        QTest.qWait(100)
        page = desk.experience.views["operator"][0]
        page.refresh()
        assert page.isVisible() and page.goal.isEnabled()
        page.overlay.setChecked(True)
        ui.highlight_target((25, 25, 100, 36))
        QTest.qWait(50)
        assert page.highlight.isVisible()
        page.highlight.hide()
        page.overlay.setChecked(False)
        desk.experience.go("home")
        print("PASS Operator page and opt-in target overlay")
        QTest.qWait(80)
        assert observed and not observed[0].isVisible()
        assert desk.reactor.timer.isActive() and desk.reactor.started
        early = desk.reactor.grab().toImage()
        QTest.qWait(1000)
        final = desk.reactor.grab().toImage()
        assert early.size()==final.size() and early!=final and not desk.reactor.timer.isActive()
        print("PASS splash visible then closed, reactor frames changed and offline timer stopped")
        assert QApplication.instance() is ui._app and w.windowTitle().startswith("NEXUS")
        assert not w.windowIcon().isNull() and cfg.get_assistant_name() == "NEXUS"
        assert desk.reactor.state == "Offline" and not desk.command.isEnabled()
        assert desk.reactor.isVisible() and not w.hud._tmr.isActive()
        from core import branding
        from gui import hud
        from PyQt6.QtWidgets import QMessageBox
        assert desk.wordmark.text() == branding.WORDMARK
        assert desk.tray.toolTip().startswith(branding.NAME)
        with patch.object(QMessageBox, "about") as popup:
            desk.about()
            assert popup.call_args.args[-1] == branding.ABOUT
        desk.switch_page()
        w.resize(1550, 910)
        w.hud.hud_style = "deck"
        QTest.qWait(120)
        assert w.hud.isVisible()
        w.hud._boot_t0 = None
        drawn = []
        class Painter(hud.QPainter):
            def drawText(self,*args):
                if isinstance(args[-1],str) and len(args[-1]) == 1:
                    drawn.append(args[-1])
                return super().drawText(*args)
        with patch.object(hud, "QPainter", Painter):
            for connected, state, expected in [(False,"LISTENING","OFFLINE"), (True,"LISTENING","ONLINE"),
                                                (True,"ERROR","ERROR"),(False,"SLEEPING","OFFLINE")]:
                ui.set_connected(connected)
                ui.set_state(state)
                QTest.qWait(50)
                drawn.clear()
                frame = w.hud.grab()
                assert "NEXUS • "+expected in "".join(drawn), (w.hud.size(),drawn)
                assert w.hud.accessibleDescription() == "NEXUS • "+expected
                if os.getenv("NEXUS_HUD_CAPTURE"):
                    frame.save(str(Path(os.environ["NEXUS_HUD_CAPTURE"])/(expected+".png")))
        print("PASS rendered status, tray, wordmark and attribution")
        desk.switch_page()
        from PyQt6.QtWidgets import QPlainTextEdit
        from core import desktop_session
        assert not desk.sharing["files"].isChecked()
        desk.sharing["files"].click()
        desktop_session.capture("files")
        desk.sharing["files"].click()
        detail = "<b>literal text</b>\n" * 40
        worker = threading.Thread(target=ui.show_confirm, args=("Review this action", detail))
        worker.start()
        worker.join()
        QTest.qWait(80)
        review = w._confirm_overlay.findChild(QPlainTextEdit)
        assert review.isReadOnly() and review.toPlainText() == detail
        assert review.verticalScrollBar().maximum() > 0
        ui.hide_confirm()
        QTest.qWait(50)
        sent = []
        ui.on_text_command = lambda message: sent.append((message, threading.current_thread()))
        def drive():
            ui.set_connected(True)
            ui.set_state("LISTENING")
            ui.set_audio_level(.62)
            ui.write_log("You: Check the workspace")
            ui.write_log("NEXUS: Ready")
            ui.write_log("SYS: Local test event")
        worker = threading.Thread(target=drive)
        worker.start()
        worker.join()
        assert desk.reactor.state == "Offline"
        QTest.qWait(60)
        assert desk.reactor.state == "Listening" and desk.reactor.amplitude == .62
        assert "Ready" in desk.chat.toPlainText() and "Local test event" in desk.activity.toPlainText()
        desk.command.setText("status")
        QTest.mouseClick(desk.send_button, Qt.MouseButton.LeftButton)
        QTest.qWait(30)
        assert sent and sent[0][0] == "status" and sent[0][1] is not threading.main_thread()

        for raw, expected in (("SLEEPING", "Idle"), ("THINKING", "Thinking"), ("SPEAKING", "Speaking")):
            ui.set_state(raw)
            QTest.qWait(10)
            assert desk.reactor.state == expected
        at = time.time() + 1
        worker = threading.Thread(target=ui.push_visemes, args=([(0.85, .4, 0.)], .02, at))
        worker.start()
        worker.join()
        QTest.qWait(20)
        assert desk.reactor.output_frames
        desk.reactor.sample_playback(at + .01)
        assert desk.reactor.amplitude == .85 and deliveries and all(deliveries)
        ui.tool_active(True)
        assert desk.reactor.state == "Executing"
        ui.tool_active(False)
        desk._running_jobs = True
        ui.set_state("LISTENING")
        assert desk.reactor.state == "Executing"
        ui.set_state("SPEAKING")
        assert desk.reactor.state == "Speaking"
        desk._running_jobs = False
        desk.record("SYS: status=unverified action=open_app verified=false")
        assert desk.last_activity.text() == "Open app · unverified"
        ui.write_log("ERR: Test event")
        assert desk.reactor.state == "Error"
        ui.set_connected(False)
        assert desk.reactor.state == "Offline" and not desk.command.isEnabled()

        w._set_accent("#ad88ff")
        assert cfg.load_api_keys()["ui_color"] == "#ad88ff"
        desk.switch_page()
        QTest.qWait(180)
        assert w.hud.isVisible() and not desk.reactor.timer.isActive()
        desk.switch_page()
        QTest.qWait(180)
        assert desk.reactor.isVisible() and not w.hud._tmr.isActive()
        for width, height in [(600, 530), (1024, 690), (1280, 800)]:
            w.resize(width, height)
            QTest.qWait(25)
            for item in (desk.command, desk.send_button, desk.reactor):
                bounds = item.rect().translated(item.mapTo(w, item.rect().topLeft()))
                assert w.rect().contains(bounds), (item, w.size(), bounds)
        available = w.screen().availableGeometry()
        w.resize(min(940, available.width() - 30), min(650, available.height() - 30))
        QTest.qWait(20)
        from core.tasks.store import TaskStore
        from core.tasks import desktop
        from types import SimpleNamespace
        store = TaskStore(Path(folder) / "tasks")
        store.create({"id":"test1", "title":"Audit folder", "status":"running", "agent":"general"})
        engine = SimpleNamespace(store=store, agents=lambda: {"general":SimpleNamespace(title="General")})
        with patch.object(desktop, "engine", return_value=engine):
            desk.refresh()
            assert "Audit folder" in desk.tasks.toPlainText() and desk.values["Agent tasks"].text() == "1 running"
        with patch.object(w, "start_camera_stream") as start_camera:
            desk.cam.click()
            start_camera.assert_called_once()
        desk.mic.click()
        assert ui.muted and desk.mic.text() == "Unmute mic"
        desk.mic.click()
        from gui.look import LOOK
        with patch.dict(LOOK, {"motion":"off"}):
            desk.reactor.set_state("Thinking")
            assert not desk.reactor.timer.isActive()
        original_size = w.size()
        desk.toggle_compact()
        QTest.qWait(40)
        assert w.width() < 550 and w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        assert not desk.sidebar.isVisible() and desk.mode.isVisible()
        desk.toggle_compact()
        QTest.qWait(40)
        assert not desk.compact and w.size() == original_size
        w._toggle_fullscreen()
        assert w.isFullScreen()
        w._toggle_fullscreen()
        if QSystemTrayIcon.isSystemTrayAvailable():
            desk.hide_to_tray()
            assert w.isHidden() and desk.tray.isVisible() and not desk.reactor.timer.isActive()
            desk.restore()
            assert w.isVisible() and not desk.tray.isVisible()
            print("Tray hide/restore passed")
        else:
            assert not desk.to_tray.isEnabled() and desk.to_tray.toolTip()
            print("Tray unavailable; disabled control verified")
        desk.open_dialog(w._open_providers)
        assert any(o.isVisible() for o in w._popups())
        w.close()
        print("PASS: branding, commands, seven reactor states, audio delivery on Qt thread, playback timing, theme persistence, layouts, workspace and window modes")


if __name__ == "__main__":
    main()
