#!/usr/bin/env python3
"""Export recoverable reviewed project artifacts to verified NAS."""

import argparse
import json
from pathlib import Path

from dehaze.common.artifacts import export_project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--scope", choices=["core", "full"], default="core")
    parser.add_argument("--include-frontend", action="store_true")
    parser.add_argument("--include-screenshots", action="store_true")
    parser.add_argument("--artifact", type=Path, action="append", default=[])
    parser.add_argument("--completed-run", type=Path, action="append", default=[])
    parser.add_argument("--allow-smoke", action="store_true")
    parser.add_argument("--sqlite-backup", type=Path, action="append", default=[])
    parser.add_argument("--max-gib", type=float, default=8)
    args = parser.parse_args()
    receipt = export_project(
        args.workspace,
        args.scope,
        args.include_frontend,
        args.include_screenshots,
        args.artifact,
        args.completed_run,
        args.sqlite_backup,
        args.allow_smoke,
        args.max_gib,
    )
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
