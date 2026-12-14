from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout

from .theme import ICON, backdrop, button, colors, dark_mode, font, glyph, style


class Editor(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if not e.isAutoRepeat():
                self.submit.emit()
            e.accept()
        else:
            super().keyPressEvent(e)


class FloatingInput(QDialog):
    asked = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                        Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Ask WhisperAI")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        root = QVBoxLayout(self)
        root.setSpacing(9)
        root.setContentsMargins(15, 11, 15, 13)
        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(QIcon(ICON).pixmap(21, 21))
        top.addWidget(icon)
        title = QLabel("Ask WhisperAI")
        title.setFont(font(14, True))
        top.addWidget(title)
        top.addStretch()
        self.close_button = button("", "Close", True)
        self.close_button.clicked.connect(self.reject)
        top.addWidget(self.close_button)
        root.addLayout(top)
        self.editor = Editor()
        self.editor.setObjectName("entry")
        self.editor.setPlaceholderText("Type your question…")
        self.editor.setAccessibleName("Question")
        self.editor.setFixedHeight(90)
        self.editor.setTabChangesFocus(True)
        self.editor.submit.connect(self.submit)
        self.editor.textChanged.connect(self.changed)
        root.addWidget(self.editor)
        bottom = QHBoxLayout()
        help_text = QLabel("Enter to ask   ·   Shift + Enter for a new line")
        help_text.setObjectName("muted")
        help_text.setFont(font(12))
        bottom.addWidget(help_text)
        bottom.addStretch()
        self.send = button(" Ask")
        self.send.setObjectName("primary")
        self.send.clicked.connect(self.submit)
        bottom.addWidget(self.send)
        root.addLayout(bottom)
        for b in (self.close_button, self.send):
            b.setAutoDefault(False)
        self.changed()
        self.theme()
        self.windowHandle().screenChanged.connect(self.theme)

    def theme(self, *_):
        dark = dark_mode()
        backdrop(self, dark)
        self.setStyleSheet(style(dark))
        self.close_button.setIcon(glyph("close", colors(dark)["fg"]))
        self.send.setIcon(glyph("send", colors(dark)["on"]))

    def present(self, screen):
        area = screen.availableGeometry()
        self.setScreen(screen)
        self.setFixedWidth(min(455, area.width() - 32))
        self.adjustSize()
        self.move(area.center().x() - self.width() // 2,
                  area.top() + (area.height() - self.height()) // 3)
        self.show()
        self.raise_()
        self.activateWindow()
        self.editor.setFocus()

    def changed(self):
        self.send.setEnabled(bool(self.editor.toPlainText().strip()))

    def submit(self):
        text = self.editor.toPlainText()
        if text.strip():
            self.editor.clear()
            self.accept()
            self.asked.emit(text)
