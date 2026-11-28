#!/usr/bin/env python3
"""Build a source-only candidate archive from a clean Git checkout."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
MAX_BUNDLE_FILE_BYTES = 32 * 1024 * 1024
FORBIDDEN_DIRECTORIES = {
    "tokens", "logs", "notes", "data", ".voice-models", ".holo-models",
    ".venv", ".voice-venv",
}
FORBIDDEN_SUFFIXES = (".sqlite", ".sqlite3", ".db", ".db-wal", ".db-shm", ".jsonl")


class ReleaseBundleError(RuntimeError):
    """The source tree is unsafe or cannot be packaged reproducibly."""


def _run_git(root: Path, *arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", *arguments],
            cwd=root,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ReleaseBundleError("Release bundle requires a readable Git checkout") from exc
    return result.stdout


def tracked_paths(root: Path) -> list[str]:
    raw_paths = _run_git(root, "ls-files", "-z")
    paths = [item.decode("utf-8") for item in raw_paths.split(b"\0") if item]
    if not paths:
        raise ReleaseBundleError("Refusing to package an empty source tree")
    return sorted(paths)


def validate_path_list(paths: Iterable[str]) -> None:
    for value in paths:
        path = PurePosixPath(value)
        normalized = path.as_posix()
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ReleaseBundleError("Unsafe path in release file list")
        if path.name == "config.json" or path.name.startswith("config.json."):
            raise ReleaseBundleError(f"Private application configuration is tracked: {normalized}")
        if normalized == "viewer/graph-data.js":
            raise ReleaseBundleError("Generated note graph data must not be included in a source release")
        if any(part in FORBIDDEN_DIRECTORIES for part in path.parts):
            raise ReleaseBundleError(f"Private data or local model asset is tracked: {normalized}")
        if normalized == "viewer/vendor/mediapipe" or normalized.startswith("viewer/vendor/mediapipe/"):
            raise ReleaseBundleError(f"Locally provisioned HOLO asset must not ship in the source bundle: {normalized}")
        if normalized.lower().endswith(".pdf"):
            raise ReleaseBundleError(f"PDF content needs separate copyright review before release: {normalized}")
        if path.name == ".env" or path.name.startswith(".env.") or normalized.endswith(FORBIDDEN_SUFFIXES):
            raise ReleaseBundleError(f"Private runtime data is tracked: {normalized}")


def _ensure_clean_checkout(root: Path) -> str:
    changes = _run_git(root, "status", "--porcelain", "--untracked-files=no").decode("utf-8")
    if changes.strip():
        raise ReleaseBundleError("Release candidate requires a clean tracked worktree")
    commit = _run_git(root, "rev-parse", "HEAD").decode("ascii").strip()
    if len(commit) != 40 or any(char not in "0123456789abcdef" for char in commit.lower()):
        raise ReleaseBundleError("Git checkout did not provide a full commit SHA")
    return commit


def build_bundle(root: Path, output: Path, sbom: Path | None = None) -> tuple[Path, Path]:
    root = root.resolve(strict=True)
    commit = _ensure_clean_checkout(root)
    paths = tracked_paths(root)
    validate_path_list(paths)

    extra_paths: list[str] = []
    if sbom is not None:
        sbom_path = sbom.resolve(strict=True)
        if not sbom_path.is_relative_to(root):
            raise ReleaseBundleError("SBOM must be generated within the checkout")
        extra_paths.append(sbom_path.relative_to(root).as_posix())
    if extra_paths:
        validate_path_list(extra_paths)
    paths = sorted(set(paths + extra_paths))

    entries: list[tuple[str, bytes, int]] = []
    file_hashes: dict[str, str] = {}
    for relative in paths:
        source = root / relative
        try:
            resolved = source.resolve(strict=True)
            metadata = source.lstat()
        except OSError as exc:
            raise ReleaseBundleError(f"Release input is missing: {relative}") from exc
        cursor = root
        path_has_symlink = False
        for part in PurePosixPath(relative).parts:
            cursor = cursor / part
            path_has_symlink = path_has_symlink or cursor.is_symlink()
        if path_has_symlink or not resolved.is_relative_to(root) or not source.is_file():
            raise ReleaseBundleError(f"Release input must be a regular file inside checkout: {relative}")
        if metadata.st_size > MAX_BUNDLE_FILE_BYTES:
            raise ReleaseBundleError(f"Release input exceeds the per-file size limit: {relative}")
        data = source.read_bytes()
        file_hashes[relative] = hashlib.sha256(data).hexdigest()
        entries.append((relative, data, metadata.st_mode & 0o777))

    manifest = {
        "format": 1,
        "source_commit": commit,
        "files": file_hashes,
    }
    manifest_data = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
    entries.append(("RELEASE-MANIFEST.json", manifest_data, 0o644))

    output = output.resolve()
    if not output.is_relative_to(root):
        raise ReleaseBundleError("Release archive output must be inside the checkout")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".jarvis-release-", delete=False) as temp_file:
        temporary_archive = Path(temp_file.name)
    try:
        with temporary_archive.open("wb") as raw_file:
            with gzip.GzipFile(
                filename="",
                fileobj=raw_file,
                mode="wb",
                mtime=int(os.environ.get("SOURCE_DATE_EPOCH", "0")),
            ) as compressed:
                with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                    for relative, data, mode in entries:
                        info = tarfile.TarInfo(f"jarvis/{relative}")
                        info.size = len(data)
                        info.mode = mode
                        info.mtime = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
                        archive.addfile(info, fileobj=io.BytesIO(data))
        temporary_archive.replace(output)
    except (OSError, tarfile.TarError, ValueError) as exc:
        temporary_archive.unlink(missing_ok=True)
        raise ReleaseBundleError("Unable to create the source release archive") from exc

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    checksum_path = output.with_suffix(output.suffix + ".sha256")
    checksum_path.write_text(f"{digest}  {output.name}\n", encoding="ascii")
    return output, checksum_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "jarvis-source.tar.gz")
    parser.add_argument("--sbom", type=Path, help="include a freshly generated CycloneDX SBOM")
    args = parser.parse_args()
    try:
        archive, checksum = build_bundle(ROOT, args.output, args.sbom)
    except ReleaseBundleError as exc:
        parser.error(str(exc))
    print(f"Created {archive.relative_to(ROOT)}")
    print(f"Created {checksum.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
