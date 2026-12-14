from __future__ import annotations

import ctypes as ct
import html
import math
from ctypes import wintypes as wt

import win32api
import win32gui
from PySide6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, Property, Signal, QUrl,
)
from PySide6.QtGui import QCursor, QTextCursor, QTextOption, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
    QLabel, QTextBrowser, QVBoxLayout, QWidget,
)

from src.ai.research import safe_url
from src.ai.answer import Answer
from .answer_style import VoiceMark, Rail, palette, rules, format_answer
from .theme import backdrop, button, dark_mode, font, glyph, style


def current_screen():
    try:
        handle = win32api.MonitorFromWindow(win32gui.GetForegroundWindow(), 2)
        device = win32api.GetMonitorInfo(handle)["Device"]
        for screen in QApplication.screens():
            if screen.name() == device:
                return screen
    except Exception:
        pass
    return QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()


def motion_allowed():
    enabled = ct.c_int(1)
    ct.windll.user32.SystemParametersInfoW(0x1042, 0, ct.byref(enabled), 0)
    return bool(enabled.value)


def anchor(area, width, height, pad=0, offset=0):
    """Qt supplies each work area in device-independent coordinates."""
    gap = 18 - pad
    return (area.right() + 1 - width - gap, area.bottom() + 1 - height - gap + offset)


class Notification(QWidget):
    visibility = Signal(bool)
    dismissed = Signal()

    def __init__(self):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                 Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setWindowTitle("WhisperAI answer")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.card = QFrame()
        self.card.setObjectName("card")
        self.outer = QVBoxLayout(self)
        self.outer.addWidget(self.card)
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(17, 14, 17, 13)
        layout.setSpacing(11)

        header = QHBoxLayout()
        header.setSpacing(4)
        self.mark = VoiceMark()
        header.addWidget(self.mark)
        header.addSpacing(5)
        title = QLabel("WhisperAI")
        title.setObjectName("brand")
        title.setFont(font(14, True))
        header.addWidget(title)
        self.meta = QLabel()
        self.meta.setTextFormat(Qt.TextFormat.PlainText)
        self.meta.setObjectName("meta")
        self.meta.setFont(font(12))
        header.addWidget(self.meta)
        header.addStretch()
        self.pin = button("", "Pin answer", True)
        self.pin.setCheckable(True)
        self.pin.clicked.connect(self._pin)
        self.close_button = button("", "Close", True)
        self.close_button.clicked.connect(self.dismiss)
        header.addWidget(self.pin)
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.body.setOpenLinks(False)
        self.body.anchorClicked.connect(self._anchor)
        self.body.setObjectName("answer")
        self.body.setFont(font(15))
        self.body.setAccessibleName("Answer")
        self.body.setReadOnly(True)
        self.body.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                          Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.body.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.body.document().setDocumentMargin(0)
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.viewport().setAutoFillBackground(False)
        layout.addWidget(self.body)
        self.refs = QFrame()
        self.refs.setObjectName("references")
        links = QVBoxLayout(self.refs)
        links.setContentsMargins(4, 4, 4, 4)
        links.setSpacing(1)
        self.links = []
        for i in range(4):
            link = button("")
            link.setObjectName("source")
            link.setFixedHeight(30)
            link.clicked.connect(lambda _, index=i: self.open_source(index))
            links.addWidget(link)
            self.links.append(link)
        layout.addWidget(self.refs)
        self.rail = Rail(self)
        layout.addWidget(self.rail)
        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.copy_button = button(" Copy")
        self.copy_button.setObjectName("copy")
        self.copy_button.setFont(font(13, True))
        self.copy_button.clicked.connect(self.copy)
        self.sources_button = button(" Sources", "Show sources")
        self.sources_button.setObjectName("flat")
        self.sources_button.setCheckable(True)
        self.sources_button.clicked.connect(self.toggle_sources)
        self.expand_button = button(" Expand")
        self.expand_button.setObjectName("flat")
        self.expand_button.clicked.connect(self.expand)
        self.hint = QLabel()
        self.hint.setFont(font(12))
        self.hint.setObjectName("muted")
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        footer.addWidget(self.copy_button)
        footer.addWidget(self.sources_button)
        footer.addStretch()
        footer.addWidget(self.hint)
        footer.addWidget(self.expand_button)
        layout.addLayout(footer)

        for control in (self.pin, self.close_button, self.expand_button, self.copy_button,
                        self.sources_button, *self.links):
            control.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.timer = QTimer(self, singleShot=True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.dismiss)
        self.reset_label = QTimer(self, singleShot=True)
        self.reset_label.timeout.connect(self._reset)
        self.flush_timer = QTimer(self, singleShot=True)
        self.flush_timer.timeout.connect(self._flush)
        self._offset = 0
        self.animation = QPropertyAnimation(self, b"slide", self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(self._hidden)
        self.remaining = self.duration = 0
        self.animate = motion_allowed()
        self.expanded = self.long = self.busy = self.message = False
        self.sources = ()
        self.model = ""
        self.pending = []
        self.answer = ""
        self.target = None
        self._theme()
        app = QApplication.instance()
        app.styleHints().colorSchemeChanged.connect(lambda _: self._theme())
        app.screenRemoved.connect(self.screen_removed)
        for screen in app.screens():
            self.watch(screen)
        app.screenAdded.connect(self.watch)

    def watch(self, screen):
        screen.availableGeometryChanged.connect(self.reflow)
        screen.logicalDotsPerInchChanged.connect(self.reflow)

    def nativeEvent(self, kind, message):
        if wt.MSG.from_address(int(message)).message == 0x0021:  # WM_MOUSEACTIVATE
            return True, 3  # MA_NOACTIVATE, still deliver the click
        return super().nativeEvent(kind, message)

    def screen_removed(self, screen):
        if screen == self.target:
            self.target = QApplication.primaryScreen()
            self.reflow()

    def _theme(self, dark=None):
        dark = dark_mode() if dark is None else dark
        native = backdrop(self, dark)
        self.c = palette(dark)
        self.mark.c = self.c
        self.mark.update()
        self.ink = self.c["muted"]
        self.setStyleSheet(style(dark, native) + rules(self.c))
        pad = 0 if native else 16
        self.outer.setContentsMargins(pad, pad, pad, pad)
        if not native:
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setColor(QColor(0, 0, 0, 55))
            shadow.setBlurRadius(25)
            shadow.setOffset(0, 4)
            self.card.setGraphicsEffect(shadow)
        self.close_button.setIcon(glyph("close", self.ink))
        self.pin.setIcon(glyph("pin", self.ink))
        self.sources_button.setIcon(glyph("globe", self.c["accent"]))
        for link in self.links:
            link.setIcon(glyph("external", self.ink))
        self._reset()
        if self.isVisible():
            if self.answer and not self.busy:
                pos = self.body.verticalScrollBar().value()
                format_answer(self.body, self.answer, self.sources, self.c)
                self.body.verticalScrollBar().setValue(pos)
            self.reflow()

    def _reset(self):
        self.copy_button.setText(" Copy")
        self.copy_button.setIcon(glyph("copy", self.c["accent"]))
        self.expand_button.setText(" Collapse" if self.expanded else " Expand")
        self.expand_button.setIcon(glyph("up" if self.expanded else "down", self.ink))
        self.hint.setText("Answering…" if self.busy else "")

    def status(self, text):
        self.hint.setText(text)
        self.reset_label.start(2200)

    def _position(self):
        if self.target:
            area = self.target.availableGeometry()
            self.move(*anchor(area, self.width(), self.height(),
                              self.outer.contentsMargins().left(), self._offset))

    def _slide(self, value):
        self._offset = value
        self._position()

    slide = Property(int, lambda self: self._offset, _slide)

    def reflow(self, *_):
        if not self.target:
            return
        area = self.target.availableGeometry()
        pad = self.outer.contentsMargins().left() * 2
        width = min(520 if self.expanded else 420, area.width() - 36)
        visible_refs = bool(self.sources and self.sources_button.isChecked())
        self.refs.setVisible(visible_refs)
        self.sources_button.setVisible(bool(self.sources))
        self.rail.setVisible(bool(self.answer) and not self.message)
        if visible_refs:
            for i, source in enumerate(self.sources):
                link = self.links[i]
                text = f" {i+1}   {source.host}   ·   {source.title}"
                label = link.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width - 101)
                link.setText(label.replace("&", "&&"))
        self.hint.setVisible(not self.message and not self.sources and bool(self.answer))
        document = self.body.document()
        document.setTextWidth(max(100, width - 48))
        full = math.ceil(document.size().height()) + 3
        extra = (len(self.sources) * 31 + 20) if visible_refs else 0
        limit = max(44, min(int(area.height() * .54), area.height() - 187 - extra))
        short = min(105, limit)
        self.long = full > short or self.expanded
        self.expand_button.setVisible(not self.message and self.long)
        self.copy_button.setVisible(not self.message and bool(self.answer))
        self.pin.setVisible(not self.message)
        cap = limit if self.expanded else short
        self.body.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if self.expanded else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.body.setFixedHeight(min(full, cap))
        self.setFixedSize(width + pad, self.card.sizeHint().height() + pad)
        self._position()

    def begin(self, screen=None, model=""):
        self.animation.stop()
        self.fade.stop()
        self.timer.stop()
        self.flush_timer.stop()
        self.reset_label.stop()
        self.setWindowOpacity(1)
        self.target = screen if screen in QApplication.screens() else current_screen()
        self.setScreen(self.target)
        self.remaining = self.duration = 0
        self.rail.tick.stop()
        self.animate = motion_allowed()
        self.mark.animate(self.animate)
        self.sources = ()
        self.sources_button.setChecked(False)
        self.model = model
        self.set_meta(model)
        self.pin.setChecked(False)
        self.pin.setToolTip("Pin answer")
        self.pin.setAccessibleName("Pin answer")
        self.message = self.expanded = self.long = False
        self.busy = True
        self.answer = ""
        self.pending.clear()
        self.body.setPlainText("Thinking…")
        self._reset()
        self.hint.clear()
        self.reflow()
        self._slide(0)
        if not self.isVisible():
            if self.animate:
                self.animation.setDuration(220)
                self.animation.setStartValue(22)
                self.animation.setEndValue(0)
                self.animation.start()
            self.show()
            self.visibility.emit(True)

    def set_meta(self, text):
        self.meta.setText(self.meta.fontMetrics().elidedText(
            "  ·  " + text if text else "", Qt.TextElideMode.ElideRight, 155))

    def progress(self, text):
        if self.busy and not self.answer:
            self.body.setPlainText(text)
            self.reflow()

    def append(self, fragment):
        self.pending.append(fragment)
        if not self.answer:
            self._flush()
        elif not self.flush_timer.isActive():
            self.flush_timer.start(40)

    def _flush(self):
        if not self.pending:
            return
        if not self.answer:
            self.body.clear()
            self.hint.setText("Answering…")
        text = "".join(self.pending)
        self.pending.clear()
        self.answer += text
        scroll = self.body.verticalScrollBar()
        pos = scroll.value()
        cursor = QTextCursor(self.body.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self.reflow()
        scroll.setValue(pos)

    def finish(self, text, duration=10, sources=(), label=""):
        self.flush_timer.stop()
        self._flush()
        self.mark.animate(False)
        self.sources = tuple(sources[:len(self.links)])
        self.set_meta(label or ("Web answer" if self.sources else self.model))
        n = len(self.sources)
        self.sources_button.setText(f" {n} source" + ("s" if n != 1 else ""))
        for i, link in enumerate(self.links):
            link.setVisible(i < n)
            if i < n:
                item = self.sources[i]
                link.setAccessibleName(f"Open source {i+1} on {item.host}")
                link.setToolTip(f"<qt>{html.escape(item.title)}<br>{html.escape(item.host)}</qt>")
        position = self.body.verticalScrollBar().value()
        format_answer(self.body, text, self.sources, self.c)
        self.answer = text
        self.busy = False
        self.hint.clear()
        self.reflow()
        self.body.verticalScrollBar().setValue(position)
        self.duration = self.remaining = 1000 * (max(duration * 3, min(180, len(text) // 14))
                                                 if self.long else duration)
        self._resume()

    def notice(self, text, screen=None):
        self.begin(screen)
        self.message = True
        self.busy = False
        self.mark.animate(False)
        self.body.setPlainText(text)
        self.reflow()
        self.remaining = 6500
        self._resume()

    def copy(self):
        if not self.answer:
            return
        QApplication.clipboard().setText(Answer(self.answer, self.sources).copy_text())
        self.copy_button.setText(" Copied")
        self.copy_button.setIcon(glyph("check", self.c["accent"]))
        self.reset_label.start(1600)

    def toggle_sources(self):
        self.sources_button.setToolTip("Hide sources" if self.sources_button.isChecked() else "Show sources")
        self.reflow()

    def _anchor(self, url):
        if url.scheme() == "source" and url.path().isdigit():
            self.open_source(int(url.path()) - 1)

    def open_source(self, index):
        if 0 <= index < len(self.sources):
            target = self.sources[index].url
            if safe_url(target):
                QDesktopServices.openUrl(QUrl(target))

    def expand(self):
        self.expanded = not self.expanded
        self._reset()
        self.reflow()
        if not self.expanded:
            self.body.verticalScrollBar().setValue(0)

    def _pin(self):
        pinned = self.pin.isChecked()
        self.pin.setToolTip("Unpin answer" if pinned else "Pin answer")
        self.pin.setAccessibleName(self.pin.toolTip())
        self.rail.update()
        if pinned:
            self._pause()
        else:
            self._resume()

    def _pause(self):
        self.rail.tick.stop()
        if self.timer.isActive():
            self.remaining = max(1, self.timer.remainingTime())
            self.timer.stop()

    def _resume(self):
        if self.remaining and not self.underMouse() and not self.pin.isChecked() and not self.busy:
            self.timer.start(self.remaining)
            if self.animate and self.answer:
                self.rail.tick.start()

    def enterEvent(self, event):
        self._pause()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._resume()
        super().leaveEvent(event)

    def dismiss(self):
        if not self.isVisible():
            return
        self.timer.stop()
        self.remaining = 0
        self.flush_timer.stop()
        self.dismissed.emit()
        if motion_allowed():
            self.fade.setDuration(155)
            self.fade.setStartValue(self.windowOpacity())
            self.fade.setEndValue(0.)
            self.fade.start()
        else:
            self._hidden()

    def _hidden(self):
        self.timer.stop()
        self.flush_timer.stop()
        self.reset_label.stop()
        self.rail.tick.stop()
        self.mark.animate(False)
        self.hide()
        self.body.clear()
        self.pending.clear()
        self.answer = ""
        self.sources = ()
        for link in self.links:
            link.setText("")
            link.setToolTip("")
            link.setAccessibleName("")
        self.busy = False
        self.visibility.emit(False)
