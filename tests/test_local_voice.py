from __future__ import annotations

import hashlib
import json
import os
import stat
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from channels.local_voice import (
    LocalAudioError,
    LocalVoiceNotReadyError,
    LocalVoiceProxy,
    LocalVoiceWorkerStateStore,
    LocalWhisperService,
    SUPPORTED_MODEL_LANGUAGE_PROFILES,
    TINY_EN_MODEL_SHA256,
    TINY_MULTILINGUAL_MODEL_SHA256,
    validate_audio,
)

WEBM_AUDIO = b"\x1a\x45\xdf\xa3" + b"sample audio bytes"
WORKER_TOKEN = "worker-token-0123456789abcdef0123456789abcdef"
WORKER_STATE = {"port": 48123, "token": WORKER_TOKEN, "instance_id": "worker-instance-0123456789abcdef"}


class FakeStateStore:
    def __init__(self, state) -> None:
        self.state = state

    def load(self):
        return self.state


def create_model_dir(path: Path) -> Path:
    path.mkdir()
    (path / "config.json").write_text("{}", encoding="utf-8")
    (path / "tokenizer.json").write_text("{}", encoding="utf-8")
    (path / "model.bin").write_bytes(b"bounded test model")
    return path.resolve()


def model_sha256(model_dir: Path) -> str:
    return hashlib.sha256((model_dir / "model.bin").read_bytes()).hexdigest()


class FakeModel:
    def __init__(self) -> None:
        self.transcribe_args = None
        self.audio_mode = None

    def transcribe(self, path: str, **kwargs):
        self.transcribe_args = (path, kwargs)
        self.audio_mode = stat.S_IMODE(os.stat(path).st_mode)
        return iter([SimpleNamespace(start=0.0, end=1.0, text=" Local transcript.")]), SimpleNamespace(language="en")


class LocalVoiceTests(unittest.TestCase):
    def test_worker_state_is_private_and_removed_on_clean_shutdown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tokens" / "voice-worker.json"
            store = LocalVoiceWorkerStateStore(path)
            state = store.create(48123)

            self.assertEqual(store.load(), state)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            store.clear(state["instance_id"])
            self.assertIsNone(store.load())

    def test_audio_validation_requires_bounded_supported_container_signatures(self) -> None:
        audio_type, extension = validate_audio(WEBM_AUDIO, "audio/webm;codecs=opus")
        self.assertEqual((audio_type, extension), ("audio/webm", ".webm"))
        with self.assertRaisesRegex(LocalAudioError, "signature"):
            validate_audio(b"not webm audio bytes", "audio/webm")
        with self.assertRaisesRegex(LocalAudioError, "WebM, Ogg"):
            validate_audio(WEBM_AUDIO, "application/octet-stream")

    def test_worker_loads_only_configured_local_model_with_cpu_limits_and_cleans_audio(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            model_dir = create_model_dir(root / "model")
            fake_model = FakeModel()
            factory_calls = []

            def model_factory(path: str, **kwargs):
                factory_calls.append((path, kwargs))
                return fake_model

            service = LocalWhisperService(
                model_dir=lambda: str(model_dir),
                model_sha256=lambda: model_sha256(model_dir),
                model_factory=model_factory,
                duration_reader=lambda _path: 2.5,
            )
            with patch("tempfile.tempdir", temp_dir):
                result = service.transcribe(WEBM_AUDIO, "audio/webm")

            self.assertEqual(result, {"transcript": "Local transcript.", "language": "en"})
            self.assertEqual(factory_calls[0][0], str(model_dir))
            self.assertEqual(factory_calls[0][1], {
                "device": "cpu",
                "compute_type": "int8",
                "cpu_threads": 2,
                "num_workers": 1,
                "local_files_only": True,
            })
            self.assertIsNone(fake_model.transcribe_args[1]["language"])
            self.assertEqual(fake_model.audio_mode, 0o600)
            self.assertFalse(Path(fake_model.transcribe_args[0]).exists())

    def test_missing_local_model_and_oversized_model_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = LocalWhisperService(model_dir=lambda: str(Path(temp_dir) / "missing"))
            self.assertEqual(missing.status()["ready"], False)
            with self.assertRaises(LocalVoiceNotReadyError):
                missing.transcribe(WEBM_AUDIO, "audio/webm")

            model_dir = create_model_dir(Path(temp_dir) / "large-model")
            (model_dir / "model.bin").write_bytes(b"x" * 9)
            with patch("channels.local_voice.MAX_MODEL_BYTES", 8):
                service = LocalWhisperService(model_dir=lambda: str(model_dir))
                self.assertEqual(service.status()["model_configured"], False)

    def test_invalid_audio_duration_is_rejected_before_model_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = create_model_dir(Path(temp_dir) / "model")
            factory_calls = []
            service = LocalWhisperService(
                model_dir=lambda: str(model_dir),
                model_sha256=lambda: model_sha256(model_dir),
                model_factory=lambda *_args, **_kwargs: factory_calls.append(True),
                duration_reader=lambda _path: 16.0,
            )
            with patch("tempfile.tempdir", temp_dir), self.assertRaisesRegex(LocalAudioError, "15 seconds"):
                service.transcribe(WEBM_AUDIO, "audio/webm")
            self.assertEqual(factory_calls, [])

    def test_worker_rejects_a_local_model_with_a_mismatched_hash(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = create_model_dir(Path(temp_dir) / "model")
            service = LocalWhisperService(
                model_dir=lambda: str(model_dir),
                model_sha256=lambda: "0" * 64,
                model_factory=lambda *_args, **_kwargs: self.fail("unverified model must not load"),
                duration_reader=lambda _path: 1.0,
            )
            self.assertFalse(service.status()["ready"])
            self.assertFalse(service.status()["model_configured"])
            with self.assertRaises(LocalVoiceNotReadyError):
                service.transcribe(WEBM_AUDIO, "audio/webm")

    def test_known_model_hashes_expose_verified_language_profiles(self) -> None:
        tiny_en = LocalWhisperService(model_sha256=lambda: TINY_EN_MODEL_SHA256)
        tiny_multilingual = LocalWhisperService(model_sha256=lambda: TINY_MULTILINGUAL_MODEL_SHA256)

        self.assertEqual(tiny_en.supported_languages(), frozenset({"en"}))
        self.assertIn("es", tiny_multilingual.supported_languages())
        self.assertIn("ar", tiny_multilingual.supported_languages())
        self.assertGreater(len(tiny_multilingual.supported_languages()), 80)

    def test_transcription_passes_verified_supported_language_to_model(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = create_model_dir(Path(temp_dir) / "model")
            fake_model = FakeModel()
            service = LocalWhisperService(
                model_dir=lambda: str(model_dir),
                model_sha256=lambda: model_sha256(model_dir),
                model_factory=lambda *_args, **_kwargs: fake_model,
                duration_reader=lambda _path: 1.0,
            )
            profile = dict(SUPPORTED_MODEL_LANGUAGE_PROFILES)
            profile[model_sha256(model_dir)] = frozenset({"en", "es"})
            with patch("channels.local_voice.SUPPORTED_MODEL_LANGUAGE_PROFILES", profile), patch("tempfile.tempdir", temp_dir):
                service.transcribe(WEBM_AUDIO, "audio/webm", language="es")
            self.assertEqual(fake_model.transcribe_args[1]["language"], "es")

    def test_english_only_model_rejects_unsupported_language_before_loading(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = create_model_dir(Path(temp_dir) / "model")
            factory_calls = []
            service = LocalWhisperService(
                model_dir=lambda: str(model_dir),
                model_sha256=lambda: model_sha256(model_dir),
                model_factory=lambda *_args, **_kwargs: factory_calls.append(True),
                duration_reader=lambda _path: 1.0,
            )
            with patch("tempfile.tempdir", temp_dir), self.assertRaisesRegex(LocalAudioError, "not supported"):
                service.transcribe(WEBM_AUDIO, "audio/webm", language="es")
            self.assertEqual(factory_calls, [])

    def test_proxy_requires_private_worker_state_before_connecting(self) -> None:
        proxy = LocalVoiceProxy(state_store=FakeStateStore(None))
        self.assertEqual(proxy.status(), {
            "ready": False,
            "worker_running": False,
            "worker_state_available": False,
            "supported_languages": [],
        })
        with self.assertRaisesRegex(LocalVoiceNotReadyError, "Start the local Whisper worker"):
            proxy.transcribe(WEBM_AUDIO, "audio/webm")

        class FakeResponse:
            status = 200

            def __init__(self, payload):
                self.payload = json.dumps(payload).encode()

            def read(self, _amount):
                return self.payload

        class FakeConnection:
            def __init__(self, host, port, timeout):
                self.host, self.port, self.timeout = host, port, timeout
                self.request_args = []
                self.responses = [FakeResponse({
                    "ready": True,
                    "instance_id": WORKER_STATE["instance_id"],
                    "supported_languages": ["en"],
                })]

            def request(self, method, path, body=None, headers=None):
                self.request_args.append((method, path, body, headers))

            def getresponse(self):
                return self.responses.pop(0)

            def close(self):
                pass

        connection = FakeConnection("", 0, 0)
        with patch("channels.local_voice.http.client.HTTPConnection", return_value=connection) as factory:
            proxy = LocalVoiceProxy(state_store=FakeStateStore(WORKER_STATE))
            self.assertEqual(proxy.status(), {
                "ready": True,
                "worker_running": True,
                "worker_state_available": True,
                "supported_languages": ["en"],
            })

        factory.assert_called_once_with("127.0.0.1", WORKER_STATE["port"], timeout=45.0)
        self.assertEqual(connection.request_args[0][0:2], ("GET", "/healthz"))
        self.assertNotIn("X-Jarvis-Worker-Token", connection.request_args[0][3])
        self.assertEqual(connection.request_args[0][3]["Origin"], "http://127.0.0.1:4700")

    def test_proxy_posts_audio_only_to_fixed_loopback_worker(self) -> None:
        class FakeResponse:
            status = 200

            def __init__(self, payload):
                self.payload = json.dumps(payload).encode()

            def read(self, _amount):
                return self.payload

        class FakeConnection:
            def __init__(self, host, port, timeout):
                self.request_args = []
                self.responses = [
                    FakeResponse({
                        "ready": True,
                        "instance_id": WORKER_STATE["instance_id"],
                        "supported_languages": ["en", "es"],
                    }),
                    FakeResponse({"transcript": "hello", "language": "en"}),
                ]

            def request(self, method, path, body=None, headers=None):
                self.request_args.append((method, path, body, headers))

            def getresponse(self):
                return self.responses.pop(0)

            def close(self):
                pass

        connection = FakeConnection("", 0, 0)
        with patch("channels.local_voice.http.client.HTTPConnection", return_value=connection):
            proxy = LocalVoiceProxy(state_store=FakeStateStore(WORKER_STATE))
            result = proxy.transcribe(WEBM_AUDIO, "audio/webm", language="es")

        self.assertEqual(result, {"transcript": "hello", "language": "en"})
        self.assertEqual(connection.request_args[0][0:2], ("GET", "/healthz"))
        method, path, body, headers = connection.request_args[1]
        self.assertEqual((method, path, body), ("POST", "/transcribe", WEBM_AUDIO))
        self.assertEqual(headers["Content-Type"], "audio/webm")
        self.assertEqual(headers["X-Jarvis-Worker-Token"], WORKER_TOKEN)
        self.assertEqual(headers["X-Jarvis-Language"], "es")

    def test_proxy_preserves_only_allowlisted_audio_errors_from_worker(self) -> None:
        class FakeResponse:
            def __init__(self, status, payload):
                self.status = status
                self.payload = json.dumps(payload).encode()

            def read(self, _amount):
                return self.payload

        class FakeConnection:
            def __init__(self, *_args, **_kwargs):
                self.responses = [
                    FakeResponse(200, {
                        "ready": True,
                        "instance_id": WORKER_STATE["instance_id"],
                        "supported_languages": ["en"],
                    }),
                    FakeResponse(400, {"error": "No speech was recognized"}),
                ]

            def request(self, *_args, **_kwargs):
                pass

            def getresponse(self):
                return self.responses.pop(0)

            def close(self):
                pass

        with patch("channels.local_voice.http.client.HTTPConnection", FakeConnection):
            proxy = LocalVoiceProxy(state_store=FakeStateStore(WORKER_STATE))
            with self.assertRaisesRegex(LocalAudioError, "No speech was recognized"):
                proxy.transcribe(WEBM_AUDIO, "audio/webm")

    def test_proxy_never_sends_token_or_audio_to_a_mismatched_worker_instance(self) -> None:
        class FakeResponse:
            status = 200

            def read(self, _amount):
                return b'{"ready":true,"instance_id":"another-worker"}'

        class FakeConnection:
            def __init__(self, *_args, **_kwargs):
                self.requests = []

            def request(self, method, path, body=None, headers=None):
                self.requests.append((method, path, body, headers))

            def getresponse(self):
                return FakeResponse()

            def close(self):
                pass

        connection = FakeConnection()
        with patch("channels.local_voice.http.client.HTTPConnection", return_value=connection):
            proxy = LocalVoiceProxy(state_store=FakeStateStore(WORKER_STATE))
            with self.assertRaisesRegex(LocalVoiceNotReadyError, "identity"):
                proxy.transcribe(WEBM_AUDIO, "audio/webm")

        self.assertEqual(len(connection.requests), 1)
        method, path, body, headers = connection.requests[0]
        self.assertEqual((method, path, body), ("GET", "/healthz", None))
        self.assertNotIn("X-Jarvis-Worker-Token", headers)


if __name__ == "__main__":
    unittest.main()
