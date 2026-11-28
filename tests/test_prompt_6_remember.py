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
from core.indexer import NotesIndexCache


class TotalRecallPromptTests(unittest.TestCase):
    def test_remember_inserts_captures_first_and_returns_consistent_graph_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            notes = root / "notes"
            viewer = root / "viewer"
            (notes / "clients").mkdir(parents=True)
            (notes / "strategy").mkdir(parents=True)
            viewer.mkdir()
            (notes / "clients" / "Account.md").write_text(
                "# Account\n\nUnrelated client account details.\n", encoding="utf-8"
            )
            (notes / "strategy" / "Plan.md").write_text(
                "# Plan\n\nQuasar calibration needs a precise instrument alignment.\n", encoding="utf-8"
            )
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.NOTES_DIR", notes),
                patch("server.VIEWER_DIR", viewer),
                patch("server.NOTES_INDEX", NotesIndexCache(notes)),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    payload = json.dumps({
                        "text": "remember that quasar widgets need a precise calibration schedule"
                    }).encode("utf-8")
                    request = urllib.request.Request(
                        base_url + "/remember",
                        data=payload,
                        headers={"Content-Type": "application/json", "Origin": base_url},
                        method="POST",
                    )
                    with urllib.request.urlopen(request, timeout=3) as response:
                        result = json.loads(response.read())

                    self.assertTrue(result["ok"])
                    self.assertEqual(result["node"]["id"], 0)
                    self.assertEqual(result["path"], "captures/Quasar-Widgets-Need-A-Precise-Calibration.md")
                    self.assertEqual(result["anchor_id"], 2)
                    self.assertEqual(result["links"], [{"source": 0, "target": 2}])
                    self.assertEqual(result["total_nodes"], 3)
                    self.assertTrue((notes / result["path"]).is_file())

                    graph_source = (viewer / "graph-data.js").read_text(encoding="utf-8")
                    graph = json.loads(graph_source.split("const GRAPH = ", 1)[1].rstrip(";\n"))
                    self.assertEqual([node["id"] for node in graph["nodes"]], [0, 1, 2])
                    self.assertEqual(graph["nodes"][0]["label"], result["node"]["label"])
                    self.assertEqual(graph["links"], [])
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
