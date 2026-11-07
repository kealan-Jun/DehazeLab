"""Artificial unit fixtures only; never put these plots in formal figure directories."""

import json
from pathlib import Path

import numpy as np
import pytest

from dehaze.evaluation.artifacts import commit_result
from dehaze.evaluation.figure_sources import quality_seed_points
from dehaze.evaluation.plots import (
    _error_grid,
    _rgb_grid,
    crop_box,
    plot_experiments,
    render_numeric_figures,
    select_qualitative,
)
from dehaze.inference import InferencePipeline
from dehaze.inference.registry import NEURAL_IDS, ModelRegistry, sha256_file
from dehaze.training.runtime import json_hash


def _unit_fixture() -> dict:
    architectures, seeds = list(NEURAL_IDS), [42, 123, 2026]
    independent, scores, statistics, histories = [], {}, {"architectures": {}}, {}
    manifest = {
        f"unit-{i:03d}": {
            "width": 64,
            "height": 48,
            "group_id": f"unit-group{i // 10}",
            "clean_id": f"unit-clear{i // 10}",
        }
        for i in range(500)
    }
    for architecture_index, architecture in enumerate(architectures):
        statistics["architectures"][architecture] = {}
        for seed_index, seed in enumerate(seeds):
            alias = f"{architecture}@unit-run-{seed}"
            independent.append({"architecture": architecture, "seed": seed, "model_ref": alias})
            mean = 20 + seed_index + architecture_index * 0.2
            if architecture == "full":
                mean = 22 + seed_index * 2
            scores[alias] = {
                sid: {"psnr": mean, "ssim": 0.7 + seed_index * 0.01 + architecture_index * 0.005}
                for sid in manifest
            }
            histories[architecture, seed] = [
                {
                    "epoch": epoch,
                    "train_mse": 0.3 / (epoch + 2 + seed_index),
                    "validation": {
                        "psnr": 17 + epoch * 0.06 + architecture_index * 0.2 + seed_index * 0.1,
                        "ssim": 0.5 + epoch * 0.002 + seed_index * 0.01,
                    }
                    if epoch == 1 or epoch % 5 == 0
                    else None,
                }
                for epoch in range(1, 81)
            ]
        for metric in ("psnr", "ssim"):
            values = [
                next(iter(scores[f"{architecture}@unit-run-{s}"].values()))[metric] for s in seeds
            ]
            statistics["architectures"][architecture][metric] = {
                "values_by_seed_order": values,
                "mean": float(np.mean(values)),
                "std_ddof1": float(np.std(values, ddof=1)),
                "independent_training_runs": 3,
            }
    scores["dcp_guided"] = {sid: {"psnr": 18.0, "ssim": 0.65} for sid in manifest}
    freeze = {"architectures": architectures, "seeds": seeds, "independent_runs": independent}
    costs = []
    for index, architecture in enumerate([*architectures, "dcp_guided"]):
        classical = architecture == "dcp_guided"
        latencies = np.linspace(0.002 + index * 0.001, 0.003 + index * 0.001, 100).tolist()
        costs.append(
            {
                "model_id": architecture if classical else f"{architecture}@unit-run-42",
                "run_id": "unit-only",
                "weight_sha256": None if classical else "unit-only-sha",
                "device": "cpu" if classical else "cuda:unit_fixture",
                "precision": "float32",
                "layout": "HWC RGB NumPy" if classical else "NCHW contiguous",
                "parameters": 0 if classical else 1700 + index * 24000,
                "convolution_macs": None if classical else 0.01e9 + index * 0.5e9,
                "convolution_flops": None if classical else 0.02e9 + index * 1e9,
                "mean_seconds": float(np.mean(latencies)),
                "median_seconds": float(np.median(latencies)),
                "p95_seconds": float(np.percentile(latencies, 95)),
                "latencies_seconds": latencies,
                "throughput_images_per_second": 1 / float(np.mean(latencies)),
                "peak_allocated_cuda_bytes": None if classical else (40 + index * 8) * 2**20,
            }
        )
    data = {
        "source_kind": "unit_fixture",
        "freeze": freeze,
        "scores": scores,
        "statistics": statistics,
        "manifest": manifest,
        "histories": histories,
        "benchmark": {"models": costs},
        "figure_protocol": {"crop": {"xyxy_normalized": [0.25, 0.25, 0.75, 0.75]}},
    }
    data["quality_points"] = quality_seed_points(freeze, scores, statistics)
    return data


@pytest.mark.parametrize(
    "status,coverage,identities", [("partial", False, 22), ("succeeded", True, 21)]
)
def test_incomplete_finalization_blocks_all_plots_and_prediction(
    tmp_path, monkeypatch, status, coverage, identities
) -> None:
    state = tmp_path / "unit-state.json"
    state.write_text(
        json.dumps(
            {
                "status": status,
                "coverage_complete": coverage,
                "completed_model_evaluations": identities,
                "images_per_model": 500,
            }
        )
    )
    output = tmp_path / "must-not-create"

    def forbidden(*args, **kwargs):
        raise AssertionError("Blocked figure generation must never call inference")

    monkeypatch.setattr(InferencePipeline, "predict_array", forbidden)
    with pytest.raises(ValueError, match="22×500"):
        plot_experiments(state_path=state, output_root=output, execute=True, qualitative=True)
    assert not output.exists()


def test_seed_points_recomputed_from_rows_and_wrong_std_rejected() -> None:
    data = _unit_fixture()
    full = data["quality_points"]["full"]["psnr"]
    assert full["values_by_seed_order"] == [22, 24, 26]
    assert full["mean"] == 24 and full["std_ddof1"] == 2
    assert data["quality_points"]["dcp_guided"]["psnr"]["std_ddof1"] is None
    data["statistics"]["architectures"]["full"]["psnr"]["std_ddof1"] = float(
        np.std([22, 24, 26], ddof=0)
    )
    with pytest.raises(ValueError, match="disagree"):
        quality_seed_points(data["freeze"], data["scores"], data["statistics"])


def test_successful_state_cannot_hide_499_image_bundle(tmp_path, monkeypatch) -> None:
    """All metadata claims complete; the real CSV coverage check still rejects499."""
    from dehaze.evaluation import figure_sources

    data = _unit_fixture()
    freeze = data["freeze"]
    refs = [r["model_ref"] for r in freeze["independent_runs"]] + ["dcp_guided"]
    protocol = json.loads(Path("docs/design/figure_protocol.json").read_text())
    manifest = tmp_path / "unit_manifest.jsonl"
    manifest.write_text(
        "".join(
            json.dumps(
                {
                    **r,
                    "sample_id": sid,
                    "split": "test",
                    "source_subset": "synthetic_unit_fixture",
                    "source_version": "unit_fixture",
                    "hazy_path": "unit_unused",
                    "clear_path": "unit_unused",
                }
            )
            + "\n"
            for sid, r in data["manifest"].items()
        )
    )
    freeze.update(
        {
            "model_ids": refs,
            "manifest": str(manifest),
            "manifest_sha256": sha256_file(manifest),
            "figure_protocol": protocol,
            "figure_protocol_sha256": json_hash(protocol),
            "figure_protocol_file_sha256": sha256_file("docs/design/figure_protocol.json"),
            "figure_plan_sha256": sha256_file("docs/design/figure_plan.md"),
            "inference_protocol": {
                "precision": "float32",
                "cpu_threads": 4,
                "allow_tf32": False,
                "cudnn_benchmark": False,
                "cudnn_deterministic": True,
            },
        }
    )
    for r in freeze["independent_runs"]:
        r["checkpoint_sha256"] = "unit_sha"
    frozen = tmp_path / "unit_freeze.json"
    frozen.write_text(json.dumps(freeze))
    evaluation = tmp_path / "unit_evaluation"
    evaluation.mkdir()
    config = {"unit_fixture": True}
    protocol_sha = json_hash({"config": config, "model_ids": refs, "freeze": freeze})
    (evaluation / "protocol.json").write_text(
        json.dumps(
            {
                "kind": "final_sots",
                "freeze": freeze,
                "config": config,
                "model_ids": refs,
                "protocol_sha256": protocol_sha,
            }
        )
    )
    first = refs[0]
    run_id = first.split("@", 1)[1]
    rows = [
        {
            "sample_id": sid,
            "model_id": first,
            "run_id": run_id,
            "weight_sha256": "unit_sha",
            "psnr": 20.0,
            "ssim": 0.7,
        }
        for sid in list(data["manifest"])[:-1]
    ]
    summary = commit_result(
        evaluation,
        first,
        rows,
        {"run_id": run_id, "mean_per_image_psnr": 20.0, "mean_per_image_ssim": 0.7},
        protocol_sha,
    )
    (evaluation / "summary.json").write_text(
        json.dumps(
            {
                "kind": "final_sots",
                "status": "succeeded",
                "coverage_complete": True,
                "models": {r: summary for r in refs},
            }
        )
    )
    state = tmp_path / "unit_state.json"
    state.write_text(
        json.dumps(
            {
                "status": "succeeded",
                "coverage_complete": True,
                "completed_model_evaluations": 22,
                "images_per_model": 500,
                "freeze_sha256": sha256_file(frozen),
                "evaluation_directory": str(evaluation),
            }
        )
    )
    monkeypatch.setattr(
        figure_sources,
        "inspect_finalization",
        lambda _: {
            "status": "ready",
            "verified_completed_runs": 21,
            "runs": freeze["independent_runs"],
            "registry": str(tmp_path / "unit_registry"),
        },
    )
    monkeypatch.setattr(figure_sources, "validate_freeze", lambda *args: freeze)
    monkeypatch.setattr(
        ModelRegistry,
        "resolve",
        lambda self, alias: {
            "run_id": alias.split("@", 1)[1] if "@" in alias else "unit_dcp",
            "weight_sha256": "unit_sha" if "@" in alias else None,
        },
    )
    output = tmp_path / "must_not_create"
    with pytest.raises(ValueError, match="coverage"):
        plot_experiments(state_path=state, freeze_path=frozen, output_root=output, execute=True)
    assert not output.exists()


def test_negative_qualitative_scores_ties_and_same_crop_are_retained() -> None:
    data = _unit_fixture()
    for seed in data["freeze"]["seeds"]:
        for index, sid in enumerate(data["manifest"]):
            # All500 deltas are negative, with deterministic ties.
            data["scores"][f"full@unit-run-{seed}"][sid]["psnr"] = 10 + (index // 10) * 0.1
            data["scores"][f"b0@unit-run-{seed}"][sid]["psnr"] = 20
    cases = {r["role"]: r for r in select_qualitative(data)}
    assert cases["ordinary"]["sample_id"] == "unit-249"
    assert cases["best"]["sample_id"] == "unit-490"
    assert cases["worst"]["sample_id"] == "unit-000"
    assert all(r["selection_mean_seed_psnr_delta_db"] < 0 for r in cases.values())
    assert all(r["crop_xyxy_pixels"] == (16, 12, 48, 36) for r in cases.values())
    assert crop_box(620, 460, [0.25, 0.25, 0.75, 0.75]) == (155, 115, 465, 345)
    with pytest.raises(ValueError, match="outside"):
        crop_box(64, 48, [-0.1, 0, 1, 1])


def test_numeric_and_rgb_error_renderers_export_qa_only(tmp_path) -> None:
    output = tmp_path / "unit_fixture"
    output.mkdir()
    data = _unit_fixture()
    evidence = render_numeric_figures(data, output)
    assert len(evidence) == 8
    assert all(r["minimum_font_points"] >= 9 for r in evidence)
    assert all((output / p).is_file() for r in evidence for p in r["files"])
    assert (output / "quality_seed_points.csv").read_text().count("dcp_guided") == 1
    assert (output / "curve_points.csv").read_text().count("full") == 240
    rgb = np.zeros((48, 64, 3), dtype=np.float32)
    rgb[..., 0] = np.linspace(0, 1, 64)
    rgb[..., 1] = np.linspace(0, 1, 48)[:, None]
    rgb[..., 2] = 0.4
    images = {f"Unit {i}": rgb.copy() for i in range(10)}
    errors = {f"Unit {i}": rgb.mean(axis=2) for i in range(8)}
    import matplotlib.pyplot as plt

    from dehaze.evaluation.plots import STYLE

    with plt.rc_context(STYLE):
        _rgb_grid(images, output, "unit_rgb", "UNIT FIXTURE RGB comparison", evidence)
        _error_grid(errors, output, "unit_errors", "UNIT FIXTURE shared error scale", evidence)
    (output / "unit_fixture_manifest.json").write_text(
        json.dumps(
            {
                "kind": "unit_fixture",
                "research_evidence": False,
                "images": "artificial gradient",
                "data": "artificial means/histories/timing",
            }
        )
    )
    assert (output / "unit_rgb.png").is_file() and (output / "unit_errors.png").is_file()


@pytest.mark.parametrize("tamper", ["output", "source"])
def test_publication_is_idempotent_and_refuses_changed_evidence(tmp_path, monkeypatch, tamper):
    """Publication risk test uses a text fixture, never a formal inference substitute."""
    from dehaze.evaluation import plots

    source = tmp_path / "unit_fixture_source.txt"
    source.write_text("unit_fixture: artificial publication evidence")
    data = {
        "freeze": {"freeze_id": "unit_fixture_freeze"},
        "sources": {str(source): sha256_file(source)},
        "figure_protocol": {"kind": "unit_fixture"},
    }
    monkeypatch.setattr(plots, "load_completed_figure_sources", lambda *args: data)
    monkeypatch.setattr(plots, "DEFAULT_STATE", tmp_path / "unit_fixture_state.json")
    calls = []

    def render_fixture(data, output):
        calls.append(output)
        (output / "unit_fixture.txt").write_text("unit_fixture, research_evidence=false")
        return []

    monkeypatch.setattr(plots, "render_numeric_figures", render_fixture)
    output = tmp_path / "unit_fixture_publication"
    first = plot_experiments(output_root=output, execute=True)
    second = plot_experiments(output_root=output, execute=True)
    assert first["status"] == "succeeded" and second["status"] == "skip_verified"
    assert len(calls) == 1
    if tamper == "source":
        source.write_text("changed unit_fixture source")
    else:
        (Path(first["directory"]) / "unit_fixture.txt").write_text("changed fixture output")
    with pytest.raises(ValueError, match="changed"):
        plot_experiments(output_root=output, execute=True)
    assert len(calls) == 1


def test_failed_renderer_does_not_publish_a_partial_bundle(tmp_path, monkeypatch):
    from dehaze.evaluation import plots

    monkeypatch.setattr(
        plots,
        "load_completed_figure_sources",
        lambda *args: {
            "freeze": {"freeze_id": "unit_fixture_freeze"},
            "sources": {},
            "figure_protocol": {"kind": "unit_fixture"},
        },
    )
    monkeypatch.setattr(plots, "DEFAULT_STATE", tmp_path / "unit_fixture_state.json")

    def fail_after_partial_write(data, output):
        (output / "unit_fixture_partial.txt").write_text("unit_fixture: unfinished")
        raise ValueError("unit_fixture deliberate renderer failure")

    monkeypatch.setattr(plots, "render_numeric_figures", fail_after_partial_write)
    output = tmp_path / "unit_fixture_publication"
    with pytest.raises(ValueError, match="deliberate"):
        plot_experiments(output_root=output, execute=True)
    assert not (output / "unit_fixture_freeze" / "quantitative").exists()
    assert not list(output.rglob(".figures-partial-*"))
