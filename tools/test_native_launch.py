"""Windows opt-in live application check. Close only our own new Character Map window."""
import os
import shutil
import time
import tempfile
from pathlib import Path
from unittest.mock import patch

import psutil
import win32gui
import win32process
import win32con
from actions import open_app
from core import outcome
from memory import config_manager


def run():
    binary = Path(os.environ["SystemRoot"]) / "System32" / "charmap.exe"
    if not binary.exists() or Path(shutil.which("charmap.exe") or "") != binary:
        raise RuntimeError("No trusted Character Map on PATH")
    if any(p.info["name"]=="charmap.exe" for p in psutil.process_iter(["name"])):
        raise RuntimeError("Character Map already running")
    mine = psutil.Process()
    windows = []
    def collect(hwnd, pid):
        if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
            windows.append(hwnd)
    try:
        result = open_app.open_app({"app_name":"charmap.exe"})
        for _ in range(60):
            for proc in mine.children():
                if proc.name().lower() == "charmap.exe" and Path(proc.exe()) == binary:
                    win32gui.EnumWindows(collect, proc.pid)
            if windows:
                break
            time.sleep(.1)
        assert windows and outcome.verified(result), result
        print("PASS open_app verified a new Character Map process and Win32 confirmed a visible child window")
    finally:
        for hwnd in windows:
            if win32gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in {
                proc.pid for proc in mine.children() if proc.name().lower()=="charmap.exe"}:
                win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
        for _ in range(30):
            if not any(win32gui.IsWindow(hwnd) for hwnd in windows):
                break
            time.sleep(.1)
        assert not any(win32gui.IsWindow(hwnd) for hwnd in windows)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp, patch.multiple(
        config_manager, CONFIG_DIR=Path(temp), CONFIG_FILE=Path(temp)/"cfg.json"):
        run()
