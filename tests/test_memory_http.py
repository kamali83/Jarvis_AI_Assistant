from __future__ import annotations

import json
import importlib.util
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server
from core.memory import EncryptedMemoryStore


class TestKeyProvider:
    def __init__(self) -> None:
        self.key = None

    def available(self) -> bool:
        return True

    def get_or_create(self, create: bool) -> bytes:
        if self.key is None:
            if not create:
                raise RuntimeError("key missing")
            self.key = b"m" * 32
        return self.key

    def delete(self) -> None:
        self.key = None


@unittest.skipUnless(importlib.util.find_spec("cryptography"), "install memory extras from requirements.txt")
class MemoryHttpTests(unittest.TestCase):
    def test_memory_requires_origin_consent_and_confirmation_for_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            memory = EncryptedMemoryStore(root / "data" / "memory.sqlite3", TestKeyProvider())
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
            host, port = httpd.server_address
            base_url = f"http://{host}:{port}"
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)

            with (
                patch("server.MEMORY", memory),
                patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
                patch("server.ALLOWED_ORIGINS", {base_url}),
            ):
                thread.start()
                try:
                    with urllib.request.urlopen(base_url + "/memory/status", timeout=3) as response:
                        initial = json.loads(response.read())
                    self.assertFalse(initial["enabled"])
                    self.assertTrue(initial["secure_keyring_backend_supported"])

                    def post(path: str, payload: dict, origin: bool = True) -> tuple[int, dict]:
                        headers = {"Content-Type": "application/json"}
                        if origin:
                            headers["Origin"] = base_url
                        request = urllib.request.Request(
                            base_url + path,
                            data=json.dumps(payload).encode("utf-8"),
                            headers=headers,
                            method="POST",
                        )
                        try:
                            with urllib.request.urlopen(request, timeout=3) as response:
                                return response.status, json.loads(response.read())
                        except urllib.error.HTTPError as error:
                            try:
                                return error.code, json.loads(error.read())
                            finally:
                                error.close()

                    status, _ = post(
                        "/memory/settings",
                        {"enabled": True, "retention_days": 90, "allow_cloud_context": False, "consent": False, "cloud_consent": False},
                    )
                    self.assertEqual(status, 400)

                    status, configured = post(
                        "/memory/settings",
                        {"enabled": True, "retention_days": 90, "allow_cloud_context": False, "consent": True, "cloud_consent": False},
                    )
                    self.assertEqual(status, 200)
                    self.assertTrue(configured["enabled"])
                    self.assertFalse(configured["allow_cloud_context"])

                    status, saved = post(
                        "/memory/save",
                        {"text": "Prefer concise release notes.", "memory_type": "preference", "confirm": True, "sensitive_consent": False},
                    )
                    self.assertEqual(status, 201)
                    memory_id = saved["item"]["id"]

                    with urllib.request.urlopen(base_url + "/memory", timeout=3) as response:
                        items = json.loads(response.read())["items"]
                    self.assertEqual(items[0]["text"], "Prefer concise release notes.")

                    status, updated = post(
                        "/memory/update",
                        {"id": memory_id, "text": "Prefer concise weekly release notes.", "confirm": True, "sensitive_consent": False},
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(updated["item"]["text"], "Prefer concise weekly release notes.")

                    status, _ = post("/memory/delete", {"id": memory_id, "confirm": True}, origin=False)
                    self.assertEqual(status, 403)
                    status, _ = post("/memory/delete", {"id": memory_id, "confirm": False})
                    self.assertEqual(status, 400)
                    status, _ = post("/memory/delete", {"id": memory_id, "confirm": True})
                    self.assertEqual(status, 200)

                    with urllib.request.urlopen(base_url + "/memory", timeout=3) as response:
                        self.assertEqual(json.loads(response.read())["items"], [])
                finally:
                    httpd.shutdown()
                    thread.join(timeout=3)
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
