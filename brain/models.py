"""Exact MODEL_IDS set, spoken-name map, and strict refusal rule (never nearest-match)."""

from __future__ import annotations

import re

MODEL_IDS: dict[str, dict[str, str]] = {
    "claude-opus-5-5": {"provider": "anthropic", "label": "Opus 5.5"},
    "claude-opus-5": {"provider": "anthropic", "label": "Opus 5"},
    "claude-opus-4-8": {"provider": "anthropic", "label": "Opus 4.8"},
    "claude-fable-5-1": {"provider": "anthropic", "label": "Fable 5.1"},
    "claude-sonnet-5": {"provider": "anthropic", "label": "Sonnet 5"},
    "claude-haiku-4-5": {"provider": "anthropic", "label": "Haiku 4.5"},
    "openai/gpt-6-astra": {"provider": "openrouter", "label": "GPT-6 Astra"},
    "qwen3.5:9b": {"provider": "ollama", "label": "Qwen 3.5 9B (Local)"},
    "gemma2:2b": {"provider": "ollama", "label": "Gemma 2 2B (Local)"},
    "gemma4:12b": {"provider": "ollama", "label": "Gemma 4 12B (Local)"},
}

# ONE dictionary for spoken names (including glued forms like "opus5")
SPOKEN_NAME_MAP: dict[str, str] = {
    "opus 5.5": "claude-opus-5-5",
    "opus 5 5": "claude-opus-5-5",
    "opus5.5": "claude-opus-5-5",
    "opus 5": "claude-opus-5",
    "opus5": "claude-opus-5",
    "opus 4.8": "claude-opus-4-8",
    "opus4.8": "claude-opus-4-8",
    "fable 5.1": "claude-fable-5-1",
    "fable5.1": "claude-fable-5-1",
    "fable": "claude-fable-5-1",
    "sonnet 5": "claude-sonnet-5",
    "sonnet5": "claude-sonnet-5",
    "sonnet": "claude-sonnet-5",
    "haiku 4.5": "claude-haiku-4-5",
    "haiku4.5": "claude-haiku-4-5",
    "haiku": "claude-haiku-4-5",
    "astra": "openai/gpt-6-astra",
    "gpt-6-astra": "openai/gpt-6-astra",
    "gpt 6 astra": "openai/gpt-6-astra",
    "gpt6 astra": "openai/gpt-6-astra",
    "qwen": "qwen3.5:9b",
    "qwen 3.5": "qwen3.5:9b",
    "gemma 2": "gemma2:2b",
    "gemma2": "gemma2:2b",
    "gemma 4": "gemma4:12b",
    "gemma4": "gemma4:12b",
    "local": "qwen3.5:9b",
}


def resolve_model(raw: str) -> str:
    """Resolve exact model id or spoken name; refuse unknown models (never nearest-match)."""
    cleaned = re.sub(r"\s+", " ", (raw or "").strip().lower())
    if not cleaned:
        raise ValueError("No model specified.")
    if cleaned in MODEL_IDS:
        return cleaned
    if cleaned in SPOKEN_NAME_MAP:
        return SPOKEN_NAME_MAP[cleaned]
    raise ValueError(f"Unknown model '{raw}'. Refusing to guess a nearest match.")
