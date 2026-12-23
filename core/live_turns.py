"""core/live_turns.py — who asked for what, on a live voice session.

WHY THIS EXISTS
    A live provider sends a stream of audio, transcripts and function calls with
    no field saying which user message each belongs to. NEXUS used to treat the
    stream as one conversation and any function call as an order. Three things
    followed:

    * Any text sent to the session with turn_complete=True cancels what the model
      is doing (Live API: "a message here will interrupt any current model
      generation"). An announcement arriving while a tool ran made the provider
      drop that call. The tool had already acted, but the model never saw a
      result, so its history held an order that looked unfulfilled.
    * On the next message, even "Hi", the model could ask for that order again,
      and it ran again.
    * A reconnect restores the model's history from an earlier moment, which
      produces the same unfulfilled order.

WHAT IT DOES
    TurnBook gives every message a Request (request id, session id, turn number,
    origin) and every function call a Call tied to the request that was being
    answered. It decides:

    can_send()   whether a message may go out now without cancelling work
    admit()      whether a function call may run
    withdraw()   which results the provider will no longer collect

THE REPLAY RULE
    A call that would act on the computer is refused when an equivalent action
    already ran for an EARLIER request and the CURRENT request does not refer to
    it. "Refers to it" is judged from the user's own words against the action's
    arguments, the words that first asked for it and NEXUS's last question. There
    is no list of greetings: "Hi" is refused for the same reason as "tell me a
    joke", and "open Calculator again" is allowed.

    Read-only tools are never refused by this rule.

No asyncio, Qt or provider imports here. All methods are thread-safe and cheap.
"""
from __future__ import annotations

import itertools
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

DESKTOP, VOICE, REMOTE, REMOTE_VOICE, SYSTEM, RECOVERY = (
    "desktop", "voice", "remote", "remote_voice", "system", "recovery")
_HUMAN = {DESKTOP, VOICE, REMOTE, REMOTE_VOICE}

FORCE_IDLE = 5.0          # a user message waits this long on a silent turn
FORCE_TOTAL = 20.0        # and never longer than this on a talking one
SYSTEM_IDLE = 12.0        # an announcement gives a silent turn this long
FORCE_STOPPED = 3.0       # a turn the user stopped gets less patience
LATE = 2.0                # a transcript this soon after a turn ended belongs to it
_HISTORY = 60

_READ_ONLY = {"local_time", "web_search", "system_status", "recall_memory", "screen_process",
              "weather_report", "automation_status", "operator_probe", "flight_finder"}

# Words that say nothing about WHAT is wanted. Used only to compare a request
# with an earlier action, never to recognise a greeting.
_STOP = set("""
a an the this that these those it its is are was were be been am do does did done can could will would shall
should may might must have has had i me my mine we us our you your he she they them his her their what which who
whom whose when where why how and or but if then than so as at by for from in into of off on onto to up down out
with about please kindly now just also too very really here there not no yes hey nexus jarvis sir want need like
tell give get let make know app application program window windows thing something anything everything some any all
mein main ka ki ke ko se hai hain ho he kya kia aap tum mujhe mera meri karo kro kar do dein please zara
""".split())
_REPEAT = set("""
again repeat redo retry reopen relaunch restart another more same twice once further next continue
louder quieter softer higher lower brighter dimmer darker faster slower bigger smaller
dobara dubara phir phirse firse wapas aur
دوبارہ دوباره پھر اور واپس
""".split())


def words(text) -> list[str]:
    return re.findall(r"[^\W_]+", str(text or "").casefold())


def content_words(text) -> set[str]:
    return {w for w in words(text) if w not in _STOP and (len(w) > 1 or w.isdigit())}


def _flat(value) -> str:
    if isinstance(value, dict):
        return " ".join(_flat(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_flat(v) for v in value)
    return str(value)


def _alike(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return len(short) >= 4 and long.startswith(short)


def same_effect(name_a, args_a, name_b, args_b) -> bool:
    """Would these two calls do the same thing? Tolerates "Calculator" against
    "Windows Calculator app", but not a different action or target."""
    if name_a != name_b:
        return False
    a, b = dict(args_a or {}), dict(args_b or {})
    if words(a.pop("action", "")) != words(b.pop("action", "")):
        return False
    x, y = content_words(_flat(a)), content_words(_flat(b))
    if x == y:
        return True
    if not x or not y:
        return False
    if len(a) == len(b) == 1 and min(len(x), len(y)) <= 2:
        return x <= y or y <= x
    return len(x & y) / len(x | y) >= .75


@dataclass(eq=False)
class Request:
    text: str
    origin: str
    tools: bool = True                    # may this turn act on the computer?
    command: object = None                # command_scope authority, desktop and verified voice only
    id: str = field(default_factory=lambda: "r-" + uuid.uuid4().hex[:8])
    session: str = ""
    turn: int = 0
    created: float = field(default_factory=time.monotonic)
    sent: float = 0.0
    touched: float = 0.0                  # last sign of the provider working on it
    state: str = "waiting"                # waiting | open | closed | lost
    stopped: bool = False
    answered: float = 0.0                 # when a reply last reached the user
    had_tool: bool = False
    resent: bool = False
    logged: bool = False
    context: str = ""                     # NEXUS's own last question, if it asked one
    parts: list = field(default_factory=list)
    parent: "Request | None" = None       # the request this one delivers results for

    @property
    def human(self) -> bool:
        return self.origin in _HUMAN

    @property
    def root(self) -> "Request":
        return self.parent or self


@dataclass(eq=False)
class Call:
    id: str
    name: str
    args: dict
    session: str
    request: Request | None
    read_only: bool
    received: float = field(default_factory=time.monotonic)
    state: str = "received"               # received | running | done | failed | refused
    delivery: str = "pending"             # pending | sent | withdrawn | lost
    execution: str = ""
    result: str = ""
    finished: float = 0.0
    detached: bool = False                # answered with "still running", result to follow
    recovered: bool = False

    @property
    def acted(self) -> bool:
        return self.state in ("running", "done")


class TurnBook:
    def __init__(self, clock=time.monotonic):
        self._lock = threading.RLock()
        self._clock = clock
        self._turns = itertools.count(1)
        self.session = ""
        self.active: Request | None = None
        self.next: Request | None = None          # sent, waiting for the old turn to end
        self.last: Request | None = None
        self.waiting: list[Request] = []
        self.calls: deque[Call] = deque(maxlen=_HISTORY * 4)
        self.actions: deque[Call] = deque(maxlen=_HISTORY)
        self._swallow = False
        self._continuing = False
        self._question = ""
        self.voice_at = 0.0                       # last time speech was accepted for the provider
        self._voice_used = 0.0
        self._closed_at = -1e9

    # ── sessions ─────────────────────────────────────────────────────────────
    def begin_session(self) -> str:
        with self._lock:
            self.end_session()
            self.session = "s-" + uuid.uuid4().hex[:8]
            return self.session

    def end_session(self) -> list[Request]:
        """The socket is gone. Returns requests that never got an answer."""
        with self._lock:
            lost = [r for r in (self.active, self.next) if r is not None]
            for r in lost:
                r.state = "lost"
                self.last = r
            for c in self.calls:
                if c.session == self.session and c.delivery == "pending":
                    c.delivery = "lost"
            self.active = self.next = None
            self._swallow = self._continuing = False
            self.session = ""
            return [r for r in lost if not r.answered and not r.stopped]

    # ── requests ─────────────────────────────────────────────────────────────
    def queue(self, request: Request) -> Request:
        with self._lock:
            request.context = self._question
            self.waiting.append(request)
            return request

    def drop(self, request: Request) -> None:
        with self._lock:
            if request in self.waiting:
                self.waiting.remove(request)

    def user_waiting(self) -> bool:
        with self._lock:
            return any(r.human for r in self.waiting)

    def pending_calls(self) -> list[Call]:
        """Calls of this session the provider is still waiting on."""
        with self._lock:
            return [c for c in self.calls if c.session == self.session and c.session
                    and c.delivery == "pending"]

    def can_send(self, request: Request, idle: bool = True) -> bool:
        """`idle` is False while NEXUS is talking or the user is: announcements
        wait for that too, a user's own message does not."""
        with self._lock:
            if not self.session or request not in self.waiting:
                return False
            first = next((r for r in self.waiting if r.human), self.waiting[0])
            if first is not request or self.next is not None:
                return False
            if self.pending_calls():
                return False
            if not request.human and not idle:
                return False
            turn = self.active
            if turn is None:
                return True
            now = self._clock()
            quiet = now - max(turn.touched, turn.sent)
            if not request.human:
                return quiet >= SYSTEM_IDLE
            if turn.stopped:
                return now - request.created >= FORCE_STOPPED or quiet >= FORCE_STOPPED
            return quiet >= FORCE_IDLE or now - request.created >= FORCE_TOTAL

    def sending(self, request: Request) -> None:
        """Call immediately before the message goes out."""
        with self._lock:
            self.drop(request)
            request.session, request.turn = self.session, next(self._turns)
            request.sent = self._clock()
            old = self.active
            if old is None or not old.touched:
                # Nothing was being generated, so no end-of-turn will arrive for it.
                if old is not None:
                    self._close(old)
                    self._continuing = True      # unless it had just started after all
                self._open(request)
            else:
                self.next = request          # opened when the old turn's end arrives

    def _open(self, request: Request) -> None:
        request.state = "open"
        self.active = self.last = request

    def _close(self, request: Request) -> None:
        request.state = "closed"
        self._closed_at = self._clock()
        if self.active is request:
            self.active = None

    def close_active(self) -> None:
        with self._lock:
            if self.active is not None:
                self._close(self.active)
            if self.next is not None:
                self._open(self.next)
                self.next = None

    def continuing(self) -> None:
        """More input for the SAME request is going out (a captured image)."""
        with self._lock:
            self._continuing = True

    # ── voice ────────────────────────────────────────────────────────────────
    def heard_speech(self) -> None:
        self.voice_at = self._clock()

    def voice_open(self, origin: str = VOICE) -> Request | None:
        """The request for speech just sent, creating it once per utterance.
        None means a late transcript of an utterance that was already answered."""
        with self._lock:
            for r in (self.next, self.active):
                if r is not None and r.origin in (VOICE, REMOTE_VOICE) and not r.stopped:
                    if not r.touched or self.voice_at <= r.touched + .2:
                        self._voice_used = max(self._voice_used, self.voice_at)
                        return r
            if not self.session:
                return None
            fresh = self.voice_at > self._voice_used
            if not fresh and (self.active is not None or self._clock() - self._closed_at < LATE):
                return None
            self._voice_used = self.voice_at
            r = Request("", origin, context=self._question)
            r.session, r.turn, r.sent = self.session, next(self._turns), self._clock()
            if self.active is None or not self.active.touched:
                if self.active is not None:
                    self._close(self.active)
                self._open(r)
            else:
                self.next = r
            return r

    def late_words(self, text: str) -> None:
        """A transcript that arrived after its turn ended. It completes the record
        of that turn and never starts or extends another one."""
        with self._lock:
            r = self.last
            if r is not None and r.origin in (VOICE, REMOTE_VOICE):
                r.text = (r.text + " " + text).strip()

    # ── provider events ──────────────────────────────────────────────────────
    def activity(self) -> Request | None:
        """Audio, words or a call arrived. Returns the request it answers."""
        with self._lock:
            self._swallow = False
            if self.active is None:
                self.voice_open()
            if self.active is not None:
                self.active.touched = self._clock()
            return self.active

    def interrupted(self) -> None:
        with self._lock:
            if self.next is not None:
                self.close_active()
                self._swallow = True
            elif self._continuing:
                self._swallow = True
            self._continuing = False

    def turn_complete(self) -> str:
        """'ignored' the tail of an interrupted turn; 'pending' the provider is
        waiting for a tool result; 'closed' the request is finished."""
        with self._lock:
            if self._swallow:
                self._swallow = False
                return "ignored"
            self._continuing = False
            if self.pending_calls():
                return "pending"
            self.close_active()
            return "closed"

    def said(self, text: str, request: Request | None) -> None:
        """NEXUS finished saying this. A question gives the next answer its subject."""
        with self._lock:
            self._question = text if str(text).rstrip().endswith(("?", "؟")) else ""
            if request is not None:
                request.answered = self._clock()

    def stop(self) -> Request | None:
        """The user pressed Stop. Work already done stands; nothing new starts."""
        with self._lock:
            if self.next is not None:
                self.next.stopped = True
            if self.active is not None:
                self.active.stopped = True
            return self.active

    # ── function calls ───────────────────────────────────────────────────────
    def receive(self, call_id, name, args, session: str | None = None) -> Call:
        with self._lock:
            session = self.session if session is None else session
            args = dict(args) if isinstance(args, dict) else {}
            owner = self.active or self.last
            # The same id twice is the same call, unless it already finished for
            # another request: some local models number their calls from zero.
            for c in reversed(self.calls):
                if call_id and c.id == str(call_id) and c.name == name and c.args == args and c.state != "failed" and (
                        (c.session == session and (c.request is owner or not c.finished))
                        or (not c.finished and self._clock() - c.received < 5)):
                    return c
            from core.execution import is_read_only
            call = Call(str(call_id or ""), str(name), args, session, owner,
                        name in _READ_ONLY or is_read_only(name, args))
            if owner is not None:
                owner.had_tool = True
            self.calls.append(call)
            return call

    def find(self, call_id, session: str | None = None) -> Call | None:
        session = self.session if session is None else session
        with self._lock:
            return next((c for c in reversed(self.calls)
                         if call_id and c.id == str(call_id) and c.session == session), None)

    def admit(self, call: Call) -> str:
        """'' when the call may run now, otherwise the reason it may not."""
        with self._lock:
            if call.session != self.session:
                return "the voice session it belonged to has ended"
            if call.delivery == "withdrawn":
                return "the provider withdrew it"
            if call.state != "received":
                return "this call was already handled"
            r = call.request
            if r is None:
                return ""
            if r.stopped:
                return "the user pressed Stop"
            if call.read_only:
                return ""
            if not r.tools:
                return "an announcement may not act on the computer"
            if self.replay_of(call) is not None:
                return "it repeats an action that already ran for an earlier request"
            return ""

    def replay_of(self, call: Call) -> Call | None:
        with self._lock:
            r = call.request
            if r is None or call.read_only:
                return None
            for old in reversed(self.actions):
                if old is call or not old.acted:
                    continue
                if not same_effect(old.name, old.args, call.name, call.args):
                    continue
                if old.request is not None and old.request.root is r.root:
                    # The provider never saw the first result, so this is a replay
                    # and not the user asking for two of something.
                    return old if old.delivery in ("withdrawn", "lost") else None
                return None if self._refers(r, old) else old
            return None

    @staticmethod
    def _refers(request: Request, old: Call) -> bool:
        said = words(request.text)
        if any(w in _REPEAT for w in said):
            return True
        first = old.request.text if old.request is not None else ""
        if first and words(first) == said:
            return True
        about = content_words(_flat(old.args)) | content_words(old.name) | content_words(first)
        own = content_words(request.text)
        if any(_alike(a, b) for a in own for b in about):
            return True
        if request.context:                         # "Shall I open Calculator again?" "Yes"
            asked = content_words(request.context)
            target = content_words(_flat(old.args)) or content_words(old.name)
            if any(_alike(a, b) for a in asked for b in target):
                return True
        # Another script cannot be compared with Latin arguments. A healthy history
        # gets the benefit of the doubt for a full sentence, a broken one does not.
        latin = any("a" <= c <= "z" for w in said for c in w)
        return bool(len(said) > 1 and not latin and old.delivery == "sent")

    def start(self, call: Call, execution: str = "") -> None:
        with self._lock:
            call.state, call.execution = "running", execution
            if not call.read_only:
                self.actions.append(call)

    def finish(self, call: Call, result: str, status: str) -> None:
        with self._lock:
            call.result, call.finished = str(result), self._clock()
            # "ask" and "blocked" changed nothing, so asking again is not a repeat.
            call.state = "failed" if status in ("failed", "blocked", "ask") else "done"

    def refuse(self, call: Call) -> None:
        with self._lock:
            call.state = "refused"

    def note_action(self, request: Request | None, name: str, args: dict) -> None:
        """An action NEXUS ran itself for a spoken request, without a tool call."""
        with self._lock:
            call = Call("", name, dict(args), self.session, request, False,
                        state="done", delivery="lost")
            self.actions.append(call)

    def withdraw(self, ids) -> list[Call]:
        with self._lock:
            out = []
            for i in ids:
                call = self.find(i)
                if call is not None and call.delivery != "withdrawn":
                    call.delivery = "withdrawn"
                    out.append(call)
            return out

    def delivered(self, calls) -> None:
        with self._lock:
            now = self._clock()
            for c in calls:
                if c.delivery == "pending":
                    c.delivery = "sent"
                if c.request is not None:
                    c.request.touched = now

    def known_answer(self, call: Call) -> str:
        """While delivering recovered results, a read the model asks for once
        more is answered from what it already returned."""
        with self._lock:
            r = call.request
            if r is None or r.parent is None or not call.read_only:
                return ""
            return next((c.result for c in reversed(self.calls)
                         if c is not call and c.state == "done" and c.name == call.name
                         and c.request is not None and c.request.root is r.root
                         and same_effect(c.name, c.args, call.name, call.args)), "")

    def describe(self, call: Call) -> dict:
        r = call.request
        with self._lock:
            old = next((c for c in reversed(self.actions) if c is not call and c.acted
                        and same_effect(c.name, c.args, call.name, call.args)), None)
        again = bool(r and old and old.request is not None and old.request.root is not r.root
                     and words(old.request.text) != words(r.text))
        return {"again": again,
                "session": call.session, "call": call.id,
                "request": r.id if r else "", "turn": r.turn if r else 0,
                "origin": r.origin if r else ""}
