from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import ConfigurationError, call_active_brain, load_config


class LoadConfigTests(unittest.TestCase):
    def test_missing_config_uses_legacy_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("server.CONFIG_PATH", Path(temp_dir) / "missing.json"):
                self.assertEqual(load_config(), {})

    def test_rejects_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text("{bad", encoding="utf-8")
            with patch("server.CONFIG_PATH", config_path):
                with self.assertRaisesRegex(ConfigurationError, "invalid JSON"):
                    load_config()

    def test_rejects_unregistered_legacy_model_before_provider_call(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "Legacy model ID is unsupported"):
            call_active_brain({"model": "not-registered"}, [], "question")

    def test_legacy_provider_receives_selected_language_system_prompt(self) -> None:
        with (
            patch("server.SWAP.get_active", return_value={"provider": "ollama", "model": "test-model"}),
            patch("server.MODEL_IDS", {"test-model"}),
            patch("server.call_ollama", return_value="respuesta") as call_provider,
        ):
            answer, configured = call_active_brain(
                {}, [], "user turn", system_prompt="Respond in Spanish (Spain)."
            )

        self.assertEqual(answer, "respuesta")
        self.assertTrue(configured)
        self.assertEqual(call_provider.call_args.args[1], "Respond in Spanish (Spain).")

    def test_legacy_provider_receives_optional_output_limit(self) -> None:
        with (
            patch("server.SWAP.get_active", return_value={"provider": "ollama", "model": "test-model"}),
            patch("server.MODEL_IDS", {"test-model"}),
            patch("server.call_ollama", return_value="translated") as call_provider,
        ):
            answer, configured = call_active_brain(
                {}, [], "fixed UI labels only", system_prompt="Translate labels.", max_tokens=2048
            )

        self.assertEqual(answer, "translated")
        self.assertTrue(configured)
        self.assertEqual(call_provider.call_args.kwargs["max_tokens"], 2048)

    def test_rejects_non_object_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.json"
            config_path.write_text("[]", encoding="utf-8")
            with patch("server.CONFIG_PATH", config_path):
                with self.assertRaisesRegex(ConfigurationError, "JSON object"):
                    load_config()


if __name__ == "__main__":
    unittest.main()
