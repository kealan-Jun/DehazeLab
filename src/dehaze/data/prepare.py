"""Explicit paired manifest and split audit; suspicious alignment fails closed."""

import csv
import hashlib
import json
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from .download import sha256_file
from .storage import NAS_ROOT, check_local_space, verify_nas

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


def image_identity(path: Path) -> dict:
    if path.is_relative_to(NAS_ROOT):
        verify_nas(path)
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        width, height = rgb.size
        pixels = np.array(rgb)
        small = np.array(rgb.convert("L").resize((9, 8), Image.Resampling.LANCZOS))
        bits = (small[:, 1:] > small[:, :-1]).reshape(-1)
        dhash = sum(int(bit) << i for i, bit in enumerate(bits))
    return {
        "width": width,
        "height": height,
        "sha256": sha256_file(path),
        "pixel_sha256": hashlib.sha256(
            f"{width}x{height}:RGB:".encode() + pixels.tobytes()
        ).hexdigest(),
        "dhash": f"{dhash:016x}",
    }


@lru_cache(maxsize=128)
def _edge_array(path: str, size: int, modified_ns: int) -> tuple[np.ndarray, np.ndarray]:
    """Bounded audit memoization: adjacent haze variants reuse the same clear."""
    with Image.open(path) as image:
        array = np.array(image.convert("L").resize((128, 128)), dtype=np.float64)
    return array, np.hypot(*np.gradient(array)).reshape(-1)


def edge_correlation(hazy: Path, clear: Path) -> float:
    """Content sanity signal, not a quality measure or proof of correct pairing."""
    arrays, gradients = [], []
    for path in (hazy, clear):
        stat = path.stat()
        array, gradient = _edge_array(str(path), stat.st_size, stat.st_mtime_ns)
        arrays.append(array)
        gradients.append(gradient)
    if min(np.std(g) for g in gradients) < 1e-10:
        return 1.0 if np.allclose(arrays[0], arrays[1]) else 0.0
    return float(np.corrcoef(gradients[0], gradients[1])[0, 1])


def explicit_pairs(
    hazy_dir: Path, clear_dir: Path, mapping_csv: Path | None = None, filename_rule: str = "exact"
) -> tuple[list[tuple[Path, Path]], list[dict]]:
    """Build keyed mappings, never sorted zip.

    `exact` is intended for author-rearranged paired archives. `reside_parameters`
    is opt-in and uses an anchored numeric-suffix rule, with every target checked.
    Its use must be justified against actual archive evidence in provenance.
    """
    hazy_files = sorted(p for p in hazy_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTENSIONS)
    clear_files = sorted(p for p in clear_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTENSIONS)
    if not hazy_files or not clear_files:
        raise ValueError("Expected nonempty hazy and clear image directories")
    errors: list[dict] = []
    lookup = defaultdict(list)
    for path in clear_files:
        lookup[path.stem].append(path)
    csv_map = {}
    if mapping_csv:
        with mapping_csv.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = row["hazy_path"]
                if key in csv_map:
                    raise ValueError(f"Duplicate mapping entry {key}")
                csv_map[key] = row["clear_path"]
    pairs = []
    for hazy in hazy_files:
        if mapping_csv:
            name = hazy.relative_to(hazy_dir).as_posix()
            clear_name = csv_map.get(name)
            clear = (clear_dir / clear_name).resolve() if clear_name else None
            if (
                clear is None
                or not clear.is_relative_to(clear_dir.resolve())
                or not clear.is_file()
            ):
                errors.append({"kind": "missing_explicit_pair", "hazy_path": str(hazy)})
                continue
        else:
            stem = hazy.stem
            if filename_rule == "reside_parameters":
                import re

                match = re.fullmatch(r"(.+)_([0-9]+(?:\.[0-9]+)?)_([0-9]+(?:\.[0-9]+)?)", stem)
                if not match:
                    errors.append({"kind": "unrecognized_filename", "hazy_path": str(hazy)})
                    continue
                stem = match.group(1)
            choices = lookup.get(stem, [])
            if len(choices) != 1:
                errors.append(
                    {
                        "kind": "missing_or_ambiguous_pair",
                        "hazy_path": str(hazy),
                        "clean_key": stem,
                        "candidate_count": len(choices),
                    }
                )
                continue
            clear = choices[0]
        pairs.append((hazy.resolve(), clear.resolve()))
    return pairs, errors


def prepare_manifest(
    subsets: list[dict],
    output_dir: Path,
    report_dir: Path,
    provenance: dict,
    seed: int = 42,
    val_fraction: float = 0.1,
    scene_groups: dict | None = None,
    progress: Callable[[dict], None] | None = None,
) -> dict:
    """Audit all pairs and jointly enforce cross-split clean-image isolation.

    A subset dict uses source_subset,source_version,hazy_dir,clear_dir plus optional
    mapping_csv,filename_rule. Provenance is an external evidence record; it does
    not automatically become verified through successful image decoding.
    """
    if not 0 < val_fraction < 1:
        raise ValueError("Validation fraction must lie between 0 and 1")
    check_local_space()
    cache = {}
    rows, errors, warnings, excluded = [], [], [], []
    for spec in subsets:
        for directory in (spec["hazy_dir"], spec["clear_dir"]):
            if Path(directory).is_relative_to(NAS_ROOT):
                verify_nas(Path(directory))
        pairs, pairing_errors = explicit_pairs(
            Path(spec["hazy_dir"]),
            Path(spec["clear_dir"]),
            Path(spec["mapping_csv"]) if spec.get("mapping_csv") else None,
            spec.get("filename_rule", "exact"),
        )
        errors.extend(pairing_errors)
        for pair_index, (hazy, clear) in enumerate(pairs, start=1):
            if progress and (pair_index == 1 or pair_index % 1000 == 0 or pair_index == len(pairs)):
                progress(
                    {
                        "stage": "pair_audit",
                        "source_subset": spec["source_subset"],
                        "attempted": pair_index - 1,
                        "total_pairs": len(pairs),
                    }
                )
            sample_id = f"{spec['source_subset']}:{hazy.relative_to(Path(spec['hazy_dir']).resolve()).as_posix()}"
            try:
                for path in (hazy, clear):
                    if str(path) not in cache:
                        cache[str(path)] = image_identity(path)
                hi, ci = cache[str(hazy)], cache[str(clear)]
                if (hi["width"], hi["height"]) != (ci["width"], ci["height"]):
                    errors.append(
                        {
                            "kind": "alignment_requires_verified_processing",
                            "sample_id": sample_id,
                            "hazy_path": str(hazy),
                            "clear_path": str(clear),
                            "hazy_size": [hi["width"], hi["height"]],
                            "clear_size": [ci["width"], ci["height"]],
                        }
                    )
                    continue
                if min(hi["width"], hi["height"]) < 8:
                    errors.append({"kind": "abnormal_size", "sample_id": sample_id})
                    continue
                correlation = edge_correlation(hazy, clear)
                if correlation < 0.15:
                    warnings.append(
                        {
                            "kind": "content_pairing_review",
                            "sample_id": sample_id,
                            "edge_correlation": correlation,
                            "hazy_path": str(hazy),
                            "clear_path": str(clear),
                        }
                    )
                clean_id = f"{spec['source_subset']}:clean:{ci['pixel_sha256']}"
                group_id = (scene_groups or {}).get(str(clear)) or f"clear:{ci['pixel_sha256']}"
                rows.append(
                    {
                        "sample_id": sample_id,
                        "source_subset": spec["source_subset"],
                        "source_version": spec["source_version"],
                        "clean_id": clean_id,
                        "group_id": group_id,
                        "hazy_path": str(hazy),
                        "clear_path": str(clear),
                        "split": "test" if spec["source_subset"] == "SOTS-Indoor" else "unassigned",
                        "width": hi["width"],
                        "height": hi["height"],
                        "hazy_sha256": hi["sha256"],
                        "clear_sha256": ci["sha256"],
                        "hazy_pixel_sha256": hi["pixel_sha256"],
                        "clear_pixel_sha256": ci["pixel_sha256"],
                        "alignment": "same_dimensions_no_resize",
                        "edge_correlation": correlation,
                        "clear_dhash": ci["dhash"],
                        "usage": "final_test"
                        if spec["source_subset"] == "SOTS-Indoor"
                        else "development",
                    }
                )
                if spec.get("source_archive"):
                    rows[-1].update(
                        {
                            "source_archive": spec["source_archive"],
                            "source_archive_sha256": spec.get("source_archive_sha256"),
                            "hazy_archive_member": str(
                                Path(spec.get("hazy_archive_prefix", ""))
                                / hazy.relative_to(Path(spec["hazy_dir"]).resolve())
                            ),
                            "clear_archive_member": str(
                                Path(spec.get("clear_archive_prefix", ""))
                                / clear.relative_to(Path(spec["clear_dir"]).resolve())
                            ),
                            "post_extract_processing": spec.get("post_extract_processing", "none"),
                        }
                    )
            except (OSError, ValueError, SyntaxError) as error:
                errors.append(
                    {"kind": "corrupt_image", "sample_id": sample_id, "detail": str(error)}
                )
    tests = {r["clear_pixel_sha256"] for r in rows if r["split"] == "test"}
    test_hazy = {r["hazy_pixel_sha256"] for r in rows if r["split"] == "test"}
    kept = []
    for row in rows:
        if row["split"] != "test" and (
            row["clear_pixel_sha256"] in tests or row["hazy_pixel_sha256"] in test_hazy
        ):
            excluded.append(
                {"sample_id": row["sample_id"], "reason": "exact_training_test_content_overlap"}
            )
        else:
            kept.append(row)
    rows = kept
    groups = sorted({r["group_id"] for r in rows if r["split"] != "test"})
    random.Random(seed).shuffle(groups)
    val_count = max(1, round(len(groups) * val_fraction)) if len(groups) > 1 else 0
    val_groups = set(groups[:val_count])
    for row in rows:
        if row["split"] != "test":
            row["split"] = "val" if row["group_id"] in val_groups else "train"
    split_groups = {
        s: {r["group_id"] for r in rows if r["split"] == s} for s in ("train", "val", "test")
    }
    intersections = {
        f"{a}/{b}": sorted(split_groups[a] & split_groups[b])
        for a, b in (("train", "val"), ("train", "test"), ("val", "test"))
    }
    if any(intersections.values()):
        errors.append({"kind": "cross_split_group_overlap", "intersections": intersections})
    split_clear = {
        s: {r["clear_pixel_sha256"] for r in rows if r["split"] == s} for s in split_groups
    }
    clear_intersections = {
        f"{a}/{b}": sorted(split_clear[a] & split_clear[b])
        for a, b in (("train", "val"), ("train", "test"), ("val", "test"))
    }
    if any(clear_intersections.values()):
        errors.append(
            {"kind": "cross_split_clear_content_overlap", "intersections": clear_intersections}
        )
    unique = {r["clear_pixel_sha256"]: r for r in rows}
    near = []
    images = list(unique.values())
    for i, a in enumerate(images):
        for b in images[i + 1 :]:
            if a["split"] == b["split"]:
                continue
            distance = (int(a["clear_dhash"], 16) ^ int(b["clear_dhash"], 16)).bit_count()
            if distance <= 4:
                near.append(
                    {
                        "sample_a": a["sample_id"],
                        "sample_b": b["sample_id"],
                        "split_a": a["split"],
                        "split_b": b["split"],
                        "dhash_distance": distance,
                        "clear_a": a["clear_path"],
                        "clear_b": b["clear_path"],
                    }
                )
    if near:
        warnings.append({"kind": "cross_split_near_duplicates_require_review", "count": len(near)})
    counts = {
        s: {
            "hazy_samples": sum(r["split"] == s for r in rows),
            "unique_clear_images": len({r["clear_pixel_sha256"] for r in rows if r["split"] == s}),
            "groups": len(split_groups[s]),
        }
        for s in split_groups
    }
    source_counts = {
        subset: {
            "hazy_samples": sum(r["source_subset"] == subset for r in rows),
            "unique_clear_images": len(
                {r["clear_pixel_sha256"] for r in rows if r["source_subset"] == subset}
            ),
            "dimensions": dict(
                Counter(f"{r['width']}x{r['height']}" for r in rows if r["source_subset"] == subset)
            ),
        }
        for subset in sorted({r["source_subset"] for r in rows})
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.jsonl"

    def serialize(selected):
        return "".join(
            json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
            for r in sorted(selected, key=lambda x: x["sample_id"])
        )

    manifest_path.write_text(serialize(rows), encoding="utf-8")
    for split in split_groups:
        (output_dir / f"{split}.jsonl").write_text(
            serialize(r for r in rows if r["split"] == split), encoding="utf-8"
        )
    allowed_subsets = {"ITS", "SOTS-Indoor", "HSTS"}
    verified = provenance.get("status") in {"official_verified", "vetted_mirror_verified"} and all(
        r["source_subset"] in allowed_subsets for r in rows
    )
    complete = provenance.get("complete_its_verified", False) and provenance.get(
        "complete_sots_indoor_verified", False
    )
    train_its_only = all(r["source_subset"] == "ITS" for r in rows if r["split"] != "test")
    formal = (
        verified
        and complete
        and train_its_only
        and not errors
        and not warnings
        and counts["train"]["hazy_samples"] > 0
        and counts["val"]["hazy_samples"] > 0
        and counts["test"]["hazy_samples"] == 500
    )
    final_test_allowed = (
        verified
        and provenance.get("complete_sots_indoor_verified", False)
        and not errors
        and not warnings
        and counts["test"]["hazy_samples"] == 500
    )
    duplicate_hazy = {
        h: n for h, n in Counter(r["hazy_pixel_sha256"] for r in rows).items() if n > 1
    }
    report = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "manifest": str(manifest_path.resolve()),
        "manifest_sha256": sha256_file(manifest_path),
        "verified_real": verified,
        "formal_allowed": formal,
        "provenance_status": provenance.get("status", "unverified"),
        "final_test_allowed": final_test_allowed,
        "expected_test_count": 500,
        "provenance": provenance,
        "split_seed": seed,
        "validation_fraction": val_fraction,
        "grouping_basis": "scene_map" if scene_groups else "clean_image_pixel_identity_only",
        "counts": counts,
        "errors": errors,
        "warnings": warnings,
        "excluded_training_samples": excluded,
        "source_counts": source_counts,
        "group_intersections": intersections,
        "cross_split_near_duplicates": near,
        "clear_pixel_intersections": clear_intersections,
        "duplicate_hazy_pixel_hashes": duplicate_hazy,
        "alignment_scope": "dimension and edge-content sanity checks; visual/source evidence required for formal provenance",
        "near_duplicate_scope": "64-bit dHash Hamming<=4 candidate screening, not exhaustive scene identification",
    }
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "data_validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (report_dir / "data_validation.md").write_text(render_report(report), encoding="utf-8")
    return report


def render_report(report: dict) -> str:
    lines = [
        "# 数据验收报告",
        "",
        f"生成时间（UTC）：{report['generated_utc']}",
        "",
        f"数据来源状态：`{report['provenance_status']}`；真实来源核验：{report['verified_real']}；正式实验放行：{report['formal_allowed']}。",
        "",
        "| 集合 | 有雾样本 | 独立清晰图 | 组 |",
        "|---|---:|---:|---:|",
    ]
    for split, values in report["counts"].items():
        lines.append(
            f"| {split} | {values['hazy_samples']} | {values['unique_clear_images']} | {values['groups']} |"
        )
    lines.extend(
        [
            "",
            f"分组方式：{report['grouping_basis']}，种子 {report['split_seed']}。没有场景映射时只保证清晰原图不重叠，不能宣称房间完全隔离。",
            "",
            f"错误 {len(report['errors'])}；警告 {len(report['warnings'])}；移除训练侧精确测试冲突 {len(report['excluded_training_samples'])}；跨集合近重复候选 {len(report['cross_split_near_duplicates'])}。",
            "",
            "未按困难程度删除样本；近重复和弱边缘相关仅生成复核候选，不自动当作错误配对。尺寸差异不自动拉伸或裁边，需有来源依据的处理映射。",
            "",
            f"主清单：`{report['manifest']}`",
            f"SHA-256：`{report['manifest_sha256']}`",
            "",
            "原始文件保留；所有集合清单直接由主清单同一次生成。SOTS 仅最终测试，不参与模型选择。完整异常、来源记录和限制见同名 JSON。",
            "",
        ]
    )
    return "\n".join(lines)
