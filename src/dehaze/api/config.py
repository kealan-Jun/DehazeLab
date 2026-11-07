"""Validated local service limits, independent of training configuration."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class ServingConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1024, le=65535)
    storage_root: Path = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/storage")
    registry_path: Path = Path("reports/model_registry.json")
    reports_root: Path = Path("reports")
    frontend_dist: Path = Path("frontend/dist")
    device: str = "cpu"
    queue_limit: int = Field(default=32, ge=1, le=128)
    max_batch_files: int = Field(default=16, ge=1, le=64)
    max_models_per_request: int = Field(default=4, ge=1, le=8)
    max_file_bytes: int = Field(default=12 * 1024 * 1024, ge=1024)
    max_pixels: int = Field(default=24_000_000, ge=1024)
    retention_days: float = Field(default=7, gt=0, le=90)
    timeout_seconds: float = Field(default=300, gt=0)
    retry_limit: int = Field(default=2, ge=0, le=5)
    min_free_bytes: int = Field(default=80 * 1024**3, ge=0)

    @model_validator(mode="after")
    def local_paths(self) -> ServingConfig:
        if not self.storage_root.is_absolute():
            raise ValueError("storage_root must be an absolute SSD path")
        if str(self.storage_root).startswith("/mnt/"):
            raise ValueError("SQLite and live jobs must stay on the local SSD")
        if self.device not in {"cpu", "cuda"}:
            raise ValueError("device must be cpu or cuda")
        return self


def load_serving_config(path: Path) -> ServingConfig:
    with path.open(encoding="utf-8") as handle:
        return ServingConfig.model_validate(yaml.safe_load(handle))
