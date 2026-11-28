from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from core.evaluation import load_feedback, summarize_feedback
from core.feedback import FeedbackError, FeedbackExpiredError, FeedbackStore


class FeedbackTests(unittest.TestCase):
    def test_rating_is_explicit_privacy_minimal_and_single_use(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "logs" / "feedback.jsonl"
            store = FeedbackStore(log_path)
            feedback_id = store.issue("local-model", "parallel_agents", 2)
            self.assertFalse(log_path.exists())

            store.record(feedback_id, "helpful")

            record = json.loads(log_path.read_text(encoding="utf-8"))
            self.assertEqual(set(record), {
                "feedback_id", "created_at", "model", "mode", "source_count", "rating",
            })
            self.assertEqual(record["rating"], "helpful")
            self.assertEqual(os.stat(log_path).st_mode & 0o777, 0o600)
            with self.assertRaises(FeedbackExpiredError):
                store.record(feedback_id, "not_helpful")

    def test_invalid_feedback_does_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "feedback.jsonl"
            store = FeedbackStore(path)
            feedback_id = store.issue("local-model", "legacy", 0)
            with self.assertRaises(FeedbackError):
                store.record(feedback_id, "maybe")
            self.assertFalse(path.exists())
            store.record(feedback_id, "not_helpful")

    def test_evaluation_summary_is_stable_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "feedback.jsonl"
            store = FeedbackStore(path)
            store.record(store.issue("model-a", "legacy", 1), "helpful")
            store.record(store.issue("model-a", "legacy", 0), "not_helpful")
            store.record(store.issue("model-b", "parallel_agents", 2), "helpful")

            summary = summarize_feedback(load_feedback(path))
            self.assertEqual(summary["total"], {
                "responses": 3, "helpful": 2, "not_helpful": 1, "helpful_rate": 0.6667,
            })
            self.assertEqual(summary["by_model"]["model-a"]["responses"], 2)
            self.assertEqual(summary["by_mode"]["parallel_agents"]["helpful"], 1)

            path.write_text("not-json\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "line 1"):
                load_feedback(path)

    def test_feedback_http_requires_origin_and_persists_only_rating(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            feedback = FeedbackStore(Path(temp_dir) / "feedback.jsonl")
            feedback_id = feedback.issue("local-model", "legacy", 1)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.FEEDBACK", feedback),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    payload = json.dumps({"feedback_id": feedback_id, "rating": "helpful"}).encode()
                    request = urllib.request.Request(
                        base_url + "/feedback",
                        data=payload,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urllib.request.urlopen(request, timeout=5)
                    self.assertEqual(error.exception.code, 403)
                    error.exception.close()

                    request = urllib.request.Request(
                        base_url + "/feedback",
                        data=payload,
                        headers={"Content-Type": "application/json", "Origin": base_url},
                        method="POST",
                    )
                    with urllib.request.urlopen(request, timeout=5) as response:
                        self.assertEqual(response.status, 200)
                        self.assertTrue(json.loads(response.read())["ok"])

                    stored = Path(temp_dir, "feedback.jsonl").read_text(encoding="utf-8")
                    self.assertNotIn("question", stored)
                    self.assertNotIn("answer", stored)
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
