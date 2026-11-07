"""Resumable archive download with stable identity and receipt, no credentials."""

import hashlib
import json
import os
import subprocess
import tarfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

from .storage import CACHE_ROOT, NAS_ROOT, check_local_space, verify_nas


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_archive(
    url: str,
    destination: Path,
    expected_sha256: str | None = None,
    max_bytes: int = 20 * 1024**3,
    split_component: bool = False,
    expected_bytes: int | None = None,
    source_url: str | None = None,
) -> dict:
    """Archive-only transfer; preserve resumable .part and validate CRC/content."""
    source_url = source_url or url
    verify_nas(destination)
    if not destination.is_relative_to(NAS_ROOT):
        raise ValueError("Raw archives must be under the project NAS root")
    destination.parent.mkdir(parents=True, exist_ok=True)
    receipt_path = destination.with_suffix(destination.suffix + ".receipt.json")
    if destination.exists():
        digest = sha256_file(destination)
        if expected_sha256 and digest != expected_sha256:
            raise ValueError("Existing archive checksum mismatch")
        if not receipt_path.exists():
            raise ValueError("Existing file has no receipt; import explicitly before reuse")
        receipt = json.loads(receipt_path.read_text())
        if receipt.get("sha256") != digest or receipt.get("source_url") != source_url:
            raise ValueError("Existing archive receipt differs from file/source")
        return receipt
    part = destination.with_suffix(destination.suffix + ".part")
    meta = part.with_suffix(part.suffix + ".json")
    offset = part.stat().st_size if part.exists() else 0
    headers = {
        "User-Agent": "DehazeLab research data downloader/1.0",
        "Accept-Encoding": "identity",
    }
    old = json.loads(meta.read_text()) if offset and meta.exists() else {}
    if offset and (old.get("source_url") != source_url or not old.get("validator")):
        raise ValueError(
            "Partial archive lacks stable source identity; preserve it for manual review"
        )
    if offset:
        headers.update({"Range": f"bytes={offset}-", "If-Range": old["validator"]})
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        kind = response.headers.get("Content-Type", "").lower()
        if any(x in kind for x in ("text/html", "text/plain", "application/json")):
            raise ValueError(f"Endpoint returned {kind}, not a dataset archive")
        if offset and (
            response.status != 206
            or not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-")
        ):
            raise ValueError("Server refused safe resume; existing partial archive preserved")
        validator = response.headers.get("ETag") or response.headers.get("Last-Modified")
        length = int(response.headers.get("Content-Length", 0))
        if length + offset > max_bytes:
            raise ValueError("Archive exceeds configured download bound")
        meta.write_text(
            json.dumps(
                {"source_url": source_url, "validator": validator, "final_url": response.url},
                indent=2,
            )
        )
        count = offset
        with part.open("ab" if offset else "wb") as handle:
            while block := response.read(8 * 1024 * 1024):
                verify_nas(destination)
                count += len(block)
                if count > max_bytes:
                    raise ValueError("Archive exceeds configured download bound")
                handle.write(block)
            handle.flush()
            os.fsync(handle.fileno())
        if length and count - offset != length:
            raise ValueError("Incomplete HTTP transfer; partial archive preserved")
        final_url = response.url
    verify_nas(part)
    digest = sha256_file(part)
    if expected_sha256 and digest != expected_sha256:
        raise ValueError("Downloaded archive checksum mismatch; partial archive preserved")
    if expected_bytes is not None and count != expected_bytes:
        raise ValueError("Downloaded length differs from publisher/mirror metadata")
    archive_type = (
        "split_zip_component_pending_assembly" if split_component else validate_archive(part)
    )
    part.rename(destination)
    receipt = {
        "schema_version": 1,
        "source_url": source_url,
        "final_url": final_url,
        "downloaded_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": count,
        "sha256": digest,
        "provided_checksum_verified": bool(expected_sha256),
        "archive_type": archive_type,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    meta.unlink(missing_ok=True)
    return receipt


class _DriveDownloadForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}
        self.action = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == "download-form":
            self.action = attrs.get("action")
        if tag == "input" and attrs.get("type") == "hidden":
            self.fields[attrs.get("name")] = attrs.get("value")


def public_google_drive_url(file_id: str) -> tuple[str, str]:
    """Follow a public file's ordinary large-file download confirmation form.

    This accepts only Google's known non-authentication scan-size notice. Login,
    CAPTCHA, permission errors and other HTML never become download successes.
    """
    source = f"https://drive.google.com/uc?export=download&id={file_id}"
    with urllib.request.urlopen(source, timeout=30) as response:
        if "text/html" not in response.headers.get("Content-Type", ""):
            return source, source
        body = response.read(256 * 1024).decode("utf-8")
    if "can't scan this file for viruses" not in body:
        raise ValueError("Google Drive file is unavailable or requires user interaction")
    parser = _DriveDownloadForm()
    parser.feed(body)
    if (
        parser.action != "https://drive.usercontent.google.com/download"
        or parser.fields.get("id") != file_id
    ):
        raise ValueError("Unexpected Google Drive download form")
    if (
        set(parser.fields) != {"id", "export", "confirm", "uuid"}
        or parser.fields.get("confirm") != "t"
    ):
        raise ValueError("Unsupported Drive form; manual review required")
    return parser.action + "?" + urlencode(parser.fields), source


def validate_archive(path: Path) -> str:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"Archive CRC failed for {bad}")
        return "zip"
    if tarfile.is_tarfile(path):
        return "tar"
    raise ValueError("Payload is not a supported ZIP/TAR archive")


def extract_archive(path: Path, destination: Path) -> dict:
    """Safe extraction into SSD cache, never overwrite original images."""
    if path.is_relative_to(NAS_ROOT):
        verify_nas(path)
    destination = destination.resolve()
    if not destination.is_relative_to(CACHE_ROOT):
        raise ValueError("Extraction must be inside bounded SSD cache")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Extraction target must be empty; original content retained")
    # ZipFile.extractall validates every member's CRC as it copies. Repeating
    # testzip beforehand reads a complete multi-GiB archive twice unnecessarily.
    if zipfile.is_zipfile(path):
        kind = "zip"
    elif tarfile.is_tarfile(path):
        kind = "tar"
    else:
        raise ValueError("Payload is not a supported ZIP/TAR archive")
    if kind == "zip":
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            member_count = len(members)
            total = sum(m.file_size for m in members)
            check_local_space(total)
            for member in members:
                if not (destination / member.filename).resolve().is_relative_to(destination):
                    raise ValueError(f"Unsafe archive path: {member.filename}")
                if (member.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("Archive contains a symbolic link")
            destination.mkdir(parents=True, exist_ok=True)
            if path.is_relative_to(NAS_ROOT):
                verify_nas(path)
            archive.extractall(destination)
    else:
        with tarfile.open(path) as tar_archive:
            tar_members = tar_archive.getmembers()
            member_count = len(tar_members)
            total = sum(m.size for m in tar_members)
            check_local_space(total)
            for tar_member in tar_members:
                if not (destination / tar_member.name).resolve().is_relative_to(destination):
                    raise ValueError(f"Unsafe archive path: {tar_member.name}")
                if not (tar_member.isfile() or tar_member.isdir()):
                    raise ValueError("Archive contains links or special files")
            destination.mkdir(parents=True, exist_ok=True)
            if path.is_relative_to(NAS_ROOT):
                verify_nas(path)
            tar_archive.extractall(destination)
    record = {
        "archive_path": str(path),
        "archive_sha256": sha256_file(path),
        "destination": str(destination),
        "members": member_count,
        "uncompressed_bytes": total,
    }
    (destination / "extraction_receipt.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def assemble_split_zip(tail: Path, output: Path) -> dict:
    """Use installed Info-ZIP's split conversion, then verify every payload CRC.

    Parts must use the standard same-basename .z01/.z02/... layout. Originals and
    receipts remain preserved; the combined archive has its own identity record.
    """
    verify_nas(tail)
    verify_nas(output)
    if output.exists():
        raise ValueError("Combined output already exists; do not overwrite research archives")
    parts = sorted(tail.parent.glob(tail.stem + ".z[0-9][0-9]")) + [tail]
    if len(parts) < 2:
        raise ValueError("Split ZIP requires original numbered components")
    hashes: list[dict] = []
    for part in parts:
        verify_nas(part)
        component_receipt = part.with_suffix(part.suffix + ".receipt.json")
        if not component_receipt.exists():
            raise ValueError(f"Missing transfer receipt for {part}")
        metadata = json.loads(component_receipt.read_text())
        digest = sha256_file(part)
        if digest != metadata.get("sha256"):
            raise ValueError(f"Split component differs from verified receipt: {part}")
        hashes.append({"path": str(part), "bytes": part.stat().st_size, "sha256": digest})
    temporary = output.with_name(output.stem + ".assembling.zip")
    if temporary.exists():
        raise ValueError("Incomplete assembly preserved; review before retry")
    verify_nas(tail)
    subprocess.run(
        ["zip", "-q", "-s", "0", str(tail), "--out", str(temporary)],
        check=True,
        capture_output=True,
        text=True,
    )
    verify_nas(temporary)
    validate_archive(temporary)
    digest = sha256_file(temporary)
    for original in hashes:
        part = Path(original["path"])
        if part.stat().st_size != original["bytes"]:
            raise RuntimeError("Original split component changed during assembly")
    temporary.rename(output)
    receipt = {
        "schema_version": 1,
        "operation": "verified_split_zip_assembly",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "components": hashes,
        "command": ["zip", "-q", "-s", "0", str(tail), "--out", str(temporary)],
        "bytes": output.stat().st_size,
        "sha256": digest,
        "archive_type": "zip",
        "crc_all_members_passed": True,
    }
    output.with_suffix(output.suffix + ".receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n"
    )
    return receipt
