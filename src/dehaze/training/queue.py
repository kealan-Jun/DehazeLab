"""Sequential resumable local SQLite experiment queue; one GPU lease per trainer."""

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from dehaze.config import load_config
from dehaze.inference.resources import gpu_lease

from .runtime import atomic_json, json_hash, utc_now
from .trainer import train_model


def build_suite_plan(
    suites: dict[str, Any], suite: str, include_repeats: bool, allow_smoke: bool
) -> list[tuple[str, dict[str, Any]]]:
    """Formal suite is seed-major: all seven seed42 runs precede any repeats."""
    paths = suites[suite]
    configurations = [(str(path), load_config(path)) for path in paths]
    seeds = suites.get("repeat_seeds", [42]) if include_repeats else None
    plan: list[tuple[str, dict[str, Any]]] = []
    order = (
        [(path, config, seed) for seed in seeds for path, config in configurations]
        if seeds is not None and suite == "formal"
        else [
            (path, config, seed)
            for path, config in configurations
            for seed in (seeds if seeds is not None else [config["training"]["seed"]])
        ]
    )
    for path, configuration, seed in order:
        config = json.loads(json.dumps(configuration))
        config["training"]["seed"] = seed
        if not config["protocol"].get("formal") and not allow_smoke:
            raise ValueError(
                "Suite has unapproved smoke-only configurations; freeze the common formal budget first"
            )
        plan.append((path, config))
    if len({json_hash(config) for _, config in plan}) != len(plan):
        raise ValueError("Experiment plan contains duplicate resolved configurations")
    return plan


def _run_suite(
    suite: str,
    suite_config: str | Path = "configs/suites.yaml",
    resume: bool = False,
    include_repeats: bool = False,
    allow_smoke: bool = False,
    queue_path: str | Path = "/srv/sentinel-data/LocalWorkspaces/DehazeLab/experiments.sqlite3",
    status_path: str | Path | None = None,
) -> None:
    suites = load_config(suite_config)
    if suite not in suites or not isinstance(suites[suite], list):
        raise ValueError(f"Unknown experiment suite: {suite}")
    configurations = build_suite_plan(suites, suite, include_repeats, allow_smoke)
    queue = Path(queue_path)
    if str(queue.resolve()).startswith("/mnt/"):
        raise ValueError("Active experiment SQLite must remain on local SSD")
    queue.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(queue, timeout=30) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS experiments (configuration_sha TEXT PRIMARY KEY, model_id TEXT NOT NULL, seed INTEGER NOT NULL, config_path TEXT NOT NULL, status TEXT NOT NULL, run_dir TEXT, error TEXT, updated_at TEXT NOT NULL)"
        )
        # Persist the whole plan before the first GPU allocation, not one item at a time.
        for path, config in configurations:
            connection.execute(
                "INSERT OR IGNORE INTO experiments VALUES(?,?,?,?,?,?,?,?)",
                (
                    json_hash(config),
                    config["model"]["name"],
                    config["training"]["seed"],
                    path,
                    "queued",
                    None,
                    None,
                    utc_now(),
                ),
            )
        connection.commit()

        def publish(status: str, **fields: Any) -> None:
            if status_path is None:
                return
            rows = connection.execute(
                "SELECT configuration_sha,model_id,seed,status,run_dir,error FROM experiments"
            ).fetchall()
            keys = {json_hash(c) for _, c in configurations}
            atomic_json(
                Path(status_path),
                {
                    "status": status,
                    "pid": os.getpid(),
                    "updated_at": utc_now(),
                    "queue_path": str(queue.resolve()),
                    "planned_runs": len(configurations),
                    "runs": [
                        dict(
                            zip(
                                (
                                    "configuration_sha",
                                    "model_id",
                                    "seed",
                                    "status",
                                    "run_dir",
                                    "error",
                                ),
                                row,
                                strict=True,
                            )
                        )
                        for row in rows
                        if row[0] in keys
                    ],
                    **fields,
                },
            )

        publish("running")
        for path, config in configurations:
            key = json_hash(config)
            record = connection.execute(
                "SELECT status,run_dir FROM experiments WHERE configuration_sha=?", (key,)
            ).fetchone()
            if record and record[0] == "succeeded":
                print(
                    json.dumps(
                        {
                            "queue": "skip_completed",
                            "model": config["model"]["name"],
                            "seed": config["training"]["seed"],
                            "run_dir": record[1],
                        }
                    ),
                    flush=True,
                )
                continue
            if record and record[0] != "queued" and not resume:
                raise ValueError(
                    "Existing queue work requires --resume; successful results are never overwritten"
                )
            checkpoint = None
            if record and record[1]:
                candidate = Path(record[1]) / "last.pt"
                if not candidate.is_file():
                    raise ValueError(
                        f"Durable run has no recovery checkpoint; refusing a silent new run: {candidate}"
                    )
                checkpoint = candidate
            connection.execute(
                "INSERT INTO experiments VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(configuration_sha) DO UPDATE SET status='running',error=NULL,updated_at=excluded.updated_at",
                (
                    key,
                    config["model"]["name"],
                    config["training"]["seed"],
                    path,
                    "running",
                    record[1] if record else None,
                    None,
                    utc_now(),
                ),
            )
            connection.commit()
            launched = time.time()

            def persist_run_created(run_dir: Path, key: str = key) -> None:
                connection.execute(
                    "UPDATE experiments SET run_dir=?,updated_at=? WHERE configuration_sha=?",
                    (str(run_dir.resolve()), utc_now(), key),
                )
                connection.commit()
                publish("running", active_run_dir=str(run_dir.resolve()))

            try:
                run_dir = train_model(config, checkpoint, on_run_created=persist_run_created)
                connection.execute(
                    "UPDATE experiments SET status='succeeded',run_dir=?,error=NULL,updated_at=? WHERE configuration_sha=?",
                    (str(run_dir), utc_now(), key),
                )
                connection.commit()
                publish("running")
            except BaseException as exc:
                run_root = Path(config["paths"]["run_root"])
                candidates = [
                    p
                    for p in run_root.glob(
                        f"{config['model']['name']}-s{config['training']['seed']}-*"
                    )
                    if p.is_dir() and p.stat().st_mtime >= launched
                ]
                failed_dir = (
                    max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None
                )
                connection.execute(
                    "UPDATE experiments SET status='failed',run_dir=COALESCE(?,run_dir),error=?,updated_at=? WHERE configuration_sha=?",
                    (
                        str(failed_dir) if failed_dir else None,
                        f"{type(exc).__name__}: {exc}",
                        utc_now(),
                        key,
                    ),
                )
                connection.commit()
                publish("failed", error=f"{type(exc).__name__}: {exc}")
                raise
        publish("succeeded")


def run_suite(
    suite: str,
    suite_config: str | Path = "configs/suites.yaml",
    resume: bool = False,
    include_repeats: bool = False,
    allow_smoke: bool = False,
    queue_path: str | Path = "/srv/sentinel-data/LocalWorkspaces/DehazeLab/experiments.sqlite3",
    status_path: str | Path | None = None,
) -> None:
    queue = Path(queue_path)
    with gpu_lease(queue.with_suffix(".queue.lock"), timeout=1):
        _run_suite(
            suite, suite_config, resume, include_repeats, allow_smoke, queue_path, status_path
        )
