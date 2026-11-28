from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build


class BuildTests(unittest.TestCase):
    def test_build_creates_empty_user_vault_for_fresh_source_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            notes_dir = root / "notes"
            output = root / "viewer" / "graph-data.js"
            with patch("sys.argv", ["build.py", "--notes", str(notes_dir), "--out", str(output)]):
                build.main()

            self.assertTrue(notes_dir.is_dir())
            self.assertTrue(output.is_file())
            self.assertIn('"nodes": []', output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
