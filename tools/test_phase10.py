"""Phase 10. Temporary files, in-memory audio and a loopback-only HTTP server."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch

from actions import browser_control, code_helper, screen_processor
from core import desktop_session, outcome, permissions, privacy, sensors
from core.routines.engine import RoutineEngine
from core.tasks import TaskEngine
from main import JarvisLive, _provider_error
from memory import config_manager as cfg, history
from providers.llm_openai import OpenAICompatLLM


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "api_keys.json"
        self.enterContext(patch.multiple(cfg, CONFIG_DIR=self.root, CONFIG_FILE=self.path))

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_migrate_reopen_and_move_provider(self):
        token = "example-key-for-unit-tests"
        self.path.write_text(json.dumps({"gemini_api_key": token, "providers": {"creds": {
            "old": {"catalog": "service", "api_key": token}}}}))
        self.assertTrue(cfg.migrate_credentials())
        self.assertFalse(cfg.migrate_credentials())
        cfg.save_providers(mode="pipeline")
        self.assertNotIn(token, self.path.read_text())
        with patch.object(privacy.secretstore, "_opened", {}):
            self.assertEqual(cfg.get_provider_config("old@service")["api_key"], token)
            self.assertEqual(cfg.get_gemini_key(), token)
        self.assertNotIn(token, privacy.redact("failure " + token))

    @unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
    def test_failed_sealing_does_not_write(self):
        cfg.update_config(local_only=True)
        before = self.path.read_bytes()
        with patch.object(privacy.secretstore, "protect", side_effect=lambda value, name: value):
            with self.assertRaises(RuntimeError):
                cfg.save_api_keys("example-key-for-unit-tests")
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_unreadable_setting_preserved(self):
        old = '{"gemini_api_key":"dpapi1:broken"}'
        self.path.write_text(old)
        with self.assertRaises(RuntimeError):
            cfg.update_config(local_only=True)
        self.assertEqual(self.path.read_text(), old)

    def test_redaction(self):
        detail = _provider_error(ValueError("429 key=example123&token=another Authorization: Bearer sample"))
        self.assertIn("429", detail)
        for exposed in ("example123", "another", "sample"):
            self.assertNotIn(exposed, detail)

    def test_malformed_schedule(self):
        for raw in ("{", '["bad"]', '{"routines":[null]}', '{"routines":[{"id":"a","trigger":{}}]}'):
            self.path.write_text(raw)
            with self.assertRaises(ValueError):
                RoutineEngine(self.path, Mock(), autostart=False)
            self.assertEqual(self.path.read_text(), raw)

    def test_stop_joins_both_schedulers(self):
        tasks = TaskEngine(self.root/"tasks", self.root/"reports", [])
        with patch("core.routines.engine.traceback.print_exc") as error:
            routines = RoutineEngine(self.root/"schedule.json", object())
            tasks.shutdown(wait=1)
            routines.shutdown()
            error.assert_not_called()
        self.assertFalse(tasks._thread.is_alive())
        self.assertFalse(routines._thread.is_alive())
        with patch.object(tasks.store, "pending") as pending:
            tasks._dispatch()
            pending.assert_not_called()
        tasks.store.create(dict(id="a", status="queued", wrap_up=True, depends_on=["b"]))
        row, = tasks.store.pending()
        self.assertTrue(row["wrap_up"])
        row["depends_on"].clear()
        self.assertEqual(tasks.store.get("a")["depends_on"], ["b"])

    def test_invalid_completed_task_does_not_poison_queue(self):
        path = self.root/"damaged.json"
        raw = '{"id":"damaged","status":"done"}'
        path.write_text(raw)
        engine = TaskEngine(self.root, self.root/"reports", [], autostart=False)
        self.assertEqual(engine.list(), [])
        self.assertEqual(path.read_text(), raw)

    def test_backup_read_blocked(self):
        run = Mock()
        result = permissions.dispatch("file_controller", dict(action="read", path=str(self.root),
                                      name="api_keys.json.broken-1"), None, run)
        self.assertIn("status=failed", result)
        run.assert_not_called()


class AudioAndStorage(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        live = self.live = object.__new__(JarvisLive)
        live.ui = Mock(muted=False)
        live._wake_enabled = False
        live._awake = True
        live._wake_detector = None
        live.set_speaking = Mock()
        live.out_queue = asyncio.Queue()

    async def test_detector_start_failure_and_buffered_audio(self):
        live = self.live
        live.session = AsyncMock()
        live._ensure_wake_detector = Mock(return_value=False)
        with patch("main.wake_is_ready", return_value=True), patch("main.save_wake_word_enabled"), \
                patch("main.inputlock.held", return_value=False):
            live._queue_mic(live.out_queue, b"before")
            self.assertEqual(live.out_queue.qsize(), 1)
            live._ui_wake_toggle(True)
            live.ui.set_state.assert_called_with("SLEEPING")
            live._queue_mic(live.out_queue, b"after")
            self.assertEqual(live.out_queue.qsize(), 1)
            sender = asyncio.create_task(live._send_realtime())
            await asyncio.sleep(0)
            sender.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await sender
            self.assertTrue(live.out_queue.empty())
            live.session.send_realtime_input.assert_not_awaited()

    async def test_muting_releases_stream_and_indicator(self):
        stream = MagicMock(active=True)
        async def mute(_):
            self.assertTrue(sensors.active().get("microphone"))
            self.live.ui.muted = True
        with patch("main.get_input_device", return_value=""), patch("main.audio_devices.resolve", return_value=None), \
                patch("main.sd.InputStream", return_value=stream), patch("main.asyncio.sleep", mute):
            await self.live._capture_microphone()
        stream.__exit__.assert_called_once()
        self.assertNotIn("microphone", sensors.active())

    async def test_no_lan_listener_before_remote_requested(self):
        live = self.live
        live._dashboard = Mock(serve=AsyncMock(), _bind_error="")
        live._remote_requested = asyncio.Event()
        live._process_dashboard_commands = AsyncMock()
        server = asyncio.create_task(live._run_remote())
        await asyncio.sleep(0)
        live._dashboard.serve.assert_not_called()
        live._remote_requested.set()
        await asyncio.wait_for(server, timeout=1)
        live._dashboard.serve.assert_awaited_once()

    async def test_revoke_disconnects_remote_and_discards_buffered_input(self):
        import time
        import httpx
        from dashboard.server import DashboardServer
        live = self.live
        live.session = AsyncMock()
        dashboard = live._dashboard = DashboardServer()
        dashboard._tokens = dict(owner=time.time(), second=time.time())
        ws, mic = AsyncMock(), AsyncMock()
        dashboard._clients[ws] = dashboard._audio_clients[mic] = "second"
        dashboard._command_queue.put_nowait(("second","test"))
        live.out_queue.put_nowait(dict(data=b"audio", microphone=True, remote_token="second"))
        transport = httpx.ASGITransport(app=dashboard.app)
        async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
            reply = await client.post("/api/revoke-devices", headers={"Authorization": "Bearer owner"})
            self.assertEqual(reply.status_code, 200)
        self.assertTrue(dashboard.session_valid("owner"))
        self.assertFalse(dashboard.session_valid("second"))
        ws.close.assert_awaited_once()
        mic.close.assert_awaited_once()
        with patch("main.inputlock.held", return_value=False):
            jobs = [asyncio.create_task(coro) for coro in
                    (live._send_realtime(), live._process_dashboard_commands())]
            await asyncio.sleep(.01)
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
        self.assertTrue(dashboard._command_queue.empty())
        self.assertTrue(live.out_queue.empty())
        live.session.send_client_content.assert_not_called()
        live.session.send_realtime_input.assert_not_called()

    async def test_corrupt_history_is_reported(self):
        with tempfile.TemporaryDirectory() as root, patch.object(history.facts, "MEMORY_PATH", Path(root)/"m"):
            path = Path(root)/"history.db"
            path.write_bytes(b"broken database")
            self.live._session_log = []
            await self.live._record_turn("user", "hello")
            self.assertIn("storage unavailable", self.live.ui.write_log.call_args.args[0])
            self.assertEqual(path.read_bytes(), b"broken database")


class FailureCases(unittest.TestCase):
    def test_screen_analysis_cannot_replace_source(self):
        with tempfile.TemporaryDirectory() as root, patch.object(code_helper, "_take_screenshot", return_value=b"fixture"),                 patch.object(desktop_session, "capture"), patch.object(code_helper.gemini, "call") as provider:
            source = Path(root) / "main.py"
            source.write_text("original")
            provider.return_value = Mock(text="Example:\n```python\npartial\n```")
            result = code_helper._screen_debug_action("Explain", str(source), None)
            self.assertIn("partial", result)
            self.assertEqual(source.read_text(), "original")

    def test_failed_code_save_preserves_source(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "main.py"
            path.write_text("original")
            with self.assertRaises(ValueError):
                code_helper._save_file(path, "")
            with patch("actions.code_helper.os.replace", side_effect=PermissionError), self.assertRaises(OSError):
                code_helper._save_file(path, "edited")
            self.assertEqual(path.read_text(), "original")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_code_exit_status_overrides_output(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "main.py"
            code_helper._save_file(path, "raise SystemExit(3)")
            self.assertIn("status=failed", code_helper._run_file(path, [], 5))
            code_helper._save_file(path, "print('0 errors')")
            self.assertTrue(outcome.verified(code_helper._run_file(path, [], 5)))

    def test_device_failure_releases_probe(self):
        cap = Mock()
        cap.read.side_effect = OSError("unplugged")
        with patch("cv2.VideoCapture", return_value=cap):
            with self.assertRaises(OSError):
                screen_processor._probe_camera(0, 0)
        cap.release.assert_called_once()

    def test_camera_absent_or_missing_dependency(self):
        with patch.object(desktop_session, "capture"), patch.object(screen_processor, "_save_config_key") as save, \
                patch.object(screen_processor, "_probe_camera", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "No usable camera"):
                screen_processor._detect_camera_index()
            save.assert_not_called()
            with patch.object(screen_processor, "_CV2", False):
                with self.assertRaisesRegex(RuntimeError, "OpenCV"):
                    screen_processor._capture_camera()

    def test_browser_worker_stops_and_timeout_cancels(self):
        session = browser_control._BrowserSession("fixture")
        session.start()
        cancelled = threading.Event()

        async def blocked():
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()

        try:
            with self.assertRaises(TimeoutError):
                session.run(blocked(), timeout=.2)
            self.assertTrue(cancelled.wait(1))
        finally:
            session.close()
        self.assertFalse(session._thread.is_alive())
        self.assertTrue(session._loop.is_closed())

    def test_browser_start_failure(self):
        session = browser_control._BrowserSession("fixture")
        session._async_init = AsyncMock(side_effect=ImportError("fixture"))
        with self.assertRaisesRegex(RuntimeError, "startup failed"):
            session.start()
        self.assertFalse(session._thread.is_alive())

    def test_screenshot_no_overwrite_or_revoked_write(self):
        session = browser_control._BrowserSession("fixture")
        page = AsyncMock()
        page.screenshot.return_value = b"fixture"
        session._get_page = AsyncMock(return_value=page)
        with tempfile.TemporaryDirectory() as tmp, patch("actions.file_controller._SAFE_ROOTS", [Path(tmp)]):
            target = Path(tmp)/"test.png"
            with patch.object(desktop_session, "capture", side_effect=[None, PermissionError("revoked")]):
                self.assertIn("status=failed", asyncio.run(session.screenshot(str(target))))
            self.assertFalse(target.exists())
            with patch.object(desktop_session, "capture"):
                self.assertTrue(outcome.verified(asyncio.run(session.screenshot(str(target)))))
                page.screenshot.return_value = b"changed"
                self.assertIn("status=failed", asyncio.run(session.screenshot(str(target))))
            self.assertEqual(target.read_bytes(), b"fixture")

    def test_loopback_provider(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(self.server.code)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"ok"}}]}')

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            worker = threading.Thread(target=http.serve_forever, daemon=True)
            worker.start()
            try:
                client = OpenAICompatLLM(dict(base_url=f"http://127.0.0.1:{http.server_port}/v1", model="fixture"))
                for http.code, expected in [(200, "Answered"), (401, "refused"), (429, "429"), (503, "503")]:
                    ok, msg = client.probe(check_vision=False)
                    self.assertEqual(ok, http.code == 200, msg)
                    self.assertIn(expected, msg)
            finally:
                http.shutdown()
                worker.join(2)
        self.assertFalse(client.probe(check_vision=False)[0])
        with patch.object(client, "complete", side_effect=TimeoutError("timed out")):
            self.assertFalse(client.probe(check_vision=False)[0])


if __name__ == "__main__":
    unittest.main()
