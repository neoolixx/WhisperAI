"""Deliberate clipboard reads and a conservative fallback for Win32 edits."""
import ctypes as ct
import json
import os
import time
from contextlib import contextmanager
from ctypes import wintypes as wt

import win32clipboard as clip
import win32con as con
import win32gui
import win32process

from .config import Problem

UNSUPPORTED = "Selection unavailable here. Copy the text and use Answer clipboard."
PLAIN = {con.CF_UNICODETEXT, con.CF_TEXT, con.CF_OEMTEXT, con.CF_LOCALE}
EXTRA = {"HTML Format", "Rich Text Format", "Chromium internal source RFH token",
         "Chromium internal source URL", "Chromium Web Custom MIME Data Format",
         "Chromium internal source WebContents token"}
user = ct.WinDLL("user32", use_last_error=True)
send_timeout = user.SendMessageTimeoutW
send_timeout.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
                         ct.POINTER(ct.c_size_t))
send_timeout.restype = ct.c_ssize_t


@contextmanager
def opened(owner=0):
    for _ in range(12):
        try:
            clip.OpenClipboard(owner)
            break
        except Exception:
            time.sleep(.015)
    else:
        raise Problem("Clipboard busy. Try again in a moment.")
    try:
        yield
    finally:
        clip.CloseClipboard()


def read_text(sequence=None):
    try:
        with opened():
            if sequence is not None and sequence != clip.GetClipboardSequenceNumber():
                raise Problem("The clipboard changed. Try again.")
            if clip.IsClipboardFormatAvailable(con.CF_UNICODETEXT):
                text = clip.GetClipboardData(con.CF_UNICODETEXT)
                if text and text.strip():
                    return text
            raise Problem("The clipboard has no text. Copy some text first.")
    except Problem:
        raise
    except Exception:
        raise Problem("Unable to read clipboard text.") from None


def snapshot():
    """Save only text and known global-memory formats. Never discard other data."""
    extra = {}
    fmt = clip.EnumClipboardFormats(0)
    while fmt:
        if fmt not in PLAIN:
            if fmt < 0xC000 or clip.GetClipboardFormatName(fmt) not in EXTRA:
                raise Problem(UNSUPPORTED)
            data = clip.GetClipboardData(fmt)
            if not isinstance(data, bytes) or len(data) > 8_000_000:
                raise Problem(UNSUPPORTED)
            extra[fmt] = data
        fmt = clip.EnumClipboardFormats(fmt)
    if clip.IsClipboardFormatAvailable(con.CF_UNICODETEXT):
        return clip.GetClipboardData(con.CF_UNICODETEXT), extra
    if clip.CountClipboardFormats():
        raise Problem(UNSUPPORTED)
    return None, {}


def restore(previous):
    text, extra = previous
    clip.EmptyClipboard()
    if text is not None:
        clip.SetClipboardText(text, con.CF_UNICODETEXT)
    for fmt, data in extra.items():
        clip.SetClipboardData(fmt, data)


def _message(hwnd, msg, wp=0, lp=0):
    result = ct.c_size_t()
    if not send_timeout(hwnd, msg, wp, lp, 0x22, 400, ct.byref(result)):
        raise Problem(UNSUPPORTED)


def edit_range(hwnd):
    start, end = wt.DWORD(), wt.DWORD()
    _message(hwnd, con.EM_GETSEL, ct.addressof(start), ct.addressof(end))
    if start.value >= end.value:
        raise Problem("Select some text first.")
    return start.value, end.value


def copy_edit(hwnd, foreground, check):
    """Target only an already verified, non-password native edit with a selection.

    Do not send Ctrl+C, empty the clipboard preemptively, or accept a copy
    owned by an unrelated process. Refuse rich clipboard contents up front.
    """
    span = edit_range(hwnd)
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    owner = win32gui.CreateWindowEx(0, "STATIC", "", 0, 0, 0, 0, 0, 0, 0, 0, None)
    try:
        with opened(owner):
            previous = snapshot()
            before = clip.GetClipboardSequenceNumber()
        check()
        if (win32gui.GetForegroundWindow() != foreground or edit_range(hwnd) != span
                or clip.GetClipboardSequenceNumber() != before):
            raise Problem(UNSUPPORTED)
        _message(hwnd, con.WM_COPY)
        with opened(owner):
            source = clip.GetClipboardOwner()
            if (not source or clip.GetClipboardSequenceNumber() == before
                    or win32process.GetWindowThreadProcessId(source)[1] != pid):
                raise Problem(UNSUPPORTED)
            try:
                result = clip.GetClipboardData(con.CF_UNICODETEXT)
            finally:
                restore(previous)
        check()
        if (not result or not result.strip() or edit_range(hwnd) != span
                or len(result.replace("\r\n", "\n").encode("utf-16-le")) // 2 > span[1] - span[0]):
            raise Problem(UNSUPPORTED)
        return result
    finally:
        win32gui.DestroyWindow(owner)


def _code_process(pid):
    kernel = ct.windll.kernel32
    kernel.OpenProcess.restype = wt.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        path = ct.create_unicode_buffer(32768)
        size = wt.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(wt.HANDLE(handle), 0, path, ct.byref(size)):
            return False
        return os.path.basename(path.value).lower() in {"code.exe", "code - insiders.exe"}
    finally:
        kernel.CloseHandle(wt.HANDLE(handle))


def selected_in_code(data):
    # Chromium serializes custom MIME keys and values as length-prefixed
    # UTF-16 strings. Only trust VS Code's explicit selection marker.
    marker = "vscode-editor-data".encode("utf-16-le")
    pos = data.find(marker)
    if pos < 0:
        return False
    pos = (pos + len(marker) + 3) & ~3
    length = int.from_bytes(data[pos:pos + 4], "little") * 2
    if not 0 < length <= len(data) - pos - 4:
        return False
    try:
        meta = json.loads(data[pos + 4:pos + 4 + length].decode("utf-16-le"))
        return (isinstance(meta, dict) and meta.get("version") == 1
                and meta.get("isFromEmptySelection") is False and not meta.get("multicursorText"))
    except (ValueError, RecursionError):
        return False


def _copy_keys():
    # A single SendInput batch, after the activation modifiers have been released.
    class Keyboard(ct.Structure):
        _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                    ("time", wt.DWORD), ("extra", ct.c_size_t)]

    class Input(ct.Structure):
        _fields_ = [("type", wt.DWORD), ("key", Keyboard), ("pad", ct.c_byte * 8)]

    events = (Input * 4)(*(Input(1, Keyboard(key, 0, flags, 0, 0))
                           for key, flags in ((17, 0), (67, 0), (67, 2), (17, 2))))
    if user.SendInput(4, events, ct.sizeof(Input)) != 4:
        raise Problem(UNSUPPORTED)


def copy_code(foreground, check):
    pid = win32process.GetWindowThreadProcessId(foreground)[1]
    if not _code_process(pid):
        raise Problem(UNSUPPORTED)
    for _ in range(80):
        if not any(user.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
            break
        time.sleep(.015)
    else:
        raise Problem("Release the shortcut keys and try again.")
    owner = win32gui.CreateWindowEx(0, "STATIC", "", 0, 0, 0, 0, 0, 0, 0, 0, None)
    try:
        with opened(owner):
            previous = snapshot()
            before = clip.GetClipboardSequenceNumber()
        check()
        if win32gui.GetForegroundWindow() != foreground or before != clip.GetClipboardSequenceNumber():
            raise Problem(UNSUPPORTED)
        _copy_keys()
        for _ in range(60):
            if clip.GetClipboardSequenceNumber() != before:
                break
            time.sleep(.015)
        with opened(owner):
            source = clip.GetClipboardOwner()
            if (not source or clip.GetClipboardSequenceNumber() == before
                    or win32process.GetWindowThreadProcessId(source)[1] != pid):
                raise Problem(UNSUPPORTED)
            try:
                fmt = clip.RegisterClipboardFormat("Chromium Web Custom MIME Data Format")
                if not clip.IsClipboardFormatAvailable(fmt) or not selected_in_code(clip.GetClipboardData(fmt)):
                    raise Problem("Select text in a single VS Code editor range first.")
                result = clip.GetClipboardData(con.CF_UNICODETEXT)
            finally:
                restore(previous)
        check()
        if not result or not result.strip():
            raise Problem("Select some text first.")
        return result
    finally:
        win32gui.DestroyWindow(owner)
