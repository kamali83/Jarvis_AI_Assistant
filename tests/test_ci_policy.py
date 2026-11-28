from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release-candidate.yml"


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
        self.assertIn("--require-hashes -r requirements.txt", workflow)
        self.assertIn("--requirement requirements.txt --strict --require-hashes", workflow)
        self.assertIn("--format cyclonedx-json --output sbom.cdx.json", workflow)
        self.assertIn("--requirement requirements-security.txt --strict --require-hashes", workflow)
        self.assertIn("name: Inventory CI security-tool licenses", workflow)
        self.assertIn("run: python -m scripts.check_dependency_licenses --scope security", workflow)

    def test_python_310_skips_scanner_with_no_supported_vulnerability_fix(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        security_requirements = (ROOT / "requirements-security.txt").read_text(encoding="utf-8")
        self.assertIn(
            "if: matrix.python-version != '3.10'\n        run: python -m pip install --no-input --require-hashes -r requirements-security.txt",
            workflow,
        )
        self.assertIn(
            "if: matrix.python-version != '3.10'\n        run: python -m pip_audit --requirement requirements-security.txt --strict --require-hashes",
            workflow,
        )
        self.assertIn("filelock==4.3.1", security_requirements)
        self.assertNotRegex(
            security_requirements,
            r"(?m)^filelock==4\.1\.0",
        )

    def test_ci_runs_hash_locked_bandit_for_high_confidence_high_severity_python_findings(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        security_requirements = (ROOT / "requirements-security.in").read_text(encoding="utf-8")
        self.assertIn("bandit==1.9.4", security_requirements)
        self.assertIn(
            "python -m bandit --recursive --severity-level high --confidence-level high",
            workflow,
        )

    def test_secret_scan_verifies_pinned_binary_and_redacts_introduced_commit_scan(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        secret_job = workflow.split("  secret-scan:", 1)[1]
        self.assertIn('GITLEAKS_VERSION: "8.30.1"', secret_job)
        self.assertIn('GITLEAKS_SHA256: "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"', secret_job)
        self.assertIn("fetch-depth: 0", secret_job)
        self.assertIn("persist-credentials: false", secret_job)
        self.assertIn("sha256sum --check --strict", secret_job)
        self.assertIn("gitleaks git --redact --no-banner --exit-code 1 --log-opts", secret_job)

    def test_optional_whisper_dependencies_are_only_installed_on_python_312_without_weights(self) -> None:
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("if: matrix.python-version == '3.12'", workflow)
        self.assertIn("--require-hashes -r requirements-voice.txt", workflow)
        self.assertIn("without model weights", workflow)

    def test_private_user_attestation_fails_before_candidate_checkout_or_upload(self) -> None:
        workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
        guard = workflow.index("Refuse unsupported private-repository attestations")
        checkout = workflow.index("Check out source")
        upload = workflow.index("Upload candidate for explicit attestation")
        self.assertIn("github.event.repository.private", workflow[guard:checkout])
        self.assertIn("github.event.repository.owner.type == 'User'", workflow[guard:checkout])
        self.assertIn("no candidate was uploaded", workflow[guard:checkout])
        self.assertLess(guard, checkout)
        self.assertLess(guard, upload)


if __name__ == "__main__":
    unittest.main()
