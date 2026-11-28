from __future__ import annotations

import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import server


class TeardownHttpTests(unittest.TestCase):
    def test_local_diagnostics_are_read_only_and_omit_user_content(self) -> None:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}):
            thread.start()
            try:
                with urllib.request.urlopen(f"http://{host}:{port}/teardown/diag", timeout=3) as response:
                    report = json.loads(response.read())
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()

        self.assertEqual(report["mode"], "observe_only")
        self.assertFalse(report["providers_probed"])
        self.assertTrue(all(isinstance(value, bool) for value in report["checks"].values()))
        serialized = json.dumps(report).lower()
        for private_field in ("prompt", "transcript", "note_text", "api_key", "token"):
            self.assertNotIn(private_field, serialized)


if __name__ == "__main__":
    unittest.main()
