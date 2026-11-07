"""Create and verify a bounded complete USB migration package; never move originals."""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from archive_final_results import verify_export_nas
from verify_transfer_package import sha, verify_archive

from dehaze.common.storage import LOCAL_ROOT, guard_cache

PROJECT = Path(__file__).resolve().parents[1]
NAS = Path("/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab")
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


class HashingReader:
    def __init__(self, stream, checksum, exporter):
        self.stream, self.checksum, self.exporter = stream, checksum, exporter

    def read(self, amount=-1):
        block = self.stream.read(amount)
        self.checksum.update(block)
        self.exporter.tick(len(block))
        return block


def stamp():
    return datetime.now(timezone.utc).isoformat()


class Exporter:
    def __init__(self, usb, uuid, name, resume=False):
        self.usb, self.uuid = usb.resolve(), uuid
        self.destination = self.usb / name
        self.work = LOCAL_ROOT / "cache" / ("usb-transfer-" + name)
        self.progress_path = self.work / "progress.json"
        self.archives = []
        self.excluded = []
        self.sqlite = []
        self.current = {}
        self.last_progress = 0
        self.last_guard = 0
        self.resume = resume

    def guard(self, path=None):
        info = json.loads(
            subprocess.check_output(
                ["findmnt", "-J", "-T", str(self.usb), "-o", "SOURCE,FSTYPE,TARGET,UUID"], text=True
            )
        )["filesystems"]
        if (
            len(info) != 1
            or info[0].get("uuid") != self.uuid
            or info[0].get("fstype") != "exfat"
            or info[0].get("target") != str(self.usb)
        ):
            raise RuntimeError("USB UUID/mount/type changed; refusing local fallback")
        if path is not None and not path.absolute().is_relative_to(self.destination):
            raise RuntimeError("USB write outside this new package")
        if shutil.disk_usage(self.usb).free < 2 * 1024**3:
            raise RuntimeError("USB reserve exhausted")
        self.last_guard = time.monotonic()

    def progress(self, force=False):
        if force or time.monotonic() - self.last_progress > 2:
            self.progress_path.write_text(
                json.dumps(
                    {"time": stamp(), "package": str(self.destination), **self.current},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            self.last_progress = time.monotonic()

    def tick(self, size):
        self.current["processed_bytes"] = self.current.get("processed_bytes", 0) + size
        if time.monotonic() - self.last_guard > 2:
            self.guard()
        self.progress()

    def excluded_path(self, p, root, component):
        rel = p.relative_to(root)
        parts = rel.parts
        reason = None
        if any(x in SKIP_DIRS for x in parts) or p.suffix == ".pyc":
            reason = "regenerable interpreter/tool cache"
        elif p.name.startswith(".env") and p.name != ".env.example":
            reason = "private environment file"
        elif (
            component == "project"
            and parts
            and parts[0] in {".venv", "runs", "storage", "data-raw"}
        ):
            reason = "external target copied in dedicated runtime/environment/NAS component"
        elif component == "project" and parts[:2] == ("frontend", "node_modules"):
            reason = "included in Linux environment component; rebuild on target platform"
        elif component == "runtime" and parts and parts[0] in {".venv", "uv-cache"}:
            reason = "included in dedicated environment component"
        elif component == "runtime" and p.absolute().is_relative_to(self.work):
            reason = "this export's own bounded scratch"
        elif component == "runtime" and p.name.startswith("usb_handoff_export_"):
            reason = "this export's own changing console log"
        elif component == "runtime" and (p.name.endswith(("-wal", "-shm", ".pid", ".lock"))):
            reason = "process-local marker or SQLite journal; consistent backups included"
        if reason:
            record = {"source": str(p), "reason": reason}
            if p.is_symlink():
                record["preserved_original_link_target"] = os.readlink(p)
            self.excluded.append(record)
        return bool(reason)

    def inventory(self, selections, component):
        rows = []

        def visit(p, root, prefix):
            if self.excluded_path(p, root, component):
                return
            s = p.lstat()
            mode = stat.S_IMODE(s.st_mode)
            kind = (
                "directory"
                if stat.S_ISDIR(s.st_mode)
                else "symlink"
                if stat.S_ISLNK(s.st_mode)
                else "file"
                if stat.S_ISREG(s.st_mode)
                else "special"
            )
            if kind == "special":
                self.excluded.append({"source": str(p), "reason": "live special file"})
                return
            row = {
                "source": str(p),
                "archive_name": str(Path(prefix) / p.relative_to(root)),
                "kind": kind,
                "mode": mode,
                "bytes": s.st_size if kind == "file" else 0,
                "source_identity": [
                    s.st_dev,
                    s.st_ino,
                    s.st_size,
                    s.st_mtime_ns,
                    s.st_ctime_ns,
                    s.st_mode,
                ],
            }
            if kind == "symlink":
                row["target"] = os.readlink(p)
            rows.append(row)
            if kind == "directory":
                for child in sorted(p.iterdir()):
                    visit(child, root, prefix)

        for selection, base, prefix in selections:
            visit(selection, base, prefix)
        return rows

    def snapshot_db(self, source):
        rel = source.relative_to(LOCAL_ROOT)
        target = self.work / "sqlite_snapshots" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with (
            closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(target)) as dst,
        ):
            src.backup(dst)
            check = dst.execute("PRAGMA quick_check").fetchone()[0]
            if check != "ok":
                raise RuntimeError("SQLite snapshot quick_check failed")
        self.sqlite.append(
            {
                "original": str(source),
                "archive_relative": "runtime/" + str(rel),
                "sha256": sha(target),
                "quick_check": check,
                "method": "sqlite3.Connection.backup, read-only source",
            }
        )
        return target

    def archive(self, filename, selections, component):
        self.guard()
        rows = self.inventory(selections, component)
        expected_sources = {
            r["source"]: r["source_identity"]
            for r in rows
            if r["kind"] == "file" and not r["source"].endswith((".sqlite3", ".db", ".sqlite"))
        }
        total = sum(r["bytes"] for r in rows)
        self.current = {
            "phase": "archive",
            "component": filename,
            "total_bytes": total,
            "processed_bytes": 0,
        }
        self.progress(True)
        part = self.destination / (filename + ".partial")
        manifest_path = self.destination / "manifests" / (filename + ".members.jsonl")
        destination = self.destination / filename
        candidate = destination if destination.exists() else part
        if self.resume and candidate.exists() and manifest_path.exists():
            saved = [json.loads(line) for line in manifest_path.read_text().splitlines()]
            old_sources = {
                r["source"]: r["source_identity"]
                for r in saved
                if r["kind"] in {"file", "hardlink"}
                and not r["source"].endswith((".sqlite3", ".db", ".sqlite"))
                and not Path(r["source"]).name.startswith("usb_handoff_export_")
            }
            if old_sources == expected_sources:
                self.current = {
                    "phase": "resume_readback_verification",
                    "component": filename,
                    "members": len(saved),
                }
                self.progress(True)
                checked = verify_archive(candidate, manifest_path)
                self.guard()
                checksum = sha(candidate)
                if candidate == part:
                    part.rename(destination)
                for row in saved:
                    if row.get("consistent_sqlite_snapshot"):
                        rel = Path(row["source"]).relative_to(LOCAL_ROOT)
                        copy = self.work / "sqlite_snapshots" / rel
                        if sha(copy) != row["sha256"]:
                            raise RuntimeError("Prior SQLite snapshot changed")
                        with closing(sqlite3.connect(f"file:{copy}?mode=ro", uri=True)) as db:
                            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                                raise RuntimeError("Prior SQLite quick_check failed")
                        self.sqlite.append(
                            {
                                "original": row["source"],
                                "archive_relative": row["archive_name"],
                                "sha256": row["sha256"],
                                "quick_check": "ok",
                                "method": "sqlite3.Connection.backup, read-only source; prior consistent snapshot reverified",
                            }
                        )
                self.archives.append(
                    {
                        "path": filename,
                        "sha256": checksum,
                        "bytes": destination.stat().st_size,
                        "member_manifest": str(manifest_path.relative_to(self.destination)),
                        "members": checked,
                        "source_files_stable": True,
                        "all_member_bytes_links_modes_verified": True,
                        "resumed_verified_component": True,
                    }
                )
                return
            # This is an unpublished archive created by this exact owned export.
            # Changed source components are rebuilt; all original sources remain.
            candidate.unlink()
            manifest_path.unlink()
        seen = {}
        written = []
        with part.open("xb") as raw:
            compressor = (
                gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1, filename="")
                if filename.endswith(".gz")
                else raw
            )
            with tarfile.open(
                fileobj=compressor, mode="w|", format=tarfile.PAX_FORMAT, dereference=False
            ) as tar:
                for row in rows:
                    path = Path(row["source"])
                    if row["kind"] == "file" and path.suffix in {".sqlite3", ".db", ".sqlite"}:
                        if not path.is_relative_to(LOCAL_ROOT):
                            raise RuntimeError("Unexpected raw SQLite in project selection")
                        path = self.snapshot_db(path)
                        row["consistent_sqlite_snapshot"] = True
                    info = tar.gettarinfo(str(path), arcname=row["archive_name"])
                    if row["kind"] == "file":
                        identity = (path.stat().st_dev, path.stat().st_ino)
                        if identity in seen:
                            previous = seen[identity]
                            info.type = tarfile.LNKTYPE
                            info.linkname = previous["archive_name"]
                            info.size = 0
                            tar.addfile(info)
                            row.update(
                                kind="hardlink",
                                target=info.linkname,
                                sha256=previous["sha256"],
                                bytes=previous["bytes"],
                            )
                            self.tick(row["bytes"])
                        else:
                            h = hashlib.sha256()
                            with path.open("rb") as stream:
                                tar.addfile(info, HashingReader(stream, h, self))
                            row["sha256"] = h.hexdigest()
                            row["bytes"] = info.size
                            seen[identity] = row
                    else:
                        tar.addfile(info)
                    row["mode"] = stat.S_IMODE(info.mode)
                    written.append(row)
            if compressor is not raw:
                compressor.close()
            raw.flush()
            os.fsync(raw.fileno())
        final_rows = self.inventory(selections, component)
        actual_sources = {
            r["source"]: r["source_identity"]
            for r in final_rows
            if r["kind"] == "file" and not r["source"].endswith((".sqlite3", ".db", ".sqlite"))
        }
        if expected_sources != actual_sources:
            raise RuntimeError(
                f"Source files changed during {filename}; refusing successful export"
            )
        manifest_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in written)
        )
        self.current = {
            "phase": "readback_archive_verification",
            "component": filename,
            "members": len(written),
        }
        self.progress(True)
        self.guard()
        checked = verify_archive(part, manifest_path)
        self.guard()
        checksum = sha(part)
        destination = self.destination / filename
        part.rename(destination)
        self.archives.append(
            {
                "path": filename,
                "sha256": checksum,
                "bytes": destination.stat().st_size,
                "member_manifest": str(manifest_path.relative_to(self.destination)),
                "members": checked,
                "source_files_stable": True,
                "all_member_bytes_links_modes_verified": True,
            }
        )
        self.progress(True)

    def copy_file(self, source, destination, nas=False):
        self.guard(destination)
        if nas:
            verify_export_nas(source)
        before = source.stat()
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_name(destination.name + ".partial")
        h = hashlib.sha256()
        with source.open("rb") as src, part.open("xb") as dst:
            for chunk in iter(lambda: src.read(8 * 1024**2), b""):
                if nas:
                    verify_export_nas(source)
                dst.write(chunk)
                h.update(chunk)
                self.tick(len(chunk))
            dst.flush()
            os.fsync(dst.fileno())
        after = source.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        ):
            raise RuntimeError("Source file changed during USB copy")
        self.guard()
        if sha(part) != h.hexdigest():
            raise RuntimeError("USB copy readback hash mismatch")
        part.rename(destination)

    def run(self):
        self.guard()
        guard_cache(512 * 1024**2)
        if self.resume:
            old = json.loads(self.progress_path.read_text())
            if (
                old.get("package") != str(self.destination)
                or (self.destination / "TRANSFER_MANIFEST.json").exists()
            ):
                raise RuntimeError("Only this unfinished owned package may resume")
        self.work.mkdir(parents=True, exist_ok=self.resume)
        self.destination.mkdir(exist_ok=self.resume)
        (self.destination / "manifests").mkdir(exist_ok=self.resume)
        self.archive("01_project.tar.gz", [(PROJECT, PROJECT, "project")], "project")
        self.archive("02_runtime.tar", [(LOCAL_ROOT, LOCAL_ROOT, "runtime")], "runtime")
        self.archive(
            "03_linux_environment.tar.gz",
            [
                (LOCAL_ROOT / ".venv", LOCAL_ROOT, "runtime"),
                (LOCAL_ROOT / "uv-cache", LOCAL_ROOT, "runtime"),
                (PROJECT / "frontend/node_modules", PROJECT, "project"),
            ],
            "environment",
        )
        verify_export_nas()
        sources = []
        for base, _dirs, files in os.walk(NAS, followlinks=False):
            verify_export_nas(Path(base))
            for name in sorted(files):
                p = Path(base) / name
                if p.is_symlink():
                    raise RuntimeError("NAS symlink needs explicit provenance handling")
                sources.append(p)
        total = sum(p.stat().st_size for p in sources)
        self.current = {
            "phase": "copy_NAS_and_readback",
            "total_bytes": total,
            "processed_bytes": 0,
        }
        self.progress(True)
        for source in sources:
            self.current["file"] = str(source.relative_to(NAS))
            self.copy_file(
                source, self.destination / "nas_backup" / source.relative_to(NAS), nas=True
            )
        self.current = {"phase": "copy_handoff_and_deliverables", "processed_bytes": 0}
        for name in [
            "REPORT_zh-CN.md",
            "TARGET_CODEX_PROMPT.txt",
            "WINDOWS_README.txt",
            "VerifyPackage.ps1",
        ]:
            self.copy_file(PROJECT / "docs/migration" / name, self.destination / name)
        self.copy_file(
            PROJECT / "tools/verify_transfer_package.py", self.destination / "verify_package.py"
        )
        for source in sorted((PROJECT / "deliverables").iterdir()):
            if source.name in {
                "thesis_final.docx",
                "thesis_final.pdf",
                "defense_final.pptx",
                "defense_final.pdf",
                "opening_plan_update.docx",
                "opening_plan_update.pdf",
                "opening_slides_update.pptx",
                "opening_slides_update.pdf",
            }:
                self.copy_file(source, self.destination / "交付文件" / source.name)
        for name in [
            "learning_guide.md",
            "defense_speech.md",
            "defense_qa.md",
            "student_identity.json",
            "user_manual.md",
        ]:
            self.copy_file(PROJECT / "docs" / name, self.destination / "交付文件" / name)
        self.copy_file(
            PROJECT / "reports/source_materials/original_opening_report.docx",
            self.destination / "交付文件/原开题报告_原字节.docx",
        )
        receipt = {
            "status": "passed",
            "verified_at": stamp(),
            "usb_uuid": self.uuid,
            "usb_mount": str(self.usb),
            "package": str(self.destination),
            "archives": self.archives,
            "sqlite_snapshots": self.sqlite,
            "NAS_project_files_copied_readback_verified": len(sources),
            "source_originals_deleted": False,
            "source_environments_relocated": False,
            "existing_USB_files_modified": False,
            "target_Windows_execution_verified": False,
            "remaining_work": [
                "real_haze_no_reference_validation",
                "school_advisor_review_and_submission",
            ],
            "transport_only": True,
        }
        (self.destination / "VERIFICATION_RECEIPT.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
        )
        (self.destination / "manifests/EXCLUSIONS.json").write_text(
            json.dumps(self.excluded, ensure_ascii=False, indent=2) + "\n"
        )
        self.current = {"phase": "final_package_manifest", "processed_bytes": 0}
        self.progress(True)
        files = []
        for p in sorted(self.destination.rglob("*")):
            if p.is_file():
                self.guard()
                files.append(
                    {
                        "path": str(p.relative_to(self.destination)),
                        "bytes": p.stat().st_size,
                        "sha256": sha(p),
                    }
                )
        manifest = {
            "schema_version": 1,
            "created_at": stamp(),
            "source_project": str(PROJECT),
            "source_runtime": str(LOCAL_ROOT),
            "source_NAS": str(NAS),
            "files": files,
            "archives": self.archives,
            "target": "Windows laptop;3050 or3060 unconfirmed;CPU first;Linux/WSL restoration required",
            "sqlite_snapshots": self.sqlite,
        }
        mp = self.destination / "TRANSFER_MANIFEST.json"
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        sums = [f"{r['sha256']}  {r['path']}" for r in files] + [
            f"{sha(mp)}  TRANSFER_MANIFEST.json"
        ]
        (self.destination / "SHA256SUMS").write_text("\n".join(sums) + "\n")
        self.guard()
        subprocess.run(["sync", "-f", str(self.destination)], check=True)
        self.current = {
            "phase": "completed",
            "files": len(files),
            "package_bytes": sum(r["bytes"] for r in files),
            "manifest_sha256": sha(mp),
        }
        self.progress(True)
        (self.work / "completed_receipt.json").write_text(
            json.dumps({**receipt, **self.current}, ensure_ascii=False, indent=2) + "\n"
        )
        print(
            json.dumps(
                {
                    **self.current,
                    "package": str(self.destination),
                    "local_receipt": str(self.work / "completed_receipt.json"),
                },
                ensure_ascii=False,
            )
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usb", type=Path, default=Path("/media/x1/USB"))
    parser.add_argument("--uuid", default="C282-558A")
    parser.add_argument("--name", required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if Path(args.name).name != args.name or not args.name.startswith("DehazeLab_"):
        parser.error("New owned DehazeLab package directory name required")
    Exporter(args.usb, args.uuid, args.name, args.resume).run()


if __name__ == "__main__":
    main()
