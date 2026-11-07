"""Verified recoverable project exports; originals and live environments stay local."""

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tarfile
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from dehaze.common.storage import LOCAL_ROOT, guard_cache, verify_nas

NAS_ROOT = Path("/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab")
CACHE_ROOT = LOCAL_ROOT / "cache"
IGNORED = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".env",
}
LIVE_TOP = {"runs", "storage", "weights", "data-raw"}


def digest(path: Path) -> str:
    if path.absolute().is_relative_to(NAS_ROOT):
        verify_nas(path)
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024**2), b""):
            h.update(block)
    return h.hexdigest()


def check_nas(path: Path) -> None:
    verify_nas(path)
    if not path.resolve().is_relative_to(NAS_ROOT.resolve()):
        raise ValueError("Archive path is outside DehazeLab NAS ownership")


def source_entry(path: Path, archive_name: str) -> dict:
    if path.absolute().is_relative_to(NAS_ROOT):
        check_nas(path)
    s = path.lstat()
    kind = (
        "symlink"
        if stat.S_ISLNK(s.st_mode)
        else "directory"
        if stat.S_ISDIR(s.st_mode)
        else "file"
        if stat.S_ISREG(s.st_mode)
        else None
    )
    if kind is None:
        raise ValueError(f"Special source file is not exportable: {path}")
    entry = {
        "path": str(path),
        "archive_name": archive_name,
        "kind": kind,
        "bytes": s.st_size if kind == "file" else 0,
        "identity": [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode],
        "mode": stat.S_IMODE(s.st_mode),
        "mtime_ns": s.st_mtime_ns,
    }
    if kind == "file":
        entry["sha256"] = digest(path)
    elif kind == "symlink":
        entry["link_target"] = os.readlink(path)
    return entry


def ignored(relative: Path, screenshots: bool = False) -> bool:
    parts = relative.parts
    if any(p in IGNORED for p in parts) or parts[0] in LIVE_TOP:
        return True
    if len(parts) > 1 and parts[0] == "data" and parts[1] in {"raw", "processed"}:
        return True
    if "screenshots" in parts and not screenshots or "qa" in parts:
        return True
    name = relative.name.lower()
    return (
        (name.startswith(".env") and name != ".env.example")
        or name.endswith(
            (
                ".pt",
                ".pth",
                ".sqlite",
                ".sqlite3",
                ".db",
                ".db-wal",
                ".db-shm",
                ".lock",
                ".tmp",
                ".pyc",
                ".zip",
                ".tar",
                ".tar.gz",
            )
        )
        or name.endswith(("-wal", "-shm"))
        or name == "artifact_export_latest.json"
    )


def inventory(
    source_root: Path,
    selections: list[Path],
    prefix: str,
    apply_exclusions: bool = True,
    screenshots: bool = False,
) -> list[dict]:
    rows = []

    def visit(path: Path):
        rel = path.relative_to(source_root)
        if apply_exclusions and ignored(rel, screenshots):
            return
        row = source_entry(path, str(Path(prefix) / rel))
        rows.append(row)
        if row["kind"] == "directory":
            if path.absolute().is_relative_to(NAS_ROOT):
                check_nas(path)
            for child in sorted(path.iterdir()):
                visit(child)

    for selection in selections:
        path = source_root / selection
        if path.exists() or path.is_symlink():
            visit(path)
    return sorted(rows, key=lambda r: r["archive_name"])


def extra_inventory(path: Path, prefix: str) -> list[dict]:
    """Approved outputs cannot sidestep the live SQLite/environment contract."""
    root = path if path.is_dir() else path.parent
    choices = list(path.iterdir()) if path.is_dir() else [path]
    rows = inventory(root, [p.relative_to(root) for p in choices], prefix, apply_exclusions=False)
    for row in rows:
        source = Path(row["path"])
        if any(part in {".venv", "node_modules", ".git"} for part in source.parts):
            raise ValueError("Environments, package trees and Git internals are excluded")
        if row["kind"] == "file" and (
            source.name.lower().endswith((".sqlite", ".sqlite3", ".db", "-wal", "-shm"))
            or (source.name.startswith(".env") and source.name != ".env.example")
        ):
            raise ValueError("Raw SQLite and environment files cannot be approved artifacts")
    return rows


def sqlite_snapshot(source: Path, destination: Path, max_bytes: int = 2 * 1024**3) -> dict:
    """SQLite's backup API captures a consistent committed state, including WAL."""
    source = source.resolve()
    if not source.is_relative_to(LOCAL_ROOT.resolve()) or not source.is_file():
        raise ValueError("Live SQLite must be an existing file under local project runtime")
    guard_cache(max_bytes)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (
        closing(
            sqlite3.connect(f"file:{quote(str(source), safe='/')}?mode=ro", uri=True, timeout=30)
        ) as src,
        closing(sqlite3.connect(destination)) as dst,
    ):
        page_size = src.execute("PRAGMA page_size").fetchone()[0]

        def progress(status, remaining, total):
            if total * page_size > max_bytes:
                raise ValueError("SQLite snapshot exceeds its configured bounded budget")
            guard_cache(remaining * page_size)

        src.backup(dst, pages=256, progress=progress, sleep=0.05)
        if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("SQLite backup integrity check failed")
    return {
        "source": str(source),
        "snapshot": str(destination),
        "sha256": digest(destination),
        "bytes": destination.stat().st_size,
        "method": "sqlite3.Connection.backup + PRAGMA quick_check",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "live_source_retained": True,
    }


def verify_tar(path: Path, expected: list[dict]) -> None:
    if path.absolute().is_relative_to(NAS_ROOT):
        check_nas(path)
    lookup = {r["archive_name"]: r for r in expected}
    with tarfile.open(path, "r:gz") as archive:
        members = archive.getmembers()
        if len(members) != len(lookup) or {m.name for m in members} != set(lookup):
            raise RuntimeError("Archive member inventory mismatch")
        for member in members:
            row = lookup[member.name]
            if row["kind"] == "symlink":
                if not member.issym() or member.linkname != row["link_target"]:
                    raise RuntimeError("Archive did not preserve a symbolic link")
            elif row["kind"] == "directory":
                if not member.isdir():
                    raise RuntimeError("Archive did not preserve a directory")
            else:
                if not (member.isfile() or member.islnk()):
                    raise RuntimeError("Archive file type mismatch")
                stream = archive.extractfile(member)
                if stream is None:
                    raise RuntimeError("Archive member is unreadable")
                h, count = hashlib.sha256(), 0
                with stream:
                    while block := stream.read(8 * 1024**2):
                        h.update(block)
                        count += len(block)
                if count != row["bytes"] or h.hexdigest() != row["sha256"]:
                    raise RuntimeError(f"Archive content mismatch: {member.name}")
            if not member.islnk() and member.mode != row["mode"]:
                raise RuntimeError("Archive permission metadata mismatch")


def export_project(
    workspace: Path,
    scope: str = "core",
    include_frontend: bool = False,
    include_screenshots: bool = False,
    artifacts: list[Path] | None = None,
    completed_runs: list[Path] | None = None,
    sqlite_sources: list[Path] | None = None,
    allow_smoke: bool = False,
    max_gib: float = 8,
) -> dict:
    """Closed inventory → bounded SSD snapshot → verified tar → verified NAS copy.

    No source deletion or environment relocation. Changing source inventories,
    metadata or bytes fail the export; a successful receipt is written last.
    """
    workspace = workspace.resolve()
    destination_root = NAS_ROOT / "archives"
    check_nas(destination_root)
    selected = [
        Path(p)
        for p in (
            "src",
            "scripts",
            "configs",
            "data",
            "tests",
            "README.md",
            "AGENTS.md",
            "pyproject.toml",
            "uv.lock",
            ".gitignore",
        )
    ]
    selected += [
        Path("docs/data.md"),
        Path("docs/backup_contract.md"),
        Path("docs/thesis/05_data.md"),
    ]
    if scope == "full":
        selected = [p for p in selected if not str(p).startswith("docs/")]
        selected += [Path("docs"), Path("reports"), Path("tools"), Path(".env.example")]
    elif scope == "core":
        selected += [
            p.relative_to(workspace) for p in sorted((workspace / "reports").glob("data*"))
        ]
        selected += [
            Path("reports/environment.md"),
            Path("reports/verification/model_sources.json"),
        ]
    else:
        raise ValueError("Export scope must be core or full")
    if include_frontend:
        selected.append(Path("frontend"))
    source_rows = inventory(workspace, selected, "DehazeLab", screenshots=include_screenshots)
    extras = []
    for path in artifacts or []:
        if path.absolute().is_relative_to(NAS_ROOT):
            check_nas(path)
        path = path.resolve()
        if not path.exists():
            raise ValueError("Approved artifact does not exist")
        if path.is_relative_to(NAS_ROOT):
            check_nas(path)
            if path.is_relative_to(NAS_ROOT / "raw") or path.is_relative_to(destination_root):
                raise ValueError("Raw bulk data and recursive archives are excluded")
        elif not (path.is_relative_to(workspace) or path.is_relative_to(LOCAL_ROOT.resolve())):
            raise ValueError("Approved artifacts must belong to this local/NAS project")
        if any(
            path.is_relative_to((LOCAL_ROOT / directory).resolve())
            for directory in (".venv", "runs", "storage", "weights", "cache")
        ):
            raise ValueError(
                "Live runtime artifacts require the dedicated completed-run/SQLite API"
            )
        extras.append((path, f"extras/approved_artifacts/{path.name}"))
    run_status = []
    for path in completed_runs or []:
        path = path.resolve()
        if not path.is_relative_to((LOCAL_ROOT / "runs").resolve()):
            raise ValueError("Run history must come from local project runs")
        status = json.loads((path / "status.json").read_text())
        if status.get("status") != "succeeded":
            raise ValueError("Live, failed or interrupted runs are not completed exports")
        if status.get("training_kind") != "formal_real" and not (
            allow_smoke and status.get("training_kind") == "smoke_only"
        ):
            raise ValueError("Smoke runs require explicit --allow-smoke and remain labelled")
        if not (path / "best.pt").is_file() or not (path / "last.pt").is_file():
            raise ValueError("Completed run is missing best/last checkpoints")
        category = "formal_runs" if status["training_kind"] == "formal_real" else "smoke_runs"
        extras.append((path, f"extras/{category}/{path.name}"))
        run_status.append(status)
    for path, prefix in extras:
        source_rows += extra_inventory(path, prefix)
    names = [r["archive_name"] for r in source_rows]
    if len(names) != len(set(names)):
        raise ValueError("Archive member name collision")
    frozen_source_rows = source_rows.copy()
    source_bytes = sum(r["bytes"] for r in source_rows)
    if source_bytes > max_gib * 1024**3:
        raise ValueError("Selected export exceeds configured byte budget")
    sqlite_sources = sqlite_sources or []
    guard_cache(2 * source_bytes + len(sqlite_sources) * 4 * 1024**3 + 16 * 1024**2)
    export_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    destination = destination_root / f"dehazelab-{scope}-{export_id}.tar.gz"
    with tempfile.TemporaryDirectory(prefix="artifact-export-", dir=CACHE_ROOT) as temporary:
        temp = Path(temporary)
        snapshot = temp / "snapshot"
        hardlinks: dict[tuple[int, int], Path] = {}
        for row in source_rows:
            target = snapshot / row["archive_name"]
            source = Path(row["path"])
            if source.absolute().is_relative_to(NAS_ROOT):
                check_nas(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            if row["kind"] == "directory":
                target.mkdir(exist_ok=True)
            elif row["kind"] == "symlink":
                target.symlink_to(row["link_target"])
                os.utime(target, ns=(row["mtime_ns"], row["mtime_ns"]), follow_symlinks=False)
            else:
                identity = (row["identity"][0], row["identity"][1])
                if identity in hardlinks:
                    os.link(hardlinks[identity], target)
                else:
                    shutil.copyfile(source, target)
                    hardlinks[identity] = target
                if digest(target) != row["sha256"]:
                    raise RuntimeError("Source changed while snapshotting")
                os.chmod(target, row["mode"])
            if row["kind"] != "symlink":
                os.utime(target, ns=(row["mtime_ns"], row["mtime_ns"]))
        # Copying children updates directory timestamps; restore after all copies.
        for row in reversed(source_rows):
            if row["kind"] == "directory":
                target = snapshot / row["archive_name"]
                os.chmod(target, row["mode"])
                os.utime(target, ns=(row["mtime_ns"], row["mtime_ns"]))
        closed = inventory(workspace, selected, "DehazeLab", screenshots=include_screenshots)
        for path, prefix in extras:
            closed += extra_inventory(path, prefix)
        if source_rows != closed:
            raise RuntimeError("Source inventory/content/metadata changed; export rejected")
        snapshots = []
        for source in sqlite_sources:
            target = snapshot / "extras/sqlite_snapshots" / (source.stem + ".snapshot.sqlite3")
            if target.exists():
                raise ValueError("SQLite snapshot name collision")
            snapshots.append(sqlite_snapshot(source, target))
            source_rows.append(source_entry(target, str(target.relative_to(snapshot))))
        manifest = {
            "schema_version": 1,
            "export_id": export_id,
            "scope": scope,
            "source_workspace": str(workspace),
            "source_inventory_stable": True,
            "included_frontend": include_frontend,
            "included_screenshots": include_screenshots,
            "source_files": source_rows,
            "completed_runs": run_status,
            "sqlite_snapshots": snapshots,
            "exclusions": sorted(IGNORED | LIVE_TOP),
            "source_deletions": False,
            "environment_relocated": False,
        }
        metadata = snapshot / "export_manifest.json"
        metadata.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        all_rows = source_rows + [source_entry(metadata, "export_manifest.json")]
        archive = temp / "archive.tar.gz"
        with tarfile.open(archive, "w:gz", format=tarfile.PAX_FORMAT, dereference=False) as tar:
            for row in all_rows:
                tar.add(
                    snapshot / row["archive_name"], arcname=row["archive_name"], recursive=False
                )
        verify_tar(archive, all_rows)
        checksum = digest(archive)
        check_nas(destination_root)
        destination_root.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(destination.suffix + ".partial")
        with archive.open("rb") as src, partial.open("xb") as dst:
            while block := src.read(8 * 1024**2):
                check_nas(partial)
                dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
        check_nas(partial)
        if digest(partial) != checksum:
            raise RuntimeError("NAS archive copy hash mismatch; no success receipt")
        verify_tar(partial, all_rows)
        # Catch newly added/removed source files as well as modified file bytes.
        final_inventory = inventory(
            workspace, selected, "DehazeLab", screenshots=include_screenshots
        )
        for path, prefix in extras:
            final_inventory += extra_inventory(path, prefix)
        if final_inventory != frozen_source_rows:
            raise RuntimeError("Source changed during transfer; no success receipt")
        check_nas(partial)
        partial.rename(destination)
        receipt = {
            "schema_version": 1,
            "export_id": export_id,
            "scope": scope,
            "archive": str(destination),
            "archive_sha256": checksum,
            "bytes": destination.stat().st_size,
            "members": len(all_rows),
            "verified_utc": datetime.now(timezone.utc).isoformat(),
            "source_inventory_stable": True,
            "all_archive_contents_verified": True,
            "symlinks_and_hardlinks_preserved": True,
            "sqlite_backup_count": len(snapshots),
            "completed_run_count": len(run_status),
            "source_deletions": False,
            "included_frontend": include_frontend,
            "included_screenshots": include_screenshots,
        }
        check_nas(destination)
        destination.with_suffix(destination.suffix + ".receipt.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
        )
    (workspace / "reports/artifact_export_latest.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    return receipt
