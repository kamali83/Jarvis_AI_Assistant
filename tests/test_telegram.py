from __future__ import annotations

import json
import tempfile
import urllib.error
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from channels.telegram import TelegramClient, TelegramError, TelegramService
from core.tools import ToolApprovalManager, ToolAuditLog
from core.workflows import WorkflowManager

BOT_TOKEN = "123456:abcdefghijklmnopqrstuvwxyzABCDE12"


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, amount: int = -1) -> bytes:
        return self.payload if amount < 0 else self.payload[:amount]


class FakeTelegramService:
    def __init__(self) -> None:
        self.sent = []

    def approval_summary(self, text: str) -> str:
        return f"Send Telegram message to configured target: {text[:100]}"

    def send_message(self, text: str) -> dict:
        self.sent.append(text)
        return {"message_id": "42", "status": "sent"}


class TelegramTests(unittest.TestCase):
    def test_send_tool_is_disabled_by_default_and_requires_external_write_approval(self) -> None:
        tools = server.TOOLS.manifest(set())["tools"]
        tool = next(item for item in tools if item["id"] == "telegram.send_message")
        self.assertFalse(tool["enabled"])
        self.assertEqual(tool["risk_class"], "external_write")
        self.assertTrue(tool["approval_required"])
        self.assertTrue(tool["workflow_allowed"])
        self.assertNotIn("chat_id", tool["input_schema"]["properties"])

    def test_client_sends_only_after_caller_approval_and_returns_a_minimal_receipt(self) -> None:
        with patch(
            "channels.telegram.urllib.request.urlopen",
            return_value=FakeResponse({"ok": True, "result": {"message_id": 42, "chat": {"id": 991}}}),
        ) as urlopen:
            result = TelegramClient().send_message(BOT_TOKEN, "-100123456", "Review starts at 10:00.")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            request.full_url,
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        )
        self.assertEqual(json.loads(request.data), {
            "chat_id": "-100123456",
            "text": "Review starts at 10:00.",
        })
        self.assertEqual(result, {"message_id": "42", "status": "sent"})
        self.assertNotIn("chat_id", result)
        self.assertNotIn("bot_token", result)

    def test_invalid_configuration_and_messages_fail_before_network_access(self) -> None:
        with patch("channels.telegram.urllib.request.urlopen") as urlopen:
            for token, chat_id, text in (
                ("invalid-token", "123456", "Hello"),
                (BOT_TOKEN, "123 456", "Hello"),
                (BOT_TOKEN, "123456", "\x00bad"),
                (BOT_TOKEN, "123456", "x" * 4097),
            ):
                with self.subTest(token=token, chat_id=chat_id, text_length=len(text)):
                    with self.assertRaises(TelegramError):
                        TelegramClient().send_message(token, chat_id, text)
            urlopen.assert_not_called()

    def test_http_error_is_sanitized_and_does_not_leak_the_bot_token(self) -> None:
        error = urllib.error.HTTPError(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", 403, "Forbidden", None, None
        )
        with patch("channels.telegram.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(TelegramError, "HTTP 403") as raised:
                TelegramClient().send_message(BOT_TOKEN, "123456", "Hello")
        self.assertNotIn(BOT_TOKEN, str(raised.exception))

    def test_status_masks_destination_and_never_returns_the_token(self) -> None:
        service = TelegramService(
            token=lambda: BOT_TOKEN,
            chat_id=lambda: "-100123456789",
        )
        status = service.status()
        self.assertEqual(status, {"configured": True, "destination_hint": "…6789"})
        self.assertNotIn(BOT_TOKEN, json.dumps(status))

        summary = service.approval_summary("Reviewed update")
        self.assertIn("-100123456789", summary)
        self.assertIn("Reviewed update", summary)
        self.assertNotIn(BOT_TOKEN, summary)

    def test_external_message_waits_for_workflow_approval_and_audit_omits_content(self) -> None:
        telegram = FakeTelegramService()
        enabled = {"telegram.send_message"}
        raw_plan = {
            "summary": "Send the prepared status update",
            "steps": [{
                "id": "send",
                "tool_id": "telegram.send_message",
                "arguments": {"text": "Release review moved to tomorrow."},
            }],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            audit = ToolAuditLog(Path(temp_dir) / "tool-audit.jsonl")
            approvals = ToolApprovalManager(server.TOOLS, audit)
            workflows = WorkflowManager(server.TOOLS, approvals)
            with patch("server.TELEGRAM", telegram):
                plan = workflows.plan(
                    "Send the release update through Telegram",
                    enabled,
                    planner=lambda _task, _tools: json.dumps(raw_plan),
                )
                self.assertEqual(telegram.sent, [])
                waiting = workflows.start(plan["workflow_id"], enabled, True)
                self.assertEqual(waiting["state"], "awaiting_approval")
                self.assertEqual(waiting["steps"][0]["approval_arguments"], raw_plan["steps"][0]["arguments"])
                self.assertEqual(telegram.sent, [])
                completed = workflows.approve_step(
                    plan["workflow_id"],
                    waiting["pending_approval"]["approval_id"],
                    enabled,
                    True,
                )

            self.assertEqual(completed["state"], "completed")
            self.assertEqual(telegram.sent, ["Release review moved to tomorrow."])
            audit_text = audit._path.read_text(encoding="utf-8")
            self.assertNotIn("Release review moved", audit_text)
            self.assertNotIn(BOT_TOKEN, audit_text)
            self.assertIn('"event":"succeeded"', audit_text)


if __name__ == "__main__":
    unittest.main()
