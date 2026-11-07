"""Synthetic fixtures verify backup safety; they are not research artifacts."""

import os
import sqlite3
import tarfile
from pathlib import Path

import pytest

from dehaze.common import artifacts


def sandbox(tmp_path, monkeypatch):
    project, runtime, nas = tmp_path / "project", tmp_path / "runtime", tmp_path / "nas"
    for path in (project / "src", project / "reports", runtime / "cache", nas):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(artifacts, "LOCAL_ROOT", runtime)
    monkeypatch.setattr(artifacts, "CACHE_ROOT", runtime / "cache")
    monkeypatch.setattr(artifacts, "NAS_ROOT", nas)
    monkeypatch.setattr(artifacts, "verify_nas", lambda path=None: nas)
    monkeypatch.setattr(artifacts, "guard_cache", lambda additional=0: None)
    return project, runtime, nas


def test_export_preserves_links_and_excludes_live_files(tmp_path, monkeypatch):
    project, _, _ = sandbox(tmp_path, monkeypatch)
    original = project / "src/source.py"
    original.write_text("fixture_source = 1\n")
    os.link(original, project / "src/hard.py")
    (project / "src/link.py").symlink_to("source.py")
    (project / "src/.env").write_text("fixture_not_a_real_secret")
    (project / "src/live.sqlite3").write_bytes(b"fixture-not-a-database")
    (project / "src/node_modules").mkdir()
    (project / "src/node_modules/file").write_text("excluded")
    receipt = artifacts.export_project(project)
    with tarfile.open(receipt["archive"], "r:gz") as archive:
        names = archive.getnames()
        assert "DehazeLab/src/.env" not in names
        assert "DehazeLab/src/live.sqlite3" not in names
        assert not any("node_modules" in name for name in names)
        assert archive.getmember("DehazeLab/src/link.py").issym()
        assert archive.getmember("DehazeLab/src/link.py").linkname == "source.py"
        assert any(
            archive.getmember(name).islnk()
            for name in ("DehazeLab/src/source.py", "DehazeLab/src/hard.py")
        )
        assert archive.extractfile("DehazeLab/src/source.py").read() == b"fixture_source = 1\n"
    assert original.read_text() == "fixture_source = 1\n"
    assert receipt["source_deletions"] is False
    assert receipt["all_archive_contents_verified"] is True


def test_source_mutation_rejects_export_without_success_receipt(tmp_path, monkeypatch):
    project, _, nas = sandbox(tmp_path, monkeypatch)
    source = project / "src/source.py"
    source.write_text("original")
    original_copy = artifacts.shutil.copyfile
    changed = False

    def mutate_after_copy(src, dst):
        nonlocal changed
        result = original_copy(src, dst)
        if Path(src) == source and not changed:
            source.write_text("changed concurrently")
            changed = True
        return result

    monkeypatch.setattr(artifacts.shutil, "copyfile", mutate_after_copy)
    with pytest.raises(RuntimeError, match="Source inventory/content/metadata changed"):
        artifacts.export_project(project)
    assert not list(nas.rglob("*.receipt.json"))
    assert source.read_text() == "changed concurrently"


def test_sqlite_backup_captures_committed_wal_state(tmp_path, monkeypatch):
    _, runtime, _ = sandbox(tmp_path, monkeypatch)
    source, destination = runtime / "jobs.sqlite3", runtime / "cache/jobs.snapshot.sqlite3"
    writer = sqlite3.connect(source)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE fixture (value TEXT)")
    writer.execute("INSERT INTO fixture VALUES ('committed')")
    writer.commit()
    writer.execute("INSERT INTO fixture VALUES ('uncommitted')")
    receipt = artifacts.sqlite_snapshot(source, destination, max_bytes=1024**2)
    with sqlite3.connect(destination) as connection:
        assert connection.execute("SELECT value FROM fixture").fetchall() == [("committed",)]
        assert connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    writer.rollback()
    writer.close()
    assert receipt["method"].startswith("sqlite3.Connection.backup")
    assert source.exists()


def test_approved_artifact_cannot_bypass_live_runtime_gates(tmp_path, monkeypatch):
    project, runtime, nas = sandbox(tmp_path, monkeypatch)
    run = runtime / "runs/active-run"
    run.mkdir(parents=True)
    (run / "status.json").write_text('{"status":"running"}')
    with pytest.raises(ValueError, match="dedicated completed-run/SQLite API"):
        artifacts.export_project(project, artifacts=[run])
    output = nas / "outputs/completed"
    output.mkdir(parents=True)
    (output / "jobs.sqlite3").write_bytes(b"fixture-not-a-database")
    with pytest.raises(ValueError, match="Raw SQLite"):
        artifacts.export_project(project, artifacts=[output])
    assert not list(nas.rglob("*.receipt.json"))
