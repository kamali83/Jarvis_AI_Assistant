from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.indexer import NotesIndexCache, scan_notes


class NotesIndexCacheTests(unittest.TestCase):
    def test_reuses_parsed_records_when_vault_is_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            notes_dir = Path(temp_dir)
            (notes_dir / "Alpha.md").write_text("# Alpha\n\nfirst version\n", encoding="utf-8")
            cache = NotesIndexCache(notes_dir)
            with patch("core.indexer.scan_notes", wraps=scan_notes) as scan:
                first = cache.scan()
                second = cache.scan()

        self.assertEqual(scan.call_count, 1)
        self.assertEqual(first, second)

    def test_refreshes_records_after_edit_add_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            notes_dir = Path(temp_dir)
            alpha = notes_dir / "Alpha.md"
            beta = notes_dir / "Beta.md"
            alpha.write_text("# Alpha\n\nfirst version\n", encoding="utf-8")
            cache = NotesIndexCache(notes_dir)

            initial = cache.scan()
            alpha.write_text("# Alpha\n\nchanged content with a different size\n", encoding="utf-8")
            edited = cache.scan()
            beta.write_text("# Beta\n\nsecond note\n", encoding="utf-8")
            added = cache.scan()
            alpha.unlink()
            deleted = cache.scan()

        self.assertIn("changed content", edited[0]["text"])
        self.assertEqual([record["label"] for record in added], ["Alpha", "Beta"])
        self.assertEqual([record["id"] for record in added], [0, 1])
        self.assertEqual([record["label"] for record in deleted], ["Beta"])
        self.assertEqual(deleted[0]["id"], 0)
        self.assertEqual(initial[0]["label"], "Alpha")

    def test_refreshes_when_missing_vault_is_created(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            notes_dir = Path(temp_dir) / "notes"
            cache = NotesIndexCache(notes_dir)
            self.assertEqual(cache.scan(), [])
            notes_dir.mkdir()
            (notes_dir / "New.md").write_text("# New\n", encoding="utf-8")

            self.assertEqual(cache.scan()[0]["label"], "New")


if __name__ == "__main__":
    unittest.main()
