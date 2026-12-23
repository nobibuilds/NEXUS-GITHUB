"""Run an ordered sequence of bounded desktop steps using the existing handlers."""
from core import desktop_session, outcome, permissions
from core.tool_validation import validate_call

NAME = "desktop_workflow"
WINDOW_ACTIONS = {"list", "focus", "minimize", "maximize", "restore", "snap_left", "snap_right", "move_to_monitor"}


RULES = {
    "open_app": (None, {"app_name"}),
    "window_control": (WINDOW_ACTIONS, {"action", "app", "monitor"}),
    "desktop_context": ({"active", "read", "context", "focus", "invoke", "set_value"},
                        {"action", "query", "label", "role", "value", "expected_text"}),
    "project_workspace": ({"open", "inspect", "architecture", "test"}, {"action", "project", "entry"}),
    "file_controller": ({"organize_downloads", "find_open"}, {"action", "name", "path"}),
    "browser_control": ({"search"}, {"action", "query"}),
    "background_tasks": ({"start"}, {"action", "task", "agent"}),
}
FINAL = {"invoke", "set_value", "focus", "test", "organize_downloads", "start"}


def _preflight(steps, catalog):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("Choose one to eight steps")
    for index, step in enumerate(steps):
        name, args = step["tool"], step["arguments"]
        if name not in RULES or not isinstance(args, dict):
            raise ValueError("Unsupported workflow step")
        actions, keys = RULES[name]
        action = args.get("action", "open")
        if set(args) - keys or actions and action not in actions:
            raise ValueError(f"Unsupported parameters for {name}")
        problem = validate_call(catalog, name, args)
        if problem:
            raise ValueError(problem)
        required = {"search": "query", "start": "task", "find_open": "name", "test": "project",
                    "invoke": "label", "set_value": "label"}.get(action)
        if required and not args.get(required, "").strip():
            raise ValueError(f"{required} required")
        if name == "open_app" and (not args["app_name"].strip() or any(c in args["app_name"] for c in ":/\\\n")):
            raise ValueError("Use an installed application name")
        if action == "set_value" and "value" not in args:
            raise ValueError("Specify the intended field value")
        if name == "window_control" and action != "list" and not args.get("app", "").strip():
            raise ValueError("Specify the application")
        if name == "background_tasks" and args.get("agent") != "researcher":
            raise ValueError("Choose the researcher agent for a background report")
        if action in FINAL and name != "window_control" and index != len(steps)-1:
            if name != "desktop_context" or not permissions.routine_control(args):
                raise ValueError("Approval and background steps must come last")
        if name == "desktop_context":
            desktop_session.capture("files" if action == "context" else "screen")
        if (name == "project_workspace" and action != "test") or action == "find_open":
            desktop_session.capture("files")


def execute(parameters, player=None):
    if not callable(getattr(player, "run_tool", None)):
        return outcome.failed(NAME, "Desktop dispatcher unavailable")
    steps = parameters.get("steps")
    try:
        _preflight(steps, player.tool_catalog())
    except (KeyError, TypeError, ValueError, RuntimeError, PermissionError) as exc:
        return outcome.failed(NAME, str(exc))
    results = []
    player.write_log("SYS: Plan - " + " > ".join(step["tool"] for step in steps))
    for index, step in enumerate(steps, start=1):
        name, args = step["tool"], step["arguments"]
        try:
            desktop_session.check()
            player.write_log(f"SYS: Step {index}/{len(steps)}: {name}")
            result = player.run_tool(name, args)
            if (name == "desktop_context" and args.get("action") in {"read", "active"}
                    and outcome.fields(result).get("status") == "failed" and "Window changed" in result):
                desktop_session.wait(.25)
                player.write_log("SYS: Retrying observation once")
                result = player.run_tool(name, args)
            desktop_session.check()
        except Exception as exc:
            result = outcome.failed(name, str(exc))
        results.append(f"{index}. {name}: {result}")
        if not outcome.verified(result):
            status = outcome.fields(result).get("status")
            if status not in {"failed", "ask", "started"}:
                status = "unverified"
            header = f"status={status} action={NAME} verified=false completed={index-1} stopped_at={index}"
            break
    else:
        header = outcome.done(NAME, verified=True, completed=len(results))
    return "\n".join([header, *results])


TOOL = {"name": NAME, "handler": execute,
        "description": "Plan up to eight ordered steps. Launch app, manage windows, read desktop, inspect project, find_open document, organize_downloads, browser search, or start researcher report. Approval or asynchronous step last. Stops without verified evidence.",
        "parameters": {"type": "OBJECT", "required": ["steps"], "properties": {
            "steps": {"type": "ARRAY", "items": {"type": "OBJECT", "required": ["tool", "arguments"],
                      "properties": {"tool": {"type": "STRING", "enum": sorted(RULES)},
                                     "arguments": {"type": "OBJECT", "properties": {
                                         key: {"type": "STRING"} for key in sorted(set.union(*(keys for _, keys in RULES.values())))}}}}}}}}
