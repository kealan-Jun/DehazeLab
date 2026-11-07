"""Read-only portable verification of a DehazeLab USB package (stdlib only)."""

import argparse
import hashlib
import json
import tarfile
from pathlib import Path


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def owned(root, relative):
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Manifest path escapes package")
    result = root / path
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError("Manifest symlink escapes package")
    return result


def verify_archive(archive, manifest):
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    expected = {row["archive_name"]: row for row in rows}
    observed = set()
    verified_bytes = {}
    with tarfile.open(archive, "r:*") as tar:
        for member in tar:
            if member.name in observed or member.name not in expected:
                raise ValueError(f"Unexpected/duplicate archive member: {member.name}")
            observed.add(member.name)
            row = expected[member.name]
            kind = row["kind"]
            if kind == "hardlink":
                if not member.islnk() or member.linkname != row["target"]:
                    raise ValueError("Archive hardlink changed")
                # A tar hardlink stores no data. Its earlier target has already
                # been fully hashed; seeking backwards in gzip per link is quadratic.
                if verified_bytes.get(member.linkname) != (row["sha256"], row["bytes"]):
                    raise ValueError("Hardlink target bytes were not verified")
                verified_bytes[member.name] = verified_bytes[member.linkname]
            elif kind == "file":
                if not member.isfile():
                    raise ValueError("Archive file type changed")
                h = hashlib.sha256()
                size = 0
                with tar.extractfile(member) as f:
                    for chunk in iter(lambda: f.read(8 * 1024**2), b""):
                        h.update(chunk)
                        size += len(chunk)
                if h.hexdigest() != row["sha256"] or size != row["bytes"]:
                    raise ValueError(f"Archive bytes mismatch: {member.name}")
                verified_bytes[member.name] = (h.hexdigest(), size)
            elif kind == "symlink":
                if not member.issym() or member.linkname != row["target"]:
                    raise ValueError("Archive symlink changed")
            elif kind == "directory":
                if not member.isdir():
                    raise ValueError("Archive directory changed")
            else:
                raise ValueError("Unsupported manifest type")
            if member.mode != row["mode"]:
                raise ValueError("Unix metadata changed inside tar")
    if observed != set(expected):
        raise ValueError("Archive member coverage mismatch")
    return len(rows)


def verify(root, deep=False):
    root = root.resolve(strict=True)
    manifest = json.loads((root / "TRANSFER_MANIFEST.json").read_text(encoding="utf-8"))
    count = 0
    total = 0
    for row in manifest["files"]:
        p = owned(root, row["path"])
        if not p.is_file() or p.stat().st_size != row["bytes"] or sha(p) != row["sha256"]:
            raise ValueError(f"Package mismatch: {row['path']}")
        count += 1
        total += row["bytes"]
    members = {}
    if deep:
        for component in manifest["archives"]:
            members[component["path"]] = verify_archive(
                owned(root, component["path"]), owned(root, component["member_manifest"])
            )
    return {
        "status": "passed",
        "files_hash_verified": count,
        "bytes_hash_verified": total,
        "deep": deep,
        "archive_members_verified": members,
        "target_app_execution_verified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--deep", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.root, args.deep), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
