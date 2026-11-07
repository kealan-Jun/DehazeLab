"""Capture exact pure-Python source and a zipapp before the first formal launch."""

import argparse
import json
import shutil
import tempfile
import zipapp
from pathlib import Path

from dehaze.config import load_config
from dehaze.inference.registry import sha256_file
from dehaze.training.queue import build_suite_plan
from dehaze.training.runtime import atomic_json, code_provenance, utc_now
from dehaze.training.trainer import verify_training_protocol


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True)
    args = parser.parse_args()
    destination = Path(args.destination).resolve()
    if str(destination).startswith("/mnt/"):
        raise ValueError("Active formal execution snapshot must stay on local SSD")
    if destination.exists():
        raise ValueError("Frozen snapshot already exists; use the same snapshot to resume")
    suites = load_config("configs/suites.yaml")
    plan = build_suite_plan(suites, "formal", True, False)
    if len(plan) != 21:
        raise ValueError("Formal queue must predeclare exactly 21 independent runs")
    for _, config in plan:
        verify_training_protocol(config)
    provenance = code_provenance()
    destination.mkdir(parents=True)
    for relative, expected in provenance["source_file_sha256"].items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(relative, target)
        if sha256_file(target) != expected:
            raise ValueError(f"Source changed while snapshotting: {relative}")
    with tempfile.TemporaryDirectory(prefix="dehaze-zipapp-") as temporary:
        package_root = Path(temporary)
        shutil.copytree(destination / "src/dehaze", package_root / "dehaze")
        (package_root / "__main__.py").write_text(
            "from dehaze.training.queue_cli import main\nmain()\n", encoding="utf-8"
        )
        zipapp.create_archive(package_root, destination / "formal_runner.pyz", compressed=True)
    config = plan[0][1]
    receipt = {
        **provenance,
        "frozen_at": utc_now(),
        "freeze_id": config["protocol"]["freeze_id"],
        "budget_record": config["protocol"]["budget_record"],
        "budget_record_sha256": config["protocol"]["budget_record_sha256"],
        "runtime_root": str(Path(config["paths"]["run_root"]).parent),
        "zipapp_sha256": sha256_file(destination / "formal_runner.pyz"),
        "planned_runs": [
            {"model_id": c["model"]["name"], "seed": c["training"]["seed"]} for _, c in plan
        ],
    }
    atomic_json(destination / "source_snapshot.json", receipt)
    atomic_json(Path("reports/verification/formal_source_freeze.json"), receipt)
    print(
        json.dumps(
            {
                "snapshot": str(destination),
                "source_tree_sha256": receipt["source_tree_sha256"],
                "zipapp_sha256": receipt["zipapp_sha256"],
                "planned_runs": len(plan),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
