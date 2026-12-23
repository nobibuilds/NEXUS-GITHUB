"""Offline integration tests for the desktop task engine and memory."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from core.tasks import TaskEngine, desktop
from core.tasks.tools import TaskTools
from memory import history, memory_manager as facts


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(facts, 'MEMORY_PATH', self.root / "long_term.json"))
        self.engine = self.make_engine()

    def make_engine(self):
        return TaskEngine(self.root / "tasks", self.root / "reports", [desktop.agents_dir()],
                          autostart=False, context_fn=lambda: {"assistant_name": "NEXUS"},
                          ask_fn=lambda *_: {"text": "Draft ready"})

    def run_job(self, tid):
        self.engine._dispatch()
        worker = self.engine._workers[tid]
        worker.join(5)
        self.assertFalse(worker.is_alive())
        return self.engine.get(tid)

    def test_value_key_preserves_other_notes(self):
        facts.remember("earlier", "keep")
        facts.remember("value", "first")
        facts.remember("value", "second")
        notes = facts.load_memory()["notes"]
        self.assertEqual(notes["earlier"]["value"], "keep")
        self.assertEqual(notes["value"]["value"], "second")

    def test_persistence(self):
        history.append("user", "private")
        self.assertEqual(history.search(), [])
        history.enable(True)
        saved = history.append("user", "Python alternatives")
        self.assertEqual(history.summary_turns([saved]), ["user: Python alternatives"])
        history.enable(False)
        history.append("assistant", "excluded")
        self.assertEqual(history.summary_turns([saved]), [])
        facts.remember("library", "example", "knowledge")
        facts.remember("library", "updated", "knowledge")
        self.assertIn("updated", facts.search_memory("library"))
        export = self.root / "export.json"
        history.export(export, [])
        self.assertIn("Python alternatives", export.read_text())
        self.assertEqual(len(history.search()), 1)
        history.delete(history.search("PYTHON")[0]["id"])
        facts.forget("library", "knowledge")
        self.assertEqual(history.search(), [])
        self.assertEqual(facts.all_entries_for_ui(), [])

    def test_routing_pause_restart(self):
        self.assertEqual(len(self.engine.agents()), 8)
        task = self.engine.start("Review Python code")
        self.assertEqual(task["agent"], "coding")
        tid = task["id"]
        self.assertTrue(self.engine.pause(tid))
        self.engine = self.make_engine()
        self.engine._dispatch()
        self.assertFalse(self.engine._workers)
        self.assertTrue(self.engine.resume(tid))
        result = self.run_job(tid)
        self.assertEqual(result["status"], "done", result["error"])
        self.assertIn("Draft ready", Path(result["report"]).read_text(encoding="utf-8"))

    def test_cancel_pending_reply(self):
        entered, release = threading.Event(), threading.Event()

        def ask(*args):
            entered.set()
            release.wait(3)
            return {"text": "Late response"}

        self.engine._ask = ask
        tid = self.engine.start("Draft")["id"]
        self.engine._dispatch()
        self.assertTrue(entered.wait(2))
        self.assertTrue(self.engine.cancel(tid))
        release.set()
        self.engine._workers[tid].join(3)
        self.assertEqual(self.engine.get(tid)["status"], "cancelled")
        self.assertFalse(self.engine.get(tid)["report"])

    def test_permissions(self):
        tools = TaskTools(self.root, ["read_input", "file_processor", "recall_memory",
                                     "fetch_page", "write_file", "send_message"])
        for name, args in [
            ("send_message", {}), ("recall_memory", {}), ("read_input", {"path": "../secret"}),
            ("file_processor", {"action": "fix", "file_path": "inputs/x.py"}),
            ("write_file", {"path": "../../escape", "content": "x"}),
        ]:
            self.assertIn("status=failed", tools.execute(name, args))

    def test_denied_action_cannot_be_reported_as_success(self):
        self.engine._ask = lambda *_: {"calls": [{"id": "1", "name": "send_message", "args": {}}]}
        task = self.run_job(self.engine.start("Draft")["id"])
        self.assertEqual(task["status"], "failed")
        self.assertFalse(task["report"])

    def test_timeout_discards_response(self):
        def ask(*args):
            self.engine._timeout(tid, self.engine._flags[tid])
            return {"text": "late"}
        self.engine._ask = ask
        tid = self.engine.start("Draft")["id"]
        task = self.run_job(tid)
        self.assertEqual(task["status"], "failed")
        self.assertIn("timed out", task["error"])
        self.assertFalse(task["report"])

    def test_failed_publication(self):
        tid = self.engine.start("Draft")["id"]
        with patch.object(self.engine, "_write_report", side_effect=OSError("disk full")):
            self.assertEqual(self.run_job(tid)["status"], "failed")

    def test_slow_investigation_preserves_time_to_write(self):
        from core.tasks.research import ResearchRunner
        from core.tasks.brain import _timeout
        url = "https://example.org/docs"
        quote = "Example supports offline processing of documents."
        blocked = threading.Event()
        release = threading.Event()
        def ask(system, turns, declarations):
            if "[PHASE: PLAN]" in system:
                return {"text": '{"subquestions":[{"q":"Which features?"}]}'}
            if "[PHASE: INVESTIGATE]" in system:
                if len(turns) == 1:
                    return {"calls": [{"id": "1", "name": "record_finding",
                                       "args": {"source_url": url, "claim": quote, "quote": quote}}]}
                blocked.set()
                release.wait(4)
                return {"text": "late answer"}
            if "[PHASE: WRITE]" in system:
                self.assertLessEqual(_timeout(), 45)
                return {"text": quote + " [1]"}
            return {"text": "{}"}
        self.engine._ask = ask
        tid = self.engine.start("Research a Python library and compare alternatives")["id"]
        try:
            with patch.object(ResearchRunner, "_reserve", lambda r: r._budget_s() - 1),                  patch("core.tasks.web.fetch_document", return_value={"url":url,"text":quote,"title":"Example"}):
                task = self.run_job(tid)
        finally:
            release.set()
        self.assertTrue(blocked.is_set())
        self.assertEqual(task["status"], "done", task["error"])
        self.assertIn(quote, task["result"])
        self.assertNotIn("late answer", task["result"])

    def test_model_failure_and_recovery(self):
        from core.tasks import brain
        from core import gemini
        with patch.object(gemini, "api_key", return_value=""),              patch.object(gemini, "_provider_rungs", return_value=[]):
            with self.assertRaises(brain.NoModel) as err:
                brain.ask("plan", [], None)
            self.assertFalse(err.exception.transient)
        models = [gemini.PROVIDER_PREFIX + name for name in ("first", "second")]
        with patch.object(gemini, "api_key", return_value=""),              patch.object(gemini, "_provider_rungs", return_value=models),              patch.object(brain, "_ask_provider", side_effect=[
                 TimeoutError("connection timed out"), {"text":"recovered"},
                 ConnectionError("connection private-detail"), TimeoutError("timeout")]):
            self.assertEqual(brain.ask("plan", [], None)["text"], "recovered")
            with self.assertRaises(brain.NoModel) as err:
                brain.ask("plan", [], None)
            self.assertTrue(err.exception.transient)
            self.assertNotIn("private-detail", str(err.exception))

    def test_research_delegation(self):
        url = "https://example.org/docs"
        quote = "Example supports offline processing of documents."
        def ask(system, turns, declarations):
            if "[PHASE: PLAN]" in system:
                return {"text": '{"subquestions":[{"q":"Which features?"},{"q":"Alternatives?"}]}'}
            if "[PHASE: INVESTIGATE]" in system and len(turns) == 1:
                return {"calls": [{"id": "1", "name": "record_finding",
                                   "args": {"source_url": url, "claim": quote, "quote": quote}}]}
            if "[PHASE: WRITE]" in system:
                self.assertIn(quote, turns[0]["text"])
                return {"text": quote + " [1]"}
            return {"text": "{}"}

        self.engine._ask = ask
        tid = self.engine.start("Research a Python library and compare alternatives")["id"]
        with patch("core.tasks.web.fetch_document", return_value={"url": url, "text": quote, "title": "Example"}):
            task = self.run_job(tid)
        self.assertEqual(task["status"], "done", task["error"])
        self.assertIn("2 of 2 quotes verified", task["result"])
        self.assertIn("WRITE · Productivity Agent", [e["text"] for e in task["events"]])

    def test_pages(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.agent_workspace import AgentsPage, MemoryPage
        app = QApplication.instance() or QApplication([])
        with patch.object(desktop, "_engine", self.engine):
            page = AgentsPage(None)
            page.request.setText("Review code")
            page.submit()
            page.pause.click()
            self.assertEqual(page.selected()["status"], "paused")
            page.cancel.click()
            self.assertEqual(page.selected()["status"], "cancelled")
            memory = MemoryPage(None)
            memory.key.setText("topic")
            memory.detail.setPlainText("sample")
            memory.save.click()
            self.assertEqual(memory.rows.count(), 1)
            memory.close()
            page.close()
            app.processEvents()
