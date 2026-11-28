from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from core.tools import ToolApprovalManager, ToolAuditLog
from core.workflows import WorkflowManager


class FakeGmailWorkflow:
    def __init__(self) -> None:
        self.created = []

    def approval_summary(self, arguments: dict) -> str:
        return f"Create Gmail draft to {arguments['to']} with subject: {arguments['subject']}"

    def create_from_fields(self, to: str, subject: str, body: str) -> dict:
        self.created.append({"to": to, "subject": subject, "body": body})
        return {"draft_id": "fake-draft-id", "status": "draft_created"}


class WorkflowHttpTests(unittest.TestCase):
    def test_plan_runs_read_only_then_pauses_for_gmail_write_approval(self) -> None:
        enabled = {"jarvis.vault.search", "google.gmail.create_draft_from_plan"}
        raw_plan = {
            "summary": "Find release details and prepare an unsent email draft.",
            "steps": [
                {"id": "search", "tool_id": "jarvis.vault.search", "arguments": {"query": "release notes", "limit": 2}},
                {
                    "id": "draft",
                    "tool_id": "google.gmail.create_draft_from_plan",
                    "arguments": {
                        "to": "reviewer@example.test",
                        "subject": "Release notes",
                        "body": {"$ref": {"step_id": "search", "path": ["matches", 0, "excerpt"]}},
                    },
                },
            ],
        }
        gmail = FakeGmailWorkflow()
        notes = [{
            "id": 0,
            "label": "Release Notes",
            "group": "operations",
            "excerpt": "The release is ready for review.",
            "text": "The release is ready for review.",
        }]

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps({"enabled_tools": sorted(enabled)}), encoding="utf-8")
            audit = ToolAuditLog(Path(temp_dir) / "tool-audit.jsonl")
            approvals = ToolApprovalManager(server.TOOLS, audit)
            workflows = WorkflowManager(server.TOOLS, approvals)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.TOOL_APPROVALS", approvals),
                patch("server.WORKFLOWS", workflows),
                patch("server.GMAIL_DRAFTS", gmail),
                patch.object(server.NOTES_INDEX, "scan", return_value=notes),
                patch("server.call_workflow_planner", return_value=json.dumps(raw_plan)) as planner,
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    def post(path: str, payload: dict) -> dict:
                        request = urllib.request.Request(
                            base_url + path,
                            data=json.dumps(payload).encode("utf-8"),
                            headers={"Content-Type": "application/json", "Origin": base_url},
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=5) as response:
                            return json.loads(response.read())

                    plan = post("/workflows/plan", {"task": "Find release notes and prepare an email draft."})
                    self.assertEqual(plan["state"], "planned")
                    self.assertEqual(gmail.created, [])
                    available_ids = {tool["id"] for tool in planner.call_args.args[2]}
                    self.assertEqual(available_ids, enabled)

                    workflow_id = plan["workflow_id"]
                    try:
                        post("/workflows/start", {"workflow_id": workflow_id, "confirm": False})
                    except Exception as exc:
                        self.assertEqual(getattr(exc, "code", None), 409)
                    else:
                        self.fail("Workflow must not start without explicit confirmation")
                    self.assertEqual(gmail.created, [])

                    running = post("/workflows/start", {"workflow_id": workflow_id, "confirm": True})
                    self.assertEqual(running["state"], "awaiting_approval")
                    self.assertEqual(running["steps"][0]["state"], "completed")
                    self.assertEqual(running["steps"][1]["state"], "awaiting_approval")
                    self.assertEqual(
                        running["steps"][1]["approval_arguments"]["body"],
                        "The release is ready for review.",
                    )
                    self.assertEqual(gmail.created, [])

                    approval_id = running["pending_approval"]["approval_id"]
                    completed = post("/workflows/approve", {
                        "workflow_id": workflow_id,
                        "approval_id": approval_id,
                        "confirm": True,
                    })
                    self.assertEqual(completed["state"], "completed")
                    self.assertEqual(gmail.created[0]["body"], "The release is ready for review.")
                    self.assertEqual(completed["steps"][1]["result"]["status"], "draft_created")
                    audit_text = audit._path.read_text(encoding="utf-8")
                    self.assertNotIn("The release is ready for review.", audit_text)
                    self.assertIn('"event":"read_only_succeeded"', audit_text)
                    self.assertIn('"event":"succeeded"', audit_text)
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
