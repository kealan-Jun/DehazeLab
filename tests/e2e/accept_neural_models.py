"""Verify seven actual browser-created neural jobs against CPU CLI and frozen weights."""

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LOCAL = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    downloads = json.loads(
        (ROOT / "reports/verification/neural_browser_downloads.json").read_text()
    )
    freeze = json.loads((ROOT / "docs/experiments/freeze.json").read_text())
    refs = {r["architecture"]: r for r in freeze["independent_runs"] if r["seed"] == 42}
    output = LOCAL / "cache/web_qa/neural_final"
    output.mkdir(parents=True, exist_ok=True)
    records = []
    with sqlite3.connect(f"file:{LOCAL}/storage/jobs.sqlite3?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        for download in downloads:
            row = dict(
                con.execute("SELECT * FROM items WHERE id=?", (download["value"],)).fetchone()
            )
            metadata = json.loads(row["metadata"])
            name = row["model_id"]
            assert row["status"] == "succeeded" and name in refs
            assert metadata["run_id"] == refs[name]["run_id"]
            assert metadata["weight_sha256"] == refs[name]["checkpoint_sha256"]
            source = LOCAL / "cache/hf_reside_indoor/reside-indoor/train/hazy" / row["filename"]
            dest = output / f"{name}_cli.png"
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/infer.py"),
                    "--model",
                    name,
                    "--registry",
                    str(ROOT / "reports/model_registry.json"),
                    "--device",
                    "cpu",
                    "--input",
                    str(source),
                    "--output",
                    str(dest),
                ],
                check=True,
                capture_output=True,
                text=True,
                env={**os.environ, "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"},
            )
            with urlopen(
                f"http://127.0.0.1:8000/api/items/{row['id']}/download", timeout=30
            ) as response:
                api = response.read()
            browser, cli = Path(download["path"]).read_bytes(), dest.read_bytes()
            assert api == browser == cli
            with Image.open(io.BytesIO(api)) as image:
                assert image.size == (620, 460) and image.mode == "RGB"
            (output / f"{name}_browser.png").write_bytes(browser)
            records.append(
                {
                    "model": name,
                    "item": row["id"],
                    "batch": row["batch_id"],
                    "run_id": metadata["run_id"],
                    "weight_sha256": metadata["weight_sha256"],
                    "source_id": row["source_id"],
                    "source_sha256": sha(source.read_bytes()),
                    "png_sha256": sha(api),
                    "dimensions": [620, 460],
                    "exact_cli_api_browser": True,
                    "cli_metadata": json.loads(result.stdout),
                    "web_metadata": metadata,
                }
            )
    assert {r["model"] for r in records} == set(refs)
    (ROOT / "reports/verification/neural_web_runtime.json").write_text(
        json.dumps(
            {
                "status": "passed",
                "scope": "actual browser upload/submit/compare/download; seven frozen seed42 checkpoints; CPU web and CLI equality on one real ITS train input, not final-test quality",
                "models": records,
                "identities": 7,
                "hardware_touch_verified": False,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(json.dumps({"status": "passed", "models": len(records), "all_png_bytes_equal": True}))


if __name__ == "__main__":
    main()
