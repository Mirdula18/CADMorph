"""Raster scan-quality gate (T012). Floors are PROVISIONAL — see
cadmorph.config.QUALITY and raster/quality.py's module docstring.
"""

from __future__ import annotations

import io
from pathlib import Path

import fitz
import numpy as np
import pytest
from PIL import Image, ImageFilter

from cadmorph.config import QUALITY
from cadmorph.extraction.raster_image import load_raster_page_image
from cadmorph.raster.quality import assess_quality


@pytest.fixture(scope="module")
def genuine_pair(tmp_path_factory) -> Path:
    from synthgen import make_pair

    out = tmp_path_factory.mktemp("genuine") / "pair"
    make_pair("floorplan", [], out)
    return out


def _pdf_from_image(img: Image.Image, dpi: float, out_path: Path) -> Path:
    buf = io.BytesIO()
    img.convert("L").save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=img.width * 72.0 / dpi, height=img.height * 72.0 / dpi)
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(out_path)
    doc.close()
    return out_path


def _assess(pdf_path: Path):
    arr, w_in, h_in = load_raster_page_image(pdf_path)
    return assess_quality(arr, w_in, h_in)


def test_clean_high_dpi_scan_passes(genuine_pair: Path, tmp_path: Path):
    from synthgen.raster import render_page_image

    img = render_page_image(genuine_pair / "v1.pdf", 0, 300.0)
    pdf_path = _pdf_from_image(img, 300.0, tmp_path / "clean.pdf")
    result = _assess(pdf_path)
    assert result.gate == "pass", result.decline_reason
    assert result.effective_dpi == pytest.approx(300.0, abs=1.0)


def test_low_dpi_declines_naming_resolution(genuine_pair: Path, tmp_path: Path):
    from synthgen.raster import render_page_image

    img = render_page_image(genuine_pair / "v1.pdf", 0, 75.0)
    pdf_path = _pdf_from_image(img, 75.0, tmp_path / "lowdpi.pdf")
    result = _assess(pdf_path)
    assert result.gate == "declined"
    assert "resolution too low" in result.decline_reason
    assert "75" in result.decline_reason


def test_severe_skew_declines_naming_skew(genuine_pair: Path, tmp_path: Path):
    from synthgen.raster import render_page_image

    img = render_page_image(genuine_pair / "v1.pdf", 0, 300.0)
    rotated = img.rotate(18.0, expand=True, fillcolor=255, resample=Image.BICUBIC)
    pdf_path = _pdf_from_image(rotated, 300.0, tmp_path / "skewed.pdf")
    result = _assess(pdf_path)
    assert result.gate == "declined"
    assert "skew too severe" in result.decline_reason
    # quality.py's sign correction makes skew_degrees equal PIL's own
    # rotate() angle directly (verified during calibration: raw
    # minAreaRect read -18.0 for a +18.0 PIL rotation; quality.py negates
    # that, landing back on +18.0).
    assert result.skew_degrees == pytest.approx(18.0, abs=1.0)


def test_blurry_scan_declines_naming_sharpness(genuine_pair: Path, tmp_path: Path):
    from synthgen.raster import render_page_image

    img = render_page_image(genuine_pair / "v1.pdf", 0, 300.0)
    blurred = img.filter(ImageFilter.GaussianBlur(radius=8))
    pdf_path = _pdf_from_image(blurred, 300.0, tmp_path / "blurry.pdf")
    result = _assess(pdf_path)
    assert result.gate == "declined"
    assert "too blurry" in result.decline_reason
    # DPI is unaffected by blur -- this must be an isolated sharpness failure.
    assert "resolution too low" not in result.decline_reason


def test_multiple_failures_all_named(tmp_path: Path):
    # A tiny, uniform-gray image: low DPI (undersized), no edges (low
    # sharpness), flat (low contrast) -- three simultaneous failures, all
    # must be named, not just the first one found.
    arr = np.full((300, 300), 200, dtype=np.uint8)
    pdf_path = _pdf_from_image(Image.fromarray(arr, mode="L"), 75.0, tmp_path / "bad.pdf")
    result = _assess(pdf_path)
    assert result.gate == "declined"
    assert "resolution too low" in result.decline_reason
    assert "too blurry" in result.decline_reason
    assert "contrast too low" in result.decline_reason


def test_floor_values_match_config():
    assert QUALITY.effective_dpi_floor == 150.0
    assert QUALITY.skew_floor_degrees == 5.0
