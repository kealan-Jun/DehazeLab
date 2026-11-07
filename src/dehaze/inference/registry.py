"""Strict registry: neural entries require a completed, traceable real training run."""

import hashlib
import json
from pathlib import Path
from typing import Any

NEURAL_IDS = ("aod_original", "b0", "full", "without_m", "without_c", "without_s", "dilation111")


class ModelUnavailableError(RuntimeError):
    pass


def sha256_file(path: str | Path) -> str:
    checksum = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


class ModelRegistry:
    def __init__(self, path: str | Path = "reports/model_registry.json") -> None:
        self.path = Path(path).resolve()

    def entries(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != 1 or not isinstance(payload.get("models"), list):
            raise ValueError("Unsupported model registry schema")
        result: dict[str, dict[str, Any]] = {}
        for entry in payload["models"]:
            model_id = entry["model_id"]
            if model_id in result:
                raise ValueError(f"Duplicate registry model_id: {model_id}")
            result[model_id] = entry
        return result

    def run_entries(self) -> dict[str, dict[str, Any]]:
        """Keep every independently trained seed addressable as model_id@run_id."""
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        return {entry["run_id"]: entry for entry in payload.get("runs", payload.get("models", []))}

    def resolve(self, model_id: str) -> dict[str, Any]:
        if model_id == "dcp_guided":
            return {
                "model_id": model_id,
                "name": "暗通道先验 + 引导滤波",
                "architecture": model_id,
                "available": True,
                "status": "classical",
                "run_id": "classical-dcp-v1",
                "training_kind": "not_required",
                "weight_sha256": None,
            }
        if "@" in model_id:
            architecture_id, run_id = model_id.split("@", 1)
            entry = self.run_entries().get(run_id)
            if entry is not None and entry.get("model_id") != architecture_id:
                raise ModelUnavailableError(
                    "Requested architecture and archived run identity differ"
                )
        else:
            entry = self.entries().get(model_id)
        if entry is None:
            raise ModelUnavailableError(f"{model_id}: 尚无已完成的真实训练权重")
        if entry.get("training_kind") != "formal_real" or entry.get("status") != "succeeded":
            raise ModelUnavailableError(f"{model_id}: 训练尚未正式完成或属于流程试跑")
        checkpoint = Path(entry.get("checkpoint", ""))
        if not checkpoint.is_absolute():
            checkpoint = self.path.parent / checkpoint
        if not checkpoint.is_file():
            raise ModelUnavailableError(f"{model_id}: 登记的权重文件不存在")
        expected = entry.get("checkpoint_sha256")
        if not expected or sha256_file(checkpoint) != expected:
            raise ModelUnavailableError(f"{model_id}: 权重校验失败")
        if not entry.get("run_id") or entry.get("architecture") not in NEURAL_IDS:
            raise ModelUnavailableError(f"{model_id}: 权重来源或架构登记不完整")
        import torch

        try:
            payload = torch.load(checkpoint, map_location="cpu", weights_only=True)
        except (RuntimeError, ValueError, EOFError) as exc:
            raise ModelUnavailableError(f"{model_id}: 无法读取登记权重") from exc
        if (
            payload.get("schema_version") != 1
            or payload.get("architecture") != entry["architecture"]
        ):
            raise ModelUnavailableError(f"{model_id}: checkpoint architecture or schema mismatch")
        if payload.get("run_id") != entry["run_id"] or payload.get("config_sha256") != entry.get(
            "config_sha256"
        ):
            raise ModelUnavailableError(f"{model_id}: checkpoint run/configuration mismatch")
        if payload.get("training_kind") != "formal_real":
            raise ModelUnavailableError(f"{model_id}: checkpoint is not formal real training")
        return {
            **entry,
            "checkpoint": str(checkpoint),
            "available": True,
            "weight_sha256": expected,
        }

    def list_models(self) -> list[dict[str, Any]]:
        raw = self.entries()
        models = []
        for model_id in (*NEURAL_IDS, "dcp_guided"):
            try:
                entry = self.resolve(model_id)
                models.append({**entry, "name": entry.get("name", model_id), "reason": None})
            except ModelUnavailableError as exc:
                entry = raw.get(model_id, {})
                models.append(
                    {
                        "model_id": model_id,
                        "name": entry.get("name", model_id),
                        "architecture": entry.get("architecture", model_id),
                        "available": False,
                        "reason": str(exc),
                        "run_id": entry.get("run_id"),
                        "weight_sha256": entry.get("checkpoint_sha256"),
                        "status": entry.get("status", "untrained"),
                    }
                )
        return models

    def register(self, entry: dict[str, Any]) -> None:
        if entry.get("status") != "succeeded" or entry.get("training_kind") != "formal_real":
            raise ValueError("Only completed formal real-data runs may be registered")
        checkpoint = Path(entry["checkpoint"])
        if not checkpoint.is_absolute() or sha256_file(checkpoint) != entry["checkpoint_sha256"]:
            raise ValueError("Registration requires absolute checkpoint path and matching SHA256")
        entries = self.entries()
        runs = self.run_entries()
        existing = entries.get(entry["model_id"])
        if (
            existing is None
            or existing.get("status") != "succeeded"
            or existing.get("seed") == entry.get("seed")
            or entry.get("seed") == 42
        ):
            entries[entry["model_id"]] = entry
        runs[entry["run_id"]] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "models": list(entries.values()),
                    "runs": list(runs.values()),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        temporary.replace(self.path)
