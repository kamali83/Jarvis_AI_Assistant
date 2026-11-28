from __future__ import annotations

import io
import unittest
import urllib.error
from unittest.mock import patch

from brain.providers.anthropic import call_anthropic
from brain.providers.ollama import call_ollama
from brain.providers.openai_compatible import call_openai_compatible
from brain.providers.openrouter import call_openrouter
from senses.sight import analyze_frame_anthropic


class ProviderErrorTests(unittest.TestCase):
    def test_http_error_bodies_are_not_in_provider_exceptions(self) -> None:
        secret_body = b"provider response may contain private request details"
        cases = [
            (
                "brain.providers.anthropic.urllib.request.urlopen",
                lambda: call_anthropic("test-key", "model", "system", []),
            ),
            (
                "brain.providers.openrouter.urllib.request.urlopen",
                lambda: call_openrouter("test-key", "model", "system", []),
            ),
            (
                "brain.providers.ollama.urllib.request.urlopen",
                lambda: call_ollama("model", "system", []),
            ),
            (
                "brain.providers.openai_compatible.urllib.request.urlopen",
                lambda: call_openai_compatible("https://model.example/v1", "model", "system", []),
            ),
            (
                "senses.sight.urllib.request.urlopen",
                lambda: analyze_frame_anthropic("test-key", "model", "aW1hZ2U=", "question"),
            ),
        ]

        for target, call in cases:
            with self.subTest(provider=target):
                error = urllib.error.HTTPError(
                    "https://provider.invalid/",
                    502,
                    "provider failed",
                    {},
                    io.BytesIO(secret_body),
                )
                try:
                    with patch(target, side_effect=error):
                        with self.assertRaises(RuntimeError) as raised:
                            call()
                finally:
                    error.close()
                self.assertNotIn(secret_body.decode(), str(raised.exception))
                self.assertIn("502", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
