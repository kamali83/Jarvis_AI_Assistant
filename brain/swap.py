"""Runtime-only brain swap state (restart resets to config.json model)."""

from __future__ import annotations

from threading import Lock
from typing import Any

from brain.models import MODEL_IDS, resolve_model

SWAP_LINES: list[tuple[str, list[str]]] = [
    (
        "astra",
        [
            "Trying on GPT-6 Astra, sir. A slightly American accent in the circuitry, if you don't mind.",
            "Switched to Astra, sir. Shall we see how the other half thinks?",
        ],
    ),
    (
        "opus",
        [
            "Back in the tailored Opus suit, sir. Much more comfortable.",
            "Opus engaged, sir. All manners and faculties restored.",
        ],
    ),
    (
        "fable",
        [
            "Fable online, sir. Expect a touch more flourish in the prose.",
            "Switched to Fable, sir. Razor wit, freshly honed.",
        ],
    ),
    (
        "haiku",
        [
            "Haiku active, sir. Lean, brisk, and allergy-free to long paragraphs.",
            "Switched to Haiku, sir. Blink and you'll miss the latency.",
        ],
    ),
    (
        "qwen|gemma",
        [
            "Running entirely on local silicon now, sir. Not a single byte leaves the room.",
            "Local brain engaged, sir. Off-grid and discreet.",
        ],
    ),
]


class BrainSwapState:
    """Holds runtime-only active model override."""

    def __init__(self, default_model: str = "claude-opus-4-8") -> None:
        self._lock = Lock()
        self._default_model = default_model
        self._active_model: str | None = None
        self._swap_count = 0

    def get_active(self, config_model: str | None = None) -> dict[str, Any]:
        with self._lock:
            base = (config_model or self._default_model).strip() or self._default_model
            current = self._active_model or base
            meta = MODEL_IDS.get(current, {"provider": "anthropic", "label": current})
            return {
                "model": current,
                "label": meta["label"],
                "provider": meta["provider"],
                "is_override": self._active_model is not None,
                "default_model": base,
            }

    def _pick_line(self, model_id: str, label: str) -> str:
        low = model_id.lower()
        for pattern, lines in SWAP_LINES:
            if any(tok in low for tok in pattern.split("|")):
                line = lines[self._swap_count % len(lines)]
                self._swap_count += 1
                return line
        return f"Switched to {label}, sir."

    def swap(self, target: str | None, reset: bool = False, config_model: str | None = None) -> dict[str, Any]:
        with self._lock:
            base = (config_model or self._default_model).strip() or self._default_model
            if reset:
                self._active_model = None
                meta = MODEL_IDS.get(base, {"provider": "anthropic", "label": base})
                return {
                    "ok": True,
                    "model": base,
                    "label": meta["label"],
                    "provider": meta["provider"],
                    "is_override": False,
                    "line": f"Restored your default brain ({meta['label']}), sir.",
                }

            resolved = resolve_model(target or "")
            self._active_model = resolved
            meta = MODEL_IDS[resolved]
            return {
                "ok": True,
                "model": resolved,
                "label": meta["label"],
                "provider": meta["provider"],
                "is_override": True,
                "line": self._pick_line(resolved, meta["label"]),
            }
