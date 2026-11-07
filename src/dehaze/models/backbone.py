"""Shared encoder/decoder for all controlled new-backbone variants."""

import math

import torch
from torch import Tensor, nn
from torch.nn import functional as F

from .aod_original import restore_from_k
from .attention import ChannelAttention, SpatialAttention
from .multiscale import MultiScaleDilation


def conv_block(in_channels: int, out_channels: int, stride: int = 1) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(in_channels, out_channels, 3, stride=stride, padding=1),
        nn.ReLU(),
        nn.Conv2d(out_channels, out_channels, 3, padding=1),
        nn.ReLU(),
    )


class DehazeBackbone(nn.Module):
    """BCHW RGB in, exact BCHW restored RGB out; K is Softplus, unbounded above.

    Odd dimensions are restored by interpolating to the recorded skip tensor
    sizes rather than by guessing a scale/crop. No input resizing is applied.
    """

    def __init__(
        self,
        multiscale: bool = False,
        channel: bool = False,
        spatial: bool = False,
        dilations: tuple[int, int, int] = (1, 2, 4),
    ) -> None:
        super().__init__()
        self.e1 = conv_block(3, 16)
        self.e2 = conv_block(16, 32, stride=2)
        self.e3 = conv_block(32, 64, stride=2)
        self.m = MultiScaleDilation(dilations) if multiscale else nn.Identity()
        self.c = ChannelAttention() if channel else nn.Identity()
        self.s = SpatialAttention() if spatial else nn.Identity()
        self.d2 = conv_block(64 + 32, 32)
        self.d1 = conv_block(32 + 16, 16)
        self.k_head = nn.Conv2d(16, 3, 3, padding=1)
        self.k_activation = nn.Softplus()
        nn.init.normal_(self.k_head.weight, mean=0.0, std=0.001)
        assert self.k_head.bias is not None
        nn.init.constant_(self.k_head.bias, math.log(math.expm1(1.0)))

    def predict_k(self, image: Tensor) -> Tensor:
        e1 = self.e1(image)
        e2 = self.e2(e1)
        bottleneck = self.s(self.c(self.m(self.e3(e2))))
        up2 = F.interpolate(bottleneck, size=e2.shape[-2:], mode="bilinear", align_corners=False)
        d2 = self.d2(torch.cat((up2, e2), dim=1))
        up1 = F.interpolate(d2, size=e1.shape[-2:], mode="bilinear", align_corners=False)
        d1 = self.d1(torch.cat((up1, e1), dim=1))
        return self.k_activation(self.k_head(d1))

    def forward(self, image: Tensor) -> Tensor:
        return restore_from_k(image, self.predict_k(image))
