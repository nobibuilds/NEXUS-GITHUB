"""remote/power.py — lock, sign out, sleep, hibernate, restart, shutdown.

Each is a plain Windows command with fixed arguments (no user text reaches a
shell). Restart and shutdown use a 15-second delay so the phone gets its
answer and the owner at the desk sees the Windows notice and can still run
`shutdown /a` to abort. Nothing here can bypass the lock screen, the sign-in
or UAC. Wake-on-LAN is explained in docs/REMOTE_SETUP_INTERNET.md: a
completely powered-off PC runs no NEXUS and cannot receive remote commands.
"""
from __future__ import annotations

import subprocess
import sys

_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if _WIN else 0
ACTIONS = {
    "lock": "Lock the computer",
    "signout": "Sign out of Windows (unsaved work in open apps may be lost)",
    "sleep": "Put the computer to sleep",
    "hibernate": "Hibernate the computer",
    "restart": "Restart the computer in 15 seconds",
    "shutdown": "Shut down the computer in 15 seconds",
    "abort": "Cancel a pending restart or shutdown",
}
DISRUPTIVE = {"signout", "sleep", "hibernate", "restart", "shutdown"}


def _run(argv: list[str]) -> tuple[bool, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=10, creationflags=_NO_WINDOW)
        return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:200]
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def perform(action: str, runner=None) -> dict:
    if action not in ACTIONS:
        return {"ok": False, "message": f"unknown power action {action!r}"}
    if not _WIN and runner is None:
        return {"ok": False, "message": "power controls are implemented for Windows"}
    run = runner or _run
    if action == "lock":
        if runner is None:
            import ctypes
            ok = bool(ctypes.windll.user32.LockWorkStation())
            return {"ok": ok, "message": "Computer locked" if ok else "Windows refused to lock"}
        ok, msg = run(["lock"])
    elif action == "signout":
        ok, msg = run(["shutdown", "/l"])
    elif action == "sleep":
        # SetSuspendState(hibernate=0, force=0, disableWakeEvents=0). If hibernation is
        # enabled Windows may hibernate instead; that is Windows' own setting.
        ok, msg = run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    elif action == "hibernate":
        ok, msg = run(["shutdown", "/h"])
    elif action == "restart":
        ok, msg = run(["shutdown", "/r", "/t", "15", "/c", "NEXUS Remote: restart requested from your phone"])
    elif action == "shutdown":
        ok, msg = run(["shutdown", "/s", "/t", "15", "/c", "NEXUS Remote: shutdown requested from your phone"])
    else:  # abort
        ok, msg = run(["shutdown", "/a"])
    if not ok and action == "hibernate" and "not been enabled" in msg.lower():
        msg = "Hibernation is turned off on this PC (powercfg /hibernate on, as administrator)."
    return {"ok": ok, "message": ACTIONS[action] + (" — requested" if ok else f" failed: {msg}")}
