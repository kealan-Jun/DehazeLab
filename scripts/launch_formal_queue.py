"""Launch only the verified frozen zipapp in an independent local process session."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from dehaze.inference.registry import sha256_file
from dehaze.training.runtime import atomic_json, utc_now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    snapshot = Path(args.snapshot).resolve()
    receipt = json.loads((snapshot / "source_snapshot.json").read_text())
    for relative, expected in receipt["source_file_sha256"].items():
        if sha256_file(snapshot / relative) != expected:
            raise ValueError(f"Frozen source changed: {relative}")
    archive = snapshot / "formal_runner.pyz"
    if sha256_file(archive) != receipt["zipapp_sha256"]:
        raise ValueError("Frozen execution archive changed")
    budget = Path(receipt["budget_record"])
    if sha256_file(budget) != receipt["budget_record_sha256"]:
        raise ValueError("Common training budget changed after source freeze")
    runtime = Path(receipt["runtime_root"])
    status = runtime / "formal_queue_status.json"
    if status.is_file():
        old = json.loads(status.read_text())
        if old.get("status") == "running" and old.get("pid"):
            try:
                os.kill(int(old["pid"]), 0)
            except ProcessLookupError:
                pass
            else:
                raise ValueError("Formal queue process is already alive; inspect its status")
    log = runtime / "formal_queue.log"
    command = [
        sys.executable,
        "-u",
        str(archive),
        "--suite",
        "formal",
        "--include-repeats",
        "--queue-path",
        str(runtime / "formal_experiments.sqlite3"),
        "--status-path",
        str(status),
    ]
    if args.resume:
        command.append("--resume")
    with log.open("ab", buffering=0) as output:
        process = subprocess.Popen(
            command,
            cwd=snapshot,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={
                **os.environ,
                "OMP_NUM_THREADS": "4",
                "MKL_NUM_THREADS": "4",
                "PYTHONUNBUFFERED": "1",
            },
        )
    launch = {
        "pid": process.pid,
        "launched_at": utc_now(),
        "command": command,
        "snapshot": str(snapshot),
        "source_tree_sha256": receipt["source_tree_sha256"],
        "zipapp_sha256": receipt["zipapp_sha256"],
        "log": str(log),
        "status": str(status),
        "resume": args.resume,
        "queue": str(runtime / "formal_experiments.sqlite3"),
    }
    atomic_json(runtime / "formal_queue_launch.json", launch)
    (runtime / "formal_queue.pid").write_text(f"{process.pid}\n")
    print(json.dumps(launch, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
