"""Original five-layer AOD structure, verified against the author's Caffe test graph."""

import torch
from torch import Tensor, nn


def restore_from_k(image: Tensor, k: Tensor) -> Tensor:
    """Return J=K*I-K+1 for RGB BCHW tensors; do not constrain K or clip J."""
    if image.shape != k.shape:
        raise ValueError("K and input image must have identical BCHW shape")
    return k * image - k + 1.0


class AODOriginal(nn.Module):
    """No PONO. Kernel sizes 1/3/5/7/3, three outputs per convolution.

    The author graph applies ReLU to K and to the restored image. The latter is
    retained here as a documented baseline activation, with no upper clipping.
    Initial Gaussian weights and positive K bias avoid a dead ReLU K head.
    """

    def __init__(self) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(3, 3, 1)
        self.conv2 = nn.Conv2d(3, 3, 3, padding=1)
        self.conv3 = nn.Conv2d(6, 3, 5, padding=2)
        self.conv4 = nn.Conv2d(6, 3, 7, padding=3)
        self.conv5 = nn.Conv2d(12, 3, 3, padding=1)
        self.relu = nn.ReLU()
        for layer in self.modules():
            if isinstance(layer, nn.Conv2d):
                nn.init.normal_(layer.weight, mean=0.0, std=0.01)
                assert layer.bias is not None
                nn.init.zeros_(layer.bias)
        assert self.conv5.bias is not None
        nn.init.ones_(self.conv5.bias)

    def predict_k(self, image: Tensor) -> Tensor:
        x1 = self.relu(self.conv1(image))
        x2 = self.relu(self.conv2(x1))
        x3 = self.relu(self.conv3(torch.cat((x1, x2), dim=1)))
        x4 = self.relu(self.conv4(torch.cat((x2, x3), dim=1)))
        return self.relu(self.conv5(torch.cat((x1, x2, x3, x4), dim=1)))

    def forward(self, image: Tensor) -> Tensor:
        return self.relu(restore_from_k(image, self.predict_k(image)))
