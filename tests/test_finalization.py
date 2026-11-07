"""Artificial unit fixtures prove fail-closed resume/statistics; no research results."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from dehaze.evaluation.artifacts import commit_result, read_committed_result
from dehaze.evaluation.finalize import _freeze_or_verify
from dehaze.evaluation.io import guard_artifact_path
from dehaze.evaluation.runner import evaluate_models
from dehaze.evaluation.statistics import aggregate_final_results
from dehaze.inference import InferencePipeline
from dehaze.inference.registry import sha256_file
from dehaze.models import MODEL_NAMES


def test_unverified_nas_output_fails_before_directory_creation(monkeypatch) -> None:
    from dehaze.evaluation import io

    called = []

    def absent_mount(path):
        called.append(path)
        raise RuntimeError("unit mount absent; no fallback")

    monkeypatch.setattr(io, "verify_nas", absent_mount)
    path = Path("/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab/unit-never-create")
    with pytest.raises(RuntimeError, match="no fallback"):
        guard_artifact_path(path)
    assert called == [path]
    with pytest.raises(ValueError, match="Unrecognized"):
        guard_artifact_path(Path("/mnt/unit-unrecognized-never-create"))


def test_committed_metric_bundle_rejects_coverage_and_tampering(tmp_path) -> None:
    rows = [
        {
            "sample_id": f"unit-{i}",
            "model_id": "unit-model",
            "run_id": "unit-run",
            "weight_sha256": "unit-sha",
            "psnr": 20 + i,
            "ssim": 0.8,
        }
        for i in range(2)
    ]
    summary = {"run_id": "unit-run", "count": 2}
    entry = {"run_id": "unit-run", "weight_sha256": "unit-sha"}
    output = commit_result(tmp_path, "unit-model", rows, summary, "unit-protocol")
    assert (
        read_committed_result(tmp_path, "unit-model", entry, {"unit-0", "unit-1"}, "unit-protocol")[
            "count"
        ]
        == 2
    )
    with pytest.raises(ValueError, match="coverage"):
        read_committed_result(tmp_path, "unit-model", entry, {"unit-0"}, "unit-protocol")
    with pytest.raises(OSError):
        commit_result(tmp_path, "unit-model", rows, summary, "unit-protocol")
    Path(output["per_image_csv"]).write_text("tampered unit CSV")
    with pytest.raises(ValueError, match="changed"):
        read_committed_result(tmp_path, "unit-model", entry, {"unit-0", "unit-1"}, "unit-protocol")


def test_evaluation_resume_does_not_repeat_inference_or_overwrite_metrics(
    tmp_path, monkeypatch
) -> None:
    rng = np.random.default_rng(42)
    rows = []
    for i in range(2):
        clear = rng.integers(10, 180, (16, 16, 3), dtype=np.uint8)
        hazy = np.rint(clear * 0.6 + 255 * 0.4).astype(np.uint8)
        cp, hp = tmp_path / f"unit-clear{i}.png", tmp_path / f"unit-hazy{i}.png"
        Image.fromarray(clear).save(cp)
        Image.fromarray(hazy).save(hp)
        rows.append(
            {
                "sample_id": f"unit-{i}",
                "source_subset": "synthetic_unit_fixture",
                "source_version": "unit-only-v1",
                "clean_id": f"unit-clean{i}",
                "group_id": f"unit-group{i}",
                "split": "val",
                "hazy_path": str(hp),
                "clear_path": str(cp),
                "width": 16,
                "height": 16,
            }
        )
    manifest = tmp_path / "unit-manifest.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    config = {
        "manifest": str(manifest),
        "split": "val",
        "registry": str(tmp_path / "registry.json"),
        "device": "cpu",
        "output_root": str(tmp_path / "outputs"),
    }
    destination = tmp_path / "evaluation"
    evaluate_models(config, ["dcp_guided"], destination=destination, resume=True)
    before = sha256_file(destination / "summary.json")

    def forbidden_inference(*args, **kwargs):
        raise AssertionError("Committed complete results must not be inferred again")

    monkeypatch.setattr(InferencePipeline, "predict_array", forbidden_inference)
    evaluate_models(config, ["dcp_guided"], destination=destination, resume=True)
    assert sha256_file(destination / "summary.json") == before


def test_final_freeze_cannot_be_silently_changed(tmp_path) -> None:
    context = {
        "budget": {
            "freeze_id": "unit-only",
            "manifest_sha256": "unit-manifest-sha",
            "architectures": ["unit-model"],
            "seeds": [42],
        },
        "manifest": "unit-manifest",
        "budget_record_sha256": "unit-budget-sha",
        "runs": [{"model_ref": "unit-model@unit-run", "checkpoint_sha256": "unit-weight"}],
    }
    config = {
        "freeze_record": str(tmp_path / "freeze.json"),
        "benchmark": {"unit": True},
        "device": "cpu",
        "inference_protocol": {"unit": True},
    }
    _freeze_or_verify(context, config)
    before = sha256_file(tmp_path / "freeze.json")
    _freeze_or_verify(context, config)
    assert sha256_file(tmp_path / "freeze.json") == before
    context["runs"][0]["checkpoint_sha256"] = "changed-unit-weight"
    with pytest.raises(ValueError, match="never silently"):
        _freeze_or_verify(context, config)
    assert sha256_file(tmp_path / "freeze.json") == before


def test_seed_statistics_pair_samples_and_original_groups(tmp_path) -> None:
    manifest = []
    for i in range(500):
        manifest.append(
            {
                "sample_id": f"unit-{i:03d}",
                "source_subset": "synthetic_unit_fixture",
                "source_version": "unit-only-v1",
                "hazy_path": "unit-unused-hazy-path",
                "clear_path": "unit-unused-clear-path",
                "width": 16,
                "height": 16,
                "split": "test",
                "group_id": f"unit-group{i // 10}",
                "clean_id": f"unit-clear{i // 10}",
            }
        )
    mf = tmp_path / "unit-manifest.jsonl"
    mf.write_text("".join(json.dumps(r) + "\n" for r in manifest))
    models = {}
    independent = []
    for arch in (*MODEL_NAMES, "dcp_guided"):
        for seed_index, seed in enumerate([42, 123, 2026] if arch != "dcp_guided" else [None]):
            alias = f"{arch}@unit-{seed}" if seed else arch
            path = tmp_path / f"{alias}.csv"
            # Baseline seed means20,21,22; Full22,24,26 => paired deltas2,3,4.
            score = 20 + seed_index + (2 + seed_index if arch == "full" else 0)
            with path.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["sample_id", "psnr", "ssim"])
                writer.writeheader()
                writer.writerows(
                    {"sample_id": r["sample_id"], "psnr": score, "ssim": 0.7 + seed_index * 0.01}
                    for r in manifest
                )
            models[alias] = {"per_image_csv": str(path), "per_image_csv_sha256": sha256_file(path)}
            if seed:
                independent.append({"architecture": arch, "seed": seed, "model_ref": alias})
    freeze = {
        "model_ids": list(models),
        "manifest": str(mf),
        "independent_runs": independent,
        "architectures": list(MODEL_NAMES),
        "seeds": [42, 123, 2026],
        "freeze_id": "unit-only",
    }
    (tmp_path / "summary.json").write_text(
        json.dumps(
            {
                "status": "succeeded",
                "coverage_complete": True,
                "evaluation_id": "unit-only",
                "models": models,
            }
        )
    )
    path = aggregate_final_results(tmp_path, freeze)
    result = json.loads(path.read_text())
    paired = result["contrasts"]["full-minus-aod_original"]["paired_per_image_delta"]["psnr"]
    grouped = result["contrasts"]["full-minus-aod_original"]["equal_original_group_delta"]["psnr"]
    assert (
        paired["mean"] == grouped["mean"] == 3 and paired["std_ddof1"] == grouped["std_ddof1"] == 1
    )
    assert paired["independent_training_runs"] == 3 and result["original_groups"] == 50
    before = sha256_file(path)
    aggregate_final_results(tmp_path, freeze)
    assert sha256_file(path) == before
