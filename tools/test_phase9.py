"""Exercise the desktop shell against isolated settings, memory and offline engines."""
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QPushButton, QMessageBox, QCheckBox
from core.routines import desktop
from core.routines.engine import RoutineEngine
from core.tasks import desktop as jobs, TaskEngine
from gui.experience import PAGES
from memory import config_manager as cfg, memory_manager
from ui import JarvisUI


def click(page, name):
    btn = next(b for b in page.findChildren(QPushButton) if b.text()==name)
    assert btn.isEnabled() and btn.isVisible(), name
    btn.click()
    QTest.qWait(55)


@patch("gui.voicelock_page.maybe_first_run", new=lambda win: False)
def test_shell(root):
    cfg.update_config(os_system="windows", local_only=True, desktop_sounds={k:False for k in
                      ("Startup","Errors","Wake word","Notifications","Task completion")})
    ui = JarvisUI("face.png")
    w = ui._win
    c = w.center
    shell = c.experience
    w.resize(1110,710)
    host = desktop.CallbackHost(lambda:False,lambda:0,None,None,None,ui.write_log,ui)
    host.monitor = Mock()
    planner = RoutineEngine(root/"test.json",host,autostart=False)
    agents = TaskEngine(root/"tasks",root/"reports",[jobs.agents_dir()],autostart=False)
    with patch.object(desktop,"_engine",planner), patch.object(jobs,"_engine",agents):
        QTest.qWait(150)
        w.activateWindow()
        QTest.qWait(150)
        QTest.keyClick(w,Qt.Key.Key_D,Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(60)
        assert c.demo.menu().isVisible()
        c.demo.menu().close()
        entries = [a for a in c.demo.menu().actions() if not a.isSeparator()]
        assert len(entries) == 11
        for item, route in zip(entries, "home vision memory tasks monitor logs compact settings chat vision agents".split()):
            item.trigger()
            QTest.qWait(80)
            assert c.compact if route == "compact" else shell.route == route and not c.compact
            assert w._cam_stop.is_set()
        print("Demo navigation passed")
        inspected = set()
        unbound = set()
        for key in PAGES:
            shell.nav[key].click()
            QTest.qWait(185)
            assert shell.route==key and shell.nav[key].isChecked()
            if key in shell.views:
                page,scroll = shell.views[key]
                assert page.isVisible() and scroll.isVisible() and not page.isWindow(), key
                assert not page.window() is page
            for button in w.findChildren(QPushButton):
                if button.isVisible() and button.isEnabled():
                    inspected.add(button)
                    if not button.menu() and not any(button.receivers(signal) for signal in
                            (button.clicked,button.pressed,button.released,button.toggled)):
                        unbound.add((key, button.text(), button.toolTip()))
            from tools.test_branding import OLD
            from PyQt6.QtWidgets import QWidget, QLabel
            for control in w.findChildren(QWidget):
                if not control.isVisible():
                    continue
                values = [control.toolTip(), control.accessibleName(), control.windowTitle()]
                if isinstance(control, (QLabel, QPushButton)):
                    values.append(control.text())
                assert not any(OLD.search(v) for v in values), (key,control.objectName())
            print("Page",key,"OK")
        print("Inspected", len(inspected), "enabled visible buttons. No signal or menu:",sorted(unbound))
        assert not unbound, unbound
        shell.go("home")
        w.activateWindow()
        QTest.qWait(200)
        QTest.keyClick(w,Qt.Key.Key_7,Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(50)
        assert shell.route=="monitor"
        QTest.keyClick(w,Qt.Key.Key_K,Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(80)
        assert shell.route=="home"
        ui.on_text_command = Mock()
        ui.on_interrupt = Mock()
        ui.set_connected(True)
        c.stop.click()
        ui.on_interrupt.assert_called_once()
        c.command.setText("Show code")
        c.send_button.click()
        def stream():
            ui.stream_reply("Partial answer")
            ui.execution_detail("system_status","executing","Checking")
        t=threading.Thread(target=stream)
        t.start()
        t.join()
        chat = c.transcript
        for _ in range(50):
            QTest.qWait(10)
            if chat.stream.toPlainText()=="Partial answer":
                break
        assert chat.stream.toPlainText()=="Partial answer"
        ui.stream_reply("")
        ui.write_log("NEXUS: **Result**\n\n```python\ndef sample():\n    return 42\n```")
        ui.execution_detail("system_status","done","Verified by tool")
        QTest.qWait(100)
        assert not chat.stream.isVisible()
        assert "Result" in c.chat.toPlainText() and "**" not in c.chat.toPlainText()
        code=c.chat.document().find("def sample").block()
        assert code.isValid() and code.layout().formats(), "syntax highlighting"
        assert chat.tools.topLevelItemCount()==1
        entry=chat.tools.topLevelItem(0)
        entry.setExpanded(True)
        assert entry.childCount()==2 and "Verified" in entry.child(1).text(0)
        QTest.keyClick(w,Qt.Key.Key_F,Qt.KeyboardModifier.ControlModifier)
        assert shell.route=="chat"
        chat.search.setText("sample")
        QTest.qWait(170)
        assert "Show code" not in c.chat.toPlainText()
        with patch("gui.transcript.QApplication.clipboard") as clipboard:
            chat.copy.click()
            assert "sample" in clipboard.return_value.setText.call_args.args[0]
        chat.search.clear()
        with patch.object(QMessageBox,"exec") as asked:
            chat.retry.click()
            QTest.qWait(40)
            asked.assert_not_called()
            assert ui.on_text_command.call_count==2
            ui.on_text_command.assert_called_with("Show code")
        f=root/"example.py"
        f.write_text("print(1)")
        from PyQt6.QtWidgets import QMenu
        with patch.object(QMenu,"exec",lambda menu,*args:menu.actions()[0]), patch.object(
                QFileDialog,"getOpenFileName",return_value=(str(f),"")):
            c.attach.click()
            assert ui.current_file==str(f)
            c.attachment.click()
            assert not ui.current_file
        with patch.object(QMenu,"exec",lambda menu,*args:menu.actions()[1]), patch.object(
                QFileDialog,"getExistingDirectory",return_value=str(root)):
            c.attach.click()
            assert ui.current_file==str(root)
            c.attachment.click()
        shell.go("agents")
        page=shell.views["agents"][0]
        page.request.setText("Review fixture")
        click(page,"Queue task")
        click(page,"Pause")
        click(page,"Resume")
        click(page,"Cancel task")
        assert page.selected()["status"]=="cancelled"
        shell.go("memory")
        assert not page.timer.isActive()
        page=shell.views["memory"][0]
        click(page,"New")
        page.key.setText("test")
        page.detail.setPlainText("fixture")
        click(page,"Save")
        page.query.setText("fixture")
        assert page.rows.count()==1
        page.rows.setCurrentRow(0)
        with patch.object(QFileDialog,"getSaveFileName",return_value=(str(root/"export.json"),"")):
            click(page,"Export JSON")
            assert (root/"export.json").exists()
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
            click(page,"Delete")
            assert page.rows.count()==0
        shell.go("monitor")
        c.refresh()
        assert shell.traces["cpu"][1].values
        c.sharing["files"].click()
        assert c.privacy.isVisible()
        c.sharing["files"].click()
        shell.go("logs")
        shell.query.setText("files sharing")
        assert shell.logs.topLevelItemCount()>=2
        shell.go("settings")
        page=shell.views["settings"][0]
        shell.motion.setCurrentIndex(2)
        assert not c.reactor.timer.isActive()
        for name in ["Ion blue","Ultraviolet","Polar cyan"]:
            click(page,name)
        for name in ["Appearance","Audio devices","Engine and providers","Assistant identity","Plugins"]:
            click(page,name)
            assert any(o.isVisible() for o in w._popups()), name
            w._close_popups()
            QTest.qWait(80)
        with patch.object(QMessageBox,"about") as about:
            click(page,"About NEXUS")
            about.assert_called_once()
        shell.motion.setCurrentIndex(0)
        for box in page.findChildren(QCheckBox):
            if box.isEnabled():
                with patch.object(shell.sounds,"play"):
                    box.click()
                    box.click()
        with patch.object(shell.sounds,"play") as cue:
            ui.write_log("SYS: Awake — wake word.")
            ui.write_log("SYS: Background task finished — Review")
            ui.write_log("ERR: Fixture")
            ui.notify_local("Test","Local",False)
            QTest.qWait(100)
            assert {"Wake word","Task completion","Errors","Notifications"} <= {v.args[0] for v in cue.call_args_list}
        import wave
        with patch("PyQt6.QtMultimedia.QSoundEffect") as effect, patch.object(shell.sounds,"available",True):
            for key in shell.sounds.tones:
                shell.sounds.last.clear()
                shell.sounds.enabled[key] = True
                shell.sounds.play(key)
                shell.sounds.play(key)
                audio = Path(shell.sounds.directory.name) / (key+".wav")
                with wave.open(str(audio),"rb") as f:
                    assert f.getframerate()==44100 and any(f.readframes(f.getnframes()))
            assert effect.return_value.play.call_count==5
            shell.sounds.effects.clear()
            shell.sounds.directory.cleanup()
        if c.to_tray.isEnabled():
            shell.set_minimize(True)
            w.showMinimized()
            QTest.qWait(300)
            assert w.isHidden() and c.tray.isVisible() and not c.reactor.timer.isActive()
            print("Minimize to tray passed")
        hotkey = threading.Thread(target=shell.hotkey.set_held,args=(True,))
        hotkey.start()
        hotkey.join()
        QTest.qWait(230)
        assert w.isVisible() and not w.isMinimized()
        shell.hotkey.set_held(False)
        assert shell.route=="home"
        for key in PAGES:
            w.resize(600,510)
            shell.go(key)
            QTest.qWait(40)
            assert w.width()<=650, (key,w.width())
        w.close()
    print("PASS: navigation, signals, Markdown, tools, search, copy, retry, attachment, settings, agents, memory, logs, audio dispatch and scaling")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)
        with patch.object(cfg,"CONFIG_DIR",path), patch.object(cfg,"CONFIG_FILE",path/"cfg.json"), patch.object(
                memory_manager,"MEMORY_PATH",path/"facts.json"):
            test_shell(path)
