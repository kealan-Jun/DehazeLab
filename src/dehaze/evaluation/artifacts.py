"""Publish a complete model metric bundle atomically; never reuse partial CSVs."""

import csv
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from dehaze.inference.registry import sha256_file
from dehaze.training.runtime import atomic_json, json_hash

from .io import guard_artifact_path


def bundle_path(destination: Path, model_id: str) -> Path:
    return destination / "model_results" / json_hash(model_id)[:24]


def read_committed_result(
    destination: Path, model_id: str, entry: dict[str, Any], sample_ids: set[str], protocol_sha: str
) -> dict[str, Any] | None:
    bundle = bundle_path(destination, model_id)
    guard_artifact_path(bundle)
    if not bundle.exists():
        return None
    for filename in ("receipt.json", "summary.json", "per_image.csv"):
        guard_artifact_path(bundle / filename)
    receipt = json.loads((bundle / "receipt.json").read_text())
    csv_path = bundle / "per_image.csv"
    summary = json.loads((bundle / "summary.json").read_text())
    if (
        receipt["protocol_sha256"] != protocol_sha
        or receipt["csv_sha256"] != sha256_file(csv_path)
        or receipt["summary_sha256"] != sha256_file(bundle / "summary.json")
    ):
        raise ValueError(f"Committed metric bundle changed: {model_id}")
    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != len(sample_ids) or {r["sample_id"] for r in rows} != sample_ids:
        raise ValueError(f"Committed model coverage is incomplete or duplicated: {model_id}")
    if summary["run_id"] != entry["run_id"] or any(
        r["model_id"] != model_id
        or r["run_id"] != entry["run_id"]
        or r["weight_sha256"] != str(entry.get("weight_sha256") or "")
        for r in rows
    ):
        raise ValueError(f"Committed metrics refer to different model/weights: {model_id}")
    return {
        **summary,
        "per_image_csv": str(csv_path.resolve()),
        "per_image_csv_sha256": receipt["csv_sha256"],
    }


def commit_result(
    destination: Path,
    model_id: str,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    protocol_sha: str,
) -> dict[str, Any]:
    final = bundle_path(destination, model_id)
    guard_artifact_path(final)
    final.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".partial-", dir=final.parent))
    try:
        csv_path = temporary / "per_image.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        checksum = sha256_file(csv_path)
        atomic_json(temporary / "summary.json", summary)
        atomic_json(
            temporary / "receipt.json",
            {
                "status": "complete_model",
                "model_id": model_id,
                "protocol_sha256": protocol_sha,
                "csv_sha256": checksum,
                "summary_sha256": sha256_file(temporary / "summary.json"),
                "count": len(rows),
            },
        )
        # Nonempty existing bundles cannot be replaced: resume must verify and skip them.
        temporary.rename(final)
        return {
            **summary,
            "per_image_csv": str((final / "per_image.csv").resolve()),
            "per_image_csv_sha256": checksum,
        }
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
