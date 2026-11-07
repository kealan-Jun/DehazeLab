"""A forced process exit verifies durable queue identity and epoch recovery."""

import json
import os
import sqlite3
import subprocess
import sys

import pytest
import torch
from test_training import fixture_config

from dehaze.inference.resources import gpu_lease
from dehaze.training.queue import run_suite


def test_queue_recovers_after_forced_process_exit(tmp_path) -> None:
    config = fixture_config(tmp_path)
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config))
    suite_file = tmp_path / "suite.json"
    suite_file.write_text(json.dumps({"core": [str(config_file)]}))
    queue_path = tmp_path / "queue.sqlite3"
    code = """import os, sys
from dehaze.training import trainer
from dehaze.training.queue import run_suite
original = trainer.save_checkpoint
def exit_after_checkpoint(path, payload):
    original(path, payload)
    if path.name == 'last.pt' and payload['epoch'] == 1:
        os._exit(9)
trainer.save_checkpoint = exit_after_checkpoint
run_suite('core', sys.argv[1], allow_smoke=True, queue_path=sys.argv[2])
"""
    process = subprocess.run(
        [sys.executable, "-c", code, str(suite_file), str(queue_path)],
        env={**os.environ, "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert process.returncode == 9, process.stderr
    with sqlite3.connect(queue_path) as connection:
        record = connection.execute("SELECT status,run_dir FROM experiments").fetchone()
    assert record[0] == "running" and record[1]
    from pathlib import Path

    run_dir = Path(record[1])
    assert (run_dir / "last.pt").is_file()
    run_suite("core", suite_file, resume=True, allow_smoke=True, queue_path=queue_path)
    assert len(list((tmp_path / "runs").iterdir())) == 1
    state = torch.load(run_dir / "last.pt", weights_only=True)
    assert state["epoch"] == 2 and state["completed_updates"] == 4
    history = [json.loads(line) for line in (run_dir / "history.jsonl").read_text().splitlines()]
    assert [row["epoch"] for row in history] == [1, 2]
    with sqlite3.connect(queue_path) as connection:
        assert connection.execute("SELECT status,run_dir FROM experiments").fetchone() == (
            "succeeded",
            str(run_dir),
        )
    run_suite("core", suite_file, resume=True, allow_smoke=True, queue_path=queue_path)
    assert len(list((tmp_path / "runs").iterdir())) == 1


def test_queue_process_lease_prevents_duplicate_launch(tmp_path) -> None:
    queue_path = tmp_path / "queue.sqlite3"
    with gpu_lease(queue_path.with_suffix(".queue.lock")):
        with pytest.raises(TimeoutError):
            run_suite("core", queue_path=queue_path)


def test_formal_plan_has_seed_major_order_and_durable_pending_work(tmp_path, monkeypatch) -> None:
    from dehaze.training import queue as module

    configs = []
    for name in (
        "aod_original",
        "b0",
        "full",
        "without_m",
        "without_c",
        "without_s",
        "dilation111",
    ):
        config = fixture_config(tmp_path)
        config["model"]["name"] = name
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(config))
        configs.append(str(path))
    suites = {"formal": configs, "repeat_seeds": [42, 123, 2026]}
    plan = module.build_suite_plan(suites, "formal", True, True)
    assert len(plan) == 21
    assert [c["training"]["seed"] for _, c in plan] == [42] * 7 + [123] * 7 + [2026] * 7
    assert plan[5][1]["model"]["name"] == "without_s"
    assert plan[6][1]["model"]["name"] == "dilation111"
    suite_file = tmp_path / "suite.json"
    suite_file.write_text(json.dumps(suites))
    queue_path, status_path = tmp_path / "queue.sqlite3", tmp_path / "status.json"

    def fail_before_gpu(*args, **kwargs):
        raise RuntimeError("unit fault injection; no GPU or research run")

    monkeypatch.setattr(module, "train_model", fail_before_gpu)
    with pytest.raises(RuntimeError, match="unit fault"):
        module.run_suite(
            "formal",
            suite_file,
            include_repeats=True,
            allow_smoke=True,
            queue_path=queue_path,
            status_path=status_path,
        )
    with sqlite3.connect(queue_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] == 21
        assert (
            connection.execute("SELECT COUNT(*) FROM experiments WHERE status='queued'").fetchone()[
                0
            ]
            == 20
        )
    status = json.loads(status_path.read_text())
    assert status["planned_runs"] == 21 and status["status"] == "failed"
