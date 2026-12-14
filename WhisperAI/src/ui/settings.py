from copy import deepcopy

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from src.ai.provider import discover, generate
from src.core import credentials, hotkeys, windows
from src.core.config import DEFAULT_KEYS, LABELS, MODES, PROVIDERS, SEARCH_MODES, Problem
from src.core.jobs import Job
from .theme import ICON, backdrop, button, dark_mode, font, style


def note(text):
    label = QLabel(text)
    label.setObjectName("muted")
    label.setFont(font(13))
    label.setWordWrap(True)
    return label


def page(tabs, name):
    widget = QWidget()
    tabs.addTab(widget, name)
    layout = QFormLayout(widget)
    layout.setContentsMargins(1, 17, 1, 6)
    layout.setVerticalSpacing(12)
    layout.setHorizontalSpacing(15)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return layout


class Settings(QDialog):
    def __init__(self, config, first, apply, provider=None, suggestion=None):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.config = deepcopy(config)
        self.first, self.apply = first, apply
        self.current = ""
        self.drafts = {}
        self.lists = {}
        self.job = None
        self.setWindowTitle("WhisperAI settings")
        self.setWindowIcon(QIcon(ICON))
        self.setMinimumWidth(475)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 17, 23, 18)
        layout.setSpacing(10)
        heading = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(QIcon(ICON).pixmap(32, 32))
        heading.addWidget(icon)
        title = QLabel("Set up WhisperAI" if first else "WhisperAI")
        title.setFont(font(21, True))
        heading.addWidget(title)
        heading.addStretch()
        layout.addLayout(heading)
        if suggestion:
            self.config.keys["selection"] = suggestion
            layout.addWidget(note(f"Ctrl+Enter is in use. Suggested shortcut: {suggestion}. "
                                  "You can change it under Shortcuts."))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        model_page = page(self.tabs, "Connection")
        self.provider = QComboBox()
        self.provider.addItems(PROVIDERS)
        self.provider.setCurrentText(provider or config.provider)
        model_page.addRow("Provider", self.provider)
        self.privacy = note("")
        model_page.addRow(self.privacy)
        self.secret = QLineEdit()
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret.textEdited.connect(self._edit_secret)
        self.forget = button("Forget")
        self.forget.clicked.connect(self._forget)
        key_line = QHBoxLayout()
        key_line.setSpacing(8)
        key_line.addWidget(self.secret)
        key_line.addWidget(self.forget)
        self.key_row = key_line
        self.model_page = model_page
        model_page.addRow("API key", key_line)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(12)
        self.model.lineEdit().setPlaceholderText("Choose or type a model ID")
        self.refresh = button("Load models")
        self.refresh.clicked.connect(self.load)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.model, 1)
        row.addWidget(self.refresh)
        model_page.addRow("Model", row)
        self.test = button("Test connection")
        self.test.clicked.connect(self.check)
        model_page.addRow("", self.test)
        model_page.addRow(note("Testing sends a short test prompt to the selected model. Cloud usage may incur charges."))
        self.provider.currentTextChanged.connect(self.switch)

        general = page(self.tabs, "Preferences")
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentText(config.mode)
        general.addRow("Answer mode", self.mode)
        self.search = QComboBox()
        self.search.addItems(SEARCH_MODES)
        self.search.setCurrentText(config.web_search)
        general.addRow("Web search", self.search)
        general.addRow(note("Auto looks up factual questions. Always searches more often. "
                            "Both send search terms to public services, even with Ollama. "
                            "Choose Off to keep search disabled."))
        self.language = QLineEdit(config.language)
        self.language.setMaxLength(75)
        general.addRow("Translate into", self.language)
        self.seconds = QSpinBox()
        self.seconds.setRange(3, 120)
        self.seconds.setValue(config.duration)
        self.seconds.setSuffix(" seconds")
        general.addRow("Show short answers for", self.seconds)
        self.login = QCheckBox("Start silently when I sign in to Windows")
        self.login.setChecked(windows.at_login())
        general.addRow(self.login)
        self.history = QCheckBox("Save my last 20 answers on this device")
        self.history.setChecked(config.history)
        general.addRow(self.history)
        general.addRow(note("Saved answers are encrypted for your Windows account. Turning history off deletes them when you save."))

        key_page = page(self.tabs, "Shortcuts")
        self.keys = {}
        for name, seq in self.config.keys.items():
            self.keys[name] = QLineEdit(seq)
            self.keys[name].setMaxLength(40)
            key_page.addRow(LABELS[name], self.keys[name])
        defaults = button("Restore defaults")
        defaults.clicked.connect(self.defaults)
        key_page.addRow("", defaults)
        key_page.addRow(note("Type combinations like Ctrl+Alt+Q. Dismiss and Copy apply only while a notification is visible."))

        self.info = note("")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setMinimumHeight(36)
        layout.addWidget(self.info)
        foot = QHBoxLayout()
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        self.save = button("Test and start" if first else "Save")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.commit)
        foot.addStretch()
        foot.addWidget(cancel)
        foot.addWidget(self.save)
        layout.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.theme()
        QApplication.styleHints().colorSchemeChanged.connect(self.theme)
        self.switch(self.provider.currentText())
        if self.current == "Ollama":
            QTimer.singleShot(0, self, self.load)

    def theme(self, *_):
        dark = dark_mode()
        backdrop(self, dark)
        self.setStyleSheet(style(dark))

    def defaults(self):
        for name, seq in DEFAULT_KEYS.items():
            self.keys[name].setText(seq)

    def message(self, text, state="muted"):
        self.info.setText(text)
        self.info.setObjectName(state)
        self.info.style().unpolish(self.info)
        self.info.style().polish(self.info)

    def _edit_secret(self, value):
        if value.strip():
            self.drafts[self.current] = value.strip()
        else:
            self.drafts.pop(self.current, None)
        self.message("")

    def _forget(self):
        self.drafts[self.current] = ""
        self.secret.clear()
        self.secret.setPlaceholderText("Key will be removed when you save")
        self.message("Environment keys, if set, will still be available.")

    def switch(self, name):
        if self.current:
            self.config.models[self.current] = self.model.currentText().strip()
        self.current = name
        self.message("")
        local = name == "Ollama"
        self.model_page.setRowVisible(self.key_row, not local)
        self.privacy.setText(
            "Questions go to Ollama on this computer. Choose an installed local chat model."
            if local else f"Questions go to {name}. Keys entered here are saved in Windows Credential Manager."
        )
        self.secret.setText(self.drafts.get(name, ""))
        try:
            if name in self.drafts and not self.drafts[name]:
                label = "Key will be removed on save"
            elif credentials.saved(name):
                label = "Saved • enter to replace"
            elif credentials.environment(name):
                label = "Using environment key"
            else:
                label = "Enter an API key"
            self.secret.setPlaceholderText(label)
        except Problem as exc:
            self.message(str(exc), "error")
        self.fill(self.lists.get(name, []), self.config.models[name])

    def fill(self, names, chosen):
        self.model.clear()
        self.model.addItems(names)
        self.model.setEditText(chosen or (names[0] if names else ""))

    def _run(self, op, task):
        self.task = task
        self.job = Job(self.current, op)
        self.job.finished.connect(self.completed)
        self.tabs.setEnabled(False)
        self.save.setEnabled(False)
        self.message("Looking for models…" if task == "list" else "Testing connection…")
        self.job.start()

    def load(self):
        if self.job:
            return
        name = self.current
        try:
            key = credentials.resolve(name, self.drafts)
            self._run(lambda emit: discover(name, key), "list")
        except Problem as exc:
            self.message(str(exc), "error")

    def check(self, *, start=False):
        if self.job:
            return
        self.collect()
        config = deepcopy(self.config)
        try:
            key = credentials.resolve(self.current, self.drafts)
            self._run(lambda emit: generate(config, key, "Reply with OK.", lambda _: None, test=True),
                      "start" if start else "test")
        except Problem as exc:
            self.message(str(exc), "error")

    def completed(self, result, error):
        self.job = None
        self.tabs.setEnabled(True)
        self.save.setEnabled(True)
        if error:
            self.message(error, "error")
        elif self.task == "list":
            self.lists[self.current] = result
            self.fill(result, self.model.currentText().strip())
            self.message("Select a text generation model, or enter its exact ID.")
        elif self.task == "start":
            self.persist()
        else:
            self.message("Connected. The model returned a text response.", "success")

    def collect(self):
        c = self.config
        c.provider = self.current
        c.models[self.current] = self.model.currentText().strip()
        c.language = self.language.text().strip()
        c.duration = self.seconds.value()
        c.mode = self.mode.currentText()
        c.history = self.history.isChecked()
        c.web_search = self.search.currentText()
        c.keys = {name: field.text().strip() for name, field in self.keys.items()}

    def commit(self):
        self.collect()
        try:
            if not self.config.language:
                self.tabs.setCurrentIndex(1)
                raise Problem("Choose a translation language.")
            if not self.config.model:
                self.tabs.setCurrentIndex(0)
                raise Problem("Select a model or enter its ID.")
            try:
                hotkeys.validate(self.config.keys)
            except Problem:
                self.tabs.setCurrentIndex(2)
                raise
            if self.first:
                self.check(start=True)
            else:
                self.persist()
        except Problem as exc:
            self.message(str(exc), "error")

    def persist(self):
        try:
            self.apply(self.config, self.drafts, self.login.isChecked())
        except Problem as exc:
            self.message(str(exc), "error")
            return
        self.accept()

    def done(self, result):
        if self.job:
            self.job.cancel()
        self.secret.clear()
        self.drafts.clear()
        super().done(result)
