"""Personal agenda records and delivery on the existing routine clock."""
from core import local_time
from datetime import datetime, timedelta
import re

from core.routines import rules

CATEGORIES = ("todo", "assignment", "exam", "project", "note", "reminder", "alarm",
              "briefing", "research", "daily report", "weekly report", "event")
UNDATED = {"todo", "assignment", "exam", "project", "note"}
OPEN = {"active", "overdue"}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def schedule(when, now):
    """Return a local time rule. Reject ambiguous or past one-off times."""
    text = when.strip().lower()
    if not text:
        return {"type": "manual"}
    relative = re.fullmatch(r"(?:after|in) (\w+) (minute|hour|day)s?", text)
    if relative:
        count, unit = relative.groups()
        number = NUMBERS.index(count) if count in NUMBERS else int(count)
        if not 1 <= number <= 3650:
            raise ValueError("Choose a positive interval up to 3650 units.")
        target = now + timedelta(**{unit + "s": number})
        return {"type": "time", "rule": {"type": "once", "at_ts": target.timestamp()}}
    if re.fullmatch(r"(?:at )?\d{1,2}(?::\d\d)?\s*(?:am|pm)?", text):
        clock = text.removeprefix("at ")
        today = schedule("today at " + clock, now)
        if today["rule"]["at_ts"] > now.timestamp():
            return today
        return schedule("tomorrow at " + clock, now)
    match = re.fullmatch(
        r"(today|tomorrow|daily|weekly|every day|every morning|every weekday|every [a-z]+|\d{4}-\d\d-\d\d)"
        r"(?: (?:at )?(\d{1,2})(?::(\d\d))?\s*(am|pm)?)?", text)
    if not match:
        raise ValueError("Use tomorrow at 9, in two hours, every Monday at 8 or YYYY-MM-DD HH:MM.")
    day, h, m, suffix = match.groups()
    hour = int(h or 9)
    if suffix:
        if not 1 <= hour <= 12:
            raise ValueError("Use 1–12 with AM or PM.")
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    clock = now.replace(hour=hour, minute=int(m or 0), second=0, microsecond=0)
    if day.startswith("every ") or day in ("daily", "weekly"):
        weekday = day.removeprefix("every ")
        if weekday in DAYS:
            days = [DAYS.index(weekday) + 1]
        elif weekday == "weekday":
            days = [1, 2, 3, 4, 5]
        elif day == "weekly":
            days = [now.isoweekday()]
        elif day in ("daily", "every morning", "every day"):
            days = rules.ALL_DAYS
        else:
            raise ValueError("Select a weekday or daily recurrence.")
        return {"type": "time", "rule": {"type": "weekly", "days": days, "time": clock.strftime("%H:%M")}}
    if day in ("today", "tomorrow"):
        target = clock + timedelta(days=int(day == "tomorrow"))
    else:
        target = datetime.combine(datetime.fromisoformat(day).date(), clock.time())
    return {"type": "time", "rule": {"type": "once", "at_ts": target.timestamp()}}


def records(engine):
    return [r for r in engine.list() if r["kind"] == "planner"]


def state(row):
    return row["options"].get("state", "active")


def stamp(ts):
    return local_time.from_epoch(ts, "%a %d %b %Y,") if ts else "No date"


def create(engine, category, title, when="", *, trigger=None, details="", progress=0):
    category = category.lower().strip()
    title = title.strip()
    if category not in CATEGORIES or not title or len(title) > 500:
        raise ValueError("Choose a category and a title of 1–500 characters.")
    if not 0 <= progress <= 100 or (progress and category not in UNDATED):
        raise ValueError("Use 0–100% progress on a task, project, exam or assignment.")
    trigger = trigger or schedule(when, engine.local_dt(engine._clock()))
    if trigger["type"] == "manual" and category not in UNDATED:
        raise ValueError("This item needs a date or recurrence.")
    done = progress == 100
    return engine.add(title, "planner", title, trigger=trigger, source="productivity", enabled=not done,
                      options={"category": category, "state": "completed" if done else "active",
                               "progress": progress, "details": details.strip(),
                               "completed": [engine._clock()] if done else []})


def change(engine, rid, action, **values):
    with engine._lock:
        row = engine.get(rid)
        if not row or row["kind"] != "planner":
            raise ValueError("Select an existing planner entry.")
        opts = dict(row["options"])
        fields = {}
        if action == "delete":
            return engine.remove(rid)
        if action in ("pause", "cancel"):
            opts["state"] = "paused" if action == "pause" else "cancelled"
            fields["enabled"] = False
        elif action == "resume":
            if state(row) != "paused":
                raise ValueError("Only paused entries can resume.")
            opts["state"] = "active"
            fields["enabled"] = True
        elif action in ("edit", "complete"):
            if (action == "complete" or "progress" in values) and opts["category"] not in UNDATED:
                raise ValueError("This item does not track completion.")
            if "title" in values:
                title = values["title"].strip()
                if not title or len(title) > 500:
                    raise ValueError("Use a title of 1–500 characters.")
                fields.update(text=title, name=title[:80])
            if "details" in values:
                opts["details"] = values["details"].strip()
            if "when" in values:
                trigger = schedule(values["when"], engine.local_dt(engine._clock()))
                if trigger["type"] == "manual" and opts["category"] not in UNDATED:
                    raise ValueError("A schedule is required.")
                fields.update(trigger=trigger, enabled=True)
                opts["state"] = "active"
            if "progress" in values or action == "complete":
                progress = 100 if action == "complete" else int(values["progress"])
                if not 0 <= progress <= 100:
                    raise ValueError("Progress must be between 0 and 100.")
                opts["progress"] = progress
                if progress == 100 and opts["state"] != "completed":
                    now = engine._clock()
                    opts["completed"] = [*opts.get("completed", []), now]
                    trigger = fields.get("trigger", row["trigger"])
                    if trigger.get("rule", {}).get("type") == "weekly":
                        # Completing before the alert consumes the upcoming occurrence.
                        last_done = row["options"].get("completed", [])
                        outstanding = row.get("last_run", 0) > (last_done[-1] if last_done else 0)
                        after = engine.local_dt(now if outstanding else max(now, row["next_ts"]))
                        fields["next_occurrence"] = rules.next_fire(trigger["rule"], after).timestamp()
                        fields["enabled"] = True
                        opts.update(progress=0, state="active")
                    else:
                        opts["state"] = "completed"
                        fields["enabled"] = False
                elif progress < 100 and opts["state"] == "completed":
                    opts["state"] = "overdue" if row["next_ts"] and row["next_ts"] <= engine._clock() else "active"
                    fields["enabled"] = opts["state"] == "active"
        else:
            raise ValueError("Unknown planner operation.")
        return engine.update(rid, options=opts, **fields)


def summary(engine, weekly=False):
    from memory.memory_manager import load_memory
    from core.tasks import desktop
    memory = load_memory()
    now = engine.local_dt(engine._clock())
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if weekly:
        start -= timedelta(days=now.weekday())
    end = start + timedelta(days=7 if weekly else 1)
    name = memory.get("identity", {}).get("name", "")
    if isinstance(name, dict):
        name = name.get("value", "")
    heading = "This week" if weekly else "Today"
    rows = records(engine)
    active = [r for r in rows if state(r) in OPEN]
    due = sorted((r for r in active if 0 < r["next_ts"] < end.timestamp()
                  and r["options"]["category"] not in ("briefing", "daily report", "weekly report")),
                 key=lambda r: r["next_ts"])
    done = [r["text"] for r in rows for ts in r["options"].get("completed", [])
            if start.timestamp() <= ts < end.timestamp()]
    tasks = desktop.engine()
    jobs = tasks.store.all() if tasks else []
    agents_done = sum(j["status"] == "done" and start.timestamp() <= j["finished"] < end.timestamp() for j in jobs)
    lines = [f"{heading}{', ' + name if name else ''}  ·  {now:%d %b}",
             f"{len(due)} due or overdue  ·  {len(done)} completed  ·  {agents_done} agent results"]
    for r in due:
        prefix = "Overdue" if r["next_ts"] < now.timestamp() else "Due"
        lines.append(f"{prefix} {stamp(r['next_ts'])} — {r['text']}")
    if done:
        lines.append("Completed — " + ", ".join(done))
    projects = [f"{r['text']} ({r['options']['progress']}%)" for r in active if r["options"]["category"] == "project"]
    if projects:
        lines.append("Projects — " + ", ".join(projects))
    goals = memory.get("goals") or {}
    if goals:
        goal = next(iter(goals.values()))
        lines.append("Goal — " + str(goal.get("value", "") if isinstance(goal, dict) else goal))
    if due:
        first = due[0]
        suggestion = "Review your exam material" if first["options"]["category"] == "exam" else "Start with the earliest deadline"
        lines.append(f"{suggestion} — {first['text']}")
    elif projects:
        lines.append("Choose the next milestone for " + projects[0])
    else:
        pending = [r for r in active if r["options"]["category"] in ("todo", "assignment", "exam")]
        if pending:
            lines.append("Set a deadline for " + pending[0]["text"])
    return "\n".join(lines)


def deliver(engine, row, player):
    category = row["options"]["category"]
    message = row["text"]
    if category == "research":
        from core.tasks import desktop
        tasks = desktop.ensure()
        occurrence = f"{row['id']}@{row['next_ts']}"
        task = next((j for j in tasks.store.all() if j.get("occurrence") == occurrence), None)
        if task is None:
            task = tasks.start(message, agent="researcher", origin="routine", deliver="panel",
                               extra={"occurrence": occurrence})
        message = f"Queued {task['id']} — {message}"
    elif category in ("briefing", "daily report", "weekly report"):
        message = summary(engine, category == "weekly report")
    elif row["options"].get("details"):
        message += "\n" + row["options"]["details"]
    player.notify_local(category.title(), message, category == "alarm")
    return message


def command(engine, sentence):
    text = re.sub(r"^(?:hey )?nexus[, ]+", "", sentence.strip(), flags=re.I).rstrip(".!?")
    if re.fullmatch(r"(?:summarize (?:everything I need to complete|my (?:tasks|agenda|deadlines)(?: for)?) today"
                    r"|today(?:'s)? (?:agenda|report)|daily report|weekly report)", text, re.I):
        return summary(engine, text.lower() == "weekly report")
    match = re.fullmatch(r"(remind me(?: to| about)?|track|research|note|add (?:an? )?(?:assignment|exam|todo)|set (?:an? )?alarm(?: for)?|give me (?:a )?(?:briefing|daily report|weekly report))\s+(.+)", text, re.I)
    if not match:
        raise ValueError("Try “Remind me to take a break in two hours” or choose New item.")
    verb, body = match.groups()
    verb = verb.lower()
    timing = re.search(r"(?:^|\s)(?:due |on )?((?:in|after) \w+ (?:minutes?|hours?|days?)|(?:tomorrow|today|daily|weekly|every \w+|\d{4}-\d\d-\d\d)(?: (?:at )?\d{1,2}(?::\d\d)?\s*(?:am|pm)?)?)$", body, re.I)
    if not timing:
        timing = re.search(r"(?:^|\s)(at \d{1,2}(?::\d\d)?\s*(?:am|pm)?)$", body, re.I)
    when = timing.group(1) if timing else ""
    title = body[:timing.start()].strip() if timing else body
    if verb == "track" and not re.search(r"\bproject\b", title, re.I):
        raise ValueError("Include the project name and the word project.")
    if verb.startswith("give"):
        category = verb.removeprefix("give me ").removeprefix("a ")
    elif verb.startswith("add"):
        category = verb.split()[-1]
    elif verb.startswith("remind"):
        category = "reminder"
    elif verb.startswith("set"):
        category = "alarm"
        if not timing:
            title, when = "Alarm", body
    else:
        category = "project" if verb == "track" else verb
    row = create(engine, category, title or category.title(), when)
    return f"Saved {category} · {row['text']} · {stamp(row['next_ts'])} · {row['id']}"
