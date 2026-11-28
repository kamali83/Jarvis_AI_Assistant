from __future__ import annotations

import json
import tempfile
import urllib.error
import urllib.parse
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from channels.google.read import (
    CALENDAR_EVENTS_URL,
    GMAIL_MESSAGES_URL,
    GoogleReadClient,
    GoogleReadError,
)
from core.tools import ToolApprovalManager, ToolAuditLog
from core.workflows import WorkflowManager


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, amount: int = -1) -> bytes:
        return self.payload if amount < 0 else self.payload[:amount]


class FakeGoogleReadService:
    def __init__(self) -> None:
        self.calls = []

    def search_gmail(self, query: str, limit: int) -> dict:
        self.calls.append(("gmail", query, limit))
        return {
            "messages": [{
                "from": "ada@example.test",
                "subject": "Launch", "date": "2030-01-01", "snippet": "review scheduled",
            }],
            "more_results_available": False,
        }

    def list_calendar_events(self, time_min: str, time_max: str, limit: int) -> dict:
        self.calls.append(("calendar", time_min, time_max, limit))
        return {
            "events": [{
                "summary": "Launch review", "start": time_min,
                "end": time_max, "location": "Room 2",
            }],
            "more_results_available": False,
        }


class GoogleReadTests(unittest.TestCase):
    def test_gmail_search_fetches_only_bounded_metadata_and_snippet(self) -> None:
        responses = [
            FakeResponse({"messages": [{"id": "message_1", "threadId": "thread_1"}], "nextPageToken": "next"}),
            FakeResponse({
                "id": "message_1",
                "threadId": "thread_1",
                "snippet": "A short preview\nwith a control character.",
                "payload": {"headers": [
                    {"name": "From", "value": "Ada <ada@example.test>"},
                    {"name": "Subject", "value": "Launch review"},
                    {"name": "Date", "value": "Tue, 01 Jan 2030 12:00:00 +0000"},
                    {"name": "X-Private", "value": "must not be returned"},
                ]},
                "body": {"data": "must not be returned"},
            }),
        ]
        with patch("channels.google.read.urllib.request.urlopen", side_effect=responses) as urlopen:
            result = GoogleReadClient().search_gmail("test-token", "from:ada@example.test subject:launch", 1)

        self.assertEqual(result["messages"], [{
            "from": "Ada <ada@example.test>",
            "subject": "Launch review",
            "date": "Tue, 01 Jan 2030 12:00:00 +0000",
            "snippet": "A short preview with a control character.",
        }])
        self.assertTrue(result["more_results_available"])
        list_request, detail_request = [call.args[0] for call in urlopen.call_args_list]
        self.assertEqual(list_request.get_method(), "GET")
        self.assertEqual(detail_request.get_method(), "GET")
        self.assertEqual(list_request.get_header("Authorization"), "Bearer test-token")
        list_query = urllib.parse.parse_qs(urllib.parse.urlsplit(list_request.full_url).query)
        detail_query = urllib.parse.parse_qs(urllib.parse.urlsplit(detail_request.full_url).query)
        self.assertEqual(urllib.parse.urlsplit(list_request.full_url).path, GMAIL_MESSAGES_URL.removeprefix("https://gmail.googleapis.com"))
        self.assertEqual(list_query["q"], ["from:ada@example.test subject:launch"])
        self.assertEqual(detail_query["format"], ["metadata"])
        self.assertEqual(detail_query["metadataHeaders"], ["From", "Subject", "Date"])
        self.assertNotIn("send", detail_request.full_url)
        self.assertNotIn("body", json.dumps(result))
        self.assertNotIn("must not be returned", json.dumps(result))

    def test_calendar_events_are_read_only_bounded_and_minimized(self) -> None:
        response = FakeResponse({
            "items": [{
                "id": "event_1",
                "summary": "Design review",
                "description": "private notes are excluded",
                "location": "Room 2",
                "start": {"dateTime": "2030-01-01T10:00:00-08:00"},
                "end": {"dateTime": "2030-01-01T10:30:00-08:00"},
                "htmlLink": "https://calendar.example.invalid/event",
            }],
            "nextPageToken": "next",
        })
        with patch("channels.google.read.urllib.request.urlopen", return_value=response) as urlopen:
            result = GoogleReadClient().list_calendar_events(
                "test-token", "2030-01-01T00:00:00Z", "2030-01-03T00:00:00Z", 1
            )

        self.assertEqual(result["events"], [{
            "summary": "Design review",
            "start": "2030-01-01T10:00:00-08:00",
            "end": "2030-01-01T10:30:00-08:00",
            "location": "Room 2",
        }])
        self.assertTrue(result["more_results_available"])
        request = urlopen.call_args.args[0]
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
        self.assertEqual(urllib.parse.urlsplit(request.full_url).path, CALENDAR_EVENTS_URL.removeprefix("https://www.googleapis.com"))
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(params["singleEvents"], ["true"])
        self.assertEqual(params["orderBy"], ["startTime"])
        self.assertNotIn("description", json.dumps(result))
        self.assertNotIn("htmlLink", json.dumps(result))

    def test_invalid_queries_ranges_and_ids_fail_before_unbounded_access(self) -> None:
        client = GoogleReadClient()
        with patch("channels.google.read.urllib.request.urlopen") as urlopen:
            for query in ("", "x\nq:all"):
                with self.subTest(query=query), self.assertRaises(GoogleReadError):
                    client.search_gmail("token", query)
            with self.assertRaisesRegex(GoogleReadError, "31 days"):
                client.list_calendar_events("token", "2030-01-01T00:00:00Z", "2030-02-02T00:00:00Z")
            with self.assertRaisesRegex(GoogleReadError, "timezone"):
                client.list_calendar_events("token", "2030-01-01T00:00:00", "2030-01-02T00:00:00Z")
            with self.assertRaisesRegex(GoogleReadError, "limit"):
                client.search_gmail("token", "subject:test", True)
            urlopen.assert_not_called()

    def test_untrusted_message_ids_and_api_errors_are_rejected_safely(self) -> None:
        with patch(
            "channels.google.read.urllib.request.urlopen",
            return_value=FakeResponse({"messages": [{"id": "../../config.json", "threadId": "thread"}]}),
        ) as urlopen:
            with self.assertRaisesRegex(GoogleReadError, "invalid message ID"):
                GoogleReadClient().search_gmail("token", "subject:test")
            self.assertEqual(urlopen.call_count, 1)

        error = urllib.error.HTTPError(GMAIL_MESSAGES_URL, 403, "Forbidden", None, None)
        with patch("channels.google.read.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(GoogleReadError, "HTTP 403") as raised:
                GoogleReadClient().search_gmail("token", "subject:test")
            self.assertNotIn("Forbidden", str(raised.exception))

    def test_oversized_google_response_is_rejected(self) -> None:
        response = FakeResponse({})
        response.payload = b"{" + b" " * (256 * 1024) + b"}"
        with patch("channels.google.read.urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(GoogleReadError, "size limit"):
                GoogleReadClient().search_gmail("token", "subject:test")

    def test_google_reads_run_only_after_explicit_workflow_start_and_are_audited_without_arguments(self) -> None:
        read_service = FakeGoogleReadService()
        enabled = {"google.gmail.search", "google.calendar.list_events"}
        raw_plan = {
            "summary": "Check launch messages and calendar",
            "steps": [
                {"id": "mail", "tool_id": "google.gmail.search", "arguments": {"query": "subject:launch", "limit": 1}},
                {
                    "id": "events",
                    "tool_id": "google.calendar.list_events",
                    "arguments": {
                        "time_min": "2030-01-01T00:00:00Z",
                        "time_max": "2030-01-02T00:00:00Z",
                        "limit": 1,
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            audit = ToolAuditLog(Path(temp_dir) / "tool-audit.jsonl")
            approvals = ToolApprovalManager(server.TOOLS, audit)
            workflows = WorkflowManager(server.TOOLS, approvals)
            with patch("server.GOOGLE_READ", read_service):
                plan = workflows.plan(
                    "Review launch email and schedule",
                    enabled,
                    planner=lambda _task, _tools: json.dumps(raw_plan),
                )
                self.assertEqual(read_service.calls, [])
                completed = workflows.start(plan["workflow_id"], enabled, True)

            self.assertEqual(completed["state"], "completed")
            self.assertEqual([call[0] for call in read_service.calls], ["gmail", "calendar"])
            audit_text = audit._path.read_text(encoding="utf-8")
            self.assertNotIn("subject:launch", audit_text)
            self.assertNotIn("2030-01-01", audit_text)
            self.assertIn('"event":"read_only_succeeded"', audit_text)


if __name__ == "__main__":
    unittest.main()
