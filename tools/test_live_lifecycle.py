"""Regression tests for tool isolation, conversation state and the Live lifecycle.

Every test here drives the real JarvisLive.run() against tools/live_sim.py, a
simulation of the Gemini Live protocol whose model is a worst case on purpose:
it asks again for any function call its history shows without a response.

    python -m tools.test_live_lifecycle
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import live_turns, local_answers                              # noqa: E402
from core.live_turns import DESKTOP, REMOTE, SYSTEM, VOICE, Request, TurnBook   # noqa: E402
from tools.live_sim import Rig, content                                  # noqa: E402

CALC = ("open_app", {"app_name": "Calculator"})
NOTE = ("open_app", {"app_name": "Notepad"})
RULES = {
    "open calculator": [CALC], "the calculator on screen": [CALC], "the notepad on screen": [NOTE], "open the calculator": [CALC], "open notepad": [NOTE],
    "best instructor": [("recall_memory", {"query": "best instructor"})],
    "find laptop prices": [("web_search", {"query": "laptop prices"})],
    "research batteries": [("background_tasks", {"action": "start", "task": "batteries"})],
    "[background task finished]": "Your research is finished.",
}


class Live(unittest.IsolatedAsyncioTestCase):
    async def rig(self, **svc):
        rig = Rig(dict(RULES))
        for k, v in svc.items():
            setattr(rig.svc, k, v)
        ctx = rig.started()
        await ctx.__aenter__()
        self.addAsyncCleanup(ctx.__aexit__, None, None, None)
        return rig

    async def replied(self, rig, n):
        await rig.until(lambda: len(rig.replies()) >= n, what=f"{n} replies")
        await rig.quiet()


class RepeatedCommands(Live):
    """Open Calculator, then Hi. The model asks for Calculator again every time."""

    async def _calculator_then_talk(self, send, first="Open calculator", **svc):
        rig = await self.rig(replay_done=True, **svc)
        await send(rig, first)
        await self.replied(rig, 1)
        self.assertEqual(rig.count("open_app"), 1)
        for n, text in enumerate(("Hi", "How are you today", "Tell me a joke"), 2):
            await send(rig, text)
            await self.replied(rig, n)
            self.assertEqual(rig.count("open_app"), 1, text)
        # The model really did ask again: the guard, not luck, stopped it.
        self.assertGreaterEqual(sum("Ignored a repeat" in x for x in rig.logs), 3)
        await send(rig, first + " again")
        await rig.until(lambda: rig.count("open_app") == 2, what="a real second request")
        return rig

    async def test_typed_on_the_desktop(self):
        # A plain "open calculator" typed here is routed without the model.
        await self._calculator_then_talk(Rig.desktop, "I want the calculator on screen")

    async def test_order_routed_without_the_model_is_not_repeated_by_it(self):
        rig = await self.rig()
        await rig.desktop("Open calculator")
        self.assertEqual(rig.direct, ["Open calculator"])
        rig.svc.rules = {"hi": [CALC]}             # the model invents the old order
        await rig.desktop("Hi"); await self.replied(rig, 1)
        self.assertEqual((rig.count("open_app"), len(rig.direct)), (0, 1))

    async def test_remote_dashboard(self):
        await self._calculator_then_talk(Rig.phone)

    async def test_local_voice(self):
        await self._calculator_then_talk(Rig.voice)

    async def test_local_voice_with_a_late_transcript(self):
        """The function call arrives before the words that explain it."""
        await self._calculator_then_talk(Rig.voice, transcript_delay=.15)

    async def test_command_on_one_device_then_hi_on_another(self):
        rig = await self.rig(replay_done=True)
        await rig.phone("Open calculator"); await self.replied(rig, 1)
        await rig.voice("Hi"); await self.replied(rig, 2)
        await rig.desktop("Hello there"); await self.replied(rig, 3)
        self.assertEqual(rig.count("open_app"), 1)

    async def test_the_model_is_told_what_was_said_now(self):
        rig = await self.rig(replay_done=True)
        await rig.phone("Open calculator"); await self.replied(rig, 1)
        await rig.phone("Hi"); await self.replied(rig, 2)
        refused = rig.svc.session.responses[-1].response
        self.assertEqual(refused["status"], "blocked")
        self.assertIn('"Hi"', refused["result"])


class ProviderWithdrawal(Live):
    async def test_an_announcement_waits_for_a_running_tool(self):
        rig = await self.rig()
        rig.delay["open_app"] = .3
        await rig.phone("Open calculator")
        await rig.until(lambda: rig.count("open_app") == 1)
        rig.live.plugin_say("[BACKGROUND TASK FINISHED] batteries")
        await self.replied(rig, 2)
        self.assertFalse([x for x in rig.logs if "withdrew" in x])
        self.assertIn("Finished open_app", rig.replies()[0])
        await rig.phone("Hi"); await self.replied(rig, 3)
        self.assertEqual(rig.count("open_app"), 1)

    async def test_stored_best_instructor_is_recalled(self):
        rig = await self.rig()
        with patch("main.search_memory", side_effect=lambda q, limit=8: "best_instructor: Miss Example"):
            await rig.phone("Who is my best instructor?")
            await self.replied(rig, 1)
        self.assertIn("Miss Example", rig.replies()[-1])

    async def test_withdrawn_recall_is_recovered_not_lost(self):
        rig = await self.rig()
        hits = []

        def memory(q, limit=8):
            hits.append(q); time.sleep(.2)
            return "best_instructor: Miss Example"
        with patch("main.search_memory", side_effect=memory):
            await rig.phone("Who is my best instructor?")
            await rig.until(lambda: hits)
            s = rig.svc.session
            s._interrupt()                       # the provider withdraws the call by itself
            await rig.until(lambda: any("withdrew" in x for x in rig.logs))
            await self.replied(rig, 1)
        self.assertEqual(len(hits), 1, "the recall must not run twice")
        withdrawn = next(c for c in rig.live._turns.calls if c.delivery == "withdrawn")
        self.assertNotIn(withdrawn.id, [r.id for r in s.responses], "a withdrawn call gets no response")
        self.assertTrue(any("Miss Example" in t and "[RESULT FOR AN EARLIER REQUEST]" in t
                            for _, t in s.sent_turns), s.sent_turns)

    async def test_withdrawn_action_finishes_once(self):
        rig = await self.rig()
        rig.delay["open_app"] = .2
        await rig.phone("Open calculator")
        await rig.until(lambda: rig.count("open_app") == 1)
        rig.svc.session._interrupt()
        await self.replied(rig, 1)
        await rig.phone("Hi"); await self.replied(rig, 2)
        self.assertEqual(rig.count("open_app"), 1)

    async def test_call_withdrawn_before_it_starts_never_runs(self):
        rig = await self.rig()
        rig.delay["open_app"] = .2
        rig.svc.rules["two things"] = [CALC, NOTE]
        await rig.phone("two things")
        await rig.until(lambda: rig.count("open_app") == 1)
        rig.svc.session._interrupt()
        await rig.until(lambda: any("withdrew" in x for x in rig.logs))
        await asyncio.sleep(.6)
        gone = [c for c in rig.live._turns.calls if c.name == "open_app"][1]
        self.assertEqual((gone.args["app_name"], gone.state, gone.execution), ("Notepad", "received", ""))
        # Both were asked for. Calculator ran once; Notepad only ran if the model
        # asked again for the part that had never happened.
        self.assertEqual(rig.ran.count(CALC), 1)
        self.assertLessEqual(rig.ran.count(NOTE), 1)


class StopAndReconnect(Live):
    async def test_stop_does_not_reconnect_or_replay(self):
        rig = await self.rig(chunks=50, replay_done=True)
        await rig.phone("Open calculator")
        await rig.until(lambda: rig.live._is_speaking)
        for n in range(4):
            rig.live._request_interrupt()
            await rig.until(lambda: not rig.live._is_speaking)
            await rig.phone(f"Tell me story number {n}")
            await rig.until(lambda: rig.live._is_speaking, what="the next reply is heard")
        self.assertEqual(len(rig.svc.sessions), 1, "Stop must keep the session")
        self.assertEqual(rig.count("open_app"), 1)

    async def test_stop_leaves_the_microphone_alone(self):
        rig = await self.rig(chunks=50)
        await rig.phone("Tell me a story")
        await rig.until(lambda: rig.live._is_speaking)
        rig.live._request_interrupt()
        await rig.until(lambda: not rig.live._is_speaking)
        self.assertFalse(rig.live.ui.muted)
        await rig.quiet()
        await rig.voice("Hello")
        await rig.until(lambda: any(x == "You: Hello" for x in rig.logs))

    async def test_stop_during_a_tool_runs_it_once(self):
        rig = await self.rig()
        rig.delay["open_app"] = .3
        await rig.phone("Open calculator")
        await rig.until(lambda: rig.count("open_app") == 1)
        rig.live._request_interrupt()
        await asyncio.sleep(.6)
        await rig.phone("Hi"); await self.replied(rig, 1)
        self.assertEqual((rig.count("open_app"), len(rig.svc.sessions)), (1, 1))

    async def test_reconnect_during_a_tool_cannot_run_it_twice(self):
        """The resumed history still shows the call unanswered, so the model asks again."""
        for voluntary in (True, False):
            with self.subTest(voluntary=voluntary):
                rig = await self.rig()
                rig.delay["open_app"] = .4
                await rig.phone("Open calculator")
                await rig.until(lambda: rig.count("open_app") == 1)
                rig.svc.session.issue_handle()
                await asyncio.sleep(.03)
                with patch("main._BACKOFF_MAX", .05, create=True):
                    if voluntary:
                        rig.live.request_reconnect(reason="test")
                    else:
                        rig.svc.session.drop()
                    await rig.until(lambda: len(rig.svc.sessions) == 2 and rig.live.session, 12)
                self.assertTrue(rig.svc.session.resumed)
                await self.replied(rig, 1)
                await rig.phone("Hi"); await self.replied(rig, 2)
                self.assertEqual(rig.count("open_app"), 1)

    async def test_result_of_a_read_survives_a_reconnect(self):
        rig = await self.rig()
        rig.delay["web_search"] = .4
        await rig.phone("Find laptop prices")
        await rig.until(lambda: rig.count("web_search") == 1)
        rig.live.request_reconnect(reason="test")
        await rig.until(lambda: any("[RESULT FOR AN EARLIER REQUEST]" in t
                                    for _, t in rig.svc.session.sent_turns), 12)
        self.assertEqual(rig.count("web_search"), 1)

    async def test_completed_requests_are_not_resent_after_reconnect(self):
        rig = await self.rig()
        await rig.phone("Open calculator"); await self.replied(rig, 1)
        rig.live.request_reconnect(reason="test")
        await rig.until(lambda: len(rig.svc.sessions) == 2 and rig.live.session, 12)
        await asyncio.sleep(.3)
        self.assertEqual(rig.svc.session.sent_turns, [])
        self.assertEqual(rig.count("open_app"), 1)

    async def test_a_reply_that_never_ends_still_recovers(self):
        rig = await self.rig(chunks=100000)
        await rig.phone("Tell me a story")
        await rig.until(lambda: rig.live._is_speaking)
        with patch("main._STOP_LIMIT", .3):
            rig.live._request_interrupt()
            rig.svc.session.gen.cancel()         # the service goes silent mid-turn
            await rig.until(lambda: len(rig.svc.sessions) == 2, 12)

    async def test_stop_with_a_local_engine_does_not_delay_the_next_message(self):
        """The local pipeline ends no turn when it is cancelled."""
        rig = await self.rig(chunks=100000)
        await rig.phone("Tell me a story")
        await rig.until(lambda: rig.live._is_speaking)
        rig.live._engine = Mock()
        rig.live._engine.interrupt.side_effect = lambda **_: rig.svc.session.gen.cancel()
        rig.live._request_interrupt()
        await rig.until(lambda: rig.live._engine.interrupt.called)
        began = time.monotonic()
        rig.svc.chunks = 4
        await rig.phone("Hi")
        await rig.until(lambda: rig.replies())
        self.assertLess(time.monotonic() - began, 1.0)

    async def test_idle_session_closed_by_the_service_is_not_an_error(self):
        rig = await self.rig()
        rig.svc.session.events.put_nowait(ConnectionError(
            "1008 policy violation. Session closed due to client inactivity"))
        await rig.until(lambda: len(rig.svc.sessions) == 2 and rig.live.session, 3)
        self.assertFalse([x for x in rig.logs if x.startswith(("ERR", "NET: Connection failed"))])


class Concurrency(Live):
    async def test_background_task_and_unrelated_talk(self):
        rig = await self.rig(replay_done=True)
        await rig.phone("Research batteries"); await self.replied(rig, 1)
        await rig.voice("How are you"); await self.replied(rig, 2)
        rig.live.plugin_say("[BACKGROUND TASK FINISHED] batteries")
        await rig.phone("Hi")
        await self.replied(rig, 4)
        self.assertEqual(rig.count("background_tasks"), 1)
        self.assertTrue(any("research is finished" in x or "background" in x for x in rig.replies()))

    async def test_a_slow_tool_does_not_block_the_next_message(self):
        rig = await self.rig()
        rig.delay["web_search"] = 1.2
        with patch("main._DETACH_AFTER", .2):
            await rig.phone("Find laptop prices")
            await rig.until(lambda: rig.count("web_search") == 1)
            began = time.monotonic()
            await rig.phone("Hi")
            await rig.until(lambda: "NEXUS: Okay." in rig.logs)
            self.assertLess(time.monotonic() - began, 1.0)
            await rig.until(lambda: any("[RESULT FOR AN EARLIER REQUEST]" in t
                                        for _, t in rig.svc.session.sent_turns))
        self.assertEqual(rig.count("web_search"), 1)

    async def test_rapid_commands_each_run_once_in_order(self):
        rig = await self.rig()
        rig.delay["open_app"] = .1
        await rig.phone("Open calculator")
        await rig.phone("Open notepad")
        await rig.phone("Hi")
        await self.replied(rig, 3)
        self.assertEqual([a["app_name"] for _, a in rig.ran], ["Calculator", "Notepad"])
        self.assertFalse([x for x in rig.logs if "withdrew" in x])

    async def test_simultaneous_remote_and_local_requests(self):
        rig = await self.rig()
        rig.delay["open_app"] = .1
        await asyncio.gather(rig.desktop("I want the notepad on screen"), rig.phone("Open calculator"))
        await self.replied(rig, 2)
        self.assertEqual(sorted(a["app_name"] for _, a in rig.ran), ["Calculator", "Notepad"])
        calls = [c for c in rig.live._turns.calls]
        self.assertEqual({(c.request.origin, c.args["app_name"]) for c in calls},
                         {("desktop", "Notepad"), ("remote", "Calculator")})
        self.assertEqual(len({c.request.id for c in calls}), 2)

    async def test_voice_and_phone_at_once_keep_their_own_words(self):
        rig = await self.rig()
        await rig.voice("Open notepad")
        await rig.phone("Open calculator")
        await self.replied(rig, 2)
        owners = {(c.request.origin, c.request.text, c.args["app_name"]) for c in rig.live._turns.calls}
        self.assertEqual(owners, {("voice", "Open notepad", "Notepad"),
                                  ("remote", "Open calculator", "Calculator")})

    async def test_execution_record_names_its_origin(self):
        from core import execution
        rig = await self.rig()
        await rig.phone("Open calculator"); await self.replied(rig, 1)
        call = rig.live._turns.calls[-1]
        row = json.loads(execution.log_path().read_text("utf-8").splitlines()[-1])
        self.assertEqual((row["origin"]["request"], row["origin"]["session"], row["origin"]["origin"]),
                         (call.request.id, call.session, "remote"))
        self.assertNotIn("Calculator", json.dumps(row))


class LocalAnswers(Live):
    async def test_clock_date_and_stats_use_no_model_and_no_web(self):
        rig = await self.rig()
        for text in ("What time is it?", "what's today's date", "CPU usage"):
            await rig.phone(text)
            await rig.desktop(text)
        await rig.until(lambda: len(rig.replies()) == 6)
        self.assertEqual((rig.svc.session.sent_turns, rig.ran), ([], []))

    async def test_web_search_for_the_time_is_answered_here(self):
        rig = await self.rig()
        rig.svc.rules["clock please"] = [("web_search", {"query": "what time is it"})]
        await rig.phone("clock please"); await self.replied(rig, 1)
        self.assertEqual(rig.count("web_search"), 0)
        self.assertIn("this computer", str(rig.svc.session.responses[-1].response))

    def test_only_whole_questions_match(self):
        for text in ("what time is it in Tokyo", "what time is my class", "set the date", "open calculator",
                     "what is the release date of windows 12", "write an essay about cpu usage", "Hi"):
            self.assertEqual(local_answers.kind(text), "", text)


class Book(unittest.TestCase):
    """core/live_turns.py on its own, with a clock the test controls."""

    def setUp(self):
        self.now = 100.0
        self.b = TurnBook(clock=lambda: self.now)
        self.b.begin_session()
        self.n = 0

    def ask(self, text, origin=DESKTOP, **kw):
        r = Request(text, origin, **kw)
        r.created = self.now
        self.b.queue(r); self.b.sending(r)
        return r

    def call(self, name, args):
        self.n += 1
        self.b.activity()
        return self.b.receive(f"c{self.n}", name, args)

    def run_call(self, c):
        self.assertEqual(self.b.admit(c), "")
        self.b.start(c); self.b.finish(c, "ok", "done"); self.b.delivered([c])
        self.b.turn_complete()

    def done(self, text, name="open_app", args=None):
        self.ask(text); self.run_call(self.call(name, args or {"app_name": "Calculator"}))

    def admitted(self, text, name="open_app", args=None):
        self.ask(text)
        ok = not self.b.admit(self.call(name, args or {"app_name": "Calculator"}))
        self.b.finish(self.b.calls[-1], "", "blocked"); self.b.delivered([self.b.calls[-1]])
        self.b.turn_complete()
        return ok

    def test_what_counts_as_asking_again(self):
        self.done("Open calculator")
        for text, ok in (("Hi", False), ("Hello, how are you?", False), ("Who made you?", False),
                         ("open it again", True), ("open the calc", True), ("one more time, same thing", True),
                         ("dobara karo", True), ("Calculator please", True)):
            self.assertEqual(self.admitted(text), ok, text)

    def test_different_action_is_not_a_repeat(self):
        self.done("Open calculator")
        self.assertTrue(self.admitted("I need to write something down", args={"app_name": "Notepad"}))
        self.done("volume up", "computer_settings", {"action": "volume_up"})
        self.assertTrue(self.admitted("louder", "computer_settings", {"action": "volume_up"}))

    def test_yes_to_a_question_about_it(self):
        self.done("Open calculator")
        self.b.said("Shall I open Calculator again?", None)
        self.assertTrue(self.admitted("yes"))
        self.b.said("Anything else?", None)
        self.assertFalse(self.admitted("yes"))

    def test_same_request_may_act_twice_unless_the_result_was_lost(self):
        self.ask("press it twice")
        a = self.call("computer_settings", {"action": "volume_up"})
        self.b.start(a); self.b.finish(a, "ok", "done"); self.b.delivered([a])
        self.assertEqual(self.b.admit(self.call("computer_settings", {"action": "volume_up"})), "")
        c = self.b.calls[-1]
        self.b.start(c); self.b.finish(c, "ok", "done"); self.b.withdraw([c.id])
        self.assertIn("already ran", self.b.admit(self.call("computer_settings", {"action": "volume_up"})))

    def test_previous_session_and_withdrawn_calls_are_refused(self):
        self.ask("Open calculator")
        old, gone = self.call(*CALC), self.call(*NOTE)
        self.b.withdraw([gone.id])
        self.assertIn("withdrew", self.b.admit(gone))
        self.b.begin_session()
        self.assertIn("session", self.b.admit(old))

    def test_redelivered_call_is_the_same_call(self):
        self.ask("Open calculator")
        c = self.call(*CALC)
        self.assertIs(self.b.receive(c.id, *CALC), c)
        self.b.start(c)
        self.assertIn("already handled", self.b.admit(c))

    def test_announcements_cannot_act(self):
        self.ask("[ALERT] battery low", SYSTEM, tools=False)
        self.assertIn("announcement", self.b.admit(self.call(*CALC)))
        self.assertEqual(self.b.admit(self.call("recall_memory", {"query": "x"})), "")

    def test_sending_order(self):
        self.ask("Open calculator"); c = self.call(*CALC)
        alert, hi = Request("alert", SYSTEM), Request("Hi", REMOTE)
        for r in (alert, hi):
            r.created = self.now; self.b.queue(r)
        self.assertFalse(self.b.can_send(hi), "never while a call is unanswered")
        self.b.start(c); self.b.finish(c, "ok", "done"); self.b.delivered([c]); self.b.turn_complete()
        self.assertFalse(self.b.can_send(alert), "people first")
        self.assertTrue(self.b.can_send(hi))

    def test_late_words_do_not_join_the_next_request(self):
        self.b.heard_speech()
        r = self.b.voice_open(VOICE); r.text = "Open"
        self.now += 1; self.b.activity(); self.b.turn_complete()
        self.now += .3
        self.assertIsNone(self.b.voice_open(VOICE))
        self.b.late_words("calculator")
        self.assertEqual(r.text, "Open calculator")
        self.now += 1; self.b.heard_speech()
        self.assertEqual(self.b.voice_open(VOICE).text, "")


if __name__ == "__main__":
    unittest.main(verbosity=1)
