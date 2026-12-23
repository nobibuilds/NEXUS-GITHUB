"""remote/inputctl.py — the phone as a wireless mouse and keyboard.

Windows SendInput through ctypes (no extra dependency). Every key and mouse
button pressed through this module is TRACKED, and `release_all()` lifts all of
them. The server calls it when a phone disconnects, its session ends, the
emergency disconnect is pressed, input permission is switched off, or a held
key/button goes too long without any message from the phone (watchdog) — so a
dropped connection can never leave Ctrl or the left button stuck down.

SendInput cannot reach the Windows secure desktop (lock screen, UAC prompts,
Ctrl+Alt+Del): by design, NEXUS Remote cannot bypass them.
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time

MAX_TEXT = 2000
HOLD_TIMEOUT = 20.0          # seconds a key/button may stay down without traffic

VK = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "shift": 0x10,
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "pause": 0x13, "capslock": 0x14,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22,
    "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "win": 0x5B, "meta": 0x5B, "cmd": 0x5B, "apps": 0x5D, "menu": 0x5D,
    "numlock": 0x90, "scrolllock": 0x91,
    "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF,
    "medianext": 0xB0, "mediaprev": 0xB1, "mediastop": 0xB2, "mediaplaypause": 0xB3,
    "browserback": 0xA6, "browserforward": 0xA7, "browserrefresh": 0xA8, "browserhome": 0xAC,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0,
    "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
}
for _i in range(1, 25):
    VK[f"f{_i}"] = 0x6F + _i
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK[_c] = ord(_c.upper())
for _d in "0123456789":
    VK[_d] = ord(_d)
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D, 0x2C, 0x90}
MODIFIERS = {"ctrl", "control", "alt", "shift", "win", "meta", "cmd"}
BUTTONS = ("left", "right", "middle")


class InputError(ValueError):
    pass


def key_code(name: str) -> int:
    k = str(name or "").strip().lower()
    if k not in VK:
        raise InputError(f"unknown key {name!r}")
    return VK[k]


# ── backends ─────────────────────────────────────────────────────────────────

class FakeBackend:
    """Records events; used by tests and on non-Windows systems in dry runs."""

    def __init__(self):
        self.events: list[tuple] = []
        self.virtual = (0, 0, 1920, 1080)

    def move_rel(self, dx, dy):
        self.events.append(("move", dx, dy))

    def move_abs(self, x, y):
        self.events.append(("abs", x, y))

    def button(self, b, down):
        self.events.append(("btn", b, down))

    def wheel(self, dy, dx):
        self.events.append(("wheel", dy, dx))

    def key(self, vk, down):
        self.events.append(("key", vk, down))

    def unicode(self, ch):
        self.events.append(("char", ch))


if sys.platform == "win32":
    from ctypes import wintypes

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]


class WindowsBackend:
    MOVE, LDOWN, LUP, RDOWN, RUP, MDOWN, MUP = 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40
    WHEEL, HWHEEL, VIRTUALDESK, ABSOLUTE = 0x800, 0x1000, 0x4000, 0x8000
    KEYUP, UNICODE, EXTENDEDKEY = 0x2, 0x4, 0x1

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.SendInput.argtypes = (wintypes.UINT, ctypes.c_void_p, ctypes.c_int)
        self.user32.SendInput.restype = wintypes.UINT

    @property
    def virtual(self):
        g = self.user32.GetSystemMetrics
        return g(76), g(77), g(78), g(79)    # SM_X/YVIRTUALSCREEN, SM_CX/CYVIRTUALSCREEN

    def _send(self, *inputs):
        arr = (INPUT * len(inputs))(*inputs)
        n = self.user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(INPUT))
        if n != len(inputs):
            raise InputError("Windows refused the input (another app may be elevated, "
                             "or the screen is locked)")

    def _mouse(self, flags, dx=0, dy=0, data=0):
        i = INPUT(type=0)
        i.mi = MOUSEINPUT(dx, dy, ctypes.c_ulong(data & 0xFFFFFFFF).value, flags, 0, 0)
        self._send(i)

    def move_rel(self, dx, dy):
        self._mouse(self.MOVE, int(dx), int(dy))

    def move_abs(self, x, y):
        vx, vy, vw, vh = self.virtual
        nx = int((x - vx) * 65535 / max(1, vw - 1))
        ny = int((y - vy) * 65535 / max(1, vh - 1))
        self._mouse(self.MOVE | self.ABSOLUTE | self.VIRTUALDESK, nx, ny)

    def button(self, b, down):
        flag = {("left", True): self.LDOWN, ("left", False): self.LUP,
                ("right", True): self.RDOWN, ("right", False): self.RUP,
                ("middle", True): self.MDOWN, ("middle", False): self.MUP}[(b, bool(down))]
        self._mouse(flag)

    def wheel(self, dy, dx):
        if dy:
            self._mouse(self.WHEEL, data=int(dy))
        if dx:
            self._mouse(self.HWHEEL, data=int(dx))

    def key(self, vk, down):
        i = INPUT(type=1)
        flags = (0 if down else self.KEYUP) | (self.EXTENDEDKEY if vk in EXTENDED else 0)
        i.ki = KEYBDINPUT(vk, 0, flags, 0, 0)
        self._send(i)

    def unicode(self, ch):
        units = ch.encode("utf-16-le")
        seq = []
        for k in range(0, len(units), 2):
            code = int.from_bytes(units[k:k + 2], "little")
            for up in (0, self.KEYUP):
                i = INPUT(type=1)
                i.ki = KEYBDINPUT(0, code, self.UNICODE | up, 0, 0)
                seq.append(i)
        self._send(*seq)


def default_backend():
    if sys.platform == "win32":
        try:
            return WindowsBackend()
        except Exception as exc:
            print(f"[Remote] input backend unavailable: {exc}")
    return None


# ── controller ───────────────────────────────────────────────────────────────

class InputController:
    def __init__(self, backend=None, locked=None):
        self.backend = backend if backend is not None else default_backend()
        self._locked = locked or (lambda: False)   # NEXUS Face Lock
        self._lock = threading.RLock()
        self.held_keys: dict[int, float] = {}
        self.held_buttons: dict[str, float] = {}
        self.last_activity = 0.0
        self.owner = ""                            # session id holding input

    @property
    def available(self) -> bool:
        return self.backend is not None

    def _check(self):
        if self.backend is None:
            raise InputError("mouse and keyboard control works on Windows only")
        if self._locked():
            raise InputError("NEXUS is locked on the desktop")
        self.last_activity = time.monotonic()

    # mouse
    def move(self, dx: float, dy: float, sensitivity: float = 1.0) -> None:
        with self._lock:
            self._check()
            dx, dy = max(-2000, min(2000, dx * sensitivity)), max(-2000, min(2000, dy * sensitivity))
            if dx or dy:
                self.backend.move_rel(round(dx), round(dy))

    def move_to(self, x: int, y: int) -> None:
        with self._lock:
            self._check()
            self.backend.move_abs(int(x), int(y))

    def button(self, b: str, action: str) -> None:
        if b not in BUTTONS:
            raise InputError(f"unknown button {b!r}")
        with self._lock:
            self._check()
            if action == "down":
                if b not in self.held_buttons:
                    self.backend.button(b, True)
                self.held_buttons[b] = time.monotonic()
            elif action == "up":
                self.backend.button(b, False)
                self.held_buttons.pop(b, None)
            elif action in ("click", "double"):
                for _ in range(2 if action == "double" else 1):
                    self.backend.button(b, True)
                    self.backend.button(b, False)
                self.held_buttons.pop(b, None)
            else:
                raise InputError(f"unknown mouse action {action!r}")

    def scroll(self, dy: float, dx: float = 0.0) -> None:
        with self._lock:
            self._check()
            dy, dx = max(-2400, min(2400, int(dy))), max(-2400, min(2400, int(dx)))
            self.backend.wheel(dy, dx)

    # keyboard
    def key(self, name: str, action: str = "press") -> None:
        vk = key_code(name)
        with self._lock:
            self._check()
            if action == "down":
                self.backend.key(vk, True)
                self.held_keys[vk] = time.monotonic()
            elif action == "up":
                self.backend.key(vk, False)
                self.held_keys.pop(vk, None)
            elif action == "press":
                self.backend.key(vk, True)
                self.backend.key(vk, False)
            else:
                raise InputError(f"unknown key action {action!r}")

    def combo(self, keys: list[str]) -> None:
        """Press a shortcut such as ['ctrl', 'shift', 'esc'] and release it."""
        if not isinstance(keys, list) or not 1 <= len(keys) <= 5:
            raise InputError("a shortcut has 1 to 5 keys")
        vks = [key_code(k) for k in keys]
        if {0x11, 0x12, 0x2E} <= set(vks):
            raise InputError("Ctrl+Alt+Del cannot be sent remotely (Windows protects it)")
        with self._lock:
            self._check()
            pressed = []
            try:
                for vk in vks:
                    self.backend.key(vk, True)
                    pressed.append(vk)
            finally:
                for vk in reversed(pressed):
                    try:
                        self.backend.key(vk, False)
                    except Exception:
                        pass

    def text(self, s: str) -> int:
        s = str(s or "")[:MAX_TEXT]
        with self._lock:
            self._check()
            n = 0
            for ch in s:
                if ch == "\n":
                    self.backend.key(0x0D, True)
                    self.backend.key(0x0D, False)
                elif ch == "\t":
                    self.backend.key(0x09, True)
                    self.backend.key(0x09, False)
                elif ch.isprintable() or ch == " ":
                    self.backend.unicode(ch)
                else:
                    continue
                n += 1
            return n

    # safety
    def release_all(self, reason: str = "") -> int:
        with self._lock:
            n = 0
            if self.backend is None:
                self.held_keys.clear()
                self.held_buttons.clear()
                return 0
            for b in list(self.held_buttons):
                try:
                    self.backend.button(b, False)
                except Exception:
                    pass
                n += 1
            for vk in list(self.held_keys):
                try:
                    self.backend.key(vk, False)
                except Exception:
                    pass
                n += 1
            # Modifiers are released even if we do not think they are held:
            # cheap, harmless, and it covers a message lost mid-shortcut.
            for vk in (0x10, 0x11, 0x12, 0x5B):
                if vk not in self.held_keys:
                    try:
                        self.backend.key(vk, False)
                    except Exception:
                        pass
            self.held_keys.clear()
            self.held_buttons.clear()
            if n:
                print(f"[Remote] released {n} held key(s)/button(s){' — ' + reason if reason else ''}")
            return n

    def watchdog(self, timeout: float = HOLD_TIMEOUT) -> int:
        if (self.held_keys or self.held_buttons) and time.monotonic() - self.last_activity > timeout:
            return self.release_all("no input from the phone for a while")
        return 0
