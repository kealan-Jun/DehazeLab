"""Real-ITS bounded engineering pilot; never a formal trained model or test score."""

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

from dehaze.data import PairedDehazeDataset
from dehaze.inference.registry import sha256_file
from dehaze.inference.resources import gpu_lease
from dehaze.models import CORE_MODELS, create_model
from dehaze.training.runtime import atomic_json, seed_everything, utc_now
from dehaze.training.trainer import gradient_audit, validate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", default="reports/verification/real_training_pilot.json")
    parser.add_argument("--steps", type=int, default=18)
    args = parser.parse_args()
    if args.steps < 8:
        raise ValueError("Pilot requires at least 8 steps for bounded warm timings")
    device = torch.device("cuda")
    seed_everything(42)
    train = PairedDehazeDataset(args.manifest, "train", patch_size=256, augment=True)
    val = PairedDehazeDataset(args.manifest, "val", patch_size=None, augment=False)
    batch = next(iter(DataLoader(train, batch_size=4, num_workers=0)))
    results: dict[str, Any] = {
        "kind": "real_its_smoke_only_not_formal_research",
        "created_at": utc_now(),
        "manifest_sha256": sha256_file(args.manifest),
        "manifest": str(Path(args.manifest).resolve()),
        "train_samples": len(train),
        "val_samples": len(val),
        "gpu": torch.cuda.get_device_name(),
        "torch": torch.__version__,
        "seed": 42,
        "amp": True,
        "gradient_checks": [],
        "batch_timings": [],
        "validation_timings": [],
    }
    with gpu_lease():
        for name in CORE_MODELS:
            seed_everything(42)
            model = create_model(name).to(device)
            optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
            scaler = torch.amp.GradScaler("cuda")
            hazy, clear = batch["hazy"].to(device), batch["clear"].to(device)
            before = {k: v.detach().clone() for k, v in model.named_parameters()}
            with torch.autocast("cuda"):
                loss = torch.nn.functional.mse_loss(model(hazy), clear)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            norms = gradient_audit(model)
            scaler.step(optimizer)
            scaler.update()
            changed = {
                component: any(
                    not torch.equal(before[k], v)
                    for k, v in model.named_parameters()
                    if k.startswith(component + ".")
                )
                for component in norms
            }
            if not all(changed.values()):
                raise RuntimeError(
                    f"No actual parameter update in enabled component: {name} {changed}"
                )
            results["gradient_checks"].append(
                {
                    "architecture": name,
                    "finite_loss": bool(torch.isfinite(loss)),
                    "component_gradient_norms": norms,
                    "component_updated": changed,
                    "sample_ids": batch["sample_id"],
                }
            )
            val_loader = DataLoader(val, batch_size=1, num_workers=0)
            for _ in range(2):
                validate(model, val_loader, device)
            torch.cuda.synchronize()
            started = time.perf_counter()
            for _ in range(3):
                validate(model, val_loader, device)
            torch.cuda.synchronize()
            total_seconds = time.perf_counter() - started
            results["validation_timings"].append(
                {
                    "architecture": name,
                    "repeats": 3,
                    "samples_each_repeat": len(val),
                    "seconds_per_image_including_decode_metrics": total_seconds / (3 * len(val)),
                    "precision": "float32",
                    "quality_scores": "omitted: engineering pilot, not quality experiment",
                }
            )
            del model, optimizer, scaler, before, hazy, clear, loss
            torch.cuda.empty_cache()
        for batch_size in (4, 8, 16):
            seed_everything(42)
            decode_started = time.perf_counter()
            batches = list(
                DataLoader(
                    train, batch_size=batch_size, shuffle=False, num_workers=0, drop_last=True
                )
            )
            decode_seconds = time.perf_counter() - decode_started
            model = create_model("full").to(device).train()
            optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
            scaler = torch.amp.GradScaler("cuda")
            torch.cuda.reset_peak_memory_stats()
            latencies = []
            for step in range(args.steps):
                current = batches[step % len(batches)]
                torch.cuda.synchronize()
                started = time.perf_counter()
                hazy, clear = current["hazy"].to(device), current["clear"].to(device)
                optimizer.zero_grad(set_to_none=True)
                with torch.autocast("cuda"):
                    loss = torch.nn.functional.mse_loss(model(hazy), clear)
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
                torch.cuda.synchronize()
                latencies.append(time.perf_counter() - started)
            steady = latencies[3:]
            results["batch_timings"].append(
                {
                    "architecture": "full",
                    "batch_size": batch_size,
                    "patch_size": 256,
                    "amp": True,
                    "steps": args.steps,
                    "warmup_discarded": 3,
                    "step_seconds": latencies,
                    "mean_step_seconds": float(np.mean(steady)),
                    "p95_step_seconds": float(np.percentile(steady, 95)),
                    "samples_per_second_training_only": batch_size / float(np.mean(steady)),
                    "single_worker_decode_crop_seconds_per_image": decode_seconds
                    / (len(batches) * batch_size),
                    "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(),
                    "timing_scope": "repeated actual ITS decoded crops; copy+forward+MSE+backward+Adam; separate serialdecode estimate",
                }
            )
            del model, optimizer, scaler, batches, hazy, clear, loss
            torch.cuda.empty_cache()
    atomic_json(Path(args.output), results)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
