from PySide6.QtGui import QActionGroup, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from src.core.config import MODES, PROVIDERS, SEARCH_MODES, Problem
from .theme import ICON, dark_mode, style


class Tray(QSystemTrayIcon):
    def __init__(self, controller):
        super().__init__(QIcon(ICON))
        self.controller = controller
        self.menu = QMenu()
        self.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.populate)
        self.activated.connect(self.activate)
        self.refresh()
        self.show()

    def refresh(self):
        c = self.controller.config
        suffix = f"{c.provider} · {c.mode}" if c.enabled else "Disabled"
        self.setToolTip(f"WhisperAI · {suffix}")

    def activate(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.controller.settings()

    def choices(self, title, items, current, callback):
        menu = self.menu.addMenu(title)
        group = QActionGroup(menu)
        for value in items:
            action = menu.addAction(value)
            action.setCheckable(True)
            group.addAction(action)
            action.setChecked(value == current)
            action.triggered.connect(lambda checked, item=value: callback(item))

    def populate(self):
        root = self.menu
        root.clear()
        root.setStyleSheet(style(dark_mode()))
        app = self.controller
        c = app.config
        enabled = root.addAction("WhisperAI enabled" if c.enabled else "WhisperAI disabled")
        enabled.setCheckable(True)
        enabled.setChecked(c.enabled)
        enabled.triggered.connect(app.enable)
        self.choices("Answer mode", MODES, c.mode, app.change_mode)
        self.choices("AI provider", PROVIDERS, c.provider, app.change_provider)
        self.choices("Web search", SEARCH_MODES, c.web_search, lambda name: app.update(web_search=name))
        root.addAction("Settings…", lambda: app.settings())
        root.addSeparator()
        recent = root.addMenu("Recent answers")
        try:
            entries = app.history.read() if c.history else []
            if not entries:
                recent.addAction("No saved answers" if c.history else "History is off").setEnabled(False)
            for time, content in entries:
                summary = " ".join(content.split())
                label = summary[:46] + ("…" if len(summary) > 46 else "")
                entry = recent.addAction(f"{time}    {label.replace('&', '&&')}")
                entry.triggered.connect(lambda checked, text=content: app.recall(text))
        except Problem as exc:
            recent.addAction(str(exc)).setEnabled(False)
        root.addAction("Clear history", app.clear).setEnabled(app.history.path.exists())
        root.addSeparator()
        root.addAction("Restart", app.restart)
        root.addAction("Quit", QApplication.quit)
