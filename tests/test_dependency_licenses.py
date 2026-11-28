from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from scripts.check_dependency_licenses import locked_requirements
except ModuleNotFoundError as exc:
    if exc.name != "packaging":
        raise
    locked_requirements = None


@unittest.skipIf(locked_requirements is None, "packaging is provided by the CI security-tool set")
class DependencyLicenseTests(unittest.TestCase):
    def test_lock_reader_selects_exact_pins_for_current_platform(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "requirements.txt"
            lock_path.write_text(
                "shared-package==1.2.3\n"
                "win-only==4.5.6 ; sys_platform == 'win32'\n"
                "linux-only==7.8.9 ; sys_platform == 'linux'\n"
            )
            environment = {"sys_platform": "win32"}

            requirements = locked_requirements([lock_path], environment)

        self.assertEqual(set(requirements), {"shared-package", "win-only"})
        self.assertEqual(str(requirements["win-only"].specifier), "==4.5.6")

    def test_lock_reader_rejects_unpinned_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "requirements.txt"
            lock_path.write_text("example-package>=1.0\n")

            with self.assertRaisesRegex(ValueError, "not exactly pinned"):
                locked_requirements([lock_path])


if __name__ == "__main__":
    unittest.main()
