"""Client for OpenAI Chat Completions-compatible cloud and local endpoints."""

from __future__ import annotations

import ipaddress
import http.client
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from typing import Any


def validate_base_url(base_url: str) -> str:
    """Validate an API root; plain HTTP is permitted only for loopback hosts."""
    parsed = urlsplit(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("base_url must be an absolute HTTP(S) URL")
    try:
        parsed.port
    except ValueError as exc:
        raise ValueError("base_url contains an invalid port") from exc
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain credentials, a query, or a fragment")
    if parsed.scheme == "http":
        host = parsed.hostname.lower()
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = host == "localhost"
        if not is_loopback:
            raise ValueError("Non-loopback endpoints must use HTTPS")
    if parsed.path and not parsed.path.startswith("/"):
        raise ValueError("base_url path is invalid")
    return base_url.strip().rstrip("/")


def call_openai_compatible(
    base_url: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    api_key: str = "",
    max_tokens: int = 600,
    timeout: float = 30.0,
) -> str:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint."""
    validated_base_url = validate_base_url(base_url)
    endpoint = validated_base_url + "/chat/completions"
    token_limit_field = (
        "max_completion_tokens"
        if urlsplit(validated_base_url).hostname == "api.openai.com"
        else "max_tokens"
    )
    payload = {
        "model": model,
        token_limit_field: max_tokens,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data: Any = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Compatible provider returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Compatible provider is unavailable") from exc
    except http.client.HTTPException as exc:
        raise RuntimeError("Compatible provider returned an invalid HTTP response") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Compatible provider returned invalid JSON") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Compatible provider returned an invalid response")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError("Compatible provider returned no completion choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise RuntimeError("Compatible provider returned no completion message")
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        text_parts = [part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)]
        return "\n".join(text_parts).strip()
    raise RuntimeError("Compatible provider returned unsupported completion content")
