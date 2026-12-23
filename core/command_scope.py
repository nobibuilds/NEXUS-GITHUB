"""Transient owner intent. Never reconstruct authority from a plan or tool arguments."""
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

from core import desktop_session, features, inputlock

_current = ContextVar("owner_command", default=None)


def save_mode(text):
    """Consume only explicit execution modifiers outside the requested text."""
    raw = text.strip()
    pattern = r"(?:using\s+|via\s+)?(?:the\s+)?(gui[ -]only(?: execution| mode)?|only the gui|gui|save as dialog only|save as dialog)"
    prefix = re.match(r"(?i)^" + pattern + r"\s*[:,]\s*", raw)
    suffix = re.search(r"(?i)[,\s]+(?:\()?" + pattern + r"\)?[.!]?$", raw)
    match = prefix or suffix
    if not match or (not prefix and not re.search(r"(?i)\bsave\b",raw[:match.start()])):
        return raw, "native"
    return (raw[prefix.end():] if prefix else raw[:suffix.start()]).strip(), (
        "gui_only" if "only" in match[1].lower() else "prefer_gui")


def note_request(text):
    text, _ = save_mode(re.sub(r"(?i)^(?:hey )?nexus[ ,]+","",text.strip()))
    m = re.fullmatch(
        r"(?i)(?:please\s+)?(?:(?:open|launch|start)\s+(?:a\s+new\s+)?notepad"
        r"\s*,?\s+(?:(?:and\s+)?then\s+|and\s+)?|(?:in\s+)?notepad\s*,?\s+)"
        r"(?:type|write|enter)(?:\s+the\s+text)?\s+(.+)", text.strip())
    if not m:
        suffix = re.fullmatch(r"(?i)(?:please\s+)?(?:type|write|enter)\s+(.+?)\s+(?:in|into)\s+notepad(?:\s+((?:and|then)\s+save.*))?", text.strip())
        if not suffix:
            return None
        return note_request("open notepad and type " + suffix[1] + " " + (suffix[2] or ""))
    body = m[1].strip()
    save = re.fullmatch(r'(?i)(.+?)(?:\s*,\s*|\s+(?:and\s+)?then\s+|\s+and\s+|\s*,\s*(?:and|then)\s+)save'
                        r'(?:\s+(?:it|(?:the |this )?(?:document|file|note)))?'
                        r'(?:\s+(?:as|to|in|on)\s+(.+?))?[.!]?', body)
    path = None
    if save:
        body, path = save[1].strip(), (save[2] or "").strip()
        if re.fullmatch(r"(?i)(?:a )?(?:new )?(?:disposable |temporary )?(?:text )?(?:file|document)",path):
            path = ""
    if len(body) > 1 and (body[0],body[-1]) in [('"','"'), ("'","'"), ("“","”")]:
        body = body[1:-1]
    if not body or len(body) > 1800 or any(ord(c) < 32 for c in body):
        return None
    return body, path


class Command:
    def __init__(self, text, source):
        self.text = text.strip()
        self.source = source
        self.epoch = desktop_session._epoch
        self.expiry = time.monotonic() + 180
        self._used = set()
        self._lock = threading.Lock()

    def valid(self):
        return (time.monotonic() < self.expiry and not self.epoch.is_set()
                and not desktop_session.stopped() and not inputlock.held()
                and features.enabled("smart_autonomous"))

    def take(self, key):
        with self._lock:
            if key in self._used or not self.valid():
                return False
            self._used.add(key)
            return True


def issue(text, source):
    from core.operator_plan import SENSITIVE
    if source not in ("desktop", "operator", "verified_voice") or not text or len(text) > 2000 or SENSITIVE.search(text):
        return None
    cmd = Command(text, source)
    return cmd if cmd.valid() else None


def current():
    return _current.get()


@contextmanager
def bind(command):
    token = _current.set(command)
    try:
        yield
    finally:
        _current.reset(token)


def window_request(text):
    """Return a canonical, single ordinary window instruction or an empty string."""
    s = text.strip().casefold().rstrip("!.؟۔")
    s = re.sub(r"^(?:(?:hey )?nexus|please|actually|no|nahi|نہیں)[ ,]+","",s)
    s = re.sub(r" (?:instead|please)$","",s)
    s = re.sub(r"^(?:open|launch|start) (?:the )?","open ",s)
    aliases = {"کیلکولیٹر":"calculator","کروم":"chrome","نوٹ پیڈ":"notepad","فائل ایکسپلورر":"file explorer",
               "اسے":"it","isko":"it","is ko":"it","that window":"it","that app":"it"}
    if m := re.fullmatch(r"(.+?) (?:kholo|khol do|کھولو|کھول دو|open (?:karo|kro))",s):
        s="open "+m[1]
    elif m := re.fullmatch(r"(.+?) (minimize|maximize|restore|focus) (?:karo|kro|کر دو|کرو)",s):
        s=m[2]+" "+m[1]
    op,_,target = s.partition(" ")
    target = aliases.get(target,target)
    if op not in {"open","minimize","maximize","restore","focus"}:
        return ""
    if (op!="open" and target=="it") or re.fullmatch(
            r"(?:windows |google |microsoft |file )?(?:calculator|calc|chrome|notepad|explorer|paint|settings|edge|vs code|visual studio code)",target):
        return op+" "+target
    return ""


def direct(text):
    """Only route complete, local, literal plans. Unknown requests stay conversational."""
    from core.operator_plan import local, validate
    if window_request(text):
        return True
    if re.fullmatch(r"(?i)(?:run routine|research:?)\s+.{1,1200}",text.strip()) and not text.lower().startswith("research this error"):
        return True
    rows = local(text)
    from core import features
    if (rows and len(rows) > 1 and features.enabled("hyperdrive")
            and all(r["op"] not in {"point_click", "previous"} for r in rows)):
        # Compound literal plans use the same validator and per-tool grants
        # as the Operator page. Never interpret arbitrary conversational text.
        try:
            validate(rows, text)
            if all(r["op"] != "open" or window_request("open "+r["target"]) for r in rows):
                return True
        except ValueError:
            return False
    if not rows or not all(row["op"] in {
            "portal_login","portal","calculate","digit","settings","notepad","open","minimize","maximize","restore",
            "focus","metrics","windows","invoke","field","table","read","ocr","point","highlight","visit","document","repair","active"
            } for row in rows):
        return False
    if any(row["op"]=="open" and not window_request("open "+row["target"]) for row in rows):
        return False
    try:
        return bool(validate(rows,text))
    except ValueError:
        return False


def followup(text):
    key = text.strip().casefold().rstrip(".!?؟۔")
    for action, words in {
        "stop": ("stop","stop what you are doing","ruk jao","رک جاؤ"),
        "cancel": ("cancel that task","cancel this task","cancel the task","اس کام کو منسوخ کرو"),
        "cancel_research": ("cancel the research but continue the other task","cancel research","cancel the research"),
        "pause": ("pause","pause that task","pause this task","pause karo","روک دو"),
        "resume": ("continue","continue the previous task","resume","khud kro","khud karo","do it yourself","جاری رکھو","خود کرو"),
        "replan": ("try again","use another approach","dobara karo","دوبارہ کرو"),
        "status": ("how much is left","kitna baqi hai","کتنا باقی ہے","what are you doing","what are you doing right now","kya kar rahe ho")
    }.items():
        if key in words:
            return action


def owner_submit(text):
    """Only called by the local Operator page and the desktop input callback."""
    from core.operator_missions import submit
    with bind(issue(text, "operator")):
        return submit(text)


def typed(text, callback):
    with bind(issue(text, "desktop")):
        callback(text)
