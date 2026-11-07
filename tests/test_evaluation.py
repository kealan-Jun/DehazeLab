"""Freeze tests are synthetic protocol fixtures, never final research evaluations."""

import json

import pytest

from dehaze.evaluation.runner import validate_freeze
from dehaze.inference import ModelRegistry
from dehaze.inference.pipeline import OUTPUT_PROCESSING, PREPROCESSING
from dehaze.inference.registry import sha256_file
from dehaze.metrics import METRIC_PROTOCOL
from dehaze.models.dcp import DCPParameters
from dehaze.training.runtime import json_hash


def test_final_protocol_is_frozen_including_classical_settings(tmp_path, monkeypatch) -> None:
    manifest = tmp_path / "synthetic-manifest.txt"
    manifest.write_text("unit protocol fixture; not dataset")
    freeze_path = tmp_path / "freeze.json"
    config = {"manifest": str(manifest), "freeze_record": str(freeze_path)}
    registry = ModelRegistry(tmp_path / "registry.json")
    with pytest.raises(ValueError, match="freeze"):
        validate_freeze(config, ["dcp_guided"], registry)
    freeze = {
        "status": "frozen",
        "freeze_id": "synthetic-unit-only",
        "manifest_sha256": sha256_file(manifest),
        "model_ids": ["dcp_guided"],
        "checkpoint_sha256": {},
        "metric_protocol_sha256": json_hash(METRIC_PROTOCOL),
        "dcp_parameters": DCPParameters().to_dict(),
        "preprocessing": PREPROCESSING,
        "output_processing": OUTPUT_PROCESSING,
        "training_budget": {"epochs": 80},
        "seeds": [42, 123, 2026],
    }
    freeze_path.write_text(json.dumps(freeze))
    with pytest.raises(ValueError, match="21 trained"):
        validate_freeze(config, ["dcp_guided"], registry)
    # Explicit mock protocol entries exercise freeze coverage without fake research weights.
    from dehaze.models import CORE_MODELS

    entries = {
        f"{architecture}@unit-seed{seed}": {
            "architecture": architecture,
            "seed": seed,
            "run_id": f"{architecture}-{seed}",
            "checkpoint_sha256": f"unit-hash-{architecture}-{seed}",
        }
        for architecture in (*CORE_MODELS, "dilation111")
        for seed in (42, 123, 2026)
    }
    original_resolve = registry.resolve
    monkeypatch.setattr(
        registry,
        "resolve",
        lambda name: entries[name] if name in entries else original_resolve(name),
    )
    freeze["model_ids"] += list(entries)
    freeze["checkpoint_sha256"] = {
        name: entry["checkpoint_sha256"] for name, entry in entries.items()
    }
    freeze_path.write_text(json.dumps(freeze))
    assert validate_freeze(config, ["dcp_guided"], registry)["freeze_id"] == "synthetic-unit-only"
    freeze["dcp_parameters"]["omega"] = 0.96
    freeze_path.write_text(json.dumps(freeze))
    with pytest.raises(ValueError, match="DCP"):
        validate_freeze(config, ["dcp_guided"], registry)
