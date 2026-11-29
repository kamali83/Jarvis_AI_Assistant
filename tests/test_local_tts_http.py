from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import server


class FakeLocalTTS:
    def __init__(self) -> None:
        self.calls = []
        self.stop_calls = 0

    def status(self) -> dict:
        return {"available": True, "backend": "speech-dispatcher"}

    def speak(self, text, language) -> None:
        self.calls.append((text, language))

    def stop(self) -> None:
        self.stop_calls += 1


class LocalTTSHttpTests(unittest.TestCase):
    def test_local_speech_routes_require_same_origin_and_forward_only_validated_fields(self) -> None:
        tts = FakeLocalTTS()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        with (
            patch("server.LOCAL_TTS", tts),
            patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            patch("server.ALLOWED_ORIGINS", {base_url}),
        ):
            thread.start()
            try:
                with urllib.request.urlopen(base_url + "/voice/speech/status", timeout=3) as response:
                    self.assertEqual(json.loads(response.read()), tts.status())

                request = urllib.request.Request(
                    base_url + "/voice/speak",
                    data=json.dumps({"text": "Local test.", "language": "en"}).encode(),
                    headers={"Content-Type": "application/json", "Origin": base_url},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=3) as response:
                    self.assertEqual(json.loads(response.read()), {"spoken": True})
                self.assertEqual(tts.calls, [("Local test.", "en")])

                request = urllib.request.Request(
                    base_url + "/voice/speak",
                    data=json.dumps({"text": "Do not speak.", "language": "en"}).encode(),
                    headers={"Content-Type": "application/json", "Origin": "http://foreign.example"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                self.assertEqual(len(tts.calls), 1)

                request = urllib.request.Request(
                    base_url + "/voice/speak",
                    data=json.dumps({"text": "Do not speak.", "language": "en"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                self.assertEqual(len(tts.calls), 1)

                request = urllib.request.Request(
                    base_url + "/voice/speak",
                    data=json.dumps({"text": "Do not speak.", "language": "en", "shell": True}).encode(),
                    headers={"Content-Type": "application/json", "Origin": base_url},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
                self.assertEqual(len(tts.calls), 1)

                request = urllib.request.Request(
                    base_url + "/voice/speak/stop",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "Origin": base_url},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=3) as response:
                    self.assertEqual(json.loads(response.read()), {"stopped": True})
                self.assertEqual(tts.stop_calls, 1)
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
