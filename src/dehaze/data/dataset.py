"""RGB paired data with spatially synchronized training augmentation."""

import json
import random
from pathlib import Path
from typing import Literal

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset


def load_manifest(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    required = {
        "sample_id",
        "source_subset",
        "source_version",
        "clean_id",
        "group_id",
        "hazy_path",
        "clear_path",
        "split",
        "width",
        "height",
    }
    for row in rows:
        missing = required.difference(row)
        if missing:
            raise ValueError(f"Manifest row missing {sorted(missing)}")
    ids = [row["sample_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Manifest has duplicate sample IDs")
    grouped: dict[str, set[str]] = {}
    for row in rows:
        grouped.setdefault(row["group_id"], set()).add(row["split"])
    if any(len(splits) > 1 for splits in grouped.values()):
        raise ValueError("A group appears in multiple splits")
    content_splits: dict[str, set[str]] = {}
    for row in rows:
        if row.get("clear_pixel_sha256"):
            content_splits.setdefault(row["clear_pixel_sha256"], set()).add(row["split"])
    if any(len(splits) > 1 for splits in content_splits.values()):
        raise ValueError("A clear-image identity appears in multiple splits")
    return rows


class PairedDehazeDataset(Dataset):
    """Each item is a dict with hazy/clear CHW float tensors and sample_id.

    Validation/test retain complete dimensions. Training reflect-padding of small
    images and random crop/flip use identical coordinates for both images. Loader
    worker seeds must be set by the experiment driver for reproducible randomness.
    """

    def __init__(
        self, manifest: str | Path, split: str, patch_size: int | None = 256, augment: bool = True
    ):
        self.rows = [r for r in load_manifest(manifest) if r["split"] == split]
        if not self.rows:
            raise ValueError(f"No samples in split {split!r}")
        if any(not r["clear_path"] for r in self.rows):
            raise ValueError("A paired dataset cannot include unreferenced photos")
        self.split = split
        self.patch_size = patch_size if split == "train" else None
        if self.patch_size is not None and self.patch_size < 1:
            raise ValueError("patch_size must be positive")
        self.augment = augment and split == "train"

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        with Image.open(row["hazy_path"]) as image:
            hazy = np.array(image.convert("RGB"), dtype=np.float32) / 255.0
        with Image.open(row["clear_path"]) as image:
            clear = np.array(image.convert("RGB"), dtype=np.float32) / 255.0
        if hazy.shape != clear.shape or hazy.shape[:2] != (row["height"], row["width"]):
            raise ValueError(f"Image dimensions changed after audit: {row['sample_id']}")
        if self.patch_size:
            p = self.patch_size
            pad_h, pad_w = max(0, p - hazy.shape[0]), max(0, p - hazy.shape[1])
            if pad_h or pad_w:
                pads = ((0, pad_h), (0, pad_w), (0, 0))
                mode: Literal["reflect", "edge"] = "reflect" if min(hazy.shape[:2]) > 1 else "edge"
                hazy, clear = np.pad(hazy, pads, mode=mode), np.pad(clear, pads, mode=mode)
            y = random.randrange(hazy.shape[0] - p + 1)
            x = random.randrange(hazy.shape[1] - p + 1)
            hazy, clear = hazy[y : y + p, x : x + p], clear[y : y + p, x : x + p]
        if self.augment:
            if random.random() < 0.5:
                hazy, clear = hazy[:, ::-1], clear[:, ::-1]
            if random.random() < 0.5:
                hazy, clear = hazy[::-1], clear[::-1]
        return {
            "hazy": torch.from_numpy(hazy.transpose(2, 0, 1).copy()),
            "clear": torch.from_numpy(clear.transpose(2, 0, 1).copy()),
            "sample_id": row["sample_id"],
        }
