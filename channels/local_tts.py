"""Optional local speech-dispatcher output for browsers without installed voices."""

from __future__ import annotations

import re
import shutil
import subprocess
from threading import Lock
from typing import Any

MAX_LOCAL_TTS_CHARS = 1200
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}$")
STATUS_TIMEOUT_S = 3.0
SPEECH_TIMEOUT_S = 45.0
OUTPUT_MODULE = "espeak-ng"


class LocalTTSError(RuntimeError):
    """Base error for local speech output."""


class LocalTTSRequestError(LocalTTSError):
    """The local speech request is invalid."""


class LocalTTSUnavailableError(LocalTTSError):
    """Speech Dispatcher is unavailable or failed."""


class LocalTTSBusyError(LocalTTSError):
    """Another local speech request is already active."""


class LocalTTSTimeoutError(LocalTTSError):
    """Speech output exceeded its time limit."""


class LocalSpeechDispatcher:
    def __init__(self) -> None:
        self._speech_lock = Lock()

    def status(self) -> dict[str, Any]:
        binary = shutil.which("spd-say")
        if not binary:
            return {"available": False, "backend": "speech-dispatcher"}
        try:
            result = subprocess.run(
                [binary, "--list-output-modules"],
                capture_output=True,
                text=True,
                timeout=STATUS_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"available": False, "backend": "speech-dispatcher"}
        modules = {line.strip().lower() for line in result.stdout.splitlines()[1:] if line.strip()}
        return {
            "available": result.returncode == 0 and OUTPUT_MODULE in modules,
            "backend": "speech-dispatcher",
        }

    def speak(self, text: Any, language: Any) -> None:
        if not isinstance(text, str):
            raise LocalTTSRequestError("Speech text must be a string")
        clean = text.strip()
        if not clean or len(clean) > MAX_LOCAL_TTS_CHARS:
            raise LocalTTSRequestError(f"Speech text must be between 1 and {MAX_LOCAL_TTS_CHARS} characters")
        if not isinstance(language, str) or not LANGUAGE_RE.fullmatch(language.lower()):
            raise LocalTTSRequestError("Speech language must be a two- or three-letter ISO code")

        binary = shutil.which("spd-say")
        if not binary:
            raise LocalTTSUnavailableError("Local speech-dispatcher is unavailable")
        if not self._speech_lock.acquire(blocking=False):
            raise LocalTTSBusyError("Local speech output is already in progress")
        try:
            try:
                result = subprocess.run(
                    [
                        binary,
                        "--wait",
                        "--language",
                        language.lower(),
                        "--output-module",
                        OUTPUT_MODULE,
                        "--voice-type",
                        "male1",
                        "--application-name",
                        "JARVIS",
                        "--connection-name",
                        "jarvis",
                        "--pipe-mode",
                    ],
                    input=clean.encode("utf-8"),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=SPEECH_TIMEOUT_S,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                try:
                    self.stop()
                except LocalTTSUnavailableError as stop_error:
                    raise LocalTTSUnavailableError(
                        "Local speech timed out and cancellation could not be confirmed"
                    ) from stop_error
                raise LocalTTSTimeoutError("Local speech output timed out") from exc
            except OSError as exc:
                raise LocalTTSUnavailableError("Local speech-dispatcher could not be started") from exc
            if result.returncode != 0:
                raise LocalTTSUnavailableError("Local speech-dispatcher failed to play the text")
        finally:
            self._speech_lock.release()

    def stop(self) -> None:
        binary = shutil.which("spd-say")
        if not binary:
            raise LocalTTSUnavailableError("Local speech-dispatcher is unavailable")
        try:
            result = subprocess.run(
                [
                    binary,
                    "--cancel",
                    "--output-module",
                    OUTPUT_MODULE,
                    "--application-name",
                    "JARVIS",
                    "--connection-name",
                    "jarvis",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=STATUS_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise LocalTTSUnavailableError("Local speech-dispatcher did not respond to cancellation") from exc
        except OSError as exc:
            raise LocalTTSUnavailableError("Local speech-dispatcher could not be started") from exc
        if result.returncode != 0:
            raise LocalTTSUnavailableError("Local speech-dispatcher could not cancel speech")
