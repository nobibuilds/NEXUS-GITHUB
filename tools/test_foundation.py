"""Offline regression checks for the Windows foundation. Uses temporary storage."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.tasks.store import TaskStore
from dashboard.server import DashboardServer
from gui.lock_screen import _filled
from gui.theme import _read_full_config
from memory import config_manager as config, memory_manager as memory
import httpx


class FoundationTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.enterContext(patch.object(config, "CONFIG_DIR", self.root))
        self.enterContext(patch.object(config, "CONFIG_FILE", self.root / "settings.json"))
        self.enterContext(patch.object(memory, "MEMORY_PATH", self.root / "memory.json"))

    def test_settings_recover_without_losing_original(self):
        config.CONFIG_FILE.write_text("[]")
        self.assertEqual(_read_full_config(), {})
        config.save_api_keys("test-key")
        self.assertEqual(config.get_gemini_key(), "test-key")
        self.assertEqual(next(self.root.glob("*.broken-*")).read_text(), "[]")
        self.assertEqual(_filled("{missing}", {"other": "x"}), "{missing}")

    def test_concurrent_memory_and_session(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda i: memory.remember(str(i), str(i)), range(25)))
        memory.save_session_summary("test")
        self.assertEqual(memory.pop_last_session()["summary"], "test")
        self.assertIsNone(memory.pop_last_session())
        self.assertEqual(len(memory.load_memory()["notes"]), 25)
        memory.forget("0")
        self.assertEqual(len(memory.load_memory()["notes"]), 24)

    def test_task_commit_and_reload(self):
        store = TaskStore(self.root)
        store.create({"id": "task1", "status": "queued"})
        with patch("core.tasks.store.write_json", side_effect=OSError):
            with self.assertRaises(OSError):
                store.update("task1", status="done")
        self.assertEqual(store.get("task1")["status"], "queued")
        store.save_turns("task1", ["round"], "sq1")
        self.assertEqual(TaskStore(self.root).load_turns("task1", "sq1"), ["round"])
        with self.assertRaises(ValueError):
            store.workdir("CON")
        (self.root / "wrong.json").write_text('{"id":"different"}')
        self.assertIsNone(TaskStore(self.root).get("different"))

    def test_shipped_tools_and_profiles(self):
        from core.action_loader import discover_actions
        from core.plugin_loader import discover_plugins
        from core.tasks.agents import load
        from core.tasks.tools import TaskTools
        from main import TOOL_DECLARATIONS

        source = Path(__file__).resolve().parents[1]
        names = {decl["name"] for decl in TOOL_DECLARATIONS}
        registry = discover_actions(source / "actions", names)
        self.assertEqual(len(names), len(TOOL_DECLARATIONS))
        self.assertTrue(all(record.valid for record in registry._all_records))
        self.assertTrue({"file_processor", "window_control"} <= registry.names())
        self.assertNotIn("phone_notifications", registry.names())
        self.assertNotIn("send_message", registry.names())
        self.assertTrue(names.isdisjoint(registry.names()))
        plugins = discover_plugins(self.root / "plugins", names | registry.names())
        self.assertFalse(plugins._all_records)
        profiles = load([source / "agents"])
        self.assertTrue({"general", "researcher"} <= set(profiles))
        for profile in profiles.values():
            tools = TaskTools(self.root, profile.tools)
            self.assertEqual(set(tools.names), {t["name"] for t in tools.declarations()})
        tools = TaskTools(self.root, ["write_file", "file_processor"])
        tools.execute("write_file", {"path": "local.txt", "content": "smoke"})
        self.assertEqual((self.root / "files/local.txt").read_text(), "smoke")

    def test_document_formats_and_confirmation(self):
        from actions.file_processor import file_processor
        from core import confirm
        from PIL import Image
        from pypdf import PdfWriter
        import tarfile

        def process(path, action):
            return file_processor({"file_path": str(path), "action": action})

        xml = self.root / "example.xml"
        xml.write_text("<root><child/></root>")
        self.assertIn("Valid XML", process(xml, "validate"))
        process(xml, "format")
        self.assertTrue((self.root / "example_formatted.xml").is_file())
        png = self.root / "example.png"
        Image.new("RGB", (10, 20)).save(png)
        self.assertIn("10", process(png, "info"))
        pdf = self.root / "blank.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=10, height=20)
        writer.write(str(pdf))
        with patch.dict(sys.modules, {"pdfplumber": None}):
            self.assertIn("Could not extract text", process(pdf, "extract_text"))
        archive = self.root / "bundle.tar"
        with tarfile.open(archive, "w") as out:
            out.add(xml, arcname="sample.xml")
        process(archive, "extract")
        self.assertEqual((self.root / "bundle/sample.xml").read_bytes(), xml.read_bytes())
        script = self.root / "sample.py"
        script.write_text("print('sample')")
        with patch.object(confirm, "_confirmations_on", return_value=True), patch.object(confirm, "_show_cb", None):
            self.assertIn("have not done it", process(script, "run"))

    def test_message_gate_preserves_pending_action(self):
        from core import confirm
        from unittest.mock import Mock
        send = Mock()
        with patch.object(confirm, "_confirmations_on", return_value=True), patch.object(
                confirm, "_show_cb", Mock()), patch.object(confirm, "_pending", None):
            self.assertIn("CONFIRMATION_PENDING", confirm.request("sample", "fixture", "", send))
            self.assertIn("pending", confirm.request("different", "second", "", Mock()))
            self.assertIn("fixture", confirm.pending_title())
            confirm.resolve(False)
            send.assert_not_called()

    def test_camera_release_on_codec_failure(self):
        import threading
        from unittest.mock import Mock
        from gui.window import MainWindow
        capture = Mock()
        capture.isOpened.return_value = True
        capture.read.return_value = (True, object())
        with patch("cv2.VideoCapture", return_value=capture), patch("cv2.imencode", side_effect=ValueError):
            MainWindow._capture_frames(Mock(_cam_pending=threading.Event()), threading.Event())
        capture.release.assert_called_once()

    def test_cloud_manifest_imports_in_isolation(self):
        import shutil
        import subprocess
        from core import cloud
        for rel in cloud.MANIFEST:
            dest = self.root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cloud.BASE_DIR / rel, dest)
        subprocess.run([sys.executable, "-c", cloud._IMPORT_CHECK_CODE, *cloud.IMPORT_CHECK],
                       cwd=self.root, check=True, timeout=30)

    def test_dashboard_files_and_transport(self):
        dashboard = DashboardServer()
        self.assertTrue(dashboard._ssl_enabled())
        config.CONFIG_FILE.write_text('{"dashboard_https":false}')
        self.assertFalse(dashboard._ssl_enabled())
        dashboard._uploads_dir = self.root
        dashboard._tokens["fixture"] = time.time()

        async def check():
            transport = httpx.ASGITransport(app=dashboard.app)
            async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
                self.assertEqual((await client.get("/api/files")).status_code, 401)
                client.headers["authorization"] = "Bearer fixture"
                for payload, name in [(b"first", "note.txt"), (b"second", "note_1.txt")]:
                    upload = await client.post("/api/upload", files={"file": ("note.txt", payload)})
                    self.assertEqual(upload.json()["name"], name)
                    download = await client.get("/uploads/" + name, params={"token": "fixture"})
                    self.assertEqual(download.content, payload)
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
