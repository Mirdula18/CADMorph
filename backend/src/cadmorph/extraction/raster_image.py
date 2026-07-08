"""Embedded-image extraction for raster-path pages (feature 002).

Lives in extraction/, not raster/, because fitz access is confined to
extraction/ (backend/tests/unit/test_provider_seam.py::
test_fitz_confined_to_extraction) — raster/quality.py and everything
downstream of extraction consumes plain numpy arrays, never a fitz.Page.
"""

from __future__ import annotations

from pathlib import Path

import fitz
import numpy as np


def load_raster_page_image(path: str | Path, page_index: int = 0) -> tuple[np.ndarray, float, float]:
    """The single embedded raster image on this page (grayscale numpy
    array) plus the page's physical width/height in inches. Assumes
    exactly one near-full-page image, per validation.py's raster-path
    decision."""
    doc = fitz.open(path)
    try:
        page = doc[page_index]
        infos = page.get_image_info(xrefs=True)
        if not infos:
            raise ValueError(f"page {page_index} has no embedded image")
        largest = max(
            infos, key=lambda i: (i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1])
        )
        pix = fitz.Pixmap(doc, largest["xref"])
        if pix.colorspace is None or pix.colorspace.n > 1:
            pix = fitz.Pixmap(fitz.csGRAY, pix)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
        return arr, page.rect.width / 72.0, page.rect.height / 72.0
    finally:
        doc.close()
