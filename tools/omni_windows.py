"""Opt-in native foreground tests. No external model or credentials."""
import os
from pathlib import Path
import subprocess
import time
import tempfile
from unittest.mock import patch
from core import desktop_session as session, screenview, appidentity, outcome, command_scope
from core.omnivision import engine
from core.omni_tools import table
from tools.test_operator import Player


def mission(player,folder,goal):
    from core.tasks.engine import TaskEngine
    from core.tasks import desktop
    from core.operator_missions import submit
    from core import confirm, execution
    eng = TaskEngine(folder/"tasks",folder/"reports",[desktop.agents_dir()],autostart=False)
    execution.set_log_path(folder/"exec.jsonl")
    try:
        with command_scope.bind(command_scope.issue(goal,"operator")):
            tid = submit(goal,player,engine=eng)["id"]
        # Simulated local approval only inside this disposable test process.
        with patch.object(confirm,"_show_cb",lambda *_:confirm.resolve(True)):
            eng._dispatch()
            eng._workers[tid].join(20)
        task = eng.get(tid)
        print("Operator",task["status"],task.get("error"),[(a["action"],a["status"]) for a in task["op_state"]["attempts"]])
        assert task["status"]=="done",task.get("error")
    finally:
        eng.shutdown(2)
        execution.set_log_path(None)


def fixture(player, folder):
    import win32gui, win32api
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtTest import QTest
    from gui.operator_page import Highlight
    qt = QApplication.instance() or QApplication([])
    proc = subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-File",
                             str(Path(__file__).with_name("omni_fixture.ps1"))],
                            creationflags=subprocess.CREATE_NO_WINDOW)
    h = None
    try:
        for _ in range(100):
            latest = win32gui.FindWindow(None,"NEXUS test surface "+str(proc.pid))
            if latest and win32gui.IsWindowVisible(latest):
                h = latest
                break
            time.sleep(.1)
        assert h
        appidentity.raise_hwnd(h)
        assert screenview._foreground()[3]==h
        session.grant("screen",True)
        def capture_fixture():
            for attempt in range(3):
                appidentity.raise_hwnd(h)
                try:
                    return engine.observe(pixels=True,ocr=True)
                except RuntimeError as exc:
                    if "lost focus" not in str(exc) or attempt==2:
                        raise
                    print("Fixture focus changed, reacquiring test window")
        start = time.perf_counter()
        s = capture_fixture()
        print("OCR+UIA ms",round(1000*(time.perf_counter()-start)),[(e.source,e.text) for e in s.items if e.text])
        target = s.unique("Calibrate")
        from PIL import ImageGrab
        with patch.object(ImageGrab,"grab",side_effect=OSError("simulated missing frame")):
            recovered = capture_fixture()
            print("Fallback OCR",[e.text for e in recovered.items if e.source=="ocr"])
            assert any(e.source=="ocr" and e.text=="Calibrate" for e in recovered.items)
        from gui.omnivision_page import OmnivisionPage
        page = OmnivisionPage(None)
        page.mode.setCurrentText("Live")
        page.begin()
        assert page.badge.isVisible() and engine.live
        page.capture.stop()
        appidentity.raise_hwnd(h)
        page.scan()
        for _ in range(160):
            QTest.qWait(50)
            if not page.busy:
                break
        assert page.tree.topLevelItemCount() and not page.preview.pixmap().isNull(),page.status.text()
        page.pause()
        assert not engine.live and not page.badge.isVisible() and not engine.latest
        print("Qt Live indicator, preview worker and pause verified")
        appidentity.raise_hwnd(h)
        assert "invoke" in target.actions and s.preview
        overlay = Highlight()
        overlay.mark(target.rect)
        QTest.qWait(150)
        assert overlay.isVisible()
        l,t,r,b = win32gui.GetWindowRect(int(overlay.winId()))
        print("Overlay", (l,t,r-l,b-t),target.rect)
        assert max(abs(x-y) for x,y in zip((l,t,r-l,b-t),target.rect))<=2
        overlay.hide()
        x,y,r,b = win32gui.GetWindowRect(h)
        win32gui.MoveWindow(h,x+48,y,r-x,b-y,True)
        appidentity.raise_hwnd(h)
        assert screenview._foreground()[3]==h
        after = engine.observe()
        assert after.unique("Calibrate").uid!=target.uid
        print("Window move invalidated identifier")
        print("Table",repr(table(after)))
        from actions import desktop_context,operator_output
        from core.omni_tools import point
        old = win32gui.GetCursorPos()
        try:
            e = after.unique("Calibrate")
            win32api.SetCursorPos((e.rect[0]+20,e.rect[1]+14))
            assert point()[1].text=="Calibrate"
            print("Cursor target verified")
        finally:
            win32api.SetCursorPos(old)
        appidentity.raise_hwnd(h)
        assert screenview._foreground()[3]==h
        with patch.object(operator_output,"folder",return_value=folder):
            mission(player,folder,"Extract this table to Test.xlsx")
        from openpyxl import load_workbook
        assert list(load_workbook(folder/"Test.xlsx").active.values)==[("Sample","Count"),("Blue","17"),("Red","26")]
        print("Visible grid verified in Excel")
        appidentity.raise_hwnd(h)
        mission(player,folder,"click Calibrate expecting Aligned")
        (folder/"main.py").write_text("def answer()\n    return 42\n")
        (folder/"test_answer.py").write_text("import unittest\nfrom main import answer\nclass Case(unittest.TestCase):\n    def test_answer(self): self.assertEqual(answer(),42)\n")
        session.grant("files",True)
        appidentity.raise_hwnd(h)
        mission(player,folder,"repair visible error in main.py under "+str(folder.resolve())+" and run tests")
        assert (folder/"main.py").read_text().startswith("def answer():")
        session.grant("files",False)
        appidentity.raise_hwnd(h)
        assert screenview._foreground()[3]==h
        engine.exclusions = frozenset({s.target[0].casefold()})
        try:
            engine.observe()
            raise AssertionError("exclusion ignored")
        except PermissionError:
            print("Exclusion enforced")
    finally:
        session.grant("screen",False)
        if h and win32gui.IsWindow(h):
            win32gui.PostMessage(h,16,0,0)
        proc.wait(timeout=80)


def main():
    assert os.name=="nt" and os.environ.get("QT_QPA_PLATFORM","windows")=="windows"
    player = Player()
    with tempfile.TemporaryDirectory() as tmp:
        from core import omnivision
        original = omnivision.foreground
        def own_fixture():
            state = original()
            if not state[0][1].startswith("NEXUS test surface "):
                raise RuntimeError("Fixture lost focus")
            return state
        with patch.object(omnivision,"foreground",own_fixture):
            fixture(player,Path(tmp))


if __name__=="__main__":
    main()
