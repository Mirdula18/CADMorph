"""BIT training plumbing (T017) -- validates the training loop itself
(loss decreases, checkpoint save/reload round-trips exactly), NOT model
accuracy. See raster/changemask_train.py's module docstring for the full
scope statement (plumbing validation vs. production training) and for why
null negatives here are synthesized rather than reusing the real
data/fixtures/002-null/ fixtures (GATE.md §5: not pixel-aligned without
T015 registration).
"""

from __future__ import annotations

from pathlib import Path

import torch

from cadmorph.classify.model import load_pinned
from cadmorph.raster.changemask import BIT
from cadmorph.raster.changemask_train import (
    build_validation_dataset,
    save_checkpoint,
    train_validation_pass,
)


def _make_fixture(tmp_path: Path) -> Path:
    from synthgen import make_pair
    from synthgen.raster import make_raster_variant

    fixtures_dir = tmp_path / "fixtures"
    pair_dir = fixtures_dir / "pair001"
    make_pair("floorplan", ["dim-change", "add"], pair_dir, seed=7)
    make_raster_variant(pair_dir, dpi_list=[150.0], profiles=["office-scan"], seed=11)
    return fixtures_dir


def test_loss_decreases_over_epochs(tmp_path: Path):
    fixtures_dir = _make_fixture(tmp_path)
    dataset = build_validation_dataset(
        fixtures_dir, ["pair001"], ["dpi150_office-scan_rot0"], n_null=2, seed=0
    )
    _, losses = train_validation_pass(dataset, epochs=5, batch_size=2, lr=1e-3, seed=0)
    assert len(losses) == 5
    assert losses[-1] < losses[0], f"loss did not decrease: {losses}"


def test_checkpoint_roundtrips_identically(tmp_path: Path):
    fixtures_dir = _make_fixture(tmp_path)
    dataset = build_validation_dataset(
        fixtures_dir, ["pair001"], ["dpi150_office-scan_rot0"], n_null=1, seed=0
    )
    model, _ = train_validation_pass(dataset, epochs=2, batch_size=2, lr=1e-3, seed=0)
    model.eval()

    weights_dir = tmp_path / "weights"
    save_checkpoint(model, directory=weights_dir)

    test_a = torch.randn(1, 1, 512, 512)
    test_b = torch.randn(1, 1, 512, 512)
    with torch.no_grad():
        before = model(test_a, test_b)

    reloaded = load_pinned(
        BIT(base_channels=8, n_tokens=2, transformer_layers=1),
        "bit_changemask.pt",
        directory=weights_dir,
    )
    with torch.no_grad():
        after = reloaded(test_a, test_b)

    assert torch.equal(before, after)
