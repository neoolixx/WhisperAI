import json
from datetime import datetime

import win32crypt

from .config import DATA, Problem, write_atomic


class History:
    def __init__(self, path=DATA / "answers.bin"):
        self.path = path

    def read(self):
        if not self.path.exists():
            return []
        try:
            _, raw = win32crypt.CryptUnprotectData(self.path.read_bytes(), None, None, None, 1)
            return json.loads(raw)
        except Exception:
            raise Problem("Unable to open saved answers. Try clearing history.") from None

    def add(self, answer):
        entries = [[datetime.now().strftime("%b %d · %H:%M"), answer], *self.read()[:19]]
        try:
            data = win32crypt.CryptProtectData(json.dumps(entries).encode(), "WhisperAI", None, None, None, 1)
            write_atomic(self.path, data)
        except Exception:
            raise Problem("Windows could not save this answer.") from None

    def clear(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            raise Problem("Unable to clear history. Check folder permissions.") from None
