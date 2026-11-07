"""Tiny synthetic runs exercise state recovery, not formal experiments."""

import json

import numpy as np
import torch
from PIL import Image

from dehaze.training import train_model


def fixture_config(tmp_path):
    rows = []
    rng = np.random.default_rng(42)
    for index in range(6):
        clear = rng.integers(0, 150, (20, 22, 3), dtype=np.uint8)
        hazy = np.rint(clear.astype(float) * 0.6 + 255 * 0.4).astype(np.uint8)
        paths = []
        for label, array in (("hazy", hazy), ("clear", clear)):
            path = tmp_path / f"{label}-{index}.png"
            Image.fromarray(array).save(path)
            paths.append(str(path))
        rows.append(
            {
                "sample_id": f"synthetic-{index}",
                "source_subset": "synthetic_fixture",
                "source_version": "unit-only-v1",
                "clean_id": f"clean-{index}",
                "group_id": f"group-{index}",
                "hazy_path": paths[0],
                "clear_path": paths[1],
                "split": "train" if index < 4 else "val",
                "width": 22,
                "height": 20,
            }
        )
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return {
        "model": {"name": "full"},
        "data": {"manifest": str(manifest)},
        "training": {
            "epochs": 2,
            "batch_size": 2,
            "patch_size": 16,
            "lr": 1e-4,
            "seed": 42,
            "device": "cpu",
            "num_workers": 0,
            "amp": False,
            "accumulation_steps": 1,
            "validation_every": 1,
            "lr_schedule": "cosine",
        },
        "paths": {"run_root": str(tmp_path / "runs"), "registry": str(tmp_path / "registry.json")},
        "protocol": {"formal": False, "validation_selection": "mean_per_image_psnr"},
    }


def test_epoch_resume_state_and_updates(tmp_path, monkeypatch) -> None:
    from dehaze.training import trainer

    config = fixture_config(tmp_path)
    complete_dir = train_model(config)
    complete = torch.load(complete_dir / "last.pt", weights_only=True)
    original_save = trainer.save_checkpoint

    def stop_after_epoch_one(path, payload):
        original_save(path, payload)
        if path.name == "last.pt" and payload["epoch"] == 1:
            raise KeyboardInterrupt("unit test interruption at completed epoch boundary")

    monkeypatch.setattr(trainer, "save_checkpoint", stop_after_epoch_one)
    try:
        train_model(config)
    except KeyboardInterrupt:
        pass
    run_dirs = [p for p in (tmp_path / "runs").iterdir() if p != complete_dir]
    assert len(run_dirs) == 1
    interrupted_dir = run_dirs[0]
    monkeypatch.setattr(trainer, "save_checkpoint", original_save)
    resumed_dir = train_model(config, interrupted_dir / "last.pt")
    resumed = torch.load(resumed_dir / "last.pt", weights_only=True)
    assert resumed["completed_updates"] == complete["completed_updates"] == 4
    assert resumed["epoch"] == 2
    for key, value in complete["model"].items():
        assert torch.equal(value, resumed["model"][key]), key
    assert not (tmp_path / "registry.json").exists()
    status = json.loads((resumed_dir / "status.json").read_text())
    assert status["training_kind"] == "smoke_only" and status["status"] == "succeeded"


def test_formal_cannot_use_synthetic_data(tmp_path) -> None:
    import pytest

    config = fixture_config(tmp_path)
    config["protocol"]["formal"] = True
    with pytest.raises(ValueError, match="ITS"):
        train_model(config)
