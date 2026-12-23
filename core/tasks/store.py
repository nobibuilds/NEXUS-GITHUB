"""core/tasks/store.py — tasks on disk, one JSON file each, written atomically.

A task is a small `<id>.json` holding what the task is and where it has got to
(the part the interface reads every couple of seconds), and one or more
`<id>[.<key>].turns.json` files holding model conversations — its checkpoints,
read only by the worker. Keeping them apart means listing tasks never parses a
conversation full of web pages. A research task keeps one conversation per
sub-question, hence the key.

Written through a temporary file and a rename, so a crash or a power cut
mid-write leaves the previous version rather than half of a new one.
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path, PureWindowsPath

_MAX_EVENTS = 200
_KEEP_FINISHED = 100


def _valid_part(value) -> bool:
    return (isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None
            and not PureWindowsPath(value).is_reserved())


def new_id() -> str:
    return f"t{time.strftime('%m%d')}{secrets.token_hex(3)}"


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    # A virus scanner or an indexer can hold the target for a moment on Windows;
    # one of those should cost a retry, not a lost checkpoint.
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (ValueError, OSError) as exc:
        print(f"[Tasks] Cannot read {path.name} ({type(exc).__name__})")
        return default


def _valid_task(row):
    """A malformed row must not break polling or the GUI for healthy tasks."""
    if row.get("status") not in ("queued", "scheduled", "paused", "running", "done",
                                 "failed", "cancelled", "waiting_quota"):
        return False
    if any(not isinstance(row.get(k), str) for k in
           ("agent", "title", "task", "error", "result", "report")):
        return False
    if not isinstance(row.get("depends_on", []), list) or not all(
            _valid_part(tid) for tid in row.get("depends_on", [])):
        return False
    if not isinstance(row.get("events"), list):
        return False
    try:
        numbers = [row["created"], row.get("quota_until", 0), row.get("not_before", 0),
                   row.get("attempts", 0), row["budget"]["rounds"], row["budget"]["minutes"],
                   row["used"]["seconds"], row["used"]["rounds"]]
        if any(not isinstance(v, (float, int)) or not math.isfinite(v) for v in numbers):
            return False
        for event in row["events"]:
            time.localtime(event["t"])
            if not isinstance(event["text"], str) or not isinstance(event["kind"], str):
                return False
    except (KeyError, ValueError, OverflowError, OSError, TypeError):
        return False
    return True


class TaskStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._tasks: dict[str, dict] = {}
        self._activity = {}
        for path in self.root.glob("*.json"):
            if path.name.endswith(".turns.json"):
                continue
            data = read_json(path, None)
            if isinstance(data, dict) and _valid_part(data.get("id")) and data["id"] == path.stem:
                if not _valid_task(data):
                    print(f"[Tasks] Invalid task left untouched: {path.name}")
                    continue
                self._tasks[data["id"]] = data

    # ── tasks ────────────────────────────────────────────────────────────────
    def _path(self, tid: str) -> Path:
        return self.workdir(tid).with_suffix(".json")

    def workdir(self, tid: str) -> Path:
        if not _valid_part(tid):
            raise ValueError("Invalid task ID")
        return self.root / tid

    def create(self, task: dict) -> dict:
        with self._lock:
            snapshot = json.loads(json.dumps(task))
            write_json(self._path(snapshot["id"]), snapshot)
            self._tasks[snapshot["id"]] = snapshot
            self._prune()
            return json.loads(json.dumps(task))

    def activity(self, tid, sample):
        with self._lock:
            if sample is None:
                self._activity.pop(tid, None)
            elif (self._tasks.get(tid) or {}).get("status") == "running":
                self._activity[tid] = sample

    def get(self, tid: str) -> dict | None:
        with self._lock:
            t = self._tasks.get(str(tid or ""))
            if t and tid in self._activity:
                t = dict(t, drive=self._activity[tid])
            return json.loads(json.dumps(t)) if t else None

    def mutate(self, tid: str, fn) -> dict | None:
        """Change a task under the lock and write it. `fn(task)` edits in place."""
        with self._lock:
            t = self._tasks.get(tid)
            if t is None:
                return None
            t = json.loads(json.dumps(t))
            fn(t)
            if t["id"] != tid:
                raise ValueError("Task ID cannot change")
            if len(t.get("events") or []) > _MAX_EVENTS:
                t["events"] = t["events"][-_MAX_EVENTS:]
            write_json(self._path(tid), t)
            self._tasks[tid] = t
            return json.loads(json.dumps(t))

    def update(self, tid: str, **fields) -> dict | None:
        return self.mutate(tid, lambda t: t.update(fields))

    def all(self) -> list[dict]:
        with self._lock:
            return sorted((json.loads(json.dumps(t)) for t in self._tasks.values()),
                          key=lambda t: t.get("created", 0))

    def latest(self, limit):
        with self._lock:
            rows = sorted(self._tasks.values(), key=lambda row: row.get("created", 0))
            return json.loads(json.dumps(rows[::-1][:limit]))

    def missions(self,limit=60):
        """Copy only mission fields used by the GUI, never whole reports or attachments."""
        with self._lock:
            rows = sorted((t for t in self._tasks.values() if t.get("operator") or t.get("operator_report")),
                          key=lambda t:t["created"],reverse=True)
            fields=("id","status","title","error","priority","op_state","operator","operator_report","events","performance")
            result = [{k:t[k] for k in fields if k in t} for t in rows[:limit]]
            for row in result:
                if row["id"] in self._activity:
                    row["drive"] = self._activity[row["id"]]
            return json.loads(json.dumps(result))

    def pending(self):
        """Avoid serializing completed reports on every scheduler tick."""
        with self._lock:
            rows = [{k:t.get(k) for k in ("id","status","created","not_before","quota_until","wrap_up","priority")}
                    | {"depends_on":list(t.get("depends_on") or [])}
                    for t in self._tasks.values() if t.get("status") in ("scheduled","queued","waiting_quota")]
        return sorted(rows,key=lambda t:(-{"high":2,"normal":1,"low":0}.get(str(t.get("priority")),1),t["created"] or 0))

    def dashboard(self, limit: int = 12) -> tuple[list[dict], list[str]]:
        """Current task labels and running agent names, without copying reports or turns."""
        with self._lock:
            tasks = sorted(self._tasks.values(), key=lambda t: (
                t.get("status") == "running", t.get("created", 0)
            ), reverse=True)
            running = [t.get("agent", "") for t in tasks if t.get("status") == "running"]
            rows = [{k: t.get(k, "") for k in ("id", "title", "status", "agent")}
                    for t in tasks[:limit]]
            for row in rows:
                if row["id"] in self._activity:
                    row["drive"] = dict(self._activity[row["id"]])
            return rows, running

    # ── checkpoints ──────────────────────────────────────────────────────────
    def _turns_path(self, tid: str, key: str = "") -> Path:
        path = self.workdir(tid)
        if key and not _valid_part(key):
            raise ValueError("Invalid checkpoint key")
        return path.with_suffix(f".{key}.turns.json" if key else ".turns.json")

    def load_turns(self, tid: str, key: str = "") -> list:
        data = read_json(self._turns_path(tid, key), [])
        return data if isinstance(data, list) else []

    def save_turns(self, tid: str, turns: list, key: str = "") -> None:
        with self._lock:
            write_json(self._turns_path(tid, key), turns)

    # ── housekeeping ─────────────────────────────────────────────────────────
    def _prune(self) -> None:
        """Keep the newest finished tasks; their reports live on regardless."""
        finished = sorted((t for t in self._tasks.values()
                           if t.get("status") in ("done", "failed", "cancelled")),
                          key=lambda t: t.get("created", 0))
        retained = {key for task in self._tasks.values() if task["status"] not in ("done", "failed", "cancelled")
                    for key in task.get("depends_on", [])}
        for t in finished[:-_KEEP_FINISHED]:
            if t["id"] in retained:
                continue
            tid = t["id"]
            self._tasks.pop(tid, None)
            for p in [self._path(tid)] + list(self.root.glob(f"{tid}.*turns.json")):
                try:
                    p.unlink()
                except OSError:
                    pass
            shutil.rmtree(self.workdir(tid), ignore_errors=True)
