"""Generate plots only from actual run histories and successful evaluation records."""

import csv
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from dehaze.inference import ModelRegistry
from dehaze.models import MODEL_NAMES, create_model
from dehaze.training.runtime import atomic_json, utc_now

from .io import guard_artifact_path


def build_reports(
    run_root: str | Path,
    output_root: str | Path = "reports",
    registry_path: str | Path = "reports/model_registry.json",
) -> Path:
    output = guard_artifact_path(output_root)
    run_root = guard_artifact_path(run_root)
    output.mkdir(parents=True, exist_ok=True)
    figures = output / "figures"
    figures.mkdir(exist_ok=True)
    architectures = [
        {
            "architecture": name,
            "parameters": sum(p.numel() for p in create_model(name).parameters()),
        }
        for name in MODEL_NAMES
    ]
    with (output / "model_parameters.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["architecture", "parameters"])
        writer.writeheader()
        writer.writerows(architectures)
    runs: list[dict[str, Any]] = []
    training_curves: list[dict[str, Any]] = []
    evidence = []
    for directory in sorted(Path(run_root).glob("*")):
        status_file, history_file = directory / "status.json", directory / "history.jsonl"
        if not status_file.is_file():
            continue
        guard_artifact_path(status_file)
        status = json.loads(status_file.read_text(encoding="utf-8"))
        runs.append(status)
        curve = {
            "run_id": status["run_id"],
            "training_kind": status.get("training_kind"),
            "status": status.get("status"),
            "records": [],
        }
        training_curves.append(curve)
        if not history_file.is_file():
            continue
        guard_artifact_path(history_file)
        records = [
            json.loads(line)
            for line in history_file.read_text(encoding="utf-8").splitlines()
            if line
        ]
        if not records:
            continue
        curve["records"] = [
            {
                "epoch": row["epoch"],
                "train_mse": row["train_mse"],
                "validation": row.get("validation"),
            }
            for row in records
        ]
        formal = status.get("training_kind") == "formal_real"
        fig, axes = plt.subplots(1, 3, figsize=(12, 3.5), constrained_layout=True)
        axes[0].plot(
            [r["epoch"] for r in records], [r["train_mse"] for r in records], color="#2563eb"
        )
        axes[0].set_ylabel("Training MSE")
        validated = [r for r in records if r["validation"]]
        axes[1].plot(
            [r["epoch"] for r in validated],
            [r["validation"]["psnr"] for r in validated],
            color="#0d9488",
        )
        axes[1].set_ylabel("Validation PSNR (dB)")
        ssim_records = [r for r in validated if r["validation"].get("ssim") is not None]
        axes[2].plot(
            [r["epoch"] for r in ssim_records],
            [r["validation"]["ssim"] for r in ssim_records],
            color="#7c3aed",
        )
        axes[2].set_ylabel("Validation RGB SSIM")
        for ax in axes:
            ax.set_xlabel("Completed epoch")
            ax.grid(alpha=0.2)
        fig.suptitle(
            directory.name + ("" if formal else " | SMOKE ONLY: no research conclusion"), fontsize=9
        )
        figure_path = figures / f"{directory.name}_curves.svg"
        fig.savefig(figure_path)
        fig.savefig(figure_path.with_suffix(".png"), dpi=300)
        plt.close(fig)
        evidence.append(
            {
                "artifact": str(figure_path),
                "source": str(history_file.resolve()),
                "kind": "formal_curve" if formal else "smoke_curve",
                "run_id": status["run_id"],
                "command": "python scripts/build_reports.py",
            }
        )
    evaluation_summaries = []
    for summary_path in sorted((output / "evaluation").glob("*/summary.json")):
        guard_artifact_path(summary_path)
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if summary.get("status") != "succeeded":
            continue
        evaluation_summaries.append({"path": str(summary_path), **summary})
        # Publication-quality final comparisons belong to the strict21/500 figure entry.
        # This monitor remains useful for histories and explicitly labelled validation QA.
        if summary.get("kind") == "final_sots":
            continue
        models = summary["models"]
        labels = list(models)
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
        for ax, field, ylabel in zip(
            axes,
            ("mean_per_image_psnr", "mean_per_image_ssim"),
            ("Mean per-image PSNR (dB)", "Mean per-image RGB SSIM"),
            strict=True,
        ):
            ax.bar(labels, [models[name][field] for name in labels], color="#2563eb")
            ax.set_ylabel(ylabel)
            ax.tick_params(axis="x", rotation=35)
            ax.grid(axis="y", alpha=0.2)
        fig.suptitle(summary["evaluation_id"] + " | VALIDATION ONLY; not final quality")
        path = figures / f"{summary['evaluation_id']}_validation_quality.svg"
        fig.savefig(path)
        fig.savefig(path.with_suffix(".png"), dpi=300)
        plt.close(fig)
        evidence.append(
            {
                "artifact": str(path),
                "source": str(summary_path.resolve()),
                "kind": summary.get("kind"),
                "run_id": ";".join(models[name]["run_id"] for name in labels),
                "command": "python scripts/build_reports.py",
            }
        )
    benchmarks = []
    for benchmark_path in sorted((output / "evaluation").glob("benchmark-*.json")):
        guard_artifact_path(benchmark_path)
        benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
        if benchmark.get("status") == "succeeded":
            benchmarks.append({"path": str(benchmark_path), **benchmark})
    payload = {
        "schema_version": 1,
        "generated_at": utc_now(),
        "models": ModelRegistry(registry_path).list_models(),
        "architectures": architectures,
        "runs": runs,
        "training_curves": training_curves,
        "final_figures_command": "python scripts/plot_experiments.py --execute",
        "evaluations": evaluation_summaries,
        "benchmarks": benchmarks,
        "research_state": "formal_results_available"
        if evaluation_summaries
        else "formal_results_pending",
        "seed_statistics": "pending until at least three independently trained registered runs are evaluated",
        "strengthened_experiment": "completed"
        if any(
            r.get("run_id", "").startswith("dilation111-")
            and r.get("status") == "succeeded"
            and r.get("training_kind") == "formal_real"
            for r in runs
        )
        else "pending",
    }
    atomic_json(output / "experiment_summary.json", payload)
    with (output / "generated_evidence.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["artifact", "source", "kind", "run_id", "command"]
        )
        writer.writeheader()
        writer.writerows(evidence)
    return output / "experiment_summary.json"
