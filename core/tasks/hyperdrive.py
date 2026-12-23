"""Shared scheduler for agent rounds, research, exports and Operator missions.

Only independent reads from an already authorized tool list can overlap.
A write, an unknown tool or a planner checkpoint ends a read batch.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import copy_context

from core.tasks import web

NETWORK = ThreadPoolExecutor(5, "nexus-reads", initializer=web.pooled_worker)
OFFICE = ThreadPoolExecutor(2, "nexus-export")
READS = frozenset({"search_web", "fetch_page", "read_input", "system_snapshot", "running_apps"})
_guard = threading.Lock()
_workers = 0
_timer = None
_previous = None


@contextmanager
def responsive():
    """Windows' default wait granularity can exceed an entire audio block.
    Balance the process timer request even across overlapping tasks and exceptions.
    """
    global _workers, _timer, _previous
    # Serial tasks contend for the interpreter just as parallel ones do.
    if sys.platform != "win32":
        yield
        return
    with _guard:
        if not _workers:
            try:
                import ctypes
                mm = ctypes.windll.winmm
                if mm.timeBeginPeriod(1) == 0:
                    _timer = mm
            except (OSError, AttributeError):
                pass
            if _timer and sys.getswitchinterval() > .001:
                _previous = sys.getswitchinterval()
                sys.setswitchinterval(.001)
        _workers += 1
    try:
        yield
    finally:
        with _guard:
            _workers -= 1
            if not _workers:
                if _previous is not None and abs(sys.getswitchinterval()-.001) < 1e-8:
                    sys.setswitchinterval(_previous)
                _previous = None
                if _timer is not None:
                    _timer.timeEndPeriod(1)
                    _timer = None


def live_groups(calls, parallel):
    """Voice-provider calls retain provider order and all desktop barriers."""
    group = []
    for call in calls:
        if parallel and getattr(call, "name", None) in {"system_status", "operator_probe", "weather_report", "web_search"}:
            group.append(call)
            if len(group) == 3:
                yield group
                group = []
        else:
            if group:
                yield group
                group = []
            yield [call]
    if group:
        yield group


def signature(call):
    return call["name"] + json.dumps(call.get("args") or {}, sort_keys=True, ensure_ascii=False)


def _read(tools, call, flags):
    if flags["halt"]:
        return None
    from core.tasks.tools import TaskTools
    # Keep research source numbering, redirects and file writes on the owner
    # thread, in request order. A cancelled read never publishes a stale page.
    pages = []
    if isinstance(tools, TaskTools) and call["name"] == "fetch_page":
        from copy import copy
        tools = copy(tools)
        tools.on_page = lambda url, doc: pages.append((url, doc))
    start = time.perf_counter()
    result = tools.execute(call["name"], call.get("args") or {})
    return result, pages, time.perf_counter()-start


def ordered(calls, tools, seen, flags, meter=None, *, read_deadline=None):
    """Yield in original order. Callers execute serial steps and commit receipts
    before the generator is advanced. Never fan out across a side effect.
    """
    index = 0
    while index < len(calls) and not flags["halt"]:
        first = calls[index]
        # Even serial research needs a cancellable wait for slow public sites.
        bounded = read_deadline is not None and first["name"] in {"search_web", "fetch_page"}
        if (not meter and not bounded) or first["name"] not in READS:
            yield first, None
            index += 1
            continue
        end = index
        while end < min(index+(4 if meter else 1), len(calls)) and calls[end]["name"] in READS:
            end += 1
        group = calls[index:end]
        pending = {}
        try:
            for call in group:
                key = signature(call)
                if (key not in seen and key not in pending and not flags["halt"]
                        and (read_deadline is None or time.monotonic() < read_deadline)):
                    pending[key] = NETWORK.submit(copy_context().run, _read, tools, call, flags)
            for pos, call in enumerate(group):
                if flags["halt"]:
                    return
                key = signature(call)
                if read_deadline is not None and time.monotonic() >= read_deadline:
                    from core import outcome
                    yield call, outcome.failed(call["name"], "Read budget spent. Reserving time for the report.")
                    continue
                if key not in pending:
                    yield call, None
                    continue
                future = pending[key]
                while not future.done():
                    if flags["halt"] or flags.get("cancel"):
                        return
                    if read_deadline is not None and time.monotonic() >= read_deadline:
                        break
                    if meter:
                        meter("Reading", [c["name"] for c in group[pos:] if signature(c) in pending
                                          and pending[signature(c)].running()])
                    wait([future], timeout=.1)
                if read_deadline is not None and time.monotonic() >= read_deadline:
                    from core import outcome
                    yield call, outcome.failed(call["name"], "Read deadline reached. Reserving time for the report.")
                    continue
                result = future.result()
                if flags["halt"] or result is None:
                    return
                pending.pop(key)
                value, pages, elapsed = result
                for url, doc in pages:
                    if tools.on_page:
                        tools.on_page(url, doc)
                if meter:
                    meter("Reading", [], call["name"], elapsed)
                yield call, value
        finally:
            for job in pending.values():
                job.cancel()
        index = end


class Meter:
    """Runtime-only progress. Keep polling and task-file writes off the audio loop."""
    def __init__(self, store, tid):
        self.store, self.tid = store, tid
        self.start = time.perf_counter()
        self.completed = self.calls = 0
        self.last = ""

    def __call__(self, stage, active=(), tool="", elapsed=0.):
        if tool:
            self.completed += 1
            self.last = f"{tool} {elapsed*1000:.0f} ms"
        self.store.activity(self.tid, dict(stage=stage, active=list(active),
                            completed=self.completed, ai=self.calls, last=self.last,
                            elapsed=round(time.perf_counter()-self.start, 3)))

    def model(self, ask):
        def invoke(*args, **kwargs):
            self.calls += 1
            self("Model turn", ["planner"])
            return ask(*args, **kwargs)
        return invoke
