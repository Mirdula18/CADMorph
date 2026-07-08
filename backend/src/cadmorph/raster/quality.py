"""Raster scan-quality gate (R1, FR-005): deterministic OpenCV metrics.

Computed on the page's embedded raster image (feature 002's raster path is
always exactly one full-page image per validation.py's decisive
image-coverage signal): effective-DPI estimate (embedded image resolution
vs. the PDF page's media box), sharpness (variance of Laplacian), contrast
(intensity std-dev), and skew (page rotation via minAreaRect). Each metric
gets a floor; failing any floor declines with the metric(s) named in the
message (FR-005) — never a vague "quality too low."

Takes a plain numpy array, never a fitz.Page: fitz access is confined to
extraction/ (test_provider_seam.py::test_fitz_confined_to_extraction).
extraction/raster_image.py owns turning a PDF page into the
(image, page_width_in, page_height_in) this module consumes.

Floor values are PROVISIONAL (T012, cadmorph.config.QUALITY) pending final
calibration against the FR-025 degradation grid with distributions
reviewed before locking (T029, research.md R1). The metric FORMULAS
themselves were tuned against a measured DPI x profile x seed calibration
grid before landing here — research.md's literally-specified formulas do
not work as written:

- Sharpness: raw Laplacian variance is backwards on noisy scans — noise
  inflates high-frequency variance, so "harsh" measured HIGHER than
  "clean" (~4600-5000 vs ~500-2000) and DECREASED with DPI. Fixed with a
  median-blur denoise pass + resize-to-fixed-working-resolution before
  measuring (raw variance is also not DPI-invariant).
- Contrast: raw min-max range is degenerate — any line drawing has some
  pure-white and pure-black pixels, so it measured exactly 255.0 on every
  single calibration sample, never varying. Michelson contrast
  ((max-min)/(max+min)) on the denoised image was tried and rejected — it
  still saturates to ~1.0 on most samples for the same reason. Intensity
  std-dev on the SAME denoised+resized image sharpness uses is a measured
  improvement (at 150+ DPI, clean now measures higher than harsh, where
  raw std had it backwards) but remains imperfect — still inverted at 75
  DPI. Weakest of the four metrics; flagged for T029 attention.
- Skew: Hough dominant-line-angle frequently read 0.0deg on real skew and
  occasionally locked onto a spurious diagonal (+-45/22.5deg garbage).
  minAreaRect over Otsu-thresholded foreground pixels is robust:
  validated against forced 15-20deg rotations (independent of degrade
  profiles) and reproduced the exact magnitude every time, sign-corrected
  below to match PIL's Image.rotate() convention (positive =
  counter-clockwise) — OpenCV's raw rect angle has the opposite sign.
  Small degrade-profile skews (1-3deg) read close to 0 rather than
  tracking precisely — a real but minor limitation, since this floor
  exists to catch severe misalignment, not to precisely measure normal
  scanning skew (that's registration's job, T015).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

from cadmorph.config import QUALITY

_WORK_WIDTH_PX = 1000  # fixed working resolution for DPI-invariant sharpness/contrast


@dataclass(frozen=True)
class QualityResult:
    gate: Literal["pass", "declined"]
    effective_dpi: float
    sharpness: float
    contrast: float
    skew_degrees: float
    decline_reason: str | None = None


def _denoised_working_copy(arr: np.ndarray) -> np.ndarray:
    """Median-blur denoise + resize to a fixed working resolution — shared
    preprocessing for sharpness and contrast (module docstring)."""
    denoised = cv2.medianBlur(arr, 3)
    h, w = arr.shape
    work_h = max(1, int(h * _WORK_WIDTH_PX / w))
    return cv2.resize(denoised, (_WORK_WIDTH_PX, work_h), interpolation=cv2.INTER_AREA)


def _skew_degrees(arr: np.ndarray) -> float:
    _, binary = cv2.threshold(arr, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = cv2.findNonZero(binary)
    if coords is None or len(coords) <= 10:
        return 0.0
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle += 90
    elif angle > 45:
        angle -= 90
    # Sign correction lives HERE, not at any call site: OpenCV's
    # minAreaRect angle convention is the opposite of PIL's
    # Image.rotate() (positive = counter-clockwise), which synthgen's
    # degrade() uses. Validated against forced 15-20deg rotations
    # (module docstring) — magnitude was exact, sign was consistently
    # flipped.
    return -float(angle)


def assess_quality(image: np.ndarray, page_width_in: float, page_height_in: float) -> QualityResult:
    img_h, img_w = image.shape
    effective_dpi = (
        min(img_w / page_width_in, img_h / page_height_in)
        if page_width_in and page_height_in
        else 0.0
    )

    working = _denoised_working_copy(image)
    sharpness = float(cv2.Laplacian(working, cv2.CV_64F).var())
    contrast = float(working.std())
    skew_degrees = _skew_degrees(image)

    reasons: list[str] = []
    if effective_dpi < QUALITY.effective_dpi_floor:
        reasons.append(
            f"resolution too low: ~{effective_dpi:.0f} DPI effective, "
            f"minimum {QUALITY.effective_dpi_floor:.0f}"
        )
    if sharpness < QUALITY.sharpness_floor:
        reasons.append(
            f"image too blurry: sharpness {sharpness:.1f}, minimum {QUALITY.sharpness_floor:.1f}"
        )
    if contrast < QUALITY.contrast_floor:
        reasons.append(f"contrast too low: {contrast:.1f}, minimum {QUALITY.contrast_floor:.1f}")
    if abs(skew_degrees) > QUALITY.skew_floor_degrees:
        reasons.append(
            f"skew too severe: {skew_degrees:.1f}°, maximum {QUALITY.skew_floor_degrees:.1f}°"
        )

    if reasons:
        return QualityResult(
            gate="declined", effective_dpi=effective_dpi, sharpness=sharpness,
            contrast=contrast, skew_degrees=skew_degrees, decline_reason="; ".join(reasons),
        )
    return QualityResult(
        gate="pass", effective_dpi=effective_dpi, sharpness=sharpness,
        contrast=contrast, skew_degrees=skew_degrees,
    )
