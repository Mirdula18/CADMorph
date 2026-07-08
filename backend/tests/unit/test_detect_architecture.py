"""OBB detector architecture (T019) -- SMOKE TESTS ONLY. Check shapes,
dtypes, value ranges (box coords in [0,1], angles in [-pi/2, pi/2] by
construction), and that a forward pass runs without error. Do NOT check
detection accuracy or whether this simplified-DETR architecture is
suitable for the task -- that's T020 (training) and T023 (mAP gate
against ground truth). A green run here means "doesn't crash and outputs
are in the declared numeric ranges," nothing more.
"""

from __future__ import annotations

import torch

from cadmorph.raster.detect import N_KINDS, ObbDetector


def test_forward_pass_runs_and_shapes_match():
    torch.manual_seed(0)
    model = ObbDetector(base_channels=8, n_queries=10, transformer_layers=1)
    model.eval()
    image = torch.randn(2, 1, 256, 256)
    with torch.no_grad():
        class_logits, boxes, angles = model(image)
    assert class_logits.shape == (2, 10, N_KINDS + 1)
    assert boxes.shape == (2, 10, 4)
    assert angles.shape == (2, 10, 1)


def test_box_and_angle_ranges_hold_by_construction():
    model = ObbDetector(base_channels=8, n_queries=5, transformer_layers=1)
    model.eval()
    with torch.no_grad():
        _, boxes, angles = model(torch.randn(1, 1, 256, 256))
    assert bool((boxes >= 0).all() and (boxes <= 1).all())
    assert bool((angles >= -torch.pi / 2).all() and (angles <= torch.pi / 2).all())


def test_deterministic_given_fixed_seed():
    torch.manual_seed(7)
    model_a = ObbDetector(base_channels=8, n_queries=5, transformer_layers=1)
    torch.manual_seed(7)
    model_b = ObbDetector(base_channels=8, n_queries=5, transformer_layers=1)
    model_a.eval()
    model_b.eval()
    image = torch.randn(1, 1, 256, 256)
    with torch.no_grad():
        out_a = model_a(image)
        out_b = model_b(image)
    assert all(torch.equal(a, b) for a, b in zip(out_a, out_b, strict=True))


def test_raises_above_positional_embedding_cap():
    model = ObbDetector(base_channels=8, n_queries=5, transformer_layers=1)
    oversized = torch.randn(1, 1, 2048, 2048)  # feature grid 128x128 > 64x64 cap
    try:
        model(oversized)
        raised = False
    except ValueError:
        raised = True
    assert raised
