"""Automated tests for verified desktop automation added in the Mark LVIII upgrade:
execution IDs and duplicate suppression (core/execution.py), polite close and
restart (actions/window_control.py) and the permission policy for them.

The Windows calls themselves (WM_CLOSE, process checks, window placement) are
replaced by fakes here; tools/test_window_control.py exercises them on a real
Windows desktop. Run: python -X utf8 -m unittest tools.test_automation
"""
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core import execution, outcome, permissions


class ExecutionLedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        execution.reset()
        execution.set_log_path(Path(self.dir.name) / "executions.jsonl")
        self.addCleanup(execution.set_log_path, None)

    def test_duplicate_while_running_and_after_success(self):
        a = execution.begin("open_app", {"app_name": "Chrome"})
        self.assertIsInstance(a, execution.Ticket)
        dup = execution.begin("open_app", {"app_name": "chrome"})          # same request, other case
        self.assertIsInstance(dup, execution.Duplicate)
        self.assertIn("status=started", execution.duplicate_result(dup))
        execution.finish(a, outcome.done("open_app", app="Chrome", verified=True))
        again = execution.begin("open_app", {"app_name": "Chrome"})
        self.assertIsInstance(again, execution.Duplicate)
        self.assertIn("duplicate call suppressed", execution.duplicate_result(again))
        other = execution.begin("open_app", {"app_name": "Spotify"})
        self.assertIsInstance(other, execution.Ticket)

    def test_failures_and_questions_can_be_retried(self):
        for result in (outcome.failed("open_app", "not found"),
                       outcome.ask("close_app", "which one?"),
                       "[CONFIRMATION_PENDING] approve on screen"):
            t = execution.begin("file_controller", {"action": "move", "path": "a"})
            self.assertIsInstance(t, execution.Ticket)
            execution.finish(t, result)
        self.assertIsInstance(execution.begin("file_controller", {"action": "move", "path": "a"}),
                              execution.Ticket)

    def test_read_only_calls_are_not_deduplicated(self):
        t = execution.begin("recall_memory", {"query": "x"})
        execution.finish(t, outcome.done("recall_memory", verified=True))
        self.assertIsInstance(execution.begin("recall_memory", {"query": "x"}), execution.Ticket)
        t = execution.begin("window_control", {"action": "list"})
        self.assertIsInstance(execution.begin("window_control", {"action": "list"}), execution.Ticket)

    def test_log_has_ids_status_and_no_argument_values(self):
        t = execution.begin("file_controller", {"action": "write", "content": "my secret diary"})
        row = execution.finish(t, outcome.done("file_controller", verified=True))
        line = json.loads((Path(self.dir.name) / "executions.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(line["id"], t.id)
        self.assertTrue(line["verified"])
        self.assertEqual(line["status"], "done")
        self.assertNotIn("secret", json.dumps(line))
        self.assertEqual(row["args"]["content"], len("my secret diary"))

    def test_concurrent_identical_calls_run_once(self):
        tickets, lock = [], threading.Lock()

        def go():
            r = execution.begin("open_app", {"app_name": "Notepad"})
            with lock:
                tickets.append(r)
        threads = [threading.Thread(target=go) for _ in range(8)]
        [th.start() for th in threads]
        [th.join() for th in threads]
        self.assertEqual(sum(isinstance(t, execution.Ticket) for t in tickets), 1)


class CloseRestartTests(unittest.TestCase):
    def test_close_requires_a_name_and_uses_polite_close(self):
        from actions import window_control as wc
        self.assertTrue(wc.window_control({"action": "close"}).startswith("status=failed"))
        with patch("actions.computer_control._close_app",
                   return_value=outcome.done("close_app", closed="Spotify", verified=True)) as close:
            out = wc.window_control({"action": "close", "app": "Spotify"})
        close.assert_called_once_with("Spotify")
        self.assertTrue(outcome.verified(out))

    def test_restart_only_after_a_verified_close(self):
        from actions import window_control as wc
        with patch("actions.computer_control._close_app",
                   return_value=outcome.unverified("close_app", "1 of 2 processes closed")), \
                patch("actions.open_app.open_app") as opener:
            out = wc.window_control({"action": "restart", "app": "Word"})
        opener.assert_not_called()
        self.assertTrue(out.startswith("status=unverified"))
        with patch("actions.computer_control._close_app",
                   return_value=outcome.done("close_app", closed="Word", verified=True)), \
                patch("actions.open_app.open_app",
                      return_value=outcome.done("open_app", app="Word", verified=True)), \
                patch("actions.window_control.time.sleep"):
            out = wc.window_control({"action": "restart", "app": "Word"})
        self.assertTrue(outcome.verified(out))

    def test_close_never_targets_nexus(self):
        from actions import computer_control as cc
        from core import appidentity

        class M:
            is_self = True
            label = "NEXUS"
            pid = 1
            score = 1.0
        with patch.object(appidentity, "_PSUTIL", True), \
                patch.object(appidentity, "running", side_effect=lambda name, include_self=False:
                             [M()] if include_self else []), \
                patch.object(appidentity, "request_close") as req:
            out = cc._close_app("nexus")
        req.assert_not_called()
        self.assertTrue(out.startswith("status=failed"))
        self.assertIn("will not close itself", out)


class PermissionPolicyTests(unittest.TestCase):
    def test_routine_close_needs_no_dialog_but_bulk_and_destructive_do(self):
        self.assertEqual(permissions.reason("computer_control", {"action": "close_app"}), "")
        self.assertEqual(permissions.reason("window_control", {"action": "close", "app": "x"}), "")
        self.assertNotEqual(permissions.reason("file_controller", {"action": "delete"}), "")
        self.assertNotEqual(permissions.reason("computer_control", {"action": "type"}), "")
        self.assertNotEqual(permissions.reason("open_app", {"app_name": "C:\\evil.exe"}), "")


class DispatchIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """main.JarvisLive._execute_tool with the real ledger: a live model repeating
    the same call within seconds acts once; the repeat gets the first result."""

    def setUp(self):
        import sys
        from unittest.mock import Mock
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from main import JarvisLive
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        execution.reset()
        execution.set_log_path(Path(self.dir.name) / "x.jsonl")
        self.addCleanup(execution.set_log_path, None)
        decl = {"name": "open_app", "description": "open",
                "parameters": {"type": "OBJECT", "properties": {"app_name": {"type": "STRING"}},
                               "required": ["app_name"]}}
        self.live = object.__new__(JarvisLive)
        self.live.ui = Mock(muted=False)
        self.live._tool_catalog = lambda: [decl]
        self.live._action_registry = Mock()
        self.live._plugin_registry = Mock()
        self.live._action_registry.has.side_effect = lambda n: n == "open_app"
        self.live._action_registry.scheduling.return_value = None
        self.live._plugin_registry.scheduling.return_value = None
        self.live._action_registry.run.return_value = outcome.done("open_app", app="Chrome", verified=True)
        self.live._vstate = Mock()

    async def test_repeat_call_runs_once(self):
        from providers.base import FunctionCall
        first = await self.live._execute_tool(FunctionCall("a", "open_app", {"app_name": "Chrome"}))
        second = await self.live._execute_tool(FunctionCall("b", "open_app", {"app_name": "Chrome"}))
        self.assertEqual(self.live._action_registry.run.call_count, 1)
        self.assertTrue(first.response["execution_id"].startswith("x-"))
        self.assertIn("duplicate call suppressed", second.response["result"])
        self.assertEqual(second.id, "b")
        with patch("core.features.enabled", return_value=False):
            await self.live._execute_tool(FunctionCall("c", "open_app", {"app_name": "Chrome"}))
        self.assertEqual(self.live._action_registry.run.call_count, 2)    # flag off: old behaviour


if __name__ == "__main__":
    unittest.main()
