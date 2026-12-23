"""Local wall clocks for presentation. Scheduling and storage keep their own formats."""
from datetime import datetime
import re


def now():
    # Resolve the OS timezone at every read, including after a DST change.
    return datetime.now().astimezone()


def display(at=None, *, seconds=False):
    at = at if at is not None else now()
    suffix = "AM" if at.hour < 12 else "PM"
    tail = f":{at.second:02}" if seconds else ""
    return f"{at.hour % 12 or 12}:{at.minute:02}{tail} {suffix}"


def stamp(at, date_format="%Y-%m-%d", *, seconds=False):
    return at.strftime(date_format) + " " + display(at, seconds=seconds)


def from_epoch(ts, date_format="", *, seconds=False):
    at = datetime.fromtimestamp(ts)
    return stamp(at, date_format, seconds=seconds) if date_format else display(at, seconds=seconds)


def schedule(value):
    """Present a stored HH:MM time without changing the underlying rule."""
    return display(datetime.strptime(value, "%H:%M"))


_SMALL = ("zero one two three four five six seven eight nine ten eleven twelve "
          "thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = ("", "", "twenty", "thirty", "forty", "fifty")


def spoken(at=None):
    at = at if at is not None else now()
    minute = at.minute
    words = _SMALL[at.hour % 12 or 12]
    if 0 < minute < 10:
        words += " oh " + _SMALL[minute]
    elif minute < 20:
        if minute:
            words += " " + _SMALL[minute]
    else:
        words += " " + _TENS[minute // 10]
        if minute % 10:
            words += "-" + _SMALL[minute % 10]
    return words + (" AM" if at.hour < 12 else " PM")


def answer(at=None):
    return f"It's {spoken(at)}."


_QUERY = re.compile(
    r"(?:(?:hey\s+)?nexus[ ,]+)?(?:(?:can|could|would) you )?(?:please )?"
    r"(?:(?:tell me |give me )?(?:what time (?:is it|it is)|"
    r"what(?:'s| is) (?:the )?(?:current |local |system )*time|"
    r"(?:the )?(?:current |local |system )*time)|"
    r"time kya (?:hai|he)|kya time (?:hai|he)|kitne baj(?:e hain| rahe hain))"
    r"(?: (?:right now|now|here))?(?:,? please)?[?!.]*", re.I)


def is_query(text):
    return isinstance(text, str) and bool(_QUERY.fullmatch(" ".join(text.replace("’", "'").split())))


# Avoid URLs, timestamps with seconds, ISO strings, ratios inside code and durations.
_CLOCK = re.compile(
    r"(?<![\w:/+\-])([01]?\d|2[0-3]):([0-5]\d)(?!:\d)"
    r"(?:[ \t]*([ap])\.?m\.?(?=\s|$|[,!?])|[ \t]*([ap])m\b)?(?![\w:])", re.I)


def speech_text(text):
    """Normalize clocks in TTS prose only. Never rewrite the original tool data."""
    def replace(m):
        h, minute = int(m[1]), int(m[2])
        suffix = m[3] or m[4]
        if suffix:
            if not 1 <= h <= 12:
                return m[0]
            h = h % 12 + (12 if suffix.lower() == "p" else 0)
        elif (re.search(r"\b(?:duration|elapsed|uptime|ratio|score|timestamp|timer|video)\s*[:=]?\s*$",
                        text[:m.start()], re.I)
              or re.match(r"\s*(?:minutes?|seconds?|mins?|secs?)\b", text[m.end():], re.I)):
            return m[0]
        return spoken(datetime(2000, 1, 1, h, minute)) + ("." if m[0].endswith(".") else "")
    return _CLOCK.sub(replace, text)
