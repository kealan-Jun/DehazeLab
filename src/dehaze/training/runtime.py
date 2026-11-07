"""Traceable run records and complete epoch-boundary checkpoints."""

import hashlib
import json
import os
import random
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch


def json_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def code_provenance() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
        return result.stdout.strip() if result.returncode == 0 else None

    diff = git("diff", "HEAD")
    source_hashes = {}
    for root in (Path("src"), Path("scripts"), Path("configs")):
        for file in sorted(root.rglob("*")):
            if file.is_file() and file.suffix in (".py", ".yaml", ".json"):
                source_hashes[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    for file in (Path("pyproject.toml"), Path("uv.lock")):
        if file.is_file():
            source_hashes[str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    execution_archive = None
    if ".pyz/" in __file__:
        archive = Path(__file__.split(".pyz/", 1)[0] + ".pyz")
        execution_archive = {
            "path": str(archive.resolve()),
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        }
    return {
        "git_commit": git("rev-parse", "HEAD"),
        "worktree_status": git("status", "--porcelain"),
        "uncommitted_diff_sha256": hashlib.sha256((diff or "").encode()).hexdigest(),
        "uncommitted_diff": diff,
        "source_file_sha256": source_hashes,
        "source_tree_sha256": json_hash(source_hashes),
        "execution_archive": execution_archive,
    }


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    torch.use_deterministic_algorithms(True, warn_only=True)


def seed_worker(worker_id: int) -> None:
    del worker_id
    seed = torch.initial_seed() % (2**32)
    np.random.seed(seed)
    random.seed(seed)


def rng_state(generator: torch.Generator, include_cuda: bool = False) -> dict[str, Any]:
    numpy_state = np.random.get_state()
    assert isinstance(numpy_state, tuple)
    return {
        "python": random.getstate(),
        "torch": torch.get_rng_state(),
        "cuda": torch.cuda.get_rng_state_all() if include_cuda else [],
        "numpy": {
            "kind": numpy_state[0],
            "keys": numpy_state[1].tolist(),
            "position": numpy_state[2],
            "has_gauss": numpy_state[3],
            "cached_gaussian": numpy_state[4],
        },
        "loader_generator": generator.get_state(),
    }


def restore_rng(state: dict[str, Any], generator: torch.Generator) -> None:
    random.setstate(state["python"])
    torch.set_rng_state(state["torch"].cpu())
    if state["cuda"] and torch.cuda.is_available():
        torch.cuda.set_rng_state_all([value.cpu() for value in state["cuda"]])
    n = state["numpy"]
    np.random.set_state(
        (
            n["kind"],
            np.array(n["keys"], dtype=np.uint32),
            n["position"],
            n["has_gauss"],
            n["cached_gaussian"],
        )
    )
    generator.set_state(state["loader_generator"].cpu())


def save_checkpoint(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with temporary.open("wb") as handle:
        torch.save(payload, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)
