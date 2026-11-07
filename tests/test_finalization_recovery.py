"""Complete artificial artifact fixtures; no real SOTS access or model inference."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest
import torch

from dehaze.evaluation import figure_sources, finalize, plots
from dehaze.evaluation.artifacts import commit_result
from dehaze.evaluation.statistics import aggregate_final_results
from dehaze.inference import InferencePipeline, ModelRegistry
from dehaze.inference.registry import NEURAL_IDS, sha256_file
from dehaze.training.runtime import atomic_json, json_hash


def _completed_unit_fixture(tmp_path, monkeypatch):
    runtime = tmp_path / "unit_fixture_runtime"
    runtime.mkdir()
    manifest = runtime / "unit_manifest.jsonl"
    rows = [
        {
            "sample_id": f"unit-{i:03d}",
            "source_subset": "synthetic_unit_fixture",
            "source_version": "unit_fixture",
            "clean_id": f"unit-clear{i // 10}",
            "group_id": f"unit-group{i // 10}",
            "hazy_path": "unit-unused-hazy",
            "clear_path": "unit-unused-clear",
            "split": "test",
            "width": 16,
            "height": 16,
        }
        for i in range(500)
    ]
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    runs = []
    entries = {}
    for architecture in NEURAL_IDS:
        for seed in (42, 123, 2026):
            run_id = f"unit_fixture_{architecture}_{seed}"
            directory = runtime / run_id
            directory.mkdir()
            checkpoint = directory / "unit_weights.txt"
            checkpoint.write_text("unit_fixture: no trained weights")
            history = [
                {
                    "epoch": epoch,
                    "train_mse": 1 / (epoch + 1),
                    "validation": {"psnr": 20.0, "ssim": 0.7}
                    if epoch == 1 or epoch % 5 == 0
                    else None,
                }
                for epoch in range(1, 81)
            ]
            (directory / "history.jsonl").write_text("".join(json.dumps(r) + "\n" for r in history))
            torch.save({"history": history}, directory / "last.pt")
            alias = f"{architecture}@{run_id}"
            runs.append(
                {
                    "architecture": architecture,
                    "seed": seed,
                    "run_id": run_id,
                    "run_dir": str(directory),
                    "model_ref": alias,
                    "checkpoint": str(checkpoint),
                    "checkpoint_sha256": sha256_file(checkpoint),
                    "last_checkpoint_sha256": sha256_file(directory / "last.pt"),
                    "verified_complete": True,
                }
            )
            entries[alias] = {"run_id": run_id, "checkpoint": str(checkpoint)}
    budget = {
        "freeze_id": "unit_fixture_complete",
        "manifest_sha256": sha256_file(manifest),
        "architectures": list(NEURAL_IDS),
        "seeds": [42, 123, 2026],
    }
    context = {
        "status": "ready",
        "verified_completed_runs": 21,
        "runtime_root": str(runtime),
        "registry": str(runtime / "unit_registry.json"),
        "manifest": str(manifest),
        "validation_report": "unit-unused-report",
        "budget": budget,
        "budget_record_sha256": "unit_budget_sha",
        "runs": runs,
    }
    config = {
        "freeze_record": str(runtime / "unit_freeze.json"),
        "output_root": str(runtime / "unit_outputs"),
        "device": "cuda:unit_fixture",
        "benchmark": {"shape": [1, 3, 512, 512], "warmup": 20, "repeats": 100},
    }
    completed_config = copy.deepcopy(config)
    completed_config.update(
        manifest=context["manifest"],
        registry=context["registry"],
        validation_report=context["validation_report"],
    )
    completed_config["benchmark"].update(
        layout="NCHW contiguous",
        cpu_threads=4,
        allow_tf32=False,
        cudnn_benchmark=False,
        cudnn_deterministic=True,
    )
    completed_config["inference_protocol"] = {
        "precision": "float32",
        "amp": False,
        "allow_tf32": False,
        "cudnn_benchmark": False,
        "cudnn_deterministic": True,
        "cpu_threads": 4,
        "layout": "NCHW contiguous",
    }
    frozen = finalize._freeze_or_verify(context, completed_config)
    freeze_path = Path(config["freeze_record"])
    evaluation = Path(config["output_root"]) / frozen["freeze_id"]
    evaluation.mkdir(parents=True)
    protocol_sha = json_hash(
        {"config": completed_config, "model_ids": frozen["model_ids"], "freeze": frozen}
    )
    atomic_json(
        evaluation / "protocol.json",
        {
            "kind": "final_sots",
            "config": completed_config,
            "model_ids": frozen["model_ids"],
            "freeze": frozen,
            "protocol_sha256": protocol_sha,
        },
    )
    bundles = {}
    for alias in frozen["model_ids"]:
        entry = entries.get(alias)
        run_id = entry["run_id"] if entry else "classical-dcp-v1"
        weight = sha256_file(entry["checkpoint"]) if entry else None
        metric_rows = [
            {
                "sample_id": r["sample_id"],
                "model_id": alias,
                "run_id": run_id,
                "weight_sha256": weight,
                "psnr": 20.0,
                "ssim": 0.7,
            }
            for r in rows
        ]
        bundles[alias] = commit_result(
            evaluation,
            alias,
            metric_rows,
            {
                "run_id": run_id,
                "count": 500,
                "mean_per_image_psnr": 20.0,
                "mean_per_image_ssim": 0.7,
            },
            protocol_sha,
        )
    atomic_json(
        evaluation / "summary.json",
        {
            "status": "succeeded",
            "coverage_complete": True,
            "kind": "final_sots",
            "evaluation_id": "unit_fixture_complete",
            "models": bundles,
        },
    )
    statistics = aggregate_final_results(evaluation, frozen)
    benchmark_path = Path(config["output_root"]) / f"benchmark-{frozen['freeze_id']}.json"
    costs = []
    for alias in [r["model_ref"] for r in runs if r["seed"] == 42] + ["dcp_guided"]:
        classical = alias == "dcp_guided"
        latencies = np.linspace(0.001, 0.002, 100)
        costs.append(
            {
                "model_id": alias,
                "weight_sha256": frozen["checkpoint_sha256"].get(alias),
                "latencies_seconds": latencies.tolist(),
                "mean_seconds": float(np.mean(latencies)),
                "median_seconds": float(np.median(latencies)),
                "p95_seconds": float(np.percentile(latencies, 95)),
                "throughput_images_per_second": float(1 / np.mean(latencies)),
                "warmup": 20,
                "repeats": 100,
                "shape_bchw": [1, 3, 512, 512],
                "precision": "float32",
                "layout": "HWC RGB NumPy" if classical else "NCHW contiguous",
                "device": "cpu" if classical else "cuda:unit_fixture",
                "torch_num_threads": 4,
                "cudnn_allow_tf32": False,
                "matmul_allow_tf32": False,
                "cudnn_benchmark": False,
                "cudnn_deterministic": True,
                "parameters": 0 if classical else 1,
                "convolution_macs": None if classical else 1,
                "convolution_flops": None if classical else 2,
                "peak_allocated_cuda_bytes": None if classical else 1,
            }
        )
    atomic_json(
        benchmark_path,
        {
            "status": "succeeded",
            "benchmark_protocol": {
                **completed_config["benchmark"],
                "requested_device": config["device"],
            },
            "models": costs,
        },
    )
    atomic_json(
        benchmark_path.with_suffix(".receipt.json"),
        {"sha256": sha256_file(benchmark_path), "freeze_sha256": sha256_file(freeze_path)},
    )
    state = {
        "status": "succeeded",
        "freeze_id": frozen["freeze_id"],
        "freeze_sha256": sha256_file(freeze_path),
        "started_at": "unit_original_start",
        "finished_at": "unit_original_finish",
        "evaluation_directory": str(evaluation),
        "coverage_complete": True,
        "statistics": str(statistics),
        "statistics_sha256": sha256_file(statistics),
        "benchmark": str(benchmark_path),
        "benchmark_sha256": sha256_file(benchmark_path),
        "completed_model_evaluations": 22,
        "images_per_model": 500,
    }
    state_path = runtime / "finalization_status.json"
    atomic_json(state_path, state)

    def resolve_fixture(self, alias):
        entry = entries.get(alias)
        return {
            "run_id": entry["run_id"] if entry else "classical-dcp-v1",
            "weight_sha256": sha256_file(entry["checkpoint"]) if entry else None,
        }

    def prohibited(*args, **kwargs):
        raise AssertionError("Completed unit fixture must never infer, evaluate or benchmark")

    # Mock only training/registry eligibility: there are no trained unit weights.
    # Production metric/receipt/history/statistics/cost validation remains real.
    monkeypatch.setattr(finalize, "inspect_finalization", lambda _: copy.deepcopy(context))
    monkeypatch.setattr(figure_sources, "inspect_finalization", lambda _: copy.deepcopy(context))
    monkeypatch.setattr(finalize, "load_config", lambda _: copy.deepcopy(config))
    monkeypatch.setattr(finalize, "validate_freeze", lambda *args: frozen)
    monkeypatch.setattr(figure_sources, "validate_freeze", lambda *args: frozen)
    monkeypatch.setattr(ModelRegistry, "resolve", resolve_fixture)
    monkeypatch.setattr(finalize, "evaluate_models", prohibited)
    monkeypatch.setattr(finalize, "benchmark_models", prohibited)
    monkeypatch.setattr(InferencePipeline, "predict_array", prohibited)
    # Keep global reports untouched by the artificial unit fixture readiness.
    monkeypatch.setattr(
        finalize,
        "atomic_json",
        lambda path, data: (
            None if Path(path).parts[:2] == ("reports", "verification") else atomic_json(path, data)
        ),
    )
    return {
        "runtime": runtime,
        "state": state,
        "state_path": state_path,
        "freeze_path": freeze_path,
        "manifest": manifest,
        "first_csv": Path(next(iter(bundles.values()))["per_image_csv"]),
        "benchmark": benchmark_path,
        "checkpoint": Path(runs[0]["checkpoint"]),
    }


def test_successful_finalizer_revalidation_preserves_state_and_published_fingerprint(
    tmp_path, monkeypatch
):
    fixture = _completed_unit_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(plots, "DEFAULT_STATE", fixture["state_path"])

    def render_unit_text(data, output):
        (output / "unit_fixture.txt").write_text("unit_fixture: not research evidence")
        return []

    monkeypatch.setattr(plots, "render_numeric_figures", render_unit_text)
    plot_options = {
        "state_path": fixture["state_path"],
        "freeze_path": fixture["freeze_path"],
        "snapshot": fixture["runtime"],
        "output_root": tmp_path / "unit_fixture_figures",
        "execute": True,
    }
    assert plots.plot_experiments(**plot_options)["status"] == "succeeded"
    before = fixture["state_path"].read_bytes()
    source_sha = sha256_file(fixture["state_path"])
    for _ in range(2):
        assert finalize.finalize_experiments(fixture["runtime"], execute=True) == fixture["state"]
        assert fixture["state_path"].read_bytes() == before
        assert sha256_file(fixture["state_path"]) == source_sha
    assert plots.plot_experiments(**plot_options)["status"] == "skip_verified"


@pytest.mark.parametrize("changed", ["manifest", "first_csv", "benchmark", "checkpoint"])
def test_successful_finalizer_revalidation_refuses_changed_data_or_outputs(
    tmp_path, monkeypatch, changed
):
    fixture = _completed_unit_fixture(tmp_path, monkeypatch)
    assert (
        figure_sources.load_completed_figure_sources(
            fixture["state_path"], fixture["freeze_path"], fixture["runtime"]
        )["state"]["status"]
        == "succeeded"
    )
    before = fixture["state_path"].read_bytes()
    with fixture[changed].open("a") as handle:
        handle.write("\nunit_fixture_tampering\n")
    with pytest.raises(ValueError):
        finalize.finalize_experiments(fixture["runtime"], execute=True)
    assert fixture["state_path"].read_bytes() == before
