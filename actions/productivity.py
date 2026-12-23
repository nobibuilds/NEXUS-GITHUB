"""Voice and provider entry point for NEXUS Productivity."""
from core import outcome
from core import productivity as planner
from core.routines import desktop


def productivity(parameters, player=None):
    engine = desktop.engine()
    if engine is None:
        return outcome.failed("productivity", "The scheduler is unavailable.")
    try:
        args = dict(parameters)
        action = args.pop("action")
        rid = args.pop("id", "")
        if action == "list":
            lines = [f"{r['id']} {r['options']['category']} {planner.state(r)} {r['text']} "
                     f"{planner.stamp(r['next_ts'])} {r['options']['progress']}% {r['options'].get('details','')}"
                     for r in planner.records(engine)]
            return outcome.untrusted("planner", "\n".join(lines)[:12000] or "No items.")
        if action in ("today", "week"):
            return outcome.untrusted("planner", planner.summary(engine, action == "week"))
        if action == "create":
            row = planner.create(engine, args["category"], args["title"], args.get("when", ""),
                                 details=args.get("details", ""), progress=int(args.get("progress", 0)))
        elif action == "delete":
            from core import confirm
            row = engine.get(rid)
            if not row or row["kind"] != "planner":
                raise ValueError("Select a planner item.")
            return confirm.request("planner_delete", "Delete planner item?", row["text"],
                                   lambda: "Deleted" if planner.change(engine, rid, action) else "Already removed")
        else:
            row = planner.change(engine, rid, action, **args)
        return outcome.done("productivity", id=row["id"], title=row["text"], state=planner.state(row),
                            when=engine.describe(row), next_due=planner.stamp(row["next_ts"]))
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        return outcome.failed("productivity", str(exc))


TOOL = {
    "name": "productivity",
    "description": "Manage the user's personal planner, assignments, exams, projects, notes, alarms, reminders, "
                   "scheduled research, recurring briefings and progress reports. Use today for today's agenda, "
                   "week for weekly progress. List before changing items to obtain the exact ID. "
                   "Only create or change items the user requested. All delivery is local.",
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "enum": ["create", "list", "today", "week", "pause", "resume",
                                              "cancel", "complete", "edit", "delete"]},
        "category": {"type": "STRING", "enum": list(planner.CATEGORIES)},
        "title": {"type": "STRING", "description": "Required for creation. Use the research question for research."},
        "details": {"type": "STRING"},
        "when": {"type": "STRING", "description": "Local YYYY-MM-DD HH:MM, tomorrow, in two hours, every morning, "
                 "every Monday at 8, daily at 18:00. Default 09:00 when time is omitted."},
        "progress": {"type": "INTEGER", "description": "Percentage 0 to 100 for edit."},
        "id": {"type": "STRING"},
    }, "required": ["action"]},
    "handler": productivity,
}
