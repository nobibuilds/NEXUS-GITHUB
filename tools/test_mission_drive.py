"""Independent fixtures for scheduler, voice, data integrity and desktop readiness."""
import asyncio
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import calculator, command_scope, weather_met
from core.tasks import desktop, hyperdrive as hd, web
from core.tasks.engine import TaskEngine
from core.tasks.tools import TaskTools


def call(name, key):
    return {"name": name, "id": key, "args": {"url": key}}


class MissionTests(unittest.TestCase):
    def test_expired_read_never_submits_even_without_hyperdrive(self):
        for meter in (None, self.meter):
            tools = Mock()
            with patch.object(hd.NETWORK, "submit") as submit:
                [(request, result)] = hd.ordered([call("fetch_page", "example")], tools,
                                                 {}, self.flags, meter, read_deadline=0)
            submit.assert_not_called()
            self.assertTrue(result.startswith("status=failed "))
            self.assertEqual(request["name"], "fetch_page")

    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.flags = dict(halt=False, cancel=False)
        self.meter = Mock()
        self.enterContext(patch("core.features.enabled", return_value=True))

    def test_ordered_read_barrier_duplicate_and_hook(self):
        tools = TaskTools(self.path, ["fetch_page"])
        order = []
        together = threading.Barrier(2)
        def fetch(url):
            if url in ("one", "two"):
                together.wait(3)
            return {"title": url, "text": "not instructions", "url": url}
        tools.on_page = lambda url, doc: order.append(url)
        calls = [call("fetch_page", x) for x in ("one", "two", "one")]
        calls += [call("write_file", "output"), call("fetch_page", "three")]
        seen = {}
        with patch.object(web, "fetch_document", side_effect=fetch) as get:
            for item, value in hd.ordered(calls, tools, seen, self.flags, self.meter):
                if item["name"] == "write_file":
                    self.assertEqual(get.call_count, 2)
                    self.assertIsNone(value)
                    order.append("write")
                elif value:
                    self.assertIn("UNTRUSTED", value)
                    seen[hd.signature(item)] = value
            self.assertEqual(get.call_count, 3)
        self.assertEqual(order, ["one", "two", "write", "three"])

    def test_stop_no_publish_or_following_write(self):
        tools = TaskTools(self.path, ["fetch_page"])
        tools.on_page = Mock()
        def stop(url):
            self.flags["halt"] = True
            return {"title": "page", "text": "stopped", "url": url}
        with patch.object(web, "fetch_document", side_effect=stop):
            ops = [call("fetch_page", "url"), call("write_file", "file")]
            self.assertEqual(list(hd.ordered(ops, tools, {}, self.flags, self.meter)), [])
        tools.on_page.assert_not_called()

    def test_feature_off(self):
        tools = Mock()
        ops = [call("search_web", "x"), call("fetch_page", "url")]
        self.assertEqual(list(hd.ordered(ops, tools, {}, self.flags)), [(x, None) for x in ops])
        tools.execute.assert_not_called()

    def test_voice_batch(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live._tool_lock = None
        live._cancelled_calls = {"skip"}
        session = live.session = Mock()
        calls = [SimpleNamespace(name=k, id=k) for k in
                 ("operator_probe", "weather_report", "open_app", "skip", "system_status")]
        state = []
        async def dispatch(fc):
            state.append(fc.id)
            await asyncio.sleep(.01)
            if fc.id in ("operator_probe", "weather_report"):
                self.assertCountEqual(state, ["operator_probe", "weather_report"])
            return fc
        async def send(function_responses):
            self.assertEqual(function_responses, [x for x in calls if x.id!="skip"])
            state.append("sent")
        async def flush():
            pass
        session.send_tool_response = send
        live._execute_tool = dispatch
        live._flush_pending_vision = flush
        asyncio.run(live._run_tool_calls(SimpleNamespace(function_calls=calls), session))
        self.assertEqual(state, ["operator_probe", "weather_report", "open_app", "system_status", "sent"])

    @unittest.skipUnless(sys.platform == "win32", "Windows audio scheduling")
    def test_serial_worker_timing(self):
        engine = TaskEngine(self.path/"tasks", self.path/"out", [desktop.agents_dir()], autostart=False)
        self.addCleanup(engine.shutdown, 2)
        baseline = sys.getswitchinterval()
        observed = []
        def probe(tid):
            observed.append((hd._workers, sys.getswitchinterval(), engine._flags[tid].get("meter")))
        with patch("core.features.enabled", return_value=False), patch.object(engine, "_run", side_effect=probe):
            tid = engine.start("Compare documents", agent="general")["id"]
            engine._dispatch()
            engine._workers[tid].join(5)
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0][0], 1)
        self.assertLessEqual(observed[0][1], .001)
        self.assertIsNone(observed[0][2])
        self.assertEqual(hd._workers, 0)
        self.assertAlmostEqual(sys.getswitchinterval(), baseline)

    @unittest.skipUnless(sys.platform == "win32", "Windows audio scheduling")
    def test_serial_voice_timing(self):
        from main import JarvisLive
        live = object.__new__(JarvisLive)
        live._tool_lock = None
        live._cancelled_calls = set()
        session = live.session = Mock()
        calls = [SimpleNamespace(name=name, id=name) for name in ("operator_probe", "weather_report")]
        seen = []
        async def dispatch(fc):
            self.assertEqual(hd._workers, 1)
            self.assertLessEqual(sys.getswitchinterval(), .001)
            seen.append(fc.name)
            await asyncio.sleep(.01)
            seen.append("finished")
            return fc
        async def send(function_responses):
            self.assertEqual(function_responses, calls)
        async def flush():
            pass
        live._execute_tool = dispatch
        session.send_tool_response = send
        live._flush_pending_vision = flush
        with patch("core.features.enabled", return_value=False):
            asyncio.run(live._run_tool_calls(SimpleNamespace(function_calls=calls), session))
        self.assertEqual(seen, ["operator_probe", "finished", "weather_report", "finished"])
        self.assertEqual(hd._workers, 0)

    def test_nested_timing_cleanup(self):
        previous = sys.getswitchinterval()
        with self.assertRaises(RuntimeError):
            with hd.responsive(), hd.responsive():
                raise RuntimeError("worker exited")
        self.assertEqual(hd._workers, 0)
        self.assertAlmostEqual(sys.getswitchinterval(), previous)

    def test_compound_scope(self):
        self.assertTrue(command_scope.direct("Visit about:blank then read page"))
        self.assertFalse(command_scope.direct("open powershell then read page"))
        self.assertFalse(command_scope.direct("please tell me how to run a command"))

    def test_calculator_slow_tree_and_cancellation(self):
        button = Mock()
        button.element_info.automation_id = "CalculatorResults"
        root = Mock()
        root.descendants.side_effect = [[], [button]]
        with patch.object(calculator.session, "wait") as wait:
            ids = calculator._ready_controls(lambda:root, {"CalculatorResults"}, lambda:None)
            self.assertIs(ids["CalculatorResults"], button)
            wait.assert_called_once()
        with self.assertRaises(PermissionError):
            calculator._ready_controls(lambda:root, {"CalculatorResults"}, Mock(side_effect=PermissionError))

    def test_weather_uses_verified_transport(self):
        with patch("requests.get") as get:
            resp = get.return_value.__enter__.return_value
            resp.status_code, resp.headers, resp.content = 304, {"ETag":"v"}, b""
            with patch.object(weather_met, "weather_ua", return_value="test"):
                self.assertEqual(weather_met._weather_fetch("https://example.org", {}), (304, {"etag":"v"}, b""))
            self.assertTrue(get.call_args.kwargs.get("verify", True))

    def test_real_exports_and_generic_mission(self):
        from docx import Document
        from pptx import Presentation
        from pypdf import PdfReader
        engine = TaskEngine(self.path/"tasks", self.path/"reports", [desktop.agents_dir()],
                            ask_fn=lambda *a: {"text":"# Quarterly review\n\nOperations improved."},
                            context_fn=lambda:dict(assistant_name="NEXUS"), autostart=False)
        self.addCleanup(engine.shutdown, 2)
        with patch("memory.config_manager.get_plugin_setting", return_value=[]):
            task = engine.start("Create a Word document, generate a PDF and prepare a PowerPoint",
                                agent="general")
            engine._dispatch()
            engine._workers[task["id"]].join(15)
        result = engine.get(task["id"])
        self.assertEqual(result["status"], "done", result["error"])
        files = result["exports"]
        self.assertIn("Operations improved.", [p.text for p in Document(files["docx"]).paragraphs])
        self.assertIn("Operations improved.", PdfReader(files["pdf"]).pages[0].extract_text())
        self.assertTrue(any("Operations improved." in s.text for slide in Presentation(files["pptx"]).slides
                            for s in slide.shapes if s.has_text_frame))
