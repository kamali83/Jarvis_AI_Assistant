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


class FakeReadOAuth:
    def __init__(self) -> None:
        self.started_with = None
        self.exchanged = None
        self.cancelled = None

    def begin(self, redirect_uri: str) -> str:
        self.started_with = redirect_uri
        return "https://accounts.google.com/o/oauth2/v2/auth?scope=read-only-test"

    def status(self) -> dict:
        return {"connected": False, "scopes": ["gmail.readonly", "calendar.readonly"], "read_only": True}

    def exchange_callback(self, state: str, code: str, redirect_uri: str) -> None:
        self.exchanged = (state, code, redirect_uri)

    def cancel_callback(self, state: str) -> None:
        self.cancelled = state


class FakeReadService:
    def status(self) -> dict:
        return {"connected": False, "scopes": ["gmail.readonly", "calendar.readonly"], "read_only": True}


class GoogleReadHttpTests(unittest.TestCase):
    def test_separate_oauth_routes_and_read_tools_remain_disabled_by_default(self) -> None:
        oauth = FakeReadOAuth()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps({"enabled_tools": []}), encoding="utf-8")
            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.GOOGLE_READ_OAUTH", oauth),
                patch("server.GOOGLE_READ", FakeReadService()),
                patch("server.PORT", port),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(base_url + "/google/readonly/oauth/status", timeout=3) as response:
                        status = json.loads(response.read())
                    self.assertEqual(status["connected"], False)
                    self.assertTrue(status["read_only"])
                    self.assertNotIn("access_token", status)

                    with urllib.request.urlopen(base_url + "/tools", timeout=3) as response:
                        tools = json.loads(response.read())["tools"]
                    read_tools = {
                        tool["id"]: tool for tool in tools
                        if tool["id"] in {"google.gmail.search", "google.calendar.list_events"}
                    }
                    self.assertEqual(set(read_tools), {"google.gmail.search", "google.calendar.list_events"})
                    self.assertTrue(all(not tool["enabled"] for tool in read_tools.values()))
                    self.assertTrue(all(tool["risk_class"] == "read_only" for tool in read_tools.values()))

                    request = urllib.request.Request(base_url + "/google/readonly/oauth/start")
                    try:
                        urllib.request.urlopen(request, timeout=3)
                    except urllib.error.HTTPError as exc:
                        try:
                            self.assertEqual(exc.code, 403)
                        finally:
                            exc.close()
                    else:
                        self.fail("Google authorization must require both read tools to be enabled")
                    self.assertIsNone(oauth.started_with)

                    config_path.write_text(json.dumps({
                        "enabled_tools": ["google.gmail.search", "google.calendar.list_events"],
                    }), encoding="utf-8")
                    with urllib.request.urlopen(base_url + "/google/readonly/oauth/start", timeout=3) as response:
                        start = json.loads(response.read())
                    self.assertIn("accounts.google.com", start["authorization_url"])
                    self.assertEqual(
                        oauth.started_with,
                        f"http://127.0.0.1:{port}/google/readonly/oauth/callback",
                    )

                    with urllib.request.urlopen(
                        base_url + "/google/readonly/oauth/callback?state=one-time&code=fake-code", timeout=3
                    ) as response:
                        self.assertTrue(response.url.endswith("/?google_read=connected"))
                    self.assertEqual(oauth.exchanged, (
                        "one-time", "fake-code", f"http://127.0.0.1:{port}/google/readonly/oauth/callback"
                    ))

                    with urllib.request.urlopen(base_url + "/tools", timeout=3) as response:
                        tools = json.loads(response.read())["tools"]
                    read_tools = {
                        tool["id"]: tool for tool in tools
                        if tool["id"] in {"google.gmail.search", "google.calendar.list_events"}
                    }
                    self.assertEqual(set(read_tools), {"google.gmail.search", "google.calendar.list_events"})
                    self.assertTrue(all(tool["enabled"] for tool in read_tools.values()))
                    self.assertTrue(all(tool["risk_class"] == "read_only" for tool in read_tools.values()))
                    self.assertTrue(all(not tool["approval_required"] for tool in read_tools.values()))
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
