"""CBAM channel and spatial submodules (Woo et al., ECCV 2018, equations 2/3)."""

import torch
from torch import Tensor, nn


class ChannelAttention(nn.Module):
    def __init__(self, channels: int = 64, reduction: int = 8) -> None:
        super().__init__()
        hidden = max(1, channels // reduction)
        self.mlp = nn.Sequential(
            nn.Conv2d(channels, hidden, 1), nn.ReLU(), nn.Conv2d(hidden, channels, 1)
        )

    def weights(self, feature: Tensor) -> Tensor:
        avg = torch.mean(feature, dim=(2, 3), keepdim=True)
        maximum = torch.amax(feature, dim=(2, 3), keepdim=True)
        return torch.sigmoid(self.mlp(avg) + self.mlp(maximum))

    def forward(self, feature: Tensor) -> Tensor:
        return feature * self.weights(feature)


class SpatialAttention(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.conv = nn.Conv2d(2, 1, 7, padding=3, bias=False)

    def weights(self, feature: Tensor) -> Tensor:
        pooled = torch.cat(
            (feature.mean(dim=1, keepdim=True), feature.amax(dim=1, keepdim=True)), dim=1
        )
        return torch.sigmoid(self.conv(pooled))

    def forward(self, feature: Tensor) -> Tensor:
        return feature * self.weights(feature)
