"""Synthetic engineering probe, explicitly excluded from formal research evidence."""

import argparse
import json
import time
from contextlib import nullcontext
from pathlib import Path

import torch

from dehaze.inference.resources import gpu_lease
from dehaze.models import CORE_MODELS, create_model
from dehaze.training.runtime import atomic_json, seed_everything, utc_now
from dehaze.training.trainer import gradient_audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--steps", type=int, default=5)
    parser.add_argument("--output", default="reports/verification/model_smoke.json")
    args = parser.parse_args()
    if min(args.batch_size, args.size, args.steps) < 1:
        raise ValueError("Probe dimensions and steps must be positive")
    device = torch.device(args.device)
    shape = (args.batch_size, 3, args.size, args.size)
    observations = []
    lease = gpu_lease() if device.type == "cuda" else nullcontext()
    with lease:
        for name in (*CORE_MODELS, "dilation111"):
            seed_everything(42)
            model = create_model(name).to(device)
            optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
            hazy = torch.rand(shape, device=device) * 0.4 + 0.5
            clear = torch.rand_like(hazy) * 0.4
            if device.type == "cuda":
                torch.cuda.reset_peak_memory_stats(device)
            elapsed = []
            norms = None
            for index in range(args.steps):
                if device.type == "cuda":
                    torch.cuda.synchronize(device)
                started = time.perf_counter()
                optimizer.zero_grad(set_to_none=True)
                output = model(hazy)
                loss = torch.nn.functional.mse_loss(output, clear)
                loss.backward()
                if index == 0:
                    norms = gradient_audit(model)
                optimizer.step()
                if device.type == "cuda":
                    torch.cuda.synchronize(device)
                elapsed.append(time.perf_counter() - started)
            k = model.predict_k(hazy).detach()
            observation = {
                "architecture": name,
                "parameters": sum(p.numel() for p in model.parameters()),
                "input_bchw": shape,
                "finite_loss": bool(torch.isfinite(loss)),
                "finite_output": bool(torch.isfinite(output).all()),
                "output_shape_matches": output.shape == hazy.shape,
                "component_gradient_norms": norms,
                "k_min": float(k.min()),
                "k_max": float(k.max()),
                "optimizer_steps": args.steps,
                "step_seconds": elapsed,
                "mean_seconds_excluding_first": sum(elapsed[1:]) / max(1, len(elapsed) - 1),
                "peak_cuda_allocated_bytes": torch.cuda.max_memory_allocated(device)
                if device.type == "cuda"
                else None,
            }
            observations.append(observation)
            print(json.dumps(observation), flush=True)
            del model, optimizer, hazy, clear, output, loss, k
            if device.type == "cuda":
                torch.cuda.empty_cache()
    atomic_json(
        Path(args.output),
        {
            "kind": "synthetic_engineering_probe_not_research",
            "created_at": utc_now(),
            "seed": 42,
            "device": str(device),
            "precision": "float32",
            "torch": torch.__version__,
            "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
            "observations": observations,
        },
    )


if __name__ == "__main__":
    main()
