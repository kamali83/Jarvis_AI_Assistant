"""Anthropic Messages API client (Python 3 stdlib only)."""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import Any

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


def call_anthropic(
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    max_tokens: int = 320,
    timeout: float = 25.0,
) -> str:
    """Call the Anthropic Messages API and return the assistant text."""
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": messages,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        ANTHROPIC_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Anthropic API request failed (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Anthropic network request failed") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Anthropic returned invalid JSON") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Anthropic returned an invalid response")
    blocks = data.get("content", [])
    if not isinstance(blocks, list):
        raise RuntimeError("Anthropic returned invalid content blocks")
    texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(t for t in texts if t).strip()


def call_claude_cli(system_prompt: str, user_prompt: str, timeout: float = 45.0) -> str:
    """Call Claude Code without built-in, MCP, or user/project customization tools."""
    full_prompt = f"{system_prompt}\n\n{user_prompt}"
    proc = subprocess.run(
        [
            "claude",
            "--safe-mode",
            "--restricted",
            "--disable-slash-commands",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--tools",
            "",
            "--disallowedTools",
            "mcp__*",
            "-p",
            full_prompt,
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"claude -p exited with {proc.returncode}")
    return proc.stdout.strip()
