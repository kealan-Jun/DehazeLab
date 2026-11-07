import math

import numpy as np
import pytest
from scipy.signal import convolve2d

from dehaze.metrics import image_metrics, summarize_metrics


def test_rgb_psnr_and_independent_gaussian_ssim() -> None:
    rng = np.random.default_rng(42)
    target = rng.uniform(0.1, 0.8, (24, 31, 3))
    output = np.clip(target + rng.normal(0, 0.05, target.shape), 0, 1)
    actual = image_metrics(output, target)
    expected_mse = np.sum((target - output) ** 2) / target.size
    assert actual["psnr"] == pytest.approx(10 * math.log10(1 / expected_mse), abs=1e-12)
    x = np.arange(-5, 6, dtype=np.float64)
    weights = np.exp(-(x**2) / (2 * 1.5**2))
    weights /= weights.sum()
    window = np.outer(weights, weights)
    values = []
    for channel in range(3):
        ref, pred = target[..., channel], output[..., channel]
        mu_r = convolve2d(ref, window, mode="valid")
        mu_p = convolve2d(pred, window, mode="valid")
        var_r = convolve2d(ref * ref, window, mode="valid") - mu_r**2
        var_p = convolve2d(pred * pred, window, mode="valid") - mu_p**2
        cov = convolve2d(ref * pred, window, mode="valid") - mu_r * mu_p
        score = ((2 * mu_r * mu_p + 0.01**2) * (2 * cov + 0.03**2)) / (
            (mu_r**2 + mu_p**2 + 0.01**2) * (var_r + var_p + 0.03**2)
        )
        values.append(score.mean())
    assert actual["ssim"] == pytest.approx(np.mean(values), abs=1e-12)
    psnr_only = image_metrics(output, target, compute_ssim=False)
    assert psnr_only["psnr"] == actual["psnr"] and "ssim" not in psnr_only


def test_metric_identity_clipping_and_complete_coverage() -> None:
    target = np.zeros((12, 13, 3), dtype=np.float32)
    result = image_metrics(np.full_like(target, -1), target)
    assert result["ssim"] == 1 and math.isinf(result["psnr"])
    with pytest.raises(ValueError, match="incomplete"):
        summarize_metrics([{"sample_id": "one", **result}], expected_count=2)
    with pytest.raises(ValueError, match="11"):
        image_metrics(target[:5], target[:5])
