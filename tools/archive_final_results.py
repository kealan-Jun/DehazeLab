"""Archive immutable final evidence with an autofs-aware, fail-closed mount check.

The frozen storage source remains byte-identical. For this export process only,
validate the complete mount list, allowing only the systemd autofs trigger below
the authorized CIFS layer. Any additional or different filesystem is rejected.
"""

import json
import subprocess
from pathlib import Path

from dehaze.common import artifacts
from dehaze.common.storage import HOST_ROOT, NAS_SHARE


def verify_export_nas(path=None):
    output = subprocess.check_output(
        ["findmnt", "-J", "-T", str(HOST_ROOT), "-o", "SOURCE,FSTYPE,TARGET"], text=True
    )
    mounts = json.loads(output)["filesystems"]
    expected_target = "/mnt/realityloop-backup-data"
    if (
        not 1 <= len(mounts) <= 2
        or mounts[-1] != {"source": NAS_SHARE, "fstype": "cifs", "target": expected_target}
        or any(
            m != {"source": "systemd-1", "fstype": "autofs", "target": expected_target}
            for m in mounts[:-1]
        )
    ):
        raise RuntimeError("Actual host directory is not on the authorized CIFS share")
    identity = json.loads((HOST_ROOT / ".storage-volume.json").read_text())
    if identity.get("share") != NAS_SHARE or identity.get("host") != "x1":
        raise RuntimeError("NAS host sentinel mismatch")
    if path is not None and not Path(path).resolve().is_relative_to(HOST_ROOT.resolve()):
        raise RuntimeError("Export escaped the verified host root")
    return HOST_ROOT / "DehazeLab"


def main():
    verify_export_nas()
    artifacts.verify_nas = verify_export_nas
    freeze = json.loads(Path("docs/experiments/freeze.json").read_text())
    receipt = artifacts.export_project(
        Path.cwd(),
        scope="core",
        max_gib=1,
        completed_runs=[Path(r["run_dir"]) for r in freeze["independent_runs"]],
        sqlite_sources=[
            Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/formal_experiments.sqlite3")
        ],
        artifacts=[
            Path(p)
            for p in [
                "reports/evaluation",
                "reports/figures/final",
                "docs/experiments/freeze.json",
                "reports/model_registry.json",
                "reports/verification/final_results_audit.json",
            ]
        ],
    )
    receipt["mount_check_adapter"] = (
        "tools/archive_final_results.py: full mount list permits only systemd autofs beneath authorized CIFS, plus exact host sentinel; frozen storage source unchanged"
    )
    Path("reports/formal_experiments_completed_export_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in receipt.items()
                if k in ["status", "archive", "sha256", "archive_bytes"]
            }
        )
    )


if __name__ == "__main__":
    main()
