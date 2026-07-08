"""Detection thresholds (research R6/R7) — calibrated, not guessed.

research.md supplies starting points (similarity 0.85, displacement 5% of the
sheet diagonal) and mandates that the operating points be validated on
synthgen pairs with known moves before the defaults are trusted
(Constitution V). The values below are the CALIBRATED operating points; the
calibration evidence and assertions live in
backend/tests/groundtruth/test_matching.py (T025). Change them only together
with that test.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThresholdConfig:
    # Learned-tier acceptance: minimum Siamese cosine similarity for a
    # cross-revision pairing (R6 tier 3). Calibrated on the gap between
    # true-correspondence similarities and best false-pair similarities.
    similarity: float

    # R7 moved-vs-removed: a learned-tier pair further apart than this
    # fraction of the sheet diagonal is split into removed + added.
    # Calibrated on the synthgen move-distance sweep (genuine moves up to
    # ~15% of the diagonal) vs the "twin" fixture (identical shape
    # re-appearing at ~40% of the diagonal, which must NOT merge).
    displacement_rel: float

    # Exact-tier position tolerance (R6 tier 1): ε as fraction of diagonal.
    position_eps_rel: float = 0.001

    # Attribute-tier "same place" tolerance (R6 tier 2): entities whose
    # centers moved less than this are candidates for in-place modification.
    tier2_tol_rel: float = 0.01


# Calibrated operating points (T025). research.md starting points were
# similarity=0.85, displacement_rel=0.05. Measured on the synthgen sweep
# (see test_matching.py): true tier-3 pairs range 0.549..1.0 (the GAT
# encoder is neighborhood-sensitive, so far-moved entities lose similarity);
# one-sided false pairs top out at -0.05. similarity=0.30 splits that gap
# with ~0.25 margin each way. Genuine moves reach 0.146 of the diagonal;
# the identical-shape twin sits at 0.417 — displacement_rel=0.20 separates
# them with margin on both sides.
CALIBRATED = ThresholdConfig(similarity=0.30, displacement_rel=0.20)


@dataclass(frozen=True)
class SeverityConfig:
    """Printable-report severity thresholds (report/severity.py).

    Deterministic classification from measured change volume:
        affected_area_pct >= area_high   OR total >= changes_high   -> High
        affected_area_pct >= area_medium OR total >= changes_medium -> Medium
        otherwise                                                   -> Low
    Tune here, never inline in report code.
    """

    area_high: float = 15.0
    changes_high: int = 50
    area_medium: float = 5.0
    changes_medium: int = 10


SEVERITY = SeverityConfig()


@dataclass(frozen=True)
class PathDecisionConfig:
    """Usable-vector-content path decision (extraction/validation.py, T011).

    PROVISIONAL (T011) pending final calibration with distributions
    reviewed before locking (T029, data/fixtures/002/GATE.md Open Items
    #1). image_coverage_floor_pct is the PRIMARY/decisive signal — the
    only one of the three that survives GATE.md §2c's adversarial
    elaborate_titleblock case (a decoration style that pushes both ink
    coverage and vector object count into genuine-page range at once) —
    and is separately flagged UNVALIDATED there: no real-world vector
    export with a small legitimate embedded image has been sourced yet to
    calibrate it. ink_coverage_floor_pct/object_count_floor are measured
    and returned as diagnostics for T029's calibration harness only, not
    independent reject gates (validation.py module docstring).
    """

    image_coverage_floor_pct: float
    ink_coverage_floor_pct: float
    object_count_floor: int


# Measured against data/fixtures/002/GATE.md §2/§2b/§2c (n=100 genuine
# vector pages; 6 decorative-scan variants incl. elaborate_titleblock).
PATH_DECISION = PathDecisionConfig(
    image_coverage_floor_pct=70.0,  # UNVALIDATED interim default, GATE.md §2c
    ink_coverage_floor_pct=1.440,  # diagnostic only; genuine-corpus min (n=100), GATE.md §2
    object_count_floor=15,  # diagnostic only; genuine-corpus min (n=100), GATE.md §2b
)


@dataclass(frozen=True)
class QualityConfig:
    """Raster scan-quality gate (raster/quality.py, T012).

    PROVISIONAL (T012) pending final calibration against the FR-025
    degradation grid (SC-002/003 attainment vs. each metric, floor set
    where attainment collapses) with distributions reviewed before
    locking (T029, research.md R1). The metric FORMULAS (not just these
    floor values) were tuned against a measured DPI x profile x seed
    calibration grid before landing here — see raster/quality.py's module
    docstring for what was wrong with the literal research.md formulas
    and what was measured instead.
    """

    effective_dpi_floor: float
    sharpness_floor: float
    contrast_floor: float
    skew_floor_degrees: float


# Measured via a DPI x profile x seed calibration grid (synthgen
# office-scan/worn/harsh profiles) plus a forced large-rotation test
# (15-20 degrees, independent of degrade profiles) for skew.
QUALITY = QualityConfig(
    effective_dpi_floor=150.0,  # research.md R1 example + T029's SC-001 "legible... >=150 DPI"
    sharpness_floor=150.0,  # below measured legible-slice (150+ DPI office-scan/worn) min, 255.8
    contrast_floor=12.0,  # below measured legible-slice min, 20.07 (std of denoised/resized image)
    skew_floor_degrees=5.0,  # degrade-profile skew (1-3deg) reads ~0; severe skew reads exact magnitude
)
