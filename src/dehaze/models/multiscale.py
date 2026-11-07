"""Parallel dilation module M; its meaning differs from AOD's existing fusion."""

import torch
from torch import Tensor, nn


class MultiScaleDilation(nn.Module):
    def __init__(self, dilations: tuple[int, int, int] = (1, 2, 4)) -> None:
        super().__init__()
        self.branches = nn.ModuleList(
            nn.Sequential(nn.Conv2d(64, 16, 3, padding=d, dilation=d), nn.ReLU()) for d in dilations
        )
        self.fuse = nn.Sequential(nn.Conv2d(48, 64, 1), nn.ReLU())

    def forward(self, feature: Tensor) -> Tensor:
        return self.fuse(torch.cat([branch(feature) for branch in self.branches], dim=1))
