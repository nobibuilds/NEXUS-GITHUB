"""core/local_answers.py — questions this computer can answer by itself.

    answer("what time is it")        -> "It's nine oh five PM."
    answer("what's today's date")    -> "Today is Wednesday, December 23, 2026."
    answer("how much ram am I using")-> "Memory is at 61%, 9.7 of 15.9 GB."
    answer("what time is it in Tokyo") -> ""     not this computer's to answer

Whole-sentence matching on purpose. Anything that is not entirely a question
about the clock, the date or this computer's load goes to the model unchanged.
"""
from __future__ import annotations

import re

from core import local_time

_LEAD = (r"(?:(?:hey\s+)?nexus[ ,]+)?(?:(?:can|could|would) you )?(?:please )?"
         r"(?:(?:tell|give|show) me |check |get )?")
_TAIL = r"(?: (?:right now|now|today|currently|at the moment|please))*[?!. ]*"

_DATE = re.compile(_LEAD + r"(?:"
                   r"(?:what(?:'s| is) )?(?:the )?(?:today'?s |current )?date(?: today| is it| it is)?|"
                   r"what(?:'s| is) today|what (?:date|day) (?:is it|it is|is today|today is)|"
                   r"what day of the week is (?:it|today)|"
                   r"aaj (?:kya )?(?:date|tareekh|tarikh|din)(?: kya)?(?: hai| he)?"
                   r")" + _TAIL, re.I)
_PART = r"(?:cpu|processor|ram|memory|gpu|graphics card|system)"
_WORD = r"(?:usage|use|load|level|percentage|percent|status|stats|statistics|temperature|temp|info)"
_STATS = re.compile(_LEAD + r"(?:"
                    r"(?:what(?:'s| is|s| are) )?(?:the |my )?(?:current )?" + _PART + r"(?:,? (?:and )?" + _PART + r")*"
                    r" " + _WORD + r"|"
                    r"how much (?:cpu|ram|memory|gpu) (?:am i using|is (?:being )?used|is in use|is free|do i have free)|"
                    r"how (?:busy|loaded) is (?:the |my )?(?:cpu|gpu|computer|pc|system)|"
                    r"(?:what(?:'s| is) )?(?:the |my )?(?:system |computer |pc )?uptime"
                    r")" + _TAIL, re.I)


def kind(text) -> str:
    """'time', 'date', 'stats' or ''."""
    if not isinstance(text, str) or len(text) > 120:
        return ""
    line = " ".join(text.replace("’", "'").split())
    if local_time.is_query(line):
        return "time"
    if _DATE.fullmatch(line):
        return "date"
    if _STATS.fullmatch(line):
        return "stats"
    return ""


def _stats(text: str) -> str:
    from actions.system_monitor import get_system_status
    s, low = get_system_status(), text.lower()
    cpu = f"CPU is at {s['cpu_percent']:g}%"
    ram = f"memory is at {s['ram_percent']:g}%, {s['ram_used_gb']:g} of {s['ram_total_gb']:g} GB"
    gpu = (f"GPU is at {s['gpu_percent']:g}%" if s.get("gpu_percent") is not None
           else "GPU load is not available on this computer")
    temp = (f"CPU temperature is {s['cpu_temp_c']:g}°C" if s.get("cpu_temp_c") is not None
            else "CPU temperature is not available on this computer")
    rows = []
    if "uptime" in low:
        rows.append(f"this computer has been on for {s['uptime']}")
    if "temp" in low:
        rows.append(temp)
    else:
        rows += [cpu] if re.search(r"cpu|processor", low) else []
        rows += [ram] if re.search(r"\bram\b|memory", low) else []
        rows += [gpu] if re.search(r"gpu|graphics", low) else []
    rows = rows or [cpu, ram] + ([gpu] if s.get("gpu_percent") is not None else [])
    line = ". ".join(r[0].upper() + r[1:] for r in rows)
    return line + "."


def answer(text) -> str:
    """The finished sentence, or '' when this is not a local question."""
    what = kind(text)
    if what == "time":
        return local_time.answer()
    if what == "date":
        at = local_time.now()
        return f"Today is {at:%A}, {at:%B} {at.day}, {at.year}."
    if what == "stats":
        return _stats(text)
    return ""
