"""Optional selection probes for local, disposable test documents. No AI calls."""
import os
import subprocess
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import win32clipboard
import win32con
import win32gui

from src.core.selection import selected_text
from src.core.config import Problem
from src.core.clipboard import opened, snapshot
from tests.test_desktop import chord


def find_window(title):
    found = []

    def inspect(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and title in win32gui.GetWindowText(hwnd):
            found.append(hwnd)
        return True

    win32gui.EnumWindows(inspect, None)
    return found[0] if found else None


@unittest.skipUnless(os.getenv("WHISPER_APP_TEST") == "1", "opt in for external editor tests")
class SelectionInApps(unittest.TestCase):
    def probe(self, name, command):
        tag = "WhisperTest-" + uuid.uuid4().hex[:9]
        expected = "Name the capital of Canada."
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            browser = name in ("chrome", "edge")
            sample = root / (tag + (".html" if browser else ".txt"))
            if browser:
                sample.write_text(f"<!doctype html><title>{tag}</title><p>Before</p>"
                                  f"<p id='question'>{expected}</p><p>After</p>"
                                  "<script>let r=document.createRange();"
                                  "r.selectNodeContents(document.getElementById('question'));"
                                  "getSelection().addRange(r);</script>", encoding="utf-8")
                args = [f"--user-data-dir={root / 'profile'}", "--no-first-run",
                        "--no-default-browser-check", "--disable-background-networking",
                        "--disable-sync", "--new-window", sample.as_uri()]
            elif name == "vscode":
                sample.write_text(expected, encoding="utf-8")
                args = ["--new-window", "--disable-extensions", "--skip-welcome",
                        "--skip-release-notes", "--user-data-dir", str(root / "profile"), str(sample)]
            else:
                sample.write_text(expected, encoding="utf-8")
                args = [str(sample)]
            process = subprocess.Popen([str(command), *args])
            hwnd = None
            try:
                end = time.monotonic() + 18
                while not hwnd and time.monotonic() < end:
                    time.sleep(.2)
                    hwnd = find_window(tag)
                self.assertTrue(hwnd, "No test window")
                time.sleep(1)
                if win32gui.GetForegroundWindow() != hwnd:
                    win32gui.SetForegroundWindow(hwnd)
                    time.sleep(.3)
                self.assertEqual(win32gui.GetForegroundWindow(), hwnd)
                if not browser:
                    chord(hwnd, 17, 65)
                    time.sleep(.35)
                seq = win32clipboard.GetClipboardSequenceNumber()
                if name == "vscode":
                    with opened():
                        previous = snapshot()
                with ThreadPoolExecutor(max_workers=1) as pool:
                    value = pool.submit(selected_text, hwnd).result(10)
                if name == "vscode":
                    with opened():
                        self.assertTrue(previous == snapshot(), "Clipboard changed")
                    chord(hwnd, 39)
                    time.sleep(.2)
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        with self.assertRaises(Problem):
                            pool.submit(selected_text, hwnd).result(10)
                    with opened():
                        self.assertTrue(previous == snapshot(), "Clipboard changed on empty selection")
                else:
                    self.assertEqual(seq, win32clipboard.GetClipboardSequenceNumber())
                self.assertTrue(value.strip() == expected, "Not an exact match")
            finally:
                if hwnd and find_window(tag) == hwnd:
                    if name == "notepad":
                        if win32gui.GetForegroundWindow() == hwnd:
                            chord(hwnd, 17, 87)
                    else:
                        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                try:
                    process.wait(3)
                except subprocess.TimeoutExpired:
                    pass

    def test_chrome(self):
        self.probe("chrome", Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe")

    def test_edge(self):
        self.probe("edge", Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe")

    def test_notepad(self):
        self.probe("notepad", "notepad.exe")

    def test_vscode(self):
        self.probe("vscode", Path(os.environ["LOCALAPPDATA"]) / "Programs/Microsoft VS Code/Code.exe")
