"""Independent checks using temporary files and an isolated browser page."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import sys
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from actions import browser_control, computer_control, computer_settings, file_controller
from actions import image_objects, project_workspace, screen_processor, open_app
from actions.system_monitor import get_system_status
from core import desktop_session as session
from PIL import Image


class DesktopTests(unittest.TestCase):
    def tearDown(self):
        session.resume()
        for kind in ("screen", "camera"):
            session.grant(kind, False)

    def test_contention_and_stop(self):
        entered, release = threading.Event(), threading.Event()
        def first():
            entered.set()
            release.wait(4)
            session.check()
        with ThreadPoolExecutor() as pool:
            job = pool.submit(session.run, "computer_control", first, print)
            self.assertTrue(entered.wait(2))
            self.assertIn("failed", session.run("window_control", self.fail, print))
            session.stop()
            session.resume()
            release.set()
            self.assertIn("failed", job.result())

    def test_capture_permissions(self):
        for read in (screen_processor._capture_screen, screen_processor._capture_camera):
            with self.assertRaises(PermissionError):
                read()
        session.grant("screen", True)
        session.capture("screen")
        session.stop()
        with self.assertRaises(RuntimeError):
            session.capture("screen")

    def test_camera_frame(self):
        import numpy as np
        session.grant("camera", True)
        camera = Mock()
        camera.read.return_value = True, np.zeros((160, 240, 3), dtype=np.uint8)
        with patch.object(screen_processor, "_get_camera_index", return_value=0), patch.object(screen_processor.cv2, "VideoCapture", return_value=camera):
            data, mime = screen_processor._capture_camera()
        self.assertEqual(mime, "image/jpeg")
        self.assertTrue(data.startswith(bytes.fromhex("ffd8")))
        camera.release.assert_called_once()

    def test_files_detector_and_workflow(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(file_controller, "_SAFE_ROOTS", [Path(tmp)]):
            root = Path(tmp)
            file_controller.create_folder(tmp, "src")
            file_controller.create_file(str(root/"src"), "main.py", "print(42)")
            self.assertIn("print(42)", file_controller.read_file(str(root/"src"), "main.py"))
            with patch("actions.project_workspace.subprocess.Popen") as launch:
                result = project_workspace.project_workspace({"project":tmp, "entry":"src/main.py"})
                self.assertIn("print(42)", result)
                if launch.called:
                    self.assertIn(str(root/"src"/"main.py"), launch.call_args.args[0])
            self.assertIn("failed", project_workspace.project_workspace({"project":tmp, "entry":"../outside.py"}))
            from docx import Document
            result = file_controller.create_file(tmp, "notes.docx", "First paragraph")
            self.assertIn("verified=true", result)
            self.assertEqual(Document(root/"notes.docx").paragraphs[0].text, "First paragraph")
            image = root/"blank.png"
            Image.new("RGB", (160, 256)).save(image)
            self.assertIn("0 candidate", image_objects.detect({"path":str(image)}))

    def test_mouse_keyboard_and_media_dispatch(self):
        with patch.object(computer_control, "pyautogui") as gui, patch.object(computer_control, "_require_pyautogui"):
            computer_control._click(20, 30)
            gui.click.assert_called_once_with(20, 30, button="left", clicks=1)
            computer_control._type("hello", 0)
            gui.typewrite.assert_called_once_with("hello", interval=0)
        with patch.object(computer_settings, "pyautogui") as gui:
            computer_settings.media_play_pause()
            gui.press.assert_called_once_with("playpause")

    @unittest.skipUnless(sys.platform == "win32", "Windows foreground verification")
    def test_calculator_hidden_process_requires_a_real_window(self):
        with patch.object(open_app, "_calculator_window", side_effect=[None, 42, 42]), \
             patch.object(open_app.subprocess, "Popen") as launch, \
             patch.object(open_app.appidentity, "raise_hwnd"), \
             patch("core.screenact._front_hwnd", return_value=42), \
             patch("win32gui.IsWindowVisible", return_value=True), \
             patch("core.screenact._iconic", return_value=False), \
             patch("core.screenact._stays_cloaked", return_value=False):
            result = open_app.open_app({"app_name": "Calculator"})
            self.assertIn("verified=true", result)
            launch.assert_called_once()
            self.assertEqual(Path(launch.call_args.args[0][0]).name, "calc.exe")

    @unittest.skipUnless(sys.platform == "win32", "Windows foreground verification")
    def test_calculator_rejects_cloaked_or_background_windows(self):
        for front, hidden in [(42, True), (66, False)]:
            with patch.object(open_app, "_calculator_window", return_value=42), \
                 patch.object(open_app, "_LAUNCH_TIMEOUT", 0.1), \
                 patch.object(open_app.subprocess, "Popen") as launch, \
                 patch.object(open_app.appidentity, "raise_hwnd", return_value=True), \
                 patch("core.screenact._front_hwnd", return_value=front), \
                 patch("win32gui.IsWindowVisible", return_value=True), \
                 patch("core.screenact._iconic", return_value=False), \
                 patch("core.screenact._stays_cloaked", return_value=hidden):
                self.assertIn("status=unverified", open_app.open_app({"app_name": "calc"}))
                launch.assert_not_called()

    def test_launch_requires_process_evidence(self):
        app = Mock(label="fixture editor")
        with patch.dict(open_app._LAUNCHERS, {open_app._SYSTEM: lambda name: True}), patch.object(
                open_app.appidentity, "wait_for_launch", side_effect=[app, None]):
            self.assertIn("verified=true", open_app._launch_and_verify(None,"editor","editor",set()))
            self.assertIn("status=unverified", open_app._launch_and_verify(None,"editor","editor",set()))

    def test_volume_and_brightness_mismatch(self):
        for setting in ("volume", "brightness"):
            with self.subTest(setting=setting), patch.object(computer_settings, setting+"_get", return_value=50), patch.object(
                    computer_settings, setting+"_set"), patch.object(computer_settings, "push_undo"):
                result = computer_settings.computer_settings({"action":setting+"_set","value":70})
                self.assertIn("status=failed", result)

    def test_workflow_verification_gate(self):
        from actions import desktop_workflow
        from actions.window_control import TOOL
        player = Mock()
        player.tool_catalog.return_value = [TOOL]
        steps = {"steps": [{"tool":"window_control","arguments":{"action":"focus","app":"fixture"}}] * 3}
        player.run_tool.side_effect = ["status=done verified=true", "status=unverified"]
        report = desktop_workflow.execute(steps, player)
        self.assertIn("2. window_control: status=unverified", report)
        self.assertEqual(player.run_tool.call_count, 2)

    def test_resource_monitor(self):
        self.assertIn("cpu_percent", get_system_status())

    def test_browser(self):
        async def exercise():
            from playwright.async_api import async_playwright
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(channel="chrome", headless=True)
                page = await browser.new_page()
                await page.set_content("<button onclick='document.body.innerText=42'>Calculate</button>")
                adapter = object.__new__(browser_control._BrowserSession)
                adapter._get_page = AsyncMock(return_value=page)
                await page.evaluate("document.body.insertAdjacentHTML('afterbegin', '<input maxlength=4>')")
                self.assertIn("verified=true", await adapter.type_text("input", "test"))
                self.assertIn("status=unverified", await adapter.type_text("input", "too long"))
                await adapter.click(selector="button")
                self.assertIn("42", await adapter.get_text())
                await browser.close()
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
