"""Descriptive training-seed and paired original-image-group summaries."""

import csv
import json
import math
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from dehaze.data.dataset import load_manifest
from dehaze.inference.registry import sha256_file
from dehaze.training.runtime import atomic_json, json_hash

from .io import guard_artifact_path

CONTRASTS = [
    ("full", right)
    for right in (
        "aod_original",
        "b0",
        "without_m",
        "without_c",
        "without_s",
        "dilation111",
        "dcp_guided",
    )
]
CONTRASTS += [("b0", "aod_original")]
STATISTICAL_PROTOCOL = {
    "training_seeds": [42, 123, 2026],
    "seed_standard_deviation_ddof": 1,
    "seed_aggregation": "per-run complete500 mean first, then mean and sample std across three independent training seeds",
    "image_pairing": "same seed and exact sample_id; DCP evaluated once and reused as a fixed comparator",
    "original_group": "manifest clean_id/group_id based on decoded RGB original identity; not verified room/scene identity",
    "group_aggregation": "mean of ten hazy variants per original, then equal-weight mean over fifty original groups",
    "independence_limit": "neither1500 seed-image rows nor50groups×3seeds are claimed independent; no scene-independence or significance inference",
    "contrast_order": CONTRASTS,
    "psnr_delta_unit": "dB",
    "ssim_delta_unit": "dimensionless",
}


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())


def _mean_std(values: list[float]) -> dict[str, Any]:
    return {
        "mean": float(np.mean(values)),
        "std_ddof1": float(np.std(values, ddof=1)),
        "values_by_seed_order": values,
        "independent_training_runs": len(values),
    }


def aggregate_final_results(evaluation: Path, freeze: dict[str, Any]) -> Path:
    guard_artifact_path(evaluation)
    result = json.loads((evaluation / "summary.json").read_text())
    expected = set(freeze["model_ids"])
    if (
        result.get("status") != "succeeded"
        or not result.get("coverage_complete")
        or set(result["models"]) != expected
    ):
        raise ValueError("Partial model coverage cannot be aggregated as complete final results")
    manifest = [r for r in load_manifest(freeze["manifest"]) if r["split"] == "test"]
    source = {r["sample_id"]: r for r in manifest}
    groups: dict[str, list[str]] = defaultdict(list)
    for sample in manifest:
        groups[sample["group_id"]].append(sample["sample_id"])
    if len(source) != 500 or len(groups) != 50 or any(len(ids) != 10 for ids in groups.values()):
        raise ValueError("Frozen SOTS statistics require500 samples in50 original groups of10")
    aliases = {(r["architecture"], r["seed"]): r["model_ref"] for r in freeze["independent_runs"]}
    scores: dict[str, dict[str, dict[str, float]]] = {}
    input_hashes = {}
    for alias, summary in result["models"].items():
        path = Path(summary["per_image_csv"])
        guard_artifact_path(path)
        if sha256_file(path) != summary["per_image_csv_sha256"]:
            raise ValueError(f"Per-image metric CSV changed before aggregation: {alias}")
        input_hashes[alias] = summary["per_image_csv_sha256"]
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if len(rows) != 500 or {r["sample_id"] for r in rows} != set(source):
            raise ValueError(f"Incomplete or duplicated per-image metrics: {alias}")
        scores[alias] = {
            r["sample_id"]: {"psnr": float(r["psnr"]), "ssim": float(r["ssim"])} for r in rows
        }
        if any(not math.isfinite(v) for row in scores[alias].values() for v in row.values()):
            raise ValueError("Nonfinite final metrics cannot silently enter statistics")
    fingerprint = json_hash(
        {"freeze": freeze, "csv_sha256": input_hashes, "statistical_protocol": STATISTICAL_PROTOCOL}
    )
    destination = evaluation / "statistics"
    if destination.exists():
        receipt = json.loads((destination / "receipt.json").read_text())
        if receipt["input_sha256"] != fingerprint:
            raise ValueError("Existing statistics belong to different frozen inputs")
        for filename, checksum in receipt["outputs"].items():
            if sha256_file(destination / filename) != checksum:
                raise ValueError(f"Committed statistical artifact changed: {filename}")
        return destination / "seed_statistics.json"
    per_group = []
    quality = {}
    for architecture in freeze["architectures"]:
        run_values: dict[str, list[float]] = {"psnr": [], "ssim": []}
        for seed in freeze["seeds"]:
            alias = aliases[architecture, seed]
            for metric in run_values:
                run_values[metric].append(
                    float(np.mean([v[metric] for v in scores[alias].values()]))
                )
            for group, ids in sorted(groups.items()):
                per_group.append(
                    {
                        "architecture": architecture,
                        "seed": seed,
                        "model_ref": alias,
                        "group_id": group,
                        "clean_id": source[ids[0]]["clean_id"],
                        "hazy_count": len(ids),
                        **{
                            f"mean_{metric}": float(
                                np.mean([scores[alias][sid][metric] for sid in ids])
                            )
                            for metric in ("psnr", "ssim")
                        },
                    }
                )
        quality[architecture] = {metric: _mean_std(values) for metric, values in run_values.items()}
    for group, ids in sorted(groups.items()):
        per_group.append(
            {
                "architecture": "dcp_guided",
                "seed": None,
                "model_ref": "dcp_guided",
                "group_id": group,
                "clean_id": source[ids[0]]["clean_id"],
                "hazy_count": len(ids),
                **{
                    f"mean_{metric}": float(
                        np.mean([scores["dcp_guided"][sid][metric] for sid in ids])
                    )
                    for metric in ("psnr", "ssim")
                },
            }
        )
    image_deltas, group_deltas = [], []
    contrasts = {}
    for left, right in CONTRASTS:
        seed_means: dict[str, list[float]] = {"psnr": [], "ssim": []}
        equal_group_means: dict[str, list[float]] = {"psnr": [], "ssim": []}
        for seed in freeze["seeds"]:
            left_ref = aliases[left, seed]
            right_ref = "dcp_guided" if right == "dcp_guided" else aliases[right, seed]
            deltas = {
                sid: {
                    metric: scores[left_ref][sid][metric] - scores[right_ref][sid][metric]
                    for metric in ("psnr", "ssim")
                }
                for sid in source
            }
            for sid, values in sorted(deltas.items()):
                image_deltas.append(
                    {
                        "contrast": f"{left}-minus-{right}",
                        "seed": seed,
                        "sample_id": sid,
                        "clean_id": source[sid]["clean_id"],
                        "group_id": source[sid]["group_id"],
                        "left_ref": left_ref,
                        "right_ref": right_ref,
                        **{f"delta_{k}": v for k, v in values.items()},
                    }
                )
            for group, ids in sorted(groups.items()):
                group_deltas.append(
                    {
                        "contrast": f"{left}-minus-{right}",
                        "seed": seed,
                        "group_id": group,
                        "clean_id": source[ids[0]]["clean_id"],
                        "hazy_count": len(ids),
                        **{
                            f"delta_{metric}": float(np.mean([deltas[sid][metric] for sid in ids]))
                            for metric in ("psnr", "ssim")
                        },
                    }
                )
            for metric in seed_means:
                seed_means[metric].append(float(np.mean([v[metric] for v in deltas.values()])))
                equal_group_means[metric].append(
                    float(
                        np.mean(
                            [
                                np.mean([deltas[sid][metric] for sid in ids])
                                for ids in groups.values()
                            ]
                        )
                    )
                )
        contrasts[f"{left}-minus-{right}"] = {
            "paired_per_image_delta": {k: _mean_std(v) for k, v in seed_means.items()},
            "equal_original_group_delta": {k: _mean_std(v) for k, v in equal_group_means.items()},
        }
    temporary = Path(tempfile.mkdtemp(prefix=".statistics-partial-", dir=evaluation))
    try:
        _csv(temporary / "per_original_group.csv", per_group)
        _csv(temporary / "paired_per_image_deltas.csv", image_deltas)
        _csv(temporary / "paired_original_group_deltas.csv", group_deltas)
        atomic_json(
            temporary / "seed_statistics.json",
            {
                "status": "succeeded",
                "coverage_complete": True,
                "evaluation_id": result["evaluation_id"],
                "freeze_id": freeze["freeze_id"],
                "images_per_run": 500,
                "original_groups": 50,
                "seeds": freeze["seeds"],
                "protocol": STATISTICAL_PROTOCOL,
                "architectures": quality,
                "contrasts": contrasts,
                "dcp_single_evaluation": result["models"]["dcp_guided"],
                "input_csv_sha256": input_hashes,
            },
        )
        files = {p.name: sha256_file(p) for p in temporary.iterdir()}
        atomic_json(temporary / "receipt.json", {"input_sha256": fingerprint, "outputs": files})
        temporary.rename(destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return destination / "seed_statistics.json"
