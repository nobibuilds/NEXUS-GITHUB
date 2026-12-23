"""remote/clipboard.py — opt-in clipboard sync between PC and phone.

Off unless the owner enables the `clipboard` permission. Then:
  * phone -> PC: the phone sends text, it is placed on the Windows clipboard;
  * PC -> phone: "get" on demand, or automatic sync while a phone has the
    Clipboard page open with auto-sync on (polls once a second, only then).

Never transferred automatically: anything a password manager marked as
excluded from clipboard monitoring/history (Windows formats set by 1Password,
KeePass, Bitwarden...), and text that looks like a password, one-time code,
API key, token, private key or card number. Manual "get" of such text is
refused too unless the owner explicitly confirms it on the phone.
"""
from __future__ import annotations

import re
import sys
import threading
import time

_WIN = sys.platform == "win32"
MAX_CLIP = 100_000

_PATTERNS = [
    ("one-time code", re.compile(r"^\s*\d{4,8}\s*$")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("API key", re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|"
                           r"gh[pousr]_[A-Za-z0-9]{20,}|xox[abposr]-[A-Za-z0-9-]{10,}|"
                           r"glpat-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{16,})")),
    ("password", re.compile(r"(?i)\b(password|passwd|pwd|passcode|secret)\s*[:=]\s*\S+")),
]


def _luhn_card(text: str) -> bool:
    for m in re.finditer(r"(?:\d[ -]?){13,19}", text):
        digits = [int(c) for c in m.group() if c.isdigit()]
        if not 13 <= len(digits) <= 19:
            continue
        s = 0
        for i, d in enumerate(reversed(digits)):
            if i % 2:
                d *= 2
                if d > 9:
                    d -= 9
            s += d
        if s % 10 == 0:
            return True
    return False


def _password_like(text: str) -> bool:
    t = text.strip()
    if " " in t or not 8 <= len(t) <= 64 or "\n" in t or t.startswith(("http://", "https://")):
        return False
    classes = sum(bool(re.search(p, t)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    return classes >= 3 and not re.fullmatch(r"[A-Za-z]+[-_.][A-Za-z]+", t)


def sensitive_reason(text: str) -> str:
    """Why this text must not sync automatically, or '' when it may."""
    if not text:
        return ""
    for label, pat in _PATTERNS:
        if pat.search(text):
            return label
    if _luhn_card(text):
        return "card number"
    if _password_like(text):
        return "password"
    return ""


def _excluded_by_app() -> bool:
    """Password managers flag their copies with these Windows clipboard formats."""
    if not _WIN:
        return False
    try:
        import ctypes
        u = ctypes.windll.user32
        for fmt in ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore"):
            cf = u.RegisterClipboardFormatW(fmt)
            if cf and u.IsClipboardFormatAvailable(cf):
                return True
        cf = u.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
        if cf and u.IsClipboardFormatAvailable(cf):
            return True          # present at all means the app asked for special handling
    except Exception:
        pass
    return False


def read_pc() -> tuple[str, str]:
    """-> (text, refusal_reason)."""
    if _excluded_by_app():
        return "", "the app that copied it marked it private (password manager)"
    try:
        import pyperclip
        text = pyperclip.paste() or ""
    except Exception as exc:
        return "", f"clipboard unavailable: {exc}"
    return text[:MAX_CLIP], ""


def write_pc(text: str) -> None:
    import pyperclip
    pyperclip.copy(str(text)[:MAX_CLIP])


class ClipboardSync:
    def __init__(self, publish, allowed):
        self._publish = publish          # fn(dict)
        self._allowed = allowed          # fn() -> bool
        self._thread = None
        self._stop = threading.Event()
        self.watchers = 0
        self._last = None
        self._lock = threading.Lock()

    def watch(self, on: bool) -> None:
        with self._lock:
            self.watchers = max(0, self.watchers + (1 if on else -1))
            if self.watchers and (self._thread is None or not self._thread.is_alive()):
                self._stop.clear()
                self._last = read_pc()[0]          # do not push what was already there
                self._thread = threading.Thread(target=self._run, daemon=True, name="remote-clipboard")
                self._thread.start()
            elif not self.watchers:
                self._stop.set()

    def stop(self) -> None:
        with self._lock:
            self.watchers = 0
            self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(1.0):
            if not self._allowed():
                continue
            text, refused = read_pc()
            if refused or text == self._last:
                continue
            self._last = text
            why = sensitive_reason(text)
            if why:
                self._publish({"type": "clipboard", "text": "", "withheld": why, "ts": time.time()})
            elif text:
                self._publish({"type": "clipboard", "text": text, "ts": time.time()})

    def note_written(self, text: str) -> None:
        self._last = text
