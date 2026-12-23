"""Local authentication for Voice Lock changes — never by voice.

Enrolling a new voice, replacing or deleting the profile, improving it,
turning Owner-Only Mode off, lowering the level and pausing the lock all need
one of:

  * Windows Hello (face, fingerprint or the Windows PIN), through the
    Windows.Security.Credentials.UI.UserConsentVerifier API — asked through
    Windows PowerShell so no extra Python package is needed;
  * the Voice Lock recovery PIN, chosen during the first enrollment. Stored
    only as a salted scrypt hash, encrypted with DPAPI in
    config/voicelock/auth.vlp. Wrong guesses lock it out for 30 s, doubling.

A successful authentication returns a short-lived single-use ticket; the
operations in runtime.py that weaken the lock require a valid ticket. Text
typed into the chat, tools, plugins, NEXUS Remote and anything said aloud
cannot produce one: tickets are created only by the desktop Voice Lock page
after the user has passed one of the checks above.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time

from . import profile as _profile

TICKET_S = 180.0
_lock = threading.Lock()
_tickets: dict[str, float] = {}
_tries = {"n": 0, "until": 0.0}
_NAME = "voicelock.auth"


def _path():
    return _profile.store_dir() / "auth.vlp"


def _read() -> dict:
    p = _path()
    if not p.is_file():
        return {}
    try:
        from core import secretstore
        text = secretstore.reveal(p.read_text(encoding="ascii").strip(), _NAME, cache=False)
        return json.loads(text) if text else {"corrupt": True}
    except Exception:
        return {"corrupt": True}


def _write(d: dict) -> None:
    from core import secretstore
    _profile.store_dir().mkdir(parents=True, exist_ok=True)
    out = secretstore.protect(json.dumps(d), _NAME)
    if not secretstore.is_protected(out):
        raise RuntimeError("secure storage is not available")
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(out, encoding="ascii")
    os.replace(tmp, _path())


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.scrypt(pin.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()


def pin_problem(pin: str) -> str:
    pin = str(pin or "").strip()
    if len(pin) < 6:
        return "The recovery PIN needs at least 6 characters."
    if len(set(pin)) <= 2:
        return "Choose a less predictable PIN."
    if pin in ("123456", "1234567", "12345678", "654321", "password", "qwerty"):
        return "That PIN is too common."
    return ""


def has_pin() -> bool:
    d = _read()
    return bool(d.get("hash")) or bool(d.get("corrupt"))


def set_pin(pin: str, ticket: str | None = None) -> tuple[bool, str]:
    """First PIN: allowed freely (first enrollment). Changing it: needs a ticket."""
    problem = pin_problem(pin)
    if problem:
        return False, problem
    if has_pin() and not consume(ticket):
        return False, "Authenticate first to change the recovery PIN."
    salt = os.urandom(16)
    _write({"salt": salt.hex(), "hash": _hash(pin.strip(), salt), "set": time.time()})
    return True, "Recovery PIN saved."


def wait_seconds() -> int:
    with _lock:
        return max(0, int(round(_tries["until"] - time.monotonic())))


def check_pin(pin: str) -> tuple[bool, str]:
    """Returns (ok, message). On success a ticket is available via issue()."""
    wait = wait_seconds()
    if wait:
        return False, f"Too many attempts — try again in {wait} s."
    d = _read()
    if not d.get("hash"):
        return False, "No recovery PIN is set."
    try:
        good = hmac.compare_digest(_hash(str(pin or "").strip(), bytes.fromhex(d["salt"])), d["hash"])
    except Exception:
        good = False
    with _lock:
        if good:
            _tries["n"] = 0
            _tries["until"] = 0.0
            return True, "ok"
        _tries["n"] += 1
        if _tries["n"] >= 5:
            _tries["until"] = time.monotonic() + 30 * (2 ** (_tries["n"] - 5))
    return False, "Wrong PIN."


# ── Windows Hello ───────────────────────────────────────────────────────────
_PS_HELLO = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$avail = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability])
if ($avail -ne 'Available') { Write-Output "UNAVAILABLE:$avail"; exit 0 }
$res = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::RequestVerificationAsync('NEXUS Voice Lock: confirm it is you')) ([Windows.Security.Credentials.UI.UserConsentVerificationResult])
Write-Output "RESULT:$res"
"""


def hello_available(timeout: float = 15.0) -> bool:
    if sys.platform != "win32":
        return False
    script = _PS_HELLO.split("$res =")[0] + 'Write-Output "AVAILABLE"'
    out = _powershell(script, timeout)
    return out.strip().endswith("AVAILABLE")


def windows_hello(timeout: float = 120.0) -> tuple[bool, str]:
    """Blocking. Run it off the Qt thread."""
    if sys.platform != "win32":
        return False, "Windows Hello is only available on Windows."
    out = _powershell(_PS_HELLO, timeout).strip()
    if out.startswith("RESULT:Verified") or "RESULT:Verified" in out:
        return True, "ok"
    if "UNAVAILABLE" in out:
        return False, "Windows Hello is not set up on this PC — use your recovery PIN."
    if "Canceled" in out:
        return False, "Windows Hello was cancelled."
    return False, "Windows Hello did not confirm it was you."


def _powershell(script: str, timeout: float) -> str:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                            "Bypass", "-Command", script], capture_output=True, text=True,
                           timeout=timeout, creationflags=flags)
        if r.returncode != 0 and r.stderr:
            print(f"[VoiceLock] Windows Hello: {r.stderr.strip()[:300]}")
        return r.stdout or ""
    except Exception as exc:
        print(f"[VoiceLock] Windows Hello unavailable: {exc}")
        return ""


# ── tickets ─────────────────────────────────────────────────────────────────
def issue() -> str:
    """Only call after check_pin() or windows_hello() returned True."""
    t = secrets.token_urlsafe(24)
    with _lock:
        now = time.monotonic()
        for k in [k for k, v in _tickets.items() if v < now]:
            _tickets.pop(k, None)
        _tickets[t] = now + TICKET_S
    return t


def valid(ticket: str | None) -> bool:
    if not ticket:
        return False
    with _lock:
        exp = _tickets.get(ticket)
        return bool(exp and exp >= time.monotonic())


def consume(ticket: str | None) -> bool:
    """Valid tickets may be used for several steps of one dialog session
    (e.g. re-enroll = delete + build); they expire after TICKET_S."""
    return valid(ticket)


def revoke(ticket: str | None) -> None:
    with _lock:
        _tickets.pop(ticket or "", None)


def forget_all() -> None:
    with _lock:
        _tickets.clear()


def delete_pin() -> None:
    p = _path()
    if p.exists():
        _profile._shred(p)
