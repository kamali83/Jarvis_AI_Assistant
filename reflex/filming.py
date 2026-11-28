"""Filming Mode (Phase 2.5): wake-word suppression + addressed/narrating gate, persisted server-side."""

from __future__ import annotations

import json
import re
from pathlib import Path
from threading import Lock
from typing import Any

from reflex.gates import ADDRESSED_FILMING, NARRATING_QUIET

STATE_PATH = Path(__file__).resolve().parent.parent / "logs" / "filming.json"
FILMING_ON_RE = re.compile(r"\b(?:we['’]?re\s+filming|filming\s+mode\s+on|start\s+filming)\b", re.I)
FILMING_OFF_RE = re.compile(r"\b(?:filming\s+mode\s+off|stop\s+filming|done\s+filming)\b", re.I)


class FilmingState:
    def __init__(self, path: Path = STATE_PATH) -> None:
        self._path = path
        self._lock = Lock()
        self.recording_mode = False
        self._load()

    def _load(self) -> None:
        if self._path.is_file():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                self.recording_mode = bool(data.get("recording_mode", False))
            except json.JSONDecodeError:
                self.recording_mode = False

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps({"recording_mode": self.recording_mode}, indent=2),
            encoding="utf-8",
        )

    def set_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.recording_mode = bool(enabled)
            self._save()
            return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "recording_mode": self.recording_mode,
            "wake_word_enabled": not self.recording_mode,
            "banner": "FILMING MODE — wake word paused; address JARVIS explicitly" if self.recording_mode else "",
        }

    def should_speak(self, addressed_prob: float, narrating_prob: float) -> dict[str, Any]:
        if not self.recording_mode:
            return {"speak": True, "reason": "normal_mode"}
        if narrating_prob >= NARRATING_QUIET:
            return {"speak": False, "reason": "narrating_quiet_gate"}
        if addressed_prob < ADDRESSED_FILMING:
            return {"speak": False, "reason": "not_addressed_while_filming"}
        return {"speak": True, "reason": "explicitly_addressed"}


FILMING = FilmingState()
