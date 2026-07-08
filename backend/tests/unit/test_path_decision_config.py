"""PATH_DECISION floor values are provisional (T011), not calibrated.

Locks the current values in so a drive-by edit doesn't silently change
behavior without updating the citations these values depend on.
"""

from __future__ import annotations

from cadmorph.config import PATH_DECISION


def test_image_coverage_floor_is_the_unvalidated_interim_default():
    """data/fixtures/002/GATE.md §2c "Interim default (2026-07-07)": 70.0
    is the top of the recommended 50-70% range, a placeholder chosen from
    reasoning about that range, NOT from measured distributions on real
    vector exports with small legitimate embedded images. It does not
    satisfy T029's "distributions reviewed before locking" criterion (R1)
    and must not be treated as calibrated."""
    assert PATH_DECISION.image_coverage_floor_pct == 70.0


def test_ink_and_count_floors_are_genuine_corpus_extrema():
    """data/fixtures/002/GATE.md §2 (ink, n=100 genuine pages, min 1.440%)
    and §2b (object count, n=100, min 15) — diagnostic-only floors, not
    independent reject gates (see validation.py module docstring)."""
    assert PATH_DECISION.ink_coverage_floor_pct == 1.440
    assert PATH_DECISION.object_count_floor == 15
