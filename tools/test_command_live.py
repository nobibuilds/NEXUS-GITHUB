"""Opt-in Windows test. Uses one disposable saved document and no global input."""
import time
import uuid
from unittest.mock import patch
from core import command_scope, confirm, screenview
from tools import test_operator


def smoke():
    import win32gui as gui
    import psutil
    from actions import notepad_document as note
    if any(p.info["name"].lower() == "notepad.exe" for p in psutil.process_iter(["name"]) if p.info["name"]):
        raise RuntimeError("Notepad is already in use. Skipping the interactive fixture.")
    foreground = screenview._foreground
    case = test_operator.OperatorTests()
    blank = []
    gui_targets = []
    token = "NexusFixture" + uuid.uuid4().hex
    try:
        case.setUp()
        case.enterContext(patch.object(screenview, '_foreground', foreground))
        with patch.object(confirm, "request", side_effect=AssertionError("redundant prompt")) as banner:
            text = "Open Notepad, type Hello and save the document as " + token + ".txt"
            with command_scope.bind(command_scope.issue(text, "operator")):
                tid = case.queue(text)
            task = case.finish(tid)
            print(task["status"], task["error"], task["result"])
            assert (case.path/"out"/(token+".txt")).read_bytes() == b"Hello"
            assert task["status"] == "done"
            banner.assert_not_called()
            print("PASS saved and verified Notepad without any confirmation")
            gui_name = token + " GUI ü.txt"
            text = "GUI only: Open Notepad, type 'NEXUS Operator is working' and save it as " + gui_name
            from core import saving
            write = note.type_blank
            def track_gui(target, value):
                gui_targets.append((target, value))
                return write(target, value)
            with patch.object(saving,"create_new",side_effect=AssertionError("GUI only")), patch.object(note,"type_blank",track_gui):
                with command_scope.bind(command_scope.issue(text, "operator")):
                    tid = case.queue(text)
                task = case.finish(tid)
            print(task["status"], task["error"], task["result"])
            assert task["status"] == "done"
            assert (case.path/"out"/gui_name).read_text(encoding="utf-8-sig") == "NEXUS Operator is working"
            banner.assert_not_called()
            print("PASS real Save As and exact Unicode destination")
            write = note.type_blank
            def capture(target, text):
                blank.append(target)
                return write(target, text)
            with patch.object(note, "type_blank", capture):
                text = "Open Notepad and type " + token
                with command_scope.bind(command_scope.issue(text, "desktop")):
                    tid = case.queue(text)
                task = case.finish(tid)
                print(task["status"], task["error"], task["result"])
                assert task["status"] == "done"
                banner.assert_not_called()
                print("PASS literal text read-back without any confirmation")
    finally:
        for target, value in gui_targets:
            import win32process
            h = target[3]
            if not gui.IsWindow(h) or win32process.GetWindowThreadProcessId(h)[1] != target[2]:
                continue
            if token in gui.GetWindowText(h):
                continue
            def cancel_fixture(d, _):
                if (gui.GetClassName(d) == "#32770" and gui.GetWindow(d,4) == h
                        and gui.GetWindowText(d) == "Save As"):
                    gui.PostMessage(d,16,0,0)
                return True
            gui.EnumWindows(cancel_fixture,None)
            for _ in range(25):
                if gui.IsWindowEnabled(h):
                    break
                time.sleep(.05)
            handle = note.editor((target[0],gui.GetWindowText(h),target[2],h),foreground=False)
            if handle and note._read(handle) == value:
                note._message(handle,0xC7)
                if not note._read(handle):
                    note._message(handle,0xB9,0)
                    gui.PostMessage(h,16,0,0)
        if blank:
            name, _, pid, hwnd = blank[0]
            current = (name, gui.GetWindowText(hwnd), pid, hwnd)
            handle = note.editor(current, foreground=False)
            if handle and note._read(handle) == token:
                note._message(handle, 0xC7)  # undo our fixture text
                if not note._read(handle):
                    note._message(handle, 0xB9, 0)
                    gui.PostMessage(hwnd, 16, 0, 0)
        def close_fixture(hwnd, _):
            if gui.GetClassName(hwnd).lower() == "notepad" and token in gui.GetWindowText(hwnd):
                gui.PostMessage(hwnd, 16, 0, 0)
            return True
        gui.EnumWindows(close_fixture, None)
        time.sleep(.4)
        case.doCleanups()


if __name__ == "__main__":
    smoke()
