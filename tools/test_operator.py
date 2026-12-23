"""Local checks. No real network, account, screen or foreground input."""
import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from core import desktop_session as session, execution, outcome, confirm, permissions, undo
from core.operator_missions import submit, control
from core.operator_plan import compile_plan, tool_call
from core import operator_recorder as recorder
from core.tasks import desktop
from core.tasks.engine import TaskEngine
from memory import config_manager as cm
from actions import operator_output
from core.action_loader import discover_actions
from core.tool_validation import validate_call


class Player:
    def __init__(self):
        self.registry = discover_actions(Path(__file__).resolve().parents[1]/"actions", logger=lambda s: None)

    def write_log(self, s):
        pass

    def show_content(self, *args):
        pass

    def run_tool(self, name, args):
        problem = validate_call(self.registry.get_tool_declarations(), name, args)
        if problem:
            raise ValueError(problem)
        return self.registry.run(name, args, {"player": self})


class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(cm, CONFIG_DIR=self.path, CONFIG_FILE=self.path/"settings.json"))
        self.enterContext(patch.object(operator_output, "folder", return_value=self.path/"out"))
        self.enterContext(patch.object(undo, "_stack", []))
        self.enterContext(patch.multiple(confirm, _pending=None, _show_cb=None, _hide_cb=None))
        self.enterContext(patch("core.gemini.as_json", return_value=None))
        self.enterContext(patch("core.screenview._foreground", return_value=("Fixture", "", 100, 22)))
        execution.reset()
        execution.set_log_path(self.path/"log.jsonl")
        self.addCleanup(execution.set_log_path, None)
        self.addCleanup(session.resume)
        self.addCleanup(recorder.end)
        self.engine = TaskEngine(self.path/"tasks", self.path/"reports", [desktop.agents_dir()], autostart=False)
        self.addCleanup(self.engine.shutdown, 2)
        self.player = Player()

    def queue(self, text, guard=None):
        return submit(text, self.player, guard, self.engine)["id"]

    def finish(self, tid):
        self.engine._dispatch()
        self.engine._workers[tid].join(12)
        self.assertFalse(self.engine._workers[tid].is_alive())
        return self.engine.get(tid)

    def test_formats_real_registry(self):
        for ext in ("txt", "md", "docx", "pdf", "pptx", "xlsx"):
            with self.subTest(ext=ext):
                result = self.player.run_tool("operator_output", {"name":"brief."+ext, "content":"Hello,world\nA,=1+1"})
                self.assertTrue(outcome.verified(result), result)
                self.assertTrue((self.path/"out"/("brief."+ext)).is_file())

    def test_collision_alternative_and_undo(self):
        root = self.path/"out"
        root.mkdir()
        old = root/"brief.txt"
        old.write_text("original")
        row = self.finish(self.queue("check cpu then create brief.txt: new"))
        self.assertEqual(row["status"], "done", row)
        self.assertEqual(row["op_state"]["repairs"], 1)
        self.assertTrue(row["op_state"]["attempts"][-1]["target"].endswith("brief (2).txt"))
        self.assertEqual(old.read_text(), "original")
        self.assertEqual((root/"brief (2).txt").read_text(), "new")
        self.assertTrue(outcome.verified(undo.undo_last()))
        self.assertFalse((root/"brief (2).txt").exists())

    def test_reject_escape_and_credentials(self):
        for name in ("../outside.txt", "a.exe", "NUL.txt", "d:secret.txt"):
            self.assertFalse(outcome.verified(operator_output.execute({"name":name, "content":"hello"})))
        with self.assertRaises(ValueError):
            self.queue("type password into field")

    def test_no_banner_when_confirmations_are_off(self):
        shown = Mock()
        with patch.object(confirm, "_confirmations_on", return_value=False), patch.object(confirm, "_show_cb", shown):
            handler = Mock(return_value=outcome.done("file_controller", verified=True))
            r = permissions.dispatch("file_controller", {"action":"delete", "name":"old"}, None, handler)
            self.assertTrue(outcome.verified(r), r)
            handler.assert_called_once()
            session.grant("files", True)
            self.addCleanup(session.grant, "files", False)
            root = self.path/"quiet"
            root.mkdir()
            (root/"test_sample.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_one(self): self.assertTrue(True)\n")
            t = self.finish(self.queue("test " + str(root)))
            self.assertEqual(t["status"], "done", t)
        shown.assert_not_called()

    def test_approved_test_and_refusal(self):
        self.enterContext(patch.object(confirm, "_confirmations_on", return_value=True))
        session.grant("files", True)
        self.addCleanup(session.grant, "files", False)
        root = self.path/"project"
        root.mkdir()
        (root/"test_sample.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_one(self): self.assertTrue(True)\n")
        tid = self.queue("test " + str(root))
        with patch.object(confirm, "_show_cb", lambda *_: confirm.resolve(False)):
            self.assertEqual(self.finish(tid)["status"], "failed")
        tid = self.queue("test " + str(root))
        with patch.object(confirm, "_show_cb", lambda *_: confirm.resolve(True)):
            t = self.finish(tid)
            self.assertEqual(t["status"], "done", t)
            self.assertIn("tests=1", t["result"])

    def test_safe_retry(self):
        self.player.run_tool = Mock(side_effect=[outcome.failed("open_app", "slow launch"),
                                                outcome.done("window_control", verified=True, now="focused")])
        row = self.finish(self.queue("open Notepad"))
        self.assertEqual(row["status"], "done", row)
        self.assertEqual([x["tool"] for x in row["op_state"]["attempts"]], ["open_app","window_control"])

    def test_unverified_no_repeat(self):
        self.player.run_tool = Mock(return_value=outcome.unverified("desktop_context", "not observed"))
        t = self.finish(self.queue("click Apply expecting Saved then metrics"))
        self.assertEqual(t["status"], "failed")
        self.player.run_tool.assert_called_once()

    def test_parallel_and_cancel(self):
        gate = threading.Barrier(2)
        def probe(*a):
            gate.wait(timeout=3)
            return outcome.done("operator_probe", verified=True)
        self.player.run_tool = probe
        a, b = self.queue("metrics"), self.queue("check cpu")
        self.engine._dispatch()
        for t in (a,b):
            self.engine._workers[t].join(5)
            self.assertEqual(self.engine.get(t)["status"], "done")
        c = self.queue("open Calculator")
        control("cancel", c, engine=self.engine)
        self.assertEqual(self.engine.get(c)["status"], "cancelled")

    def test_pause_redirect_resume(self):
        tid = self.queue("open Notepad")
        self.assertTrue(self.engine.pause(tid))
        self.assertTrue(self.engine.steer(tid, "metrics"))
        self.assertTrue(self.engine.resume(tid))
        self.assertEqual(self.finish(tid)["op_state"]["attempts"][0]["action"], "metrics")

    def test_emergency_stop(self):
        tid = self.queue("metrics")
        control("stop", engine=self.engine)
        self.assertEqual(self.engine.get(tid)["status"], "cancelled")
        self.assertTrue(session.stopped())

    def test_window_focus_guard(self):
        from actions import desktop_context
        with patch.object(session, "capture"), patch("core.appidentity.running", return_value=[]), \
                patch.object(session._current, "operator", Mock(expected_app="Notepad"), create=True), \
                patch.object(desktop_context, "_act") as act:
            result = desktop_context._execute({"action":"invoke"}, None)
            self.assertEqual(outcome.fields(result)["focus_lost"], "true")
            act.assert_not_called()

    def test_stop_invalidates_old_queue(self):
        tid = self.queue("metrics")
        session.stop()
        session.resume()
        self.assertEqual(self.finish(tid)["status"], "failed")

    def test_document_data_is_not_a_command(self):
        plan = compile_plan("metrics then create out.txt: hello; open Calculator then read screen")
        self.assertEqual([s["op"] for s in plan], ["metrics", "document"])
        self.assertEqual(plan[-1]["value"], "hello; open Calculator then read screen")

    def test_release_privacy(self):
        from tools.make_release_zip import include
        for path in ("nexus-ai-before-reset/main.py", "config/api_keys.json", "memory/history.db",
                     "config/remote/session.pem", "config/voicelock/test.vlp", "tools/.env",
                     "NEXUS_FINAL.zip", "memory/tasks/sample.py", "tools/.jarvis_backup/code.py"):
            self.assertFalse(include(path))
        self.assertTrue(include("NEXUS_RUN.bat"))

    def test_phone_cannot_read_local_mission(self):
        from remote.agents import _row
        row = _row({"operator":True,"title":"private","result":"private","task":"private"}, True)
        self.assertNotIn("private", str(row))

    def test_timeout(self):
        tid = self.queue("metrics")
        self.engine._operators[tid].deadline = time.monotonic()-1
        self.assertEqual(self.finish(tid)["status"], "failed")

    def test_no_replay_on_restart(self):
        tid = self.queue("open Notepad")
        other = TaskEngine(self.path/"tasks", self.path/"reports", [desktop.agents_dir()], autostart=False)
        self.assertEqual(other.get(tid)["status"], "failed")

    def test_remote_guard_and_no_model(self):
        self.assertEqual(self.finish(self.queue("metrics", lambda op:False))["status"], "failed")
        for text in ("open cmd", "read screen", "test C:\\Windows", "create a.txt: hi"):
            with self.assertRaises(ValueError):
                compile_plan(text, remote=True)

    def test_recording_excludes_sensitive_steps(self):
        recorder.begin()
        recorder.observe("desktop_context", {"action":"set_value", "value":"secret"})
        recorder.observe("window_control", {"action":"focus", "app":"private project"})
        self.player.run_tool("operator_probe", {})
        text = recorder.end()
        self.assertEqual(text, "metrics")
        recorder.save("Health", text)
        self.assertEqual(recorder.lookup("Health"), "metrics")

    def test_readback_used_in_document(self):
        t = self.finish(self.queue("metrics then create sample.txt: {{result}}"))
        self.assertEqual(t["status"], "done", t)
        self.assertIn("CPU", (self.path/"out"/"sample.txt").read_text())

    def test_checkpoint_refuses_conflict_and_retains_created_files(self):
        from actions.dev_agent import _restore_checkpoint
        import hashlib
        backup = self.path/".jarvis_backup"/"checkpoint"
        backup.mkdir(parents=True)
        (backup/"a.py").write_bytes(b"original")
        expected = {"a.py":hashlib.sha256(b"new").digest(), "b.py":hashlib.sha256(b"added").digest()}
        def restore():
            return _restore_checkpoint(self.path, backup, ["a.py"], ["b.py"], expected, {"a.py":"original"})
        (self.path/"a.py").write_bytes(b"manual change")
        (self.path/"b.py").write_bytes(b"added")
        self.assertFalse(outcome.verified(restore()))
        self.assertEqual((self.path/"a.py").read_bytes(), b"manual change")
        (self.path/"a.py").write_bytes(b"new")
        self.assertTrue(outcome.verified(restore()))
        self.assertEqual((self.path/"a.py").read_bytes(), b"original")
        self.assertEqual((backup.parent/"checkpoint-after"/"b.py").read_bytes(), b"added")

    def test_download_via_single_reader(self):
        from actions import operator_download
        from core.tasks import web
        r = Mock(status_code=200, is_redirect=False, headers={"Content-Type":"text/plain"})
        r.iter_content.return_value = [b"example"]
        with patch.object(operator_download, "folder", return_value=self.path), \
                patch.object(web, "check_url", side_effect=lambda url:url), \
                patch.object(web, "_robots_allowed", return_value=True), \
                patch.object(web, "_check_peer") as peer, patch("requests.get", return_value=r):
            row = self.finish(self.queue("download https://example.org/page.txt"))
            self.assertEqual(row["status"], "done", row)
            peer.assert_called_once()
            self.assertEqual(next(self.path.glob("download-*.txt")).read_bytes(), b"example")
            r.iter_content.return_value = [b"malformed" * 50]
            with patch.object(web, "_MAX_BYTES", 3), self.assertRaises(web.FetchError):
                web.fetch_document("https://example.org/page.txt", download=True)

    def test_visual_fallback_stale_target(self):
        from actions.desktop_context import _visual_invoke
        from core import screenview
        import sys
        session.grant("screen", True)
        self.addCleanup(session.grant, "screen", False)
        view = screenview.View(pid=100, source="ocr", elements=[
            screenview.Element(1, "text", "Apply", "", 1, 2, 40, 20)])
        with patch.dict(sys.modules, {"win32gui":Mock()}), patch("core.screenview.look", return_value=view), \
                patch("core.screenact.click") as click:
            result = _visual_invoke("Apply", "Saved", ("Fixture", "", 100, 22), self.player)
            self.assertFalse(outcome.verified(result))
            click.assert_not_called()

    def test_parallel_research(self):
        from core.tasks import web
        url = "https://example.org/paper"
        quote = "A document supports local processing of files."
        gate = threading.Barrier(2)
        def ask(system, turns, declarations):
            if "[PHASE: PLAN]" in system:
                gate.wait(5)
                return {"text":'{"subquestions":[{"q":"Which features?"},{"q":"Limits?"}]}'}
            if "[PHASE: INVESTIGATE]" in system and len(turns) == 1:
                return {"calls":[{"id":"1", "name":"record_finding",
                                  "args":{"source_url":url, "claim":quote, "quote":quote}}]}
            if "[PHASE: WRITE]" in system:
                return {"text":quote+" [1]"}
            return {"text":"{}"}
        self.engine._ask = ask
        with patch.object(web, "fetch_document", return_value={"url":url, "text":quote, "title":"Example"}):
            tids = [self.queue("research " + t) for t in ("text", "tables")]
            self.engine._dispatch()
            for tid in tids:
                self.engine._workers[tid].join(12)
                row = self.engine.get(tid)
                self.assertEqual(row["status"], "done", row["error"])
                self.assertIn("2 of 2 quotes verified", row["result"])

    def test_provider_validation(self):
        with patch("core.gemini.as_json", return_value={"steps":[{"op":"open", "target":"Paint"}]}):
            self.assertEqual(tool_call(compile_plan("please bring up Paint")[0])[0], "open_app")
            with self.assertRaises(ValueError):
                compile_plan("summarize an article")
        with self.assertRaises(ValueError):
            compile_plan("unknown request")
