"""Explicit RGB full-image quality protocol, implemented independently of MATLAB."""

import math
from importlib.metadata import version
from typing import Any

import numpy as np
from numpy.typing import NDArray
from skimage.metrics import structural_similarity

METRIC_PROTOCOL: dict[str, Any] = {
    "color_space": "RGB",
    "data_range": 1.0,
    "output_clip": [0.0, 1.0],
    "psnr": "10*log10(1/mean_squared_error), then arithmetic mean over images",
    "ssim": "skimage.metrics.structural_similarity, channel_axis=2",
    "ssim_gaussian_weights": True,
    "ssim_sigma": 1.5,
    "ssim_win_size": 11,
    "ssim_use_sample_covariance": False,
    "ssim_K1": 0.01,
    "ssim_K2": 0.03,
    "boundary": "SSIM excludes 5 pixels as scikit-image Gaussian 11-window implementation",
    "implementation": f"scikit-image {version('scikit-image')}; NumPy {np.__version__}",
    "official_equivalence": "Inspected RESIDE MATLAB2017 sources: RGB treated as 3D volume with channel smoothing, replicate padding and full-map mean. This Python channelwise2D cropped-window protocol is explicitly different.",
}


def image_metrics(
    prediction: NDArray[np.floating[Any]],
    reference: NDArray[np.floating[Any]],
    compute_ssim: bool = True,
) -> dict[str, float]:
    if prediction.shape != reference.shape or prediction.ndim != 3 or prediction.shape[2] != 3:
        raise ValueError("Metric images must have matching RGB HWC shapes")
    if compute_ssim and min(prediction.shape[:2]) < 11:
        raise ValueError("Fixed SSIM 11x11 protocol requires height/width >=11")
    if not np.isfinite(prediction).all() or not np.isfinite(reference).all():
        raise ValueError("Metrics require finite images")
    if reference.min() < 0.0 or reference.max() > 1.0:
        raise ValueError("Reference must be RGB in [0,1]")
    output = np.clip(prediction.astype(np.float64), 0.0, 1.0)
    target = reference.astype(np.float64)
    mse = float(np.mean((output - target) ** 2))
    psnr = math.inf if mse == 0.0 else 10.0 * math.log10(1.0 / mse)
    if not compute_ssim:
        return {"mse": mse, "psnr": psnr}
    ssim = float(
        structural_similarity(
            target,
            output,
            data_range=1.0,
            channel_axis=2,
            gaussian_weights=True,
            sigma=1.5,
            win_size=11,
            use_sample_covariance=False,
            K1=0.01,
            K2=0.03,
        )
    )
    return {"mse": mse, "psnr": psnr, "ssim": ssim}


def summarize_metrics(rows: list[dict[str, Any]], expected_count: int) -> dict[str, Any]:
    if len(rows) != expected_count or not rows:
        raise ValueError(f"Evaluation coverage {len(rows)}/{expected_count} is incomplete or empty")
    ids = [row["sample_id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate sample IDs in metric rows")
    mean_mse = float(np.mean([row["mse"] for row in rows]))
    return {
        "actual_count": len(rows),
        "expected_count": expected_count,
        "mean_per_image_psnr": float(np.mean([row["psnr"] for row in rows])),
        "mean_per_image_ssim": float(np.mean([row["ssim"] for row in rows])),
        "mean_per_image_mse": mean_mse,
        "global_pixel_mse_psnr": None,
        "psnr_from_mean_per_image_mse": math.inf
        if mean_mse == 0
        else 10 * math.log10(1 / mean_mse),
        "protocol": METRIC_PROTOCOL,
    }
