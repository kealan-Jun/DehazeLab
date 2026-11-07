"""Run document authoring with the explicitly configured bundled artifact runtime."""

import os
import subprocess
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    runtime = os.environ.get(
        "DEHAZE_ARTIFACT_PYTHON",
        "/home/x1/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3",
    )
    if not Path(runtime).is_file():
        raise SystemExit("Set DEHAZE_ARTIFACT_PYTHON to the bundled document Python runtime")
    subprocess.run(
        [runtime, str(root / "tools/build_thesis.py"), *sys.argv[1:]], cwd=root, check=True
    )


if __name__ == "__main__":
    main()
