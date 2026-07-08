"""Page rendering for raster registration (R2, T014).

Downscales an already-loaded full-resolution grayscale page image to a
fixed long-edge target (~2048px, research.md R2) and applies contrast
normalization (CLAHE), producing the image SuperPoint keypoint extraction
(T015) will actually run on. Takes a plain numpy array -- never touches
fitz (confined to extraction/, test_provider_seam.py). Full-resolution
loading lives in extraction/raster_image.py; this module is a downstream
transform only.

Scope note: research.md R2 also calls for rendering the VECTOR revision to
a matching-resolution image for mixed pairs ("solely to extract
keypoints") -- that rendering step needs fitz and belongs in extraction/
(T039, Phase 6/US3); this module's downscale_for_registration() is reused
there once extraction/ has produced the rendered array.
"""

from __future__ import annotations

import cv2
import numpy as np

LONG_EDGE_TARGET_PX = 2048  # research.md R2


def downscale_for_registration(
    image: np.ndarray, long_edge_px: int = LONG_EDGE_TARGET_PX
) -> tuple[np.ndarray, float]:
    """Resize a grayscale image so its longer edge equals ``long_edge_px``,
    preserving aspect ratio, then apply CLAHE contrast normalization.

    Returns ``(processed_image, scale)`` where ``scale = resized_dim /
    original_dim``. Multiply keypoint coordinates by ``1/scale`` to map
    back to full-resolution pixel space.
    """
    if image.ndim != 2:
        raise ValueError(f"expected a 2D grayscale array, got shape {image.shape}")
    h, w = image.shape
    if h == 0 or w == 0:
        raise ValueError("image has zero size")

    long_edge = max(h, w)
    scale = long_edge_px / long_edge
    new_w = max(1, round(w * scale))
    new_h = max(1, round(h * scale))
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(image, (new_w, new_h), interpolation=interpolation)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    normalized = clahe.apply(resized)
    return normalized, scale
