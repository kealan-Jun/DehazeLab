"""Synthetic unit fixtures verify implementation; these are not research evidence."""

import pytest
import torch

from dehaze.models import CORE_MODELS, create_model, restore_from_k
from dehaze.training.trainer import gradient_audit


def test_restoration_identity_and_unbounded_k() -> None:
    image = torch.rand(1, 3, 17, 23)
    assert torch.allclose(restore_from_k(image, torch.ones_like(image)), image, atol=1e-7)
    model = create_model("full")
    with torch.no_grad():
        model.k_head.bias.fill_(5)
    assert (model.predict_k(image) > 1).all()


@pytest.mark.parametrize("name", [*CORE_MODELS, "dilation111"])
def test_enabled_components_receive_gradients_and_update(name: str) -> None:
    torch.manual_seed(42)
    model = create_model(name)
    image = torch.rand(2, 3, 19, 27) * 0.4 + 0.5
    reference = torch.rand_like(image) * 0.4
    before = {key: value.clone() for key, value in model.state_dict().items()}
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
    output = model(image)
    assert output.shape == image.shape
    loss = torch.nn.functional.mse_loss(output, reference)
    assert torch.isfinite(loss)
    loss.backward()
    norms = gradient_audit(model)
    assert all(value > 0 for value in norms.values())
    optimizer.step()
    for component in norms:
        keys = [key for key in before if key.startswith(component + ".")]
        assert any(not torch.equal(before[key], model.state_dict()[key]) for key in keys)


@pytest.mark.parametrize("shape", [(1, 1), (2, 3), (17, 23), (64, 65)])
def test_exact_dimension_recovery(shape: tuple[int, int]) -> None:
    image = torch.rand(1, 3, *shape)
    for name in CORE_MODELS:
        assert create_model(name)(image).shape == image.shape


def test_strengthened_control_parameter_match() -> None:
    counts = [
        sum(parameter.numel() for parameter in create_model(name).parameters())
        for name in ("full", "dilation111")
    ]
    assert counts[0] == counts[1]


def test_weight_round_trip(tmp_path) -> None:
    model = create_model("full").eval()
    image = torch.rand(1, 3, 33, 31)
    checkpoint = tmp_path / "weights.pt"
    torch.save(model.state_dict(), checkpoint)
    restored = create_model("full").eval()
    restored.load_state_dict(torch.load(checkpoint, weights_only=True), strict=True)
    assert torch.equal(model(image), restored(image))
