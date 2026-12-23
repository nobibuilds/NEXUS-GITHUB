"""Shared local save destinations, postconditions and bounded failure policy."""
import errno
import os
import re
import time
from pathlib import Path

from core import desktop_session, outcome

IDS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
}


def known_folder(name):
    key = name.lower()
    if os.name != "nt":
        return Path(os.environ.get("XDG_" + key.upper() + "_DIR") or Path.home()/key.title())
    from win32com.shell import shell
    from pywintypes import IID
    # Use the current user's registered path, including redirection. Do not
    # silently write into the profile if Windows cannot locate that folder.
    return Path(shell.SHGetKnownFolderPath(IID("{" + IDS[key] + "}"), 0, 0))


def split_location(raw):
    match = re.fullmatch(r'(?i)(.+?)\s+(?:on|in|to)\s+(?:(?:my|the)\s+)?(desktop|documents|downloads)(?:\s+folder)?', raw.strip())
    if not match:
        match = re.fullmatch(r'(?i)(?:my |the )?(desktop|documents|downloads)(?: folder)?\s+(?:as|named)\s+(.+)', raw.strip())
        if match:
            return match[2].strip().strip('"“”\''), match[1].lower()
        return raw.strip().strip('"“”\''), None
    return match[1].strip().strip('"“”\''), match[2].lower()


def resolve(raw, default, extensions, *, add_txt=False):
    name, location = split_location(raw)
    path = Path(name)
    if not location:
        default = default() if callable(default) else default
    if not location and not path.is_absolute() and path.name != name:
        raise ValueError("Use a plain filename without path separators")
    if (not name or path.drive.startswith("\\") or ".." in path.parts or
            name.endswith((" ", ".", "/", "\\")) or path.is_reserved() or
            any(ord(c) < 32 or c in '<>:"|?*' for part in path.parts if part != path.anchor for c in part)):
        raise ValueError("Invalid Windows filename or path")
    if add_txt and not path.suffix:
        path = path.with_suffix(".txt")
    if path.suffix.lower() not in extensions or path.name.startswith(".") or len(path.name.encode("utf-16-le")) > 510:
        raise ValueError("Unsupported extension or invalid filename")
    if path.is_absolute():
        if location or not (path.is_relative_to(default) or any(path.is_relative_to(known_folder(k)) for k in IDS)):
            raise ValueError("Use a single destination under Desktop, Documents or Downloads")
    else:
        if len(path.parts) != 1 or path.drive or path.root:
            raise ValueError("Use a filename or a full local path")
        root = known_folder(location) if location else default
        if root.drive.startswith("\\"):
            raise ValueError("Network destinations require separate authorization")
        path = root/path
    for parent in path.parents:
        if parent.is_symlink() or getattr(parent, "is_junction", lambda: False)():
            raise ValueError("Linked destinations require a verified local path")
    return path


class SaveError(Exception):
    def __init__(self, category, detail):
        self.category = category
        super().__init__(detail)


RECOVERY = {
    "conflict": "Existing file preserved. Inspect it or explicitly choose another destination.",
    "permission": "Check write permission and folder protection at the requested location.",
    "invalid_path": "Check Windows path syntax, reserved names and supported extensions.",
    "missing_folder": "Check that the registered folder is available.",
    "storage": "Check available disk space.",
    "busy": "Wait for the file lock to clear and inspect the destination.",
    "launch": "Check the application installation. Reopen the verified output without rewriting it.",
    "focus": "Restore the intended window and inspect the editor.",
    "dialog": "Inspect the unexpected dialog. No additional buttons were pressed.",
    "unsupported_ui": "Use a supported Save As dialog or allow native file creation.",
    "timeout": "Inspect the application and destination before repeating any input.",
    "mismatch": "Inspect the existing output. No automatic overwrite.",
    "interrupted": "Check the last completed step and current session.",
    "io": "Inspect the operating system error and the destination.",
}


def classify(exc, stage=""):
    if isinstance(exc, SaveError):
        return exc.category
    code = getattr(exc, "winerror", None)
    if code is None and getattr(exc, "hresult", None) is not None:
        code = exc.hresult & 0xffff
    if stage == "mkdir" and (isinstance(exc, FileExistsError) or code in (80, 183)):
        return "invalid_path"
    if isinstance(exc, FileExistsError) or code in (80, 183):
        return "conflict"
    if code in (32, 33):
        return "busy"
    if isinstance(exc, PermissionError) or code in (5, 19, 1314):
        return "permission"
    if isinstance(exc, FileNotFoundError) or code in (2, 3):
        return "launch" if stage == "launch" else "missing_folder"
    if (isinstance(exc, ValueError) and stage in {"resolve","create_file","mkdir"}) or code in (123, 206, 267):
        return "invalid_path"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if code in (39, 112) or getattr(exc, "errno", None) == errno.ENOSPC:
        return "storage"
    if isinstance(exc, RuntimeError):
        return "interrupted"
    return "io"


def failure(tool, stage, app, path, exc, partial=False, **facts):
    partial = partial or getattr(exc, "partial_save", False)
    category = classify(exc, stage)
    error = str(exc) or type(exc).__name__
    return (outcome.unverified if partial else outcome.failed)(
        tool, error, failed_action=stage, app=app, path=str(path or ""), error=error,
        category=category, retryable=category in {"busy", "focus"} and not partial,
        recovery=RECOVERY[category], winerror=getattr(exc, "winerror", None),
        errno=getattr(exc, "errno", None), conflict=category == "conflict", **facts)


def available(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise FileExistsError(errno.EEXIST, "Destination already exists", str(path))


def identical(path, expected):
    """Read a bounded existing file without conflating Win32 locks with ACL errors."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size != len(expected):
        return False
    if os.name != "nt":
        with path.open("rb") as stream:
            return stream.read(len(expected)+1) == expected
    import win32file
    import win32con as c
    handle = win32file.CreateFile(str(path), c.GENERIC_READ,
                                   c.FILE_SHARE_READ | c.FILE_SHARE_WRITE | c.FILE_SHARE_DELETE,
                                   None, c.OPEN_EXISTING, 0x00200000, None)  # OPEN_REPARSE_POINT
    try:
        return win32file.ReadFile(handle, len(expected)+1)[1] == expected
    finally:
        handle.Close()


def create_new(path, data):
    """Retry only a transient failure before acquiring an exclusive new file."""
    for attempt in range(2):
        desktop_session.check()
        try:
            stream = path.open("xb")
        except OSError as exc:
            if attempt or classify(exc) != "busy":
                raise
            available(path)
            desktop_session.wait(.15)
            continue
        try:
            with stream:
                stream.write(data)
            if path.read_bytes() != data:
                raise SaveError("mismatch", "Saved bytes differ from the requested content")
        except Exception as exc:
            exc.partial_save = True
            raise
        return


def choose_strategy(mode, gui, native):
    """A GUI attempt may fall back only when the adapter proves no save was issued."""
    if mode == "native":
        return native()
    try:
        return gui()
    except SaveError as exc:
        if mode != "prefer_gui" or exc.category != "unsupported_ui":
            raise
        desktop_session.check()
        return native()


def wait_until(observe, timeout, description):
    deadline = time.monotonic() + timeout
    while True:
        desktop_session.check()
        value = observe()
        if value:
            return value
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise SaveError("timeout", description)
        desktop_session.wait(min(.09, remaining))
