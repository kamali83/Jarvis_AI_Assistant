from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server


class FakeGoogleOAuth:
    def __init__(self) -> None:
        self.started_with = None
        self.exchanged = None

    def begin(self, redirect_uri: str) -> str:
        self.started_with = redirect_uri
        return "https://accounts.google.com/authorize?client_id=test"

    def exchange_callback(self, state: str, code: str, redirect_uri: str) -> None:
        self.exchanged = (state, code, redirect_uri)


class FakeDraftService:
    def __init__(self) -> None:
        self.confirmations = []

    def preview(self, to: str, subject: str, body: str) -> dict:
        return {
            "preview_id": "preview-once",
            "expires_in_seconds": 600,
            "preview": {"to": to, "subject": subject, "body": body},
        }

    def confirm(self, preview_id: str) -> dict:
        self.confirmations.append(preview_id)
        return {"draft_id": "draft-123", "status": "draft_created"}


class FakeApprovalManager:
    def __init__(self, drafts: FakeDraftService) -> None:
        self.drafts = drafts
        self.pending = {}

    def propose(self, tool_id: str, arguments: dict, enabled_tools: set[str]) -> dict:
        self.pending["approval-once"] = (tool_id, arguments)
        return {"approval_id": "approval-once", "summary": "Create test Gmail draft"}

    def approve_and_execute(self, approval_id: str, enabled_tools: set[str], explicit_confirmation: bool) -> dict:
        self.explicit_confirmation = explicit_confirmation
        _tool_id, arguments = self.pending.pop(approval_id)
        return self.drafts.confirm(arguments["preview_id"])


class GoogleHttpTests(unittest.TestCase):
    def test_local_oauth_callback_and_approval_gated_draft_routes(self) -> None:
        oauth = FakeGoogleOAuth()
        drafts = FakeDraftService()
        approvals = FakeApprovalManager(drafts)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(
                json.dumps({"enabled_tools": [server.GMAIL_DRAFT_TOOL_ID]}), encoding="utf-8"
            )
            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.GOOGLE_OAUTH", oauth),
                patch("server.GMAIL_DRAFTS", drafts),
                patch("server.TOOL_APPROVALS", approvals),
                patch("server.PORT", port),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(base_url + "/google/oauth/start", timeout=3) as response:
                        start = json.loads(response.read())
                    self.assertEqual(start["authorization_url"], "https://accounts.google.com/authorize?client_id=test")
                    self.assertEqual(oauth.started_with, f"http://127.0.0.1:{port}/google/oauth/callback")

                    with urllib.request.urlopen(
                        base_url + "/google/oauth/callback?state=opaque&code=temporary-code", timeout=3
                    ) as callback:
                        self.assertEqual(callback.status, 200)
                        self.assertTrue(callback.url.endswith("/?gmail=connected"))
                    self.assertEqual(oauth.exchanged, (
                        "opaque", "temporary-code", f"http://127.0.0.1:{port}/google/oauth/callback"
                    ))

                    def post(payload: dict, include_origin: bool = True) -> dict:
                        headers = {"Content-Type": "application/json"}
                        if include_origin:
                            headers["Origin"] = base_url
                        request = urllib.request.Request(
                            base_url + "/google/drafts",
                            data=json.dumps(payload).encode("utf-8"),
                            headers=headers,
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            return json.loads(response.read())

                    preview = post({
                        "action": "preview",
                        "to": "person@example.com",
                        "subject": "Review",
                        "body": "Please review.",
                    })
                    self.assertNotIn("preview_id", preview)
                    self.assertEqual(preview["approval"]["approval_id"], "approval-once")
                    self.assertTrue(preview["tool_enabled"])
                    self.assertEqual(drafts.confirmations, [])
                    created = post({
                        "action": "confirm",
                        "approval_id": preview["approval"]["approval_id"],
                        "confirm": True,
                    })
                    self.assertEqual(created["draft_id"], "draft-123")
                    self.assertEqual(drafts.confirmations, ["preview-once"])
                    self.assertTrue(approvals.explicit_confirmation)

                    request = urllib.request.Request(
                        base_url + "/google/drafts",
                        data=json.dumps({"action": "send", "approval_id": "approval-once"}).encode("utf-8"),
                        headers={"Content-Type": "application/json", "Origin": base_url},
                        method="POST",
                    )
                    try:
                        urllib.request.urlopen(request, timeout=3)
                    except urllib.error.HTTPError as exc:
                        try:
                            self.assertEqual(exc.code, 400)
                        finally:
                            exc.close()
                    else:
                        self.fail("A send action must not exist")

                    no_origin = urllib.request.Request(
                        base_url + "/tools/approvals",
                        data=json.dumps({}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        urllib.request.urlopen(no_origin, timeout=3)
                    except urllib.error.HTTPError as exc:
                        try:
                            self.assertEqual(exc.code, 403)
                        finally:
                            exc.close()
                    else:
                        self.fail("Sensitive tool proposals must require an Origin")
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
