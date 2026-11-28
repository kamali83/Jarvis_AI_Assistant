from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import voice_worker
from channels.local_voice import LocalVoiceProxy
from channels.local_voice import LocalVoiceProxy

WEBM_AUDIO = b"\x1a\x45\xdf\xa3" + b"sample audio bytes"
WORKER_TOKEN = "worker-token-0123456789abcdef0123456789abcdef"
WORKER_INSTANCE_ID = "worker-instance-0123456789abcdef"


class FakeLocalWhisper:
    def __init__(self) -> None:
        self.calls = []

    def status(self) -> dict:
        return {
            "ready": True,
            "backend_installed": True,
            "model_configured": True,
            "supported_languages": ["en", "es"],
        }

    def transcribe(self, audio: bytes, content_type: str, language: str | None = None) -> dict:
        self.calls.append((audio, content_type, language))
        return {"transcript": "private transcript", "language": language or "en"}


class FakeStateStore:
    def __init__(self, state: dict) -> None:
        self.state = state

    def load(self) -> dict:
        return self.state


class FakeStateStore:
    def __init__(self, state: dict) -> None:
        self.state = state

    def load(self) -> dict:
        return self.state


class VoiceWorkerHttpTests(unittest.TestCase):
    def test_sigterm_shutdown_clears_private_worker_state(self) -> None:
        state = {
            "port": voice_worker.PORT,
            "token": WORKER_TOKEN,
            "instance_id": WORKER_INSTANCE_ID,
        }
        observed = {}

        class FakeWorkerStateStore:
            def create(self, _port: int) -> dict:
                return state

            def clear(self, instance_id: str) -> None:
                observed["cleared_instance_id"] = instance_id

        class FakeHttpServer:
            server_address = (voice_worker.HOST, voice_worker.PORT)

            def __init__(self, _address, _handler) -> None:
                pass

            def serve_forever(self) -> None:
                observed["signal_handler"](voice_worker.signal.SIGTERM, None)

            def server_close(self) -> None:
                observed["server_closed"] = True

        def register_signal(_signal_number, handler) -> None:
            observed["signal_handler"] = handler

        with (
            patch("voice_worker.VoiceWorkerHTTPServer", FakeHttpServer),
            patch("voice_worker.WORKER_STATE_STORE", FakeWorkerStateStore()),
            patch("voice_worker.signal.signal", side_effect=register_signal),
        ):
            voice_worker.main()

        self.assertEqual(observed["cleared_instance_id"], WORKER_INSTANCE_ID)
        self.assertTrue(observed["server_closed"])

    def test_main_proxy_verifies_worker_instance_before_sending_audio_and_token(self) -> None:
        whisper = FakeLocalWhisper()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), voice_worker.VoiceWorkerHandler)
        host, port = httpd.server_address
        main_origin = "http://127.0.0.1:4700"
        state = {
            "port": port,
            "token": WORKER_TOKEN,
            "instance_id": WORKER_INSTANCE_ID,
        }
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with (
            patch("voice_worker.LOCAL_WHISPER", whisper),
            patch("voice_worker.WORKER_STATE", state),
            patch("voice_worker.ALLOWED_HOSTS", {f"{host}:{port}"}),
            patch("voice_worker.ALLOWED_ORIGINS", {main_origin}),
            patch.dict("os.environ", {"JARVIS_PORT": "4700"}),
        ):
            thread.start()
            try:
                proxy = LocalVoiceProxy(state_store=FakeStateStore(state), timeout_s=5)
                self.assertEqual(proxy.status(), {
                    "ready": True,
                    "worker_running": True,
                    "worker_state_available": True,
                    "supported_languages": ["en", "es"],
                })
                result = proxy.transcribe(WEBM_AUDIO, "audio/webm")
                self.assertEqual(result, {
                    "transcript": "private transcript",
                    "language": "en",
                })
                self.assertEqual(whisper.calls, [(WEBM_AUDIO, "audio/webm", None)])
                self.assertNotIn(WORKER_TOKEN, json.dumps(result))
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()

    def test_worker_verifies_instance_before_accepting_authenticated_transcription(self) -> None:
        whisper = FakeLocalWhisper()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), voice_worker.VoiceWorkerHandler)
        host, port = httpd.server_address
        base_url = f"http://{host}:{port}"
        main_origin = "http://127.0.0.1:4700"
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)

        with (
            patch("voice_worker.LOCAL_WHISPER", whisper),
            patch("voice_worker.WORKER_STATE", {
                "port": port,
                "token": WORKER_TOKEN,
                "instance_id": WORKER_INSTANCE_ID,
            }),
            patch("voice_worker.PORT", port),
            patch("voice_worker.ALLOWED_HOSTS", {f"{host}:{port}"}),
            patch("voice_worker.ALLOWED_ORIGINS", {main_origin}),
        ):
            thread.start()
            try:
                foreign_origin = urllib.request.Request(
                    base_url + "/healthz",
                    headers={"Origin": "http://foreign.example"},
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(foreign_origin, timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()

                request = urllib.request.Request(
                    base_url + "/healthz",
                    headers={"Origin": main_origin},
                )
                with urllib.request.urlopen(request, timeout=3) as response:
                    health = json.loads(response.read())
                self.assertEqual(health, {
                    "ready": True,
                    "instance_id": WORKER_INSTANCE_ID,
                    "supported_languages": ["en", "es"],
                })
                self.assertNotIn("token", health)

                request = urllib.request.Request(
                    base_url + "/transcribe",
                    data=WEBM_AUDIO,
                    headers={
                        "Content-Type": "audio/webm;codecs=opus",
                        "Origin": main_origin,
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, timeout=3)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                self.assertEqual(whisper.calls, [])

                state = {
                    "port": port,
                    "token": WORKER_TOKEN,
                    "instance_id": WORKER_INSTANCE_ID,
                }
                with patch.dict("os.environ", {"JARVIS_PORT": "4700"}):
                    proxy = LocalVoiceProxy(state_store=FakeStateStore(state), timeout_s=5)
                    self.assertEqual(proxy.status(), {
                        "ready": True,
                        "worker_running": True,
                        "worker_state_available": True,
                        "supported_languages": ["en", "es"],
                    })
                    result = proxy.transcribe(WEBM_AUDIO, "audio/webm", language="es")

                self.assertEqual(result, {"transcript": "private transcript", "language": "es"})
                self.assertEqual(whisper.calls, [(WEBM_AUDIO, "audio/webm", "es")])
                self.assertNotIn(WORKER_TOKEN, json.dumps(health) + json.dumps(result))
            finally:
                httpd.shutdown()
                thread.join(timeout=3)
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
