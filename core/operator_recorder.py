"""Opt-in capture of verified semantic actions only. No key or screen hooks."""
import threading
import re
from core.operator_plan import REMOTE_APPS, local, validate
from memory.config_manager import get_plugin_config, save_plugin_config

_lock = threading.Lock()
_buffer = None


def begin():
    global _buffer
    with _lock:
        _buffer = []


def observe(name, args):
    with _lock:
        if _buffer is None or len(_buffer) >= 8:
            return
        if name == "operator_probe":
            _buffer.append("metrics")
            return
        op = "open" if name == "open_app" else args.get("action") if name == "window_control" else ""
        target = str(args.get("app_name") or args.get("app") or "").casefold()
        if op in {"open", "focus", "maximize", "minimize", "restore"} and target in REMOTE_APPS:
            _buffer.append(op + " " + target)


def end():
    global _buffer
    with _lock:
        result = "; ".join(_buffer or [])
        _buffer = None
        return result


def save(name, objective):
    if not re.fullmatch(r"[\w -]{1,40}", name):
        raise ValueError("Name the routine with letters, numbers and spaces")
    steps = validate(local(objective), objective, remote=True)
    # Reconstruct from accepted fields, never save arbitrary user text.
    text = "; ".join((s["op"] + " " + s["target"]).strip() for s in steps)
    save_plugin_config("operator_routines", {name: text})
    if lookup(name) != text:
        raise OSError("Could not verify the stored routine")


def from_checkpoint(task):
    if not task or task.get("status")!="done" or task.get("via")!="operator":
        raise ValueError("Select a verified local mission")
    rows = task.get("op_state",{}).get("attempts",[])
    commands = []
    for row in rows:
        op,target = row["action"],row["target"].casefold()
        if not row.get("verified"):
            raise ValueError("Mission contains an unverified attempt")
        if op=="metrics":
            commands.append(op)
        elif op in {"open","focus","maximize","restore","minimize"} and target in REMOTE_APPS:
            commands.append(op+" "+target)
        else:
            raise ValueError("Only verified routine windows and metrics can be learned")
    text = "; ".join(commands)
    validate(local(text),text,remote=True)
    return text


def lookup(name):
    return get_plugin_config("operator_routines").get(name, "")
