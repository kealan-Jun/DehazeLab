"""Synchronized warmed latency and explicit convolution MAC convention."""

import platform
import time
import uuid
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from dehaze.inference import InferencePipeline, ModelRegistry
from dehaze.inference.resources import gpu_lease
from dehaze.models.dcp import dehaze_dcp
from dehaze.training.runtime import atomic_json, utc_now

from .io import guard_artifact_path


def convolution_macs(model: nn.Module, tensor: torch.Tensor) -> int:
    macs = 0

    def hook(module: nn.Module, inputs: tuple[Any, ...], output: torch.Tensor) -> None:
        nonlocal macs
        del inputs
        if isinstance(module, nn.Conv2d):
            kernel_area = module.kernel_size[0] * module.kernel_size[1]
            macs += output.numel() * (module.in_channels // module.groups) * kernel_area

    handles = [
        layer.register_forward_hook(hook)
        for layer in model.modules()
        if isinstance(layer, nn.Conv2d)
    ]
    try:
        with torch.inference_mode():
            model(tensor)
    finally:
        for handle in handles:
            handle.remove()
    return macs


def benchmark_models(
    config: dict[str, Any], model_ids: list[str], *, destination: str | Path | None = None
) -> Path:
    registry = ModelRegistry(config["registry"])
    b = config["benchmark"]
    shape = tuple(b["shape"])
    if len(shape) != 4 or shape[0] != 1 or shape[1] != 3:
        raise ValueError("Benchmark requires fixed [1,3,H,W] RGB shape")
    warmup, repeats = int(b["warmup"]), int(b["repeats"])
    if warmup < 1 or repeats < 2:
        raise ValueError("Benchmark requires warmup>=1 and repeats>=2")
    if b.get("precision") != "float32":
        raise ValueError("Only declared float32 precision is implemented")
    pipeline = InferencePipeline(registry, config.get("device", "cpu"))
    guard_artifact_path(destination if destination is not None else config["output_root"])
    results = []
    for model_id in model_ids:
        entry = registry.resolve(model_id)
        lease = (
            gpu_lease(pipeline.gpu_lock)
            if pipeline.device.type == "cuda" and model_id != "dcp_guided"
            else nullcontext()
        )
        with lease:
            if model_id == "dcp_guided":
                array = np.full((shape[2], shape[3], 3), 0.5, np.float32)
                call = partial(dehaze_dcp, array)
                parameters, macs, actual_device = 0, None, "cpu"
            else:
                model = pipeline._load(entry)
                tensor = torch.full(shape, 0.5, dtype=torch.float32, device=pipeline.device)
                call = partial(model, tensor)
                parameters = sum(parameter.numel() for parameter in model.parameters())
                macs = convolution_macs(model, tensor)
                actual_device = str(pipeline.device)

            def synchronize(actual_device: str = actual_device) -> None:
                if actual_device.startswith("cuda"):
                    torch.cuda.synchronize(pipeline.device)

            with torch.inference_mode():
                for _ in range(warmup):
                    call()
                synchronize()
                if actual_device.startswith("cuda"):
                    torch.cuda.reset_peak_memory_stats(pipeline.device)
                latencies = []
                for _ in range(repeats):
                    synchronize()
                    started = time.perf_counter()
                    call()
                    synchronize()
                    latencies.append(time.perf_counter() - started)
        results.append(
            {
                "model_id": model_id,
                "run_id": entry["run_id"],
                "weight_sha256": entry.get("weight_sha256"),
                "device": actual_device,
                "shape_bchw": shape,
                "precision": "float32",
                "layout": "NCHW contiguous" if model_id != "dcp_guided" else "HWC RGB NumPy",
                "torch_num_threads": torch.get_num_threads(),
                "cudnn_allow_tf32": torch.backends.cudnn.allow_tf32,
                "matmul_allow_tf32": torch.backends.cuda.matmul.allow_tf32,
                "cudnn_benchmark": torch.backends.cudnn.benchmark,
                "cudnn_deterministic": torch.backends.cudnn.deterministic,
                "parameters": parameters,
                "convolution_macs": macs,
                "convolution_flops": 2 * macs if macs is not None else None,
                "mac_convention": "Conv2d multiply-accumulate only; excludes activation, attention pool, interpolation, restoration",
                "warmup": warmup,
                "repeats": repeats,
                "latencies_seconds": latencies,
                "mean_seconds": float(np.mean(latencies)),
                "median_seconds": float(np.median(latencies)),
                "p95_seconds": float(np.percentile(latencies, 95)),
                "throughput_images_per_second": 1 / float(np.mean(latencies)),
                "peak_allocated_cuda_bytes": torch.cuda.max_memory_allocated(pipeline.device)
                if actual_device.startswith("cuda")
                else None,
                "scope": "cached model forward only; excludes decode/normalize/PNG/write and registry SHA validation",
                "input": "constant artificial timing probe, not quality/research image",
            }
        )
    destination = (
        Path(destination)
        if destination is not None
        else (
            Path(config["output_root"])
            / f"benchmark-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}.json"
        )
    )
    if destination.exists():
        raise ValueError("Existing benchmark is immutable; verify it before skipping")
    guard_artifact_path(destination)
    atomic_json(
        destination,
        {
            "status": "succeeded",
            "created_at": utc_now(),
            "torch": torch.__version__,
            "cuda": torch.version.cuda,
            "cpu_machine": platform.machine(),
            "cpu_processor": platform.processor(),
            "benchmark_protocol": {**b, "requested_device": str(pipeline.device)},
            "gpu": torch.cuda.get_device_name(pipeline.device)
            if pipeline.device.type == "cuda"
            else None,
            "gpu_properties": {
                "uuid": str(torch.cuda.get_device_properties(pipeline.device).uuid),
                "total_memory_bytes": torch.cuda.get_device_properties(
                    pipeline.device
                ).total_memory,
                "compute_capability": list(torch.cuda.get_device_capability(pipeline.device)),
            }
            if pipeline.device.type == "cuda"
            else None,
            "models": results,
        },
    )
    return destination
