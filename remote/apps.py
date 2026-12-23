"""remote/apps.py — applications, windows, websites, media, volume, brightness,
projects and workflows, for the phone.

This module does not reimplement desktop control: it calls the NEXUS tools the
voice assistant already uses (actions/open_app, window_control,
computer_control close_app, computer_settings, core/installed_apps,
core/screenview, core/routines) and reads their verified outcome
(core/outcome) — "done" is only reported when the tool CHECKED it happened.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if _WIN else 0
WINDOW_ACTIONS = ("focus", "minimize", "maximize", "restore", "snap_left", "snap_right", "move_to_monitor")
MEDIA = ("play_pause", "next", "previous", "stop")


def result(ok: bool, message: str, verified: bool = False, **extra) -> dict:
    return {"ok": bool(ok), "verified": bool(verified and ok), "message": str(message)[:600], **extra}


def _from_outcome(text: str) -> dict:
    from core import outcome
    f = outcome.fields(text)
    status = f.get("status", "")
    msg = f.get("reason") or f.get("now") or f.get("matched") or f.get("closed") or status or str(text)[:200]
    if status == "done":
        return result(True, msg, verified=f.get("verified") == "true", raw=status)
    if status in ("started", "unverified"):
        return result(True, f"Requested, not confirmed: {msg}", verified=False, raw=status)
    return result(False, msg, raw=status or "failed")


# ── installed and running apps ───────────────────────────────────────────────

def installed(query: str = "", limit: int = 300) -> list[dict]:
    try:
        from core import installed_apps
        apps = installed_apps.catalog()
    except Exception as exc:
        print(f"[Remote] app catalog unavailable: {exc}")
        return []
    q = (query or "").strip().lower()
    rows = sorted({a.name for a in apps if not q or q in a.name.lower()}, key=str.lower)
    return [{"name": n} for n in rows[:limit]]


def running() -> list[dict]:
    try:
        from core import screenview
        rows = screenview.taskbar_windows()
    except Exception:
        rows = []
    out = []
    for r in rows[:60]:
        out.append({"hwnd": int(r.get("hwnd") or 0), "pid": r.get("pid"),
                    "app": r.get("product") or r.get("process") or "",
                    "process": r.get("process") or "", "title": (r.get("title") or "")[:120],
                    "minimized": bool(r.get("minimized"))})
    if not out:                                  # non-Windows / fallback: processes only
        try:
            import psutil
            seen = set()
            for p in psutil.process_iter(["name", "pid"]):
                n = p.info.get("name") or ""
                if n and n not in seen and len(seen) < 60:
                    seen.add(n)
                    out.append({"hwnd": 0, "pid": p.info["pid"], "app": n, "process": n,
                                "title": "", "minimized": False})
        except Exception:
            pass
    return out


def launch(name: str) -> dict:
    name = str(name or "").strip()[:120]
    if not name:
        return result(False, "no application name")
    try:
        from actions.open_app import open_app
        return _from_outcome(open_app({"app_name": name}))
    except Exception as exc:
        return result(False, f"could not open {name}: {exc}")


def close(app: str) -> dict:
    """Polite close (lets the app ask to save), verified afterwards."""
    app = str(app or "").strip()[:120]
    if not app:
        return result(False, "no application name")
    try:
        from actions.computer_control import computer_control
        return _from_outcome(computer_control({"action": "close_app", "app_name": app}))
    except Exception as exc:
        return result(False, f"could not close {app}: {exc}")


def window(action: str, app: str = "", monitor: str = "") -> dict:
    if action not in WINDOW_ACTIONS:
        return result(False, f"unknown window action {action!r}")
    try:
        from actions.window_control import window_control
        return _from_outcome(window_control({"action": action, "app": str(app)[:120],
                                             "monitor": str(monitor)[:8]}))
    except Exception as exc:
        return result(False, f"window control failed: {exc}")


# ── websites ─────────────────────────────────────────────────────────────────

def open_url(url: str) -> dict:
    url = str(url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"^[\w.-]+:\d+(?:[/?#]|$)", url):
            return result(False, "only http:// and https:// web addresses can be opened")
        url = "https://" + url
    try:
        p = urlparse(url)
        valid = p.hostname and p.username is None and p.port != 0 and not re.search(r"[\s\\]", p.netloc)
    except ValueError:
        valid = False
    if not valid or len(url) > 2048 or any(c in url for c in "\r\n\x00"):
        return result(False, "only http:// and https:// web addresses can be opened")
    try:
        ok = webbrowser.open(url, new=2)
    except Exception as exc:
        return result(False, f"browser did not open: {exc}")
    return result(ok, f"Opened {p.netloc}" if ok else "no browser accepted the address", verified=False)


# ── media, volume, brightness ────────────────────────────────────────────────

def media(action: str) -> dict:
    if action not in MEDIA:
        return result(False, f"unknown media action {action!r}")
    try:
        from actions import computer_settings as cs
        {"play_pause": cs.media_play_pause, "next": cs.media_next,
         "previous": cs.media_previous, "stop": cs.media_stop}[action]()
        return result(True, f"Sent {action.replace('_', '/')} to the media player", verified=False)
    except Exception as exc:
        return result(False, f"media key failed: {exc}")


def audio_state() -> dict:
    out = {"volume": None, "muted": None, "brightness": None}
    try:
        from actions import computer_settings as cs
        out["volume"] = cs.volume_get()
        out["muted"] = cs.mute_get()
    except Exception:
        pass
    try:
        from actions import computer_settings as cs
        out["brightness"] = cs.brightness_get()
    except Exception:
        pass
    return out


def set_volume(value=None, mute=None) -> dict:
    try:
        from actions import computer_settings as cs
        if mute is not None:
            cs.mute_set(bool(mute))
        if value is not None:
            cs.volume_set(max(0, min(100, int(value))))
        time.sleep(0.15)
        now = cs.volume_get()
        muted = cs.mute_get()
        if value is not None and now is not None:
            ok = abs(int(now) - int(value)) <= 2
            return result(ok, f"Volume is {now}%" if ok else f"Volume stayed at {now}%", verified=ok,
                          volume=now, muted=muted)
        if mute is not None and muted is not None:
            ok = bool(muted) == bool(mute)
            return result(ok, "Muted" if muted else "Unmuted", verified=ok, volume=now, muted=muted)
        return result(True, "Volume changed (could not read it back)", volume=now, muted=muted)
    except Exception as exc:
        return result(False, f"volume control failed: {exc}")


def set_brightness(value) -> dict:
    try:
        from actions import computer_settings as cs
        value = max(0, min(100, int(value)))
        cs.brightness_set(value)
        time.sleep(0.3)
        now = cs.brightness_get()
        if now is None:
            return result(False, "this display does not report brightness (external monitors usually do not "
                                 "support software brightness)")
        ok = abs(int(now) - value) <= 3
        return result(ok, f"Brightness is {now}%", verified=ok, brightness=now)
    except Exception as exc:
        return result(False, f"brightness control failed: {exc}")


# ── projects ─────────────────────────────────────────────────────────────────

_MARKERS = (".git", "pyproject.toml", "package.json", "requirements.txt", "Cargo.toml",
            "go.mod", "pom.xml", "build.gradle", "CMakeLists.txt", ".sln", "main.py")


def _is_project(p: Path) -> bool:
    try:
        if any((p / m).exists() for m in _MARKERS):
            return True
        return any(c.suffix == ".sln" for c in p.iterdir() if c.is_file())
    except OSError:
        return False


def projects(extra_dirs: list[str]) -> list[dict]:
    home = Path.home()
    bases = [home / "Projects", home / "projects", home / "source" / "repos",
             home / "Documents" / "GitHub", home / "Documents" / "Projects", home / "Documents",
             home / "Desktop", home / "dev", home / "code"]
    found: dict[str, dict] = {}
    for d in extra_dirs or []:
        p = Path(d).expanduser()
        if p.is_dir():
            found[str(p.resolve()).lower()] = {"name": p.name, "path": str(p.resolve()), "pinned": True}
    for base in bases:
        try:
            if not base.is_dir():
                continue
            for c in sorted(base.iterdir())[:200]:
                if c.is_dir() and not c.name.startswith(".") and _is_project(c):
                    found.setdefault(str(c.resolve()).lower(),
                                     {"name": c.name, "path": str(c.resolve()), "pinned": False})
        except OSError:
            continue
        if len(found) > 80:
            break
    return sorted(found.values(), key=lambda r: (not r["pinned"], r["name"].lower()))


def open_project(path: str, allowed: list[dict]) -> dict:
    """Open a listed project in VS Code (or the file manager). Only listed ones."""
    want = str(Path(path).expanduser().resolve()).lower() if path else ""
    match = next((p for p in allowed if p["path"].lower() == want), None)
    if not match:
        return result(False, "that folder is not one of your listed projects")
    target = match["path"]
    code = shutil.which("code") or shutil.which("code.cmd")
    # VS Code's launcher on Windows is a .cmd script, which runs through cmd.exe;
    # never hand it a path containing cmd metacharacters (BatBadBut class).
    if code and code.lower().endswith((".cmd", ".bat")) and re.search(r'[&|<>^%!"()]', target):
        code = None
    try:
        if code:
            subprocess.Popen([code, target], creationflags=_NO_WINDOW,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return result(True, f"Opening {match['name']} in VS Code", verified=False)
        if _WIN:
            os.startfile(target)            # noqa: S606 - a listed folder, not user text
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
        return result(True, f"Opened {match['name']} in the file manager", verified=False)
    except Exception as exc:
        return result(False, f"could not open {match['name']}: {exc}")


# ── workflows (NEXUS routines) ───────────────────────────────────────────────

def workflows() -> list[dict]:
    try:
        from core.routines import desktop as routines
        eng = routines.engine()
        if eng is None:
            return []
        return [{"id": r.get("id"), "name": r.get("name"), "kind": r.get("kind"),
                 "enabled": r.get("enabled", True), "describe": eng.describe(r)[:160]}
                for r in eng.list()]
    except Exception as exc:
        print(f"[Remote] routines unavailable: {exc}")
        return []


def run_workflow(rid: str) -> dict:
    try:
        from core.routines import desktop as routines
        eng = routines.engine()
        if eng is None or not eng.get(str(rid)):
            return result(False, "no such routine")
        said = eng.run_now(str(rid))
        return result(True, str(said or "Routine started")[:300], verified=False)
    except Exception as exc:
        return result(False, f"routine failed: {exc}")


_SAFE_NAME = re.compile(r"^[\w .,'&()+\-]{1,120}$", re.UNICODE)


def valid_app_name(name: str) -> bool:
    return bool(_SAFE_NAME.match(str(name or "")))
