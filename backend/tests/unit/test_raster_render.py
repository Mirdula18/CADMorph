"""Page rendering for raster registration (T014). REAL correctness tests,
not smoke tests -- downscale_for_registration() is deterministic image
processing (no ML), so exact behavior is verifiable directly. Contrast
this with test_changemask_architecture.py / test_detect_architecture.py,
which can only smoke-test (raster/changemask.py, raster/detect.py are
untrained neural networks).
"""

from __future__ import annotations

import numpy as np
import pytest

from cadmorph.raster.render import LONG_EDGE_TARGET_PX, downscale_for_registration


def test_downscale_hits_target_long_edge():
    img = np.random.randint(0, 256, size=(3000, 2000), dtype=np.uint8)
    out, _ = downscale_for_registration(img)
    assert max(out.shape) == LONG_EDGE_TARGET_PX
    assert out.dtype == np.uint8


def test_scale_factor_matches_dimensions():
    img = np.random.randint(0, 256, size=(3000, 2000), dtype=np.uint8)
    out, scale = downscale_for_registration(img, long_edge_px=1000)
    assert out.shape[0] == pytest.approx(3000 * scale, abs=1)
    assert out.shape[1] == pytest.approx(2000 * scale, abs=1)
    assert scale == pytest.approx(1000 / 3000, rel=1e-6)


def test_aspect_ratio_preserved():
    img = np.random.randint(0, 256, size=(1600, 800), dtype=np.uint8)  # 2:1
    out, _ = downscale_for_registration(img, long_edge_px=1000)
    assert out.shape[0] / out.shape[1] == pytest.approx(1600 / 800, rel=0.01)


def test_upscale_when_smaller_than_target():
    img = np.random.randint(0, 256, size=(500, 400), dtype=np.uint8)
    out, scale = downscale_for_registration(img, long_edge_px=1000)
    assert scale > 1.0
    assert max(out.shape) == 1000


def test_clahe_increases_contrast_on_flat_image():
    base = np.full((512, 512), 128, dtype=np.uint8)
    gradient = np.linspace(-5, 5, 512).astype(np.int16)
    flat = np.clip(base + gradient[np.newaxis, :], 0, 255).astype(np.uint8)
    out, _ = downscale_for_registration(flat, long_edge_px=512)
    assert out.std() > flat.std()
