"""Opt-in Windows smoke test. Only touches its own disposable native window."""
import os
import sys
import time
import subprocess
import uuid
from pathlib import Path

def fixture(title):
    import win32gui as gui
    import win32con as c
    def handler(hwnd, msg, wp, lp):
        if msg == c.WM_COMMAND and wp == 102:
            gui.SetWindowText(status, "Fixture accepted")
            return 0
        if msg in (c.WM_CLOSE, c.WM_DESTROY):
            gui.PostQuitMessage(0)
            return 0
        return gui.DefWindowProc(hwnd, msg, wp, lp)
    wc = gui.WNDCLASS()
    wc.lpszClassName = title
    wc.lpfnWndProc = handler
    wc.hInstance = gui.GetModuleHandle(None)
    gui.RegisterClass(wc)
    root = gui.CreateWindow(title, title, c.WS_OVERLAPPEDWINDOW, 150, 160, 520, 270, 0, 0, wc.hInstance, None)
    def child(cls, text, y, ident):
        return gui.CreateWindow(cls, text, c.WS_CHILD | c.WS_VISIBLE | c.WS_TABSTOP, 20, y, 300, 30, root, ident, wc.hInstance, None)
    child("STATIC", "Fixture field", 10, 100)
    child("EDIT", "", 50, 101)
    child("BUTTON", "Fixture apply", 90, 102)
    status = child("STATIC", "Waiting", 130, 103)
    gui.ShowWindow(root, c.SW_SHOW)
    try:
        gui.SetForegroundWindow(root)
    except gui.error:
        pass
    gui.PumpMessages()


def smoke():
    import win32gui
    from unittest.mock import patch
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from core import screenview, desktop_session, outcome
    from actions import desktop_context as tool
    title = "NexusFixture" + uuid.uuid4().hex
    proc = subprocess.Popen([sys.executable, __file__, title], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(60):
            hwnd = win32gui.FindWindow(title, title)
            if hwnd:
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except win32gui.error:
                    pass
                time.sleep(.35)
                break
            time.sleep(.1)
        import win32process
        assert hwnd
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        import psutil
        # The Windows venv launcher delegates to a child interpreter.
        assert pid == proc.pid or pid in {child.pid for child in psutil.Process(proc.pid).children(recursive=True)}
        if win32gui.GetForegroundWindow() != hwnd:
            # Windows may decline the initial foreground request on a busy desktop.
            import win32con
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(.35)
        desktop_session.grant("screen", True)
        original = screenview.is_own_pid
        with patch.object(screenview, "is_own_pid", lambda candidate: False if candidate == pid else original(candidate)):
            for args in [dict(action="active"), dict(action="read"),
                         dict(action="set_value", label="Fixture field", role="Edit", value="checked"),
                         dict(action="invoke", label="Fixture apply", expected_text="Fixture accepted")]:
                assert screenview._foreground()[2:] == (pid, hwnd), (screenview._foreground()[2:],proc.pid,hwnd,proc.poll())
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(1) as executor:
                    result = executor.submit(tool.execute, args).result(timeout=10)
                print(result.splitlines()[0])
                assert outcome.verified(result)
                if args["action"] == "read":
                    assert "Fixture apply" in result
                if args["action"] == "set_value":
                    assert win32gui.SendMessage(win32gui.GetDlgItem(hwnd, 101), 14, 0, 0) == 7
        import win32con as c
        assert win32gui.GetForegroundWindow() == hwnd
        field, button, status = [win32gui.GetDlgItem(hwnd, i) for i in (101, 102, 103)]
        assert all(win32process.GetWindowThreadProcessId(h)[1] == pid for h in (field, button, status))
        send = win32gui.SendMessage
        send(field, c.WM_CHAR, ord("X"), 1)
        assert send(field, c.WM_GETTEXTLENGTH, 0, 0) == 8
        send(status, c.WM_SETTEXT, 0, "Waiting")
        assert win32gui.GetWindowText(status) == "Waiting"
        send(button, c.WM_LBUTTONDOWN, c.MK_LBUTTON, 655370)
        send(button, c.WM_LBUTTONUP, 0, 655370)
        assert win32gui.GetWindowText(status) == "Fixture accepted"
        print("Verified targeted character and mouse messages")
    finally:
        desktop_session.grant("screen", False)
        if hwnd and win32gui.IsWindow(hwnd) and win32gui.GetClassName(hwnd) == title:
            win32gui.PostMessage(hwnd, 16, 0, 0)
        proc.wait(timeout=5)


if __name__ == "__main__" and os.name == "nt":
    if len(sys.argv) == 2:
        fixture(sys.argv[1])
    else:
        smoke()
