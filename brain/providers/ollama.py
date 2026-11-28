"""Local Ollama OpenAI-compatible provider (port 11434, reasoning_effort: none)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/v1/chat/completions"


def call_ollama(
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    max_tokens: int = 600,
    timeout: float = 30.0,
) -> str:
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "reasoning_effort": "none",
        "messages": [{"role": "system", "content": system_prompt}] + messages,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_CHAT_URL,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Ollama request failed (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Ollama request failed; verify the local service is running") from exc

    choices = data.get("choices") or []
    if not choices:
        return ""
    return str(choices[0].get("message", {}).get("content", "")).strip()
