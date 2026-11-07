"""Create derived CPU-serving paths without rewriting frozen research evidence."""

import argparse
import hashlib
import json
from pathlib import Path


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024**2), b""):
            digest.update(block)
    return digest.hexdigest()


def prepare(project, runtime, output, min_free_gib=80):
    project = project.resolve(strict=True)
    runtime = runtime.resolve(strict=True)
    output = output.resolve()
    if str(output).startswith(("/mnt/", "/media/")):
        raise ValueError("Derived live configuration must be on local Linux SSD")
    original = project / "reports/model_registry.json"
    before = sha(original)
    registry = json.loads(original.read_text(encoding="utf-8"))
    checked = set()
    for entry in registry["models"] + registry["runs"]:
        checkpoint = runtime / "runs" / entry["run_id"] / "best.pt"
        if checkpoint.parent.parent != runtime / "runs":
            raise ValueError("Invalid run identity")
        if not checkpoint.is_file() or sha(checkpoint) != entry["checkpoint_sha256"]:
            raise ValueError(f"Missing or changed checkpoint: {entry['run_id']}")
        entry["checkpoint"] = str(checkpoint)
        checked.add(entry["run_id"])
    if len(checked) != 21 or len(registry["models"]) != 7:
        raise ValueError("All21 formal identities and7 web models required")
    output.mkdir(parents=True, exist_ok=True)
    registry_path = output / "model_registry.portable.json"
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n")
    config = {
        "host": "127.0.0.1",
        "port": 8000,
        "storage_root": str(output / "web_live_new"),
        "registry_path": str(registry_path),
        "reports_root": str(project / "reports"),
        "frontend_dist": str(project / "frontend/dist"),
        "device": "cpu",
        "queue_limit": 32,
        "max_batch_files": 16,
        "max_models_per_request": 4,
        "max_file_bytes": 12582912,
        "max_pixels": 24000000,
        "retention_days": 7,
        "timeout_seconds": 300,
        "retry_limit": 2,
        "min_free_bytes": int(min_free_gib * 1024**3),
    }
    # JSON is a YAML subset; no extra dependency is needed to prepare this file.
    config_path = output / "serving.portable.yaml"
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    if sha(original) != before:
        raise RuntimeError("Original registry changed")
    result = {
        "status": "prepared",
        "identities_hash_verified": len(checked),
        "original_registry_sha256": before,
        "original_registry_unchanged": True,
        "derived_registry": str(registry_path),
        "derived_serving_config": str(config_path),
        "device": "cpu",
        "old_history_sqlite_not_modified": True,
        "target_computer_execution_verified": False,
    }
    (output / "path_mapping_receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--min-free-gib", type=float, default=80)
    args = parser.parse_args()
    if args.min_free_gib < 0:
        parser.error("min-free-gib cannot be negative")
    print(
        json.dumps(
            prepare(args.project, args.runtime, args.output, args.min_free_gib), ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
