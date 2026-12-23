"""Process-wide controls for foreground desktop actions."""
from contextlib import contextmanager
from threading import Event, Lock, RLock, local
from weakref import WeakSet

_remote_inputs = WeakSet()

from core import outcome

_guard = Lock()
_input = RLock()
_current = local()
_epoch = Event()
_stopped = False
_grants = set()
_results = {}
_verified = {}
_INPUT = {"notepad_document", "desktop_context", "file_controller", "confirmed_action", "desktop_workflow", "open_app", "window_control", "computer_control", "computer_settings",
          "browser_control", "flight_finder", "game_updater", "send_message", "video_player",
          "youtube_video", "project_workspace", "desktop_control"}


def permission(name):
    if name in {"desktop_context", "desktop_workflow", "project_workspace", "file_controller"}:
        return "scope-specific sharing or dashboard approval, serialized foreground operations"
    if name == "flight_finder":
        return "screen sharing and dashboard approval for browser and provider access"
    if name in _INPUT:
        return "foreground desktop, approval for sensitive operations"
    if name in {"file_processor", "code_helper", "dev_agent", "image_objects"}:
        return "local files and scope-specific approval"
    return {"screen_process": "dashboard screen or camera grant", "close_camera": "camera control",
            "system_status": "read system telemetry", "web_search": "network search",
            "weather_report": "network lookup", "save_memory": "write memory",
            "recall_memory": "read memory", "automation_status": "read tool registry",
            "background_tasks": "agent-specific tool permissions and report sharing approval",
            "productivity": "local planner",
            "routines": "local schedules with action-specific permissions",
            "undo": "read stack or reverse the last change", "shutdown_jarvis": "assistant exit",
            "manage_monitor": "local topic list and public news requests"
            }.get(name, "handler-defined")


def stop():
    global _stopped
    with _guard:
        _stopped = True
        _epoch.set()
        _grants.clear()
    from core.omnivision import engine
    engine.clear()
    for controller in tuple(_remote_inputs):
        if controller.held_buttons or controller.held_keys:
            controller.release_all("NEXUS emergency stop")


def resume():
    global _stopped, _epoch
    with _guard:
        _epoch = Event()
        _stopped = False


def stopped():
    return _stopped


def grant(kind, enabled):
    with _guard:
        if enabled and not _stopped:
            _grants.add(kind)
        else:
            _grants.discard(kind)
    if kind == "screen" and not enabled:
        from core.omnivision import engine
        engine.clear()


def check():
    mission = getattr(_current, "operator", None)
    if mission is not None:
        mission.check()
    if _stopped or getattr(_current, "token", _epoch).is_set():
        raise RuntimeError("Desktop automation stopped by user")


def wait(seconds):
    token = getattr(_current, "token", _epoch)
    token.wait(max(0, seconds))
    check()


def capture(kind):
    check()
    if kind=="screen" and kind not in _grants:
        # One local visual step only. Never grants provider, preview or remote capture.
        mission = getattr(_current,"operator",None)
        if mission and not mission.guard and mission.pending and mission.active=="desktop_context":
            from core import command_scope, operator_plan
            cmd = command_scope.current()
            item = mission.pending[0]
            if (cmd and cmd is mission.command and cmd.valid() and cmd.text==mission.objective
                    and item["op"] in {"active","read","ocr","point","highlight","table","invoke","field"}
                    and (item in (operator_plan.local(cmd.text) or []) or
                         (item["op"]=="ocr" and mission.repairs and mission.history[-1]["action"]=="read"
                          and operator_plan.step("read") in (operator_plan.local(cmd.text) or [])))):
                return
    if kind not in _grants:
        raise PermissionError(f"Enable {kind} sharing in the NEXUS dashboard first")


def describe(declarations):
    with _guard:
        return [dict(d, permission=permission(d["name"]),
                     status=_results.get(d["name"], "idle"),
                     verified=_verified.get(d["name"], False)) for d in declarations]


def record(name, status, verified=False):
    with _guard:
        _results[name] = status
        _verified[name] = verified


@contextmanager
def foreground(checkpoint):
    """Wait cooperatively for the existing reentrant desktop lease."""
    while not _input.acquire(timeout=.1):
        checkpoint()
    try:
        checkpoint()
        yield
    finally:
        _input.release()


def run(name, fn, log):
    token = getattr(_current, "token", _epoch)
    exclusive = name in _INPUT
    if exclusive and getattr(_current, "operator", None) is not None:
        while not _input.acquire(timeout=.1):
            check()
    elif exclusive and not _input.acquire(blocking=False):
        return outcome.failed(name, "another foreground operation is in progress")
    previous = getattr(_current, "token", None)
    _current.token = token
    status = "interrupted"
    verified = False
    try:
        check()
        with _guard:
            _results[name] = "executing"
            _verified[name] = False
        log(f"SYS: Executing {name}")
        result = outcome.structured(name, fn())
        status = str(result).split()[0] if str(result).startswith("status=") else "result returned"
        verified = outcome.verified(result)
        return result
    except Exception as exc:
        status = "failed"
        return outcome.failed(name, str(exc))
    finally:
        record(name, status, verified)
        if previous is None:
            del _current.token
        else:
            _current.token = previous
        if exclusive:
            _input.release()
        log(f"SYS: {name} — {status}")


def confirmed(fn, log):
    """Keep a pending confirmation tied to the session that requested it."""
    token = getattr(_current, "token", _epoch)
    def invoke():
        if token.is_set():
            return outcome.failed("confirmed_action", "request cancelled")
        return run("confirmed_action", fn, log)
    return invoke
