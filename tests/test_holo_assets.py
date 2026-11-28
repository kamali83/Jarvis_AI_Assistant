from __future__ import annotations

import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.setup_holo_assets import HoloAssetError, _extract_pinned_package, _write_verified


class HoloAssetSetupTests(unittest.TestCase):
    def test_invalid_npm_archive_is_rejected_before_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("scripts.setup_holo_assets.TARGET_DIR", Path(temp_dir)):
                with self.assertRaisesRegex(HoloAssetError, "SHA-512"):
                    _extract_pinned_package(b"not the pinned npm archive")
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_verified_asset_writer_refuses_to_replace_existing_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "model.task"
            target.write_bytes(b"existing data")

            with self.assertRaisesRegex(HoloAssetError, "differs from the pinned source"):
                _write_verified(target, b"unexpected data")

            self.assertEqual(target.read_bytes(), b"existing data")


if __name__ == "__main__":
    unittest.main()
