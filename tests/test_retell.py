from __future__ import annotations

import json
import io
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch

import server
from scripts import setup_retell
from channels.retell import RetellClient, RetellError, RetellService
from core.tools import ToolApprovalManager, ToolAuditLog
from core.workflows import WorkflowManager

API_KEY = "retell-secret-api-key-123456789"
FROM_NUMBER = "+14157774444"
TO_NUMBER = "+12137774445"
AGENT_ID = "retell-agent-123"


class FakeResponse:
    status = 201

    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, amount: int = -1) -> bytes:
        return self.payload if amount < 0 else self.payload[:amount]


class FakeRetellService:
    def __init__(self) -> None:
        self.calls = []

    def status(self) -> dict:
        return {"configured": True, "destination_hint": "…4445"}

    def approval_summary(self, headline: str, notes: str) -> str:
        return f"Call the configured owner with {headline}. Notes: {notes}"

    def call_me(self, headline: str, notes: str) -> dict:
        self.calls.append((headline, notes))
        return {"call_id": "retell-call-123", "status": "initiated"}


class RetellTests(unittest.TestCase):
    def make_service(self, client=None) -> RetellService:
        return RetellService(
            client=client,
            api_key=lambda: API_KEY,
            from_number=lambda: FROM_NUMBER,
            to_number=lambda: TO_NUMBER,
            agent_id=lambda: AGENT_ID,
        )

    def test_call_request_uses_fixed_numbers_and_returns_only_initiated_receipt(self) -> None:
        with patch(
            "channels.retell.urllib.request.urlopen",
            return_value=FakeResponse({"call_id": "retell-call-123", "call_status": "registered"}),
        ) as urlopen:
            result = self.make_service().call_me("The briefing is ready", "Calendar is clear.")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://api.retellai.com/v2/create-phone-call")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {API_KEY}")
        payload = json.loads(request.data)
        self.assertEqual(payload["from_number"], FROM_NUMBER)
        self.assertEqual(payload["to_number"], TO_NUMBER)
        self.assertEqual(payload["override_agent_id"], AGENT_ID)
        self.assertEqual(payload["retell_llm_dynamic_variables"], {
            "headline": "The briefing is ready",
            "notes": "Calendar is clear.",
        })
        self.assertRegex(payload["idempotency_key"], r"^[A-Za-z0-9_-]{5,255}$")
        self.assertEqual(result, {"call_id": "retell-call-123", "status": "initiated"})
        self.assertNotIn(API_KEY, json.dumps(result))
        self.assertNotIn("transcript", result)

    def test_invalid_numbers_and_content_fail_before_network_access(self) -> None:
        with patch("channels.retell.urllib.request.urlopen") as urlopen:
            with self.assertRaises(RetellError):
                RetellClient().create_phone_call(
                    API_KEY, FROM_NUMBER, "12345", AGENT_ID, "Headline", "Notes", "retry_12345"
                )
            with self.assertRaises(RetellError):
                self.make_service().call_me("\x00invalid", "Notes")
            with self.assertRaises(RetellError):
                self.make_service().call_me("Headline", "x" * 3001)
        urlopen.assert_not_called()

    def test_unknown_call_outcome_is_sanitized_and_not_automatically_retried(self) -> None:
        error = urllib.error.URLError("connection timed out")
        with patch("channels.retell.urllib.request.urlopen", side_effect=error) as urlopen:
            with self.assertRaisesRegex(RetellError, "outcome is unknown") as raised:
                self.make_service().call_me("The briefing is ready", "Calendar is clear.")
        self.assertEqual(urlopen.call_count, 1)
        self.assertNotIn(API_KEY, str(raised.exception))

    def test_status_masks_destination_and_approval_shows_full_call_content(self) -> None:
        service = self.make_service()
        status = service.status()
        self.assertEqual(status, {"configured": True, "destination_hint": "…4445"})
        self.assertNotIn(API_KEY, json.dumps(status))
        self.assertNotIn(TO_NUMBER, json.dumps(status))

        summary = service.approval_summary("The briefing is ready", "Calendar is clear.")
        self.assertIn(TO_NUMBER, summary)
        self.assertIn("The briefing is ready", summary)
        self.assertIn("Calendar is clear.", summary)
        self.assertNotIn(API_KEY, summary)

    def test_call_status_returns_only_bounded_safe_fields(self) -> None:
        payload = {
            "call_id": "retell-call-123",
            "call_status": "ended",
            "call_type": "phone_call",
            "direction": "outbound",
            "duration_ms": 12000,
            "from_number": FROM_NUMBER,
            "to_number": TO_NUMBER,
            "transcript": "private conversation text",
            "recording_url": "https://recording.example/private.wav",
        }
        with patch("channels.retell.urllib.request.urlopen", return_value=FakeResponse(payload)) as urlopen:
            result = self.make_service().get_call_status("retell-call-123")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "https://api.retellai.com/v2/get-call/retell-call-123")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {API_KEY}")
        self.assertEqual(result, {
            "call_id": "retell-call-123",
            "call_status": "ended",
            "call_type": "phone_call",
            "direction": "outbound",
            "duration_ms": 12000,
        })
        self.assertNotIn("transcript", result)
        self.assertNotIn(TO_NUMBER, json.dumps(result))

    def test_invalid_call_id_is_rejected_before_network_access(self) -> None:
        with patch("channels.retell.urllib.request.urlopen") as urlopen:
            with self.assertRaisesRegex(RetellError, "valid Retell call ID"):
                self.make_service().get_call_status("../other-account")
        urlopen.assert_not_called()

    def test_agent_setup_verification_is_read_only_and_returns_minimal_state(self) -> None:
        payload = {
            "agent_id": AGENT_ID,
            "version": 7,
            "is_published": True,
            "voice_id": "retell-voice",
            "response_engine": {"type": "retell-llm", "llm_id": "engine-id"},
            "agent_name": "Private account name",
            "webhook_url": "https://webhook.example/secret",
        }
        with patch("channels.retell.urllib.request.urlopen", return_value=FakeResponse(payload)) as urlopen:
            result = self.make_service().verify_agent_setup()

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, f"https://api.retellai.com/get-agent/{AGENT_ID}")
        self.assertEqual(result, {
            "agent_configured": True,
            "agent_matches": True,
            "version": 7,
            "published": True,
            "voice_configured": True,
            "response_engine_configured": True,
        })
        self.assertNotIn("webhook_url", result)
        self.assertNotIn("engine-id", json.dumps(result))

    def test_call_tool_is_disabled_by_default_and_requires_external_write_approval(self) -> None:
        definition = next(
            item for item in server.TOOLS.manifest(set())["tools"] if item["id"] == "phone.call_me"
        )
        self.assertFalse(definition["enabled"])
        self.assertEqual(definition["risk_class"], "external_write")
        self.assertTrue(definition["approval_required"])
        self.assertNotIn("to_number", definition["input_schema"]["properties"])
        self.assertNotIn("api_key", definition["input_schema"]["properties"])

    def test_workflow_cannot_place_call_until_explicit_approval(self) -> None:
        fake_retell = FakeRetellService()
        enabled = {"phone.call_me"}
        plan_source = {
            "summary": "Call with the approved briefing",
            "steps": [{
                "id": "call",
                "tool_id": "phone.call_me",
                "arguments": {
                    "headline": "The briefing is ready",
                    "notes": "Calendar is clear.",
                },
            }],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            audit = ToolAuditLog(Path(temp_dir) / "tool-audit.jsonl")
            approvals = ToolApprovalManager(server.TOOLS, audit)
            workflows = WorkflowManager(server.TOOLS, approvals)
            with patch("server.RETELL", fake_retell):
                plan = workflows.plan(
                    "Call me with the prepared briefing",
                    enabled,
                    planner=lambda _task, _tools: json.dumps(plan_source),
                )
                self.assertEqual(fake_retell.calls, [])
                waiting = workflows.start(plan["workflow_id"], enabled, True)
                self.assertEqual(waiting["state"], "awaiting_approval")
                self.assertEqual(fake_retell.calls, [])
                completed = workflows.approve_step(
                    plan["workflow_id"],
                    waiting["pending_approval"]["approval_id"],
                    enabled,
                    True,
                )

            self.assertEqual(completed["state"], "completed")
            self.assertEqual(fake_retell.calls, [("The briefing is ready", "Calendar is clear.")])
            self.assertEqual(completed["steps"][0]["result"], {
                "call_id": "retell-call-123",
                "status": "initiated",
            })
            audit_text = audit._path.read_text(encoding="utf-8")
            self.assertNotIn("The briefing is ready", audit_text)
            self.assertNotIn("Calendar is clear", audit_text)
            self.assertNotIn(API_KEY, audit_text)

    def test_phone_status_route_serves_only_configuration_state(self) -> None:
        fake_retell = FakeRetellService()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with (
            patch("server.RETELL", fake_retell),
            patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
        ):
            thread.start()
            try:
                with urllib.request.urlopen(f"http://{host}:{port}/phone/status", timeout=3) as response:
                    status = json.loads(response.read())
                self.assertEqual(status, {"configured": True, "destination_hint": "…4445"})
                self.assertNotIn(TO_NUMBER, json.dumps(status))
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()

    def test_phone_call_status_route_exposes_no_transcript_or_number(self) -> None:
        fake_status = {
            "call_id": "retell-call-123",
            "call_status": "ongoing",
            "call_type": "phone_call",
            "direction": "outbound",
        }
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps({"enabled_tools": ["phone.call_me"]}), encoding="utf-8")

            with (
                patch("server.RETELL.get_call_status", return_value=fake_status) as get_call_status,
                patch("server.CONFIG_PATH", config_path),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(
                        f"http://{host}:{port}/phone/calls/retell-call-123", timeout=3
                    ) as response:
                        payload = json.loads(response.read())
                    get_call_status.assert_called_once_with("retell-call-123")
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()

        self.assertEqual(payload, fake_status)
        self.assertNotIn("transcript", json.dumps(payload))
        self.assertNotIn(TO_NUMBER, json.dumps(payload))

    def test_phone_call_status_lookup_is_disabled_until_tool_is_allowlisted(self) -> None:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps({"enabled_tools": []}), encoding="utf-8")
            with (
                patch("server.RETELL.get_call_status") as get_call_status,
                patch("server.CONFIG_PATH", config_path),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            ):
                thread.start()
                try:
                    with self.assertRaises(urllib.error.HTTPError) as raised:
                        urllib.request.urlopen(
                            f"http://{host}:{port}/phone/calls/retell-call-123", timeout=3
                        )
                    self.assertEqual(raised.exception.code, 403)
                    raised.exception.close()
                    get_call_status.assert_not_called()
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()

    def test_retell_setup_defaults_to_offline_dry_run(self) -> None:
        with (
            patch.dict("os.environ", {
                "RETELL_API_KEY": API_KEY,
                "JARVIS_RETELL_FROM_NUMBER": FROM_NUMBER,
                "JARVIS_RETELL_TO_NUMBER": TO_NUMBER,
                "JARVIS_RETELL_AGENT_ID": AGENT_ID,
            }),
            patch("sys.argv", ["setup_retell.py"]),
            patch.object(RetellService, "verify_agent_setup", side_effect=AssertionError("dry-run must not call API")),
            patch("channels.retell.urllib.request.urlopen") as urlopen,
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                result = setup_retell.main()

        urlopen.assert_not_called()
        self.assertEqual(result, 0)
        self.assertIn("no network request made", output.getvalue())
        self.assertIn('"live_call_placed": false', output.getvalue())


if __name__ == "__main__":
    unittest.main()
