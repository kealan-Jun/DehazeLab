"""Publication figures from complete frozen experiments; no synthetic CLI fallback."""

import csv
import json
import math
import shutil
import tempfile
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.text import Text
from PIL import Image

from dehaze.inference import InferencePipeline, ModelRegistry
from dehaze.inference.registry import NEURAL_IDS, sha256_file
from dehaze.inference.resources import gpu_lease
from dehaze.metrics import image_metrics
from dehaze.training.runtime import atomic_json, json_hash, utc_now

from .figure_sources import DEFAULT_FREEZE, DEFAULT_STATE, load_completed_figure_sources
from .finalize import DEFAULT_SNAPSHOT
from .io import guard_artifact_path

LABELS = {
    "aod_original": "AOD original",
    "b0": "B0",
    "full": "Full",
    "without_m": "Without M",
    "without_c": "Without C",
    "without_s": "Without S",
    "dilation111": "Dilation 1/1/1",
    "dcp_guided": "DCP guided",
}
SEED_STYLE = {
    42: ("#225ea8", "o", "-"),
    123: ("#ad7a00", "s", "--"),
    2026: ("#b84f7c", "^", ":"),
}
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.labelsize": 9,
    "axes.titlesize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "figure.titlesize": 11,
    "svg.fonttype": "none",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.8,
}


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _save(fig: Any, output: Path, name: str, caption: str, evidence: list[dict[str, Any]]) -> None:
    if any(part.startswith("unit_fixture") for part in output.parts):
        title = fig._suptitle
        fig.suptitle(
            "UNIT FIXTURE | " + (title.get_text() if title is not None else name),
            fontsize=9,
            color="#983b45",
        )
    # A larger title is fine; never silently shrink ticks/legends to make them fit.
    if any(text.get_text() and text.get_fontsize() < 9 for text in fig.findobj(Text)):
        raise ValueError("Publication figures require every visible font >=9pt at nominal width")
    files = []
    for extension in ("svg", "pdf", "png"):
        path = output / f"{name}.{extension}"
        fig.savefig(path, dpi=300, facecolor="white")
        files.append(path.name)
    evidence.append(
        {
            "figure": name,
            "files": files,
            "caption": caption,
            "width_inches": 6.5,
            "minimum_font_points": 9,
            "png_dpi": 300,
        }
    )
    plt.close(fig)


def _axis(ax: Any) -> None:
    ax.grid(axis="x", color="#d9dde1", linewidth=0.6)
    ax.set_axisbelow(True)


def _curve_points(records: list[dict[str, Any]], metric: str) -> tuple[list[int], list[float]]:
    if metric == "train_mse":
        return [r["epoch"] for r in records], [r[metric] for r in records]
    selected = [r for r in records if r.get("validation") is not None]
    if any(r["validation"].get(metric) is None for r in selected):
        raise ValueError("Missing recorded validation metric; no interpolation is allowed")
    return [r["epoch"] for r in selected], [r["validation"][metric] for r in selected]


def _plot_curves(data: dict[str, Any], output: Path, evidence: list[dict[str, Any]]) -> None:
    rows = []
    for (architecture, seed), records in data["histories"].items():
        for row in records:
            validation = row.get("validation") or {}
            rows.append(
                {
                    "architecture": architecture,
                    "seed": seed,
                    "epoch": row["epoch"],
                    "train_mse": row["train_mse"],
                    "validation_psnr_db": validation.get("psnr"),
                    "validation_rgb_ssim": validation.get("ssim"),
                }
            )
    _csv(output / "curve_points.csv", rows)
    for metric, ylabel, title in (
        ("train_mse", "Training MSE (RGB [0,1] squared)", "Training loss"),
        ("psnr", "Validation PSNR (dB)", "Validation quality: PSNR"),
        ("ssim", "Validation RGB SSIM (dimensionless)", "Validation quality: RGB SSIM"),
    ):
        fig, axes = plt.subplots(4, 2, figsize=(6.5, 8.5), sharex=True, sharey=True)
        fig.subplots_adjust(left=0.12, right=0.98, top=0.86, bottom=0.13, hspace=0.47, wspace=0.25)
        all_values = []
        for index, architecture in enumerate(data["freeze"]["architectures"]):
            ax = axes.flat[index]
            seed_values, common_x = [], None
            for seed in data["freeze"]["seeds"]:
                x, y = _curve_points(data["histories"][architecture, seed], metric)
                if common_x is not None and common_x != x:
                    raise ValueError("Seed validation epochs differ; no imputed points permitted")
                common_x = x
                seed_values.append(y)
                all_values.extend(y)
                color, marker, linestyle = SEED_STYLE[seed]
                ax.plot(
                    x,
                    y,
                    color=color,
                    marker=marker,
                    markersize=2.0,
                    linewidth=0.9,
                    linestyle=linestyle,
                    label=f"seed{seed}",
                )
            values = np.asarray(seed_values)
            mean, std = values.mean(axis=0), values.std(axis=0, ddof=1)
            all_values.extend((mean - std).tolist())
            all_values.extend((mean + std).tolist())
            ax.fill_between(common_x, mean - std, mean + std, color="#525962", alpha=0.13)
            ax.plot(common_x, mean, color="#252a31", linewidth=1.2, label="mean +/- sample SD")
            ax.set_title(LABELS[architecture])
            ax.set_xlabel("Completed epoch")
            ax.set_xlim(1, 80)
            ax.set_xticks([1, 20, 40, 60, 80])
            ax.grid(color="#d9dde1", linewidth=0.6)
        axes.flat[-1].axis("off")
        if metric == "ssim":
            axes.flat[0].set_ylim(0, 1)
        elif metric == "train_mse":
            axes.flat[0].set_ylim(bottom=0)
        else:
            padding = max(np.ptp(all_values) * 0.05, 0.2)
            axes.flat[0].set_ylim(min(all_values) - padding, max(all_values) + padding)
        fig.supylabel(ylabel, x=0.01, fontsize=9)
        fig.suptitle(title)
        handles, labels = axes.flat[0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.966), ncol=2)
        fig.text(
            0.12,
            0.025,
            "Three independent training seeds; band = sample SD (ddof=1), not CI.\n"
            "Recorded points only; shared scales; no smoothing or filled validation epochs.",
            fontsize=9,
        )
        _save(
            fig,
            output,
            f"curves_{metric}",
            "Complete80 epochs from frozen run histories; validation only at actually recorded epochs. "
            "Three seed lines and descriptive mean +/- sample standard deviation, ddof=1.",
            evidence,
        )


def _quality_plot(
    data: dict[str, Any],
    methods: list[str],
    output: Path,
    name: str,
    evidence: list[dict[str, Any]],
) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 4.3), sharey=True)
    fig.subplots_adjust(left=0.21, right=0.98, top=0.82, bottom=0.24, wspace=0.25)
    for ax, metric, xlabel in zip(
        axes,
        ("psnr", "ssim"),
        ("Mean per-image PSNR (dB)", "RGB SSIM (dimensionless)"),
        strict=True,
    ):
        for index, architecture in enumerate(methods):
            point = data["quality_points"][architecture][metric]
            for seed_index, seed in enumerate(
                data["freeze"]["seeds"] if architecture != "dcp_guided" else []
            ):
                color, marker, _ = SEED_STYLE[seed]
                ax.scatter(
                    point["values_by_seed_order"][seed_index],
                    index + (seed_index - 1) * 0.12,
                    color=color,
                    marker=marker,
                    s=22,
                    label=f"seed{seed}" if index == 0 else None,
                )
            if point["std_ddof1"] is None:
                ax.scatter(point["mean"], index, color="#252a31", marker="D", s=25)
            else:
                ax.errorbar(
                    point["mean"],
                    index,
                    xerr=point["std_ddof1"],
                    fmt="D",
                    markersize=4,
                    capsize=3,
                    color="#252a31",
                    linewidth=1.1,
                )
        ax.set_xlabel(xlabel)
        _axis(ax)
        ax.set_yticks(range(len(methods)), [LABELS[m] for m in methods])
    axes[0].invert_yaxis()
    fig.suptitle(
        "Complete SOTS-Indoor quality"
        if name == "quality_all"
        else "Controlled architecture comparisons"
    )
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.6, 0.93), ncol=3)
    fig.text(
        0.02,
        0.025,
        "500 images/run; dots = three seeds; diamond = mean +/- sample SD, ddof=1.\n"
        "DCP evaluated once; no seed interval. Position axes use the displayed ranges.",
        fontsize=9,
    )
    _save(
        fig,
        output,
        name,
        "Per-run500 means, then three-seed mean and sample SD; all seed points retained. "
        "Error bars describe between-training-seed spread, not confidence or significance.",
        evidence,
    )


def _delta_plot(data: dict[str, Any], output: Path, evidence: list[dict[str, Any]]) -> None:
    methods = [
        "b0",
        "without_m",
        "without_c",
        "without_s",
        "dilation111",
        "aod_original",
        "dcp_guided",
    ]
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 4.3), sharey=True)
    fig.subplots_adjust(left=0.21, right=0.98, top=0.82, bottom=0.22, wspace=0.25)
    rows = []
    for ax, metric, xlabel in zip(
        axes, ("psnr", "ssim"), ("Paired PSNR delta (dB)", "Paired RGB SSIM delta"), strict=True
    ):
        for index, method in enumerate(methods):
            full = data["quality_points"]["full"][metric]["values_by_seed_order"]
            other = data["quality_points"][method][metric]
            values = np.asarray(full) - np.asarray(
                other["values_by_seed_order"] if method != "dcp_guided" else [other["mean"]] * 3
            )
            for j, seed in enumerate(data["freeze"]["seeds"]):
                color, marker, _ = SEED_STYLE[seed]
                ax.scatter(
                    values[j],
                    index + (j - 1) * 0.12,
                    color=color,
                    marker=marker,
                    s=22,
                    label=f"seed{seed}" if index == 0 else None,
                )
                rows.append(
                    {
                        "contrast": f"full-minus-{method}",
                        "seed": seed,
                        "metric": metric,
                        "paired_mean_delta": float(values[j]),
                        "images": 500,
                    }
                )
            ax.errorbar(
                values.mean(),
                index,
                xerr=values.std(ddof=1),
                fmt="D",
                color="#252a31",
                capsize=3,
                markersize=4,
                linewidth=1.1,
            )
        ax.axvline(0, color="#737b86", linewidth=0.8)
        ax.set_yticks(range(len(methods)), [LABELS[m] for m in methods])
        ax.set_xlabel(xlabel)
        _axis(ax)
    axes[0].invert_yaxis()
    fig.suptitle("Full minus matched comparator")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.6, 0.93), ncol=3)
    fig.text(
        0.02,
        0.025,
        "Same seed and sample_id paired over500 images; DCP is one fixed comparator.\n"
        "Three seed points; mean +/- sample SD, ddof=1; zero retained, no significance claim.",
        fontsize=9,
    )
    _csv(output / "paired_seed_delta_points.csv", rows)
    _save(
        fig,
        output,
        "paired_deltas",
        "Full-minus-comparator paired deltas; seed spread, not independent1500-image inference. "
        "50 original RGB-content groups are not verified rooms.",
        evidence,
    )


def _cost_plot(data: dict[str, Any], output: Path, evidence: list[dict[str, Any]]) -> None:
    neural = [r for r in data["benchmark"]["models"] if r["model_id"] != "dcp_guided"]
    dcp = next(r for r in data["benchmark"]["models"] if r["model_id"] == "dcp_guided")
    methods = [r["model_id"].split("@", 1)[0] for r in neural]
    fig, axes = plt.subplots(2, 2, figsize=(6.5, 6.5))
    fig.subplots_adjust(left=0.19, right=0.98, top=0.90, bottom=0.22, hspace=0.36, wspace=0.8)
    for ax, field, scale, xlabel in zip(
        axes.flat,
        ("parameters", "convolution_macs", "mean_seconds", "peak_allocated_cuda_bytes"),
        (1e3, 1e9, 0.001, 2**20),
        (
            "Parameters (thousands)",
            "Conv2d MAC (billions)",
            "Warmed forward latency (ms)",
            "Peak CUDA allocated (MiB)",
        ),
        strict=True,
    ):
        values = [float(r[field]) / scale for r in neural]
        if field == "mean_seconds":
            for index, row in enumerate(neural):
                measured = np.asarray(row["latencies_seconds"]) / scale
                ax.scatter(
                    measured,
                    index + np.linspace(-0.13, 0.13, len(measured)),
                    s=3,
                    color="#225ea8",
                    alpha=0.35,
                )
                ax.errorbar(
                    values[index],
                    index,
                    xerr=measured.std(ddof=1),
                    fmt="D",
                    markersize=4,
                    color="#252a31",
                    capsize=3,
                )
        else:
            ax.barh(range(len(neural)), values, height=0.65, color="#225ea8")
        ax.set_yticks(range(len(methods)), [LABELS[m] for m in methods])
        ax.invert_yaxis()
        ax.set_xlabel(xlabel)
        ax.set_xlim(left=0)
        _axis(ax)
    fig.suptitle("Neural cost: seed42, float32, 1 x 3 x 512 x 512")
    fig.text(
        0.19,
        0.93,
        f"Recorded GPU: {data['benchmark'].get('gpu', 'unit_fixture')}; device={neural[0]['device']}",
        fontsize=9,
    )
    fig.text(
        0.02,
        0.04,
        "Same recorded GPU; NCHW contiguous; AMP/TF32 off;20 warmups,100 timed repeats.\n"
        "Timing dots are repeats; interval = timing sample SD, not seed SD or CI.\n"
        "MAC excludes pooling/activation/resize/restoration; CUDA allocated is not total GPU use.\n"
        "DCP CPU timing is exported separately; CPU and GPU are not a same-device ranking.",
        fontsize=9,
    )
    _save(
        fig,
        output,
        "cost_neural",
        "Observed seed42 cost under frozen layout/device/precision. "
        "Per-repeat timing variation is distinct from training-seed variation.",
        evidence,
    )
    fig, ax = plt.subplots(figsize=(6.5, 2.1))
    fig.subplots_adjust(left=0.17, right=0.98, top=0.78, bottom=0.4)
    classical_values = np.asarray(dcp["latencies_seconds"]) * 1000
    ax.scatter(
        classical_values, np.linspace(-0.1, 0.1, len(classical_values)), color="#225ea8", s=8
    )
    ax.errorbar(
        classical_values.mean(),
        0,
        xerr=classical_values.std(ddof=1),
        fmt="D",
        capsize=4,
        color="#252a31",
    )
    ax.set_yticks([0], ["DCP CPU"])
    ax.set_xlabel("CPU DCP guided latency (ms)")
    ax.set_xlim(left=0)
    _axis(ax)
    fig.suptitle("Classical timing: CPU, HWC RGB, 512 x 512")
    fig.text(
        0.02,
        0.025,
        "100 actual timing points; mean +/- timing sample SD;20 warmups.\n"
        "One fixed classical method; no neural CUDA memory or Conv2d MAC assigned.",
        fontsize=9,
    )
    _save(
        fig,
        output,
        "cost_dcp_cpu",
        "Actual CPU classical cost, separate from neural GPU comparisons.",
        evidence,
    )
    flat, repeats = [], []
    for row in data["benchmark"]["models"]:
        flat.append(
            {
                k: row[k]
                for k in (
                    "model_id",
                    "run_id",
                    "weight_sha256",
                    "device",
                    "precision",
                    "layout",
                    "parameters",
                    "convolution_macs",
                    "convolution_flops",
                    "mean_seconds",
                    "median_seconds",
                    "p95_seconds",
                    "throughput_images_per_second",
                    "peak_allocated_cuda_bytes",
                )
            }
        )
        for index, latency in enumerate(row["latencies_seconds"]):
            repeats.append(
                {
                    "model_id": row["model_id"],
                    "repeat_index": index + 1,
                    "latency_seconds": latency,
                    "device": row["device"],
                }
            )
    _csv(output / "benchmark_summary.csv", flat)
    _csv(output / "benchmark_repeat_points.csv", repeats)
    atomic_json(
        output / "cost_environment.json",
        {k: v for k, v in data["benchmark"].items() if k != "models"},
    )


def render_numeric_figures(data: dict[str, Any], output: Path) -> list[dict[str, Any]]:
    """Renderer only: the CLI must first obtain the strict completed-source context."""
    evidence: list[dict[str, Any]] = []
    with plt.rc_context(STYLE):
        _plot_curves(data, output, evidence)
        _quality_plot(data, [*NEURAL_IDS, "dcp_guided"], output, "quality_all", evidence)
        _quality_plot(
            data,
            ["full", "without_m", "without_c", "without_s", "dilation111", "b0"],
            output,
            "ablation",
            evidence,
        )
        _delta_plot(data, output, evidence)
        _cost_plot(data, output, evidence)
    rows, means = [], []
    for architecture, metrics in data["quality_points"].items():
        for index, seed in enumerate(
            data["freeze"]["seeds"] if architecture != "dcp_guided" else [None]
        ):
            rows.append(
                {
                    "architecture": architecture,
                    "seed": seed,
                    "images": 500,
                    **{
                        m: values["values_by_seed_order"][index]
                        if seed is not None
                        else values["mean"]
                        for m, values in metrics.items()
                    },
                }
            )
        means.append(
            {
                "architecture": architecture,
                "independent_training_runs": 3 if architecture != "dcp_guided" else 0,
                "evaluation_runs": 3 if architecture != "dcp_guided" else 1,
                **{
                    f"{m}_{field}": values[field]
                    for m, values in metrics.items()
                    for field in ("mean", "std_ddof1")
                },
            }
        )
    _csv(output / "quality_seed_points.csv", rows)
    _csv(output / "quality_summary.csv", means)
    return evidence


def crop_box(width: int, height: int, normalized: list[float]) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = normalized
    box = (
        math.floor(x0 * width),
        math.floor(y0 * height),
        math.floor(x1 * width),
        math.floor(y1 * height),
    )
    if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
        raise ValueError("Shared crop is outside the full RGB image")
    return box


def select_qualitative(data: dict[str, Any]) -> list[dict[str, Any]]:
    aliases = {
        (r["architecture"], r["seed"]): r["model_ref"] for r in data["freeze"]["independent_runs"]
    }
    scores = {
        sample: float(
            np.mean(
                [
                    data["scores"][aliases["full", seed]][sample]["psnr"]
                    - data["scores"][aliases["b0", seed]][sample]["psnr"]
                    for seed in data["freeze"]["seeds"]
                ]
            )
        )
        for sample in data["manifest"]
    }
    ordered = sorted(scores, key=lambda sid: (scores[sid], sid))
    chosen = {
        "ordinary": ordered[(len(ordered) - 1) // 2],
        "best": sorted(scores, key=lambda sid: (-scores[sid], sid))[0],
        "worst": ordered[0],
    }
    result = []
    for role, sid in chosen.items():
        row = data["manifest"][sid]
        result.append(
            {
                "role": role,
                "sample_id": sid,
                "group_id": row["group_id"],
                "clean_id": row["clean_id"],
                "selection_mean_seed_psnr_delta_db": scores[sid],
                "display_seed": 42,
                "crop_xyxy_pixels": crop_box(
                    row["width"], row["height"], data["figure_protocol"]["crop"]["xyxy_normalized"]
                ),
                "width": row["width"],
                "height": row["height"],
                "duplicates_another_selection": list(chosen.values()).count(sid) > 1,
            }
        )
    return result


def _rgb_grid(
    images: dict[str, Any], output: Path, name: str, title: str, evidence: list[dict[str, Any]]
) -> None:
    fig, axes = plt.subplots(2, 5, figsize=(6.5, 3.3))
    fig.subplots_adjust(left=0.015, right=0.985, bottom=0.08, top=0.80, hspace=0.18, wspace=0.06)
    for ax, (label, pixels) in zip(axes.flat, images.items(), strict=True):
        ax.imshow(pixels, interpolation="nearest", vmin=0, vmax=1)
        ax.set_title(label, fontsize=9)
        ax.axis("off")
    fig.suptitle(title)
    fig.text(
        0.02,
        0.025,
        "Actual seed42 frozen identities; shared RGB processing and region; no extra image enhancement.",
        fontsize=9,
    )
    _save(
        fig,
        output,
        name,
        "Seed42 single-model images; selection score averages three paired seed deltas, "
        "but displayed images are neither an ensemble nor a mean model.",
        evidence,
    )


def _error_grid(
    errors: dict[str, Any], output: Path, name: str, title: str, evidence: list[dict[str, Any]]
) -> None:
    fig, axes = plt.subplots(2, 4, figsize=(6.5, 3.7))
    fig.subplots_adjust(left=0.01, right=0.86, bottom=0.13, top=0.81, hspace=0.15, wspace=0.07)
    artist = None
    for ax, (label, error) in zip(axes.flat, errors.items(), strict=True):
        artist = ax.imshow(error, cmap="viridis", vmin=0, vmax=1, interpolation="nearest")
        ax.set_title(label, fontsize=9)
        ax.axis("off")
    color_axis = fig.add_axes((0.90, 0.25, 0.02, 0.42))
    if artist is None:
        raise ValueError("An error figure requires actual image maps")
    fig.colorbar(artist, cax=color_axis).set_label("Mean absolute RGB error [0,1]", fontsize=9)
    fig.suptitle(title)
    fig.text(
        0.02,
        0.025,
        "Shared fixed color scale0..1 for all methods/cases; float predictions before PNG quantization.\n"
        "Original groups are clear RGB-content identities, not verified rooms.",
        fontsize=9,
    )
    _save(
        fig,
        output,
        name,
        "Fixed-scale mean absolute RGB-channel error, not a PSNR/SSIM map; identical crop coordinates.",
        evidence,
    )


def render_qualitative_figures(data: dict[str, Any], output: Path) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    cases = select_qualitative(data)
    aliases = {
        r["architecture"]: r["model_ref"]
        for r in data["freeze"]["independent_runs"]
        if r["seed"] == 42
    }
    aliases["dcp_guided"] = "dcp_guided"
    pipeline = InferencePipeline(
        ModelRegistry(data["context"]["registry"]), data["freeze"]["evaluation_device"]
    )
    with plt.rc_context(STYLE):
        for case in cases:
            row = data["manifest"][case["sample_id"]]
            for kind in ("hazy", "clear"):
                path = guard_artifact_path(row[f"{kind}_path"])
                if sha256_file(path) != row[f"{kind}_sha256"]:
                    raise ValueError("Qualitative original/reference bytes differ from manifest")
                data["sources"][str(path)] = sha256_file(path)
            directory = output / case["role"]
            directory.mkdir()
            with Image.open(row["clear_path"]) as reference_file:
                reference = np.asarray(reference_file.convert("RGB"), dtype=np.float32) / 255.0
            with Image.open(row["hazy_path"]) as source:
                hazy = np.asarray(source.convert("RGB"), dtype=np.float32) / 255.0
                images = {"Hazy": hazy, "Reference": reference}
                identities, errors = {}, {}
                for architecture in data["figure_protocol"]["qualitative_selection"][
                    "display_methods"
                ]:
                    model_ref = aliases[architecture]
                    prediction, metadata = pipeline.predict_array(model_ref, source)
                    if prediction.shape != reference.shape:
                        raise ValueError(
                            "Qualitative predictions must preserve exact original coordinates"
                        )
                    observed = image_metrics(prediction, reference)
                    recorded = data["scores"][model_ref][case["sample_id"]]
                    if any(
                        not np.isclose(
                            observed[m], recorded[m], rtol=0, atol=1e-5 if m == "psnr" else 1e-6
                        )
                        for m in ("psnr", "ssim")
                    ):
                        raise ValueError(
                            "Reproduced qualitative prediction differs from frozen per-image metrics"
                        )
                    images[LABELS[architecture]] = prediction
                    errors[LABELS[architecture]] = np.abs(
                        prediction.astype(np.float64) - reference
                    ).mean(axis=2)
                    identities[architecture] = {
                        "model_ref": model_ref,
                        "run_id": metadata["run_id"],
                        "weight_sha256": metadata["weight_sha256"],
                        "observed_metrics": observed,
                    }
            for label, pixels in images.items():
                stem = json_hash(label)[:12]
                np.save(directory / f"{stem}.npy", pixels.astype(np.float32), allow_pickle=False)
                Image.fromarray(np.rint(np.clip(pixels, 0, 1) * 255).astype(np.uint8)).save(
                    directory / f"{stem}.png"
                )
            case["displayed_identities"] = identities
            case["rgb_files"] = {
                label: f"{case['role']}/{json_hash(label)[:12]}.png" for label in images
            }
            x0, y0, x1, y1 = case["crop_xyxy_pixels"]
            title = f"{case['role'].title()} paired delta case | displayed seed42"
            _rgb_grid(images, output, f"qualitative_{case['role']}_full", title, evidence)
            cropped = {label: pixels[y0:y1, x0:x1] for label, pixels in images.items()}
            _rgb_grid(
                cropped,
                output,
                f"qualitative_{case['role']}_crop",
                title + " | fixed central crop",
                evidence,
            )
            cropped_errors = {label: pixels[y0:y1, x0:x1] for label, pixels in errors.items()}
            _error_grid(
                cropped_errors,
                output,
                f"qualitative_{case['role']}_error",
                title + " | absolute RGB error",
                evidence,
            )
    atomic_json(
        output / "selection.json",
        {
            "protocol": data["figure_protocol"],
            "cases": cases,
            "inference_protocol": data["freeze"]["inference_protocol"],
            "selection_is_not_representative_sampling": True,
        },
    )
    return evidence


def plot_experiments(
    *,
    state_path: Path = DEFAULT_STATE,
    freeze_path: Path = DEFAULT_FREEZE,
    snapshot: Path = DEFAULT_SNAPSHOT,
    output_root: Path = Path("reports/figures/final"),
    execute: bool = False,
    qualitative: bool = False,
) -> dict[str, Any]:
    try:
        data = load_completed_figure_sources(state_path, freeze_path, snapshot)
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        if execute:
            raise ValueError(
                f"Final figures blocked; no figure or qualitative prediction generated: {exc}"
            ) from exc
        return {"status": "blocked", "reason": str(exc), "formal_figures_generated": False}
    if not execute:
        return {
            "status": "ready",
            "freeze_id": data["freeze"]["freeze_id"],
            "identities": 22,
            "images_per_identity": 500,
            "formal_figures_generated": False,
        }
    mode = "qualitative" if qualitative else "quantitative"
    renderer_files = [
        Path(p)
        for p in (
            "src/dehaze/evaluation/figure_sources.py",
            "src/dehaze/evaluation/plots.py",
            "scripts/plot_experiments.py",
        )
    ]
    renderer_sha = {str(p.resolve()): sha256_file(p) for p in renderer_files}
    fingerprint = json_hash(
        {
            "source_sha256": data["sources"],
            "renderer_sha256": renderer_sha,
            "mode": mode,
            "figure_protocol": data["figure_protocol"],
        }
    )
    destination = guard_artifact_path(output_root / data["freeze"]["freeze_id"] / mode)
    # This is a separate local publication lock, never a NAS or training lock.
    with gpu_lease(DEFAULT_STATE.parent / "figure_export.lock", timeout=1):
        if destination.exists():
            receipt = json.loads((guard_artifact_path(destination / "receipt.json")).read_text())
            if receipt["input_sha256"] != fingerprint:
                raise ValueError(
                    "Existing final figure bundle differs; never silently overwrite it"
                )
            for path, checksum in receipt["source_file_sha256"].items():
                if sha256_file(guard_artifact_path(path)) != checksum:
                    raise ValueError("Existing figure source changed")
            for path, checksum in receipt["output_file_sha256"].items():
                if (
                    Path(path).is_absolute()
                    or ".." in Path(path).parts
                    or sha256_file(guard_artifact_path(destination / path)) != checksum
                ):
                    raise ValueError("Published figure changed or receipt path is invalid")
            return {"status": "skip_verified", "directory": str(destination), "mode": mode}
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".figures-partial-", dir=destination.parent))
        try:
            evidence = (
                render_qualitative_figures(data, temporary)
                if qualitative
                else render_numeric_figures(data, temporary)
            )
            atomic_json(
                temporary / "figure_index.json",
                {
                    "status": "succeeded",
                    "freeze_id": data["freeze"]["freeze_id"],
                    "mode": mode,
                    "created_at": utc_now(),
                    "figures": evidence,
                    "figure_protocol": data["figure_protocol"],
                    "source_kind": "formal_final",
                },
            )
            outputs = {
                str(p.relative_to(temporary)): sha256_file(p)
                for p in temporary.rglob("*")
                if p.is_file()
            }
            atomic_json(
                temporary / "receipt.json",
                {
                    "input_sha256": fingerprint,
                    "source_file_sha256": data["sources"],
                    "renderer_source_sha256": renderer_sha,
                    "output_file_sha256": outputs,
                    "status": "complete_figures",
                    "mode": mode,
                },
            )
            guard_artifact_path(destination)
            temporary.rename(destination)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    return {
        "status": "succeeded",
        "directory": str(destination),
        "mode": mode,
        "figures": len(evidence),
    }
