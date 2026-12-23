"""Scoped permissions through the production worker, registry and provider boundary."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import command_scope as scope, confirm, desktop_session as session, permissions, outcome
from core.operator_plan import compile_plan, tool_call
from tools import test_operator

GOAL = "Open Notepad, type Hello and save the document."
TARGET = ("notepad.exe", "Untitled", 21, 52)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.case = test_operator.OperatorTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.cmd = scope.issue(GOAL, "desktop")
        self.banner = self.enterContext(patch.object(confirm, "request", return_value="[CONFIRMATION_PENDING]"))
        self.enterContext(patch("core.screenview.is_own_pid", return_value=False))

    def test_literal_plan(self):
        self.assertEqual(tool_call(compile_plan(GOAL)[0]), ("notepad_document", {"objective":GOAL}))
        self.assertEqual(scope.note_request(GOAL), ("Hello",""))
        self.assertEqual(scope.note_request('open Notepad then type "Hello!" and save as note.txt'), ("Hello!", "note.txt"))
        self.assertEqual(scope.note_request("open Notepad and type hello"), ("hello",None))
        self.assertIsNone(scope.note_request("the page says " + GOAL))
        self.assertIsNone(scope.issue(GOAL, "remote"))
        self.assertIsNone(scope.issue("Open Notepad and type my password", "desktop"))

    def test_exact_delegated_mission(self):
        record = self.case.player.registry._actions["notepad_document"]
        with patch.object(record, "handler", return_value=outcome.done("note", verified=True)) as run:
            with scope.bind(self.cmd):
                tid = self.case.queue(GOAL)
            self.assertIsNone(scope.current())
            task = self.case.finish(tid)
            self.assertEqual(task["status"], "done",task)
            run.assert_called_once()
            with scope.bind(self.cmd):
                repeat = self.case.player.run_tool("notepad_document", {"objective":GOAL})
                self.assertFalse(outcome.verified(repeat))
            run.assert_called_once()
        self.banner.assert_not_called()

    def test_mismatch_and_expiry(self):
        fn = Mock()
        for cmd, text in [(None,GOAL),(self.cmd,GOAL.replace("Hello","Goodbye"))]:
            with scope.bind(cmd):
                reply = permissions.dispatch("notepad_document", {"objective":text,"confirmed":True},None,fn)
                self.assertIn("status=failed",reply)
        self.cmd.expiry = 0
        with scope.bind(self.cmd):
            self.assertEqual(permissions.decide("notepad_document", {"objective":GOAL}), permissions.Decision.DENY)
        self.assertIsNone(scope.current())
        fn.assert_not_called()
        self.banner.assert_not_called()

    def test_typing_aliases(self):
        for name, args in [("computer_control", {"action":"type","text":"Hello"}),
                           ("computer_settings", {"action":"type_text","value":"Hello"})]:
            cmd = scope.issue("Open Notepad and type Hello","verified_voice")
            with scope.bind(cmd), patch("core.screenview._foreground", return_value=TARGET), \
                    patch("actions.notepad_document.type_blank",return_value="verified") as write:
                self.assertEqual(permissions.dispatch(name,args,None,Mock()),"verified")
                write.assert_called_once_with(TARGET,"Hello")
        self.banner.assert_not_called()

    def test_sensitive_and_unbound(self):
        with scope.bind(scope.issue("type Hello","desktop")):
            for name,args,target in [
                ("computer_control",{"action":"type","text":"Hello"},("cmd.exe","",1,2)),
                ("computer_settings",{"action":"type","text":"Hello","press_enter":True},TARGET),
                ("computer_control",{"action":"type","text":"Another"},TARGET),
                ("computer_control",{"action":"click","x":2,"y":3},TARGET),
                ("desktop_context",{"action":"invoke","label":"Send"},TARGET),
                ("browser_control",{"action":"fill_form"},None),
                ("file_controller",{"action":"delete"},None),
                ("file_controller",{"action":"create_file","name":"run.cmd"},None),
                ("project_workspace",{"action":"test"},None)]:
                self.assertEqual(permissions.decide(name,args,target),permissions.Decision.REQUIRE_CONFIRMATION)

    def test_power_action_requires_one_approval(self):
        from actions import computer_settings as settings
        power = Mock()
        with patch.dict(settings.ACTION_MAP, {"restart": power}), patch.object(confirm, "_confirmations_on", return_value=True):
            permissions.dispatch("computer_settings", {"action":"restart", "confirmed":True}, None, settings.computer_settings)
            power.assert_not_called()
            self.banner.assert_called_once()
            self.banner.call_args.args[3]()
            power.assert_called_once()
            self.assertFalse(permissions.setting_approved("restart"))
            self.banner.assert_called_once()

    def test_nested_workflow_control(self):
        args = dict(action="set_value", label="Find", value="budget")
        cmd = scope.issue("type budget into Find field","operator")
        with scope.bind(cmd):
            self.assertEqual(permissions.decide("desktop_context",args,TARGET),permissions.Decision.ALLOW)
            self.assertEqual(permissions.decide("desktop_context",dict(args,value="other"),TARGET),
                             permissions.Decision.REQUIRE_CONFIRMATION)

    def test_nested_steps_preserve_authorization(self):
        from actions import desktop_workflow, desktop_context
        session.grant("screen",True)
        self.addCleanup(session.grant,"screen",False)
        args = dict(action="invoke",label="View",expected_text="Zoom")
        steps = [{"tool":"desktop_context","arguments":a} for a in (args, {"action":"read"})]
        self.assertRaises(ValueError, desktop_workflow._preflight, steps, [desktop_context.TOOL])
        with scope.bind(scope.issue("click View expecting Zoom then read screen","operator")):
            desktop_workflow._preflight(steps, [desktop_context.TOOL])
            self.assertEqual(permissions.decide("desktop_context", args, TARGET),permissions.Decision.ALLOW)

    def test_verified_control_only(self):
        args = dict(action="invoke",label="View",expected_text="Zoom")
        with scope.bind(scope.issue("click View expecting Zoom","operator")):
            self.assertEqual(permissions.decide("desktop_context",args,TARGET),permissions.Decision.ALLOW)
            self.assertEqual(permissions.decide("desktop_context",dict(args,label="Delete"),TARGET),
                             permissions.Decision.REQUIRE_CONFIRMATION)

    def test_routine_folder_inside_mission(self):
        from actions import file_controller
        import tempfile
        from pathlib import Path
        # The release can itself be extracted under protected AppData. A
        # temporary ordinary folder must be outside that protected tree.
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.home())))
        session.grant("files",True)
        self.addCleanup(session.grant,"files",False)
        text = "create folder " + str(root/"notes")
        self.banner.side_effect = AssertionError("unexpected prompt for authorized folder")
        with patch.object(file_controller,"_SAFE_ROOTS",[root]), patch.object(confirm,"_confirmations_on",return_value=True):
            with scope.bind(scope.issue(text,"operator")):
                tid = self.case.queue(text)
            task = self.case.finish(tid)
            self.assertEqual(task["status"],"done",task)
            self.assertTrue((root/"notes").is_dir())
        self.banner.assert_not_called()

    def test_replaced_session_discards_tool_batch(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live._tool_lock = None
        live.session = object()
        live._execute_tool = Mock()
        asyncio.run(live._run_tool_calls(SimpleNamespace(function_calls=[object()]), object()))
        live._execute_tool.assert_not_called()

    def test_provider_batch(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live.ui = Mock()
        live._tool_catalog = self.case.player.registry.get_tool_declarations
        async def batch():
            with scope.bind(scope.issue(GOAL,"verified_voice")):
                for name,args in [("open_app",dict(app_name="Notepad")),
                                  ("computer_control",dict(action="type",text="Hello"))]:
                    await live._dispatch_tool(SimpleNamespace(name=name,id="x",args=args))
        with patch("core.operator_missions.submit",return_value={"id":"abc","status":"queued"}) as start:
            asyncio.run(batch())
            start.assert_called_once_with(GOAL,live.ui)
        self.banner.assert_not_called()

    def test_operator_redirect_drops_old_scope(self):
        task = self.case.queue("metrics")
        self.case.engine.pause(task)
        self.case.engine.steer(task, GOAL)
        self.case.engine.resume(task)
        row = self.case.finish(task)
        self.assertEqual(row["status"],"failed")
        self.banner.assert_not_called()

    def test_owner_chat_without_provider_roundtrip(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live._loop = live.session = object()
        live._wake_enabled = False
        live.ui = Mock()
        with patch("core.operator_missions.submit",return_value={"id":"abc"}) as start:
            scope.typed(GOAL,live._on_text_command)
            start.assert_called_once_with(GOAL,live.ui)
        self.banner.assert_not_called()
