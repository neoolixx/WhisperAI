import ctypes as ct
from ctypes import wintypes as wt

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from .config import LABELS, Problem

user = ct.WinDLL("user32", use_last_error=True)
user.RegisterHotKey.argtypes = (wt.HWND, ct.c_int, wt.UINT, wt.UINT)
user.UnregisterHotKey.argtypes = (wt.HWND, ct.c_int)
MODS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8, "meta": 8}
CODES = {"enter": 13, "return": 13, "esc": 27, "escape": 27, "space": 32, "tab": 9,
         "home": 36, "end": 35, "insert": 45, "delete": 46, "backspace": 8,
         "up": 38, "down": 40, "left": 37, "right": 39}
CODES.update({f"f{i}": 111 + i for i in range(1, 25)})
ACTIVE = ("dismiss", "copy")
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312


def parse(value, action):
    tokens = [t.strip().lower() for t in value.split("+")]
    mods = 0
    for item in tokens[:-1]:
        if item not in MODS or mods & MODS[item]:
            raise Problem(f"Check the modifiers for {LABELS[action]}.")
        mods |= MODS[item]
    name = tokens[-1]
    vk = CODES.get(name)
    if len(name) == 1 and name.isascii() and name.isalnum():
        vk = ord(name.upper())
    if not vk or vk == 123:
        raise Problem("Use a letter, number, function key (except F12), Enter, Esc or Space.")
    if not mods & 11 and not (112 <= vk <= 135 or (vk == 27 and action == "dismiss")):
        raise Problem("Add Ctrl, Alt or Win to avoid intercepting ordinary typing.")
    return mods, vk


def validate(keys):
    parsed = {name: parse(seq, name) for name, seq in keys.items()}
    if len(set(parsed.values())) != len(parsed):
        raise Problem("Each shortcut must be different.")
    return parsed


class Hotkeys(QWidget):
    """A never-shown message sink. Windows sends only registered combinations."""
    triggered = Signal(str)

    def __init__(self):
        super().__init__()
        self.handle = int(self.winId())
        self.registered = {}

    def nativeEvent(self, kind, message):
        msg = wt.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY:
            name = self.registered.get(msg.wParam)
            if name:
                self.triggered.emit(name[0])
            return True, 0
        return super().nativeEvent(kind, message)

    def apply(self, keys, enabled=True, popup=False, check_all=False):
        codes = validate(keys)
        want = {i: (name, codes[name]) for i, name in enumerate(LABELS, 1)
                if check_all or (enabled and (name not in ACTIVE or popup))}
        for i in list(self.registered):
            if self.registered[i] != want.get(i):
                user.UnregisterHotKey(self.handle, i)
                del self.registered[i]
        conflicts = []
        for i, (name, (mods, vk)) in want.items():
            if i in self.registered:
                continue
            if user.RegisterHotKey(self.handle, i, mods | MOD_NOREPEAT, vk):
                self.registered[i] = want[i]
            else:
                conflicts.append(keys[name])
        return conflicts

    def release(self):
        for i in self.registered:
            user.UnregisterHotKey(self.handle, i)
        self.registered.clear()
