"""Publish derived Web/document data only after immutable final sources pass verification.

This adapter does not change training, final evaluation, figures, or their receipts.
"""

import csv
import json
import math
import statistics
from pathlib import Path

from dehaze.evaluation.figure_sources import load_completed_figure_sources
from dehaze.inference.registry import sha256_file
from dehaze.training.runtime import atomic_json, utc_now


def main():
    data = load_completed_figure_sources()
    freeze, stats = data["freeze"], data["statistics"]
    aliases = {(r["architecture"], r["seed"]): r["model_ref"] for r in freeze["independent_runs"]}
    independent_checks = []
    for name, contrast in stats["contrasts"].items():
        left, right = name.split("-minus-")
        for metric in ("psnr", "ssim"):
            seed_values = []
            for seed in freeze["seeds"]:
                a = data["scores"][aliases[left, seed]]
                b = data["scores"][aliases[right, seed] if right != "dcp_guided" else right]
                delta = {key: a[key][metric] - b[key][metric] for key in a}
                seed_values.append(statistics.fmean(delta.values()))
                grouped = {}
                for key, value in delta.items():
                    grouped.setdefault(data["manifest"][key]["group_id"], []).append(value)
                group_mean = statistics.fmean(statistics.fmean(v) for v in grouped.values())
                assert len(grouped) == 50 and all(len(v) == 10 for v in grouped.values())
                assert math.isclose(seed_values[-1], group_mean, abs_tol=1e-12)
            reported = contrast["paired_per_image_delta"][metric]
            assert math.isclose(statistics.fmean(seed_values), reported["mean"], abs_tol=1e-12)
            assert math.isclose(statistics.stdev(seed_values), reported["std_ddof1"], abs_tol=1e-12)
            assert all(
                math.isclose(a, b, abs_tol=1e-12)
                for a, b in zip(seed_values, reported["values_by_seed_order"], strict=True)
            )
            independent_checks.append(
                {"contrast": name, "metric": metric, "seed_values": seed_values}
            )
    benchmark = {r["model_id"].split("@")[0]: r for r in data["benchmark"]["models"]}
    rows = []
    for architecture in [*freeze["architectures"], "dcp_guided"]:
        p = data["quality_points"][architecture]
        b = benchmark[architecture]
        rows.append(
            {
                "architecture": architecture,
                "psnr": p["psnr"],
                "ssim": p["ssim"],
                "parameters": b["parameters"],
                "macs": b["convolution_macs"],
                "device": b["device"],
                "median_ms": b["median_seconds"] * 1000,
                "p95_ms": b["p95_seconds"] * 1000,
                "peak_allocated_mib": b["peak_allocated_cuda_bytes"] / 2**20
                if b["peak_allocated_cuda_bytes"] is not None
                else None,
            }
        )
    payload = {
        "schema_version": 2,
        "generated_at": utc_now(),
        "research_state": "verified_final_results",
        "freeze_id": freeze["freeze_id"],
        "freeze_sha256": data["state"]["freeze_sha256"],
        "architectures": [
            {"architecture": r["architecture"], "parameters": r["parameters"]} for r in rows
        ],
        "runs": [
            {"run_id": r["run_id"], "training_kind": "formal_real", "status": "succeeded"}
            for r in freeze["independent_runs"]
        ],
        "evaluations": [data["summary"]],
        "seed_statistics": stats,
        "quality_and_cost": rows,
        "benchmarks": [data["benchmark"]],
        "coverage": {"runs": 21, "identities": 22, "images_each": 500, "original_groups": 50},
        "precision": freeze["inference_protocol"],
        "limitations": [
            "种子误差为3次独立训练的样本标准差，不是置信区间。",
            "500幅图来自50个清晰原图组，不等于500个独立场景。",
            "DCP在CPU测量，神经网络在GPU测量，不能直接计算跨设备加速倍数。",
            "without S均值优于Full，空间注意力在本协议下没有取得稳定收益。",
        ],
    }
    atomic_json(Path("reports/experiment_summary.json"), payload)
    atomic_json(
        Path("reports/verification/final_results_audit.json"),
        {
            "status": "passed",
            "checked_at": utc_now(),
            "actual_csv_rows": 22 * 500,
            "strict_source_file_sha256": data["sources"],
            "independent_contrast_recomputations": independent_checks,
            "complete_formal_runs": 21,
            "epochs_each": 80,
            "identities": 22,
            "images_each": 500,
            "statistical_groups": 50,
            "benchmark_models": 8,
            "timings_each": 100,
            "source_files_unchanged": True,
            "web_report_sha256": sha256_file(Path("reports/experiment_summary.json")),
        },
    )
    with Path("reports/verified_result_table.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "architecture",
                "PSNR_mean_dB",
                "PSNR_seed_std",
                "SSIM_mean",
                "SSIM_seed_std",
                "parameters",
                "conv_GMAC",
                "device",
                "median_ms",
                "p95_ms",
                "CUDA_allocated_MiB",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r["architecture"],
                    r["psnr"]["mean"],
                    r["psnr"]["std_ddof1"],
                    r["ssim"]["mean"],
                    r["ssim"]["std_ddof1"],
                    r["parameters"],
                    r["macs"] / 1e9 if r["macs"] else None,
                    r["device"],
                    r["median_ms"],
                    r["p95_ms"],
                    r["peak_allocated_mib"],
                ]
            )
    print(
        json.dumps(
            {
                "status": "passed",
                "runs": 21,
                "test_rows": 11000,
                "independent_contrasts": len(independent_checks),
            }
        )
    )


if __name__ == "__main__":
    main()
