"""Acceptance checks with disposable local data. No hardware input or account access."""
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from actions import (desktop, file_controller as files, file_processor, flight_finder as flight,
                     background_monitor as monitor, system_monitor, weather_report)
from core import confirm, desktop_session as session, outcome, permissions, table_files, undo
from core.action_loader import discover_actions
from main import JarvisLive, TOOL_DECLARATIONS
from memory import memory_manager as memory
from providers.base import FunctionCall


class Local(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(files, "_SAFE_ROOTS", [self.root]))
        self.enterContext(patch.object(memory, "MEMORY_PATH", self.root / "facts.json"))
        self.enterContext(patch.object(undo, "_stack", []))
        self.enterContext(patch.object(session, "_grants", set()))

    def process(self, name, action, **options):
        return file_processor.file_processor(dict(file_path=str(self.root/name), action=action, **options))

    def test_tables(self):
        (self.root/"scores.tsv").write_text("name\tscore\nA\t10\nB\t2\n", encoding="utf8")
        self.assertIn("mean=6", self.process("scores.tsv", "stats"))
        self.process("scores.tsv", "to_excel")
        self.process("scores_converted.xlsx", "sort", column="score")
        self.assertEqual(table_files.read(self.root/"scores_converted_sorted.xlsx"),
                         (["name","score"], [["B","2"], ["A","10"]]))
        self.process("scores.tsv", "filter", condition="gt", column="score", value="5")
        self.assertEqual(table_files.read(self.root/"scores_filtered.csv")[1], [["A","10"]])
        self.process("scores_filtered.csv", "to_json")
        self.assertEqual(json.loads((self.root/"scores_filtered_converted.json").read_text()),
                         [{"name":"A","score":"10"}])

    def test_safe_export(self):
        src = self.root/"a.json"
        src.write_text('[{"name":"=2+2","city":"London"}]', encoding="utf8")
        self.process("a.json", "to_csv")
        target = self.root/"a_converted.csv"
        self.assertEqual(table_files.read(target)[1], [["'=2+2","London"]])
        target.write_bytes(b"keep")
        self.assertIn("status=failed", self.process("a.json", "to_csv"))
        self.assertEqual(target.read_bytes(), b"keep")
        (self.root/"bad.csv").write_text("one,one\nx,y")
        self.assertIn("status=failed", self.process("bad.csv", "info"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg not available on PATH")
    def test_media_roundtrip(self):
        source = self.root/"clip.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=size=96x64:rate=12",
                        "-f", "lavfi", "-i", "sine=frequency=330", "-t", "2", "-c:v", "mpeg4",
                        "-c:a", "aac", str(source)], capture_output=True, check=True, timeout=20)
        self.assertIn("96x64", self.process(source.name, "info"))
        for operation, options in (("extract_frame",{}),("extract_audio",{}),("compress",{}),
                                   ("trim",dict(start="0.2",end="1.1")),("convert",dict(format="mkv"))):
            with self.subTest(operation=operation):
                self.assertIn("Saved and decoded", self.process(source.name, operation, **options))
        self.assertIn("Hz", self.process("clip_audio.mp3","info"))
        self.assertIn("Saved and decoded", self.process("clip_audio.mp3","convert",format="wav"))
        self.assertIn("Saved and decoded", self.process("clip_audio.mp3","trim",start="0",end="1"))
        self.assertIn("status=failed", self.process(source.name,"extract_frame",timestamp="99"))
        self.assertFalse((self.root/"clip_frame_99.jpg").exists())
        (self.root/"empty.mp4").write_bytes(b"")
        self.assertIn("status=failed", self.process("empty.mp4","extract_audio"))
        self.assertFalse((self.root/"empty_audio.mp3").exists())

    def test_safe_file_reversal(self):
        root = str(self.root)
        a, b = self.root/"a", self.root/"b"
        a.write_bytes(b"\xff\x00\r\n")
        self.assertIn("status=failed", files.create_file(root,"a","new"))
        self.assertTrue(outcome.verified(files.write_file(root,"a","new")))
        self.assertTrue(outcome.verified(undo.undo_last()))
        self.assertEqual(a.read_bytes(), b"\xff\x00\r\n")
        b.write_bytes(b"existing")
        self.assertFalse(outcome.verified(files.copy_file(root,"a",str(b))))
        self.assertFalse(outcome.verified(files.move_file(root,"a",str(b))))
        self.assertEqual(b.read_bytes(), b"existing")
        files.write_file(root,"b","new")
        b.write_bytes(b"user revision")
        self.assertIn("status=failed", undo.undo_last())
        self.assertEqual(b.read_bytes(), b"user revision")
        self.assertFalse(outcome.verified(files.rename_file(root,"a","../not-a-name")))
        self.assertTrue(outcome.verified(files.rename_file(root,"a","c")))
        a.write_bytes(b"newer file")
        self.assertIn("status=failed", undo.undo_last())
        self.assertEqual(a.read_bytes(), b"newer file")
        self.assertTrue((self.root/"c").exists())

    def test_copy_with_later_edits(self):
        (self.root/"folder").mkdir()
        (self.root/"folder/original").write_bytes(b"data")
        self.assertTrue(outcome.verified(files.copy_file(str(self.root),"folder",str(self.root/"copy"))))
        user_file = self.root/"copy/later"
        user_file.write_text("keep")
        self.assertIn("status=failed", undo.undo_last())
        self.assertEqual(user_file.read_text(),"keep")

    def test_desktop_folder_actions(self):
        self.enterContext(patch.object(desktop,"_get_desktop",return_value=self.root))
        (self.root/"page.txt").write_text("A")
        self.assertIn("page.txt",desktop.desktop_control({"action":"list"}))
        self.assertIn("Files   : 1",desktop.desktop_control({"action":"stats"}))
        desktop.desktop_control({"action":"organize"})
        self.assertEqual((self.root/"Documents/page.txt").read_text(),"A")
        (self.root/"page.txt").write_text("B")
        desktop.desktop_control({"action":"organize"})
        self.assertEqual((self.root/"page.txt").read_text(),"B")
        desktop.desktop_control({"action":"clean"})
        self.assertEqual(next(self.root.glob("Desktop Archive */page.txt")).read_text(),"B")

    def test_other_topic_survives_refresh(self):
        monitor.add_monitor("Astronomy")
        def refresh(*args,**kwargs):
            monitor.remove_monitor("Astronomy")
            monitor.add_monitor("AI news")
            memory.remember("code","ordinary note")
            return [{"title":"Old headline"}]
        with patch("actions.web_search._ddg_news",side_effect=refresh):
            self.assertEqual(monitor.check_all(),[])
        self.assertEqual(monitor.list_monitors(),["AI news"])
        self.assertIn("ordinary note",memory.search_memory("code"))

    def test_memory_read_error_preserved(self):
        memory.MEMORY_PATH.write_bytes(b"{broken")
        with self.assertRaises(OSError):
            monitor.add_monitor("Astronomy")
        self.assertEqual(memory.MEMORY_PATH.read_bytes(),b"{broken")

    def test_missing_telemetry(self):
        self.assertIn("unavailable",weather_report._mm(None))
        self.assertEqual(weather_report._mm(0),"no rain")
        lib = SimpleNamespace(nvmlDeviceGetHandleByIndex_v2=lambda *a: 4)
        with patch.object(system_monitor,"_nvml_lib",lib), patch.object(system_monitor,"_nvml_ok",True):
            self.assertEqual(system_monitor._nvml_gpu(),-1)

    def test_flight_request(self):
        url = flight._build_google_flights_url("São Paulo & A", "London", "2030-03-10", "2030-03-20", 2, "business")
        parts = parse_qs(urlsplit(url).query)
        self.assertNotIn("tfs",parts)
        self.assertEqual(parts["adults"],["2"])
        for term in ["São Paulo & A","2030-03-10","2030-03-20","business"]:
            self.assertIn(term,parts["q"][0])
        self.assertTrue(flight._matches_request(url,url))
        self.assertFalse(flight._matches_request(url.replace("London","Berlin"),url))
        with self.assertRaises(ValueError):
            flight._parse_date("2030-02-31")
        self.assertIn("status=failed",flight.flight_finder(dict(origin="A",destination="B",date="2030-03-15",return_date="2030-03-10")))
        with self.assertRaises(PermissionError):
            permissions.dispatch("flight_finder",{},None,lambda _:self.fail("unexpected navigation"))

    def test_protected_inputs(self):
        for name in ("api_keys.json", "credentials.json.old", ".env", "id_rsa", "example.pem"):
            result=permissions.dispatch("file_processor",{"file_path":str(self.root/name)},None,
                                        lambda _:self.fail("unexpected processing"))
            self.assertIn("status=failed",result)
        with self.assertRaises(PermissionError):
            permissions.dispatch("desktop_control",{"action":"list"},None,lambda _:self.fail("unexpected read"))

    def test_inventory(self):
        registry = discover_actions(Path("actions"),logger=lambda _:None)
        declarations = TOOL_DECLARATIONS + registry.get_tool_declarations()
        context = {"player":SimpleNamespace(tool_inventory=lambda:session.describe(declarations))}
        catalog = registry.run("automation_status",{},context)
        self.assertEqual(int(outcome.fields(catalog)["registered"]), len(declarations))
        self.assertTrue({"operator_control", "operator_probe", "operator_output", "operator_download"} <= registry.names())
        entry = registry.run("automation_status",{"name":"flight_finder"},context)
        self.assertTrue(outcome.verified(entry))
        record = json.loads(entry.partition("\n")[2])
        self.assertIn("screen sharing",record["permission"])
        self.assertIn("origin",record["parameters"]["required"])
        self.assertIn("status=failed",registry.run("automation_status",{"name":"absent"},context))

    def test_coding_agent_inspection(self):
        from actions import dev_agent

        project = self.root.resolve()
        (project / "main.py").write_text("answer = 42\n", encoding="utf8")
        (project / ".gitignore").write_text("local.txt\n", encoding="utf8")
        for name in (".env", "local.txt"):
            (project / name).write_text("private fixture", encoding="utf8")
        tree, sources, outlines = dev_agent._scan(project)
        self.assertIn("main.py", tree)
        self.assertIn("answer = 42", sources["main.py"])
        self.assertNotIn("private fixture", str((tree, sources, outlines)))
        self.assertTrue(dev_agent._refusal(Path.home().resolve()))
        self.assertIsNone(dev_agent._safe_rel(project, "../outside.py"))
        self.assertEqual(dev_agent._safe_rel(project, "main.py"), "main.py")
        self.assertFalse(dev_agent._syntax_error("main.py", sources["main.py"]))
        self.assertTrue(dev_agent._syntax_error("main.py", "if True"))
        self.assertTrue(dev_agent._syntax_error("settings.json", "{"))
        with patch.object(dev_agent, "_job_snapshot", return_value={}):
            self.assertIn("has not worked", dev_agent.dev_agent({"mode": "status"}))

    def test_weather_failure_is_not_a_forecast(self):
        with patch("core.cloud.forecast_days", side_effect=TimeoutError("network timeout")), \
             patch.object(weather_report, "remember_asked") as remember:
            result = weather_report.weather_action({"city": "Oslo"})
        self.assertIn("status=failed", result)
        self.assertIn("network timeout", result)
        self.assertFalse(outcome.verified(result))
        remember.assert_not_called()


class Inline(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(memory,"MEMORY_PATH",self.root/"facts.json"))
        self.enterContext(patch.object(files, "_SAFE_ROOTS", [self.root]))
        self.enterContext(patch.object(undo,"_stack",[]))
        self.enterContext(patch.object(confirm, "_confirmations_on", return_value=True))
        self.enterContext(patch.multiple(confirm,_pending=None,_show_cb=Mock(),_hide_cb=None,_log_cb=None))
        self.live = object.__new__(JarvisLive)
        self.live.ui = Mock(muted=True)
        self.live.session = None
        self.live._tool_catalog = lambda: []
        self.live._action_registry = self.live._plugin_registry = Mock()
        self.live._action_registry.scheduling.return_value = None

    async def call(self,name,**kwargs):
        reply = await self.live._execute_tool(FunctionCall("id",name,kwargs))
        return reply.response["result"]

    async def test_monitor_crud(self):
        for topic in ["تعلیم","موسم","Science news","Science experiments"]:
            await self.call("manage_monitor",action="add",topic=topic)
        self.assertEqual(len(monitor.list_monitors()),4)
        self.assertIn("Multiple",await self.call("manage_monitor",action="remove",topic="Science"))
        await self.call("manage_monitor",action="remove",topic="تعلیم")
        listed = await self.call("manage_monitor",action="list")
        self.assertNotIn("تعلیم",listed)
        self.assertIn("موسم",listed)

    async def test_memory_consent_and_recall(self):
        done = threading.Event()
        self.live.ui.write_log.side_effect = lambda text: done.set() if text.startswith("status=done action=save_memory ") and outcome.verified(text) else None
        args = dict(key="topic",value="Decision trees",category="notes")
        self.assertIn("CONFIRMATION_PENDING",await self.call("save_memory",**args))
        confirm.resolve(False)
        self.assertFalse(memory.MEMORY_PATH.exists())
        await self.call("save_memory",**args)
        confirm.resolve(True)
        self.assertTrue(await asyncio.to_thread(done.wait,3))
        reply=await self.call("recall_memory",query="topic")
        self.assertIn("Decision trees",reply)
        self.assertTrue(outcome.verified(reply))

    async def test_operator_undo_confirmation(self):
        path=self.root/"note.txt"
        files.create_file(str(self.root),path.name,"notebook")
        self.assertIn("note.txt",await self.call("undo",action="list"))
        self.assertIn("CONFIRMATION_PENDING",await self.call("undo",action="undo"))
        confirm.resolve(False)
        self.assertTrue(path.exists())
        await self.call("undo",action="undo")
        confirm.resolve(True)
        for _ in range(100):
            if not path.exists():
                break
            await asyncio.sleep(.02)
        self.assertFalse(path.exists())

    async def test_quit_confirmation(self):
        self.assertIn("CONFIRMATION_PENDING",await self.call("shutdown_jarvis"))
        confirm.resolve(False)
        self.live.ui.request_quit.assert_not_called()
        await self.call("shutdown_jarvis")
        confirm.resolve(True)
        for _ in range(100):
            if self.live.ui.request_quit.called:
                break
            await asyncio.sleep(.02)
        self.live.ui.request_quit.assert_called_once()


if __name__=="__main__":
    unittest.main()
