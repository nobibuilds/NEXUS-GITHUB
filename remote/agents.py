"""remote/agents.py — the phone's view of NEXUS background agents.

Uses the existing task engine (core/tasks) — the same queue the desktop and
the voice assistant use, so a task assigned from the phone shows up on the
desktop's agent workspace and keeps running when the phone disconnects (as
long as NEXUS runs). Nothing here starts a second agent system.
"""
from __future__ import annotations

from pathlib import Path

_FIELDS = ("id", "agent", "title", "status", "origin", "created", "started", "finished",
           "error", "report", "deliver")


def _engine():
    from core.tasks import desktop
    return desktop.engine() or desktop.ensure()


def _row(t: dict, detail: bool = False) -> dict:
    row = {k: t.get(k) for k in _FIELDS}
    budget, used = t.get("budget") or {}, t.get("used") or {}
    rounds = max(1, int(budget.get("rounds") or 1))
    row["progress"] = 1.0 if t.get("status") == "done" else min(0.99, int(used.get("rounds") or 0) / rounds)
    row["rounds"] = [int(used.get("rounds") or 0), rounds]
    row["seconds"] = round(float(used.get("seconds") or 0))
    row["task"] = (t.get("task") or "")[:300]
    if t.get("operator"):
        row["agent"] = "operator"
        if t.get("via") != "nexus-remote":
            row.update(title="Local Operator", task="", error="", report=None, result="", events=[], files=[])
            return row
        state = t.get("op_state") or {}
        count = state.get("completed",0)
        remaining = len(state.get("upcoming",[]))
        row.update(phase=state.get("phase",t.get("status")),completed=count,remaining=remaining,
                   recoveries=state.get("repairs",0),active_tool=state.get("tool",""))
        if t.get("status")!="done":
            row["progress"] = min(.99,count/max(1,count+remaining))
    if detail:
        row["result"] = (t.get("result") or "")[:20000]
        row["events"] = (t.get("events") or [])[-40:]
        row["files"] = output_files(t)
    return row


def output_files(t: dict) -> list[dict]:
    out = []
    rep = t.get("report")
    if rep and Path(rep).is_file():
        out.append({"name": Path(rep).name, "kind": "report", "size": Path(rep).stat().st_size})
    for fmt, path in sorted((t.get("exports") or {}).items()):
        if isinstance(path, str) and Path(path).is_file():
            out.append({"name": Path(path).name, "kind": f"report-{fmt}", "size": Path(path).stat().st_size})
    try:
        wd = _engine().store.workdir(t["id"])
        if wd.is_dir():
            for p in sorted(wd.rglob("*")):
                if p.is_file() and "inputs" not in p.relative_to(wd).parts and not p.name.endswith(".json"):
                    out.append({"name": p.relative_to(wd).as_posix(), "kind": "output", "size": p.stat().st_size})
                if len(out) > 40:
                    break
    except Exception:
        pass
    return out


def resolve_output(tid: str, name: str) -> Path | None:
    """A file a task produced — its report or something in its work folder."""
    from core.tasks import desktop
    t = _engine().get(str(tid))
    if not t:
        return None
    rep = t.get("report")
    if rep and Path(rep).name == name and Path(rep).is_file():
        p = Path(rep).resolve()
        if p.is_relative_to(desktop.reports_dir().resolve()):
            return p
    for path in (t.get("exports") or {}).values():
        if isinstance(path, str) and Path(path).name == name and Path(path).is_file():
            p = Path(path).resolve()
            if p.is_relative_to(desktop.reports_dir().resolve()):
                return p
    wd = _engine().store.workdir(t["id"]).resolve()
    p = (wd / name).resolve()
    if p.is_relative_to(wd) and p.is_file() and "inputs" not in p.relative_to(wd).parts:
        return p
    return None


def agents() -> list[dict]:
    try:
        from core.features import enabled
        options = [{"name": "operator", "description": "System metrics and routine app windows"}] if enabled("operator_missions") else []
        return options + [{"name": k, "description": (getattr(v, "description", "") or "")[:160]}
                for k, v in sorted(_engine().agents().items())]
    except Exception:
        return [{"name": "general", "description": ""}]


def list_tasks(limit: int = 50) -> list[dict]:
    return [_row(t) for t in _engine().list(limit)]


def get(tid: str) -> dict | None:
    t = _engine().get(str(tid))
    return _row(t, detail=True) if t else None


def start(text: str, agent: str = "auto", minutes=None) -> dict:
    t = _engine().start(str(text)[:4000], agent=agent or "auto", minutes=minutes,
                        deliver="panel", origin="desk", extra={"via": "nexus-remote"})
    return _row(t)


def control(tid: str, action: str, note: str = "") -> bool:
    eng = _engine()
    task = eng.get(tid)
    if task and task.get("operator"):
        if task.get("via") != "nexus-remote" or action not in {"cancel", "pause", "resume"}:
            raise ValueError("Use desktop controls for this mission")
    if action == "cancel":
        return eng.cancel(tid)
    if action == "finish":
        return eng.cancel(tid, finish=True)
    if action == "pause":
        return bool(eng.pause(tid))
    if action == "resume":
        return bool(eng.resume(tid))
    if action == "steer":
        return eng.steer(tid, note[:1000])
    raise ValueError("unknown action")
