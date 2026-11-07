"""Final plots require full verified finalization; --status performs no inference."""

import argparse
import json
from pathlib import Path

from dehaze.evaluation.figure_sources import DEFAULT_FREEZE, DEFAULT_STATE
from dehaze.evaluation.finalize import DEFAULT_SNAPSHOT
from dehaze.evaluation.plots import plot_experiments


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--status", action="store_true")
    action.add_argument("--execute", action="store_true")
    parser.add_argument(
        "--qualitative",
        action="store_true",
        help="After complete finalization, reproduce seed42 RGB cases under the frozen protocol",
    )
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--freeze", type=Path, default=DEFAULT_FREEZE)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--output-root", type=Path, default=Path("reports/figures/final"))
    args = parser.parse_args()
    try:
        result = plot_experiments(
            state_path=args.state,
            freeze_path=args.freeze,
            snapshot=args.snapshot,
            output_root=args.output_root,
            execute=args.execute,
            qualitative=args.qualitative,
        )
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        print(
            json.dumps(
                {"status": "blocked", "reason": str(exc), "formal_figures_generated": False},
                ensure_ascii=False,
            )
        )
        raise SystemExit(2) from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
