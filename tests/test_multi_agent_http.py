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


class MultiAgentHttpTests(unittest.TestCase):
    def test_manifest_and_chat_response_shape_without_provider_calls(self) -> None:
        config = {
            "agents": [{
                "id": "local",
                "provider": "openai_compatible",
                "base_url": "http://127.0.0.1:11434/v1",
                "model": "local-model",
            }],
            "synthesis_agent": "local",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.ALLOWED_HOSTS", {f"127.0.0.1:{port}"}),
                patch("server.ALLOWED_ORIGINS", {f"http://127.0.0.1:{port}"}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/agents", timeout=3) as response:
                        manifest = json.loads(response.read())
                    self.assertEqual(manifest["agents"][0]["id"], "local")
                    self.assertTrue(manifest["synthesis_available"])

                    focus_commands = [
                        ("focus for 1 minute on fixture task", "active"),
                        ("pause focus", "paused"),
                        ("resume focus", "active"),
                        ("end focus", "aborted"),
                    ]
                    for index, (question, expected_state) in enumerate(focus_commands):
                        request = urllib.request.Request(
                            f"http://127.0.0.1:{port}/chat",
                            data=json.dumps({
                                "question": question,
                                "session_id": f"focus-command-test-{index}",
                            }).encode("utf-8"),
                            headers={
                                "Content-Type": "application/json",
                                "Origin": f"http://127.0.0.1:{port}",
                            },
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            command_result = json.loads(response.read())
                        self.assertEqual(command_result["focus"]["state"], expected_state)

                    fake_prepass = {"answers": {"lane": "vault"}, "gates": {}, "ms": 0, "tokens": 0, "cost_usd": 0, "fallback": True}
                    fake_vault = {"verdict": "found", "has_prob": 0.8, "extent": 1, "rewritten_query": "example", "per_note": []}
                    fake_note = {"id": 0, "label": "Example", "group": "general", "text": "example note"}
                    fake_run = {
                        "answer": "synthesized answer",
                        "agent_responses": [{"id": "local", "status": "ok", "answer": "agent answer"}],
                        "synthesis": {"status": "ok", "agent_id": "local", "answer": "synthesized answer"},
                    }
                    with (
                        patch("server.run_prepass", return_value=fake_prepass),
                        patch.object(server.NOTES_INDEX, "scan", return_value=[fake_note]),
                        patch("server.check_vault", return_value=fake_vault),
                        patch("server.score_notes", return_value=[fake_note]),
                        patch("server.run_agents", return_value=fake_run) as run_agents,
                    ):
                        payload = json.dumps({
                            "question": "What is in my notes?",
                            "session_id": "multi-agent-http-test",
                            "synthesize": True,
                            "language": "es-ES",
                        }).encode("utf-8")
                        request = urllib.request.Request(
                            f"http://127.0.0.1:{port}/chat",
                            data=payload,
                            headers={
                                "Content-Type": "application/json",
                                "Origin": f"http://127.0.0.1:{port}",
                            },
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            chat = json.loads(response.read())

                    self.assertEqual(chat["answer"], "synthesized answer")
                    self.assertEqual(chat["agent_responses"][0]["answer"], "agent answer")
                    self.assertEqual(chat["synthesis"]["status"], "ok")
                    self.assertEqual(chat["mode"], "parallel_agents")
                    self.assertEqual(len(run_agents.call_args.args[2]), 1)
                    self.assertIn("Respond in Spanish (Spain)", run_agents.call_args.args[1])
                    self.assertIn("Spanish (Spain)", run_agents.call_args.kwargs["response_language_instruction"])

                    with (
                        patch("server.check_vault", return_value={"verdict": "absent", "has_prob": 0, "extent": 0, "rewritten_query": "unmatched topic", "per_note": []}),
                        patch("server.score_notes", return_value=[]),
                        patch("server.run_agents") as no_call,
                    ):
                        unanswered = json.dumps({
                            "question": "Tell me about an unmatched topic",
                            "session_id": "multi-agent-abstain-test",
                        }).encode("utf-8")
                        request = urllib.request.Request(
                            f"http://127.0.0.1:{port}/chat",
                            data=unanswered,
                            headers={
                                "Content-Type": "application/json",
                                "Origin": f"http://127.0.0.1:{port}",
                            },
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            abstention = json.loads(response.read())

                    no_call.assert_not_called()
                    self.assertTrue(abstention["abstained"])
                    self.assertEqual(abstention["nodes"], [])
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
