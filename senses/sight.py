"""Screen Sight (POST /see): single-frame JPEG analysis, never cached."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

from brain.providers.anthropic import ANTHROPIC_URL, ANTHROPIC_VERSION
from persona import SYSTEM_PROMPT

SIGHT_PROMPT = (
    SYSTEM_PROMPT
    + "\n\nScreen Sight Rules:\n"
    "- Lead with a crisp one-line headline of what is on screen.\n"
    "- Answer the user's question in 2-3 concise butler sentences.\n"
    "- If the image is blurry, cropped, or unreadable, admit it plainly instead of guessing."
)


def extract_jpeg_base64(data_url_or_b64: str) -> str:
    """Validate and extract raw base64 from an image/jpeg data URL or base64 string."""
    raw = (data_url_or_b64 or "").strip()
    if not raw:
        raise ValueError("No frame captured. Screen share may have ended.")
    if raw.startswith("data:"):
        header, _, b64_part = raw.partition(",")
        if "image/jpeg" not in header.lower():
            raise ValueError("Only image/jpeg frames are accepted for /see.")
        raw = b64_part.strip()
    # Verify valid base64 without persisting to disk
    try:
        decoded = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValueError("Malformed JPEG base64 payload.") from exc
    if len(decoded) < 128:
        raise ValueError("Captured frame is empty or too small.")
    return raw


def analyze_frame_anthropic(
    api_key: str,
    model: str,
    image_b64: str,
    question: str,
    timeout: float = 30.0,
) -> str:
    """Send a single JPEG frame + question to Anthropic Messages API."""
    payload = {
        "model": model,
        "max_tokens": 320,
        "system": SIGHT_PROMPT,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": image_b64,
                        },
                    },
                    {"type": "text", "text": question or "What am I looking at?"},
                ],
            }
        ],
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
        raise RuntimeError(f"Anthropic Vision request failed (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Anthropic Vision network request failed") from exc

    blocks = data.get("content", [])
    texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(t for t in texts if t).strip()
