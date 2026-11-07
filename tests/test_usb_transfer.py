"""Synthetic fixtures test USB packaging, never research quality or the real disk."""

import importlib
import json
import os
from pathlib import Path

import pytest


@pytest.fixture
def exporter(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "tools"))
    module = importlib.import_module("export_usb_handoff")
    instance = module.Exporter(tmp_path, "fixture-uuid", "DehazeLab_fixture")
    instance.destination.mkdir()
    (instance.destination / "manifests").mkdir()
    monkeypatch.setattr(instance, "guard", lambda *a: None)
    monkeypatch.setattr(instance, "progress", lambda *a: None)
    monkeypatch.setattr(instance, "tick", lambda *a: None)
    return instance


def test_tar_keeps_unix_links_and_member_hashes(exporter, tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    (src / "a.txt").write_text("synthetic fixture")
    os.link(src / "a.txt", src / "b.txt")
    (src / "c.txt").symlink_to("a.txt")
    exporter.archive("fixture.tar.gz", [(src, src, "project")], "project")
    manifest = exporter.destination / "manifests/fixture.tar.gz.members.jsonl"
    rows = [json.loads(x) for x in manifest.read_text().splitlines()]
    assert {r["kind"] for r in rows} == {"directory", "file", "hardlink", "symlink"}
    assert exporter.archives[0]["all_member_bytes_links_modes_verified"]


def test_concurrent_source_change_rejects_success(exporter, tmp_path, monkeypatch):
    src = tmp_path / "source"
    src.mkdir()
    (src / "a.txt").write_text("before")
    original = exporter.inventory
    calls = 0

    def inventory(*args):
        nonlocal calls
        calls += 1
        if calls == 2:
            (src / "a.txt").write_text("modified during transfer")
        return original(*args)

    monkeypatch.setattr(exporter, "inventory", inventory)
    with pytest.raises(RuntimeError, match="Source files changed"):
        exporter.archive("fixture.tar.gz", [(src, src, "project")], "project")
    assert not (exporter.destination / "fixture.tar.gz").exists()
    assert not exporter.archives


def test_verifier_rejects_parent_escape(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "tools"))
    verifier = importlib.import_module("verify_transfer_package")
    with pytest.raises(ValueError, match="escapes"):
        verifier.owned(tmp_path, "../outside")
