"""Inspect readiness or execute the frozen, resumable final research pipeline."""

import argparse
import json
from pathlib import Path

from dehaze.evaluation.finalize import DEFAULT_SNAPSHOT, finalize_experiments


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--status", action="store_true")
    action.add_argument("--execute", action="store_true")
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume always verifies and skips committed results; accepted explicitly for operators",
    )
    args = parser.parse_args()
    try:
        result = finalize_experiments(args.snapshot, execute=args.execute)
    except (ValueError, RuntimeError, OSError) as exc:
        print(
            json.dumps(
                {"status": "blocked_or_partial", "error": str(exc), "no_silent_replacement": True},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
