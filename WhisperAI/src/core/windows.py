import subprocess
import sys
import winreg
from pathlib import Path

import win32api
import win32event
import winerror

from .config import ROOT

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def acquire():
    handle = win32event.CreateMutex(None, False, r"Local\WhisperAI.Application.v1")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        handle.Close()
        return None
    return handle


def launch_command():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return [str(pythonw), str(ROOT / "main.py")]


def at_login():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            return bool(winreg.QueryValueEx(key, "WhisperAI")[0])
    except OSError:
        return False


def set_login(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "WhisperAI", 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command()))
        else:
            try:
                winreg.DeleteValue(key, "WhisperAI")
            except FileNotFoundError:
                pass
