import json

import numpy as np
import pytest
import torch
from PIL import Image

from dehaze.inference import InferencePipeline, ModelRegistry, ModelUnavailableError
from dehaze.inference.registry import sha256_file
from dehaze.models import create_model


def test_unavailable_neural_and_real_classical_pipeline(tmp_path) -> None:
    registry = ModelRegistry(tmp_path / "registry.json")
    assert not next(entry for entry in registry.list_models() if entry["model_id"] == "full")[
        "available"
    ]
    pipeline = InferencePipeline(registry)
    source = Image.fromarray(
        np.random.default_rng(4).integers(100, 255, (19, 31, 3), dtype=np.uint8)
    )
    with pytest.raises(ModelUnavailableError):
        pipeline.infer_pil("full", source)
    output, metadata = pipeline.infer_pil("dcp_guided", source)
    assert output.size == source.size
    assert metadata["run_id"] == "classical-dcp-v1"
    input_path, output_path = tmp_path / "input.png", tmp_path / "output.png"
    source.save(input_path)
    pipeline.infer_image("dcp_guided", input_path, output_path)
    assert np.array_equal(np.asarray(Image.open(output_path)), np.asarray(output))


def test_registry_strict_schema_state_and_checksum(tmp_path) -> None:
    # Explicit synthetic unit checkpoint; never written to the project's registry.
    checkpoint = tmp_path / "unit-fixture.pt"
    payload = {
        "schema_version": 1,
        "architecture": "full",
        "run_id": "unit-fixture",
        "training_kind": "formal_real",
        "config_sha256": "unit-config",
        "model": create_model("full").state_dict(),
    }
    torch.save(payload, checkpoint)
    entry = {
        "model_id": "full",
        "architecture": "full",
        "run_id": "unit-fixture",
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": sha256_file(checkpoint),
        "status": "succeeded",
        "training_kind": "formal_real",
        "config_sha256": "unit-config",
    }
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"schema_version": 1, "models": [entry]}))
    registry = ModelRegistry(registry_path)
    image = Image.fromarray(np.full((21, 19, 3), 180, np.uint8))
    first = np.asarray(InferencePipeline(registry).infer_pil("full", image)[0])
    second = np.asarray(InferencePipeline(registry).infer_pil("full", image)[0])
    assert np.array_equal(first, second)
    entry["architecture"] = "b0"
    registry_path.write_text(json.dumps({"schema_version": 1, "models": [entry]}))
    with pytest.raises(ModelUnavailableError, match="architecture"):
        InferencePipeline(registry).infer_pil("full", image)
    checkpoint.write_bytes(b"corrupt")
    with pytest.raises(ModelUnavailableError, match="校验"):
        registry.resolve("full")


def test_registry_preserves_seed_runs_and_primary_entry(tmp_path) -> None:
    registry = ModelRegistry(tmp_path / "registry.json")
    for seed in (42, 123, 2026):
        checkpoint = tmp_path / f"unit-seed-{seed}.pt"
        run_id = f"synthetic-unit-run-{seed}"
        payload = {
            "schema_version": 1,
            "architecture": "full",
            "run_id": run_id,
            "training_kind": "formal_real",
            "config_sha256": f"unit-config-{seed}",
            "model": create_model("full").state_dict(),
        }
        torch.save(payload, checkpoint)
        registry.register(
            {
                "model_id": "full",
                "architecture": "full",
                "run_id": run_id,
                "checkpoint": str(checkpoint),
                "checkpoint_sha256": sha256_file(checkpoint),
                "status": "succeeded",
                "training_kind": "formal_real",
                "seed": seed,
                "config_sha256": f"unit-config-{seed}",
            }
        )
    assert registry.resolve("full")["seed"] == 42
    assert len(registry.run_entries()) == 3
    assert registry.resolve("full@synthetic-unit-run-123")["seed"] == 123
