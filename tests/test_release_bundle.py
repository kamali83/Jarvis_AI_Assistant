from __future__ import annotations

import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.build_release_bundle import ReleaseBundleError, build_bundle, validate_path_list


class ReleaseBundleTests(unittest.TestCase):
    def test_private_paths_are_rejected(self) -> None:
        for path in (
            "config.json",
            "local/config.json",
            "tokens/google-oauth.json",
            "notes/private.md",
            ".voice-models/model.bin",
            "viewer/vendor/mediapipe/hand_landmarker.task",
            "logs/chat.jsonl",
            "JARVIS-Prompt-Pack.pdf",
        ):
            with self.subTest(path=path), self.assertRaises(ReleaseBundleError):
                validate_path_list([path])

    def test_clean_source_bundle_is_reproducible_and_contains_commit_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Jarvis Test"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "jarvis-test@example.invalid"], check=True)
            (root / "README.md").write_text("safe source\n", encoding="utf-8")
            (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
            (root / "config.example.json").write_text("{}\n", encoding="utf-8")
            (root / "config.json").write_text("{\"api_key\":\"must-not-ship\"}\n", encoding="utf-8")
            (root / "notes").mkdir()
            (root / "notes" / "private.md").write_text("private vault\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "README.md", "LICENSE", "config.example.json", "config.json", "notes/private.md"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "fixture"], check=True)
            # Secret-bearing paths are intentionally tracked in this fixture to verify the hard stop.
            with self.assertRaisesRegex(ReleaseBundleError, "configuration is tracked"):
                build_bundle(root, root / "dist" / "release.tar.gz")

            subprocess.run(["git", "-C", str(root), "rm", "-q", "config.json", "notes/private.md"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "remove private paths"], check=True)
            archive_path = root / "dist" / "release.tar.gz"
            archive, checksum = build_bundle(root, archive_path)
            digest_first = checksum.read_text(encoding="ascii")
            build_bundle(root, archive_path)
            self.assertEqual(checksum.read_text(encoding="ascii"), digest_first)
            self.assertTrue(archive.is_file())

            with tarfile.open(archive, "r:gz") as tar:
                names = set(tar.getnames())
                self.assertIn("jarvis/LICENSE", names)
                self.assertIn("jarvis/config.example.json", names)
                self.assertNotIn("jarvis/config.json", names)
                self.assertNotIn("jarvis/notes/private.md", names)
                manifest = json.load(tar.extractfile("jarvis/RELEASE-MANIFEST.json"))
            self.assertRegex(manifest["source_commit"], r"^[a-f0-9]{40}$")
            self.assertIn("README.md", manifest["files"])


if __name__ == "__main__":
    unittest.main()
