"""Offline integration tests. Only fixture sources and mocked model services."""
import random
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

from core import command_scope as scope, gemini, outcome, operator_recorder as recorder
from core.operator_missions import follow
from core.tasks import desktop, web
from core.tasks.engine import TaskEngine
from core.voice.playback import PlaybackEngine
from memory import config_manager
from remote import agents
from tools import test_operator


class Evolution(unittest.TestCase):
    def setUp(self):
        self.case = test_operator.OperatorTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.eng = self.case.engine

    def queue(self,goal):
        with scope.bind(scope.issue(goal,"desktop")):
            return self.case.queue(goal)

    def action(self,text):
        with scope.bind(scope.issue(text,"desktop")):
            return follow(scope.followup(text),self.eng)

    def test_priority_and_cancellation(self):
        first=self.queue("research widgets")
        second=self.queue("check cpu")
        self.assertTrue(self.eng.prioritize(second,"high"))
        self.assertEqual(self.eng.store.pending()[0]["id"],second)
        self.assertTrue(outcome.verified(self.action("cancel the research but continue the other task")))
        self.assertEqual(self.eng.get(first)["status"],"cancelled")
        self.assertEqual(self.eng.get(second)["status"],"queued")
        self.assertTrue(outcome.verified(self.action("pause that task")))
        self.assertTrue(outcome.verified(self.action("continue the previous task")))
        self.assertEqual(self.case.finish(second)["status"],"done")
        self.assertIn("remaining=0",self.action("how much is left?"))

    def test_restart_read_only(self):
        tid=self.queue("metrics then list windows")
        self.eng.store.update(tid,op_state={"attempts":[{"action":"metrics","verified":True}]})
        root=self.case.path
        self.eng=TaskEngine(root/"tasks",root/"reports",[desktop.agents_dir()],autostart=False)
        self.addCleanup(self.eng.shutdown,2)
        with patch.object(desktop,"operator_player",return_value=self.case.player):
            receipt=self.action("continue")
        new=self.eng.get(outcome.fields(receipt)["mission"])
        self.assertEqual(new["continued_from"],tid)
        self.assertEqual(new["task"],"list windows")

    def test_verified_skill(self):
        row=self.case.finish(self.queue("check cpu"))
        recorder.save("health",recorder.from_checkpoint(row))
        self.assertEqual(self.case.finish(self.queue("run routine health"))["status"],"done")
        row["op_state"]["attempts"][0]["verified"]=False
        with self.assertRaises(ValueError):
            recorder.from_checkpoint(row)
        config_manager.forget_routine("health")
        self.assertFalse(recorder.lookup("health"))

    def test_presentation(self):
        from pptx import Presentation
        url="https://fixture.example/paper"
        quote="The experimental circuit uses two sensors."
        def ask(system,turns,declarations):
            if "[PHASE: PLAN]" in system:
                return {"text":'{"subquestions":[{"q":"What circuit?"},{"q":"Which sensors?"}]}'}
            if "[PHASE: INVESTIGATE]" in system and len(turns)==1:
                return {"calls":[{"id":"1","name":"record_finding",
                    "args":{"source_url":url,"claim":quote,"quote":quote}}]}
            if "[PHASE: WRITE]" in system:
                return {"text":"## Circuit\n"+quote+" [1]"}
            return {"text":"{}"}
        self.eng._ask=ask
        with patch.object(web,"fetch_document",return_value={"url":url,"text":quote,"title":"Test paper"}):
            row=self.case.finish(self.queue("research sensors and prepare a presentation"))
        self.assertEqual(row["status"],"done",row["error"])
        slides=Presentation(row["exports"]["pptx"]).slides
        text="\n".join(shape.text for slide in slides for shape in slide.shapes)
        self.assertIn(quote,text)
        self.assertIn(url,text)
        self.assertIn("2 of 2 quotes verified",row["result"])

    def test_required_export_failure(self):
        tid=self.queue("research trees and create a presentation")
        with patch.object(self.eng,"_export",return_value={"pptx":"error: unavailable"}):
            self.eng._complete(tid,"Fixture report")
        self.assertEqual(self.eng.get(tid)["status"],"failed")

    def test_cancel_while_exporting(self):
        tid=self.queue("research sample")
        inside,release=threading.Event(),threading.Event()
        def export(*args):
            inside.set()
            release.wait(3)
            return {}
        with patch.object(self.eng,"_export",side_effect=export):
            self.eng._flags[tid]={"halt":False,"finish":False}
            worker=threading.Thread(target=self.eng._complete,args=(tid,"Report"))
            worker.start()
            try:
                self.assertTrue(inside.wait(2))
                self.assertTrue(self.eng.cancel(tid))
                self.assertTrue(worker.is_alive())
            finally:
                release.set()
                worker.join(3)
                self.eng._flags.clear()
        self.assertEqual(self.eng.get(tid)["status"],"cancelled")

    def test_remote_progress_and_privacy(self):
        task=self.eng.get(self.queue("check cpu"))
        task["op_state"]={"phase":"Verifying","completed":2,"upcoming":["metrics"],"repairs":1}
        self.assertNotIn("phase",agents._row(task))
        task["via"]="nexus-remote"
        row=agents._row(task)
        self.assertAlmostEqual(row["progress"],2/3)
        self.assertEqual(row["recoveries"],1)

    def test_local_ocr_recovery(self):
        self.case.player.run_tool=Mock(side_effect=[
            outcome.unverified("desktop_context","Only window chrome was readable"),
            outcome.done("desktop_context",verified=True,evidence="OCR fixture")])
        row=self.case.finish(self.queue("read screen"))
        self.assertEqual([r["action"] for r in row["op_state"]["attempts"]],["read","ocr"])
        self.assertEqual(row["status"],"done")

    def test_preroll_cancel_and_short_reply(self):
        now=[1.]
        engine=PlaybackEngine(preroll_ms=60,clock=lambda:now[0])
        data=b"\x00\x20"*480
        buf=bytearray(len(data))
        engine.enqueue(1,data)
        engine._callback(buf,480,None,None)
        self.assertFalse(any(buf))
        engine.cancel(1)
        engine.enqueue(2,data)
        engine.cancel(1)
        now[0]+=.07
        engine._callback(buf,480,None,None)
        self.assertEqual(buf,data)
        self.assertEqual(engine.delivered_seconds(1),0)

    def test_typed_during_background_work(self):
        from main import JarvisLive
        live=object.__new__(JarvisLive)
        live._loop=live.session=None
        live._wake_enabled=False
        live.ui=Mock()
        started,release=threading.Event(),threading.Event()
        def probe(*a):
            started.set()
            release.wait(4)
            return outcome.done("operator_probe",verified=True,evidence="probe")
        self.case.player.run_tool=probe
        tid=self.queue("metrics")
        self.eng._dispatch()
        try:
            self.assertTrue(started.wait(2))
            scope.typed("what is 11 times 9?",live._on_text_command)
            self.assertIn("99",live.ui.write_log.call_args.args[0])
            self.assertEqual(self.eng.get(tid)["status"],"running")
        finally:
            release.set()
            self.eng._workers[tid].join(3)
        self.assertEqual(self.eng.get(tid)["status"],"done")

    def test_targeted_research_cancel(self):
        tid=self.eng.start("investigate a topic",agent="researcher")["id"]
        other=self.queue("check cpu")
        self.eng.pause(other)
        self.assertTrue(outcome.verified(self.action("cancel the research but continue the other task")))
        self.assertEqual(self.eng.get(tid)["status"],"cancelled")
        self.assertEqual(self.eng.get(other)["status"],"queued")

    def test_provider_recovery(self):
        cl=Mock()
        cl.models.generate_content.side_effect=[TimeoutError("private-value"),SimpleNamespace(text="answer")]
        with patch.object(gemini,"client",return_value=cl), patch.object(gemini,"_provider_rungs",return_value=()), \
                patch.object(gemini,"usable_rungs",return_value=["fixture-a","fixture-b"]),patch("builtins.print") as log:
            self.assertEqual(gemini.text("test",key="fake"),"answer")
            self.assertNotIn("private-value",str(log.call_args_list))
            cl.models.generate_content.side_effect=[TimeoutError(),SimpleNamespace(text="answer")]
            with patch.object(config_manager,"get_plugin_setting",return_value=1):
                self.assertFalse(gemini.text("test",key="fake"))

    def test_image_never_text_only(self):
        pic=SimpleNamespace(inline_data=SimpleNamespace(mime_type="image/png"))
        with patch.object(gemini,"api_key",return_value=""),patch.object(gemini,"_provider_call") as send, \
                patch.object(gemini,"_provider_rungs",return_value=(gemini.PROVIDER_PREFIX+"fixture",)):
            self.assertFalse(gemini.text([pic]))
            send.assert_not_called()

    def test_context_and_locale(self):
        from core.arithmetic import parse
        self.assertEqual(parse("۱۲ ضرب ۷")[0],"12*7")
        self.assertEqual(scope.window_request("Actually, open Chrome instead"),"open chrome")
        self.assertEqual(scope.window_request("کیلکولیٹر کھولو"),"open calculator")
        self.case.player.run_tool=Mock(return_value=outcome.done("open_app",verified=True))
        self.assertEqual(self.case.finish(self.queue("calculator kholo"))["status"],"done")
        self.assertEqual(self.case.finish(self.queue("minimize it"))["status"],"done")
        self.case.player.run_tool.assert_called_with("window_control",{"action":"minimize","app":"calculator"})
        self.assertFalse(scope.window_request("open calc and delete files"))

    def test_modal_recovery(self):
        from actions import desktop_context as dc
        with patch("win32gui.IsWindow",return_value=True),patch("win32gui.GetWindow",return_value=22), \
                patch("win32gui.IsWindowEnabled",return_value=True),patch.object(dc.omnivision,"matches_window",return_value=True), \
                patch.object(dc.screenview,"taskbar_windows",return_value=[{"pid":100,"hwnd":22}]), \
                patch.object(dc.screenview,"_foreground",side_effect=[("app","dialog",100,44),("app","ready",100,22),("other","",200,77)]):
            self.assertEqual(dc._await_owner("app",("app","dialog",100,44))[3],22)
            self.assertIs(dc._await_owner("app",("app","dialog",100,44)),False)

    def test_headline_filters_reports(self):
        self.queue("check cpu")
        self.eng.start("a different task")
        rows=self.eng.store.missions()
        self.assertEqual(len(rows),1)
        self.assertNotIn("result",rows[0])

    def test_configured_image_capability(self):
        data=[{"inline_data":{"mime_type":"image/png","data":"sample"}}]
        with patch.object(gemini,"api_key",return_value=""),patch.object(gemini,"_provider_call",return_value=SimpleNamespace(text="ok")) as send, \
                patch.object(gemini,"_provider_rungs",return_value=(gemini.PROVIDER_PREFIX+"fixture",)), \
                patch.object(config_manager,"get_provider_config",return_value={"vision":"1","vision_model":"a","model":"a"}) as cfg:
            self.assertEqual(gemini.text(data),"ok")
            cfg.return_value["model"]="b"
            self.assertFalse(gemini.text(data))
            send.assert_called_once()

    def test_state_reversal(self):
        self.case.player.run_tool=Mock(return_value=outcome.done("window_control",verified=True))
        for text in ("restore Calculator","minimize it","restore it"):
            self.assertEqual(self.case.finish(self.queue(text))["status"],"done")
        self.assertEqual(self.case.player.run_tool.call_count,3)

    def test_minimized_store_identity(self):
        from actions.open_app import _calculator_window
        with patch("core.screenview.taskbar_windows",return_value=[
                dict(process="ApplicationFrameHost.exe",hwnd=22,pid=51,minimized=True,title="other")]), \
                patch("core.installed_apps.window_app_id",return_value="microsoft.windowscalculator_8wekyb3d8bbwe!app"):
            self.assertEqual(_calculator_window(),22)
            self.assertIsNone(_calculator_window({22}))

    def test_waiting_research(self):
        tid=self.queue("research sample")
        self.eng.store.update(tid,status="waiting_quota")
        self.assertTrue(outcome.verified(self.action("cancel research")))
        self.assertEqual(self.eng.get(tid)["status"],"cancelled")
        self.assertEqual(scope.followup("کتنا باقی ہے؟"),"status")

    def test_random_arithmetic(self):
        from core.arithmetic import parse,solve
        rng=random.Random(13077)
        for _ in range(200):
            a,b,c=rng.sample(range(1,10000),3)
            self.assertEqual(solve(parse(f"{a}+{b}*{c}")[0]),str(a+b*c))
