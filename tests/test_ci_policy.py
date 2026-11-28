from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


class CiPolicyTests(unittest.TestCase):
    def test_external_github_actions_are_pinned_to_full_commit_shas(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        action_refs = re.findall(r"^\s+uses:\s+(\S+)", workflow, flags=re.MULTILINE)

        self.assertTrue(action_refs)
        for action_ref in action_refs:
            with self.subTest(action=action_ref):
                self.assertRegex(action_ref, r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[a-f0-9]{40}$")

    def test_ci_has_read_only_repository_permissions_and_no_secret_references(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertNotIn("workflow_run:", workflow)

    def test_ci_enforces_hashes_and_runs_advisory_audit_with_cyclonedx_output(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("--require-hashes -r requirements.txt -r requirements-security.txt", workflow)
        self.assertIn("--requirement requirements.txt --strict --require-hashes", workflow)
        self.assertIn("--format cyclonedx-json --output sbom.cdx.json", workflow)
        self.assertIn("--requirement requirements-security.txt --strict --require-hashes", workflow)

    def test_optional_whisper_dependencies_are_only_installed_on_python_312_without_weights(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("if: matrix.python-version == '3.12'", workflow)
        self.assertIn("--require-hashes -r requirements-voice.txt", workflow)
        self.assertIn("without model weights", workflow)


if __name__ == "__main__":
    unittest.main()
