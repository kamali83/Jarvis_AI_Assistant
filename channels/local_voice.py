"""Local-only Whisper worker and loopback client for bounded audio transcription."""

from __future__ import annotations

import http.client
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from threading import Lock
from typing import Any, Callable

from channels.google.oauth import GoogleOAuthError, PrivateTokenStore

VOICE_WORKER_HOST = "127.0.0.1"
VOICE_WORKER_TIMEOUT_S = 45.0
VOICE_WORKER_STATE_PATH = Path(__file__).resolve().parents[1] / "tokens" / "voice-worker.json"
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_AUDIO_DURATION_S = 15.0
MAX_MODEL_BYTES = 768 * 1024 * 1024
MAX_TRANSCRIPT_CHARS = 8000
MAX_VOICE_RESPONSE_BYTES = 16 * 1024
WORKER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,256}$")
MODEL_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
WHISPER_LANGUAGE_RE = re.compile(r"^[a-z]{2,3}$")
TINY_EN_MODEL_SHA256 = "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"
TINY_MULTILINGUAL_MODEL_SHA256 = "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"
MULTILINGUAL_TINY_LANGUAGES = frozenset(
    "en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta no th ur hr bg lt la mi ml cy sk te fa lv bn sr az sl kn et mk br eu is hy ne mn bs kk sq sw gl mr pa si km sn yo so af oc ka be tg sd gu am yi lo uz fo ht ps tk nn mt sa lb my bo tl mg as tt haw ln ha ba jw su".split()
)
SUPPORTED_MODEL_LANGUAGE_PROFILES = {
    TINY_EN_MODEL_SHA256: frozenset({"en"}),
    TINY_MULTILINGUAL_MODEL_SHA256: MULTILINGUAL_TINY_LANGUAGES,
}
REQUIRED_MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")
AUDIO_FORMATS = {
    "audio/webm": (".webm", lambda data: data.startswith(b"\x1a\x45\xdf\xa3")),
    "audio/ogg": (".ogg", lambda data: data.startswith(b"OggS")),
    "audio/wav": (".wav", lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"),
    "audio/mp4": (".m4a", lambda data: len(data) >= 8 and data[4:8] == b"ftyp"),
}
SUPPORTED_AUDIO_TYPES = frozenset(AUDIO_FORMATS)
SAFE_LOCAL_AUDIO_ERRORS = frozenset({
    "Audio must be between 16 bytes and 5 MiB",
    "Use WebM, Ogg, WAV, or MP4 audio",
    "Audio container signature does not match its content type",
    "Audio duration must not exceed 15 seconds",
    "Audio could not be decoded locally",
    "Audio duration could not be determined",
    "No speech was recognized",
    "Selected language is not supported by the configured local model",
})


class LocalVoiceError(RuntimeError):
    """A local voice worker or transcription error."""


class LocalVoiceNotReadyError(LocalVoiceError):
    """The optional local Whisper runtime or model is not configured."""


class LocalVoiceBusyError(LocalVoiceError):
    """A bounded local transcription slot is already occupied."""


class LocalAudioError(LocalVoiceError):
    """The submitted local audio is invalid or exceeds a resource limit."""


class LocalVoiceWorkerStateStore:
    """Share the worker's ephemeral port and token through a private local file."""

    def __init__(self, path: Path = VOICE_WORKER_STATE_PATH) -> None:
        self._store = PrivateTokenStore(path)

    def create(self, port: int) -> dict[str, Any]:
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise LocalVoiceError("Local worker port is invalid")
        state = {
            "port": port,
            "token": secrets.token_urlsafe(32),
            "instance_id": secrets.token_urlsafe(24),
        }
        try:
            self._store.save(state)
        except GoogleOAuthError as exc:
            raise LocalVoiceError("Private local worker state could not be stored") from exc
        return state

    def load(self) -> dict[str, Any] | None:
        try:
            state = self._store.load()
        except GoogleOAuthError as exc:
            raise LocalVoiceError("Private local worker state is unavailable") from exc
        if state is None:
            return None
        if (
            set(state) != {"port", "token", "instance_id"}
            or isinstance(state.get("port"), bool)
            or not isinstance(state.get("port"), int)
            or not 1 <= state["port"] <= 65535
            or not isinstance(state.get("token"), str)
            or not WORKER_TOKEN_RE.fullmatch(state["token"])
            or not isinstance(state.get("instance_id"), str)
            or not WORKER_TOKEN_RE.fullmatch(state["instance_id"])
        ):
            raise LocalVoiceError("Private local worker state is invalid")
        return state

    def clear(self, instance_id: str) -> None:
        state = self.load()
        if state is not None and state["instance_id"] == instance_id:
            try:
                self._store.delete()
            except GoogleOAuthError as exc:
                raise LocalVoiceError("Private local worker state could not be removed") from exc


def normalize_audio_type(content_type: str) -> str:
    return (content_type or "").split(";", 1)[0].strip().lower()


def validate_audio(audio: Any, content_type: str) -> tuple[str, str]:
    if not isinstance(audio, bytes) or not 16 <= len(audio) <= MAX_AUDIO_BYTES:
        raise LocalAudioError("Audio must be between 16 bytes and 5 MiB")
    audio_type = normalize_audio_type(content_type)
    audio_format = AUDIO_FORMATS.get(audio_type)
    if audio_format is None:
        raise LocalAudioError("Use WebM, Ogg, WAV, or MP4 audio")
    extension, signature_check = audio_format
    if not signature_check(audio):
        raise LocalAudioError("Audio container signature does not match its content type")
    return audio_type, extension


class LocalWhisperService:
    """Lazy CPU/INT8 Whisper inference using only a user-provisioned local model directory."""

    def __init__(
        self,
        model_dir: Callable[[], str] | None = None,
        model_sha256: Callable[[], str] | None = None,
        model_factory: Callable[..., Any] | None = None,
        duration_reader: Callable[[Path], float] | None = None,
    ) -> None:
        self._model_dir_provider = model_dir or (
            lambda: os.environ.get("JARVIS_WHISPER_MODEL_DIR", "").strip()
        )
        self._model_sha256_provider = model_sha256 or (
            lambda: os.environ.get("JARVIS_WHISPER_MODEL_SHA256", "").strip().lower()
        )
        self._model_factory = model_factory
        self._duration_reader = duration_reader
        self._model = None
        self._loaded_model_dir: Path | None = None
        self._verified_model_fingerprint: tuple[str, int, int, str] | None = None
        self._inference_lock = Lock()

    def status(self) -> dict[str, Any]:
        try:
            backend_installed = all(
                importlib.util.find_spec(package) is not None
                for package in ("faster_whisper", "ctranslate2", "av")
            )
        except (ImportError, ValueError):
            backend_installed = False
        model_configured = self._resolve_model_dir() is not None
        return {
            "ready": backend_installed and model_configured,
            "backend_installed": backend_installed,
            "model_configured": model_configured,
            "supported_languages": sorted(self.supported_languages()) if model_configured else [],
        }

    def supported_languages(self) -> frozenset[str]:
        expected_sha256 = self._model_sha256_provider()
        if isinstance(expected_sha256, str):
            profile = SUPPORTED_MODEL_LANGUAGE_PROFILES.get(expected_sha256.strip().lower())
            if profile:
                return profile
        configured = os.environ.get("JARVIS_WHISPER_SUPPORTED_LANGUAGES", "en")
        values = {item.strip().lower() for item in configured.split(",") if item.strip()}
        if not values or not all(WHISPER_LANGUAGE_RE.fullmatch(item) for item in values):
            return frozenset({"en"})
        return frozenset(values)

    def transcribe(self, audio: bytes, content_type: str, language: str | None = None) -> dict[str, str]:
        _, extension = validate_audio(audio, content_type)
        if language is not None and (
            not isinstance(language, str)
            or not WHISPER_LANGUAGE_RE.fullmatch(language)
            or language not in self.supported_languages()
        ):
            raise LocalAudioError("Selected language is not supported by the configured local model")
        model_dir = self._resolve_model_dir()
        if model_dir is None:
            raise LocalVoiceNotReadyError("Configure a local CTranslate2 Whisper model directory")
        try:
            backend_installed = importlib.util.find_spec("faster_whisper") is not None
        except (ImportError, ValueError):
            backend_installed = False
        if not backend_installed and self._model_factory is None:
            raise LocalVoiceNotReadyError("Install the optional requirements-voice.txt dependencies")
        if not self._inference_lock.acquire(blocking=False):
            raise LocalVoiceBusyError("Local transcription is busy; retry after it finishes")

        audio_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix="jarvis-local-audio-",
                suffix=extension,
                delete=False,
            ) as temporary_audio:
                audio_path = Path(temporary_audio.name)
                temporary_audio.write(audio)
                temporary_audio.flush()

            duration = self._read_duration(audio_path)
            if not 0 < duration <= MAX_AUDIO_DURATION_S:
                raise LocalAudioError("Audio duration must not exceed 15 seconds")

            model = self._load_model(model_dir)
            segments, info = model.transcribe(
                str(audio_path),
                beam_size=1,
                temperature=0.0,
                condition_on_previous_text=False,
                vad_filter=False,
                clip_timestamps=f"0,{int(MAX_AUDIO_DURATION_S)}",
                language=language,
            )
            text_parts: list[str] = []
            transcript_chars = 0
            for segment in segments:
                text = str(segment.text)
                transcript_chars += len(text)
                if transcript_chars > MAX_TRANSCRIPT_CHARS:
                    raise LocalVoiceError("Local transcript exceeded the output size limit")
                text_parts.append(text)
            transcript = "".join(text_parts).strip()
            if not transcript:
                raise LocalAudioError("No speech was recognized")
            return {"transcript": transcript, "language": str(info.language or "")[:32]}
        except LocalVoiceError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError):
            raise LocalVoiceError("Local Whisper transcription failed") from None
        finally:
            if audio_path is not None:
                try:
                    audio_path.unlink(missing_ok=True)
                except OSError:
                    raise LocalVoiceError("Temporary audio cleanup failed") from None
            self._inference_lock.release()

    def _resolve_model_dir(self) -> Path | None:
        raw_path = self._model_dir_provider()
        if not isinstance(raw_path, str) or not raw_path.strip():
            return None
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute() or candidate.is_symlink():
            return None
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        if resolved != candidate or not resolved.is_dir():
            return None
        for filename in REQUIRED_MODEL_FILES:
            path = resolved / filename
            if path.is_symlink() or not path.is_file():
                return None
            try:
                size = path.stat().st_size
            except OSError:
                return None
            if filename == "model.bin" and not 0 < size <= MAX_MODEL_BYTES:
                return None
            if filename != "model.bin" and size > 20 * 1024 * 1024:
                return None
        expected_sha256 = self._model_sha256_provider()
        if not isinstance(expected_sha256, str) or not MODEL_SHA256_RE.fullmatch(expected_sha256):
            return None
        model_path = resolved / "model.bin"
        try:
            model_stat = model_path.stat()
        except OSError:
            return None
        fingerprint = (str(resolved), model_stat.st_size, model_stat.st_mtime_ns, expected_sha256)
        if self._verified_model_fingerprint != fingerprint:
            digest = hashlib.sha256()
            try:
                with model_path.open("rb") as model_file:
                    while chunk := model_file.read(1024 * 1024):
                        digest.update(chunk)
            except OSError:
                return None
            if digest.hexdigest() != expected_sha256:
                self._verified_model_fingerprint = None
                return None
            self._verified_model_fingerprint = fingerprint
        return resolved

    def _load_model(self, model_dir: Path) -> Any:
        if self._model is not None and self._loaded_model_dir == model_dir:
            return self._model
        factory = self._model_factory
        if factory is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise LocalVoiceNotReadyError("Install the optional requirements-voice.txt dependencies") from exc
            factory = WhisperModel
        try:
            self._model = factory(
                str(model_dir),
                device="cpu",
                compute_type="int8",
                cpu_threads=2,
                num_workers=1,
                local_files_only=True,
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            raise LocalVoiceError("Local Whisper model could not be loaded") from None
        self._loaded_model_dir = model_dir
        return self._model

    def _read_duration(self, audio_path: Path) -> float:
        if self._duration_reader is not None:
            return float(self._duration_reader(audio_path))
        try:
            import av
        except ImportError as exc:
            raise LocalVoiceNotReadyError("PyAV is unavailable; reinstall requirements-voice.txt") from exc
        try:
            with av.open(str(audio_path)) as container:
                if container.duration is not None:
                    return float(container.duration / av.time_base)
                audio_streams = [stream for stream in container.streams if stream.type == "audio"]
                if audio_streams and audio_streams[0].duration is not None:
                    stream = audio_streams[0]
                    return float(stream.duration * stream.time_base)
        except (av.error.FFmpegError, OSError, ValueError):
            raise LocalAudioError("Audio could not be decoded locally") from None
        raise LocalAudioError("Audio duration could not be determined")


class LocalVoiceProxy:
    """Loopback-only client for the separately versioned Python 3.12 Whisper worker."""

    def __init__(self, timeout_s: float = VOICE_WORKER_TIMEOUT_S, state_store: LocalVoiceWorkerStateStore | None = None) -> None:
        if not 1 <= timeout_s <= 60:
            raise ValueError("Local voice worker timeout must be between 1 and 60 seconds")
        self._timeout_s = timeout_s
        self._state_store = state_store or LocalVoiceWorkerStateStore()

    def status(self) -> dict[str, Any]:
        try:
            state = self._state_store.load()
        except LocalVoiceError:
            return {"ready": False, "worker_running": False, "worker_state_available": False, "supported_languages": []}
        if state is None:
            return {"ready": False, "worker_running": False, "worker_state_available": False, "supported_languages": []}
        connection: http.client.HTTPConnection | None = None
        try:
            connection, payload = self._connect_verified(state)
        except LocalVoiceError:
            return {"ready": False, "worker_running": False, "worker_state_available": True, "supported_languages": []}
        finally:
            if connection is not None:
                connection.close()
        return {
            "ready": payload["ready"],
            "worker_running": True,
            "worker_state_available": True,
            "supported_languages": payload["supported_languages"],
        }

    def transcribe(self, audio: bytes, content_type: str, language: str | None = None) -> dict[str, str]:
        audio_type, _ = validate_audio(audio, content_type)
        try:
            state = self._state_store.load()
        except LocalVoiceError as exc:
            raise LocalVoiceNotReadyError("Private local worker state is unavailable") from exc
        if state is None:
            raise LocalVoiceNotReadyError("Start the local Whisper worker first")
        connection, worker_status = self._connect_verified(state)
        if not worker_status["ready"]:
            connection.close()
            raise LocalVoiceNotReadyError("Local Whisper worker is not ready")
        if language is not None and language not in worker_status["supported_languages"]:
            connection.close()
            raise LocalAudioError("Selected language is not supported by the configured local model")
        try:
            connection.request(
                "POST",
                "/transcribe",
                body=audio,
                headers={
                    "Accept": "application/json",
                    "Content-Type": audio_type,
                    "Origin": self._main_origin(),
                    "X-Jarvis-Worker-Token": state["token"],
                    **({"X-Jarvis-Language": language} if language else {}),
                },
            )
            response = connection.getresponse()
            payload = self._read_json_response(response)
            if response.status == 503:
                raise LocalVoiceNotReadyError("Local Whisper worker is not ready")
            if response.status == 400:
                worker_error = payload.get("error")
                if isinstance(worker_error, str) and worker_error in SAFE_LOCAL_AUDIO_ERRORS:
                    raise LocalAudioError(worker_error)
                raise LocalAudioError("Local Whisper worker rejected the audio")
            if response.status != 200:
                raise LocalVoiceError("Local Whisper worker failed")
            transcript = payload.get("transcript")
            language = payload.get("language", "")
            if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > MAX_TRANSCRIPT_CHARS:
                raise LocalVoiceError("Local Whisper worker returned an invalid transcript")
            if not isinstance(language, str) or len(language) > 32:
                raise LocalVoiceError("Local Whisper worker returned invalid language metadata")
            return {"transcript": transcript, "language": language}
        except (http.client.HTTPException, OSError, TimeoutError):
            raise LocalVoiceError("Local Whisper worker is unavailable") from None
        finally:
            connection.close()

    def _connect_verified(
        self,
        state: dict[str, Any],
    ) -> tuple[http.client.HTTPConnection, dict[str, Any]]:
        connection = http.client.HTTPConnection(
            VOICE_WORKER_HOST,
            state["port"],
            timeout=self._timeout_s,
        )
        try:
            connection.request(
                "GET",
                "/healthz",
                headers={"Accept": "application/json", "Origin": self._main_origin()},
            )
            response = connection.getresponse()
            payload = self._read_json_response(response)
            if (
                response.status != 200
                or payload.get("instance_id") != state["instance_id"]
                or not isinstance(payload.get("ready"), bool)
            ):
                raise LocalVoiceNotReadyError("Local Whisper worker identity could not be verified")
            languages = payload.get("supported_languages")
            if (
                not isinstance(languages, list)
                or not languages
                or len(languages) > 128
                or any(not isinstance(item, str) or not WHISPER_LANGUAGE_RE.fullmatch(item) for item in languages)
                or len(set(languages)) != len(languages)
            ):
                raise LocalVoiceNotReadyError("Local Whisper worker language profile could not be verified")
            return connection, payload
        except LocalVoiceError:
            connection.close()
            raise
        except (http.client.HTTPException, OSError, TimeoutError):
            connection.close()
            raise LocalVoiceError("Local Whisper worker is unavailable") from None

    @staticmethod
    def _read_json_response(response: http.client.HTTPResponse) -> dict[str, Any]:
        raw = response.read(MAX_VOICE_RESPONSE_BYTES + 1)
        if len(raw) > MAX_VOICE_RESPONSE_BYTES:
            raise LocalVoiceError("Local Whisper worker response exceeded the size limit")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LocalVoiceError("Local Whisper worker returned invalid data") from exc
        if not isinstance(payload, dict):
            raise LocalVoiceError("Local Whisper worker returned invalid data")
        return payload

    @staticmethod
    def _main_origin() -> str:
        try:
            port = int(os.environ.get("JARVIS_PORT", "4700"))
        except ValueError as exc:
            raise LocalVoiceNotReadyError("JARVIS_PORT is invalid for the local worker") from exc
        if not 1 <= port <= 65535:
            raise LocalVoiceNotReadyError("JARVIS_PORT is invalid for the local worker")
        return f"http://127.0.0.1:{port}"
