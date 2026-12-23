"""Isolated scheduler, planner, profile and read-only account regressions."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from actions.productivity import productivity
from core import organizer_accounts as accounts, productivity as planner
from core.routines import desktop
from core.routines.engine import RoutineEngine
from core.tasks import TaskEngine, desktop as agents
from memory import memory_manager


class ProductivityTests(unittest.TestCase):
    def setUp(self):
        # These tests cover the CONFIRM banner itself, which is off by default
        # (features.action_confirmations); switch it on for them.
        _gate = patch("core.confirm._confirmations_on", return_value=True)
        _gate.start()
        self.addCleanup(_gate.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.now = datetime(2026, 12, 14, 8).timestamp()
        self.player = Mock()
        self.host = desktop.CallbackHost(lambda: False, lambda: 0, None, None, None, Mock(), self.player)
        self.host.monitor = Mock()
        self.host.monitor.check.return_value = None
        self.engine = self.open()
        self.enterContext(patch.object(desktop, "_engine", self.engine))
        self.enterContext(patch.object(memory_manager, "MEMORY_PATH", self.path / "memory.json"))
        self.agent = TaskEngine(self.path / "jobs", self.path / "reports", [agents.agents_dir()], autostart=False)
        self.enterContext(patch.object(agents, "_engine", self.agent))

    def open(self):
        return RoutineEngine(self.path / "routines.json", self.host, clock=lambda: self.now, autostart=False)

    def test_examples(self):
        for command in ("Nexus, remind me about my assignment tomorrow.",
                        "Nexus, give me a briefing every morning.",
                        "Nexus, track my programming project.",
                        "Nexus, remind me to take a break after two hours."):
            planner.command(self.engine, command)
        reminder, brief, project, rest = self.engine.list()
        self.assertEqual(reminder["next_ts"], self.now + 25 * 3600)
        self.assertEqual(brief["next_ts"], self.now + 3600)
        self.assertEqual(project["options"]["category"], "project")
        self.assertEqual(rest["next_ts"], self.now + 7200)
        today = planner.command(self.engine, "Nexus, summarize everything I need to complete today.")
        self.assertIn("take a break", today)
        self.assertNotIn("my assignment", today)

    def test_restart_catchup_once(self):
        planner.create(self.engine, "alarm", "Wake up", "in 10 minutes")
        self.now += 800
        with patch.object(desktop, "_engine", self.open()) as eng:
            eng.tick()
            self.assertEqual(planner.state(eng.list()[0]), "delivered")
        self.open().tick()
        self.player.notify_local.assert_called_once_with("Alarm", "Wake up", True)

    def test_pause_edit_cancel_delete(self):
        rid = planner.create(self.engine, "assignment", "Draft", "in 10 minutes")["id"]
        planner.change(self.engine, rid, "pause")
        self.now += 60
        self.open().tick()
        self.player.notify_local.assert_not_called()
        planner.change(self.engine, rid, "resume")
        planner.change(self.engine, rid, "edit", title="Essay", when="in 2 hours", progress=40)
        self.assertEqual(self.open().get(rid)["options"]["progress"], 40)
        planner.change(self.engine, rid, "cancel")
        self.now += 9000
        self.engine.tick()
        self.player.notify_local.assert_not_called()
        planner.change(self.engine, rid, "delete")
        self.assertFalse(self.open().list())

    def test_deadline_and_reports(self):
        memory_manager.remember("name", "Alex", "identity")
        memory_manager.remember("focus", "Math", "goals")
        exam = planner.create(self.engine, "exam", "Algebra", "today at 8:10")
        self.now += 700
        self.engine.tick()
        report = planner.summary(self.engine)
        for text in ("Alex", "Math", "Overdue", "Algebra", "Review your exam"):
            self.assertIn(text, report)
        planner.change(self.engine, exam["id"], "complete")
        self.now += 86400
        self.assertIn("1 completed", planner.summary(self.engine, True))
        self.assertIn("0 completed", planner.summary(self.engine))

    def test_recurring_research_and_brief(self):
        planner.create(self.engine, "research", "Compare libraries", "every Monday at 9")
        planner.create(self.engine, "briefing", "Morning", "every morning")
        self.now += 3601
        self.engine.tick()
        self.engine.tick()
        self.assertEqual([t["agent"] for t in self.agent.store.all()], ["researcher"])
        self.assertEqual(self.player.notify_local.call_count, 2)
        self.now += 86400
        self.engine.tick()
        self.assertEqual(self.player.notify_local.call_count, 3)
        self.assertEqual(len(self.agent.store.all()), 1)

    def test_health_cooldown_and_lock(self):
        self.host.monitor.check.return_value = "[SYSTEM_ALERT] RAM is at 99%. Warn the user."
        with patch("core.inputlock.held", return_value=True):
            self.engine.tick()
        self.player.notify_local.assert_not_called()
        self.engine.tick()
        self.engine.tick()
        self.player.notify_local.assert_called_once_with("System health", "RAM is at 99%.")

    def test_voice_tool_and_rollback(self):
        result = productivity({"action": "create", "title": "Notes", "category": "note", "details": "abc"})
        self.assertIn("status=done", result)
        row = self.engine.list()[0]
        with patch("core.tasks.store.write_json", side_effect=OSError("full")):
            result = productivity({"action": "edit", "id": row["id"], "title": "Changed"})
        self.assertIn("status=failed", result)
        self.assertEqual(row, self.engine.get(row["id"]))
        with patch("core.confirm._show_cb", None):
            productivity({"action": "delete", "id": row["id"]})
        self.assertEqual(len(self.engine.list()), 1)

    def test_google_metadata_only(self):
        with patch("googleapiclient.discovery.build") as build:
            messages = build.return_value.users.return_value.messages.return_value
            messages.list.return_value.execute.return_value = {"messages": [{"id": "test"}]}
            messages.get.return_value.execute.return_value = {
                "payload": {"headers": [{"name": "Subject", "value": "Test"}]}}
            self.assertIn("Test", accounts.read("Gmail", Mock())[0])
            self.assertEqual(messages.get.call_args.kwargs["format"], "metadata")
            messages.send.assert_not_called()
            events = build.return_value.events.return_value
            events.list.return_value.execute.return_value = {"items": [{"start": {"date": "2026-12-14"}, "summary": "Exam"}]}
            self.assertIn("Exam", accounts.read("Calendar", Mock())[0])
            events.insert.assert_not_called()
        self.assertTrue(accounts.SCOPES["Calendar"].endswith(".readonly"))
        self.assertTrue(accounts.SCOPES["Gmail"].endswith(".metadata"))

    def test_restart_between_delivery_and_advance(self):
        planner.create(self.engine, "research", "Compare libraries", "in 5 minutes")
        self.now += 310
        with patch.object(self.engine, "_advance", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.engine.tick()
        self.open().tick()
        self.assertEqual(len(self.agent.store.all()), 1)
        self.assertEqual(self.player.notify_local.call_count, 1)
        self.assertFalse(self.open().list()[0]["enabled"])

    def test_recurring_completion_and_alarm(self):
        item = planner.create(self.engine, "todo", "Review", "every morning")
        planner.change(self.engine, item["id"], "complete")
        self.assertEqual(self.open().get(item["id"])["next_ts"], self.now + 25 * 3600)
        planner.command(self.engine, "Set an alarm for 7:30 am")
        self.assertEqual(self.engine.list()[-1]["next_ts"], self.now + 23.5 * 3600)
        planner.command(self.engine, "Give me a weekly report every Friday at 5 pm")
        self.assertEqual(self.engine.list()[-1]["options"]["category"], "weekly report")

    def test_invalid_date_leaves_original(self):
        row = planner.create(self.engine, "todo", "Review", "tomorrow")
        with self.assertRaises(ValueError):
            planner.change(self.engine, row["id"], "edit", when="2020-01-01 08:00")
        self.assertEqual(row, self.engine.get(row["id"]))
        self.assertEqual(row, self.open().get(row["id"]))
