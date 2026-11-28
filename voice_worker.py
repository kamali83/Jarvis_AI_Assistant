#!/usr/bin/env python3
"""Optional Python 3.12 loopback worker for local-only faster-whisper transcription."""

from __future__ import annotations

import json
import os
import secrets
import signal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from channels.local_voice import (
    MAX_AUDIO_BYTES,
    LocalAudioError,
    LocalVoiceBusyError,
    LocalVoiceError,
    LocalVoiceNotReadyError,
    LocalVoiceWorkerStateStore,
    LocalWhisperService,
    normalize_audio_type,
)

HOST = "127.0.0.1"
PORT = 4711
MAIN_PORT = int(os.environ.get("JARVIS_PORT", "4700"))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{MAIN_PORT}", f"http://localhost:{MAIN_PORT}"}
LOCAL_WHISPER = LocalWhisperService()
WORKER_STATE_STORE = LocalVoiceWorkerStateStore()
WORKER_STATE: dict | None = None


def _handle_sigterm(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


class VoiceWorkerHandler(BaseHTTPRequestHandler):
    server_version = "JARVIS-Voice/1.0"
    protocol_version = "HTTP/1.1"

    def _send_json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def _check_host(self) -> bool:
        if (self.headers.get("Host") or "").strip().lower() not in ALLOWED_HOSTS:
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Foreign Host refused"})
            return False
        return True

    def _check_origin(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin not in ALLOWED_ORIGINS:
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "JARVIS Origin required"})
            return False
        return True

    def _check_token(self) -> bool:
        supplied = self.headers.get("X-Jarvis-Worker-Token", "")
        expected = WORKER_STATE.get("token", "") if WORKER_STATE else ""
        if not expected or not secrets.compare_digest(supplied, expected):
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Worker authentication failed"})
            return False
        return True

    def do_GET(self) -> None:
        if not self._check_host() or not self._check_origin():
            return
        if self.path == "/healthz":
            voice_status = LOCAL_WHISPER.status()
            self._send_json(HTTPStatus.OK, {
                "ready": voice_status["ready"],
                "instance_id": WORKER_STATE["instance_id"] if WORKER_STATE else "",
                "supported_languages": voice_status["supported_languages"],
            })
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

    def do_POST(self) -> None:
        if not self._check_host() or not self._check_origin() or not self._check_token():
            return
        if self.path != "/transcribe":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
            return
        if content_length <= 0 or content_length > MAX_AUDIO_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Audio size is out of bounds"})
            return
        audio = self.rfile.read(content_length)
        if len(audio) != content_length:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Incomplete audio request"})
            return
        content_type = normalize_audio_type(self.headers.get("Content-Type", ""))
        language = (self.headers.get("X-Jarvis-Language") or "").strip().lower() or None
        try:
            result = LOCAL_WHISPER.transcribe(audio, content_type, language=language)
        except LocalAudioError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        except (LocalVoiceBusyError, LocalVoiceNotReadyError) as exc:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
            return
        except LocalVoiceError:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"error": "Local Whisper transcription failed"})
            return
        self._send_json(HTTPStatus.OK, result)

    def log_message(self, _format: str, *_args: object) -> None:
        return


def main() -> None:
    global WORKER_STATE
    httpd = VoiceWorkerHTTPServer((HOST, PORT), VoiceWorkerHandler)
    try:
        signal.signal(signal.SIGTERM, _handle_sigterm)
        WORKER_STATE = WORKER_STATE_STORE.create(httpd.server_address[1])
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if WORKER_STATE:
            WORKER_STATE_STORE.clear(WORKER_STATE["instance_id"])
            WORKER_STATE = None


class VoiceWorkerHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    main()
