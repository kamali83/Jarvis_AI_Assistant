from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import server

WEBM_AUDIO = b"\x1a\x45\xdf\xa3" + b"sample audio bytes"


class FakeLocalVoice:
    def __init__(self) -> None:
        self.calls = []

    def status(self) -> dict:
        return {
            "ready": True,
            "worker_running": True,
            "worker_state_available": True,
            "supported_languages": ["en", "es"],
        }

    def transcribe(self, audio: bytes, content_type: str, language: str | None = None) -> dict:
        self.calls.append((audio, content_type, language))
        return {"transcript": "local transcript", "language": language or "en"}


class LocalVoiceHttpTests(unittest.TestCase):
    def test_transcription_is_same_origin_and_forwards_only_bounded_audio(self) -> None:
        voice = FakeLocalVoice()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        with (
            patch("server.LOCAL_VOICE", voice),
            patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            patch("server.ALLOWED_ORIGINS", {base_url}),
        ):
            thread.start()
            try:
                with urllib.request.urlopen(base_url + "/voice/status", timeout=3) as response:
                    status = json.loads(response.read())
                self.assertEqual(status, {
                    "ready": True,
                    "worker_running": True,
                    "worker_state_available": True,
                    "supported_languages": ["en", "es"],
                })

                request = urllib.request.Request(
                    base_url + "/hear",
                    data=WEBM_AUDIO,
                    headers={
                        "Content-Type": "audio/webm;codecs=opus",
                        "Origin": base_url,
                        "X-Jarvis-Language": "es",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=3) as response:
                    result = json.loads(response.read())
                self.assertEqual(result, {"transcript": "local transcript", "language": "es"})
                self.assertEqual(voice.calls, [(WEBM_AUDIO, "audio/webm", "es")])

                request = urllib.request.Request(
                    base_url + "/hear",
                    data=WEBM_AUDIO,
                    headers={"Content-Type": "audio/webm", "Origin": "http://foreign.example"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                self.assertEqual(len(voice.calls), 1)
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()

    def test_audio_endpoint_rejects_unsupported_media_type_before_reading(self) -> None:
        voice = FakeLocalVoice()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.JarvisHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        with (
            patch("server.LOCAL_VOICE", voice),
            patch("server.ALLOWED_HOSTS", {f"{host}:{port}"}),
            patch("server.ALLOWED_ORIGINS", {base_url}),
        ):
            thread.start()
            try:
                request = urllib.request.Request(
                    base_url + "/hear",
                    data=WEBM_AUDIO,
                    headers={"Content-Type": "application/octet-stream", "Origin": base_url},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 415)
                error.exception.close()
                self.assertEqual(voice.calls, [])
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
