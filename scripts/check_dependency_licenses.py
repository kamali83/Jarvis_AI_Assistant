#!/usr/bin/env python3
"""Inventory locked Python dependencies and enforce scope-specific license policy."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys

from packaging.markers import default_environment
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_RUNTIME_LICENSES = (
    "0BSD;Apache-2.0;Apache License 2.0;Apache Software License;"
    "Apache-2.0 OR BSD-3-Clause;BSD;BSD License;BSD-2-Clause;BSD-3-Clause;"
    "ISC;ISC License;MIT;MIT License;MIT-0;PSF;PSF-2.0;PSFL;"
    "Python Software Foundation License;Unlicense"
)


def locked_requirements(
    lock_paths: list[Path], environment: dict[str, str] | None = None
) -> dict[str, Requirement]:
    """Return active, exact-pinned requirements from universal pip lock files."""
    marker_environment = environment if environment is not None else default_environment()
    requirements: dict[str, Requirement] = {}
    for lock_path in lock_paths:
        for line_number, raw_line in enumerate(lock_path.read_text().splitlines(), 1):
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("--"):
                continue
            line = line.removesuffix("\\").strip()
            try:
                requirement = Requirement(line)
            except InvalidRequirement as exc:
                raise ValueError(f"Invalid lock entry at {lock_path}:{line_number}") from exc
            if requirement.marker and not requirement.marker.evaluate(marker_environment):
                continue
            pins = list(requirement.specifier)
            if (
                len(pins) != 1
                or pins[0].operator != "=="
                or "*" in pins[0].version
            ):
                raise ValueError(f"Dependency is not exactly pinned at {lock_path}:{line_number}")
            name = canonicalize_name(requirement.name)
            previous = requirements.get(name)
            if previous and previous.specifier != requirement.specifier:
                raise ValueError(f"Conflicting active pins for {requirement.name}")
            requirements[name] = requirement
    if not requirements:
        raise ValueError("No active dependencies found in the supplied lock files")
    return requirements


def installed_package_names(requirements: dict[str, Requirement]) -> list[str]:
    names: list[str] = []
    for canonical_name, requirement in sorted(requirements.items()):
        try:
            distribution = importlib.metadata.distribution(requirement.name)
        except importlib.metadata.PackageNotFoundError as exc:
            raise RuntimeError(f"Locked dependency {requirement.name} is not installed") from exc
        if not requirement.specifier.contains(distribution.version, prereleases=True):
            raise RuntimeError(
                f"Installed {requirement.name}=={distribution.version} does not match "
                f"lock pin {requirement.specifier}"
            )
        names.append(distribution.metadata.get("Name") or canonical_name)
    return names


def lock_paths_for_scope(scope: str) -> list[Path]:
    if scope == "runtime":
        names = ["requirements.txt"]
    elif scope == "voice":
        names = ["requirements.txt", "requirements-voice.txt"]
    elif scope == "security":
        names = ["requirements-security.txt"]
    else:
        raise ValueError("Unsupported dependency license scope")
    return [ROOT / name for name in names]


def run_license_report(scope: str, report_path: Path) -> None:
    requirements = locked_requirements(lock_paths_for_scope(scope))
    packages = installed_package_names(requirements)
    report_path = report_path.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    base_command = [
        sys.executable,
        "-m",
        "piplicenses",
        "--from=mixed",
        "--format=json",
        "--packages",
        *packages,
    ]
    if scope == "security":
        base_command.insert(5, "--with-system")
    subprocess.run(
        [*base_command[:5], f"--output-file={report_path}", *base_command[5:]],
        cwd=ROOT,
        check=True,
    )
    report = json.loads(report_path.read_text())
    reported = {canonicalize_name(item["Name"]) for item in report}
    missing = set(requirements) - reported
    if missing:
        raise RuntimeError("License report omitted locked packages: " + ", ".join(sorted(missing)))

    policy = ["--fail-on=UNKNOWN"] if scope in {"voice", "security"} else [
        f"--allow-only={ALLOWED_RUNTIME_LICENSES}"
    ]
    subprocess.run([*base_command, *policy], cwd=ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("runtime", "voice", "security"), required=True)
    parser.add_argument("--report-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    run_license_report(args.scope, args.report_dir / f"license-report-{args.scope}.json")


if __name__ == "__main__":
    main()
