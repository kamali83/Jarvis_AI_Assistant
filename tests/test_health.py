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


class HealthEndpointTests(unittest.TestCase):
    def test_health_reports_local_readiness_without_provider_probes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            viewer = root / "viewer"
            notes = root / "notes"
            viewer.mkdir()
            notes.mkdir()
            (viewer / "graph-data.js").write_text("const GRAPH = {};", encoding="utf-8")
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.VIEWER_DIR", viewer),
                patch("server.NOTES_DIR", notes),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(base_url + "/healthz", timeout=3) as response:
                        payload = json.loads(response.read())
                    self.assertEqual(payload["status"], "ok")
                    self.assertEqual(payload["checks"], {
                        "viewer_directory": True,
                        "notes_directory": True,
                        "graph_asset": True,
                    })
                    self.assertFalse(payload["providers_checked"])

                    (viewer / "graph-data.js").unlink()
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(base_url + "/healthz", timeout=3)
                    self.assertEqual(error.exception.code, 503)
                    body = json.loads(error.exception.read())
                    error.exception.close()
                    self.assertEqual(body["status"], "degraded")
                    self.assertFalse(body["checks"]["graph_asset"])
                    self.assertNotIn(temp_dir, json.dumps(body))
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
