"""Read verified final experiment artifacts; never turn partial evidence into figures."""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import torch

from dehaze.data.dataset import load_manifest
from dehaze.inference import ModelRegistry
from dehaze.inference.registry import NEURAL_IDS, sha256_file
from dehaze.training.runtime import json_hash

from .artifacts import read_committed_result
from .finalize import DEFAULT_SNAPSHOT, inspect_finalization
from .io import guard_artifact_path
from .runner import validate_freeze
from .statistics import STATISTICAL_PROTOCOL

DEFAULT_STATE = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/finalization_status.json")
DEFAULT_FREEZE = Path("docs/experiments/freeze.json")


def apply_frozen_precision(freeze: dict[str, Any]) -> None:
    """Set declared flags without allocating CUDA tensors or creating a model."""
    protocol = freeze["inference_protocol"]
    if protocol["precision"] != "float32":
        raise ValueError("Figure prediction requires frozen float32 inference")
    torch.set_num_threads(protocol["cpu_threads"])
    torch.backends.cudnn.allow_tf32 = protocol["allow_tf32"]
    torch.backends.cuda.matmul.allow_tf32 = protocol["allow_tf32"]
    torch.backends.cudnn.benchmark = protocol["cudnn_benchmark"]
    torch.backends.cudnn.deterministic = protocol["cudnn_deterministic"]


def quality_seed_points(
    freeze: dict[str, Any], scores: dict[str, Any], statistics: dict[str, Any]
) -> dict[str, Any]:
    """Independently recompute plotted seed means and sample std from per-image rows."""
    aliases = {(r["architecture"], r["seed"]): r["model_ref"] for r in freeze["independent_runs"]}
    points: dict[str, Any] = {}
    for architecture in freeze["architectures"]:
        points[architecture] = {}
        for metric in ("psnr", "ssim"):
            values = [
                float(np.mean([r[metric] for r in scores[aliases[architecture, seed]].values()]))
                for seed in freeze["seeds"]
            ]
            calculated: dict[str, Any] = {
                "values_by_seed_order": values,
                "mean": float(np.mean(values)),
                "std_ddof1": float(np.std(values, ddof=1)),
            }
            reported = statistics["architectures"][architecture][metric]
            if reported["independent_training_runs"] != 3 or any(
                not np.allclose(reported[field], calculated[field], rtol=1e-10, atol=1e-10)
                for field in calculated
            ):
                raise ValueError(f"Seed statistics disagree with actual CSV points: {architecture}")
            points[architecture][metric] = calculated
    points["dcp_guided"] = {
        metric: {
            "values_by_seed_order": [],
            "mean": float(np.mean([r[metric] for r in scores["dcp_guided"].values()])),
            "std_ddof1": None,
        }
        for metric in ("psnr", "ssim")
    }
    return points


def load_completed_figure_sources(
    state_path: Path = DEFAULT_STATE,
    freeze_path: Path = DEFAULT_FREEZE,
    snapshot: Path = DEFAULT_SNAPSHOT,
) -> dict[str, Any]:
    sources: dict[str, str] = {}

    def track(path: str | Path) -> Path:
        checked = guard_artifact_path(path)
        if not checked.is_file():
            raise ValueError(f"Final figure source is missing: {checked}")
        sources[str(checked)] = sha256_file(checked)
        return checked

    def read_json(path: str | Path) -> Any:
        return json.loads(track(path).read_text())

    state = read_json(state_path)
    if (
        state.get("status") != "succeeded"
        or state.get("coverage_complete") is not True
        or state.get("completed_model_evaluations") != 22
        or state.get("images_per_model") != 500
    ):
        raise ValueError("Formal figures blocked: successful finalizer22×500 coverage is required")
    freeze = read_json(freeze_path)
    if sources[str(guard_artifact_path(freeze_path))] != state["freeze_sha256"]:
        raise ValueError("Final freeze SHA differs from successful finalizer state")
    if (
        set(freeze["architectures"]) != set(NEURAL_IDS)
        or freeze["seeds"] != [42, 123, 2026]
        or len(freeze["independent_runs"]) != 21
        or len(freeze["model_ids"]) != 22
        or len(set(freeze["model_ids"])) != 22
    ):
        raise ValueError("Formal figures require exactly seven architectures and three seeds")
    figure_protocol = read_json("docs/design/figure_protocol.json")
    plan = track("docs/design/figure_plan.md")
    if (
        json_hash(figure_protocol) != freeze.get("figure_protocol_sha256")
        or figure_protocol != freeze.get("figure_protocol")
        or sources[str(track("docs/design/figure_protocol.json"))]
        != freeze.get("figure_protocol_file_sha256")
        or sha256_file(plan) != freeze.get("figure_plan_sha256")
    ):
        raise ValueError("Figure selection/display rules changed after final freeze")
    context = inspect_finalization(snapshot)
    if context["status"] != "ready" or context["verified_completed_runs"] != 21:
        raise ValueError("Figure generation requires all21 verified completed training identities")
    declared = {
        (r["architecture"], r["seed"]): (r["model_ref"], r["checkpoint_sha256"])
        for r in freeze["independent_runs"]
    }
    current = {
        (r["architecture"], r["seed"]): (r["model_ref"], r["checkpoint_sha256"])
        for r in context["runs"]
    }
    if declared != current:
        raise ValueError("Training registry identities changed since final evaluation")
    evaluation = guard_artifact_path(state["evaluation_directory"])
    protocol = read_json(evaluation / "protocol.json")
    summary = read_json(evaluation / "summary.json")
    if (
        protocol.get("kind") != "final_sots"
        or json_hash(protocol["freeze"]) != json_hash(freeze)
        or protocol["model_ids"] != freeze["model_ids"]
        or protocol["protocol_sha256"]
        != json_hash(
            {"config": protocol["config"], "model_ids": freeze["model_ids"], "freeze": freeze}
        )
        or summary.get("status") != "succeeded"
        or not summary.get("coverage_complete")
        or summary.get("kind") != "final_sots"
        or set(summary["models"]) != set(freeze["model_ids"])
    ):
        raise ValueError("Partial or mismatched evaluation cannot produce formal figures")
    apply_frozen_precision(freeze)
    registry = ModelRegistry(context["registry"])
    validate_freeze(protocol["config"], freeze["model_ids"], registry)
    manifest_path = track(freeze["manifest"])
    if sha256_file(manifest_path) != freeze["manifest_sha256"]:
        raise ValueError("Figure manifest changed after final freeze")
    manifest = {r["sample_id"]: r for r in load_manifest(manifest_path) if r["split"] == "test"}
    groups: dict[str, list[str]] = defaultdict(list)
    for row in manifest.values():
        groups[row["group_id"]].append(row["sample_id"])
    if len(manifest) != 500 or len(groups) != 50 or any(len(v) != 10 for v in groups.values()):
        raise ValueError("Final figures require500 images in50 original groups of10")
    scores, csv_hashes = {}, {}
    for alias in freeze["model_ids"]:
        committed = read_committed_result(
            evaluation, alias, registry.resolve(alias), set(manifest), protocol["protocol_sha256"]
        )
        if committed is None or json_hash(committed) != json_hash(summary["models"][alias]):
            raise ValueError(f"Final summary differs from committed model bundle: {alias}")
        for name in ("receipt.json", "summary.json"):
            track(Path(committed["per_image_csv"]).parent / name)
        csv_path = track(committed["per_image_csv"])
        csv_hashes[alias] = sources[str(csv_path)]
        with csv_path.open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        scores[alias] = {r["sample_id"]: {m: float(r[m]) for m in ("psnr", "ssim")} for r in rows}
        if any(not math.isfinite(v) for r in scores[alias].values() for v in r.values()):
            raise ValueError("Nonfinite plotted quality point")
        for metric, field in (("psnr", "mean_per_image_psnr"), ("ssim", "mean_per_image_ssim")):
            if not np.isclose(
                np.mean([r[metric] for r in scores[alias].values()]), committed[field], atol=1e-10
            ):
                raise ValueError("Aggregate quality differs from actual per-image CSV")
    statistics_path = track(state["statistics"])
    if sha256_file(statistics_path) != state["statistics_sha256"]:
        raise ValueError("Statistics changed since finalization")
    statistics = read_json(statistics_path)
    receipt = read_json(statistics_path.parent / "receipt.json")
    if receipt["input_sha256"] != json_hash(
        {"freeze": freeze, "csv_sha256": csv_hashes, "statistical_protocol": STATISTICAL_PROTOCOL}
    ):
        raise ValueError("Statistical receipt differs from frozen inputs")
    for name, checksum in receipt["outputs"].items():
        if Path(name).name != name or sha256_file(track(statistics_path.parent / name)) != checksum:
            raise ValueError("Statistical artifact checksum failed")
    if (
        statistics.get("status") != "succeeded"
        or not statistics.get("coverage_complete")
        or statistics.get("images_per_run") != 500
        or statistics.get("original_groups") != 50
        or json_hash(statistics["protocol"]) != json_hash(STATISTICAL_PROTOCOL)
    ):
        raise ValueError("Statistical coverage/protocol is incomplete")
    points = quality_seed_points(freeze, scores, statistics)
    histories = {}
    for run in freeze["independent_runs"]:
        history_file = track(Path(run["run_dir"]) / "history.jsonl")
        records = [json.loads(line) for line in history_file.read_text().splitlines() if line]
        last_path = track(Path(run["run_dir"]) / "last.pt")
        last = torch.load(last_path, map_location="cpu", weights_only=True)
        if sha256_file(last_path) != run["last_checkpoint_sha256"] or json_hash(
            records
        ) != json_hash(last["history"]):
            raise ValueError("Curve history differs from final completed checkpoint")
        histories[run["architecture"], run["seed"]] = records
    benchmark_path = track(state["benchmark"])
    benchmark = read_json(benchmark_path)
    benchmark_receipt = read_json(benchmark_path.with_suffix(".receipt.json"))
    benchmark_refs = [r["model_ref"] for r in freeze["independent_runs"] if r["seed"] == 42]
    if (
        sha256_file(benchmark_path) != state["benchmark_sha256"]
        or benchmark_receipt["sha256"] != state["benchmark_sha256"]
        or benchmark_receipt["freeze_sha256"] != state["freeze_sha256"]
        or benchmark.get("status") != "succeeded"
        or benchmark["benchmark_protocol"]
        != {**freeze["benchmark_protocol"], "requested_device": freeze["evaluation_device"]}
        or [r["model_id"] for r in benchmark["models"]] != [*benchmark_refs, "dcp_guided"]
    ):
        raise ValueError("Final cost source differs from frozen benchmark")
    for row in benchmark["models"]:
        latencies = np.asarray(row["latencies_seconds"], dtype=float)
        classical = row["model_id"] == "dcp_guided"
        inference = freeze["inference_protocol"]
        if (
            len(latencies) != 100
            or row["warmup"] != 20
            or row["repeats"] != 100
            or not np.isfinite(latencies).all()
            or np.any(latencies <= 0)
            or not np.isclose(np.mean(latencies), row["mean_seconds"], atol=1e-12)
            or row["weight_sha256"] != freeze["checkpoint_sha256"].get(row["model_id"])
            or row["shape_bchw"] != freeze["benchmark_protocol"]["shape"]
            or row["precision"] != "float32"
            or row["layout"] != ("HWC RGB NumPy" if classical else "NCHW contiguous")
            or row["device"] != ("cpu" if classical else freeze["evaluation_device"])
            or row["torch_num_threads"] != inference["cpu_threads"]
            or row["cudnn_allow_tf32"] != inference["allow_tf32"]
            or row["matmul_allow_tf32"] != inference["allow_tf32"]
            or row["cudnn_benchmark"] != inference["cudnn_benchmark"]
            or row["cudnn_deterministic"] != inference["cudnn_deterministic"]
            or not np.isclose(np.median(latencies), row["median_seconds"], rtol=0, atol=1e-12)
            or not np.isclose(np.percentile(latencies, 95), row["p95_seconds"], rtol=0, atol=1e-12)
            or not np.isclose(
                1 / np.mean(latencies), row["throughput_images_per_second"], rtol=1e-10
            )
        ):
            raise ValueError("Cost record has invalid timing or checkpoint identity")
        if classical:
            if row["parameters"] != 0 or any(
                row[k] is not None
                for k in ("convolution_macs", "convolution_flops", "peak_allocated_cuda_bytes")
            ):
                raise ValueError("CPU DCP cannot be assigned neural MAC or CUDA allocation")
        elif (
            not row["device"].startswith("cuda")
            or row["parameters"] <= 0
            or row["convolution_macs"] <= 0
            or row["convolution_flops"] != 2 * row["convolution_macs"]
            or row["peak_allocated_cuda_bytes"] is None
            or row["peak_allocated_cuda_bytes"] <= 0
        ):
            raise ValueError("Neural CUDA cost dimensions/values are incomplete")
    return {
        "state": state,
        "freeze": freeze,
        "context": context,
        "protocol": protocol,
        "summary": summary,
        "statistics": statistics,
        "scores": scores,
        "quality_points": points,
        "histories": histories,
        "benchmark": benchmark,
        "manifest": manifest,
        "sources": sources,
        "figure_protocol": figure_protocol,
    }
