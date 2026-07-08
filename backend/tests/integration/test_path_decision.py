"""T011: usable-vector-content path decision (validation.py).

Per data/fixtures/002/GATE.md §2c, embedded full-page-image coverage is the
only signal that survives the adversarial elaborate_titleblock case (a
decoration style that pushes both ink coverage and vector object count into
genuine-page range simultaneously). This test exercises validate_input()
directly against: a genuine scan (accepted, path="raster"), a genuinely
empty page (rejected, empty_page), a genuine vector PDF (accepted,
path="vector", unchanged from feature 001), and ALL 6 decorative-vector
variants including elaborate_titleblock (accepted, path="raster" — NOT
misrouted as vector despite carrying vector decoration).
"""

from __future__ import annotations

import io
from pathlib import Path

import fitz
import pytest

from cadmorph.config import PATH_DECISION
from cadmorph.extraction.validation import validate_input


@pytest.fixture(scope="module")
def genuine_pair(tmp_path_factory) -> Path:
    from synthgen import make_pair

    out = tmp_path_factory.mktemp("genuine") / "pair"
    make_pair("floorplan", [], out)
    return out


def _blank_pdf(path: Path) -> Path:
    doc = fitz.open()
    doc.new_page()
    doc.save(path)
    doc.close()
    return path


def _full_page_scan_pdf(source_pdf: Path, out_path: Path) -> Path:
    from synthgen.raster import degrade, render_page_image

    img = render_page_image(source_pdf, 0, 150.0)
    degraded, _ = degrade(img, "office-scan", seed=11)
    buf = io.BytesIO()
    degraded.convert("L").save(buf, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=degraded.width * 72.0 / 150.0, height=degraded.height * 72.0 / 150.0)
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(out_path)
    doc.close()
    return out_path


def test_full_page_scan_accepted_as_raster(genuine_pair: Path, tmp_path: Path):
    scan = _full_page_scan_pdf(genuine_pair / "v1.pdf", tmp_path / "scan.pdf")
    result = validate_input(scan)
    assert result.ok
    assert result.path == "raster"
    assert (
        result.image_coverage_pct is not None
        and result.image_coverage_pct >= PATH_DECISION.image_coverage_floor_pct
    )


def test_blank_page_rejected_as_empty(tmp_path: Path):
    blank = _blank_pdf(tmp_path / "blank.pdf")
    result = validate_input(blank)
    assert not result.ok
    assert result.reason == "empty_page"
    assert result.path is None


def test_genuine_vector_pdf_unchanged(genuine_pair: Path):
    result = validate_input(genuine_pair / "v1.pdf")
    assert result.ok
    assert result.format == "pdf"
    assert result.path == "vector"


@pytest.mark.parametrize(
    "decoration_style",
    [
        "thin_border",
        "thick_border",
        "thick_border_compass",
        "filled_titleblock",
        "heavy_decoration",
        "elaborate_titleblock",
    ],
)
def test_all_decorative_variants_route_to_raster(
    genuine_pair: Path, tmp_path: Path, decoration_style: str
):
    """The core adversarial finding (GATE.md §2c): a decoration style can
    push ink coverage and object count into genuine-page range, but must
    still be classified as raster, never vector."""
    from synthgen.raster import make_decorative_vector_scan

    out_pdf = make_decorative_vector_scan(
        genuine_pair / "v1.pdf", 0, tmp_path / f"{decoration_style}.pdf",
        seed=42, decoration_style=decoration_style,
    )
    result = validate_input(out_pdf)
    assert result.ok, f"{decoration_style} should be accepted (as raster), not rejected"
    assert result.path == "raster", (
        f"{decoration_style} must route to RASTER, not vector "
        f"(ink={result.ink_coverage_pct}, count={result.object_count}, "
        f"image={result.image_coverage_pct})"
    )
