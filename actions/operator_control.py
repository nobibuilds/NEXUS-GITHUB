"""Voice/control surface for a bounded, verified desktop task."""
from core import outcome
from core.operator_missions import CONTROL, control, submit

NAME = "operator_control"


def execute(parameters, player=None):
    try:
        action = parameters.get("action", "start")
        if action == "routine":
            from core.operator_recorder import lookup
            from core.operator_plan import compile_plan
            text = lookup(parameters.get("objective", ""))
            compile_plan(text, remote=True)
            task = submit(text, player)
            return outcome.started(NAME, mission=task["id"], state=task["status"])
        if action == "start":
            task = submit(parameters.get("objective", ""), player)
            return outcome.started(NAME, mission=task["id"], state=task["status"])
        return control(action, parameters.get("mission", ""), parameters.get("objective", ""))
    except Exception as exc:
        return outcome.failed(NAME, str(exc))


TOOL = {"name": NAME, "handler": execute, "tier": "core",
        "description": "Start a bounded multi-step desktop objective or control an Operator mission. "
                       "Use for apps, windows, system metrics, UIA, project checks, browser and document sequences. "
                       "Pass the user's exact objective. For routine use the saved name as objective. Keep research in background_tasks. "
                       "Pause, resume, cancel, redirect, replan, status, or emergency stop. Never assume completion.",
        "parameters": {"type": "OBJECT", "required": ["action"], "properties": {
            "action": {"type": "STRING", "enum": sorted(CONTROL | {"start", "routine"})},
            "objective": {"type": "STRING"}, "mission": {"type": "STRING"}}}}
