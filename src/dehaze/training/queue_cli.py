"""One public queue CLI, also used by the immutable source zipapp."""

import argparse

from .queue import run_suite


def main() -> None:
    parser = argparse.ArgumentParser(description="Sequential persisted experiment queue")
    parser.add_argument("--suite", default="core", choices=["core", "strengthened", "formal"])
    parser.add_argument("--suite-config", default="configs/suites.yaml")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--queue-path", default="/srv/sentinel-data/LocalWorkspaces/DehazeLab/experiments.sqlite3"
    )
    parser.add_argument("--status-path", default=None)
    parser.add_argument(
        "--include-repeats", action="store_true", help="Use predeclared independent repeat seeds"
    )
    parser.add_argument(
        "--allow-smoke",
        action="store_true",
        help="Explicit pipeline testing; never formal research",
    )
    args = parser.parse_args()
    run_suite(
        args.suite,
        args.suite_config,
        args.resume,
        args.include_repeats,
        args.allow_smoke,
        args.queue_path,
        args.status_path,
    )


if __name__ == "__main__":
    main()
