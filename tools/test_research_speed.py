"""How long research takes, and what it does when no model answers.

Searches, pages and the model are fixtures with fixed delays, so the numbers
compare one arrangement of the work with another. They are not internet speeds.

    python -m tools.test_research_speed
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.tasks import brain, desktop                                   # noqa: E402
from core.tasks.engine import TaskEngine, quota_wait                    # noqa: E402

QUOTE = "Example supports offline processing of documents."
SEARCH_S = PAGE_S = .15


class ResearchSpeed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root, self.now, self.events = Path(folder.name), [1000.0], []
        self.engine = TaskEngine(root / "tasks", root / "reports", [desktop.agents_dir()], autostart=False,
                                 context_fn=lambda: {"assistant_name": "NEXUS"},
                                 notify=lambda e, t, x: self.events.append((e, x)))
        real = time.time
        self.engine._clock = lambda: real() + self.now[0]
        self.busy = self.peak = 0
        self.fetched = []

        def search(query, news=False, max_results=8, **_):
            self._slow(SEARCH_S)
            slug = "".join(c for c in query if c.isalnum())
            return [{"title": query, "url": f"https://site{i}{slug}.example/{i}", "snippet": "s"} for i in range(3)]

        def fetch(url):
            self._slow(PAGE_S)
            self.fetched.append(url)
            return {"url": url, "text": QUOTE, "title": "Example"}
        self.enterContext(patch("core.research.providers.search", side_effect=search))
        self.enterContext(patch("core.tasks.web.fetch_document", side_effect=fetch))

    def _slow(self, seconds):
        self.busy += 1
        self.peak = max(self.peak, self.busy)
        time.sleep(seconds)
        self.busy -= 1

    def ask(self, system, turns, decls):
        if "[PHASE: PLAN]" in system:
            return {"text": json.dumps({"subquestions": [
                {"q": f"Question {n}?", "queries": [f"query {n}"]} for n in range(3)]})}
        if "[PHASE: INVESTIGATE]" in system:
            first = turns[0]["text"]
            self.assertIn("[ALREADY SEARCHED AND READ FOR YOU]", first)
            urls = [ln.split()[1].rstrip("]") for ln in first.splitlines() if ln.startswith("[fetch_page ")]
            if len(turns) == 1:
                return {"calls": [{"id": str(i), "name": "record_finding", "args": {
                    "source_url": u, "claim": QUOTE, "quote": QUOTE}} for i, u in enumerate(urls)]}
            return {"calls": [{"id": "d", "name": "subquestion_done", "args": {"summary": "ok"}}]}
        if "[PHASE: WRITE]" in system:
            return {"text": QUOTE + " [1]"}
        return {"text": '{"gaps": []}'}

    def run_once(self, tid):
        self.engine._dispatch()
        self.engine._workers[tid].join(20)
        return self.engine.get(tid)

    def test_sources_are_read_in_parallel(self):
        self.engine._ask = self.ask
        tid = self.engine.start("Research a library", agent="researcher")["id"]
        began = time.monotonic()
        task = self.run_once(tid)
        took = time.monotonic() - began
        self.assertEqual(task["status"], "done", task["error"])
        self.assertEqual(len(self.fetched), 6)
        self.assertIn("6 of 6 quotes verified", task["result"])
        serial = 3 * SEARCH_S + 6 * PAGE_S
        print(f"\n3 searches and 6 pages: {took:.2f} s, one after another {serial:.2f} s")
        self.assertGreaterEqual(self.peak, 3)
        self.assertLess(took, serial * .75)
        self.assertTrue(any(e == "progress" and "Read 6 page(s)" in x for e, x in self.events))

    def test_default_budget_and_waits(self):
        self.assertEqual(self.engine.start("x", agent="researcher")["budget"]["minutes"], 5)
        self.assertEqual([quota_wait(n) for n in range(1, 6)], [20, 45, 90, 300, 300])

    def test_no_model_ends_with_a_clear_reason(self):
        def none(*_):
            raise brain.NoModel("503", transient=True)
        self.engine._ask = none
        tid = self.engine.start("Research a library", agent="researcher")["id"]
        states = []
        for _ in range(8):
            task = self.run_once(tid)
            states.append(task["status"])
            if task["status"] != "waiting_quota":
                break
            self.now[0] += 400                   # the wait passes
        self.assertEqual(states, ["waiting_quota"] * 5 + ["failed"])
        self.assertIn("No AI model answered", task["error"])

    def test_an_answer_resets_the_waits(self):
        tries = []

        def flaky(*a):
            tries.append(1)
            if len(tries) == 1:
                raise brain.NoModel("503", transient=True)
            return self.ask(*a)
        self.engine._ask = flaky
        tid = self.engine.start("Research a library", agent="researcher")["id"]
        self.assertEqual(self.run_once(tid)["status"], "waiting_quota")
        self.now[0] += 400
        task = self.run_once(tid)
        self.assertEqual((task["status"], task["model_misses"]), ("done", 0))

    def test_one_hanging_model_cannot_spend_the_time_of_the_rest(self):
        seen = []
        brain.bounded_ask(time.monotonic() + 90, lambda: seen.append(brain._timeout()), per_model=25)
        brain.bounded_ask(time.monotonic() + 90, lambda: seen.append(brain._timeout()))
        self.assertEqual(seen, [25, 45])

    def test_progress_reaches_the_activity_log(self):
        with patch.object(desktop, "_player") as player:
            desktop._notify("progress", {"agent": "researcher", "title": "x"}, "Read 6 page(s)")
            player.write_log.assert_called_once_with("SYS: Research: Read 6 page(s)")


if __name__ == "__main__":
    unittest.main(verbosity=1)
