"""WhisperAI — run with Python 3.12+ on Windows."""
from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from copy import deepcopy

if sys.platform != "win32":
    raise SystemExit("WhisperAI requires Windows 11.")

import win32clipboard
import win32gui
from dotenv import load_dotenv
from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog

from src.ai.answer import answer
from src.core import clipboard, credentials, selection, windows
from src.core.config import Config, DEFAULT_KEYS, Problem, ROOT
from src.core.history import History
from src.core.hotkeys import Hotkeys, validate
from src.core.jobs import Job
from src.ui.floating_input import FloatingInput
from src.ui.notification import Notification, current_screen
from src.ui.settings import Settings
from src.ui.theme import ICON, font
from src.ui.tray import Tray


class Controller(QObject):
    def __init__(self, configure=False):
        super().__init__()
        self.config, self.first = Config.load()
        self.history = History()
        self.restart_requested = False
        self.job = self.dialog = self.question = self.warmup = None
        self.prepared = None
        self.popup = Notification()
        self.popup.visibility.connect(self.bind)
        self.popup.dismissed.connect(self.cancel)
        self.keys = Hotkeys()
        self.keys.triggered.connect(self.shortcut)
        self.tray = Tray(self)
        self.last_conflicts = []
        self.started = False
        try:
            validate(self.config.keys)
        except Problem:
            self.config.keys = DEFAULT_KEYS.copy()
            configure = True
        if not self.config.history:
            try:
                self.history.clear()
            except Problem as exc:
                self.popup.notice(str(exc))
        QApplication.instance().aboutToQuit.connect(self.stop)
        if self.first or configure:
            QTimer.singleShot(0, self.settings)
        else:
            self.started = True
            self.bind()

    def bind(self, *_):
        c = self.config
        target = (c.model, c.web_search) if (self.started and c.enabled and
                  c.provider == "Ollama" and c.mode == "Quick Answer" and c.model) else None
        if target != self.prepared:
            self.prepared = target
            if self.warmup:
                self.warmup.cancel()
                self.warmup = None
            if target:
                async def prepare(_):
                    from src.ai.ollama_provider import Ollama
                    if target[1] != "Off":
                        from src.ai import web  # load parsers before the first question
                    await Ollama().warm(target[0])

                self.warmup = Job("Ollama", prepare)
                self.warmup.start()
        enabled = bool(self.started and c.enabled and not self.dialog and not self.question)
        conflicts = self.keys.apply(c.keys, enabled, self.popup.isVisible())
        if conflicts and self.last_conflicts != conflicts:
            if self.popup.isVisible():
                self.popup.status("Key conflict")
            else:
                QTimer.singleShot(0, lambda: self.popup.notice(
                    "Shortcut in use: " + ", ".join(conflicts) + ". Change it in Settings."))
        self.last_conflicts = conflicts
        self.tray.refresh()

    def persist(self, new, drafts, login):
        old_login = windows.at_login()
        previous = {}
        try:
            conflicts = self.keys.apply(new.keys, check_all=True)
            if conflicts:
                raise Problem("Shortcut already in use: " + ", ".join(conflicts))
            for name, value in drafts.items():
                previous[name] = credentials.saved(name)
                credentials.store(name, value)
            if login != old_login:
                windows.set_login(login)
            if not new.history:
                self.history.clear()
            new.save()
        except (OSError, Problem) as exc:
            try:
                for name, value in previous.items():
                    credentials.store(name, value)
                if login != windows.at_login():
                    windows.set_login(old_login)
            except (OSError, Problem):
                raise Problem("Check Credential Manager and startup settings before retrying.") from None
            if isinstance(exc, Problem):
                raise
            raise Problem("Windows could not save settings. Check write permissions.") from None
        finally:
            self.keys.release()
        self.config = new

    def settings(self, provider=None):
        if self.dialog:
            self.dialog.showNormal()
            self.dialog.raise_()
            self.dialog.activateWindow()
            return
        if self.question:
            self.question.reject()
        self.cancel()
        self.popup._hidden()
        suggestion = None
        if self.first and self.config.keys == DEFAULT_KEYS:
            # Never displace a registered shortcut. Offer the first available
            # alternative in setup and save it only after explicit acceptance.
            if "Ctrl+Enter" in self.keys.apply(DEFAULT_KEYS, check_all=True):
                for key in ("Ctrl+Alt+Enter", "Ctrl+Shift+Q", "Alt+F8"):
                    trial = dict(DEFAULT_KEYS, selection=key)
                    if key not in self.keys.apply(trial, check_all=True):
                        suggestion = key
                        break
            self.keys.release()
        self.dialog = Settings(self.config, self.first, self.persist, provider, suggestion)
        self.dialog.finished.connect(self.close_settings)
        self.bind()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def close_settings(self, result):
        self.dialog = None
        if self.first and result != QDialog.DialogCode.Accepted:
            QApplication.quit()
            return
        initial = self.first
        self.first = False
        self.started = True
        self.bind()
        if result and initial:
            self.popup.notice(f"Ready. Select text and press {self.config.keys['selection']}.")

    def update(self, **changes):
        if self.dialog:
            self.settings()
            return False
        new = deepcopy(self.config)
        for name, value in changes.items():
            setattr(new, name, value)
        try:
            new.save()
        except OSError:
            self.popup.notice("Windows could not save this preference.")
            return False
        self.config = new
        self.bind()
        return True

    def change_mode(self, name):
        self.update(mode=name)

    def change_provider(self, name):
        try:
            if (not self.config.models[name] or
                    (name != "Ollama" and not credentials.resolve(name))):
                self.settings(name)
            else:
                self.update(provider=name)
        except Problem as exc:
            self.popup.notice(str(exc))

    def enable(self, enabled):
        if self.update(enabled=enabled) and not enabled:
            self.cancel()
            self.popup._hidden()
            if self.question:
                self.question.reject()

    def recall(self, text):
        if self.job:
            self.popup.status("Already answering")
            return
        self.popup.begin()
        self.popup.finish(text, self.config.duration)

    def clear(self):
        try:
            self.history.clear()
            self.tray.menu.clear()
        except Problem as exc:
            self.popup.notice(str(exc))

    def shortcut(self, action):
        if action == "dismiss":
            self.popup.dismiss()
        elif action == "copy":
            self.popup.copy()
        elif not self.config.enabled or self.dialog or self.question:
            return
        elif self.job:
            self.popup.status("Already answering")
        elif action == "input":
            self.popup._hidden()
            self.question = FloatingInput()
            screen = current_screen()
            self.question.finished.connect(self.close_input)
            self.question.asked.connect(lambda text: self.ask("input", text, screen))
            self.bind()
            self.question.present(screen)
        else:
            self.ask(action)

    def close_input(self, *_):
        self.question = None
        self.bind()

    def ask(self, source, text="", screen=None):
        if self.job:
            self.popup.status("Already answering")
            return
        config = deepcopy(self.config)
        foreground = win32gui.GetForegroundWindow() if source == "selection" else None
        sequence = win32clipboard.GetClipboardSequenceNumber() if source == "clipboard" else None
        screen = screen or current_screen()
        self.popup.begin(screen, config.model)

        async def operation(emit):
            user_text = text
            if source == "selection":
                user_text = selection.selected_text(foreground)
            elif source == "clipboard":
                user_text = clipboard.read_text(sequence)
            # Deliver pending cancellation before constructing the provider.
            await asyncio.sleep(0)
            return await answer(config, credentials.resolve(config.provider), user_text, emit, job.progress.emit)

        job = self.job = Job(config.provider, operation)
        job.chunk.connect(self.fragment)
        job.progress.connect(self.progress)
        job.finished.connect(self.complete)
        job.start()

    @Slot(str)
    def progress(self, text):
        if self.job is not None and self.sender() == self.job:
            self.popup.progress(text)

    @Slot(str)
    def fragment(self, text):
        if self.job is not None and self.sender() == self.job:
            self.popup.append(text)

    @Slot(object, str)
    def complete(self, result, error):
        if self.job is None or self.sender() != self.job:
            return
        self.job = None
        if error:
            self.popup.notice(error, self.popup.target)
            return
        self.popup.finish(result.text, self.config.duration, result.sources, result.label)
        if self.config.history:
            try:
                self.history.add(result.copy_text())
            except Problem:
                self.popup.status("History unavailable")

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.job = None

    def restart(self):
        self.restart_requested = True
        QApplication.quit()

    def stop(self):
        self.cancel()
        if self.warmup:
            self.warmup.cancel()
        if self.dialog and self.dialog.job:
            self.dialog.job.cancel()
        self.keys.release()
        self.tray.hide()


def main():
    mutex = windows.acquire()
    if mutex is None:
        return 0
    logging.disable(logging.CRITICAL)
    load_dotenv(ROOT / ".env", interpolate=False)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("WhisperAI")
    app.setWindowIcon(QIcon(ICON))
    app.setFont(font())
    controller = Controller("--setup" in sys.argv)

    def report(*_):
        controller.cancel()
        controller.popup.notice("WhisperAI couldn’t complete that action. Please try again.")

    sys.excepthook = report
    result = app.exec()
    controller.stop()
    mutex.Close()
    if controller.restart_requested:
        subprocess.Popen(windows.launch_command(), cwd=ROOT)
    return result


if __name__ == "__main__":
    sys.exit(main())
