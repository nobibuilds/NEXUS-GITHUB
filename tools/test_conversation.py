"""Phase 3 regressions. All provider traffic and mic input here are fixtures."""
import asyncio
from pathlib import Path
import sys
import threading
import time
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import JarvisLive, _provider_error
from core import conversation_style, inputlock
from core.tool_validation import validate_call
from providers.base import FunctionCall
from providers.engine_pipeline import PipelineEngine, _parse_prompt_call
from providers.llm_openai import _ToolCallBuffer


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("memory.memory_manager.MEMORY_PATH", Path(folder) / "memory.json"))
        self.live = object.__new__(JarvisLive)
        self.live.ui = Mock(muted=False)
        self.live._tool_catalog = lambda: []
        self.live._action_registry = self.live._plugin_registry = Mock()
        self.live._action_registry.scheduling.return_value = None

    async def test_schema_blocks_before_handler(self):
        catalog = [{"name": "go", "parameters": {"type": "OBJECT", "properties": {
            "items": {"type": "ARRAY", "items": {"type": "INTEGER"}}}, "required": ["items"]}}]
        self.assertIn("integer", validate_call(catalog, "go", {"items": [True]}))
        self.assertEqual("", validate_call(catalog, "go", {"items": [2]}))
        r = await self.live._execute_tool(FunctionCall("a", "save_memory", {"key": "x"}))
        self.assertIn("required", r.response["result"])
        self.live._action_registry.run.assert_not_called()

    async def test_real_read_only_tool(self):
        r = await self.live._execute_tool(FunctionCall("b", "system_status", {}))
        self.assertIn("cpu", r.response["result"].lower())
        self.assertEqual(r.id, "b")

    async def test_empty_or_invalid_native_call_never_becomes_action(self):
        for raw in ["", "{", "false", "[]", 'noise {"target":"x"}']:
            stream = _ToolCallBuffer()
            stream.feed([{"index": 0, "id": "c", "function": {"name": "undo", "arguments": raw}}])
            call, = stream.drain()
            response = await self.live._execute_tool(call)
            self.assertIn("unknown tool", response.response["result"])
        call = _parse_prompt_call('{"tool":"undo","args":false}', {"undo"})
        self.assertNotEqual(call.name, "undo")

    async def test_capture_mute_wake_and_playback_gates(self):
        import numpy as np
        live = self.live
        live._wake_enabled = True
        live._vl = Mock()
        live._vl.capture_busy.return_value = False
        live._on_mic_result = Mock()
        def capture():
            live._accept_block(np.zeros(320, dtype=np.int16), time.monotonic(), live._capture_epoch)
        live._awake = False
        capture()
        live._awake = True
        live.ui.muted = True
        capture()
        live.ui.muted = False
        live._is_speaking = True
        capture()
        live._is_speaking = False
        live._on_mic_result.assert_not_called()
        capture()
        live._on_mic_result.assert_called_once()
    async def test_push_to_talk_finishes_after_audio(self):
        live = self.live
        for pipeline in (False, True):
            live._release_turn()
            live.out_queue = asyncio.Queue()
            live._engine = AsyncMock() if pipeline else None
            live.session = AsyncMock()
            live.out_queue.put_nowait({"data": bytes(100), "microphone": True})
            live.out_queue.put_nowait({"end": True})
            with patch.object(inputlock, "held", return_value=False):
                task = asyncio.create_task(live._send_realtime())
                await asyncio.sleep(.01)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertIn("audio", live.session.send_realtime_input.await_args_list[0].kwargs)
            if pipeline:
                live._engine.flush_microphone.assert_awaited_once_with(16000)
            else:
                self.assertEqual(live.session.send_realtime_input.await_args.kwargs, {"audio_stream_end": True})

    async def test_default_microphone_failure_retries_without_reconnecting(self):
        live = self.live
        live._capture_microphone = AsyncMock(side_effect=[OSError("disconnected"), asyncio.CancelledError()])
        with patch("main.asyncio.sleep", new_callable=AsyncMock) as delay:
            with self.assertRaises(asyncio.CancelledError):
                await live._listen_audio()
        delay.assert_awaited_once_with(15)
        self.assertEqual(live._capture_microphone.await_count, 2)
        self.assertIn("Text input", live.ui.write_log.call_args.args[0])

    def test_nested_provider_error_retains_rate_limit(self):
        err = ExceptionGroup("session", [ExceptionGroup("receive", [RuntimeError("429 quota")])])
        self.assertIn("429 quota", _provider_error(err))

    async def test_memory_refused_without_confirmation_ui(self):
        with patch("core.confirm._confirmations_on", return_value=True), patch("core.confirm._show_cb", None):
            response = await self.live._execute_tool(FunctionCall(
                "d", "save_memory", {"category": "notes", "key": "test", "value": "example"}))
        self.assertIn("status=failed", response.response["result"])
        self.assertFalse(response.response["silent"])

    async def test_memory_immediate_result_matches_storage(self):
        from memory import memory_manager
        call = FunctionCall("m", "save_memory", {"category": "notes", "key": "example", "value": "private note"})
        with patch("core.confirm._confirmations_on", return_value=False):
            response = await self.live._execute_tool(call)
            result = response.response["result"]
            self.assertTrue(result.startswith("status=done action=save_memory verified=true"), result)
            self.assertNotIn("private note", result)
            self.assertEqual(memory_manager.load_memory()["notes"]["example"]["value"], "private note")
            with patch.object(memory_manager, "remember", side_effect=OSError("read-back failed")):
                response = await self.live._execute_tool(FunctionCall(
                    "m2", "save_memory", {"category": "notes", "key": "other", "value": "second"}))
                self.assertIn("status=failed", response.response["result"])

    async def test_memory_requires_explicit_approval(self):
        from core import confirm
        event = threading.Event()
        with (
            patch.object(confirm, "_confirmations_on", return_value=True),
            patch.object(confirm, "_pending", None),
            patch.object(confirm, "_show_cb", Mock()),
            patch.object(confirm, "_hide_cb", None),
            patch("memory.memory_manager.remember") as save,
        ):
            save.side_effect = lambda *args: event.set() or "Saved"
            call = FunctionCall("m", "save_memory", {"category": "goals", "key": "goal", "value": "Read"})
            response = await self.live._execute_tool(call)
            self.assertTrue(response.response["result"].startswith("status=ask "))
            self.assertIn("CONFIRMATION_PENDING", response.response["result"])
            confirm.resolve(False)
            save.assert_not_called()
            await self.live._execute_tool(call)
            confirm.resolve(True)
            self.assertTrue(event.wait(2))
            save.assert_called_once_with("goal", "Read", "goals")

    def test_history_and_preferences(self):
        engine = PipelineEngine(SimpleNamespace(caps={}), history_chars=200)
        engine._history.extend({"role": "user", "content": str(i)*8} for i in range(100))
        messages = engine._trimmed()
        self.assertLess(len(engine._history), 10)
        self.assertEqual(messages[-1]["content"], "99"*8)
        engine._history.append({"role": "user", "content": "x"*300})
        self.assertEqual(engine._trimmed(), [{"role": "user", "content": "x"*300}])
        with patch.object(conversation_style, "load_api_keys", return_value={
                "conversation_style": "Friendly", "conversation_language": "Urdu"}):
            self.assertIn("Urdu", conversation_style.instruction())
            self.assertIn("warmly", conversation_style.instruction())


if __name__ == "__main__":
    unittest.main()
