from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from channels.local_tts import (
    LocalSpeechDispatcher,
    LocalTTSRequestError,
    LocalTTSTimeoutError,
    LocalTTSUnavailableError,
)


class LocalSpeechDispatcherTests(unittest.TestCase):
    @patch("channels.local_tts.shutil.which", return_value="/usr/bin/spd-say")
    @patch("channels.local_tts.subprocess.run")
    def test_status_requires_a_reachable_output_module(self, run, _which) -> None:
        run.return_value = subprocess.CompletedProcess([], 0, stdout="OUTPUT MODULES\nespeak-ng\n", stderr="")
        self.assertEqual(
            LocalSpeechDispatcher().status(),
            {"available": True, "backend": "speech-dispatcher"},
        )
        run.return_value = subprocess.CompletedProcess([], 0, stdout="OUTPUT MODULES\nremote-synth\n", stderr="")
        self.assertEqual(
            LocalSpeechDispatcher().status(),
            {"available": False, "backend": "speech-dispatcher"},
        )
        run.return_value = subprocess.CompletedProcess([], 1, stdout="", stderr="")
        self.assertEqual(
            LocalSpeechDispatcher().status(),
            {"available": False, "backend": "speech-dispatcher"},
        )

    @patch("channels.local_tts.shutil.which", return_value="/usr/bin/spd-say")
    @patch("channels.local_tts.subprocess.run")
    def test_speak_passes_text_as_stdin_and_uses_fixed_local_options(self, run, _which) -> None:
        run.return_value = subprocess.CompletedProcess([], 0)
        LocalSpeechDispatcher().speak("  Hello, JARVIS.  ", "EN")

        args, kwargs = run.call_args
        self.assertEqual(kwargs["input"], b"Hello, JARVIS.")
        self.assertIn("--pipe-mode", args[0])
        self.assertIn("--wait", args[0])
        self.assertEqual(args[0][args[0].index("--language") + 1], "en")
        self.assertEqual(args[0][args[0].index("--output-module") + 1], "espeak-ng")
        self.assertNotIn("Hello, JARVIS.", args[0])

    @patch("channels.local_tts.shutil.which", return_value="/usr/bin/spd-say")
    @patch("channels.local_tts.subprocess.run")
    def test_speak_rejects_invalid_text_and_language_without_running_command(self, run, _which) -> None:
        service = LocalSpeechDispatcher()
        with self.assertRaises(LocalTTSRequestError):
            service.speak(" ", "en")
        with self.assertRaises(LocalTTSRequestError):
            service.speak("hello", "en;bad-option")
        with self.assertRaises(LocalTTSRequestError):
            service.speak("x" * 1201, "en")
        run.assert_not_called()

    @patch("channels.local_tts.shutil.which", return_value="/usr/bin/spd-say")
    @patch("channels.local_tts.subprocess.run")
    def test_timeout_is_explicit_cancels_audio_and_releases_the_single_speech_slot(self, run, _which) -> None:
        run.side_effect = [
            subprocess.TimeoutExpired("spd-say", 45),
            subprocess.CompletedProcess([], 0),
        ]
        service = LocalSpeechDispatcher()
        with self.assertRaises(LocalTTSTimeoutError):
            service.speak("Hello.", "en")
        self.assertIn("--cancel", run.call_args_list[1].args[0])
        self.assertTrue(service._speech_lock.acquire(blocking=False))
        service._speech_lock.release()

    @patch("channels.local_tts.shutil.which", return_value=None)
    @patch("channels.local_tts.subprocess.run")
    def test_speak_fails_closed_when_speech_dispatcher_is_missing(self, run, _which) -> None:
        with self.assertRaises(LocalTTSUnavailableError):
            LocalSpeechDispatcher().speak("Hello.", "en")
        run.assert_not_called()

    @patch("channels.local_tts.shutil.which", return_value="/usr/bin/spd-say")
    @patch("channels.local_tts.subprocess.run")
    def test_stop_uses_a_fixed_speech_dispatcher_connection(self, run, _which) -> None:
        run.return_value = subprocess.CompletedProcess([], 0)
        LocalSpeechDispatcher().stop()
        args, kwargs = run.call_args
        self.assertEqual(
            args[0],
            [
                "/usr/bin/spd-say",
                "--cancel",
                "--output-module",
                "espeak-ng",
                "--application-name",
                "JARVIS",
                "--connection-name",
                "jarvis",
            ],
        )
        self.assertEqual(kwargs["timeout"], 3.0)


if __name__ == "__main__":
    unittest.main()
