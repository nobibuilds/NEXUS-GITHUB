"""tools/live_sim.py — a scripted stand-in for the Gemini Live service.

It reproduces the protocol rules that matter for tool safety, taken from the
Live API reference (ai.google.dev/api/live and .../live-api/capabilities):

* client content with turn_complete=True always interrupts the running
  generation. Function calls still waiting for a response are dropped and their
  ids are reported in tool_call_cancellation.
* the model says nothing more after a function call until its response arrives.
* a resumed session starts from the state the handle was issued for, not from
  the moment the socket closed.

The "model" is a worst case on purpose. If its history holds a function call that
never got a response it asks for that call again on the next turn, whatever the
user said. That is the behaviour behind "Hi" reopening Calculator. `replay_done`
goes further and repeats calls that WERE answered.

This is a simulation. It proves what NEXUS does with a given stream of events; it
does not prove what Google's service will send.
"""
from __future__ import annotations

import asyncio
import copy
import itertools
import tempfile
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

PCM = b"\x10\x10" * 2400            # 100 ms at 24 kHz


def message(**kw):
    base = dict(data=None, server_content=None, tool_call=None, go_away=None,
                session_resumption_update=None, tool_call_cancellation=None)
    base.update(kw)
    return SimpleNamespace(**base)


def content(**kw):
    base = dict(interrupted=False, output_transcription=None, input_transcription=None,
                turn_complete=False, interim_input_transcription=None)
    base.update(kw)
    return SimpleNamespace(**base)


class Service:
    """What survives between sockets: handles, scripts and the record of traffic."""

    def __init__(self, rules):
        self.rules = rules               # text -> [("tool", args)] | reply str
        self.replay_done = False
        self.handles = {}
        self.sessions = []
        self.heard = deque()             # what the next spoken utterance "was"
        self.transcript_delay = 0.0
        self.chunk_gap = 0.004
        self.chunks = 4
        self.auto_handles = True
        self._ids = itertools.count(1)

    @property
    def session(self):
        return self.sessions[-1]

    def next_id(self):
        return f"fc-{next(self._ids)}"


class Session:
    def __init__(self, service, handle=None):
        self.svc = service
        self.history = copy.deepcopy(service.handles.get(handle, []))
        self.resumed = handle is not None
        self.events = asyncio.Queue()
        self.gen = None
        self.waiting = {}                 # call id -> history entry without response
        self.sent_turns = []
        self.responses = []
        self.closed = False
        service.sessions.append(self)

    # client -> server
    async def send_client_content(self, *, turns, turn_complete=True):
        if self.closed:
            raise ConnectionError("closed")
        rows = turns if isinstance(turns, list) else [turns]
        text = "\n".join(p.get("text", "") for r in rows for p in r["parts"])
        first = rows[-1]["parts"][-1 if "inline_data" in rows[-1]["parts"][0] else 0].get("text", "")
        self.sent_turns.append((time.monotonic(), text))
        self._interrupt()
        self.history.append({"user": text})
        if turn_complete:
            self.gen = asyncio.create_task(self._generate(first))

    async def send_realtime_input(self, *, audio=None, audio_stream_end=None, text=None):
        if audio_stream_end and self.svc.heard:
            words = self.svc.heard.popleft()
            self.history.append({"user": words})

            async def transcribe():
                await asyncio.sleep(self.svc.transcript_delay)
                self.push(server_content=content(input_transcription=SimpleNamespace(text=words)))
            job = asyncio.create_task(transcribe())
            if not self.svc.transcript_delay:
                await job
            self.gen = asyncio.create_task(self._generate(words))

    async def send_tool_response(self, *, function_responses):
        if self.closed:
            raise ConnectionError("closed")
        for r in function_responses:
            self.responses.append(r)
            row = self.waiting.pop(r.id, None)
            if row is not None:              # a dropped call's response is ignored
                row["result"] = str(r.response)
        if not self.waiting and self.gen is not None and self.gen.done():
            self.gen = asyncio.create_task(self._after_tools())

    # server side
    def push(self, **kw):
        self.events.put_nowait(message(**kw))

    def _interrupt(self):
        busy = self.gen is not None and not self.gen.done()
        if busy:
            self.gen.cancel()
        if busy or self.waiting:
            self.push(server_content=content(interrupted=True))
            if self.waiting:
                self.push(tool_call_cancellation=SimpleNamespace(ids=list(self.waiting)))
                self.waiting.clear()
            self.push(server_content=content(turn_complete=True))

    def issue_handle(self):
        key = f"h{len(self.svc.handles) + 1}"
        self.svc.handles[key] = copy.deepcopy(self.history)
        self.push(session_resumption_update=SimpleNamespace(resumable=True, new_handle=key))
        return key

    def call(self, calls):
        out = []
        for name, args in calls:
            cid = self.svc.next_id()
            row = {"call": (name, args), "result": None}
            self.history.append(row)
            self.waiting[cid] = row
            out.append(SimpleNamespace(id=cid, name=name, args=dict(args)))
        self.push(tool_call=SimpleNamespace(function_calls=out))
        return out

    async def _generate(self, text):
        await asyncio.sleep(.005)
        stale = [r["call"] for r in self.history if "call" in r and
                 (r["result"] is None or self.svc.replay_done)]
        plan = next((v for k, v in self.svc.rules.items() if k.lower() in text.lower()), "Okay.")
        if isinstance(plan, list):
            self.call(plan)
            return
        if stale:
            self.call([stale[-1]])
            return
        await self._say(plan)

    async def _after_tools(self):
        last = next(r for r in reversed(self.history) if "call" in r)
        await self._say(f"Finished {last['call'][0]}. {last['result'][:400]}")

    async def _say(self, words):
        for n in range(self.svc.chunks):
            self.push(data=PCM, server_content=content(
                output_transcription=SimpleNamespace(text=words) if n == 0 else None))
            await asyncio.sleep(self.svc.chunk_gap)
        self.history.append({"model": words})
        self.push(server_content=content(turn_complete=True))
        if self.svc.auto_handles:
            self.issue_handle()

    async def receive(self):
        while True:
            item = await self.events.get()
            if isinstance(item, Exception):
                raise item
            yield item

    def drop(self, text="1011 internal"):
        self.closed = True
        self.events.put_nowait(ConnectionError(text))


class Speaker:
    """An output device that plays in accelerated time."""

    def __init__(self, **kw):
        self.callback, self.block = kw["callback"], kw["blocksize"]
        self.latency, self.active = 0.01, True
        self.played = 0

    def start(self):
        def pull():
            while self.active:
                buf = bytearray(self.block * 2)
                self.callback(buf, self.block, None, None)
                self.played += any(buf)
                time.sleep(.002)
        threading.Thread(target=pull, daemon=True).start()

    def stop(self):
        self.active = False

    close = stop


class Rig:
    """JarvisLive.run() against the simulated service, with fake tools."""

    DECLS = [
        {"name": "open_app", "description": "Open an application", "parameters": {
            "type": "OBJECT", "properties": {"app_name": {"type": "STRING"}}, "required": ["app_name"]}},
        {"name": "web_search", "description": "Search", "parameters": {
            "type": "OBJECT", "properties": {"query": {"type": "STRING"}}, "required": ["query"]}},
        {"name": "background_tasks", "description": "Long work", "parameters": {
            "type": "OBJECT", "properties": {"action": {"type": "STRING"}, "task": {"type": "STRING"}},
            "required": ["action"]}},
    ]

    def __init__(self, rules):
        self.svc = Service(rules)
        self.ran = []                     # (tool, args) actually executed
        self.delay = {}                   # tool -> seconds
        self.logs = []
        self.direct = []                  # orders NEXUS routed itself, without the model

    def run_tool(self, name, args, ctx=None, **_):
        from core import outcome
        self.ran.append((name, dict(args)))
        time.sleep(self.delay.get(name, 0))
        if name == "background_tasks":
            return outcome.started(name, task_id="t1")
        return outcome.done(name, verified=True, target=str(next(iter(args.values()), "")))

    def _mission(self, text, ui=None):
        self.direct.append(text)
        return {"id": "mission"}

    def count(self, name):
        return sum(1 for n, _ in self.ran if n == name)

    @asynccontextmanager
    async def started(self):
        import main
        from core import execution
        from core.voice import PlaybackEngine
        execution.reset()
        # Nothing a test does may reach this computer or its records.
        folder = tempfile.TemporaryDirectory()
        execution.set_log_path(folder.name + "/executions.jsonl")
        ui = Mock(muted=False, current_file=None)
        ui.write_log.side_effect = self.logs.append
        live = self.live = object.__new__(main.JarvisLive)
        registry = Mock()
        registry.has.side_effect = lambda n: n in {d["name"] for d in self.DECLS}
        registry.run.side_effect = self.run_tool
        registry.scheduling.return_value = None
        plugins = Mock()
        plugins.has.return_value = False
        plugins.scheduling.return_value = None
        vl = Mock()
        vl.enforcing.return_value = vl.capture_busy.return_value = False
        for k, v in dict(
                ui=ui, session=None, audio_in_queue=None, out_queue=None, _loop=None,
                _speaking_lock=threading.Lock(), _interrupted=False, _engine=None, _engine_caps=None,
                _visemes=Mock(), _turn_done_event=None, _session_log=[], _asst_name="NEXUS",
                _play_cursor=0., _out_level=0., _wake_enabled=False, _awake=True, _wake_detector=None,
                _dashboard=None, _routines=None, _rx_deadline=None, _resume_handle=None,
                _reconnect_event=None, _platform_notes_shown=True, _briefing_sent=True,
                _pending_vision=None, _vision_cam_active=False, _vision_close_pending=False,
                _vision_busy=False, _vision_last_time=0., _last_out_logged="", _vl=vl,
                _enhanced_live=True, _tuned_live=True, _action_registry=registry, _plugin_registry=plugins,
                _last_user_speech=time.monotonic(), _wake_sleep_timeout=120., _summary_ids=deque(maxlen=40),
        ).items():
            object.__setattr__(live, k, v)
        live._tool_catalog = lambda: self.DECLS
        live._offered_tools = {d["name"] for d in main.TOOL_DECLARATIONS + self.DECLS}
        live._record_turn = AsyncMock()
        live._build_config = Mock()
        live._resolve_engine_caps = lambda: None
        live._save_session_summary = self.summary = AsyncMock()

        async def forever(*_):
            await asyncio.sleep(3600)
        live._listen_audio = live._run_system_monitor = live._run_background_monitor = forever
        live._run_proactive_mode = live._run_sleep_watch = forever

        @asynccontextmanager
        async def open_session(model, config):
            session = Session(self.svc, live._resume_handle)
            try:
                yield session
            finally:
                session.closed = True
        live._open_session = open_session

        real = PlaybackEngine
        with patch("main.PlaybackEngine", side_effect=lambda **kw: real(stream_factory=Speaker, **kw)), \
                patch("main.audio_devices"), patch("main.get_output_device", return_value=""), \
                patch("main._gemini_usable", return_value=True), patch("main._gemini") as gem, \
                patch("core.operator_missions.submit", side_effect=self._mission), \
                patch("main.confirm_gate"), patch("main.set_trim_notifier"), \
                patch("dashboard.server.DashboardServer", side_effect=RuntimeError("off")), \
                patch("main._TAIL_MARGIN", .01), patch("traceback.print_exc"):
            import main as m
            m.audio_devices.resolve.return_value = None
            gem.live_model.return_value = "sim"
            gem.note_live_failure.return_value = False
            job = asyncio.create_task(live.run())
            try:
                await self.until(lambda: live.session is not None and self.svc.sessions)
                await asyncio.sleep(.03)
                yield self
            finally:
                self.live._closing = True
                while not job.done():         # run() survives one cancellation by design
                    job.cancel()
                    await asyncio.wait({job}, timeout=.05)
                execution.set_log_path(None)
                folder.cleanup()

    async def until(self, check, timeout=5.0, what=""):
        end = time.monotonic() + timeout
        while not check():
            if time.monotonic() > end:
                raise AssertionError(f"timed out: {what or 'condition'}; ran={self.ran} logs={self.logs[-12:]}")
            await asyncio.sleep(.005)

    async def quiet(self, timeout=6.0, settle=.12):
        """Until the simulated service and NEXUS have both been idle for a moment."""
        end, since = time.monotonic() + timeout, None
        while time.monotonic() < end:
            s = self.svc.session
            busy = (s.waiting or (s.gen and not s.gen.done()) or not s.events.empty()
                    or self.live.session is None or self.live._input_paused())
            since = None if busy else (since or time.monotonic())
            if since and time.monotonic() - since > settle:
                return
            await asyncio.sleep(.01)
        raise AssertionError(f"never settled; ran={self.ran} logs={self.logs[-12:]}")

    # inputs, through the same entry points the app uses
    async def desktop(self, text):
        from core import command_scope
        await asyncio.to_thread(command_scope.typed, text, self.live._on_text_command)

    async def phone(self, text):
        await asyncio.to_thread(self.live.remote_submit_text, text, "phone")

    async def voice(self, words):
        import numpy as np
        self.svc.heard.append(words)
        for speech in [True] * 12 + [False]:
            self.live._on_mic_result(SimpleNamespace(clean=np.ones(320, "<i2").tobytes(), speech=speech,
                                                     t_capture=time.monotonic(), level=.2))
        self.live._end_input()

    def replies(self):
        return [x for x in self.logs if x.startswith("NEXUS:")]
