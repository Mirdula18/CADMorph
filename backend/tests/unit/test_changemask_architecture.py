"""BIT architecture (T016) -- SMOKE TESTS ONLY. These check shapes,
dtypes, and that a forward pass runs without error. They do NOT check
accuracy, whether attention is "correctly wired" beyond producing the
right shapes, or whether this architecture can learn change detection at
all -- that's T017 (training) and T018/T023 (region-recall gates against
ground truth). A green run here means "doesn't crash," not "works."
"""

from __future__ import annotations

import torch

from cadmorph.raster.changemask import BIT


def test_forward_pass_runs_and_output_shape_matches_input():
    torch.manual_seed(0)
    model = BIT(base_channels=8, n_tokens=2, transformer_layers=1)  # small, for test speed
    model.eval()
    img_a = torch.randn(2, 1, 512, 512)
    img_b = torch.randn(2, 1, 512, 512)
    with torch.no_grad():
        logits = model(img_a, img_b)
    assert logits.shape == (2, 1, 512, 512)
    assert logits.dtype == torch.float32


def test_deterministic_given_fixed_seed():
    """Same seed -> same random init -> same output on the same input
    (Constitution IV). Not a claim about accuracy, only reproducibility."""
    torch.manual_seed(42)
    model_a = BIT(base_channels=8, n_tokens=2, transformer_layers=1)
    torch.manual_seed(42)
    model_b = BIT(base_channels=8, n_tokens=2, transformer_layers=1)
    model_a.eval()
    model_b.eval()
    img_a = torch.randn(1, 1, 512, 512)
    img_b = torch.randn(1, 1, 512, 512)
    with torch.no_grad():
        out_a = model_a(img_a, img_b)
        out_b = model_b(img_a, img_b)
    assert torch.equal(out_a, out_b)


def test_gradients_flow_to_backbone():
    """A weak but real check beyond pure shape-matching: backprop from
    the output actually reaches the backbone's first conv layer (i.e. no
    accidental detach/no-grad break in the graph). Does NOT check that
    the gradient is a USEFUL one for learning -- only that it exists."""
    model = BIT(base_channels=8, n_tokens=2, transformer_layers=1)
    img_a = torch.randn(1, 1, 512, 512, requires_grad=False)
    img_b = torch.randn(1, 1, 512, 512, requires_grad=False)
    logits = model(img_a, img_b)
    logits.sum().backward()
    first_conv = model.backbone.stem[0][0]
    assert first_conv.weight.grad is not None
    assert first_conv.weight.grad.abs().sum() > 0
