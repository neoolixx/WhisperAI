"""Opt-in Windows integration tests. Use a dedicated desktop, not while typing."""
import os
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import win32api
import win32clipboard
import win32con
import win32gui
import win32process
from PySide6.QtCore import QEventLoop, QTimer, QUrl, QMimeData
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget, QVBoxLayout

import main
from src.core import credentials, windows
from src.core import clipboard
from src.core.config import Config, Problem
from src.core.history import History
from src.ui.theme import font
from src.ai.research import Source


def wait_for(condition, seconds=5):
    until = time.monotonic() + seconds
    while not condition():
        if time.monotonic() >= until:
            return False
        loop = QEventLoop()
        QTimer.singleShot(30, loop.quit)
        loop.exec()
    return True


def chord(hwnd, *keys):
    if win32gui.GetForegroundWindow() != hwnd:
        raise AssertionError("Test window does not have focus")
    for key in keys:
        win32api.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        win32api.keybd_event(key, 0, win32con.KEYEVENTF_KEYUP, 0)


@contextmanager
def test_clipboard(hwnd):
    try:
        with clipboard.opened():
            previous = clipboard.snapshot()
    except Problem:
        # Never replace clipboard formats that cannot be safely restored.
        print("Using isolated Qt text storage for clipboard assertions.")
        memory = QMimeData()
        with (patch.object(QApplication, "clipboard", return_value=memory),
              patch.object(clipboard, "read_text", side_effect=lambda *args: memory.text())):
            yield memory
        return
    try:
        yield QApplication.clipboard()
    finally:
        with clipboard.opened(hwnd):
            clipboard.restore(previous)


@unittest.skipUnless(os.getenv("WHISPER_DESKTOP_TEST") == "1", "opt in on Windows")
class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setFont(font())

    def test_credential_roundtrip(self):
        import uuid
        name = "test-" + uuid.uuid4().hex
        with patch.dict(credentials.VARIABLES, {name: ()}):
            try:
                self.assertFalse(credentials.saved(name))
                credentials.store(name, "disposable-test-value")
                self.assertEqual(credentials.saved(name), "disposable-test-value")
            finally:
                credentials.store(name, "")
            self.assertFalse(credentials.saved(name))

    def test_single_instance(self):
        lock = windows.acquire()
        self.assertIsNotNone(lock)
        try:
            self.assertIsNone(windows.acquire())
        finally:
            lock.Close()

    def test_private_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = History(Path(tmp) / "answers.bin")
            for i in range(22):
                history.add(f"test content {i}")
            self.assertNotIn(b"test content", history.path.read_bytes())
            self.assertEqual(len(history.read()), 20)
            self.assertEqual(history.read()[0][1], "test content 21")
            history.clear()
            self.assertEqual(history.read(), [])

    def test_popup(self):
        popup = main.Notification()
        self.addCleanup(popup.hide)
        popup.begin()
        popup.finish("A short line.")
        self.assertEqual(popup.remaining, 10000)
        self.assertFalse(popup.expand_button.isVisible())
        for dark in (False, True):
            popup._theme(dark)
            self.assertFalse(popup.grab().isNull())
        self.assertTrue(wait_for(lambda: popup._offset == 0))
        popup._pause()
        self.assertFalse(popup.timer.isActive())
        answer = "0123456789 • Long line\n" * 1500 + "End."
        popup.begin()
        popup.append(answer)
        popup.finish(answer)
        self.assertGreater(popup.remaining, 10000)
        self.assertTrue(popup.expand_button.isVisible())
        before = popup.height()
        popup.expand_button.click()
        self.assertGreater(popup.height(), before)
        self.assertGreater(popup.body.verticalScrollBar().maximum(), 0)
        self.assertEqual(answer, popup.body.toPlainText())
        area = popup.target.availableGeometry()
        self.assertTrue(area.contains(popup.geometry()))
        popup.expand_button.click()
        self.assertFalse(popup.expanded)
        with test_clipboard(int(popup.winId())):
            popup.copy_button.click()
            self.app.processEvents()
            self.assertTrue(clipboard.read_text().replace("\r\n", "\n") == answer)
        popup.close_button.click()
        self.assertTrue(wait_for(lambda: not popup.isVisible()))
        self.assertFalse(popup.answer)

    def test_source_actions(self):
        popup = main.Notification()
        self.addCleanup(popup._hidden)
        links = (Source("Space telescope", "https://science.nasa.gov/mission/webb/"),
                 Source("Space science", "https://www.esa.int/Science_Exploration"))
        focus = win32gui.GetForegroundWindow()
        popup.begin()
        popup.progress("Reading sources…")
        self.assertFalse(popup.sources_button.isVisible())
        popup.finish("**Webb** [1] [2]\n" + "Long answer. " * 54, sources=links)
        self.assertEqual(win32gui.GetForegroundWindow(), focus)
        self.assertTrue(popup.sources_button.isVisible())
        self.assertTrue(popup.body.toPlainText().startswith("Webb [1] [2]"))
        self.assertIn("source:1", popup.body.toHtml())
        popup.sources_button.click()
        self.assertTrue(popup.links[1].isVisible())
        self.assertFalse(popup.links[2].isVisible())
        with patch("src.ui.notification.QDesktopServices.openUrl", return_value=True) as open_url:
            popup.links[1].click()
            open_url.assert_called_once_with(QUrl(links[1].url))
            popup.body.anchorClicked.emit(QUrl("source:1"))
            open_url.assert_called_with(QUrl(links[0].url))
            popup.body.anchorClicked.emit(QUrl("file:///C:/test"))
            popup.body.anchorClicked.emit(QUrl("source:71"))
            self.assertEqual(open_url.call_count, 2)
        popup.expand_button.click()
        self.app.processEvents()
        self.assertTrue(popup.target.availableGeometry().contains(popup.geometry()))
        popup._hidden()
        self.assertFalse(popup.sources)
        self.assertFalse(popup.rail.tick.isActive())
        self.assertFalse(popup.mark.tick.isActive())

    def test_real_app(self):
        model = os.environ["WHISPER_TEST_MODEL"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            save = Config.save
            with (patch.object(Config, "load", return_value=(Config(provider="Ollama"), True)),
                  patch.object(Config, "save", lambda c: save(c, path / "config.json")),
                  patch.object(main, "History", lambda: History(path / "history.bin"))):
                ctrl = main.Controller()
                self.addCleanup(ctrl.stop)
                self.assertTrue(wait_for(lambda: ctrl.dialog and not ctrl.dialog.job and
                                         ctrl.dialog.model.count(), 15), ctrl.dialog and ctrl.dialog.info.text())
                dlg = ctrl.dialog
                self.assertGreaterEqual(dlg.model.findText(model), 0)
                dlg.provider.setCurrentText("Gemini")
                self.assertTrue(dlg.secret.isVisible())
                dlg.provider.setCurrentText("OpenAI")
                self.assertTrue(dlg.secret.isVisible())
                dlg.provider.setCurrentText("Ollama")
                dlg.model.setCurrentText(model)
                dlg.keys["clipboard"].setText("Ctrl+Alt+V")
                dlg.save.click()
                self.assertTrue(wait_for(lambda: not ctrl.dialog or not dlg.job, 100))
                if ctrl.dialog:
                    self.fail(dlg.info.text())
                self.assertEqual(ctrl.config.model, model)
                self.assertTrue(ctrl.tray.isVisible())
                ctrl.tray.populate()
                search = next(item.menu() for item in ctrl.tray.menu.actions() if item.text() == "Web search")
                search.actions()[1].trigger()
                self.assertEqual(ctrl.config.web_search, "Auto")
                search.actions()[0].trigger()
                self.assertEqual(ctrl.config.web_search, "Off")
                ctrl.tray.menu.actions()[1].menu().actions()[0].trigger()
                self.assertEqual(ctrl.config.mode, "Quick Answer")
                ctrl.enable(False)
                self.assertFalse(ctrl.keys.registered)
                ctrl.enable(True)
                self.assertEqual(len(ctrl.keys.registered), 3)
                self.assertFalse(ctrl.last_conflicts)
                field = QLineEdit("What is 19 plus 23?")
                window = QWidget()
                QVBoxLayout(window).addWidget(field)
                window.setWindowTitle("WhisperAI input test")
                window.show()
                self.addCleanup(window.close)
                window.activateWindow()
                field.setFocus()
                field.selectAll()
                hwnd = int(window.winId())
                if not wait_for(lambda: win32gui.GetForegroundWindow() == hwnd, .4):
                    win32gui.SetForegroundWindow(hwnd)
                self.assertTrue(wait_for(lambda: win32gui.GetForegroundWindow() == hwnd))
                seq = win32clipboard.GetClipboardSequenceNumber()
                hotkey = (17, 13) if ctrl.config.keys["selection"] == "Ctrl+Enter" else (17, 18, 13)
                chord(hwnd, *hotkey)
                self.assertTrue(wait_for(lambda: ctrl.popup.isVisible()))
                self.assertTrue(wait_for(lambda: not ctrl.job, 90))
                self.assertFalse(ctrl.popup.message, ctrl.popup.body.toPlainText())
                self.assertIn("42", ctrl.popup.answer)
                self.assertEqual(seq, win32clipboard.GetClipboardSequenceNumber())
                self.assertEqual(win32gui.GetForegroundWindow(), hwnd)
                self.assertFalse(ctrl.history.path.exists())
                self.assertEqual(len(ctrl.keys.registered), 5)
                ctrl.popup.pin.click()
                self.assertFalse(ctrl.popup.timer.isActive())
                chord(hwnd, 27)
                self.assertTrue(wait_for(lambda: not ctrl.popup.isVisible()))
                self.assertEqual(len(ctrl.keys.registered), 3)
                field.setEchoMode(QLineEdit.EchoMode.Password)
                field.selectAll()
                chord(hwnd, *hotkey)
                self.assertTrue(wait_for(lambda: ctrl.popup.message))
                self.assertIn("Protected", ctrl.popup.body.toPlainText())
                chord(hwnd, 17, 16, 32)
                self.assertTrue(wait_for(lambda: ctrl.question and ctrl.question.editor.hasFocus()))
                ctrl.question.editor.setPlainText("What is 20 + 31?")
                ctrl.question.send.click()
                self.assertTrue(wait_for(lambda: not ctrl.job, 90))
                self.assertIn("51", ctrl.popup.answer)
                self.assertEqual(seq, win32clipboard.GetClipboardSequenceNumber())
                ctrl.popup.dismiss()
                self.assertTrue(wait_for(lambda: not ctrl.popup.isVisible()))
                with test_clipboard(hwnd) as storage:
                    storage.setText("What is the capital of Canada? Give just the city.")
                    self.app.processEvents()
                    field.setEchoMode(QLineEdit.EchoMode.Normal)
                    window.activateWindow()
                    self.assertTrue(wait_for(lambda: win32gui.GetForegroundWindow() == hwnd))
                    self.assertEqual(len(ctrl.keys.registered), 3, ctrl.last_conflicts)
                    ctrl.config.models["Ollama"] = "whisperai-missing-model-test"
                    chord(hwnd, 17, 18, 86)
                    self.assertTrue(wait_for(lambda: ctrl.job is not None or ctrl.popup.isVisible()))
                    self.assertTrue(wait_for(lambda: not ctrl.job))
                    self.assertTrue(ctrl.popup.message)
                    ctrl.config.models["Ollama"] = model
                    chord(hwnd, 17, 18, 86)
                    self.assertTrue(wait_for(lambda: ctrl.job is not None or ctrl.popup.answer))
                    ctrl.shortcut("clipboard")
                    self.assertTrue(wait_for(lambda: not ctrl.job, 60))
                    self.assertIn("Ottawa", ctrl.popup.answer)
                    chord(hwnd, 17, 16, 67)
                    self.assertTrue(wait_for(lambda: ctrl.popup.copy_button.text().strip() == "Copied"))
                    self.assertEqual(storage.text(), ctrl.popup.answer)
                ctrl.popup.dismiss()
                self.assertTrue(wait_for(lambda: not ctrl.popup.isVisible()))
                start = time.process_time()
                loop = QEventLoop()
                QTimer.singleShot(3000, loop.quit)
                loop.exec()
                cpu = time.process_time() - start
                memory = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
                print(f"Post-request test process: {cpu:.3f}s CPU / 3s, {memory['WorkingSetSize']/2**20:.1f} MiB")
                ctrl.stop()
                self.assertFalse(ctrl.keys.registered)
                self.assertFalse(ctrl.tray.isVisible())
