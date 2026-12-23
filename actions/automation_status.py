"""Expose the same inventory the assistant uses to operate the desktop."""
import json
from core import outcome


def inventory(parameters, player=None):
    catalog = getattr(player, "tool_inventory", None)
    if not callable(catalog):
        return outcome.failed("automation_status", "Desktop tool registry unavailable.")
    tools = catalog()
    header = outcome.done("automation_status", verified=True, registered=len(tools)) + "\n"
    name = parameters.get("name")
    if name:
        entry = next((item for item in tools if item["name"] == name), None)
        return header + json.dumps(entry, ensure_ascii=False) if entry else outcome.failed("automation_status", "Unknown tool")
    return header + "\n".join(f"{t['name']} | {t['permission']} | {t['status']}" for t in tools)


TOOL = {"name": "automation_status", "description": "List desktop tools, permissions and execution status. Supply a name for the full schema and latest verification state.",
        "parameters": {"type": "OBJECT", "properties": {"name": {"type": "STRING"}}}, "handler": inventory}
