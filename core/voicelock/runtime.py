"""NEXUS Voice Lock — the process-wide service.

    from core.voicelock import runtime
    vl = runtime.get()
    vl.start(log)                    # once, at app start: loads policy, profile, model
    gate = vl.make_gate("mic")       # one per audio source
    vl.verify_wake(samples)          # wake-word check, blocking (detector thread)
    vl.status()                      # for the settings page; never embeddings

MODES
    unenrolled  no profile yet: voice works as it always did, and the first-run
                guide offers enrollment
    off         the owner turned Owner-Only Mode off (after authenticating)
    paused      recovery pause, set after authenticating; ends by itself and
                never survives a restart
    loading     enforcing, model still loading: all speech is held/blocked
    error       enforcing, but the model or the profile cannot be used:
                voice commands are DISABLED (fail closed) — typed commands
                and the desktop keep working, the page explains the recovery
    active      enforcing

Policy (owner_only, level, ...) lives in config/voicelock/policy.vlp,
encrypted and bound to its name like the profile: editing api_keys.json, a
tool calling update_config(), or a tampered file cannot weaken it — a policy
file that does not open reads as the secure defaults.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from collections import deque

import numpy as np

from . import auth, profile as P
from .antispoof import AntiSpoof
from .gate import TIMINGS, SpeakerGate
from .settings import VoiceLockSettings
from .verifier import Verdict, Verifier

_POLICY = "voicelock.policy"


class _Metrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counts: dict[str, int] = {}
        self.verify_ms: deque = deque(maxlen=500)
        self.decision_ms: deque = deque(maxlen=200)     # speech onset -> verdict applied
        self.recent: deque = deque(maxlen=40)            # public verdicts

    def count(self, key: str, n: int = 1) -> None:
        with self.lock:
            self.counts[key] = self.counts.get(key, 0) + n

    @staticmethod
    def _stats(seq) -> dict:
        a = np.asarray(list(seq), np.float64)
        if a.size == 0:
            return {"n": 0}
        return {"n": int(a.size), "median": round(float(np.median(a)), 1),
                "p90": round(float(np.percentile(a, 90)), 1), "max": round(float(a.max()), 1)}

    def summary(self) -> dict:
        with self.lock:
            c = dict(self.counts)
            out = {"counts": c,
                   "verify_ms": self._stats(self.verify_ms),
                   "decision_ms": self._stats(self.decision_ms),
                   "recent": list(self.recent)[-12:]}
        acc, rej = c.get("accepted", 0), c.get("rejected", 0)
        out["live_accept_share"] = round(acc / (acc + rej), 3) if acc + rej else None
        return out


class VoiceLock:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.log = print
        self.settings = VoiceLockSettings()
        self.enrolled = False
        self.profile: P.VoiceProfile | None = None
        self.profile_error = ""
        self.embedder = None
        self.model_state = "not loaded"       # not loaded | loading | ready | failed
        self.model_error = ""
        self.antispoof = AntiSpoof()
        self.metrics = _Metrics()
        self._pause_until = 0.0
        self._listeners: list = []
        self._jobs: queue.Queue = queue.Queue(maxsize=16)
        self._worker: threading.Thread | None = None
        self._gates: list[SpeakerGate] = []
        self._busy_reason = ""
        self._started = False
        self.last_score: dict | None = None

    # ── lifecycle ───────────────────────────────────────────────────────────
    def start(self, log=print, load_model: bool = True) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self.log = log or print
        self._load_policy()
        self._load_profile()
        self._ensure_worker()
        if load_model and (self.enrolled or self.profile is not None):
            self.load_model_async()

    def load_model_async(self) -> None:
        with self._lock:
            if self.model_state in ("loading", "ready"):
                return
            self.model_state = "loading"
        threading.Thread(target=self._load_model, name="voicelock-model", daemon=True).start()

    def load_model_now(self) -> bool:
        with self._lock:
            if self.model_state == "ready":
                return True
            self.model_state = "loading"
        self._load_model()
        return self.model_state == "ready"

    def _load_model(self) -> None:
        from .embedder import EmbedderError, get_embedder
        try:
            emb = get_embedder(self.settings.backend, log=lambda m: self.log(f"SYS: {m}"))
        except EmbedderError as exc:
            with self._lock:
                self.model_state, self.model_error = "failed", str(exc)
            self.log(f"ERR: Voice Lock model unavailable ({exc}). Voice commands are disabled "
                     "until it loads — typed commands still work.")
            self._notify({"type": "status"})
            return
        with self._lock:
            self.embedder, self.model_state, self.model_error = emb, "ready", ""
            if self.profile is not None and self.profile.model != getattr(emb, "model_key", ""):
                self.profile_error = ("Your voice profile was made with a different speaker "
                                      "model. Re-enroll to use this one.")
        self._notify({"type": "status"})

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run_jobs, name="voicelock-verify", daemon=True)
            self._worker.start()

    # ── policy ──────────────────────────────────────────────────────────────
    def _policy_path(self):
        return P.store_dir() / "policy.vlp"

    def _load_policy(self) -> None:
        p = self._policy_path()
        if not p.is_file():
            self.settings, self.enrolled = VoiceLockSettings(), False
            return
        try:
            from core import secretstore
            text = secretstore.reveal(p.read_text(encoding="ascii").strip(), _POLICY, cache=False)
            d = json.loads(text) if text else None
        except Exception:
            d = None
        if not d:
            # Unreadable / tampered: secure defaults, and treat as enrolled so
            # the lock fails closed rather than open.
            self.settings, self.enrolled = VoiceLockSettings(), True
            self.log("ERR: Voice Lock settings could not be opened — using the secure defaults.")
            return
        self.settings = VoiceLockSettings.from_dict(d.get("settings"))
        self.enrolled = bool(d.get("enrolled"))

    def _save_policy(self) -> None:
        from core import secretstore
        P.store_dir().mkdir(parents=True, exist_ok=True)
        text = json.dumps({"settings": self.settings.to_dict(), "enrolled": self.enrolled,
                           "saved": time.time()})
        out = secretstore.protect(text, _POLICY)
        if not secretstore.is_protected(out):
            raise RuntimeError("secure storage is not available")
        tmp = self._policy_path().with_suffix(".tmp")
        tmp.write_text(out, encoding="ascii")
        os.replace(tmp, self._policy_path())

    def _load_profile(self) -> None:
        try:
            self.profile = P.load()
            self.profile_error = ""
            if self.profile is not None and not self.enrolled:
                self.enrolled = True
        except Exception as exc:
            self.profile = None
            self.profile_error = f"Voice profile unreadable: {exc}"
            self.log("ERR: Your voice profile could not be opened. Voice commands are "
                     "disabled — open Voice Lock to recover.")
        if self.enrolled and self.profile is None and not self.profile_error:
            self.profile_error = "Voice profile is missing."

    # ── mode ────────────────────────────────────────────────────────────────
    def mode(self) -> str:
        with self._lock:
            if not self.enrolled and self.profile is None:
                return "unenrolled"
            if not self.settings.owner_only:
                return "off"
            if self._pause_until > time.monotonic():
                return "paused"
            if self.profile is None or self.profile_error:
                return "error"
            if self.model_state == "failed":
                return "error"
            if self.model_state != "ready":
                return "loading"
            return "active"

    def enforcing(self) -> bool:
        return self.mode() in ("active", "loading", "error")

    def capture_busy(self) -> str:
        """Non-empty while the Voice Lock page records (enrollment / test):
        the live session must not hear those sentences."""
        return self._busy_reason

    def set_capture_busy(self, reason: str) -> None:
        self._busy_reason = reason or ""

    # ── verification ────────────────────────────────────────────────────────
    def _verifier(self) -> Verifier | None:
        with self._lock:
            if (self.profile is None or self.embedder is None or self.profile_error
                    or self.model_state != "ready"):
                return None
            return Verifier(self.profile, self.embedder, self.antispoof)

    def verify_now(self, samples: np.ndarray, kind: str = "test", can_wait: bool = False,
                   level: str | None = None, margin: float = 0.0) -> Verdict | None:
        v = self._verifier()
        if v is None:
            return None
        s = self.settings
        verdict = v.verify(samples, kind=kind, level=level or s.level, can_wait=can_wait,
                           anti_spoof=s.anti_spoof and kind != "test",
                           background_rejection=s.background_rejection, margin=margin)
        self._record(verdict)
        return verdict

    def _record(self, v: Verdict) -> None:
        if v is None:
            return
        self.metrics.verify_ms.append(v.ms)
        pub = v.public()
        pub["t"] = time.time()
        self.metrics.recent.append(pub)
        if v.decided:
            key = "accepted" if v.accepted else "rejected"
            self.metrics.count(f"{v.kind}_{key}")
            if v.kind in ("initial", "wake", "remote"):
                self.metrics.count(key)
            if not v.accepted and v.reason.startswith("possible recording"):
                self.metrics.count("spoof_rejected")
            if not v.accepted and v.reason == "more than one voice":
                self.metrics.count("multi_voice_rejected")
        self.last_score = pub
        self._notify({"type": "verdict", "verdict": pub})

    def verify_wake(self, samples: np.ndarray) -> Verdict | None:
        """Wake-word audio: True only for the owner. Fails closed."""
        mode = self.mode()
        if mode in ("unenrolled", "off", "paused"):
            return Verdict(True, True, 0.0, 0.0, f"voice lock {mode}", "wake")
        v = self.verify_now(samples, kind="wake", can_wait=False)
        if v is not None and v.accepted:
            self._remember(samples, v)
        return v

    def _remember(self, samples, v: Verdict) -> None:
        try:
            self.antispoof.remember(np.asarray(samples, np.float32), v.embedding)
        except Exception:
            pass

    def _remember_utterance(self, samples) -> None:
        """A whole accepted utterance ended: fingerprint it (RAM only)."""
        try:
            self.antispoof.remember(np.asarray(samples, np.float32), None)
        except Exception:
            pass

    def _submit(self, samples, kind, can_wait, callback) -> None:
        try:
            self._jobs.put_nowait((samples, kind, can_wait, callback, time.monotonic()))
        except queue.Full:
            callback(None)

    def _run_jobs(self) -> None:
        while True:
            samples, kind, can_wait, callback, t_q = self._jobs.get()
            verdict = None
            try:
                mode = self.mode()
                if mode == "loading":
                    # Wait for the model rather than reject the owner's first
                    # words after start-up (bounded).
                    deadline = time.monotonic() + 8.0
                    while self.mode() == "loading" and time.monotonic() < deadline:
                        time.sleep(0.05)
                    mode = self.mode()
                if mode == "active":
                    verdict = self.verify_now(samples, kind=kind, can_wait=can_wait,
                                              margin=0.06 if kind == "recheck" else 0.0)
                elif mode in ("unenrolled", "off", "paused"):
                    verdict = Verdict(True, True, 0.0, 0.0, f"voice lock {mode}", kind)
            except Exception as exc:
                self.log(f"ERR: Voice Lock verification failed ({type(exc).__name__}).")
                verdict = None
            try:
                callback(verdict)
            except Exception:
                pass

    def make_gate(self, name: str = "mic") -> SpeakerGate:
        g = SpeakerGate(self._submit, name=name, timing=TIMINGS[self.settings.level],
                        remember=self._remember_utterance)
        with self._lock:
            self._gates.append(g)
        return g

    def note_decision(self, onset: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if onset:
            self.metrics.decision_ms.append((now - onset) * 1000)

    def note_event(self, key: str) -> None:
        self.metrics.count(key)
        self._notify({"type": "event", "event": key})

    # ── listeners (UI) ──────────────────────────────────────────────────────
    def subscribe(self, fn) -> None:
        with self._lock:
            self._listeners.append(fn)

    def unsubscribe(self, fn) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def _notify(self, msg: dict) -> None:
        for fn in list(self._listeners):
            try:
                fn(msg)
            except Exception:
                pass

    # ── status ──────────────────────────────────────────────────────────────
    def status(self) -> dict:
        prof = self.profile.public_status() if self.profile is not None else None
        emb = self.embedder
        out = {
            "mode": self.mode(),
            "settings": self.settings.to_dict(),
            "enrolled": self.enrolled,
            "profile": prof,
            "profile_error": self.profile_error,
            "model_state": self.model_state,
            "model_error": self.model_error,
            "model": getattr(emb, "label", ""),
            "device": getattr(emb, "device", ""),
            "model_load_ms": round(getattr(emb, "load_ms", 0.0), 0),
            "antispoof": self.antispoof.status(),
            "has_pin": auth.has_pin(),
            "paused_s": max(0, int(self._pause_until - time.monotonic())),
            "last": self.last_score,
            "metrics": self.metrics.summary(),
        }
        try:
            import psutil
            proc = psutil.Process()
            out["process"] = {"rss_mb": round(proc.memory_info().rss / 1e6, 1),
                              "threads": proc.num_threads()}
        except Exception:
            pass
        return out

    # ── protected operations ────────────────────────────────────────────────
    def _need_ticket(self, ticket) -> None:
        if not auth.valid(ticket):
            raise PermissionError("Authenticate first (Windows Hello or your recovery PIN).")

    def update_settings(self, values: dict, ticket: str | None = None) -> VoiceLockSettings:
        new = VoiceLockSettings.from_dict({**self.settings.to_dict(), **(values or {})})
        if new.weaker_than(self.settings) and self.enrolled:
            self._need_ticket(ticket)
        if new.backend != self.settings.backend and self.enrolled:
            self._need_ticket(ticket)
        with self._lock:
            backend_changed = new.backend != self.settings.backend
            self.settings = new
            for g in self._gates:
                g.set_timing(TIMINGS[new.level])
        self._save_policy()
        if backend_changed:
            with self._lock:
                self.model_state, self.embedder = "not loaded", None
            self.load_model_async()
        self._notify({"type": "status"})
        return new

    def set_first_run(self, value: str) -> None:
        with self._lock:
            self.settings.first_run = value
        try:
            self._save_policy()
        except Exception as exc:
            self.log(f"ERR: Voice Lock setting not saved ({exc}).")

    def pause(self, minutes: float, ticket: str | None) -> None:
        self._need_ticket(ticket)
        with self._lock:
            self._pause_until = time.monotonic() + max(1.0, minutes) * 60
        self.log(f"SYS: Voice Lock paused for {minutes:.0f} minutes (recovery).")
        self._notify({"type": "status"})

    def resume(self) -> None:
        with self._lock:
            self._pause_until = 0.0
        self._notify({"type": "status"})

    def save_profile(self, prof: P.VoiceProfile, ticket: str | None = None,
                     recordings: list | None = None, retain: bool = False) -> None:
        """First enrollment needs no ticket; replacing an existing one does."""
        if self.enrolled or self.profile is not None:
            self._need_ticket(ticket)
        if self.enrolled or self.profile is not None:
            P.delete()
        P.save(prof)
        if retain and recordings:
            P.retain_recordings(recordings)
        with self._lock:
            self.profile = prof
            self.profile_error = ""
            self.enrolled = True
            self.settings.retain_recordings = bool(retain)
            self.settings.first_run = "done"
            self.antispoof.forget()
        self._save_policy()
        self.log("SYS: Voice Lock — your voice profile is saved. Owner-Only Mode is on.")
        self._notify({"type": "status"})

    def delete_profile(self, ticket: str | None) -> None:
        self._need_ticket(ticket)
        P.delete()
        with self._lock:
            self.profile = None
            self.profile_error = ""
            self.enrolled = False
            self.settings.first_run = "later"
            self.antispoof.forget()
        self._save_policy()
        self.log("SYS: Voice Lock — voice profile deleted.")
        self._notify({"type": "status"})

    def reload(self) -> None:
        self._load_policy()
        self._load_profile()
        self._notify({"type": "status"})


_instance: VoiceLock | None = None
_ilock = threading.Lock()


def get() -> VoiceLock:
    global _instance
    with _ilock:
        if _instance is None:
            _instance = VoiceLock()
        return _instance


def _reset_for_tests() -> None:
    global _instance
    with _ilock:
        _instance = None
