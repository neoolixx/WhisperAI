"""Notification-only paint and typography. No network-loaded display assets."""
import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QWidget

from .theme import font


def palette(dark):
    if dark:
        return dict(bg="rgba(24, 29, 35, 243)", line="#384149", ink="#f1f6f7", muted="#afbfc6",
                    accent="#82e0cb", tint="#233e3e", hover="#303942", stronger="#30514e",
                    dim="#253339", mark="#86dfcb", badge="#133535")
    return dict(bg="rgba(250, 253, 253, 246)", line="#dbe3e5", ink="#17262c", muted="#536871",
                accent="#006f60", tint="#d8f3eb", hover="#e8f0f1", stronger="#c2eae0",
                dim="#eff4f5", mark="#097565", badge="#d1f3ec")


def rules(c):
    return """
    QFrame#card { background: %(bg)s; border: 1px solid %(line)s; border-radius: 15px; }
    QLabel#brand, QTextBrowser#answer { color: %(ink)s; }
    QLabel#meta, QLabel#muted { color: %(muted)s; }
    QTextBrowser#answer { selection-background-color: %(stronger)s; selection-color: %(ink)s; }
    QPushButton { min-height: 20px; padding: 5px 10px; border: 0; border-radius: 8px; }
    QPushButton#copy { color: %(accent)s; background: %(tint)s; }
    QPushButton#copy:hover { background: %(stronger)s; }
    QPushButton#small, QPushButton#flat { background: transparent; color: %(muted)s; }
    QPushButton#small:hover, QPushButton#flat:hover { background: %(hover)s; }
    QPushButton#small:checked, QPushButton#flat:checked { background: %(tint)s; color: %(accent)s; }
    QFrame#references { background: %(dim)s; border-radius: 9px; }
    QPushButton#source { color: %(ink)s; text-align: left; background: transparent;
                         padding: 5px 7px; border-radius: 6px; }
    QPushButton#source:hover { background: %(hover)s; color: %(accent)s; }
    QToolTip { color: %(ink)s; background-color: %(dim)s; border: 1px solid %(line)s; }
    """ % c


class VoiceMark(QWidget):
    """Small animated waveform. Only run the timer while awaiting an answer."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(30, 30)
        self.c = palette(False)
        self.step = 0
        self.tick = QTimer(self, interval=50)
        self.tick.timeout.connect(self._advance)

    def animate(self, active):
        self.tick.start() if active else self.tick.stop()
        self.update()

    def _advance(self):
        self.step += 1
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.c["badge"]))
        painter.drawRoundedRect(QRectF(.4, .4, 29.2, 29.2), 9, 9)
        color = QColor(self.c["mark"])
        for i, base in enumerate((5, 11, 17, 9, 4)):
            height = (8.8 + 5.8 * math.sin(self.step * .4 - i * 1.22)
                      if self.tick.isActive() else base)
            x = 6.4 + i * 4.3
            color.setAlpha(230 if i in (0, 4) else 255)
            painter.setPen(QPen(color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(x, 15 - height / 2), QPointF(x, 15 + height / 2))


class Rail(QWidget):
    """A fine progress line above the controls that freezes when hovered."""
    def __init__(self, popup):
        super().__init__()
        self.popup = popup
        self.setFixedHeight(2)
        self.tick = QTimer(self, interval=90)
        self.tick.timeout.connect(self.update)

    def paintEvent(self, _):
        popup = self.popup
        painter = QPainter(self)
        painter.fillRect(0, 0, self.width(), 1, QColor(popup.c["line"]))
        remaining = popup.timer.remainingTime() if popup.timer.isActive() else popup.remaining
        if popup.animate and popup.duration and remaining > 0 and not popup.pin.isChecked():
            tint = QColor(popup.c["accent"])
            tint.setAlpha(165)
            painter.fillRect(0, 0, round(self.width() * remaining / popup.duration), 1, tint)


def format_answer(editor, text, sources, c):
    """Render a tiny safe subset of text styling, never arbitrary HTML or URLs."""
    editor.clear()
    cursor = QTextCursor(editor.document())
    plain = QTextCharFormat()
    emphasis = QTextCharFormat()
    emphasis.setFont(font(15, True))
    code = QTextCharFormat()
    code.setFontFamilies(["Cascadia Mono", "Consolas"])
    code.setBackground(QColor(c["dim"]))
    reference = QTextCharFormat(emphasis)
    reference.setForeground(QColor(c["accent"]))
    reference.setAnchor(True)
    cursor.beginEditBlock()
    start = 0
    token = re.compile(r"(?m)^\x60\x60\x60[^\n]*|^\*[ \t]+(?=\S)|\*\*([^*\n]+)\*\*|"
                       r"\x60([^\x60\n]+)\x60|\[(\d{1,2})\]")
    in_block = False
    for m in token.finditer(text):
        cursor.insertText(text[start:m.start()], plain)
        if m[0].startswith("\x60\x60\x60"):
            in_block = not in_block
            cursor.insertText(m[0], plain)
        elif in_block:
            cursor.insertText(m[0], plain)
        elif m[1]:
            cursor.insertText(m[1], emphasis)
        elif m[2]:
            cursor.insertText(m[2], code)
        elif m[3] and 1 <= int(m[3]) <= len(sources):
            reference.setAnchorHref(f"source:{m[3]}")
            cursor.insertText(m[0], reference)
        else:
            cursor.insertText("•  " if m[0].startswith("*") else m[0], plain)
        start = m.end()
    cursor.insertText(text[start:], plain)
    cursor.endEditBlock()
