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


class MemoryStub:
    def __init__(self, enabled: bool, allow_cloud_context: bool, items: list[dict]) -> None:
        self._settings = {
            "enabled": enabled,
            "allow_cloud_context": allow_cloud_context,
            "retention_days": 90,
        }
        self._items = items
        self.search_calls = 0

    def settings(self) -> dict:
        return dict(self._settings)

    def search(self, _query: str, _project_id: str, top_k: int = 4) -> list[dict]:
        self.search_calls += 1
        return self._items[:top_k]


class MemoryChatHttpTests(unittest.TestCase):
    def test_local_chat_uses_saved_memory_but_cloud_chat_requires_consent(self) -> None:
        memory_item = {
            "id": "memory-opaque",
            "memory_type": "project",
            "text": "Current task: prepare the weekly release notes.",
        }
        memory = MemoryStub(enabled=True, allow_cloud_context=False, items=[memory_item])
        local_config = {"agents": [{
            "id": "local",
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "local-model",
        }]}
        cloud_config = {"agents": [{
            "id": "cloud",
            "provider": "openai_compatible",
            "base_url": "https://provider.example/v1",
            "model": "cloud-model",
        }]}

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text(json.dumps(local_config), encoding="utf-8")
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            with (
                patch("server.CONFIG_PATH", config_path),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
                patch.object(server.NOTES_INDEX, "scan", return_value=[]),
                patch("server.check_vault", return_value={"verdict": "absent", "has_prob": 0, "extent": 0, "rewritten_query": "current task", "per_note": []}),
                patch("server.score_notes", return_value=[]),
                patch("server.run_prepass", return_value={
                    "answers": {"lane": "vault"}, "gates": {}, "ms": 0, "tokens": 0, "cost_usd": 0, "fallback": True,
                }),
                patch("server.MEMORY", memory),
            ):
                thread.start()
                try:
                    with patch("server.run_agents", return_value={
                        "answer": "I recall your release-note task, sir.",
                        "agent_responses": [{"id": "local", "status": "ok", "answer": "I recall your release-note task, sir."}],
                        "synthesis": None,
                    }) as run_agents:
                        request = urllib.request.Request(
                            base_url + "/chat",
                            data=json.dumps({"question": "What am I working on?", "session_id": "memory-local-test"}).encode(),
                            headers={"Content-Type": "application/json", "Origin": base_url},
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            result = json.loads(response.read())

                    self.assertEqual(memory.search_calls, 1)
                    self.assertEqual(result["memory"]["used"], 1)
                    self.assertIn(memory_item["text"], run_agents.call_args.kwargs["memory_context"])
                    self.assertFalse(result.get("abstained", False))

                    config_path.write_text(json.dumps(cloud_config), encoding="utf-8")
                    memory._settings["allow_cloud_context"] = False
                    with patch("server.run_agents") as no_cloud_call:
                        request = urllib.request.Request(
                            base_url + "/chat",
                            data=json.dumps({"question": "What am I working on?", "session_id": "memory-cloud-test"}).encode(),
                            headers={"Content-Type": "application/json", "Origin": base_url},
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            cloud_result = json.loads(response.read())
                    self.assertEqual(memory.search_calls, 1)
                    self.assertTrue(cloud_result["abstained"])
                    no_cloud_call.assert_not_called()
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
