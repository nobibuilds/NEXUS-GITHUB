"""core/execution.py — execution IDs, duplicate suppression and a structured log
for every tool call.

WHY
    Live voice models sometimes emit the same function call twice: once while
    the user is still finishing the sentence and again after, or once per
    reconnect. For "open Chrome" that is two windows; for "move the file" the
    second call fails and gets reported as the outcome. The desktop lock in
    core/desktop_session.py serialises foreground actions, but it does not know
    that two calls are the same request.

WHAT
    begin(name, args) -> Ticket | Duplicate
        Ticket     a new execution with an id ("x-<8 hex>")
        Duplicate  the same tool with the same arguments is still running, or
                   finished less than DUPLICATE_WINDOW seconds ago; it carries
                   the earlier execution's id and result instead of running
                   again
    finish(ticket, result)
        records the outcome (status and verified flag from the outcome header)
        and appends one JSON line to logs/executions.jsonl

    The log stores the tool, the argument NAMES and sizes, status, verified and
    timing — never argument values, which can hold private text. It rotates at
    2 MB (one previous file kept).

    Read-only tools (memory lookups, status queries, listings) are not
    de-duplicated: asking twice is harmless and may be intentional.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

DUPLICATE_WINDOW = 2.5          # seconds after completion
_MAX_LOG = 2_000_000
_READ_ONLY = {"operator_probe", "recall_memory", "system_status", "automation_status", "screen_process", "weather_report",
              "undo"}
_READ_ACTIONS = {"list", "status", "result", "agents", "info", "read", "active", "context", "inspect",
                 "architecture", "schedule_status", "download_status", "stats", "search_status"}


@dataclass
class Ticket:
    id: str
    name: str
    key: str
    started: float = field(default_factory=time.monotonic)
    wall: float = field(default_factory=time.time)
    arg_shape: dict = field(default_factory=dict)
    origin: dict = field(default_factory=dict)      # request, session, turn and call ids


@dataclass
class Duplicate:
    id: str
    name: str
    result: str | None          # None while the first call is still running


_lock = threading.Lock()
_running: dict[str, Ticket] = {}
_recent: dict[str, tuple[float, str, str]] = {}      # key -> (finished, id, result)
_counts = {"executions": 0, "duplicates": 0, "failed": 0, "verified": 0}
_log_path: Path | None = None


def _key(name: str, args: dict) -> str:
    try:
        blob = json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        blob = repr(args)
    blob = " ".join(blob.lower().split())
    return hashlib.sha256(f"{name}\x00{blob}".encode("utf-8")).hexdigest()[:24]


def _dedupable(name: str, args: dict) -> bool:
    if name=="desktop_context" and args.get("action") in ("ocr","point","table","highlight","previous"):
        return False
    if name in _READ_ONLY:
        return False
    action = str((args or {}).get("action") or "").strip().lower()
    return action not in _READ_ACTIONS


def is_read_only(name: str, args: dict | None) -> bool:
    # undo is never de-duplicated, but it does change things.
    return name != "undo" and not _dedupable(name, args or {})


def log_path() -> Path:
    global _log_path
    if _log_path is None:
        try:
            from core.paths import data_dir
            base = Path(data_dir())
        except Exception:
            base = Path(__file__).resolve().parent.parent
        _log_path = base / "logs" / "executions.jsonl"
    return _log_path


def set_log_path(path) -> None:
    """Tests point the log at a temporary folder."""
    global _log_path
    _log_path = Path(path) if path else None


def begin(name: str, args: dict | None, origin: dict | None = None) -> Ticket | Duplicate:
    args = dict(args or {})
    key = _key(name, args)
    now = time.monotonic()
    with _lock:
        for k, (t, _, _) in list(_recent.items()):
            if now - t > DUPLICATE_WINDOW:
                del _recent[k]
        if _dedupable(name, args):
            live = next((t for t in _running.values() if t.key == key), None)
            if live is not None:
                _counts["duplicates"] += 1
                return Duplicate(live.id, name, None)
            # Two clicks or a retried call within the window are one order. A
            # person who asks again in other words is not (core/live_turns.py).
            if key in _recent and not (origin or {}).get("again"):
                _counts["duplicates"] += 1
                _, xid, result = _recent[key]
                return Duplicate(xid, name, result)
        ticket = Ticket(id="x-" + uuid.uuid4().hex[:8], name=name, key=key, origin=dict(origin or {}),
                        arg_shape={k: (len(v) if isinstance(v, (str, list, dict)) else type(v).__name__)
                                   for k, v in args.items()})
        _running[ticket.id] = ticket
        _counts["executions"] += 1
        return ticket


def finish(ticket: Ticket, result: str) -> dict:
    from core import outcome
    header = outcome.fields(result)
    status = header.get("status") or "unstructured"
    verified = outcome.verified(result)
    ms = round((time.monotonic() - ticket.started) * 1000)
    with _lock:
        _running.pop(ticket.id, None)
        # Only an execution that DID something is replayed to a repeat. A failed
        # call, a question or a pending confirmation may legitimately be retried.
        if status in ("done", "started", "unverified") and header.get("pending") != "true" \
                and "[CONFIRMATION_PENDING]" not in str(result):
            _recent[ticket.key] = (time.monotonic(), ticket.id, result)
        if status == "failed":
            _counts["failed"] += 1
        if verified:
            _counts["verified"] += 1
    row = {"id": ticket.id, "tool": ticket.name, "args": ticket.arg_shape, "status": status,
           "verified": verified, "ms": ms,
           "t": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ticket.wall))}
    if ticket.origin:
        row["origin"] = ticket.origin
    _append(row)
    return row


def _append(row: dict) -> None:
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > _MAX_LOG:
            old = path.with_suffix(".jsonl.1")
            if old.exists():
                old.unlink()
            path.rename(old)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass                     # logging must never break a tool call


def duplicate_result(dup: Duplicate) -> str:
    from core import outcome
    if dup.result is None:
        return outcome.started(dup.name, duplicate_of=dup.id,
                               note="the same request is already running; it was not started twice")
    return dup.result + f"\n(duplicate call suppressed: same request as {dup.id})"


def running() -> list[dict]:
    with _lock:
        return [{"id": t.id, "tool": t.name, "seconds": round(time.monotonic() - t.started, 1)}
                for t in _running.values()]


def stats() -> dict:
    with _lock:
        return dict(_counts, running=len(_running))


def reset() -> None:
    with _lock:
        _running.clear()
        _recent.clear()
        for k in _counts:
            _counts[k] = 0
