"""Windows integration run. Opens Calculator, a disposable Chrome profile and a temporary Notepad file."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import time


def main():
    import psutil
    import win32gui
    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtWidgets import QApplication
    from main import JarvisLive, TOOL_DECLARATIONS, discover_actions, discover_plugins
    from core import command_scope, execution, confirm, screenview
    from gui.operator_page import Highlight
    from core.tasks import desktop
    from core.tasks.engine import TaskEngine
    from actions import operator_output, browser_control as bc

    class Bridge(QObject):
        highlight_target = pyqtSignal(object)
        def write_log(self, text):
            if text.startswith("ERR:"):
                print(text)

    app = QApplication.instance() or QApplication([])
    highlight = Highlight()
    live = object.__new__(JarvisLive)
    live.ui = Bridge()
    live.ui.highlight_target.connect(highlight.mark)
    live.ui.highlight_target = live.ui.highlight_target.emit
    live._loop = live.session = None
    live._wake_enabled = False
    live.ui.run_tool = live._run_tool_for_plugin
    base = Path(__file__).resolve().parents[1]
    reserved = {t["name"] for t in TOOL_DECLARATIONS}
    live._action_registry = discover_actions(base/"actions",reserved,logger=lambda s:None)
    live._plugin_registry = discover_plugins(base/"plugins",reserved|live._action_registry.names(),logger=lambda s:None)
    proc = psutil.Process()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        execution.set_log_path(root/"audit.jsonl")
        eng = TaskEngine(root/"tasks",root/"reports",[desktop.agents_dir()],autostart=False)

        def run(goal, expected):
            ids = {row["id"] for row in eng.store.all()}
            start = time.perf_counter()
            scope_start = time.process_time()
            command_scope.typed(goal,live._on_text_command)
            tid, = [r["id"] for r in eng.store.all() if r["id"] not in ids]
            eng._dispatch()
            while eng._workers[tid].is_alive():
                assert time.perf_counter()-start < 45, "worker deadline"
                app.processEvents()
                time.sleep(.01)
            task = eng.get(tid)
            rows = task["op_state"]["attempts"]
            print([(r["action"],r["status"],r["ms"],r["evidence"][:75]) for r in rows],
                  "wall ms",round(1000*(time.perf_counter()-start)),
                  "cpu ms",round(1000*(time.process_time()-scope_start)),
                  "rss MiB",round(proc.memory_info().rss/2**20))
            assert task["status"]=="done",task.get("error")
            assert all(r["verified"] for r in rows)
            assert [r["action"] for r in rows]==expected
            return rows
        with (patch.object(desktop,"ensure",return_value=eng),
              patch.object(operator_output,"folder",return_value=root),
              patch.object(bc,"_real_profile_dir",return_value=str(root/"chrome")),
              patch.object(Path,"home",return_value=root),
              patch.object(bc,"_detect_default_browser",return_value="chrome"),
              patch.object(confirm,"request",side_effect=AssertionError("unexpected confirmation")) as prompts):
            try:
                run("Highlight Calculator's number 7 button without clicking it.",["digit"])
                result=run("Use Calculator to multiply 847 by 329 and verify the displayed result is 278663.",["calculate"])
                assert "278663" in result[0]["evidence"]
                run("Navigate to about:blank",["visit"])
                run("Open Chrome Settings",["settings"])
                run("Focus Calculator then list windows then check cpu",["focus","windows","metrics"])
                run("Calculator kholo",["open"])
                run("minimize it",["minimize"])
                run("اسے restore کرو",["restore"])
                run('Open Notepad, type "NEXUS Operator is working" and save it as a new disposable text file.',["notepad"])
                path, = root.glob("Note-*.txt")
                assert path.read_text(encoding="utf-8-sig")=="NEXUS Operator is working"
                process,title,pid,hwnd=screenview._foreground()
                if process.lower()=="notepad.exe" and path.stem in title and win32gui.IsWindow(hwnd):
                    win32gui.PostMessage(hwnd,16,0,0)
                prompts.assert_not_called()
                print("All verified. Approval requests",prompts.call_count)
            finally:
                print(bc._registry.close_all())
                eng.shutdown(2)
                execution.set_log_path(None)


if __name__=="__main__":
    assert os.name=="nt" and os.environ.get("QT_QPA_PLATFORM","windows")=="windows"
    main()
