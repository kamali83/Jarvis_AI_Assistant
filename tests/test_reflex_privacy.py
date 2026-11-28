from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reflex.reflex import ReflexBay, ask
from reflex.watcher import format_entry


class ReflexPrivacyTests(unittest.TestCase):
    def test_new_reflex_log_records_length_not_utterance(self) -> None:
        private_text = "confidential phrase 93f1"
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "reflex.jsonl"
            bay = ReflexBay(log_path)
            with patch("reflex.reflex.BAY", bay):
                ask(
                    {"utterance": private_text},
                    [],
                    "privacy-test",
                    fallback_fn=lambda _state, _questions: {
                        "lane": "vault",
                        "complete": 0.9,
                        "echo": private_text,
                    },
                )

            serialized = log_path.read_text(encoding="utf-8")
            entry = json.loads(serialized)
            self.assertNotIn(private_text, serialized)
            self.assertNotIn("utterance", entry)
            self.assertEqual(entry["utterance_chars"], len(private_text))
            self.assertEqual(entry["answers"], {"lane": "vault", "complete": 0.9})

    def test_tail_redacts_legacy_utterance_fields(self) -> None:
        private_text = "old confidential utterance"
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "reflex.jsonl"
            log_path.write_text(
                json.dumps({"utterance": private_text, "answers": {"echo": private_text}, "purpose": "old"}) + "\n",
                encoding="utf-8",
            )
            entry = ReflexBay(log_path).tail(1)[0]

        self.assertNotIn("utterance", entry)
        self.assertEqual(entry["utterance_chars"], len(private_text))
        self.assertEqual(entry["answers"], {})

    def test_watcher_never_prints_legacy_utterance(self) -> None:
        rendered = format_entry({"purpose": "old", "utterance": "private content", "answers": {}})

        self.assertNotIn("private content", rendered)
        self.assertIn("utterance withheld", rendered)


if __name__ == "__main__":
    unittest.main()
