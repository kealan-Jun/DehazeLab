"""Export the final local project and actually restore it into owned SSD scratch."""

import hashlib
import json
import os
import sqlite3
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from archive_final_results import verify_export_nas

from dehaze.common import artifacts
from dehaze.common.storage import LOCAL_ROOT, guard_cache


def file_sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest()


def restore_and_verify(receipt):
    archive = Path(receipt["archive"])
    verify_export_nas(archive)
    checksum = file_sha(archive)
    if checksum != receipt["archive_sha256"]:
        raise RuntimeError("Archive receipt SHA mismatch")
    with tarfile.open(archive, "r:gz") as tar:
        manifest = json.load(tar.extractfile("export_manifest.json"))
        rows = manifest["source_files"]
        guard_cache(sum(row["bytes"] for row in rows) + 16 * 1024**2)
        with tempfile.TemporaryDirectory(
            prefix="final-delivery-restore-", dir=LOCAL_ROOT / "cache"
        ) as temporary:
            root = Path(temporary)
            # Python's data filter rejects absolute/traversal and escaping links.
            tar.extractall(root, filter="data")
            for row in rows:
                path = root / row["archive_name"]
                if row["kind"] == "symlink":
                    if not path.is_symlink() or os.readlink(path) != row["link_target"]:
                        raise RuntimeError("Restored symlink mismatch")
                elif row["kind"] == "directory":
                    if not path.is_dir():
                        raise RuntimeError("Restored directory missing")
                elif (
                    not path.is_file()
                    or path.stat().st_size != row["bytes"]
                    or file_sha(path) != row["sha256"]
                ):
                    raise RuntimeError(f"Restored file mismatch: {row['archive_name']}")
            sqlite_checks = []
            for database in sorted((root / "extras/sqlite_snapshots").glob("*.sqlite3")):
                with closing(sqlite3.connect(database)) as connection:
                    check = connection.execute("PRAGMA quick_check").fetchone()[0]
                    if check != "ok":
                        raise RuntimeError("Restored SQLite failed quick_check")
                    item = {"name": database.name, "quick_check": check}
                    if database.name.startswith("formal_experiments"):
                        item["counts"] = connection.execute(
                            "SELECT status, count(*) FROM experiments GROUP BY status"
                        ).fetchall()
                        if item["counts"] != [("succeeded", 21)]:
                            raise RuntimeError("Restored formal queue coverage mismatch")
                    sqlite_checks.append(item)
            if len(sqlite_checks) != 2:
                raise RuntimeError("Both main jobs and formal SQLite snapshots required")
    verify_export_nas(archive)
    if file_sha(archive) != checksum:
        raise RuntimeError("Archive changed during restore")
    return {
        "status": "passed",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "archive": str(archive),
        "archive_sha256": checksum,
        "source_members_verified": len(rows),
        "safe_extract_filter": "data",
        "restored_sqlite_checks": sqlite_checks,
        "archive_before_after_stable": True,
        "only_owned_scratch_removed": True,
    }


def main():
    root = Path.cwd()
    verify_export_nas()
    artifacts.verify_nas = verify_export_nas
    freeze = json.loads((root / "docs/experiments/freeze.json").read_text())
    delivery = json.loads((root / "reports/final_delivery_manifest.json").read_text())
    if not delivery.get("native_artifacts_visual_review_passed"):
        raise RuntimeError("Final visual review required")
    for row in delivery["files"]:
        if file_sha(root / row["path"]) != row["sha256"]:
            raise RuntimeError("Reviewed delivery source changed")
    outputs = [
        root / row["path"] for row in delivery["files"] if row["path"].startswith("deliverables/")
    ]
    receipt = artifacts.export_project(
        root,
        scope="full",
        include_frontend=True,
        include_screenshots=True,
        max_gib=2,
        artifacts=outputs + [LOCAL_ROOT / "source_snapshots/dehazelab-training-budget-20261012-v1"],
        completed_runs=[Path(row["run_dir"]) for row in freeze["independent_runs"]],
        sqlite_sources=[
            LOCAL_ROOT / "storage/jobs.sqlite3",
            LOCAL_ROOT / "formal_experiments.sqlite3",
        ],
    )
    receipt["mount_check_adapter"] = (
        "tools/archive_final_results.py: exact CIFS and optional exact systemd autofs, host sentinel and owned path; frozen source unchanged"
    )
    receipt["web_media_scope"] = (
        "Seven accepted browser output PNGs and reviewed screenshots included. SQLite metadata does not imply all expiring uploads/media archived; isolated phone QA live DB remains local."
    )
    (root / "reports/final_full_export_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    result = restore_and_verify(receipt)
    (root / "reports/final_full_restore_verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "status": "passed",
                "archive": receipt["archive"],
                "bytes": receipt["bytes"],
                "members": receipt["members"],
                "restored": result["source_members_verified"],
            }
        )
    )


if __name__ == "__main__":
    main()
