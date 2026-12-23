"""Bounded Windows Notepad input without global keystrokes or clipboard access."""
import subprocess
import re
import uuid
from pathlib import Path

from core import desktop_session as session, outcome, screenview, undo
from core.command_scope import note_request

NAME = "notepad_document"


def destination(requested):
    from actions.operator_output import folder
    from core import saving
    location = re.fullmatch(r"(?i)(?:my |the )?(desktop|downloads|documents)(?: folder)?", requested)
    if not requested or location:
        requested = "Note-" + uuid.uuid4().hex[:10] + ".txt"
        if location:
            requested += " on " + location[1]
    return saving.resolve(requested, folder, {".txt"}, add_txt=True)


def editor(target, *, foreground=True):
    import psutil
    import win32gui as gui
    import win32process
    name, title, pid, hwnd = target
    if not hwnd or name.casefold() != "notepad.exe" or screenview.is_own_pid(pid):
        return None
    import win32api
    exe = Path(psutil.Process(pid).exe())
    windows = Path(win32api.GetWindowsDirectory())
    packages = windows.parent/"Program Files"/"WindowsApps"
    if exe not in (windows/"notepad.exe", windows/"System32"/"notepad.exe") and not (
            exe.is_relative_to(packages) and exe.relative_to(packages).parts[0].lower().startswith("microsoft.windowsnotepad_")):
        return None
    if gui.GetClassName(hwnd).lower() != "notepad":
        return None
    found = []
    def visit(handle, _):
        if (gui.GetClassName(handle).casefold() in {"edit", "richeditd2dpt", "richedit50w"}
                and gui.IsWindowVisible(handle) and gui.IsWindowEnabled(handle)
                and not gui.GetWindowLong(handle, -16) & (0x20 | 0x800)
                and win32process.GetWindowThreadProcessId(handle)[1] == pid):
            found.append(handle)
        return True
    gui.EnumChildWindows(hwnd, visit, None)
    if len(found) != 1 or gui.GetWindowText(hwnd) != title or win32process.GetWindowThreadProcessId(hwnd)[1] != pid:
        return None
    return found[0] if not foreground or screenview._foreground() == target else None


def launched_window(process, path):
    import win32gui as gui
    import win32process
    matches = []
    def visit(hwnd, _):
        if (gui.GetClassName(hwnd).lower() == "notepad" and gui.IsWindowVisible(hwnd)
                and win32process.GetWindowThreadProcessId(hwnd)[1] == process.pid):
            title = gui.GetWindowText(hwnd)
            if not path or path.stem.casefold() in title.casefold():
                matches.append(("notepad.exe", title, process.pid, hwnd))
        return True
    gui.EnumWindows(visit, None)
    if len(matches) != 1 or process.poll() is not None:
        return None
    return matches[0]


def _message(handle, message, length=0, buffer=None):
    import ctypes as c
    from ctypes import wintypes as w
    result = c.c_size_t()
    send = c.WinDLL("user32", use_last_error=True).SendMessageTimeoutW
    send.argtypes = [w.HWND, w.UINT, c.c_size_t, c.c_void_p, w.UINT, w.UINT, c.POINTER(c.c_size_t)]
    if not send(handle, message, length, buffer, 2, 1200, c.byref(result)):
        raise OSError("Editor did not respond")
    return result.value


def _read(handle):
    import ctypes
    if _message(handle, 14) > 4096:
        raise ValueError("Existing document is not empty")
    buf = ctypes.create_unicode_buffer(4098)
    _message(handle, 13, len(buf), buf)
    return buf.value


def type_blank(target, text):
    import ctypes
    handle = editor(target)
    if not handle or _read(handle):
        return outcome.failed(NAME, "Select an empty Notepad document. Existing text was preserved.")
    session.check()
    if editor(target) != handle or _message(handle, 14):
        return outcome.failed(NAME, "Editor changed before input")
    # EM_REPLACESEL, undoable. No Enter, hotkeys, focus stealing or clipboard.
    _message(handle, 0xC2, 1, ctypes.create_unicode_buffer(text))
    session.check()
    after = screenview._foreground()
    if after[2:] == target[2:] and editor(after) == handle and _read(handle) == text:
        return outcome.done(NAME, verified=True, evidence="Notepad text read-back", pid=target[2])
    return outcome.unverified(NAME, "Check the editor before repeating input")


def _launch(path=None):
    import win32api
    import win32gui
    from core.saving import wait_until
    session.check()
    existing = set()
    win32gui.EnumWindows(lambda h, _: existing.add(h) or True, None)
    args = [str(Path(win32api.GetSystemDirectory())/"notepad.exe")]
    if path:
        args.append(str(path))
    try:
        process = subprocess.Popen(args)
    except FileNotFoundError:
        # Only retry when Windows reports that no process was started.
        session.check()
        args[0] = str(Path(win32api.GetWindowsDirectory())/"notepad.exe")
        process = subprocess.Popen(args)
    focused = False

    def observe():
        nonlocal focused
        target = launched_window(process, path)
        if target and not focused and screenview._foreground()[3] != target[3]:
            focused = True
            try:
                win32gui.SetForegroundWindow(target[3])
            except win32gui.error:
                win32gui.ShowWindow(target[3], 6)
                win32gui.ShowWindow(target[3], 9)
            return None
        if not target:
            # Windows 11 may transfer the launch to a packaged app process.
            target = screenview._foreground()
            if path and path.stem.casefold() not in target[1].casefold():
                return None
            if not path and target[3] in existing:
                return None
        handle = editor(target, foreground=not path)
        if handle:
            return target, handle
    return wait_until(observe, 8, "Notepad did not expose a verified editor window")


def execute(parameters, player=None):
    from core import saving
    from core.command_scope import save_mode
    from actions.file_controller import _undo_create
    path = requested = None
    stage = "parse"
    partial = False
    strategy = "native"
    reuse = False
    try:
        import pythoncom
        objective = parameters["objective"]
        text, requested = note_request(objective)
        _, mode = save_mode(objective)
        strategy = mode
        session.check()
        if requested is not None:
            stage = "resolve"
            path = destination(requested)
            stage = "check_destination"
            try:
                saving.available(path)
            except FileExistsError:
                # Repeated identical saves satisfy the requested postcondition
                # without overwriting anything or taking ownership for undo.
                if mode != "native" or not saving.identical(path, text.encode()):
                    raise
                reuse = True
            if mode != "gui_only":
                stage = "mkdir"
                path.parent.mkdir(parents=True, exist_ok=True)
            elif not path.parent.is_dir():
                raise saving.SaveError("missing_folder", "GUI-only save requires an existing destination folder")

        def verified_content(p):
            if p.read_bytes().decode("utf-8-sig") != text:
                raise saving.SaveError("mismatch", "File contents differ from the requested text")
            return True

        def remember():
            undo.push_undo("Created " + path.name, _undo_create(path))

        def native():
            nonlocal stage, partial, strategy
            strategy = "native" if mode == "native" else "native_fallback"
            stage = "create_file"
            if reuse:
                strategy = "existing_identical"
            else:
                saving.create_new(path, text.encode("utf-8"))
                remember()
            partial = True
            stage = "launch"
            target, handle = _launch(path)
            stage = "verify_editor"
            def observed():
                return editor(target, foreground=False) == handle and _read(handle) == text
            saving.wait_until(observed, 2, "Editor text could not be verified")
            verified_content(path)
            return target[2]

        def gui():
            nonlocal stage, partial, strategy
            from core import save_dialog
            strategy = "gui"
            stage = "launch"
            target, handle = _launch()
            stage = "identify_save_command"
            pythoncom.CoInitialize()
            try:
                open_dialog = save_dialog.save_command(target) if path else None
                stage = "type"
                result = type_blank(target, text)
                if not outcome.verified(result):
                    partial = outcome.fields(result).get("status") == "unverified"
                    raise saving.SaveError("focus", outcome.fields(result).get("reason", "Input was not verified"))
                partial = True
                if path:
                    stage = "save_as"
                    if _read(handle) != text:
                        raise saving.SaveError("mismatch", "Editor changed before saving")
                    save_dialog.save_as(target, path, open_dialog, verified_content, player)
                    remember()
                    stage = "verify_editor"
                    after = screenview._foreground()
                    if after[2:] != target[2:] or editor(after) != handle or _read(handle) != text:
                        raise saving.SaveError("mismatch", "Editor changed after Save As")
                return target[2]
            finally:
                pythoncom.CoUninitialize()

        pid = gui() if path is None else saving.choose_strategy(mode, gui, native)
        session.check()
        evidence = "File and Notepad text read-back" if path else "Notepad text read-back"
        return outcome.done(NAME, verified=True, path=path, app="Notepad", pid=pid,
                            strategy=strategy, evidence=evidence)
    except Exception as exc:
        return saving.failure(NAME, stage, "Notepad", path or requested, exc, partial, strategy=strategy)


TOOL = {"name":NAME, "handler":execute,
        "description":"Open Notepad and type literal text, optionally save a new .txt. Requires the exact owner command.",
        "parameters":{"type":"OBJECT","required":["objective"],"properties":{"objective":{"type":"STRING"}}}}
