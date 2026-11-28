from __future__ import annotations

import base64
import json
import unittest
import urllib.parse
from email.parser import BytesParser
from email.policy import SMTP
from unittest.mock import patch

from channels.google.tools import (
    DraftPreviewStore,
    GmailDraftClient,
    GmailDraftError,
    GmailDraftService,
    validate_draft,
)


class FakeOAuth:
    def __init__(self) -> None:
        self.access_calls = 0

    def access_token(self) -> str:
        self.access_calls += 1
        return "test-bearer"

    def status(self) -> dict:
        return {"connected": False, "draft_only": True}


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return b'{"id":"draft-123"}'


class FakeDraftClient:
    def create_draft(self, _access_token: str, draft: dict[str, str]) -> str:
        assert draft["subject"] == "Subject"
        return "draft-test"


class GmailDraftTests(unittest.TestCase):
    def test_validates_one_recipient_and_rejects_header_injection(self) -> None:
        draft = validate_draft("Ada <ada@example.com>", "Project update", "Plain text only")
        self.assertEqual(draft["to"], "Ada <ada@example.com>")

        for recipient in ("", "a@example.com,b@example.com", "a@example.com\r\nBcc: x@y.com"):
            with self.subTest(recipient=recipient):
                with self.assertRaises(GmailDraftError):
                    validate_draft(recipient, "Subject", "Body")
        with self.assertRaisesRegex(GmailDraftError, "Subject"):
            validate_draft("a@example.com", "Subject\nBcc: b@example.com", "Body")

    def test_preview_is_single_use_and_does_not_request_an_access_token(self) -> None:
        oauth = FakeOAuth()
        service = GmailDraftService(oauth, client=FakeDraftClient())
        preview = service.preview("a@example.com", "Subject", "Body")

        self.assertEqual(preview["preview"]["body"], "Body")
        self.assertEqual(oauth.access_calls, 0)
        result = service.confirm(preview["preview_id"])
        self.assertEqual(result["status"], "draft_created")
        self.assertEqual(result["draft_id"], "draft-test")
        self.assertEqual(oauth.access_calls, 1)
        with self.assertRaisesRegex(GmailDraftError, "expired or was already confirmed"):
            service.confirm(preview["preview_id"])

    def test_expired_preview_cannot_be_confirmed(self) -> None:
        now = [0.0]
        previews = DraftPreviewStore(clock=lambda: now[0], ttl_s=2)
        result = previews.create({"to": "a@example.com", "subject": "subject", "body": "body"})
        now[0] = 3.0
        with self.assertRaisesRegex(GmailDraftError, "expired"):
            previews.consume(result["preview_id"])

    def test_gmail_client_uses_drafts_endpoint_and_plain_text_mime(self) -> None:
        draft = validate_draft("a@example.com", "Update", "Hello from JARVIS")
        with patch("channels.google.tools.urllib.request.urlopen", return_value=FakeResponse()) as urlopen:
            draft_id = GmailDraftClient().create_draft("test-bearer", draft)

        self.assertEqual(draft_id, "draft-123")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://gmail.googleapis.com/gmail/v1/users/me/drafts")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-bearer")
        self.assertNotIn("/messages/send", request.full_url)
        payload = json.loads(request.data)
        raw = payload["message"]["raw"]
        message = BytesParser(policy=SMTP).parsebytes(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        )
        self.assertEqual(message["To"], "a@example.com")
        self.assertEqual(message["Subject"], "Update")
        self.assertIn("Hello from JARVIS", message.get_content())


if __name__ == "__main__":
    unittest.main()
