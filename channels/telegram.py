"""Explicit, single-destination Telegram text-message sending."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable

TELEGRAM_API_ROOT = "https://api.telegram.org/bot"
TELEGRAM_TIMEOUT_S = 8.0
MAX_TELEGRAM_RESPONSE_BYTES = 64 * 1024
MAX_MESSAGE_CHARS = 4096
BOT_TOKEN_RE = re.compile(r"^[0-9]{5,}:[A-Za-z0-9_-]{20,}$")
CHAT_ID_RE = re.compile(r"^(?:-?[0-9]{1,20}|@[A-Za-z0-9_]{5,32})$")


class TelegramError(ValueError):
    """A Telegram configuration or send operation failed safely."""


def validate_bot_token(token: Any) -> str:
    if not isinstance(token, str) or not BOT_TOKEN_RE.fullmatch(token):
        raise TelegramError("Configure a valid JARVIS_TELEGRAM_BOT_TOKEN")
    return token


def validate_chat_id(chat_id: Any) -> str:
    if not isinstance(chat_id, str) or not CHAT_ID_RE.fullmatch(chat_id):
        raise TelegramError("Configure a valid JARVIS_TELEGRAM_CHAT_ID")
    return chat_id


def validate_message(text: Any) -> str:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_MESSAGE_CHARS:
        raise TelegramError(f"Message must contain 1 to {MAX_MESSAGE_CHARS} characters")
    if any((ord(char) < 32 and char not in "\n\t") or ord(char) == 127 for char in text):
        raise TelegramError("Message contains unsupported control characters")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise TelegramError("Message must be valid Unicode text") from exc
    return text


class TelegramClient:
    def __init__(self, timeout_s: float = TELEGRAM_TIMEOUT_S) -> None:
        if not 1 <= timeout_s <= 15:
            raise ValueError("Telegram timeout must be between 1 and 15 seconds")
        self._timeout_s = timeout_s

    def send_message(self, token: Any, chat_id: Any, text: Any) -> dict[str, Any]:
        token = validate_bot_token(token)
        chat_id = validate_chat_id(chat_id)
        message = validate_message(text)
        body = json.dumps(
            {"chat_id": chat_id, "text": message},
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        if len(body) > MAX_MESSAGE_CHARS * 4 + 1024:
            raise TelegramError("Telegram request exceeds the size limit")
        request = urllib.request.Request(
            f"{TELEGRAM_API_ROOT}{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                raw = response.read(MAX_TELEGRAM_RESPONSE_BYTES + 1)
                if len(raw) > MAX_TELEGRAM_RESPONSE_BYTES:
                    raise TelegramError("Telegram response exceeded the size limit")
                payload = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise TelegramError(f"Telegram send failed (HTTP {status}); check the configured chat before retrying") from None
        except TelegramError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            raise TelegramError("Telegram service is unavailable; check the configured chat before retrying") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise TelegramError("Telegram returned invalid send data") from None
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            raise TelegramError("Telegram did not confirm the message")
        result = payload.get("result")
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if isinstance(message_id, bool) or not isinstance(message_id, int) or message_id <= 0:
            raise TelegramError("Telegram did not return a valid message receipt")
        return {"message_id": str(message_id), "status": "sent"}


class TelegramService:
    def __init__(
        self,
        client: TelegramClient | None = None,
        token: Callable[[], str] | None = None,
        chat_id: Callable[[], str] | None = None,
    ) -> None:
        self._client = client or TelegramClient()
        self._token = token or (lambda: os.environ.get("JARVIS_TELEGRAM_BOT_TOKEN", "").strip())
        self._chat_id = chat_id or (lambda: os.environ.get("JARVIS_TELEGRAM_CHAT_ID", "").strip())

    def send_message(self, text: Any) -> dict[str, Any]:
        return self._client.send_message(self._token(), self._chat_id(), text)

    def approval_summary(self, text: Any) -> str:
        validate_bot_token(self._token())
        destination = validate_chat_id(self._chat_id())
        message = validate_message(text)
        preview = message.replace("\n", " ")[:300]
        return f"Send Telegram message to {destination}: {preview}"

    def status(self) -> dict[str, Any]:
        token = self._token()
        destination = self._chat_id()
        try:
            validate_bot_token(token)
            validate_chat_id(destination)
        except TelegramError as exc:
            return {"configured": False, "error": str(exc)}
        suffix = destination[-4:]
        return {"configured": True, "destination_hint": f"…{suffix}"}
