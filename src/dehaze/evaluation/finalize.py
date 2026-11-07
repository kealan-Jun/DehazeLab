"""Fail-closed final freeze, resumable full evaluation, cost and seed statistics."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import torch

from dehaze.config import load_config
from dehaze.inference import ModelRegistry
from dehaze.inference.pipeline import OUTPUT_PROCESSING, PREPROCESSING
from dehaze.inference.registry import sha256_file
from dehaze.inference.resources import gpu_lease
from dehaze.metrics import METRIC_PROTOCOL
from dehaze.models.dcp import DCPParameters
from dehaze.training.queue import build_suite_plan
from dehaze.training.runtime import atomic_json, code_provenance, json_hash, utc_now
from dehaze.training.trainer import verify_training_protocol

from .benchmark import benchmark_models
from .io import guard_artifact_path
from .runner import evaluate_models, validate_freeze
from .statistics import STATISTICAL_PROTOCOL, aggregate_final_results

DEFAULT_SNAPSHOT = Path(
    "/srv/sentinel-data/LocalWorkspaces/DehazeLab/source_snapshots/dehazelab-training-budget-20261012-v1"
)


def _evaluator_source() -> dict[str, str]:
    hashes = code_provenance()["source_file_sha256"]
    return {
        p: h
        for p, h in hashes.items()
        if p.startswith(
            tuple(
                f"src/dehaze/{name}/"
                for name in ("models", "metrics", "inference", "evaluation", "data")
            )
        )
        or p
        in (
            "src/dehaze/training/runtime.py",
            "src/dehaze/common/storage.py",
            "scripts/finalize_experiments.py",
        )
    }


def inspect_finalization(snapshot: Path = DEFAULT_SNAPSHOT) -> dict[str, Any]:
    receipt = json.loads((snapshot / "source_snapshot.json").read_text())
    if sha256_file(snapshot / "formal_runner.pyz") != receipt["zipapp_sha256"]:
        raise ValueError("Training execution snapshot changed")
    suites = load_config(snapshot / "configs/suites.yaml")
    suites["formal"] = [str(snapshot / p) for p in suites["formal"]]
    plan = build_suite_plan(suites, "formal", True, False)
    first = plan[0][1]
    budget_path = Path(first["protocol"]["budget_record"])
    budget = json.loads(budget_path.read_text())
    if sha256_file(budget_path) != receipt["budget_record_sha256"]:
        raise ValueError("Training budget changed after source freeze")
    runtime = Path(receipt["runtime_root"])
    queue = runtime / "formal_experiments.sqlite3"
    if not queue.is_file():
        raise ValueError("Expected durable formal queue is missing")
    with sqlite3.connect(f"file:{queue}?mode=ro", uri=True) as connection:
        records = {
            row[0]: row
            for row in connection.execute(
                "SELECT configuration_sha,status,run_dir FROM experiments"
            )
        }
    registry = ModelRegistry(first["paths"]["registry"])
    runs, blockers = [], []
    for _, config in plan:
        verify_training_protocol(config)
        architecture, seed = config["model"]["name"], config["training"]["seed"]
        record = records.get(json_hash(config))
        item: dict[str, Any] = {
            "architecture": architecture,
            "seed": seed,
            "queue_status": record[1] if record else "missing",
            "config_sha256": json_hash(config),
        }
        if not record or not record[2]:
            blockers.append(f"{architecture}/seed{seed}: not completed ({item['queue_status']})")
            runs.append(item)
            continue
        directory = Path(record[2])
        status = (
            json.loads((directory / "status.json").read_text())
            if (directory / "status.json").exists()
            else {}
        )
        item.update(
            run_id=directory.name, run_dir=str(directory), completed_epoch=status.get("epoch", 0)
        )
        if (
            record[1] != "succeeded"
            or status.get("status") != "succeeded"
            or status.get("epoch") != budget["common_training"]["epochs"]
        ):
            blockers.append(
                f"{architecture}/seed{seed}: {status.get('status', 'pending')} epoch{status.get('epoch', 0)}/80"
            )
            runs.append(item)
            continue
        reference = f"{architecture}@{directory.name}"
        try:
            raw = registry.run_entries().get(directory.name)
            if raw is None or not guard_artifact_path(raw["checkpoint"]).is_relative_to(runtime):
                raise ValueError(
                    "Expected trained checkpoint is absent or outside local project SSD"
                )
            entry = registry.resolve(reference)
            if not Path(entry["checkpoint"]).resolve().is_relative_to(runtime):
                raise ValueError("Active final-test checkpoint must remain on local project SSD")
            last = torch.load(directory / "last.pt", map_location="cpu", weights_only=True)
            best = torch.load(entry["checkpoint"], map_location="cpu", weights_only=True)
            provenance = json.loads((directory / "provenance.json").read_text())
            history = last["history"]
            validation_epochs = [r["epoch"] for r in history if r.get("validation") is not None]
            max_psnr = max(r["validation"]["psnr"] for r in history if r.get("validation"))
            if (
                entry.get("seed") != seed
                or entry.get("config_sha256") != json_hash(config)
                or entry.get("manifest_sha256") != budget["manifest_sha256"]
                or status.get("training_kind") != "formal_real"
                or last.get("epoch") != 80
                or last.get("config_sha256") != json_hash(config)
                or last.get("training_kind") != "formal_real"
                or last.get("manifest_sha256") != budget["manifest_sha256"]
                or best.get("manifest_sha256") != budget["manifest_sha256"]
                or len(history) != 80
                or [r["epoch"] for r in history] != list(range(1, 81))
                or validation_epochs != budget["validation_epochs"]
                or any(
                    r.get("training_kind") != "formal_real"
                    or r.get("train_samples") != budget["batch_handling"]["pairs_per_epoch"]
                    for r in history
                )
                or any(r["validation"]["count"] != 1400 for r in history if r.get("validation"))
                or best.get("epoch") not in validation_epochs
                or best.get("best_validation_psnr") != max_psnr
                or last.get("completed_updates", 0) != status.get("completed_updates")
                or last.get("completed_updates", 0) <= 0
                or provenance["code"]["execution_archive"]["sha256"] != receipt["zipapp_sha256"]
            ):
                raise ValueError(
                    "Completion, selection, manifest, seed or frozen-source identity differs"
                )
            item.update(
                model_ref=reference,
                checkpoint=entry["checkpoint"],
                checkpoint_sha256=entry["checkpoint_sha256"],
                completed_updates=last["completed_updates"],
                best_epoch=best["epoch"],
                last_checkpoint_sha256=sha256_file(directory / "last.pt"),
                training_source_zipapp_sha256=receipt["zipapp_sha256"],
                verified_complete=True,
            )
        except (ValueError, RuntimeError, KeyError, OSError) as exc:
            blockers.append(f"{architecture}/seed{seed}: {type(exc).__name__}: {exc}")
        runs.append(item)
    return {
        "checked_at": utc_now(),
        "status": "ready" if not blockers and len(runs) == 21 else "blocked",
        "planned_runs": 21,
        "verified_completed_runs": sum(bool(r.get("verified_complete")) for r in runs),
        "runs": runs,
        "blockers": blockers,
        "runtime_root": str(runtime),
        "registry": first["paths"]["registry"],
        "manifest": first["data"]["manifest"],
        "validation_report": first["data"]["validation_report"],
        "budget": budget,
        "budget_record_sha256": sha256_file(budget_path),
        "snapshot": str(snapshot),
    }


def _freeze_or_verify(context: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    source = _evaluator_source()
    runs = context["runs"]
    figure_protocol_path = Path("docs/design/figure_protocol.json")
    figure_plan_path = Path("docs/design/figure_plan.md")
    figure_protocol = json.loads(figure_protocol_path.read_text())
    candidate = {
        "status": "frozen",
        "freeze_id": context["budget"]["freeze_id"] + "-final-v1",
        "manifest": context["manifest"],
        "manifest_sha256": context["budget"]["manifest_sha256"],
        "architectures": context["budget"]["architectures"],
        "seeds": context["budget"]["seeds"],
        "model_ids": [r["model_ref"] for r in runs] + ["dcp_guided"],
        "independent_runs": runs,
        "checkpoint_sha256": {r["model_ref"]: r["checkpoint_sha256"] for r in runs},
        "metric_protocol": METRIC_PROTOCOL,
        "metric_protocol_sha256": json_hash(METRIC_PROTOCOL),
        "preprocessing": PREPROCESSING,
        "output_processing": OUTPUT_PROCESSING,
        "dcp_parameters": DCPParameters().to_dict(),
        "training_budget": context["budget"],
        "training_budget_record_sha256": context["budget_record_sha256"],
        "benchmark_protocol": config["benchmark"],
        "evaluation_device": config["device"],
        "inference_protocol": config["inference_protocol"],
        "statistical_protocol": STATISTICAL_PROTOCOL,
        "figure_protocol": figure_protocol,
        "figure_protocol_sha256": json_hash(figure_protocol),
        "figure_protocol_file_sha256": sha256_file(figure_protocol_path),
        "figure_plan_sha256": sha256_file(figure_plan_path),
        "evaluator_source_file_sha256": source,
        "evaluator_source_tree_sha256": json_hash(source),
        "test_access_rule": "Only created after21 verified completed formal runs; no test-driven model/budget selection",
    }
    path = Path(config["freeze_record"])
    guard_artifact_path(path)
    if path.exists():
        previous = json.loads(path.read_text())
        semantic_previous = {k: v for k, v in previous.items() if k != "frozen_at"}
        if json_hash(semantic_previous) != json_hash(candidate):
            raise ValueError(
                "Existing final freeze differs; never silently rewrite a freeze after test access"
            )
        return previous
    candidate["frozen_at"] = utc_now()
    atomic_json(path, candidate)
    return candidate


def finalize_experiments(
    snapshot: Path = DEFAULT_SNAPSHOT, execute: bool = False
) -> dict[str, Any]:
    context = inspect_finalization(snapshot)
    runtime = Path(context["runtime_root"])
    state_path = runtime / "finalization_status.json"
    atomic_json(runtime / "finalization_readiness.json", context)
    atomic_json(Path("reports/verification/finalization_readiness.json"), context)
    if not execute:
        if state_path.is_file():
            context["finalization_state"] = json.loads(state_path.read_text())
        return context
    if context["status"] != "ready":
        raise ValueError(
            f"Final evaluation blocked: {context['verified_completed_runs']}/21 verified completed runs; no SOTS inference performed"
        )
    with gpu_lease(runtime / "finalization.lock", timeout=1):
        config = load_config("configs/evaluation.yaml")
        config.update(
            manifest=context["manifest"],
            registry=context["registry"],
            validation_report=context["validation_report"],
            freeze_record=str(Path(config["freeze_record"]).resolve()),
            output_root=str(Path(config["output_root"]).resolve()),
        )
        config["benchmark"].update(
            layout="NCHW contiguous",
            cpu_threads=4,
            allow_tf32=False,
            cudnn_benchmark=False,
            cudnn_deterministic=True,
        )
        guard_artifact_path(config["output_root"])
        config["inference_protocol"] = {
            "precision": "float32",
            "amp": False,
            "allow_tf32": False,
            "cudnn_benchmark": False,
            "cudnn_deterministic": True,
            "cpu_threads": 4,
            "layout": "NCHW contiguous",
        }
        torch.set_num_threads(4)
        torch.backends.cudnn.allow_tf32 = False
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
        freeze = _freeze_or_verify(context, config)
        validate_freeze(config, freeze["model_ids"], ModelRegistry(context["registry"]))
        destination = Path(config["output_root"]) / freeze["freeze_id"]
        if state_path.is_file():
            previous = json.loads(state_path.read_text())
            if previous.get("status") == "succeeded":
                if (
                    previous.get("freeze_id") != freeze["freeze_id"]
                    or previous.get("freeze_sha256") != sha256_file(config["freeze_record"])
                    or previous.get("evaluation_directory") != str(destination)
                ):
                    raise ValueError("Successful finalizer state differs from the frozen identity")
                # Import after module initialization: the figure reader also uses
                # inspect_finalization. Its full file/coverage checks allocate no
                # model and perform no inference or new benchmark measurements.
                from .figure_sources import load_completed_figure_sources

                load_completed_figure_sources(state_path, Path(config["freeze_record"]), snapshot)
                # The published figure receipt includes this file SHA. Preserve
                # both terminal timestamps and the exact bytes after revalidation.
                return previous
        state = {
            "status": "running",
            "freeze_id": freeze["freeze_id"],
            "freeze_sha256": sha256_file(config["freeze_record"]),
            "started_at": utc_now(),
            "evaluation_directory": str(destination),
            "coverage_complete": False,
        }
        atomic_json(state_path, state)
        try:
            evaluation = evaluate_models(
                config, freeze["model_ids"], destination=destination, resume=True
            )
            statistics = aggregate_final_results(evaluation, freeze)
            benchmark_path = Path(config["output_root"]) / f"benchmark-{freeze['freeze_id']}.json"
            benchmark_ids = [r["model_ref"] for r in context["runs"] if r["seed"] == 42] + [
                "dcp_guided"
            ]
            if benchmark_path.exists():
                benchmark = json.loads(benchmark_path.read_text())
                benchmark_receipt = json.loads(
                    benchmark_path.with_suffix(".receipt.json").read_text()
                )
                if (
                    benchmark_receipt["sha256"] != sha256_file(benchmark_path)
                    or benchmark_receipt["freeze_sha256"] != state["freeze_sha256"]
                    or benchmark.get("status") != "succeeded"
                    or benchmark.get("benchmark_protocol")
                    != {**config["benchmark"], "requested_device": config["device"]}
                    or [m["model_id"] for m in benchmark["models"]] != benchmark_ids
                    or any(
                        m.get("weight_sha256") != freeze["checkpoint_sha256"].get(m["model_id"])
                        for m in benchmark["models"]
                    )
                ):
                    raise ValueError("Existing benchmark differs from frozen identities/protocol")
            else:
                torch.set_num_threads(4)
                torch.backends.cudnn.allow_tf32 = False
                torch.backends.cuda.matmul.allow_tf32 = False
                torch.backends.cudnn.benchmark = False
                torch.backends.cudnn.deterministic = True
                benchmark_models(config, benchmark_ids, destination=benchmark_path)
                atomic_json(
                    benchmark_path.with_suffix(".receipt.json"),
                    {
                        "sha256": sha256_file(benchmark_path),
                        "freeze_sha256": state["freeze_sha256"],
                        "status": "complete_benchmark",
                    },
                )
            state.update(
                status="succeeded",
                finished_at=utc_now(),
                coverage_complete=True,
                statistics=str(statistics),
                statistics_sha256=sha256_file(statistics),
                benchmark=str(benchmark_path),
                benchmark_sha256=sha256_file(benchmark_path),
                completed_model_evaluations=22,
                images_per_model=500,
            )
        except BaseException as exc:
            state.update(
                status="partial",
                coverage_complete=False,
                finished_at=utc_now(),
                error_type=type(exc).__name__,
                error=str(exc),
                recovery="Same immutable freeze; verified committed model bundles are skipped, partial metrics never counted as complete",
            )
            atomic_json(state_path, state)
            atomic_json(Path("reports/verification/finalization_status.json"), state)
            raise
        atomic_json(state_path, state)
        atomic_json(Path("reports/verification/finalization_status.json"), state)
        return state
