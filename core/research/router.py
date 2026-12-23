"""core/research/router.py — how much research does a request need?

    QUICK  stable general knowledge, arithmetic, translation, conversation:
           answer directly, no search
    LIVE   anything that changes or must be checked: news, prices, versions,
           documentation, error messages, "latest", people and products in the
           news, unfamiliar names. Search and read sources NOW, inside the turn,
           and answer with citations. Never ask permission first.
    DEEP   explicit research, investigations, multi-source comparisons, reports,
           "for ten minutes", "find sources for my assignment": a background
           research task (core/tasks) that keeps running while the user talks.

The model still makes the final decision — it sees far more context than these
rules — but the rules give it a measured, testable floor and they are what the
tool-selection benchmark (tools/benchmark) checks. English, Urdu (Arabic script)
and Roman Urdu are recognised.

Also here: the request-intent helpers the benchmark uses for its negative cases
(a greeting is not a memory, "how do I open X" is not "open X", a goodbye is not
"quit"). They are deliberately conservative: when unsure they return "chat" and
leave the decision to the model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

QUICK, LIVE, DEEP = "quick", "live", "deep"


@dataclass
class Decision:
    level: str
    reasons: list[str] = field(default_factory=list)
    minutes: int = 0                 # DEEP: a time budget the user named

    @property
    def needs_web(self) -> bool:
        return self.level in (LIVE, DEEP)


def _rx(*words: str) -> re.Pattern:
    return re.compile(r"(?<![\w])(?:" + "|".join(words) + r")(?![\w])", re.I)


# ── DEEP: the user asked for research, a report or a multi-source comparison ──
_DEEP = _rx(
    r"research(?:ing)?", r"investigate", r"investigation", r"in[- ]depth", r"deep[- ]dive",
    r"comprehensive(?:ly)?", r"thorough(?:ly)?", r"literature review", r"detailed report",
    r"write (?:me )?a report", r"create a report", r"make a report", r"report on",
    r"find (?:reliable|credible|good|academic) sources", r"sources for my", r"cited report",
    r"with citations", r"systematic(?:ally)?", r"compare (?:the )?(?:best|top|leading|available)",
    r"pros and cons of .* vs", r"tehqeeq", r"tahqeeq", r"research kar(?:o|ein|en|na|ke)",
    r"تحقیق", r"رپورٹ",
)
_MINUTES = re.compile(r"(?:for|about|around|takriban|tak)?\s*(\d{1,3}|ten|five|fifteen|twenty|thirty|"
                      r"das|paanch|pandrah|bees|tees)\s*(?:min(?:ute)?s?|منٹ)", re.I)
_WORDNUM = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30,
            "paanch": 5, "das": 10, "pandrah": 15, "bees": 20, "tees": 30}

# Research-task management is DEEP too: it goes to the background task engine.
_TASK_MGMT = _rx(r"update on (?:your|the) research", r"research (?:status|progress|update)",
                 r"stop research(?:ing)?", r"(?:stop|cancel) (?:the )?research",
                 r"how(?:'s| is) (?:the|your) research", r"research ka kya bana",
                 r"summari[sz]e what you (?:have )?found")

# ── LIVE: the answer changes over time or has to be checked ──────────────────
_LIVE = _rx(
    r"latest", r"newest", r"current(?:ly)?", r"today'?s?", r"tonight", r"right now", r"this (?:week|month|year)",
    r"yesterday", r"recent(?:ly)?", r"news", r"headlines?", r"breaking", r"update[sd]?", r"just (?:released|announced)",
    r"released?", r"announced?", r"launch(?:ed)? date", r"price[sd]?", r"cost(?:s)?", r"how much (?:is|does|are)",
    r"exchange rate", r"rate of", r"stock", r"share price", r"bitcoin", r"crypto", r"score", r"match result",
    r"who won", r"winner", r"standings", r"schedule", r"fixtures?", r"election", r"poll(?:s)?", r"version",
    r"changelog", r"release notes", r"documentation", r"docs", r"api reference", r"deprecated",
    r"error", r"exception", r"traceback", r"stack ?trace", r"errno", r"0x[0-9a-f]{6,}", r"not working",
    r"how (?:do|can) i (?:install|configure|fix|set ?up|upgrade)", r"is .* down", r"outage",
    r"still (?:alive|available|open|supported)", r"ceo of", r"president of", r"prime minister of",
    r"best .* (?:to buy|right now|in 20\d\d)", r"20(?:2[4-9]|3\d)", r"trending", r"viral",
    r"compare", r" vs\.? ", r"versus", r"review[s]?", r"benchmark[s]?", r"specs?",
    r"available in", r"open now", r"opening hours", r"near me", r"verify", r"fact[- ]check", r"is it true",
    r"aaj", r"abhi", r"taaza", r"taza", r"khabar(?:ein|en)?", r"qeemat", r"qeemt", r"kitne ka", r"kitne ki",
    r"kitna hai", r"rate kya", r"naya", r"nayi", r"latest kya",
    r"آج", r"تازہ", r"خبر", r"خبریں", r"قیمت", r"ریٹ",
)
_TECH = re.compile(r"\b(?:pip|npm|conda|winget|python\s*3\.\d+|node(?:js)?|react|django|fastapi|pyqt\d?|"
                   r"tensorflow|pytorch|cuda|docker|kubernetes|git(?:hub)?|vs ?code|windows 1[01])\b|"
                   r"\w+(?:Error|Exception)\b|ModuleNotFound|Traceback", re.I)

# ── QUICK: stable knowledge and conversation ─────────────────────────────────
_STABLE = _rx(
    r"what is (?:a|an|the)? ?(?:definition|meaning)", r"define", r"meaning of", r"translate", r"translation",
    r"capital of", r"who (?:wrote|painted|invented|discovered)", r"when (?:was|did) .* (?:born|die|happen|founded|built)",
    r"history of", r"explain", r"how does .* work", r"what is the formula", r"solve", r"calculate",
    r"convert \d", r"square root", r"derivative", r"integral", r"spell", r"synonym", r"grammar",
    r"matlab", r"ka matlab", r"kya hota hai", r"tarjuma",
)
_MATH = re.compile(r"^[\s\d\.\+\-\*/x×÷\^\(\)%=]+$|\bwhat(?:'s| is) \d+\s*[\+\-\*/x×÷]\s*\d+")
_CHAT = _rx(r"hi", r"hello", r"hey", r"salam", r"assalam(?:u|o)? ?alaikum", r"thanks?", r"thank you", r"shukriya",
            r"good (?:morning|night|evening|afternoon)", r"how are you", r"kaise ho", r"kya haal",
            r"bye", r"goodbye", r"khuda hafiz", r"allah hafiz", r"see you", r"ok(?:ay)?", r"nice", r"great",
            r"cool", r"lol", r"haha", r"tell me a joke", r"joke sunao")
# Live signals that only say "now" — not enough on their own when the question
# is about this computer or is small talk ("how are you today", "what windows
# are open right now").
_GENERIC_TIME = re.compile(r"^(?:current(?:ly)?|today'?s?|tonight|right now|now|this (?:week|month|year)|"
                           r"recent(?:ly)?|aaj|abhi|آج)$", re.I)
_LOCAL = re.compile(r"\b(?:windows? (?:are |is )?open|open (?:windows|apps|applications)|my (?:pc|computer|laptop|"
                    r"screen|desktop|files?|folder|downloads|documents|battery|cpu|ram|gpu|disk|volume)|"
                    r"(?:cpu|ram|gpu|disk|battery) (?:usage|temperature|temp|level)|running (?:apps|programs)|"
                    r"volume|brightness|wifi)\b", re.I)
_SMALLTALK = re.compile(r"\b(?:how are you|how(?:'s| is) it going|kaise ho|kya haal|how was your day|"
                        r"good (?:morning|night|evening|afternoon))\b", re.I)
_HOWTO = re.compile(r"\b(?:how (?:do|can|would|should) (?:i|you|one|we)|how to|steps to|kaise)\b", re.I)


def research_level(text: str) -> Decision:
    """The research level for one user request. Pure function, no I/O."""
    t = " ".join(str(text or "").split())
    if not t:
        return Decision(QUICK, ["empty"])
    low = t.lower()
    reasons: list[str] = []

    if _TASK_MGMT.search(low):
        return Decision(DEEP, ["research task management"])

    deep = _DEEP.search(low)
    minutes = 0
    m = _MINUTES.search(low)
    if m:
        raw = m.group(1).lower()
        minutes = int(raw) if raw.isdigit() else _WORDNUM.get(raw, 0)
    if deep or (minutes and re.search(r"research|report|investigat|sources|tehqeeq|تحقیق", low)):
        if deep:
            reasons.append(f"asked for research ({deep.group(0)})")
        if minutes:
            reasons.append(f"time budget {minutes} min")
        # "research this error quickly" is still LIVE: a background report is
        # not what someone stuck on a traceback wants.
        if re.search(r"\b(?:quick(?:ly)?|briefly|fast|jaldi)\b", low) and not minutes:
            return Decision(LIVE, reasons + ["asked for a quick answer"])
        return Decision(DEEP, reasons, minutes=max(0, min(120, minutes)))

    if _MATH.search(low):
        return Decision(QUICK, ["arithmetic"])

    live = _LIVE.search(low)
    tech = _TECH.search(t)
    if live:
        reasons.append(f"time-sensitive or must be checked ({live.group(0).strip()})")
    if tech and (live or re.search(r"error|install|fix|version|docs|documentation|not working|exception|traceback",
                                    low)):
        reasons.append(f"technical ({tech.group(0)})")
    if live and not tech and _GENERIC_TIME.match(live.group(0).strip()) and (
            _LOCAL.search(low) or _SMALLTALK.search(low)):
        others = [m.group(0).strip() for m in _LIVE.finditer(low) if not _GENERIC_TIME.match(m.group(0).strip())]
        if not others:
            return Decision(QUICK, ["about this computer or small talk; 'now' alone is not a reason to search"])
    if reasons:
        # A how-to question about a stable concept ("how does a CPU work") with a
        # stray trigger word stays QUICK; one about installing/fixing software is LIVE.
        if _STABLE.search(low) and not tech and not re.search(
                r"latest|today|news|price|current|aaj|abhi|taaza|قیمت|خبر|20(?:2[4-9]|3\d)", low):
            return Decision(QUICK, ["stable knowledge despite: " + "; ".join(reasons)])
        return Decision(LIVE, reasons)

    if _STABLE.search(low) or _MATH.search(low):
        return Decision(QUICK, ["stable knowledge"])
    if _CHAT.search(low) and len(low.split()) <= 8:
        return Decision(QUICK, ["conversation"])
    return Decision(QUICK, ["no time-sensitive signal; the model may still search an unfamiliar topic"])


# ── request intent (used by the benchmark and as guards) ────────────────────
_OPEN = re.compile(r"\b(?:open|launch|start|run|chala(?:o|do)|khol(?:o|do)|kholo)\b|کھولو|چلاؤ", re.I)
_CLOSE = re.compile(r"\b(?:close|quit|exit|kill|terminate|band kar(?:o|do)|bund kar(?:o|do))\b|بند کرو", re.I)
_SELF = re.compile(r"\b(?:nexus|yourself|the assistant|jarvis|apne aap|khud ko)\b", re.I)
_FAREWELL = re.compile(r"^(?:ok(?:ay)?[, ]*)?(?:thanks?|thank you|shukriya)?[, ]*(?:that'?s all|bye|goodbye|"
                       r"see you(?: later)?|good ?night|khuda hafiz|allah hafiz|chalo bye)"
                       r"(?: for (?:now|today|tonight))?[.! ]*$", re.I)
_STATEMENT_ABOUT_ME = re.compile(r"\b(?:my name is|i am \d+|i live in|i work (?:as|at)|my favou?rite|i like|"
                                 r"i prefer|mera naam|main .* rehta|meri pasand)\b|میرا نام", re.I)


def is_howto(text: str) -> bool:
    """'How do I open Chrome?' asks for instructions, not for Chrome."""
    low = str(text or "").lower()
    return bool(_HOWTO.search(low)) and not re.search(r"\b(?:for me|please|can you|could you|karo|kar do)\b", low)


def is_farewell(text: str) -> bool:
    """A goodbye or 'that's all' — never a request to quit NEXUS."""
    return bool(_FAREWELL.match(" ".join(str(text or "").split())))


def wants_self_shutdown(text: str) -> bool:
    low = str(text or "").lower()
    return bool(_CLOSE.search(low) and _SELF.search(low)) and not is_howto(low)


def states_personal_fact(text: str) -> bool:
    """Only a statement about the user's own life is a memory candidate."""
    low = str(text or "").lower().strip()
    return bool(_STATEMENT_ABOUT_ME.search(low)) and not low.endswith("?")


# ── requests to DO something on the web, not to find something out ──────────
# "Open MrBeast's latest video on YouTube" contains "latest" and a person's
# name, which made it LIVE research: NEXUS searched, read three result pages
# and apologised instead of playing the video. A request that asks to open,
# play or sign in is an action, whatever words for time or people it holds.
_LOGIN = re.compile(r"\b(?:log ?in|login|sign ?in|signin|log me in|sign me in)\b|لاگ ?ان", re.I)
_PLAY = re.compile(r"\b(?:play|watch|chala(?:o|do)|laga(?:o|do)|dekha(?:o|do)|sunao|bajao)\b|چلاؤ", re.I)
_MEDIA = re.compile(r"\b(?:video|videos|song|songs|gaana|gana|music|youtube|yt|vlog|podcast|episode|"
                    r"trailer|channel|short|shorts|reel|reels)\b|ویڈیو|گانا", re.I)
_WEBTHING = re.compile(r"\b(?:youtube|website|site|portal|lms|cms|page|link|url|account|profile|inbox|"
                       r"gmail|email|mail|facebook|instagram|twitter|linkedin|whatsapp|github|"
                       r"classroom|moodle|dashboard|google)\b|"
                       r"\b[\w-]+\.(?:com|org|net|edu|pk|io|gov|ac)\b", re.I)
_GOTO = re.compile(r"\b(?:go to|goto|take me to|navigate to|visit|open up|pull up|bring up)\b", re.I)


# ── questions about what is on the screen right now ─────────────────────────
# "What's this error?" holds the word "error", which made it LIVE research: the
# model searched the web for an error it had never seen. The error is on the
# screen. A question that points at something on screen ("this error", "this
# page", "my screen") with a verb that asks to understand it is a SCREEN
# question: look first, search afterwards only for what the screen leaves open.
_SCREEN_THING = (r"error|errors|warning|message|popup|pop-?up|dialog(?:ue)?|alert|page|webpage|site|website|"
                 r"screen|window|tab|code|article|document|doc|pdf|email|mail|text|paragraph|graph|chart|"
                 r"table|diagram|question|questions|problem|exception|traceback|output|log|slide|form|"
                 r"assignment|quiz|notification")
_SCREEN_DEIXIS = re.compile(
    r"\b(?:this|that|these|those|the current|current|the open)\s+(?:\w+\s+)?(?:" + _SCREEN_THING + r")\b|"
    r"\b(?:on|in|at) (?:my|the|this) (?:screen|display|monitor|window)\b|\bon[- ]screen\b|"
    r"\bwhat(?:'s| is| am i)? (?:looking at|seeing)\b|\bwhat do you see\b|"
    # Roman Urdu: "yeh error", "is page", "screen pe/par", "meri screen"
    r"\b(?:yeh|ye|yah|iss|uss|woh)\s+(?:wala\s+|wali\s+)?(?:" + _SCREEN_THING + r"|safha|safhe)\b|"
    r"\b(?:screen|window|page) (?:pe|par|per|mein|main|me)\b|\b(?:meri|mere) (?:screen|window)\b|"
    r"(?:اسکرین|سکرین|یہ ایرر|اس ایرر|یہ صفحہ|اس صفحے|اس پیج|یہ پیج)", re.I)
_SCREEN_VERB = re.compile(
    r"\b(?:what|what's|whats|explain|summari[sz]e|summary|sum up|tl;?dr|read|translate|solve|answer|fix|"
    r"debug|mean|means|meaning|tell me about|describe|check|look at|see|help(?: me)? with|understand|"
    r"why|how (?:do|can|to) (?:i |we )?(?:fix|solve|resolve)|"
    r"kya|kia|samjhao|samjha|batao|btao|bataiye|parho|padho|parh|khulasa|matlab|hal karo|hal kro|"
    r"theek karo|thik karo|thik kro|dekho|dekh)\b|(?:کیا|بتاؤ|سمجھاؤ|پڑھو|خلاصہ|مطلب|دیکھو)", re.I)
_SCREEN_ACTS = re.compile(r"\b(?:close|minimi[sz]e|maximi[sz]e|move|resize|switch|open|launch|click|scroll|"
                          r"type|press|take a screenshot|screenshot|record|share)\b", re.I)
_ROMAN_DEIXIS = re.compile(r"\b(?:is|us|wo)\s+(?:wala\s+|wali\s+)?(?:" + _SCREEN_THING + r"|safha|safhe)\b", re.I)
_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)


def is_screen_question(text: str) -> bool:
    """Is this a question about what is on the user's screen right now?"""
    low = " ".join(str(text or "").split()).lower()
    if not low or _URL.search(low):
        return False
    # "Translate this message: '...'": the thing is in the request itself.
    if re.search(r"[:：]\s*\S.{15,}|[\"'“‘«].{15,}[\"'”’»]|<<<untrusted", low):
        return False
    deixis = _SCREEN_DEIXIS.search(low)
    if not deixis and _ROMAN_DEIXIS.search(low):
        # "is page", "us error": "is"/"us" are English words too, so they
        # only point at the screen in a Roman Urdu sentence.
        from core.urdu import is_roman_urdu
        deixis = is_roman_urdu(low)
    if not (deixis and _SCREEN_VERB.search(low)):
        return False
    # "close this window", "open this page in Chrome": an action, not a question.
    if _SCREEN_ACTS.search(low) and not re.search(r"\b(?:what|why|explain|summari[sz]e|read|kya|samjhao|"
                                                  r"batao|khulasa)\b", low):
        return False
    return True


_SCREEN_NOTE = ("[ACTION] This is about what is on the user's screen right now. Call screen_process "
                "(angle='screen') FIRST and answer from what it shows; it also returns the window's text. "
                "Only search the web afterwards, and only if the screen alone does not explain it (for "
                "example, look up the exact error message you read there).")


def screen_note(text: str) -> str:
    return _SCREEN_NOTE if is_screen_question(text) else ""


def action_kind(text: str) -> str:
    """'screen' for a question about what is on screen; 'login', 'play', 'open'
    for a request to do something on the web; else ''."""
    low = " ".join(str(text or "").split()).lower()
    if is_screen_question(low):
        return "screen"
    if not low or is_howto(low):
        return ""
    from core.site_shortcuts import portal_intent
    intent = portal_intent(low)
    if intent:
        return "login" if intent == "login" else "open"
    if _LOGIN.search(low) and (_OPEN.search(low) or _WEBTHING.search(low) or _GOTO.search(low)
                               or re.search(r"\b(?:my|meri|mera|me)\b", low)):
        return "login"
    if (re.search(r"\b(?:my|meri|mera|mere)\b", low)
            and re.search(r"\b(?:portal|lms|cms|moodle|classroom)\b", low)):
        return "login"     # "what's my attendance on the portal" needs signing in first
    if _PLAY.search(low) and _MEDIA.search(low):
        return "play"
    if (_OPEN.search(low) or _GOTO.search(low)) and (_MEDIA.search(low) or _WEBTHING.search(low)):
        return "play" if re.search(r"\b(?:video|song|gaana|gana|vlog|trailer|episode|short|reel)\b|ویڈیو|گانا",
                                   low) else "open"
    return ""


_ACTION_NOTES = {
    "screen": _SCREEN_NOTE,
    "login": ("[ACTION] This asks you to sign in to a site. Call browser_control action='login' "
              "with site=<what the user called it>; it types the user's SAVED username and "
              "password itself. Do not refuse, do not search the web, and never ask for the "
              "password. If nothing is saved, it tells you how to let the user save it. Once signed in, read "
              "the details they asked for with browser_control get_text."),
    "play": ("[ACTION] This asks you to play a video. Call video_player now with source=<the "
             "person, channel and topic the user named> (where='browser' when they said "
             "YouTube or the browser). Do not search the web first and do not refuse: a "
             "person's or channel's name is part of the video description."),
    "open": ("[ACTION] This asks you to open something on the web. Call browser_control "
             "(go_to with the site's real address, or search) now; do not answer with a web "
             "search summary instead."),
}


def routing_note(text: str) -> str:
    """A one-line hint for the model, or '' when the request needs none.

    Attached to typed and pipeline requests (main.py). It only ever ADDS the
    instruction to research; it never forbids a search the model thinks it needs.
    A request to open, play or sign in gets the matching action note instead of
    a research note."""
    kind = action_kind(text)
    if kind:
        return _ACTION_NOTES[kind]
    d = research_level(text)
    if d.level == LIVE:
        return ("[RESEARCH POLICY: LIVE] This needs current or verified information. Call web_search "
                "now (mode 'live' reads the original pages) and answer with the sources. Do not ask "
                "whether to search.")
    if d.level == DEEP:
        extra = f" with a {d.minutes}-minute budget" if d.minutes else ""
        return ("[RESEARCH POLICY: DEEP] Start a background research task (background_tasks start, "
                f"agent researcher{extra}) without asking, tell the user it is running, and keep "
                "talking. For status, stop or summarise requests use background_tasks on the "
                "existing task.")
    return ""
