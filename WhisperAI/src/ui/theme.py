import ctypes as ct

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter, QFont, QFontDatabase
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QPushButton

from src.core.config import ROOT

ICON = str(ROOT / "src" / "assets" / "icon.svg")
PATHS = {
    "close": "M5 5l10 10M15 5L5 15",
    "pin": "M9 3l8 8m-7-7L5 9H3l8 8v-2l5-5M7 13l-5 5",
    "copy": "M6 6V4q0-2 2-2h7q2 0 2 2v8q0 2-2 2h-1M5 6h6q2 0 2 2v8q0 2-2 2H5q-2 0-2-2V8q0-2 2-2Z",
    "expand": "M4 11v5h5M4 16l5-5M16 9V4h-5M16 4l-5 5",
    "collapse": "M9 16v-5H4m5 0-5 5M11 4v5h5m-5 0 5-5",
    "check": "M3 10l5 5 9-10",
    "send": "M10 17V3m-6 6 6-6 6 6",
    "globe": "M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0M2 10h16M10 2c-5 4-5 12 0 16 5-4 5-12 0-16Z",
    "external": "M5 15 15 5M6 5h9v9",
    "up": "M4 13l6-6 6 6",
    "down": "M4 7l6 6 6-6",
}


def dark_mode():
    return QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def colors(dark):
    if dark:
        return dict(panel="#242527", fg="#f4f5f6", muted="#bec1c5", edge="#424447",
                    hover="#383b3c", field="#2e3032", accent="#74dac9", on="#102b28", error="#ffab9d")
    return dict(panel="#fafafa", fg="#191c1f", muted="#5d6267", edge="#dcdee0",
                hover="#e7ebec", field="#ffffff", accent="#086d65", on="#ffffff", error="#a53624")


def font(px=14, bold=False):
    family = "Segoe UI Variable" if "Segoe UI Variable" in QFontDatabase.families() else "Segoe UI"
    f = QFont(family)
    f.setPixelSize(px)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def glyph(name, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
           f'<path fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" '
           f'stroke-linejoin="round" d="{PATHS[name]}"/></svg>')
    pm = QPixmap(40, 40)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def button(label, tip="", small=False):
    b = QPushButton(label)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setIconSize(QSize(16, 16))
    b.setFont(font(13))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if small:
        b.setFixedSize(30, 30)
        b.setObjectName("small")
    return b


def backdrop(widget, dark):
    # DWMWA_USE_IMMERSIVE_DARK_MODE, WINDOW_CORNER_PREFERENCE and
    # SYSTEMBACKDROP_TYPE (transient window acrylic, Windows 11 22H2+).
    try:
        set_attribute = ct.windll.dwmapi.DwmSetWindowAttribute
        handle = ct.c_void_p(int(widget.winId()))
        for key, setting in ((20, int(dark)), (33, 2), (38, 3)):
            value = ct.c_int(setting)
            result = set_attribute(handle, key, ct.byref(value), ct.sizeof(value))
        return result == 0
    except (OSError, AttributeError):
        return False


def style(dark, acrylic=False):
    c = colors(dark)
    panel = ("rgba(36,37,39,237)" if dark else "rgba(250,250,250,237)") if acrylic else c["panel"]
    return ("""
    QWidget { color: %(fg)s; }
    QDialog, QMenu { background: %(panel)s; }
    QFrame#card { background: """ + panel + """; border: 1px solid %(edge)s; border-radius: 12px; }
    QLabel#muted { color: %(muted)s; }
    QLabel#error { color: %(error)s; }
    QLabel#success { color: %(accent)s; }
    QPushButton { padding: 5px 10px; min-height: 18px; border-radius: 6px;
                  border: 1px solid %(edge)s; background: %(field)s; }
    QPushButton#small, QPushButton#flat { background: transparent; border-color: transparent; }
    QPushButton#small { padding: 0; }
    QPushButton:hover, QPushButton#small:hover, QPushButton#flat:hover { background: %(hover)s; }
    QPushButton:pressed, QPushButton#small:checked { background: %(edge)s; }
    QPushButton#primary { background: %(accent)s; color: %(on)s; border-color: transparent; }
    QPushButton#primary:hover { border-color: %(fg)s; }
    QPushButton:disabled, QPushButton#primary:disabled { color: %(muted)s; background: %(hover)s; }
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit#entry, QGroupBox {
        background: %(field)s; border-radius: 6px; border: 1px solid %(edge)s; padding: 6px 8px;
        selection-background-color: %(accent)s; selection-color: %(on)s;
    }
    QComboBox QAbstractItemView { background: %(field)s; selection-background-color: %(hover)s;
                                 selection-color: %(fg)s; }
    QTextEdit#answer { background: transparent; border: none; padding: 0; }
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit#entry:focus,
    QPushButton:focus { border-color: %(accent)s; }
    QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
    QScrollBar::handle:vertical { background: %(muted)s; border-radius: 2px;
                                  margin: 1px 2px; min-height: 24px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QMenu { border: 1px solid %(edge)s; padding: 4px; }
    QMenu::item { padding: 7px 23px; border-radius: 4px; }
    QMenu::item:selected { background: %(hover)s; }
    QMenu::item:disabled { color: %(muted)s; }
    QMenu::separator { height: 1px; background: %(edge)s; margin: 4px; }
    QTabWidget::pane { border: 0; }
    QTabBar::tab { padding: 9px 13px; color: %(muted)s; border-bottom: 2px solid transparent; }
    QTabBar::tab:selected { color: %(fg)s; border-color: %(accent)s; }
    """) % c
