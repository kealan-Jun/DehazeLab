"""Dark channel prior + grayscale guided filtering, not original soft matting."""

from dataclasses import asdict, dataclass

import cv2
import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class DCPParameters:
    patch_size: int = 15
    omega: float = 0.95
    atmospheric_fraction: float = 0.001
    transmission_floor: float = 0.1
    guided_radius: int = 40
    guided_epsilon: float = 0.001

    def to_dict(self) -> dict[str, int | float]:
        return asdict(self)


def dark_channel(image: NDArray[np.float32], patch_size: int) -> NDArray[np.float32]:
    minimum = image.min(axis=2)
    kernel = np.ones((patch_size, patch_size), np.uint8)
    return np.asarray(cv2.erode(minimum, kernel, borderType=cv2.BORDER_REPLICATE), dtype=np.float32)


def guided_filter(
    guide: NDArray[np.float32], target: NDArray[np.float32], radius: int, epsilon: float
) -> NDArray[np.float32]:
    """Scalar guide formulation, He et al. 2010; reflected boundaries are explicit."""
    size = (2 * radius + 1, 2 * radius + 1)

    def mean(values: NDArray[np.float32]) -> NDArray[np.float32]:
        return np.asarray(
            cv2.boxFilter(values, -1, size, borderType=cv2.BORDER_REFLECT), dtype=np.float32
        )

    mean_i = mean(guide)
    mean_p = mean(target)
    cov_ip = mean(guide * target) - mean_i * mean_p
    var_i = mean(guide * guide) - mean_i * mean_i
    a = np.asarray(cov_ip / (var_i + epsilon), dtype=np.float32)
    b = np.asarray(mean_p - a * mean_i, dtype=np.float32)
    return mean(a) * guide + mean(b)


def dehaze_dcp(
    image: NDArray[np.float32], parameters: DCPParameters | None = None
) -> NDArray[np.float32]:
    """RGB HWC float32 [0,1] to unclipped RGB HWC restored image."""
    p = parameters or DCPParameters()
    if image.ndim != 3 or image.shape[2] != 3 or not np.isfinite(image).all():
        raise ValueError("DCP expects finite RGB HWC image")
    if image.min() < 0 or image.max() > 1:
        raise ValueError("DCP input must be normalized to [0,1]")
    dark = dark_channel(image, p.patch_size)
    pixels = image.reshape(-1, 3)
    count = max(1, int(np.ceil(dark.size * p.atmospheric_fraction)))
    candidates = np.argpartition(dark.reshape(-1), -count)[-count:]
    candidate_rgb = pixels[candidates]
    atmosphere = candidate_rgb[np.argmax(candidate_rgb.sum(axis=1))]
    atmosphere = np.maximum(atmosphere, 1e-6)
    transmission = 1.0 - p.omega * dark_channel(image / atmosphere, p.patch_size)
    guide = np.asarray(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), dtype=np.float32)
    refined = guided_filter(guide, transmission, p.guided_radius, p.guided_epsilon)
    return (image - atmosphere) / np.maximum(refined[..., None], p.transmission_floor) + atmosphere
