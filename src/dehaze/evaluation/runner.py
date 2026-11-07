"""Final SOTS evaluation requires a frozen protocol and exact registered weights."""

import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from dehaze.data.dataset import load_manifest
from dehaze.inference import InferencePipeline, ModelRegistry
from dehaze.inference.pipeline import OUTPUT_PROCESSING, PREPROCESSING
from dehaze.inference.registry import sha256_file
from dehaze.metrics import METRIC_PROTOCOL, image_metrics, summarize_metrics
from dehaze.models import CORE_MODELS
from dehaze.models.dcp import DCPParameters
from dehaze.training.runtime import atomic_json, code_provenance, json_hash, utc_now

from .artifacts import commit_result, read_committed_result
from .io import guard_artifact_path


def validate_freeze(
    config: dict[str, Any], model_ids: list[str], registry: ModelRegistry
) -> dict[str, Any]:
    freeze_path = Path(config["freeze_record"])
    if not freeze_path.is_file():
        raise ValueError("Final test is blocked until a validation-based freeze record exists")
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    if freeze.get("status") != "frozen" or not freeze.get("freeze_id"):
        raise ValueError("Freeze record must be explicitly frozen")
    if freeze.get("manifest_sha256") != sha256_file(config["manifest"]):
        raise ValueError("Manifest differs from frozen final test protocol")
    if not set(model_ids).issubset(set(freeze.get("model_ids", []))):
        raise ValueError("Final model list differs from the frozen comparison")
    declared_entries = []
    for model_id in freeze.get("model_ids", []):
        entry = registry.resolve(model_id)
        if (
            model_id != "dcp_guided"
            and freeze.get("checkpoint_sha256", {}).get(model_id) != entry["checkpoint_sha256"]
        ):
            raise ValueError(f"Registered checkpoint changed after freeze: {model_id}")
        if model_id != "dcp_guided":
            declared_entries.append(entry)
    if freeze.get("metric_protocol_sha256") != json_hash(METRIC_PROTOCOL):
        raise ValueError("Metric protocol differs from freeze record")
    if freeze.get("dcp_parameters") != DCPParameters().to_dict():
        raise ValueError("DCP parameters differ from frozen traditional comparison")
    if (
        freeze.get("preprocessing") != PREPROCESSING
        or freeze.get("output_processing") != OUTPUT_PROCESSING
    ):
        raise ValueError("Preprocessing/output protocol differs from frozen comparison")
    if not freeze.get("training_budget") or len(freeze.get("seeds", [])) < 1:
        raise ValueError("Freeze must record the common training budget and independent seed list")
    if "inference_protocol" in freeze:
        inference = freeze["inference_protocol"]
        if (
            config.get("inference_protocol") != inference
            or config.get("device") != freeze["evaluation_device"]
        ):
            raise ValueError("Final inference device/precision protocol differs from freeze")
        if (
            torch.backends.cudnn.allow_tf32 != inference["allow_tf32"]
            or torch.backends.cuda.matmul.allow_tf32 != inference["allow_tf32"]
            or torch.backends.cudnn.benchmark != inference["cudnn_benchmark"]
            or torch.backends.cudnn.deterministic != inference["cudnn_deterministic"]
            or torch.get_num_threads() != inference["cpu_threads"]
        ):
            raise ValueError(
                "Actual inference flags/threads differ from frozen protocol; use finalize_experiments"
            )
    for relative, checksum in freeze.get("evaluator_source_file_sha256", {}).items():
        if not Path(relative).is_file() or sha256_file(relative) != checksum:
            raise ValueError(f"Evaluator source changed after final freeze: {relative}")
    expected = {
        (architecture, seed)
        for architecture in (*CORE_MODELS, "dilation111")
        for seed in (42, 123, 2026)
    }
    actual = {(entry.get("architecture"), entry.get("seed")) for entry in declared_entries}
    run_ids = {entry.get("run_id") for entry in declared_entries}
    if set(freeze["seeds"]) != {42, 123, 2026} or actual != expected or len(run_ids) != 21:
        raise ValueError(
            "Final test requires all seven architectures × three independent seeds frozen (21 trained runs)"
        )
    return freeze


def evaluate_models(
    config: dict[str, Any],
    model_ids: list[str],
    *,
    destination: str | Path | None = None,
    resume: bool = False,
) -> Path:
    registry = ModelRegistry(config["registry"])
    rows = [
        r for r in load_manifest(config["manifest"]) if r["split"] == config.get("split", "test")
    ]
    if not rows:
        raise ValueError("Evaluation split is empty")
    final = config.get("split", "test") == "test"
    if final:
        if any("sots" not in str(r["source_subset"]).lower() for r in rows):
            raise ValueError("Final quantitative test must use verified SOTS manifest rows")
        freeze = validate_freeze(config, model_ids, registry)
        audit_path = Path(config.get("validation_report", "reports/data_validation.json"))
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        if not audit.get("final_test_allowed") or audit.get("manifest_sha256") != sha256_file(
            config["manifest"]
        ):
            raise ValueError("Final SOTS data audit is incomplete or differs from the manifest")
        expected = int(audit.get("expected_test_count", 500))
        if len(rows) != expected or expected != 500:
            raise ValueError(
                f"Final SOTS coverage is {len(rows)}/{expected}; full 500 sample protocol required"
            )
    else:
        freeze = None
    for model_id in model_ids:
        registry.resolve(model_id)
    evaluation_id = (
        f"evaluation-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}"
    )
    destination = (
        Path(destination)
        if destination is not None
        else Path(config["output_root"]) / evaluation_id
    )
    destination = guard_artifact_path(destination)
    protocol_sha = json_hash({"config": config, "model_ids": model_ids, "freeze": freeze})
    protocol_file = destination / "protocol.json"
    if destination.exists():
        if not resume or not protocol_file.is_file():
            raise ValueError("Existing evaluation requires a complete protocol and explicit resume")
        previous = json.loads(protocol_file.read_text())
        if previous.get("protocol_sha256") != protocol_sha:
            raise ValueError("Resume evaluation protocol or frozen checkpoints changed")
        evaluation_id = previous["evaluation_id"]
    else:
        destination.mkdir(parents=True, exist_ok=False)
        atomic_json(
            protocol_file,
            {
                "evaluation_id": evaluation_id,
                "kind": "final_sots" if final else "validation_only",
                "config": config,
                "model_ids": model_ids,
                "protocol_sha256": protocol_sha,
                "manifest_sha256": sha256_file(config["manifest"]),
                "freeze": freeze,
                "metric_protocol": METRIC_PROTOCOL,
                "code": code_provenance(),
                "started_at": utc_now(),
                "visual_selection": "sample_id lexical first; median full-vs-baseline gain; largest/smallest gain",
            },
        )
    pipeline = InferencePipeline(registry, config.get("device", "cpu"))
    summaries: dict[str, Any] = {}
    all_reused = True
    try:
        for model_id in model_ids:
            entry = registry.resolve(model_id)
            completed = read_committed_result(
                destination, model_id, entry, {r["sample_id"] for r in rows}, protocol_sha
            )
            if completed is not None:
                summaries[model_id] = completed
                print(
                    json.dumps({"evaluation": "skip_committed_model", "model_id": model_id}),
                    flush=True,
                )
                continue
            all_reused = False
            model_rows = []
            squared_error_sum = 0.0
            pixel_values = 0
            for row in rows:
                if not row["clear_path"]:
                    raise ValueError(
                        f"Reference missing for quantitative sample: {row['sample_id']}"
                    )
                with Image.open(row["hazy_path"]) as source, Image.open(row["clear_path"]) as clean:
                    output, metadata = pipeline.predict_array(model_id, source)
                    reference = np.asarray(clean.convert("RGB"), dtype=np.float32) / 255.0
                values = image_metrics(output, reference)
                squared_error_sum += float(np.square(output.astype(np.float64) - reference).sum())
                pixel_values += output.size
                model_rows.append(
                    {
                        "evaluation_id": evaluation_id,
                        "sample_id": row["sample_id"],
                        "model_id": model_id,
                        "run_id": metadata["run_id"],
                        "weight_sha256": metadata["weight_sha256"],
                        "width": row["width"],
                        "height": row["height"],
                        **values,
                        "elapsed_seconds": metadata["elapsed_seconds"],
                    }
                )
            summary = summarize_metrics(model_rows, len(rows))
            global_mse = squared_error_sum / pixel_values
            summary["global_pixel_mse_psnr"] = (
                math.inf if global_mse == 0 else 10 * math.log10(1 / global_mse)
            )
            summary["model_id"] = model_id
            summary["run_id"] = model_rows[0]["run_id"]
            summary["weight_sha256"] = model_rows[0]["weight_sha256"]
            summary["mean_elapsed_seconds"] = float(
                np.mean([r["elapsed_seconds"] for r in model_rows])
            )
            if not all(
                math.isfinite(float(summary[field]))
                for field in ("mean_per_image_psnr", "mean_per_image_ssim")
            ):
                raise ValueError("Nonfinite aggregate metrics require explicit inspection")
            summaries[model_id] = commit_result(
                destination, model_id, model_rows, summary, protocol_sha
            )
            atomic_json(
                destination / "summary.json",
                {"evaluation_id": evaluation_id, "status": "running", "models": summaries},
            )
            print(json.dumps(summary, ensure_ascii=False), flush=True)
        if all_reused and (destination / "summary.json").is_file():
            previous_summary = json.loads((destination / "summary.json").read_text())
            if (
                previous_summary.get("status") == "succeeded"
                and previous_summary.get("coverage_complete")
                and set(previous_summary["models"]) == set(model_ids)
            ):
                return destination
        atomic_json(
            destination / "summary.json",
            {
                "evaluation_id": evaluation_id,
                "status": "succeeded",
                "kind": "final_sots" if final else "validation_only",
                "coverage_complete": True,
                "expected_models": model_ids,
                "models": summaries,
                "finished_at": utc_now(),
            },
        )
        return destination
    except BaseException as exc:
        atomic_json(
            destination / "summary.json",
            {
                "evaluation_id": evaluation_id,
                "status": "partial",
                "coverage_complete": False,
                "expected_models": model_ids,
                "models": summaries,
            },
        )
        atomic_json(
            destination / "status.json",
            {
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "finished_at": utc_now(),
                "completed_models": list(summaries),
            },
        )
        raise


def suite_models(suite: str) -> list[str]:
    if suite == "core":
        return [*CORE_MODELS, "dcp_guided"]
    if suite == "strengthened":
        return ["full", "dilation111", "dcp_guided"]
    raise ValueError(f"Unknown suite: {suite}")
