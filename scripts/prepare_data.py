#!/usr/bin/env python3
"""Prepare keyed manifests from source specification and provenance record."""

import argparse
import json
from pathlib import Path

from dehaze.data.prepare import prepare_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True, help="JSON with subsets and provenance")
    parser.add_argument("--output", type=Path, default=Path("data/manifests"))
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-fraction", type=float, default=0.1)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    report = prepare_manifest(
        spec["subsets"],
        args.output,
        args.reports,
        spec["provenance"],
        args.seed,
        args.val_fraction,
        spec.get("scene_groups"),
        progress=lambda record: print(json.dumps(record), flush=True),
    )
    print(
        json.dumps(
            {
                k: report[k]
                for k in ("verified_real", "formal_allowed", "counts", "manifest_sha256")
            },
            indent=2,
        )
    )
    if report["errors"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
