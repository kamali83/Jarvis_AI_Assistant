#!/usr/bin/env python3
"""Provision pinned, local MediaPipe hand-tracking assets for the optional HOLO view."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / ".holo-models"
TARGET_DIR = ROOT / "viewer" / "vendor" / "mediapipe"
PACKAGE_URL = "https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-1.2.3.tgz"
PACKAGE_SHA512 = "sxJyfhbN+EamexhaaCmUlw7v8vWWMum7VDsORe6d4c8Dk/xlI4qiIgoSw9cE9hpvYhVRRVLIA8y605FbqWkNeQ=="
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
MODEL_SIZE = 7_819_105
MEDIAPIPE_LICENSE_URL = (
    "https://raw.githubusercontent.com/google-ai-edge/mediapipe/"
    "2f787dbfe2cb65152d3be409aaff8484a4e8f21b/LICENSE"
)
MEDIAPIPE_LICENSE_GIT_BLOB_SHA1 = "0e03e3911e0ac02c72ed527b34efe250f0fb9bef"
MAX_PACKAGE_BYTES = 12 * 1024 * 1024
MAX_LICENSE_BYTES = 64 * 1024
PACKAGE_FILES = {
    "package/vision_bundle.mjs": "vision_bundle.mjs",
    "package/wasm/vision_wasm_internal.js": "wasm/vision_wasm_internal.js",
    "package/wasm/vision_wasm_internal.wasm": "wasm/vision_wasm_internal.wasm",
    "package/wasm/vision_wasm_module_internal.js": "wasm/vision_wasm_module_internal.js",
    "package/wasm/vision_wasm_module_internal.wasm": "wasm/vision_wasm_module_internal.wasm",
}


class HoloAssetError(RuntimeError):
    """A pinned HOLO asset failed validation or could not be provisioned."""


def _read_url(url: str, max_bytes: int) -> bytes:
    request = Request(url, headers={"Accept": "application/octet-stream"})
    with urlopen(request, timeout=45) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HoloAssetError("HOLO asset exceeded its configured size limit")
    return data


def _read_or_download(path: Path, url: str, max_bytes: int) -> bytes:
    if path.is_symlink():
        raise HoloAssetError(f"Refusing symlinked HOLO asset: {path.name}")
    if path.is_file():
        data = path.read_bytes()
    else:
        data = _read_url(url, max_bytes)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if len(data) > max_bytes:
        raise HoloAssetError(f"HOLO asset exceeded its configured size limit: {path.name}")
    return data


def _write_verified(path: Path, data: bytes) -> None:
    if path.is_symlink():
        raise HoloAssetError(f"Refusing to overwrite symlinked HOLO asset: {path.name}")
    if path.exists():
        if not path.is_file() or path.read_bytes() != data:
            raise HoloAssetError(f"Existing HOLO asset differs from the pinned source: {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".holo-", delete=False) as temp_file:
        temporary_path = Path(temp_file.name)
        temp_file.write(data)
        temp_file.flush()
        os.fsync(temp_file.fileno())
    temporary_path.replace(path)


def _extract_pinned_package(archive_data: bytes) -> dict[str, str]:
    digest = base64.b64encode(hashlib.sha512(archive_data).digest()).decode("ascii")
    if digest != PACKAGE_SHA512:
        raise HoloAssetError("MediaPipe npm archive SHA-512 did not match the pinned integrity")

    extracted_hashes: dict[str, str] = {}
    try:
        archive = tarfile.open(fileobj=io.BytesIO(archive_data), mode="r:gz")
    except tarfile.TarError as exc:
        raise HoloAssetError("MediaPipe npm archive is invalid") from exc
    with archive:
        for member_name, relative_path in PACKAGE_FILES.items():
            try:
                member = archive.getmember(member_name)
            except KeyError as exc:
                raise HoloAssetError(f"Pinned MediaPipe archive is missing {relative_path}") from exc
            if not member.isfile() or member.size <= 0 or member.size > 20 * 1024 * 1024:
                raise HoloAssetError(f"Pinned MediaPipe file is not a bounded regular file: {relative_path}")
            source = archive.extractfile(member)
            if source is None:
                raise HoloAssetError(f"Pinned MediaPipe file could not be read: {relative_path}")
            with source:
                data = source.read(member.size + 1)
            if len(data) != member.size:
                raise HoloAssetError(f"Pinned MediaPipe file has an invalid length: {relative_path}")
            destination = TARGET_DIR / relative_path
            _write_verified(destination, data)
            extracted_hashes[relative_path] = hashlib.sha256(data).hexdigest()
    return extracted_hashes


def install_assets() -> None:
    target = TARGET_DIR.resolve()
    if not target.is_relative_to((ROOT / "viewer").resolve()):
        raise HoloAssetError("HOLO asset directory escapes viewer/")

    archive = _read_or_download(
        CACHE_DIR / "tasks-vision-1.2.3.tgz", PACKAGE_URL, MAX_PACKAGE_BYTES
    )
    model = _read_or_download(
        CACHE_DIR / "hand_landmarker.task", MODEL_URL, MODEL_SIZE
    )
    if len(model) != MODEL_SIZE or hashlib.sha256(model).hexdigest() != MODEL_SHA256:
        raise HoloAssetError("Google hand_landmarker.task failed its pinned size/SHA-256 check")
    license_data = _read_or_download(
        CACHE_DIR / "mediapipe-LICENSE", MEDIAPIPE_LICENSE_URL, MAX_LICENSE_BYTES
    )
    git_blob = hashlib.sha1(
        b"blob " + str(len(license_data)).encode() + b"\0" + license_data,
        usedforsecurity=False,
    ).hexdigest()
    if git_blob != MEDIAPIPE_LICENSE_GIT_BLOB_SHA1:
        raise HoloAssetError("MediaPipe Apache license file did not match its pinned Git blob")

    package_hashes = _extract_pinned_package(archive)
    _write_verified(TARGET_DIR / "hand_landmarker.task", model)
    _write_verified(TARGET_DIR / "LICENSE", license_data)
    notices = (
        "MediaPipe Tasks Vision 1.2.3 is distributed under Apache-2.0.\n"
        "Source: https://github.com/google-ai-edge/mediapipe\n"
        "Hand Landmarker model bundle (float16, version 1) is Apache-2.0 per its model card.\n"
        f"Model: {MODEL_URL}\n"
        f"Model SHA-256: {MODEL_SHA256}\n"
    ).encode("utf-8")
    _write_verified(TARGET_DIR / "THIRD_PARTY_NOTICES.txt", notices)
    manifest = {
        "package": "@mediapipe/tasks-vision",
        "version": "1.2.3",
        "license": "Apache-2.0",
        "npm_archive_sha512": "sha512-" + PACKAGE_SHA512,
        "files": package_hashes,
        "model": {
            "name": "hand_landmarker.task",
            "version": "float16/1",
            "license": "Apache-2.0",
            "sha256": MODEL_SHA256,
        },
    }
    _write_verified(
        TARGET_DIR / "assets.json",
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    print(f"Verified local MediaPipe assets in {TARGET_DIR.relative_to(ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--install",
        action="store_true",
        help="download missing pinned assets and install verified files under viewer/vendor/mediapipe",
    )
    args = parser.parse_args()
    if not args.install:
        print("Dry run only. Pass --install to provision pinned local HOLO assets.")
        print(f"MediaPipe: @mediapipe/tasks-vision 1.2.3 ({PACKAGE_URL})")
        print(f"Model: hand_landmarker.task ({MODEL_SIZE} bytes, SHA-256 {MODEL_SHA256})")
        return
    install_assets()


if __name__ == "__main__":
    main()
