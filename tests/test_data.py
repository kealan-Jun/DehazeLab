"""Synthetic fixtures test safeguards only; never research observations."""

import json
import random
import zipfile
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from dehaze.data import PairedDehazeDataset
from dehaze.data.download import extract_archive
from dehaze.data.prepare import explicit_pairs, prepare_manifest


def fixture_pair(root: Path, name: str, seed: int):
    """An explicitly artificial paired pattern for crop alignment checks."""
    pixels = np.random.default_rng(seed).integers(0, 170, (35, 39, 3), dtype=np.uint8)
    for sub in ("hazy", "clear"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels).save(root / "clear" / f"{name}.png")
    Image.fromarray(pixels + 40).save(root / "hazy" / f"{name}.png")


def test_paired_augment_and_complete_validation(tmp_path):
    fixture_pair(tmp_path, "example", 3)
    manifest = tmp_path / "manifest.jsonl"
    row = {
        "sample_id": "fixture:example",
        "source_subset": "synthetic_fixture",
        "source_version": "test_only",
        "clean_id": "example",
        "group_id": "example",
        "hazy_path": str(tmp_path / "hazy/example.png"),
        "clear_path": str(tmp_path / "clear/example.png"),
        "split": "train",
        "width": 39,
        "height": 35,
    }
    manifest.write_text(json.dumps(row) + "\n")
    random.seed(42)
    item = PairedDehazeDataset(manifest, "train", patch_size=64)[0]
    assert item["hazy"].shape == (3, 64, 64)
    assert torch.allclose(
        item["hazy"] - item["clear"], torch.full((3, 64, 64), 40 / 255), atol=1e-7
    )
    row["split"] = "val"
    manifest.write_text(json.dumps(row) + "\n")
    assert PairedDehazeDataset(manifest, "val")[0]["hazy"].shape == (3, 35, 39)


def test_group_isolation_and_test_conflict(tmp_path, monkeypatch):
    monkeypatch.setattr("dehaze.data.prepare.check_local_space", lambda: None)
    its, test = tmp_path / "its", tmp_path / "test"
    for i in range(4):
        fixture_pair(its, str(i), i)
    fixture_pair(test, "test", 0)
    specs = [
        {
            "source_subset": "synthetic_fixture",
            "source_version": "fixture",
            "hazy_dir": str(its / "hazy"),
            "clear_dir": str(its / "clear"),
        },
        {
            "source_subset": "SOTS-Indoor",
            "source_version": "fixture_test_only",
            "hazy_dir": str(test / "hazy"),
            "clear_dir": str(test / "clear"),
        },
    ]
    report = prepare_manifest(
        specs, tmp_path / "lists", tmp_path / "reports", {"status": "synthetic_fixture"}
    )
    assert len(report["excluded_training_samples"]) == 1
    assert not any(report["group_intersections"].values())
    assert (
        not report["verified_real"]
        and not report["formal_allowed"]
        and not report["final_test_allowed"]
    )
    assert report["counts"]["train"]["hazy_samples"] + report["counts"]["val"]["hazy_samples"] == 3


def test_pairing_does_not_zip_sorted_lists(tmp_path):
    fixture_pair(tmp_path, "a", 1)
    (tmp_path / "clear/a.png").rename(tmp_path / "clear/b.png")
    pairs, errors = explicit_pairs(tmp_path / "hazy", tmp_path / "clear")
    assert not pairs
    assert errors[0]["kind"] == "missing_or_ambiguous_pair"


def test_dimension_mismatch_is_not_silently_cropped(tmp_path, monkeypatch):
    monkeypatch.setattr("dehaze.data.prepare.check_local_space", lambda: None)
    fixture_pair(tmp_path, "a", 1)
    Image.new("RGB", (43, 39)).save(tmp_path / "clear/a.png")
    report = prepare_manifest(
        [
            {
                "source_subset": "synthetic_fixture",
                "source_version": "fixture",
                "hazy_dir": str(tmp_path / "hazy"),
                "clear_dir": str(tmp_path / "clear"),
            }
        ],
        tmp_path / "lists",
        tmp_path / "reports",
        {"status": "synthetic_fixture"},
    )
    assert report["errors"][0]["kind"] == "alignment_requires_verified_processing"


def test_archive_traversal_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("dehaze.data.download.CACHE_ROOT", tmp_path)
    monkeypatch.setattr("dehaze.data.download.check_local_space", lambda _=0: None)
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("../outside.txt", "should not escape")
    with pytest.raises(ValueError, match="Unsafe archive path"):
        extract_archive(archive, tmp_path / "extracted")
    assert not (tmp_path.parent / "outside.txt").exists()
