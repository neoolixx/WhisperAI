import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.ai.provider import SYSTEM, create, discover, friendly, generate, prompt
from src.core import clipboard, credentials, selection
from src.core.config import Config, DEFAULT_KEYS, MODES, Problem
from PySide6.QtCore import QRect
from src.ui.notification import anchor
from src.core.hotkeys import Hotkeys, MOD_NOREPEAT, validate


class Preferences(unittest.TestCase):
    def test_secondary_displays(self):
        for area in (QRect(-1280, 120, 1280, 700), QRect(1920, -200, 1600, 860)):
            left, top = anchor(area, 388, 142)
            self.assertTrue(area.contains(QRect(left, top, 388, 142)))
            self.assertEqual(left + 388, area.right() + 1 - 18)
            self.assertEqual(top + 142, area.bottom() + 1 - 18)

    def test_roundtrip_without_keys(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"OPENAI_API_KEY": "not-saved"}):
            path = Path(d) / "settings.json"
            c, first = Config.load(path)
            self.assertTrue(first)
            self.assertFalse(c.history)
            self.assertEqual(c.mode, "Full Answer")
            self.assertEqual(c.duration, 10)
            self.assertEqual(c.keys, DEFAULT_KEYS)
            c.models["OpenAI"] = "my-model"
            c.save(path)
            self.assertNotIn("not-saved", path.read_text())
            self.assertEqual((c, False), Config.load(path))
            path.write_text("broken")
            self.assertTrue(Config.load(path)[1])

    def test_repair(self):
        c = Config(duration=-3, history="false", models={}, provider="unknown", mode=None)
        self.assertFalse(c.history)
        self.assertEqual(c.duration, 10)
        self.assertEqual(c.provider, "Ollama")
        self.assertEqual(c.mode, "Full Answer")

    def test_credentials(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "environment"}):
            with patch.object(credentials, "saved", return_value=""):
                self.assertEqual(credentials.resolve("Gemini"), "environment")
            with patch.object(credentials, "saved", return_value="vault"):
                self.assertEqual(credentials.resolve("Gemini"), "vault")
                self.assertEqual(credentials.resolve("Gemini", {"Gemini": "draft"}), "draft")
                self.assertEqual(credentials.resolve("Gemini", {"Gemini": ""}), "environment")
        self.assertFalse(credentials.resolve("Ollama"))

    def test_hotkeys(self):
        codes = validate(DEFAULT_KEYS)
        self.assertEqual(codes["selection"], (2, 13))
        self.assertEqual(codes["clipboard"], (6, 13))
        for key in ("Ctrl+Shift+Return", "Q", "Shift+C", "Ctrl+Ctrl+Space", "F12", "Enter"):
            with self.assertRaises(Problem):
                validate(dict(DEFAULT_KEYS, selection=key))

    def test_hotkeys_registered_only_when_needed(self):
        sink = SimpleNamespace(handle=123, registered={})
        with patch("src.core.hotkeys.user") as api:
            api.RegisterHotKey.return_value = 1
            Hotkeys.apply(sink, DEFAULT_KEYS)
            self.assertEqual(len(sink.registered), 3)
            self.assertTrue(all(c.args[2] & MOD_NOREPEAT for c in api.RegisterHotKey.call_args_list))
            Hotkeys.apply(sink, DEFAULT_KEYS, popup=True)
            self.assertEqual(len(sink.registered), 5)
            Hotkeys.apply(sink, DEFAULT_KEYS, enabled=False)
            self.assertEqual(len(sink.registered), 0)
            self.assertEqual(api.UnregisterHotKey.call_count, 5)
            api.RegisterHotKey.return_value = 0
            self.assertIn("Ctrl+Enter", Hotkeys.apply(sink, DEFAULT_KEYS))


class Privacy(unittest.TestCase):
    def test_password_and_focus_change(self):
        with patch.object(selection.win32gui, "GetForegroundWindow", return_value=123):
            for node, hwnd in ((Mock(CurrentIsPassword=True), 123),
                               (Mock(CurrentIsPassword=False), 456), (None, 123)):
                with self.assertRaises(Problem):
                    selection._verify(node, hwnd)

    def test_clipboard_is_stable_and_nonempty(self):
        with patch.object(clipboard, "clip") as clip:
            clip.GetClipboardSequenceNumber.return_value = 4
            with self.assertRaises(Problem):
                clipboard.read_text(3)
            clip.GetClipboardData.assert_not_called()
            clip.GetClipboardData.return_value = "  "
            with self.assertRaises(Problem):
                clipboard.read_text(4)
            clip.GetClipboardData.return_value = "valid"
            self.assertEqual("valid", clipboard.read_text(4))
            self.assertEqual(clip.CloseClipboard.call_count, 3)

    def test_unsupported_clipboard_not_replaced(self):
        with patch.object(clipboard, "clip") as clip:
            clip.EnumClipboardFormats.return_value = 2  # CF_BITMAP
            with self.assertRaises(Problem):
                clipboard.snapshot()
            clip.EmptyClipboard.assert_not_called()

    def test_vscode_rejects_whole_line_copy(self):
        self.assertFalse(clipboard.selected_in_code(b""))
        for empty in (True, False, None):
            value = json.dumps({"version": 1, "isFromEmptySelection": empty}).encode("utf-16-le")
            data = "vscode-editor-data".encode("utf-16-le") + (len(value)//2).to_bytes(4, "little") + value
            self.assertEqual(clipboard.selected_in_code(data), empty is False)
            self.assertFalse(clipboard.selected_in_code(data[:-2]))

    def test_errors_never_echo_payload(self):
        for code in (400, 401, 403, 404, 408, 413, 422, 429, 500, 503, 504, None):
            exc = Exception("private text")
            exc.status_code = code
            self.assertNotIn("private text", friendly(exc, "Gemini"))
        self.assertIn("timed out", friendly(TimeoutError(), "OpenAI"))
        self.assertIn("Ollama", friendly(ConnectionError(), "Ollama"))
        self.assertIn("limit", friendly(type("Limited", (Exception,), {"code": 429})(), "OpenAI"))


class Providers(unittest.IsolatedAsyncioTestCase):
    def test_modes(self):
        prompts = {prompt(Config(mode=m, language="Korean")) for m in MODES}
        self.assertEqual(len(prompts), 5)
        self.assertTrue(all(x.startswith(SYSTEM) for x in prompts))
        self.assertEqual(sum("Korean" in p for p in prompts), 1)

    async def test_missing_configuration(self):
        c = Config(provider="OpenAI")
        c.models["OpenAI"] = ""
        with self.assertRaisesRegex(Problem, "model"):
            await generate(c, "", "hello", None)
        for name in ("OpenAI", "Gemini"):
            with self.assertRaisesRegex(Problem, "API key"):
                await discover(name, "")

    async def test_cloud_clients_construct_and_close_offline(self):
        async with create("OpenAI", "unused").client() as client:
            self.assertTrue(callable(client.responses.create))
        async with create("Gemini", "unused").client() as client:
            self.assertTrue(callable(client.models.generate_content_stream))

    async def test_local_rejects_cloud(self):
        import httpx
        from src.ai.ollama_provider import reject_remote
        response = httpx.Response(200, request=httpx.Request("POST", "http://127.0.0.1/api/show"),
                                  json={"remote_model": "remote"})
        with self.assertRaisesRegex(Problem, "local"):
            await reject_remote(response)
        with self.assertRaisesRegex(Problem, "local"):
            async for _ in create("Ollama", "").stream("model:cloud", "", ""):
                self.fail("Unexpected stream")

    async def test_cancel(self):
        from src.core.jobs import Job
        import threading
        entered, left = threading.Event(), threading.Event()

        async def blocking(emit):
            entered.set()
            try:
                await asyncio.sleep(30)
            finally:
                left.set()

        job = Job("Ollama", blocking)
        job.start()
        self.assertTrue(entered.wait(2))
        job.cancel()
        self.assertTrue(left.wait(2))


if __name__ == "__main__":
    unittest.main()
