"""remote/security.py — pairing, device trust, sessions and abuse limits.

THE MODEL
    Pairing     The owner presses PAIR NEW DEVICE on the desktop. That makes one
                short-lived (5 min), single-use code, shown as a QR code. The
                phone sends the code plus a public key it has just generated
                (ECDSA P-256 through WebCrypto, private half non-extractable,
                kept in the phone's IndexedDB). The code is consumed on first
                use. The desktop then shows an APPROVE / DENY prompt — a code
                alone never makes a trusted device.
    Trust       An approved device is remembered by its PUBLIC key only, in
                config/remote/devices.json. Nothing stored on this computer
                lets anyone impersonate the phone.
    Sessions    To open a session the phone asks for a challenge (random,
                single-use, 60 s) and signs it. A valid signature from a
                non-revoked device gets a 256-bit session token that lives in
                memory only, expires (absolute + idle), and dies with the
                process, a revocation or the emergency disconnect.
    Replay      Challenges are single-use. State-changing HTTP requests carry a
                one-time nonce and a timestamp (+-120 s); WebSocket messages
                carry a strictly increasing sequence number. All of it inside
                TLS.
    Limits      Failed pairing/auth attempts are counted per client address;
                too many locks the address out for a while.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import string
import threading
import time
from collections import OrderedDict, deque
from pathlib import Path

CODE_CHARS = [c for c in (string.ascii_uppercase + string.digits) if c not in "OIL01"]
PAIR_CODE_TTL = 300.0
PAIR_REQUEST_TTL = 180.0
CHALLENGE_TTL = 60.0
NONCE_WINDOW = 120.0
MAX_DEVICES = 16
AUTH_DOMAIN = "NEXUS-REMOTE-AUTH|v1"


def _now() -> float:
    return time.time()


def remote_dir() -> Path:
    """Private state: paired devices' public keys, history, TLS key.

    Lives under config/ (never committed, never packaged) and deliberately not
    in the ``remote/`` source package folder."""
    from core.paths import data_dir
    d = data_dir() / "config" / "remote"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ── signatures ────────────────────────────────────────────────────────────────

def load_public_key(spki_b64: str):
    """A P-256 public key from base64 SPKI DER (WebCrypto exportKey('spki'))."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    raw = base64.b64decode(spki_b64, validate=True)
    if len(raw) > 512:
        raise ValueError("public key too large")
    key = load_der_public_key(raw)
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise ValueError("only ECDSA P-256 keys are accepted")
    return key


def verify_signature(spki_b64: str, message: bytes, sig_b64: str) -> bool:
    """WebCrypto ECDSA signatures are raw r||s (64 bytes); DER is accepted too."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    try:
        key = load_public_key(spki_b64)
        sig = base64.b64decode(sig_b64, validate=True)
        if len(sig) == 64:
            sig = encode_dss_signature(int.from_bytes(sig[:32], "big"),
                                       int.from_bytes(sig[32:], "big"))
        key.verify(sig, message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def auth_message(device_id: str, nonce: str) -> bytes:
    return f"{AUTH_DOMAIN}|{device_id}|{nonce}".encode("utf-8")


def key_fingerprint(spki_b64: str) -> str:
    digest = hashlib.sha256(base64.b64decode(spki_b64)).hexdigest().upper()
    return ":".join(digest[i:i + 4] for i in range(0, 24, 4))


# ── rate limiting ────────────────────────────────────────────────────────────

class Throttle:
    """Failed attempts per client address, with a lockout."""

    def __init__(self, max_fails: int = 6, window: float = 300.0, lockout: float = 600.0):
        self.max_fails, self.window, self.lockout = max_fails, window, lockout
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked_for(self, who: str) -> float:
        """Seconds this address must still wait, or 0."""
        now = _now()
        with self._lock:
            tries = [t for t in self._fails.get(who, []) if now - t < self.window + self.lockout]
            self._fails[who] = tries
            if not tries:
                return 0.0
            last = tries[-1]
            burst = [t for t in tries if last - t < self.window]
            if len(burst) >= self.max_fails and now - last < self.lockout:
                return self.lockout - (now - last)
            return 0.0

    def fail(self, who: str) -> None:
        with self._lock:
            self._fails.setdefault(who, []).append(_now())
            if len(self._fails) > 4096:            # bounded memory under a flood
                for k in list(self._fails)[:1024]:
                    self._fails.pop(k, None)

    def clear(self, who: str) -> None:
        with self._lock:
            self._fails.pop(who, None)


class RateLimiter:
    """Token bucket per key — caps request rates on expensive endpoints."""

    def __init__(self, rate: float, burst: int):
        self.rate, self.burst = rate, burst
        self._b: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, cost: float = 1.0) -> bool:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._b.get(key, (float(self.burst), now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens < cost:
                self._b[key] = (tokens, now)
                return False
            self._b[key] = (tokens - cost, now)
            return True


class NonceGuard:
    """One-time request nonces inside a time window (replay protection)."""

    def __init__(self, window: float = NONCE_WINDOW, cap: int = 20000):
        self.window, self.cap = window, cap
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def check(self, nonce: str, ts_ms) -> bool:
        try:
            ts = float(ts_ms) / 1000.0
        except (TypeError, ValueError):
            return False
        nonce = str(nonce or "")
        if not (16 <= len(nonce) <= 128):
            return False
        now = _now()
        if abs(now - ts) > self.window:
            return False
        with self._lock:
            while self._seen:
                k, t = next(iter(self._seen.items()))
                if now - t > self.window * 2 or len(self._seen) > self.cap:
                    self._seen.popitem(last=False)
                else:
                    break
            if nonce in self._seen:
                return False
            self._seen[nonce] = now
            return True


# ── connection history ───────────────────────────────────────────────────────

class History:
    """Append-only audit log of remote activity (no message contents)."""

    def __init__(self, path: Path | None, keep: int = 500):
        self.path = path
        self._rows: deque = deque(maxlen=keep)
        self._lock = threading.Lock()
        if path is not None:
            for row in read_json(path, [])[-keep:]:
                if isinstance(row, dict):
                    self._rows.append(row)
        self._dirty = 0

    def add(self, event: str, device: str = "", detail: str = "", addr: str = "") -> dict:
        row = {"t": _now(), "event": event, "device": device, "detail": detail[:200], "addr": addr}
        with self._lock:
            self._rows.append(row)
            if self.path is not None:
                try:
                    write_json_atomic(self.path, list(self._rows))
                except OSError as exc:
                    print(f"[Remote] history not saved: {exc}")
        print(f"[Remote] {event} {device} {detail}".rstrip())
        return row

    def recent(self, n: int = 100) -> list[dict]:
        with self._lock:
            return list(self._rows)[-n:][::-1]


# ── devices ──────────────────────────────────────────────────────────────────

class DeviceRegistry:
    def __init__(self, path: Path | None):
        self.path = path
        self._lock = threading.RLock()
        self._devices: dict[str, dict] = {}
        if path is not None:
            data = read_json(path, {})
            for d in (data.get("devices") or []) if isinstance(data, dict) else []:
                if isinstance(d, dict) and d.get("id") and d.get("public_key"):
                    self._devices[d["id"]] = d

    def _save(self) -> None:
        if self.path is not None:
            write_json_atomic(self.path, {"version": 1, "devices": list(self._devices.values())})

    def add(self, name: str, public_key: str, user_agent: str = "") -> dict:
        load_public_key(public_key)                  # validate before trusting
        with self._lock:
            if len(self._devices) >= MAX_DEVICES:
                raise ValueError(f"at most {MAX_DEVICES} devices can be paired; revoke one first")
            dev = {
                "id": "dev_" + secrets.token_urlsafe(12),
                "name": (name or "Phone").strip()[:48] or "Phone",
                "public_key": public_key,
                "fingerprint": key_fingerprint(public_key),
                "user_agent": user_agent[:160],
                "paired": _now(),
                "last_seen": 0.0,
                "last_addr": "",
            }
            self._devices[dev["id"]] = dev
            self._save()
            return dict(dev)

    def get(self, device_id: str) -> dict | None:
        with self._lock:
            d = self._devices.get(device_id)
            return dict(d) if d else None

    def touch(self, device_id: str, addr: str) -> None:
        with self._lock:
            d = self._devices.get(device_id)
            if d:
                d["last_seen"], d["last_addr"] = _now(), addr
                self._save()

    def rename(self, device_id: str, name: str) -> bool:
        with self._lock:
            d = self._devices.get(device_id)
            if not d:
                return False
            d["name"] = (name or "").strip()[:48] or d["name"]
            self._save()
            return True

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            gone = self._devices.pop(device_id, None)
            if gone:
                self._save()
            return gone is not None

    def all(self) -> list[dict]:
        with self._lock:
            return [dict(d) for d in self._devices.values()]


# ── pairing ──────────────────────────────────────────────────────────────────

class PairingManager:
    """Short-lived single-use codes and the approval queue they feed."""

    def __init__(self):
        self._lock = threading.Lock()
        self._codes: dict[str, float] = {}
        self._requests: dict[str, dict] = {}

    def new_code(self, ttl: float = PAIR_CODE_TTL) -> tuple[str, float]:
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(8))
        exp = _now() + ttl
        with self._lock:
            self._codes = {code: exp}             # a new code retires the old one
        return code, exp

    def cancel_codes(self) -> None:
        with self._lock:
            self._codes.clear()

    def active_code(self) -> tuple[str, float] | None:
        now = _now()
        with self._lock:
            for c, exp in self._codes.items():
                if exp > now:
                    return c, exp
        return None

    def consume(self, code: str) -> bool:
        code = str(code or "").strip().upper().replace("-", "").replace(" ", "")
        now = _now()
        with self._lock:
            exp = self._codes.get(code)
            ok = exp is not None and exp > now
            if exp is not None:
                del self._codes[code]               # single use, success or not
            for c in [c for c, e in self._codes.items() if e <= now]:
                del self._codes[c]
            # constant-time-ish: compare against a dummy when nothing matched
            if not ok:
                hmac.compare_digest(code.encode(), b"XXXXXXXX")
            return ok

    def open_request(self, name: str, public_key: str, addr: str, user_agent: str) -> dict:
        load_public_key(public_key)
        rid = secrets.token_urlsafe(24)
        req = {"id": rid, "name": (name or "Phone").strip()[:48] or "Phone",
               "public_key": public_key, "fingerprint": key_fingerprint(public_key),
               "addr": addr, "user_agent": user_agent[:160],
               "created": _now(), "state": "pending", "device_id": ""}
        with self._lock:
            self._sweep()
            if sum(1 for r in self._requests.values() if r["state"] == "pending") >= 4:
                raise ValueError("too many pending pairing requests")
            self._requests[rid] = req
        return dict(req)

    def _sweep(self) -> None:
        now = _now()
        for rid, r in list(self._requests.items()):
            if now - r["created"] > PAIR_REQUEST_TTL:
                if r["state"] == "pending":
                    r["state"] = "expired"
                if now - r["created"] > PAIR_REQUEST_TTL * 3:
                    del self._requests[rid]

    def get(self, rid: str) -> dict | None:
        with self._lock:
            self._sweep()
            r = self._requests.get(str(rid or ""))
            return dict(r) if r else None

    def pending(self) -> list[dict]:
        with self._lock:
            self._sweep()
            return [dict(r) for r in self._requests.values() if r["state"] == "pending"]

    def decide(self, rid: str, approve: bool, device_id: str = "") -> dict | None:
        with self._lock:
            self._sweep()
            r = self._requests.get(rid)
            if not r or r["state"] != "pending":
                return None
            r["state"] = "approved" if approve else "denied"
            r["device_id"] = device_id
            return dict(r)

    def clear(self) -> None:
        with self._lock:
            self._codes.clear()
            for r in self._requests.values():
                if r["state"] == "pending":
                    r["state"] = "denied"


# ── sessions ─────────────────────────────────────────────────────────────────

class SessionManager:
    def __init__(self, lifetime_s: float = 12 * 3600, idle_s: float = 45 * 60):
        self.lifetime_s, self.idle_s = lifetime_s, idle_s
        self._lock = threading.RLock()
        self._sessions: dict[str, dict] = {}       # sha256(token) -> session
        self._challenges: dict[str, tuple[str, float]] = {}

    @staticmethod
    def _h(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def challenge(self, device_id: str) -> str:
        nonce = secrets.token_urlsafe(24)
        now = _now()
        with self._lock:
            self._challenges = {k: v for k, v in self._challenges.items() if v[1] > now}
            if len(self._challenges) > 512:
                self._challenges.clear()
            self._challenges[nonce] = (device_id, now + CHALLENGE_TTL)
        return nonce

    def take_challenge(self, nonce: str, device_id: str) -> bool:
        with self._lock:
            item = self._challenges.pop(str(nonce or ""), None)
        return bool(item and item[0] == device_id and item[1] > _now())

    def open(self, device: dict, addr: str, user_agent: str = "") -> tuple[str, dict]:
        token = secrets.token_urlsafe(32)
        now = _now()
        sess = {"id": "ses_" + secrets.token_urlsafe(8), "device_id": device["id"],
                "device_name": device.get("name", ""), "addr": addr,
                "user_agent": user_agent[:160], "created": now, "last": now,
                "bytes_in": 0, "bytes_out": 0, "latency_ms": None, "ws": 0}
        with self._lock:
            self._sessions[self._h(token)] = sess
        return token, dict(sess)

    def validate(self, token: str, touch: bool = True) -> dict | None:
        if not token or len(token) > 256:
            return None
        h = self._h(token)
        now = _now()
        with self._lock:
            s = self._sessions.get(h)
            if not s:
                return None
            if now - s["created"] > self.lifetime_s or now - s["last"] > self.idle_s:
                del self._sessions[h]
                return None
            if touch:
                s["last"] = now
            return s

    def end(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(self._h(token or ""), None)

    def end_session_id(self, sid: str) -> list[str]:
        with self._lock:
            gone = [k for k, s in self._sessions.items() if s["id"] == sid]
            for k in gone:
                del self._sessions[k]
            return gone

    def end_device(self, device_id: str) -> int:
        with self._lock:
            gone = [k for k, s in self._sessions.items() if s["device_id"] == device_id]
            for k in gone:
                del self._sessions[k]
            return len(gone)

    def end_all(self) -> int:
        with self._lock:
            n = len(self._sessions)
            self._sessions.clear()
            self._challenges.clear()
            return n

    def all(self) -> list[dict]:
        now = _now()
        with self._lock:
            for k, s in list(self._sessions.items()):
                if now - s["created"] > self.lifetime_s or now - s["last"] > self.idle_s:
                    del self._sessions[k]
            return [dict(s) for s in self._sessions.values()]

    def by_id(self, sid: str) -> dict | None:
        with self._lock:
            for s in self._sessions.values():
                if s["id"] == sid:
                    return s
        return None
