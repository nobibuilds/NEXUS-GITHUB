"""Production dispatcher boundaries. No live credentials, microphone or external side effects."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from core import command_scope as scope, operator_plan as plan, outcome, permissions
from core import arithmetic, tool_validation, omnivision, omni_tools
from tools import test_operator as fixture
from tools.test_omnivision import STATE, element


class Routing(unittest.TestCase):
    def setUp(self):
        from main import JarvisLive, discover_plugins, TOOL_DECLARATIONS
        self.live = object.__new__(JarvisLive)
        self.live._loop = self.live.session = None
        self.live._wake_enabled = False
        self.live.ui = Mock()
        actions = self.live._action_registry = fixture.Player().registry
        self.live._plugin_registry = discover_plugins(Path(__file__).resolve().parents[1]/"plugins",
            actions.names() | {d["name"] for d in TOOL_DECLARATIONS},logger=lambda s: None)
        self.catalog = TOOL_DECLARATIONS+self.live._tool_catalog()

    def call(self,name,args):
        fc = SimpleNamespace(id="fixture",name=name,args=args)
        return asyncio.run(self.live._dispatch_tool(fc)).response["result"]

    def test_dispatch_every_declaration(self):
        self.assertGreater(len(self.catalog),20)
        print("Dispatcher declarations",len(self.catalog))
        for spec in self.catalog:
            with self.subTest(name=spec["name"]):
                r = self.call(spec["name"],{"__malformed__":True})
                self.assertEqual(outcome.fields(r).get("status"),"failed",r)
                self.assertRegex(r,"required|unexpected")
        self.live.ui.set_state.assert_not_called()

    def test_valid_dispatch_with_isolated_handlers(self):
        from unittest.mock import create_autospec
        import main
        import time
        self.live.ui.current_file = None
        self.live._vision_busy = True
        self.live._vision_last_time = time.monotonic()
        self.live.speak_error = Mock()
        self.enterContext(patch.object(main.confirm_gate,"request",return_value=outcome.blocked("fixture","stub")))
        self.enterContext(patch.object(main,"search_memory",return_value="fixture"))
        self.enterContext(patch.object(main,"list_monitors",return_value=[]))
        self.enterContext(patch.object(main,"get_system_status",return_value="fixture"))
        self.enterContext(patch.object(main.undo_stack,"history",return_value=[]))
        # Test the actual argument binding of every registered handler without side effects.
        self.enterContext(patch.object(permissions,"dispatch",side_effect=lambda n,a,p,fn: fn(a)))
        def sample(schema):
            if schema.get("enum"):
                return schema["enum"][0]
            kind = schema.get("type","OBJECT").upper()
            if kind=="OBJECT":
                return {key:sample(schema["properties"][key]) for key in schema.get("required",[])}
            if kind=="ARRAY":
                return [sample(schema["items"])]
            return {"NUMBER":1.0,"INTEGER":1,"STRING":"fixture","BOOLEAN":False}[kind]
        for spec in self.catalog:
            name=spec["name"]
            with self.subTest(tool=name):
                args = sample(spec.get("parameters",{}))
                if name=="desktop_context":
                    args={"action":"active"}
                if name in ("undo","manage_monitor"):
                    args={"action":"list"}
                self.assertFalse(tool_validation.validate_call(self.catalog,name,args))
                if self.live._action_registry.has(name):
                    rec=self.live._action_registry._actions[name]
                    spy=create_autospec(rec.handler,return_value=outcome.unverified(name,"fixture"))
                    with patch.object(rec,"handler",spy):
                        reply=self.call(name,args)
                    spy.assert_called_once()
                    self.assertFalse(outcome.verified(reply))
                else:
                    self.assertTrue(self.call(name,args))
        self.live.speak_error.assert_not_called()

    def test_repair_provider_payload(self):
        raw = '{"action":"highlight element","target":8}'
        with patch.object(self.live._action_registry,"run",return_value=outcome.unverified("desktop_context","fixture")) as run:
            self.call("desktop_context",raw)
            self.assertEqual(run.call_args.args[1],{"action":"highlight","label":"8"})
        for args in [{"action":"highlight"},{"action":"invoke","target":"Delete"},
                     {"action":"highlight","target":"1","label":"2"},{"action":"invoke","label":False}]:
            self.assertFalse(outcome.verified(self.call("desktop_context",args)))

    def test_offline_authenticated_text(self):
        scope.typed("what is 48 divided by 6?",self.live._on_text_command)
        self.assertIn("= 8",self.live.ui.write_log.call_args.args[0])
        goal = 'Nexus, open Notepad, type "NEXUS Operator is working" and save it as a new disposable text file.'
        self.assertEqual(scope.note_request(goal),("NEXUS Operator is working",""))
        with patch("core.operator_missions.submit",return_value={"id":"fixture"}) as submit:
            scope.typed(goal,self.live._on_text_command)
            submit.assert_called_once_with(goal,self.live.ui)

    def test_lms_voice_misroute_and_typed(self):
        goal = "Chrome khol kar LMS kholo."
        with patch("core.operator_missions.submit", return_value={"id":"fixture","status":"queued"}) as submit:
            command = scope.issue(goal, "verified_voice")
            with scope.bind(command):
                result = self.call("browser_control", {"action":"login","site":"LMS"})
                self.assertIn("status=started", result)
            self.live._route_final_voice(command)
            submit.assert_called_once_with(goal, self.live.ui)
            submit.reset_mock()
            self.live._route_final_voice(scope.issue(goal, "verified_voice"))
            submit.assert_called_once_with(goal, self.live.ui)
            submit.reset_mock()
            typed = "Nexus, open my LMS in Chrome."
            scope.typed(typed, self.live._on_text_command)
            submit.assert_called_once_with(typed, self.live.ui)

    def test_search_misroute(self):
        with scope.bind(scope.issue("multiply 17 by 39","verified_voice")):
            result=self.call("web_search",{"query":"17*39"})
            self.assertIn("663",result)
            self.assertTrue(outcome.verified(result))

    def test_math(self):
        for text, expected in [("3+4*2","11"),("subtract 7 from 12","5"),("12 ضرب 7","84"),
                               ("92 x 8 kitna hai","736"),("1.2+0.3","3/2")]:
            self.assertEqual(arithmetic.solve(arithmetic.parse(text)[0]),expected)
        for text in ("eval('2')","book 4 x 5 rooms","4**5","visit 127.0.0.1","2+3 then delete"):
            self.assertIsNone(arithmetic.parse(text))
        self.assertFalse(outcome.verified(arithmetic.local_result("1/0","test")))

    def test_scoped_calculator(self):
        for goal in ("Use Calculator to multiply 847 by 329 and verify the displayed result is 278663.",
                     "Highlight the number 7 button without clicking it.", "show me 8 on calculator"):
            name,args = plan.tool_call(plan.compile_plan(goal)[0])
            self.assertEqual(name,"desktop_context")
            self.assertEqual(permissions.decide(name,args),permissions.Decision.DENY)
            with scope.bind(scope.issue(goal,"operator")):
                self.assertEqual(permissions.decide(name,args),permissions.Decision.ALLOW)
                self.assertEqual(permissions.decide(name,dict(args,label="0")),permissions.Decision.DENY)

    def test_internal_pages(self):
        for goal,url in [("Open Chrome Settings","chrome://settings/"),("Navigate to about:blank","about:blank")]:
            name,args=plan.tool_call(plan.compile_plan(goal)[0])
            self.assertEqual(args["url"],url)
            self.assertEqual(permissions.decide(name,args),permissions.Decision.ALLOW)
        for url in ("about:blank#x","chrome://settings/passwords","file:///a","javascript:alert(1)"):
            self.assertTrue(permissions.risky_url(url),url)

    def test_pixels_table_and_sensitive(self):
        pixels=[(v,(-1100+c*130,60+r*40,50,25),"ocr") for r,row in enumerate(
            [("Region","Orders"),("North","270234"),("South","578")]) for c,v in enumerate(row)]
        scene=omnivision.assemble(STATE,[element("Pin to taskbar")],pixels)
        self.assertIn("North,270234",omni_tools.table(scene,"ocr"))
        with self.assertRaises(ValueError):
            omni_tools.table(omnivision.assemble(STATE,[],pixels[:3]+pixels[4:]),"ocr")
        with self.assertRaises(PermissionError):
            omnivision.assemble(STATE,[element("PIN: 248077")])

    def test_voice_interrupt_active_worker(self):
        import threading
        case=fixture.OperatorTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        running = threading.Event()
        def wait(*args):
            running.set()
            for _ in range(100):
                fixture.session.wait(.03)
            return outcome.failed("operator_probe","Interruption did not reach worker")
        case.player.run_tool = wait
        with scope.bind(scope.issue("check cpu","desktop")):
            tid=case.queue("check cpu")
        case.engine._dispatch()
        self.assertTrue(running.wait(3))
        with patch.object(fixture.desktop,"ensure",return_value=case.engine):
            self.live._route_final_voice(scope.issue("stop","verified_voice"))
        case.engine._workers[tid].join(4)
        self.assertTrue(fixture.session.stopped())
        self.assertFalse(case.engine._workers[tid].is_alive())
        self.assertNotEqual(case.engine.get(tid)["status"],"done")

    def test_recover_focus(self):
        case=fixture.OperatorTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        ok=outcome.done("window_control",verified=True)
        case.player.run_tool=Mock(side_effect=[ok,outcome.failed("desktop_context","focus",focus_lost=True),ok,
            outcome.done("desktop_context",verified=True,evidence="restored")])
        with scope.bind(scope.issue("focus Calculator then read screen","desktop")):
            task=case.finish(case.queue("focus Calculator then read screen"))
        self.assertEqual(task["status"],"done",task.get("error"))
        self.assertEqual(task["op_state"]["repairs"],1)

    def test_local_capture_not_global(self):
        case=fixture.OperatorTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        fixture.session.grant("screen",False)
        def read(*args):
            fixture.session.capture("screen")
            return outcome.done("desktop_context",verified=True)
        case.player.run_tool=read
        with scope.bind(scope.issue("read screen","desktop")):
            task=case.finish(case.queue("read screen"))
        self.assertEqual(task["status"],"done",task.get("error"))
        with self.assertRaises(PermissionError):
            fixture.session.capture("screen")

    def test_voice_followup(self):
        from core.operator_missions import follow
        case=fixture.OperatorTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        with scope.bind(scope.issue("open calculator","desktop")):
            tid=case.queue("open calculator")
        for word,action in [("pause","pause"),("خود کرو","resume"),("pause","pause"),("Khud kro.","resume")]:
            with scope.bind(scope.issue(word,"verified_voice")):
                self.assertEqual(scope.followup(word),action)
                self.assertIn(tid,follow(action,case.engine))
        self.assertFalse(outcome.verified(follow("stop",case.engine)))
        with scope.bind(scope.issue("stop","verified_voice")):
            self.assertTrue(outcome.verified(follow("stop",case.engine)))
        self.assertTrue(fixture.session.stopped())
