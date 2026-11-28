"""Approval-gated outbound Retell calls to one locally configured destination."""

from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.request
from typing import Any, Callable

RETELL_API_ROOT = "https://api.retellai.com/v2"
RETELL_TIMEOUT_S = 15.0
MAX_RETELL_RESPONSE_BYTES = 64 * 1024
MAX_RETELL_REQUEST_BYTES = 16 * 1024
MAX_HEADLINE_CHARS = 240
MAX_NOTES_CHARS = 3000
E164_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{5,255}$")
RETELL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
CALL_STATUSES = frozenset({"registered", "not_connected", "ongoing", "ended", "error"})


class RetellError(ValueError):
    """A Retell configuration, request, or call receipt error."""


def _validate_api_key(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 512
        or any(ord(char) < 33 or ord(char) > 126 for char in value)
    ):
        raise RetellError("Configure a valid RETELL_API_KEY")
    return value


def _validate_phone_number(value: Any, setting: str) -> str:
    if not isinstance(value, str) or not E164_RE.fullmatch(value):
        raise RetellError(f"Configure {setting} as an E.164 phone number")
    return value


def _validate_agent_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise RetellError("Configure a valid JARVIS_RETELL_AGENT_ID")
    if any(ord(char) < 33 or ord(char) > 126 for char in value):
        raise RetellError("Configure a valid JARVIS_RETELL_AGENT_ID")
    return value


def validate_call_content(headline: Any, notes: Any) -> dict[str, str]:
    if (
        not isinstance(headline, str)
        or not headline.strip()
        or len(headline) > MAX_HEADLINE_CHARS
    ):
        raise RetellError(f"Headline must contain 1 to {MAX_HEADLINE_CHARS} characters")
    if not isinstance(notes, str) or len(notes) > MAX_NOTES_CHARS:
        raise RetellError(f"Notes must be at most {MAX_NOTES_CHARS} characters")
    if any(
        (ord(char) < 32 and char not in "\n\t") or ord(char) == 127
        for char in headline + notes
    ):
        raise RetellError("Call content contains unsupported control characters")
    try:
        headline.encode("utf-8")
        notes.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise RetellError("Call content must be valid Unicode text") from exc
    return {"headline": headline.strip(), "notes": notes.strip()}


class RetellClient:
    def __init__(self, timeout_s: float = RETELL_TIMEOUT_S) -> None:
        if not 1 <= timeout_s <= 30:
            raise ValueError("Retell timeout must be between 1 and 30 seconds")
        self._timeout_s = timeout_s

    def create_phone_call(
        self,
        api_key: Any,
        from_number: Any,
        to_number: Any,
        agent_id: Any,
        headline: Any,
        notes: Any,
        idempotency_key: Any,
    ) -> dict[str, str]:
        api_key = _validate_api_key(api_key)
        from_number = _validate_phone_number(from_number, "JARVIS_RETELL_FROM_NUMBER")
        to_number = _validate_phone_number(to_number, "JARVIS_RETELL_TO_NUMBER")
        agent_id = _validate_agent_id(agent_id)
        content = validate_call_content(headline, notes)
        if not isinstance(idempotency_key, str) or not IDEMPOTENCY_KEY_RE.fullmatch(idempotency_key):
            raise RetellError("A valid call idempotency key is required")

        payload = {
            "idempotency_key": idempotency_key,
            "from_number": from_number,
            "to_number": to_number,
            "override_agent_id": agent_id,
            "retell_llm_dynamic_variables": content,
        }
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(body) > MAX_RETELL_REQUEST_BYTES:
            raise RetellError("Retell call request exceeds the size limit")
        request = urllib.request.Request(
            f"{RETELL_API_ROOT}/create-phone-call",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                if response.status not in (200, 201):
                    raise RetellError(f"Retell call creation failed (HTTP {response.status})")
                raw = response.read(MAX_RETELL_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RETELL_RESPONSE_BYTES:
                    raise RetellError("Retell response exceeded the size limit")
                result = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            raise RetellError(
                f"Retell call creation failed (HTTP {status}); check call history before retrying"
            ) from None
        except RetellError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RetellError(
                "Retell call outcome is unknown; check call history before retrying"
            ) from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RetellError("Retell returned invalid call data") from None
        if not isinstance(result, dict):
            raise RetellError("Retell did not confirm the call")
        call_id = result.get("call_id")
        if not isinstance(call_id, str) or not call_id or len(call_id) > 128:
            raise RetellError("Retell did not return a valid call receipt")
        return {"call_id": call_id, "status": "initiated"}

    def _get_resource(self, api_key: str, path: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"https://api.retellai.com{path}",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                raw = response.read(MAX_RETELL_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RETELL_RESPONSE_BYTES:
                    raise RetellError("Retell response exceeded the size limit")
                result = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            if status == 404:
                raise RetellError("Retell resource was not found") from None
            raise RetellError(f"Retell lookup failed (HTTP {status})") from None
        except RetellError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RetellError("Retell service is unavailable") from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RetellError("Retell returned invalid lookup data") from None
        if not isinstance(result, dict):
            raise RetellError("Retell returned invalid lookup data")
        return result

    def get_call_status(self, api_key: Any, call_id: Any) -> dict[str, Any]:
        api_key = _validate_api_key(api_key)
        if not isinstance(call_id, str) or not RETELL_ID_RE.fullmatch(call_id):
            raise RetellError("Provide a valid Retell call ID")
        result = self._get_resource(api_key, f"/v2/get-call/{call_id}")
        if result.get("call_id") != call_id:
            raise RetellError("Retell call response did not match the requested call")
        status = result.get("call_status")
        if status not in CALL_STATUSES:
            raise RetellError("Retell returned an unsupported call status")
        call_type = result.get("call_type")
        direction = result.get("direction")
        duration_ms = result.get("duration_ms")
        response: dict[str, Any] = {
            "call_id": call_id,
            "call_status": status,
            "call_type": call_type if call_type in {"phone_call", "web_call"} else "unknown",
        }
        if direction in {"inbound", "outbound"}:
            response["direction"] = direction
        if isinstance(duration_ms, int) and not isinstance(duration_ms, bool) and 0 <= duration_ms <= 86_400_000:
            response["duration_ms"] = duration_ms
        return response

    def get_agent_status(self, api_key: Any, agent_id: Any) -> dict[str, Any]:
        api_key = _validate_api_key(api_key)
        agent_id = _validate_agent_id(agent_id)
        result = self._get_resource(api_key, f"/get-agent/{agent_id}")
        if result.get("agent_id") != agent_id:
            raise RetellError("Retell agent response did not match the configured agent")
        version = result.get("version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 0:
            raise RetellError("Retell returned an invalid agent version")
        response_engine = result.get("response_engine")
        engine_type = response_engine.get("type") if isinstance(response_engine, dict) else None
        return {
            "agent_configured": True,
            "agent_matches": True,
            "version": version,
            "published": result.get("is_published") is True,
            "voice_configured": isinstance(result.get("voice_id"), str) and bool(result["voice_id"]),
            "response_engine_configured": isinstance(engine_type, str) and bool(engine_type),
        }


class RetellService:
    def __init__(
        self,
        client: RetellClient | None = None,
        api_key: Callable[[], str] | None = None,
        from_number: Callable[[], str] | None = None,
        to_number: Callable[[], str] | None = None,
        agent_id: Callable[[], str] | None = None,
    ) -> None:
        self._client = client or RetellClient()
        self._api_key = api_key or (lambda: os.environ.get("RETELL_API_KEY", "").strip())
        self._from_number = from_number or (
            lambda: os.environ.get("JARVIS_RETELL_FROM_NUMBER", "").strip()
        )
        self._to_number = to_number or (
            lambda: os.environ.get("JARVIS_RETELL_TO_NUMBER", "").strip()
        )
        self._agent_id = agent_id or (
            lambda: os.environ.get("JARVIS_RETELL_AGENT_ID", "").strip()
        )

    def _configuration(self) -> dict[str, str]:
        return {
            "api_key": _validate_api_key(self._api_key()),
            "from_number": _validate_phone_number(
                self._from_number(), "JARVIS_RETELL_FROM_NUMBER"
            ),
            "to_number": _validate_phone_number(
                self._to_number(), "JARVIS_RETELL_TO_NUMBER"
            ),
            "agent_id": _validate_agent_id(self._agent_id()),
        }

    def status(self) -> dict[str, Any]:
        try:
            config = self._configuration()
        except RetellError as exc:
            return {"configured": False, "error": str(exc)}
        return {
            "configured": True,
            "destination_hint": f"…{config['to_number'][-4:]}",
        }

    def call_me(self, headline: Any, notes: Any) -> dict[str, str]:
        config = self._configuration()
        content = validate_call_content(headline, notes)
        return self._client.create_phone_call(
            config["api_key"],
            config["from_number"],
            config["to_number"],
            config["agent_id"],
            content["headline"],
            content["notes"],
            secrets.token_urlsafe(24),
        )

    def approval_summary(self, headline: Any, notes: Any) -> str:
        config = self._configuration()
        content = validate_call_content(headline, notes)
        return (
            f"Start a billable Retell AI call from {config['from_number']} "
            f"to {config['to_number']} using headline: {content['headline']}. "
            f"Notes to share: {content['notes']}"
        )

    def verify_agent_setup(self) -> dict[str, Any]:
        config = self._configuration()
        return self._client.get_agent_status(config["api_key"], config["agent_id"])

    def get_call_status(self, call_id: Any) -> dict[str, Any]:
        api_key = _validate_api_key(self._api_key())
        return self._client.get_call_status(api_key, call_id)
