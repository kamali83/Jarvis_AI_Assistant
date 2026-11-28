"""Draft-only Gmail tools; there is deliberately no send-message operation."""

from __future__ import annotations

import base64
import json
import re
import secrets
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import parseaddr
from threading import Lock
from typing import Any, Callable

from channels.google.oauth import GoogleOAuth, GoogleOAuthError

GMAIL_DRAFTS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
GMAIL_TIMEOUT_S = 15.0
MAX_TO_LENGTH = 254
MAX_SUBJECT_LENGTH = 255
MAX_BODY_LENGTH = 20000
PREVIEW_TTL_S = 600.0
MAX_PENDING_PREVIEWS = 32
HEADER_BREAK_RE = re.compile(r"[\r\n\x00]")


class GmailDraftError(ValueError):
    """A draft preview or draft-only Gmail operation failed safely."""


def validate_draft(to: Any, subject: Any, body: Any) -> dict[str, str]:
    if not isinstance(to, str) or not to.strip() or len(to) > MAX_TO_LENGTH or HEADER_BREAK_RE.search(to):
        raise GmailDraftError("Provide one valid recipient email address")
    address = parseaddr(to.strip())[1]
    if not address or "@" not in address or any(char in to for char in ",;\r\n"):
        raise GmailDraftError("Provide one valid recipient email address")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > MAX_SUBJECT_LENGTH or HEADER_BREAK_RE.search(subject):
        raise GmailDraftError(f"Subject is required and must be at most {MAX_SUBJECT_LENGTH} characters")
    if not isinstance(body, str) or not body.strip() or len(body) > MAX_BODY_LENGTH:
        raise GmailDraftError(f"Message body is required and must be at most {MAX_BODY_LENGTH} characters")
    return {"to": to.strip(), "subject": subject.strip(), "body": body.strip()}


class DraftPreviewStore:
    """Bounded, expiring, single-use preview confirmations held in memory."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        ttl_s: float = PREVIEW_TTL_S,
        max_previews: int = MAX_PENDING_PREVIEWS,
    ) -> None:
        if ttl_s <= 0 or max_previews < 1:
            raise ValueError("preview store limits must be positive")
        self._clock = clock
        self._ttl_s = ttl_s
        self._max_previews = max_previews
        self._lock = Lock()
        self._pending: dict[str, tuple[dict[str, str], float]] = {}

    def create(self, draft: dict[str, str]) -> dict[str, Any]:
        now = self._clock()
        with self._lock:
            self._pending = {
                key: value for key, value in self._pending.items() if value[1] > now
            }
            if len(self._pending) >= self._max_previews:
                raise GmailDraftError("Too many pending draft previews; confirm or wait for one to expire")
            preview_id = secrets.token_urlsafe(24)
            expires_at = now + self._ttl_s
            self._pending[preview_id] = (dict(draft), expires_at)
            return {
                "preview_id": preview_id,
                "expires_in_seconds": int(self._ttl_s),
                "preview": dict(draft),
            }

    def consume(self, preview_id: Any) -> dict[str, str]:
        if not isinstance(preview_id, str) or not preview_id or len(preview_id) > 128:
            raise GmailDraftError("A valid preview_id is required")
        with self._lock:
            item = self._pending.pop(preview_id, None)
        if item is None or item[1] <= self._clock():
            raise GmailDraftError("Draft preview expired or was already confirmed; preview it again")
        return item[0]

    def inspect(self, preview_id: Any) -> dict[str, str]:
        if not isinstance(preview_id, str) or not preview_id or len(preview_id) > 128:
            raise GmailDraftError("A valid preview_id is required")
        with self._lock:
            item = self._pending.get(preview_id)
            if item is None or item[1] <= self._clock():
                self._pending.pop(preview_id, None)
                raise GmailDraftError("Draft preview expired; preview it again")
            return dict(item[0])


class GmailDraftClient:
    """Create a Gmail draft and return only the resulting draft identifier."""

    def create_draft(self, access_token: str, draft: dict[str, str]) -> str:
        message = EmailMessage(policy=SMTP)
        message["To"] = draft["to"]
        message["Subject"] = draft["subject"]
        message.set_content(draft["body"])
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")
        request = urllib.request.Request(
            GMAIL_DRAFTS_URL,
            data=json.dumps({"message": {"raw": raw}}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=GMAIL_TIMEOUT_S) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise GmailDraftError(f"Gmail draft creation failed (HTTP {exc.code})") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GmailDraftError("Gmail draft service is unavailable; check Drafts before retrying") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GmailDraftError("Gmail returned an invalid draft response") from exc
        if not isinstance(result, dict) or not isinstance(result.get("id"), str) or not result["id"]:
            raise GmailDraftError("Gmail did not confirm the created draft")
        return result["id"]


class GmailDraftService:
    def __init__(
        self,
        oauth: GoogleOAuth,
        previews: DraftPreviewStore | None = None,
        client: GmailDraftClient | None = None,
    ) -> None:
        self._oauth = oauth
        self._previews = previews or DraftPreviewStore()
        self._client = client or GmailDraftClient()

    def preview(self, to: Any, subject: Any, body: Any) -> dict[str, Any]:
        return self._previews.create(validate_draft(to, subject, body))

    def confirm(self, preview_id: Any) -> dict[str, str]:
        access_token = self._oauth.access_token()
        draft = self._previews.consume(preview_id)
        draft_id = self._client.create_draft(access_token, draft)
        return {"draft_id": draft_id, "status": "draft_created"}

    def create_from_fields(self, to: Any, subject: Any, body: Any) -> dict[str, str]:
        draft = validate_draft(to, subject, body)
        access_token = self._oauth.access_token()
        draft_id = self._client.create_draft(access_token, draft)
        return {"draft_id": draft_id, "status": "draft_created"}

    def approval_summary(self, preview_id: Any) -> str:
        draft = self._previews.inspect(preview_id)
        return f"Create Gmail draft to {draft['to']} with subject: {draft['subject']}"

    def status(self) -> dict[str, Any]:
        return self._oauth.status()


def oauth_error_message(exc: Exception) -> str:
    if isinstance(exc, GoogleOAuthError):
        return str(exc)
    return "Gmail authorization failed; details were withheld"
