"""remote/settings.py — the owner's NEXUS Remote configuration.

Stored under plugin_config["nexus_remote"] in config/api_keys.json through
memory/config_manager.py (AGENTS.md: never write that file directly). Nothing
secret lives here: paired devices and their public keys are in
config/remote/devices.json, and session tokens only ever exist in memory.
"""
from __future__ import annotations

import copy
import threading
from pathlib import Path

NAMESPACE = "nexus_remote"
DEFAULT_PORT = 8765

# Capability -> default. Remote access as a whole is OFF by default (`enabled`);
# these only matter once the owner switches it on. The disruptive or
# privacy-sensitive ones start off and are opt-in.
DEFAULT_PERMISSIONS = {
    "chat": True,          # AI conversations (text + voice)
    "monitor": True,       # system monitoring
    "apps": True,          # application launching / window / media control
    "agents": True,        # background agent execution
    "notifications": True, # cross-device notifications
    "screen": False,       # live screen viewing
    "input": False,        # mouse and keyboard control
    "files": False,        # browse / open / search authorized folders
    "transfers": False,    # upload / download / create / rename / move / copy / delete
    "power": False,        # lock, sign out, sleep, hibernate, restart, shutdown
    "clipboard": False,    # clipboard synchronization
}

PERMISSION_LABELS = {
    "chat": "AI conversations",
    "monitor": "System monitoring",
    "apps": "Application launching & control",
    "agents": "Background agent execution",
    "notifications": "Notifications",
    "screen": "Screen viewing",
    "input": "Mouse & keyboard control",
    "files": "File access (browse, search, open)",
    "transfers": "File transfers & changes",
    "power": "Power controls",
    "clipboard": "Clipboard synchronization",
}

DEFAULT_NOTIFY = {
    "task_done": True, "reminders": True, "app_errors": True, "health": True,
    "downloads": True, "research": True, "connection": True, "failures": True,
}


def _default_roots() -> list[str]:
    home = Path.home()
    out = []
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        p = home / name
        if p.is_dir():
            out.append(str(p))
    return out


DEFAULTS = {
    "enabled": False,
    "port": DEFAULT_PORT,
    "lan": True,                 # listen on the local network
    "tailscale": True,           # also accept connections arriving over Tailscale
    "permissions": DEFAULT_PERMISSIONS,
    "file_roots": None,          # None -> _default_roots() at read time
    "project_dirs": [],          # extra folders listed under "Projects"
    "notify": DEFAULT_NOTIFY,
    "session_hours": 12,         # absolute lifetime of a session token
    "idle_minutes": 45,          # a session unused this long expires
    "screen": {"fps": 8, "quality": 55, "max_width": 1280},
    "pointer_sensitivity": 1.6,
    "max_upload_mb": 2048,
    "wol_mac": "",               # shown to the owner for Wake-on-LAN setup
}

_lock = threading.RLock()
_override: dict | None = None    # tests set this to keep the real config untouched


def use_memory_store(initial: dict | None = None) -> None:
    """Tests: keep settings in memory instead of config/api_keys.json."""
    global _override
    with _lock:
        _override = copy.deepcopy(initial or {})


def _raw() -> dict:
    if _override is not None:
        return copy.deepcopy(_override)
    try:
        from memory.config_manager import get_plugin_config
        return get_plugin_config(NAMESPACE)
    except Exception:
        return {}


def load() -> dict:
    """Settings with every default filled in and every value sanitised."""
    with _lock:
        raw = _raw()
    out = copy.deepcopy(DEFAULTS)
    for k, v in raw.items():
        if k in ("permissions", "notify", "screen") and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        elif k in out:
            out[k] = v
    out["enabled"] = bool(out["enabled"])
    try:
        out["port"] = int(out["port"])
    except (TypeError, ValueError):
        out["port"] = DEFAULT_PORT
    if not 1024 <= out["port"] <= 65535:
        out["port"] = DEFAULT_PORT
    for k in out["permissions"]:
        out["permissions"][k] = bool(out["permissions"][k])
    if not isinstance(out["file_roots"], list):
        out["file_roots"] = _default_roots()
    out["file_roots"] = [str(r) for r in out["file_roots"] if str(r).strip()]
    if not isinstance(out["project_dirs"], list):
        out["project_dirs"] = []
    try:
        out["session_hours"] = max(1, min(24 * 30, int(out["session_hours"])))
        out["idle_minutes"] = max(5, min(24 * 60, int(out["idle_minutes"])))
        out["pointer_sensitivity"] = max(0.2, min(6.0, float(out["pointer_sensitivity"])))
        out["max_upload_mb"] = max(1, min(16384, int(out["max_upload_mb"])))
    except (TypeError, ValueError):
        pass
    return out


def save(**fields) -> dict:
    """Merge `fields` into the stored settings and return the result."""
    with _lock:
        cur = _raw()
        for k, v in fields.items():
            if k in ("permissions", "notify", "screen") and isinstance(v, dict):
                merged = dict(cur.get(k) or {})
                merged.update(v)
                cur[k] = merged
            else:
                cur[k] = v
        if _override is not None:
            _override.clear()
            _override.update(copy.deepcopy(cur))
        else:
            from memory.config_manager import save_plugin_config
            save_plugin_config(NAMESPACE, cur)
    return load()
