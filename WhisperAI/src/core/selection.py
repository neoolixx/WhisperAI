"""Runs exclusively on a request worker. Never reads document or value text."""
import ctypes as ct
import time
from ctypes import wintypes as wt

import comtypes
import win32con
import win32gui
import win32process

from .clipboard import UNSUPPORTED, copy_edit, copy_code
from .config import Problem


class GuiInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("flags", wt.DWORD)] + [
        (name, wt.HWND) for name in ("active", "focus", "capture", "menu", "move", "caret")
    ] + [("rect", wt.RECT)]


def native_edit(foreground):
    info = GuiInfo()
    info.size = ct.sizeof(info)
    tid = win32process.GetWindowThreadProcessId(foreground)[0]
    if not ct.windll.user32.GetGUIThreadInfo(tid, ct.byref(info)) or not info.focus:
        return None
    name = win32gui.GetClassName(info.focus).lower()
    if name == "edit" or name.startswith("richedit"):
        if win32gui.GetWindowLong(info.focus, win32con.GWL_STYLE) & win32con.ES_PASSWORD:
            raise Problem("Protected fields cannot be read.")
        return info.focus
    return None


def _verify(element, foreground):
    if not foreground or win32gui.GetForegroundWindow() != foreground or not element:
        raise Problem("Focus changed. Select your text and try again.")
    if element.CurrentIsPassword:
        raise Problem("Protected fields cannot be read.")


def _read(api, uia, foreground):
    focused = api.GetFocusedElement()
    _verify(focused, foreground)
    edit = native_edit(foreground)

    def check():
        now = api.GetFocusedElement()
        _verify(now, foreground)
        if not api.CompareElements(focused, now) or native_edit(foreground) != edit:
            raise Problem("Focus changed. Select your text and try again.")

    node = focused
    supported = False
    for _ in range(8):
        if not node:
            break
        _verify(node, foreground)
        kind = node.CurrentControlType
        if kind == uia.UIA_WindowControlTypeId:
            break
        try:
            unknown = node.GetCurrentPattern(uia.UIA_TextPatternId)
            if unknown:
                pattern = unknown.QueryInterface(uia.IUIAutomationTextPattern)
                ranges = pattern.GetSelection()
                supported = True
                selected = []
                for i in range(ranges.Length):
                    part = ranges.GetElement(i)
                    # An insertion caret is a degenerate range. Never request
                    # its surrounding document as a substitute for selection.
                    if part.CompareEndpoints(0, part, 1) != 0:
                        _verify(part.GetEnclosingElement(), foreground)
                        selected.append(part.GetText(-1))
                text = "\n".join(selected)
                if text.strip():
                    check()
                    return text
        except (comtypes.COMError, ValueError, AttributeError):
            pass
        if kind in (uia.UIA_EditControlTypeId, uia.UIA_DocumentControlTypeId):
            break
        node = api.ControlViewWalker.GetParentElement(node)
    if edit:
        return copy_edit(edit, foreground, check)
    if (focused.CurrentControlType == uia.UIA_EditControlTypeId
            and focused.CurrentClassName == "native-edit-context"
            and focused.CurrentFrameworkId == "Chrome"):
        return copy_code(foreground, check)
    if supported:
        raise Problem("Select some text first. If needed, use Answer clipboard.")
    raise Problem(UNSUPPORTED)


def selected_text(foreground):
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    try:
        from comtypes.client import CreateObject, GetModule
        uia = GetModule("UIAutomationCore.dll")
        api = CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation2)
        api.ConnectionTimeout = 1200
        api.TransactionTimeout = 1500
        try:
            return _read(api, uia, foreground)
        except Problem as exc:
            # Chromium may create the accessibility tree upon first contact.
            if str(exc) != UNSUPPORTED:
                raise
            time.sleep(.12)
            return _read(api, uia, foreground)
    except Problem:
        raise
    except Exception:
        raise Problem(UNSUPPORTED) from None
    finally:
        comtypes.CoUninitialize()
