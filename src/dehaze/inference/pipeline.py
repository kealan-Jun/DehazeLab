"""One preprocessing/inference/output path for Web, CLI and final evaluation."""

import os
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image, ImageOps
from torch import nn

from dehaze.models import create_model
from dehaze.models.dcp import DCPParameters, dehaze_dcp

from .registry import ModelRegistry, ModelUnavailableError
from .resources import DEFAULT_GPU_LOCK, gpu_lease

PREPROCESSING = {
    "color_space": "RGB",
    "range": [0, 1],
    "exif": "transpose",
    "resize": None,
    "spatial": "exact skip-size bilinear align_corners=False",
}
OUTPUT_PROCESSING = {"clip": [0, 1], "png_quantization": "round to nearest uint8"}


class InferencePipeline:
    def __init__(
        self,
        registry: ModelRegistry,
        device: str = "cpu",
        gpu_lock: str | Path = DEFAULT_GPU_LOCK,
        max_cached_models: int = 1,
    ) -> None:
        if max_cached_models < 1:
            raise ValueError("max_cached_models must be positive")
        self.registry = registry
        self.device = torch.device(device)
        if self.device.type == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but unavailable; no silent device fallback")
        self.gpu_lock = gpu_lock
        self.max_cached_models = max_cached_models
        self._models: OrderedDict[str, nn.Module] = OrderedDict()
        self._mutex = threading.RLock()

    def _load(self, entry: dict[str, Any]) -> nn.Module:
        key = str(entry["checkpoint_sha256"])
        if key in self._models:
            self._models.move_to_end(key)
            return self._models[key]
        payload = torch.load(entry["checkpoint"], map_location="cpu", weights_only=True)
        if (
            payload.get("schema_version") != 1
            or payload.get("architecture") != entry["architecture"]
        ):
            raise ModelUnavailableError("Checkpoint schema or architecture does not match registry")
        if (
            payload.get("run_id") != entry["run_id"]
            or payload.get("training_kind") != "formal_real"
        ):
            raise ModelUnavailableError(
                "Checkpoint run identity or training provenance does not match registry"
            )
        if payload.get("config_sha256") != entry.get("config_sha256"):
            raise ModelUnavailableError("Checkpoint configuration checksum does not match registry")
        model = create_model(entry["architecture"])
        try:
            model.load_state_dict(payload["model"], strict=True)
        except (RuntimeError, KeyError) as exc:
            raise ModelUnavailableError(
                f"Checkpoint parameters do not match architecture: {exc}"
            ) from exc
        model.to(self.device).eval()
        self._models[key] = model
        while len(self._models) > self.max_cached_models:
            self._models.popitem(last=False)
        return model

    def predict_array(self, model_id: str, image: Image.Image) -> tuple[np.ndarray, dict[str, Any]]:
        """Return clipped float RGB HWC before PNG quantization, plus real metadata."""
        started = time.perf_counter()
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        values = np.asarray(rgb, dtype=np.float32) / 255.0
        entry = self.registry.resolve(model_id)
        context = gpu_lease(self.gpu_lock) if self.device.type == "cuda" else nullcontext()
        with self._mutex, context:
            preprocessing_seconds = time.perf_counter() - started
            inference_started = time.perf_counter()
            if model_id == "dcp_guided":
                output = dehaze_dcp(values)
                actual_device = "cpu"
            else:
                model = self._load(entry)
                tensor = (
                    torch.from_numpy(values.transpose(2, 0, 1).copy()).unsqueeze(0).to(self.device)
                )
                if self.device.type == "cuda":
                    torch.cuda.synchronize(self.device)
                with torch.inference_mode():
                    restored = model(tensor)
                if self.device.type == "cuda":
                    torch.cuda.synchronize(self.device)
                output = restored[0].float().cpu().numpy().transpose(1, 2, 0)
                actual_device = str(self.device)
            inference_seconds = time.perf_counter() - inference_started
        if output.shape != values.shape or not np.isfinite(output).all():
            raise RuntimeError("Model produced nonfinite values or changed image dimensions")
        metadata = {
            "model_id": model_id,
            "architecture": entry["architecture"],
            "run_id": entry["run_id"],
            "weight_sha256": entry.get("weight_sha256"),
            "width": rgb.width,
            "height": rgb.height,
            "elapsed_seconds": time.perf_counter() - started,
            "preprocessing_seconds": preprocessing_seconds,
            "inference_seconds": inference_seconds,
            "device": actual_device,
            "preprocessing": PREPROCESSING,
            "output_processing": OUTPUT_PROCESSING,
        }
        if model_id == "dcp_guided":
            metadata["parameters"] = DCPParameters().to_dict()
        return np.clip(output, 0.0, 1.0), metadata

    def infer_pil(self, model_id: str, image: Image.Image) -> tuple[Image.Image, dict[str, Any]]:
        output, metadata = self.predict_array(model_id, image)
        return Image.fromarray(np.rint(output * 255).astype(np.uint8)), metadata

    def infer_image(
        self, model_id: str, input_path: str | Path, output_path: str | Path
    ) -> dict[str, Any]:
        with Image.open(input_path) as image:
            image.load()
            output, metadata = self.infer_pil(model_id, image)
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
        try:
            write_started = time.perf_counter()
            with temporary.open("wb") as handle:
                output.save(handle, format="PNG")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(destination)
            metadata["write_seconds"] = time.perf_counter() - write_started
        finally:
            temporary.unlink(missing_ok=True)
        metadata["output_path"] = str(destination.resolve())
        return metadata


def infer_image(
    registry: ModelRegistry,
    model_id: str,
    input_path: str | Path,
    output_path: str | Path,
    device: str = "cpu",
) -> dict[str, Any]:
    return InferencePipeline(registry, device).infer_image(model_id, input_path, output_path)
