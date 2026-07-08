"""Input validation (FR-002): vector-content detection and rejection reasons.

A file is one of three outcomes per page: usable vector content
(path="vector", feature 001 behavior unchanged), a scan/image-dominated
page (path="raster", feature 002 fallback), or genuinely empty (rejected,
empty_page). "Usable vector content" is a measurable criterion, not mere
presence of any drawing/text: data/fixtures/002/GATE.md found that vector
object count and true ink coverage are jointly defeated by an adversarial
decoration style that wraps a scan (elaborate_titleblock: a multi-cell
revision-table grid pushes both signals into genuine-page range at once,
§2c). Embedded full-page-image coverage is the only signal that survived
that adversarial case, so it is the PRIMARY/decisive signal here (floor
in cadmorph.config.PATH_DECISION); ink coverage and object count are
measured and returned on every result for T029's calibration harness but
are not consulted as independent reject gates (GATE.md found no safe
floor for that without risking rejection of legitimate sparse vector
pages that carry no embedded image at all).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import fitz

from cadmorph.config import PATH_DECISION

RejectionReason = str  # "unsupported_format" | "unreadable" | "empty_page"
PathDecision = Literal["vector", "raster"]


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    format: str | None = None
    page_count: int = 0
    path: PathDecision | None = None
    reason: RejectionReason | None = None
    message: str | None = None
    ink_coverage_pct: float | None = None
    object_count: int | None = None
    image_coverage_pct: float | None = None


def _true_ink_coverage_pct(page: fitz.Page) -> float:
    """Stroke perimeter x width for unfilled shapes + fill area for filled
    shapes — NOT get_drawings()'s bounding-box field, which drastically
    overstates coverage for sparse decorative content (GATE.md §2). Ported
    verbatim from
    tools/synthgen/tests/test_raster_fixtures.py::_true_ink_pct so this
    matches the exact methodology GATE.md's numbers were measured with."""
    drawings = page.get_drawings()
    page_area = page.rect.width * page.rect.height
    ink = 0.0
    for d in drawings:
        rect = d["rect"]
        if d.get("fill") is not None:
            ink += rect.width * rect.height
        else:
            ink += 2 * (rect.width + rect.height) * (d.get("width") or 0.0)
    return 100.0 * ink / page_area if page_area else 0.0


def _object_count(page: fitz.Page) -> int:
    return len(page.get_drawings()) + len(page.get_text("words"))


def _image_coverage_pct(page: fitz.Page) -> float:
    """Ported verbatim from
    tools/synthgen/tests/test_raster_fixtures.py::_image_coverage_pct."""
    page_area = page.rect.width * page.rect.height
    infos = page.get_image_info()
    total = sum((i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1]) for i in infos)
    return 100.0 * total / page_area if page_area else 0.0


def validate_input(path: str | Path, page_index: int = 0) -> ValidationResult:
    path = Path(path)
    name = path.name

    with open(path, "rb") as fh:
        header = fh.read(5)
    if header != b"%PDF-":
        return ValidationResult(
            ok=False,
            reason="unsupported_format",
            message=f"'{name}' is not a PDF file; feature 001 accepts vector PDFs only "
            "(DXF support is deferred to a later feature)",
        )

    try:
        doc = fitz.open(path)
    except Exception:
        return ValidationResult(
            ok=False, reason="unreadable", message=f"'{name}' could not be opened (corrupt PDF?)"
        )

    try:
        if doc.needs_pass:
            return ValidationResult(
                ok=False,
                reason="unreadable",
                message=f"'{name}' is password-protected and cannot be read",
            )
        if page_index >= doc.page_count:
            return ValidationResult(
                ok=False,
                reason="unreadable",
                message=f"'{name}' has {doc.page_count} page(s); page {page_index} does not exist",
            )
        page = doc[page_index]

        ink_pct = _true_ink_coverage_pct(page)
        object_count = _object_count(page)
        image_pct = _image_coverage_pct(page)

        if image_pct >= PATH_DECISION.image_coverage_floor_pct:
            # Primary/decisive signal (GATE.md §2c): image-dominated page,
            # regardless of any vector decoration wrapped around it.
            return ValidationResult(
                ok=True, format="pdf", page_count=doc.page_count, path="raster",
                ink_coverage_pct=ink_pct, object_count=object_count, image_coverage_pct=image_pct,
            )
        if object_count > 0 or ink_pct > 0:
            # Not image-dominated and carries some vector content — ink/
            # count floors are diagnostic only (see module docstring), so
            # a page that clears the image-coverage check keeps 001's
            # presence-based acceptance unchanged.
            return ValidationResult(
                ok=True, format="pdf", page_count=doc.page_count, path="vector",
                ink_coverage_pct=ink_pct, object_count=object_count, image_coverage_pct=image_pct,
            )
        return ValidationResult(
            ok=False,
            reason="empty_page",
            message=f"'{name}' page {page_index} has no vector drawing content and no "
            "embedded image (blank page)",
            ink_coverage_pct=ink_pct, object_count=object_count, image_coverage_pct=image_pct,
        )
    finally:
        doc.close()
