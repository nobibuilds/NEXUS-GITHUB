"""Offline regression tests. Live Office/provider exercises are in tools.benchmark.hyperdrive."""
import datetime
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import command_scope, operator_missions
from core.research import brief, brief_files, hyperdrive
from core.tasks.engine import TaskEngine
from core.tasks import desktop
from tools.benchmark.hyperdrive import GOAL
from tools.test_operator import Player


class HyperdriveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.engine = TaskEngine(self.root/"tasks", self.root/"reports", [desktop.agents_dir()], autostart=False)
        self.addCleanup(self.engine.shutdown, 2)
        self.player = Player()
        self.enterContext(patch("core.command_scope.inputlock.held", return_value=False))
        self.enterContext(patch("core.features.enabled", return_value=True))
        self.enterContext(patch("core.saving.known_folder", return_value=self.root))
        self.quote = "An AI model helped the researchers identify patterns in the observations."
        self.articles = tuple(brief.Article("https://openai.com/index/"+str(i), "Publisher "+str(i),
                              datetime.date.today().isoformat(), "Article "+str(i), self.quote*7)
                              for i in range(5))
        self.row = dict(quote=self.quote, notes="Discuss the study and compare its observations with further testing. "*5,
                        question="What evidence would change the conclusion?")
        self.enterContext(patch("core.gemini.as_json", side_effect=lambda s, **kw: [{}]*5 if s.startswith("You are a fact checker") else [self.row]*5))
        brief.compose.cache_clear()
        brief._passed.clear()
        self.addCleanup(brief.compose.cache_clear)

    def queue(self, guard=None):
        with command_scope.bind(command_scope.issue(GOAL, "desktop")):
            return operator_missions.submit(GOAL, self.player, guard, self.engine)

    def test_scope(self):
        self.assertEqual(hyperdrive.request(GOAL), ("artificial intelligence", 7))
        self.assertEqual(hyperdrive.request(GOAL.replace("seven","5").replace(
            "artificial intelligence", "space exploration")), ("space exploration", 5))
        for text in (GOAL+" Delete files.", GOAL.replace("and open", "and do not open"),
                     GOAL.replace("desktop", "network share")):
            self.assertIsNone(hyperdrive.request(text))

    def test_cannot_reconstruct_from_disk(self):
        tid = self.queue()["id"]
        other = TaskEngine(self.root/"tasks", self.root/"reports", [desktop.agents_dir()], autostart=False)
        self.addCleanup(other.shutdown, 2)
        self.assertEqual(other.get(tid)["status"], "failed")
        self.assertNotIn(tid, other._operators)

    def test_no_implicit_grant(self):
        task = operator_missions.submit(GOAL, self.player, engine=self.engine)
        self.assertFalse(task.get("hyperdrive"))
        self.assertIsNone(hyperdrive.OPEN.get())

    def test_cancel(self):
        tid = self.queue()["id"]
        self.assertTrue(self.engine.cancel(tid))
        self.assertNotIn(tid, self.engine._operators)
        self.assertFalse(list(self.root.glob("Research briefing*")))

    def test_dates_and_redirects(self):
        for date, url in [("2020-01-01","https://openai.com/old"), ("2099-01-01","https://openai.com/future"),
                          (datetime.date.today().isoformat(),"https://www.nature.com/subjects/ai?code=abc"),
                          (datetime.date.today().isoformat(),"https://example.com/")]:
            with patch.object(brief.web,"fetch_document",return_value=dict(url=url,
                       text=self.quote*9,title="test",date=date)):
                self.assertIsNone(brief.read("https://openai.com/test"))

    def test_duplicate_insufficient_and_unsupported(self):
        with self.assertRaises(ValueError):
            brief.select(self.articles[:2]*4, 5, "AI")
        self.assertFalse(brief.quoted(self.articles[0], "A completely fabricated statement about findings."))
        self.assertFalse(brief.grounded(self.articles[0], "A gain of 40%"))
        article = brief.Article("https://example.org", "Test", "2026-01-01",
                                "Report", 'We rated it "low" as a precaution.')
        self.assertFalse(brief.grounded(article, "The assessment raised the risk to 'low'."))
        self.row["notes"] = "Short."
        with self.assertRaises(ValueError):
            brief.compose(self.articles)

    def test_invalid_review_rejected(self):
        with patch("core.gemini.as_json", side_effect=[[self.row]*5, [{"notes":"invalid"}]*5]):
            with self.assertRaises(ValueError):
                brief.compose(self.articles)

    def asked(self, *replies):
        """Run compose on scripted replies, and record which articles each request held."""
        calls = []

        def reply(prompt, **_):
            calls.append([a.title for a in self.articles if '"'+a.title+'"' in prompt])
            return replies[len(calls)-1]
        return patch("core.gemini.as_json", side_effect=reply), calls

    def test_only_broken_notes_are_redone(self):
        bad = dict(self.row, notes="It improved results by 40%. "*8)
        model, calls = self.asked([self.row, bad, self.row, bad, self.row], [self.row, self.row], [{}]*5)
        with model:
            found = brief.compose(self.articles)
        self.assertEqual([f.source for f in found], list(self.articles))
        self.assertEqual(calls[1], ["Article 1", "Article 3"])
        self.assertEqual(len(calls), 3)

    def test_retry_keeps_good_notes_and_never_accepts_bad_ones(self):
        bad = dict(self.row, question="No question mark")
        model, calls = self.asked([self.row]*4+[bad], [bad], [bad], [bad])
        with model:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    brief.compose(self.articles)
        self.assertEqual(calls[1:], [["Article 4"]]*3)

    def test_failed_review_redoes_that_article(self):
        wrong = [{}, {"notes": "invalid"}, {}, {}, {}]
        model, calls = self.asked([self.row]*5, wrong, [self.row], [{}]*5)
        with model:
            with self.assertRaises(ValueError):
                brief.compose(self.articles)
            self.assertEqual(len(brief.compose(self.articles)), 5)
        self.assertEqual(calls[2], ["Article 1"])

    def test_unusable_reply_is_asked_again(self):
        model, calls = self.asked(None, [self.row]*5, [{}]*5)
        with model:
            self.assertEqual(len(brief.compose(self.articles)), 5)

    def test_schema_cache_isolation(self):
        registry = self.player.registry
        first = registry.get_tool_declarations()
        name = first[0]["name"]
        first[0]["name"] = "changed"
        self.assertEqual(registry.get_tool_declarations()[0]["name"], name)

    def test_readback_and_damage(self):
        data = brief.compose(self.articles)
        for kind in hyperdrive.KINDS:
            blob = brief_files.render(kind, "AI", data)
            path = self.root/("test."+kind)
            path.write_bytes(blob)
            brief_files.verify(path, blob, "AI", data)
            path.write_bytes(blob[:-3])
            with self.assertRaises(ValueError):
                brief_files.verify(path, blob, "AI", data)

    def test_concurrent_missions(self):
        import threading
        import time
        from core import outcome
        ready = threading.Barrier(2)
        in_front = threading.Lock()
        tids = [self.queue()["id"] for _ in range(2)]
        def discover(index):
            if index == brief.DESKS[0]:
                ready.wait(5)
            return [a.url for a in self.articles]

        def read(url):
            return next(a for a in self.articles if a.url == url)

        def launch(name, args):
            mission, check = hyperdrive.OPEN.get()
            check()
            self.assertTrue(in_front.acquire(blocking=False))
            try:
                time.sleep(.04)
                mission.opened = True
                return outcome.done(name, verified=True)
            finally:
                in_front.release()

        with (patch.object(self.player, "run_tool", side_effect=launch),
              patch.object(brief, "discover", side_effect=discover),
              patch.object(brief, "search", return_value=[]),
              patch.object(brief, "read", side_effect=read)):
            self.engine._dispatch()
            for tid in tids:
                self.engine._workers[tid].join(8)
        results = [self.engine.get(tid) for tid in tids]
        self.assertEqual(ready.broken, False)
        self.assertTrue(all(t["status"] == "done" for t in results), [t["error"] for t in results])
        self.assertNotEqual(results[0]["report"], results[1]["report"])

    def test_unverified_window(self):
        tid = self.queue()["id"]
        mission = self.engine._operators[tid]
        mission.articles = self.articles
        with patch.object(self.player, "run_tool", return_value="status=done action=open_app"):
            self.engine._dispatch()
            self.engine._workers[tid].join(10)
        t = self.engine.get(tid)
        self.assertEqual(t["status"], "failed")
        self.assertIn("opening unconfirmed", t["error"])
        self.assertEqual(len(t["exports"]), 2)
        self.assertIsNone(hyperdrive.OPEN.get())
