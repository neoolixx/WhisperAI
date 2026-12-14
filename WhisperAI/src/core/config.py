from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "WhisperAI"
PROVIDERS = ("Ollama", "OpenAI", "Gemini")
SEARCH_MODES = ("Off", "Auto", "Always")
MODES = ("Quick Answer", "Full Answer", "Explain", "Translate", "Grammar")
DEFAULT_KEYS = {
    "selection": "Ctrl+Enter", "clipboard": "Ctrl+Shift+Enter",
    "input": "Ctrl+Shift+Space", "dismiss": "Esc", "copy": "Ctrl+Shift+C",
}
LABELS = {
    "selection": "Answer selected text", "clipboard": "Answer clipboard",
    "input": "Ask a question", "dismiss": "Dismiss answer", "copy": "Copy answer",
}


class Problem(Exception):
    """Only fixed, user-safe messages may cross the UI boundary."""


def initial_models():
    return {name: os.getenv(name.upper() + "_MODEL", "").strip() for name in PROVIDERS}


@dataclass
class Config:
    provider: str = field(default_factory=lambda: os.getenv("WHISPERAI_PROVIDER", "Ollama"))
    models: dict[str, str] = field(default_factory=initial_models)
    mode: str = "Full Answer"
    language: str = "English"
    enabled: bool = True
    history: bool = False
    web_search: str = "Off"
    duration: int = 10
    keys: dict[str, str] = field(default_factory=lambda: DEFAULT_KEYS.copy())

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            self.provider = PROVIDERS[0]
        if self.mode not in MODES:
            self.mode = "Full Answer"
        if not isinstance(self.language, str) or not self.language.strip():
            self.language = "English"
        if type(self.duration) is not int or not 3 <= self.duration <= 120:
            self.duration = 10
        self.enabled = self.enabled is not False
        self.history = self.history is True
        if self.web_search not in SEARCH_MODES:
            self.web_search = "Off"
        for name, defaults in (("keys", DEFAULT_KEYS), ("models", initial_models())):
            values = getattr(self, name)
            if not isinstance(values, dict):
                values = {}
            setattr(self, name, {
                k: values[k].strip() if isinstance(values.get(k), str) else v
                for k, v in defaults.items()
            })

    @property
    def model(self):
        return self.models[self.provider]

    @classmethod
    def load(cls, path=DATA / "settings.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(**data), False
        except (OSError, ValueError, TypeError):
            return cls(), True

    def save(self, path=DATA / "settings.json"):
        write_atomic(path, json.dumps(asdict(self), indent=2, ensure_ascii=False).encode())


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
