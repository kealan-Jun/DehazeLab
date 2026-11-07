"""Actual CPU CLI/API equivalence for an existing browser-created ITS task.

This is software acceptance on an ITS train input, never a quality evaluation.
It creates no tasks and does not modify production SQLite or training data.
"""

import argparse
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rgb(data: bytes) -> tuple[tuple[int, int], bytes]:
    with Image.open(io.BytesIO(data)) as image:
        decoded = ImageOps.exif_transpose(image).convert("RGB")
        return decoded.size, decoded.tobytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item", default="50276672fab344ba9b523a2eb8fa197c")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--storage", default="/srv/sentinel-data/LocalWorkspaces/DehazeLab/storage")
    args = parser.parse_args()
    storage = Path(args.storage)
    # Read-only evidence; the migration itself was performed by service startup.
    with sqlite3.connect(f"file:{storage / 'jobs.sqlite3'}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        row = dict(con.execute("SELECT * FROM items WHERE id=?", (args.item,)).fetchone())
        version = con.execute("PRAGMA user_version").fetchone()[0]
    if row["status"] != "succeeded" or row["model_id"] != "dcp_guided":
        raise RuntimeError("Acceptance requires a successful actual DCP item")
    manifest = [
        json.loads(line) for line in (ROOT / "data/manifests/train.jsonl").read_text().splitlines()
    ]
    source = next(
        sample for sample in manifest if Path(sample["hazy_path"]).name == row["filename"]
    )
    original_path = Path(source["hazy_path"])
    original_bytes = original_path.read_bytes()
    if digest(original_bytes) != source["hazy_sha256"]:
        raise RuntimeError("Verified source digest changed")
    original_rgb = rgb(original_bytes)
    with urlopen(f"{args.url}/api/items/{args.item}/input", timeout=30) as response:
        api_input = response.read()
    with urlopen(f"{args.url}/api/items/{args.item}/download", timeout=30) as response:
        api_output = response.read()
    qa_root = storage.parent / "cache/web_qa/redesign_pixels"
    qa_root.mkdir(parents=True, exist_ok=True)
    cli_path = qa_root / f"{args.item}_cli.png"
    command = [
        sys.executable,
        str(ROOT / "scripts/infer.py"),
        "--model",
        "dcp_guided",
        "--device",
        "cpu",
        "--registry",
        str(ROOT / "reports/model_registry.json"),
        "--input",
        str(original_path),
        "--output",
        str(cli_path),
    ]
    process = subprocess.run(command, cwd=ROOT, check=True, text=True, capture_output=True)
    cli_output = cli_path.read_bytes()
    api_input_rgb, api_output_rgb, cli_rgb = rgb(api_input), rgb(api_output), rgb(cli_output)
    backups = sorted((storage / "migration_backups").glob("jobs-before-source-id-*.sqlite3"))
    if not backups:
        raise RuntimeError("Migration backup missing")
    with sqlite3.connect(f"file:{backups[-1]}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        previous = dict(con.execute("SELECT * FROM items WHERE id=?", (args.item,)).fetchone())
    preserved_fields = [
        "id",
        "batch_id",
        "filename",
        "model_id",
        "status",
        "input_path",
        "output_path",
        "width",
        "height",
    ]
    migration_metadata_preserved = all(previous[field] == row[field] for field in preserved_fields)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "software acceptance on ITS train input; no PSNR/SSIM or research-quality inference",
        "item_id": args.item,
        "batch_id": row["batch_id"],
        "source_id": row["source_id"],
        "source": {
            "path": str(original_path),
            "sample_id": source["sample_id"],
            "split": source["split"],
            "file_sha256": digest(original_bytes),
        },
        "dimensions": list(original_rgb[0]),
        "device": "cpu",
        "model_id": "dcp_guided",
        "command": command,
        "cli_metadata": json.loads(process.stdout),
        "api_input_sha256": digest(api_input),
        "api_output_sha256": digest(api_output),
        "cli_output_sha256": digest(cli_output),
        "input_decoded_rgb_equal_to_verified_source": api_input_rgb == original_rgb,
        "output_decoded_rgb_equal": api_output_rgb == cli_rgb,
        "output_png_bytes_equal": api_output == cli_output,
        "api_output_rgb_bytes_sha256": digest(api_output_rgb[1]),
        "cli_output_rgb_bytes_sha256": digest(cli_rgb[1]),
        "migration": {
            "schema_version": version,
            "backup_path": str(backups[-1]),
            "existing_metadata_preserved": migration_metadata_preserved,
            "preserved_fields": preserved_fields,
        },
        "api_output_saved": str(qa_root / f"{args.item}_api.png"),
        "cli_output_saved": str(cli_path),
    }
    assert all(
        report[field]
        for field in [
            "input_decoded_rgb_equal_to_verified_source",
            "output_decoded_rgb_equal",
            "output_png_bytes_equal",
        ]
    )
    assert migration_metadata_preserved and version == 2
    (qa_root / f"{args.item}_api.png").write_bytes(api_output)
    (ROOT / "reports/frontend_redesign_runtime.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in [
                    "item_id",
                    "dimensions",
                    "api_output_sha256",
                    "input_decoded_rgb_equal_to_verified_source",
                    "output_decoded_rgb_equal",
                    "output_png_bytes_equal",
                    "migration",
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
