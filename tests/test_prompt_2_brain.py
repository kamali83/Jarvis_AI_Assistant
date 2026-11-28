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


class BrainPromptTests(unittest.TestCase):
    def test_grounded_chat_returns_source_indexes_and_keeps_followup_history(self) -> None:
        config = {"api_key": "test-only-not-a-real-key", "model": "claude-opus-4-8"}
        records = [
            {
                "id": index,
                "label": f"Retainer Pricing {index}",
                "group": "strategy",
                "text": f"Retainer pricing sample facts for source {index}.",
                "rel_path": f"strategy/retainer-{index}.md",
            }
            for index in range(8)
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            viewer_dir = Path(temp_dir) / "viewer"
            (viewer_dir / "js").mkdir(parents=True)
            for relative_path in ("index.html", "js/chat.js"):
                target = viewer_dir / relative_path
                target.write_bytes((server.VIEWER_DIR / relative_path).read_bytes())
            (viewer_dir / "graph-data.js").write_text(
                "const GRAPH = {\"nodes\": [], \"links\": []};", encoding="utf-8"
            )
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.VIEWER_DIR", viewer_dir),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    fake_prepass = {
                        "answers": {"lane": "vault"}, "gates": {}, "ms": 0,
                        "tokens": 0, "cost_usd": 0, "fallback": True,
                    }
                    fake_vault = {
                        "verdict": "found", "has_prob": 0.8, "extent": 1,
                        "rewritten_query": "retainer pricing", "per_note": [],
                    }
                    with (
                        patch("server.run_prepass", return_value=fake_prepass),
                        patch.object(server.NOTES_INDEX, "scan", return_value=records),
                        patch("server.check_vault", return_value=fake_vault),
                        patch("server.call_anthropic", return_value="Core is $4,500; Growth is $8,500.") as call_model,
                    ):
                        session_id = "prompt-2-history-test"
                        first_payload = json.dumps({
                            "question": "retainer pricing",
                            "session_id": session_id,
                        }).encode("utf-8")
                        first_request = urllib.request.Request(
                            base_url + "/chat",
                            data=first_payload,
                            headers={"Content-Type": "application/json", "Origin": base_url},
                            method="POST",
                        )
                        with urllib.request.urlopen(first_request, timeout=3) as response:
                            first_result = json.loads(response.read())

                        self.assertEqual(first_result["answer"], "Core is $4,500; Growth is $8,500.")
                        self.assertEqual(len(first_result["nodes"]), 6)
                        self.assertTrue(all(0 <= node_id < len(records) for node_id in first_result["nodes"]))
                        self.assertTrue(first_result["configured"])

                        second_request = urllib.request.Request(
                            base_url + "/chat",
                            data=json.dumps({"question": "tell me more", "session_id": session_id}).encode("utf-8"),
                            headers={"Content-Type": "application/json", "Origin": base_url},
                            method="POST",
                        )
                        with urllib.request.urlopen(second_request, timeout=3) as response:
                            json.loads(response.read())

                    self.assertEqual(call_model.call_count, 2)
                    followup_messages = call_model.call_args_list[1].args[3]
                    self.assertEqual([message["role"] for message in followup_messages[:2]], ["user", "assistant"])
                    self.assertIn("retainer pricing", followup_messages[0]["content"])

                    for path in ("/config.json", "/../config.json"):
                        try:
                            urllib.request.urlopen(base_url + path, timeout=3)
                        except urllib.error.HTTPError as error:
                            try:
                                self.assertIn(error.code, (403, 404))
                            finally:
                                error.close()
                        else:
                            self.fail(f"{path} was served")

                    for path in ("/", "/js/chat.js", "/graph-data.js"):
                        with urllib.request.urlopen(base_url + path, timeout=3) as response:
                            self.assertNotIn(config["api_key"].encode(), response.read())
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
