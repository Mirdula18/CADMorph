"""SC-009 regression (T010): the feature-002 model additions must be
invisible on the vector path (data-model.md's additive-only, byte-identical
contract).

The golden fixture was captured by running extraction+graph-build on the
committed data/gt/pair01/v1.pdf against the pre-002 commit (models.py before
T008/T009); canonical_json today must still match it exactly.
"""

from __future__ import annotations

import json
from pathlib import Path

from cadmorph.deltas.models import canonical_json
from cadmorph.determinism import seed_all
from cadmorph.extraction.provider import get_provider
from cadmorph.graph.build import build_graph

REPO_ROOT = Path(__file__).resolve().parents[3]
PAIR01_V1 = REPO_ROOT / "data" / "gt" / "pair01" / "v1.pdf"
GOLDEN = Path(__file__).parent / "pair01_v1_vector_pre_raster.json"

RASTER_ADDITIVE_KEYS = {
    "path",
    "raster_quality",
    "field_provenance",
    "unreadable_fields",
    "consolidated_from",
}


def _extract_pair01_v1() -> str:
    seed_all()
    graph = get_provider("pdf").extract(PAIR01_V1, "old")
    graph = build_graph(graph)
    return canonical_json(graph)


def _collect_keys(value: object, found: set[str]) -> None:
    if isinstance(value, dict):
        found.update(value.keys())
        for v in value.values():
            _collect_keys(v, found)
    elif isinstance(value, list):
        for v in value:
            _collect_keys(v, found)


def test_vector_path_matches_pre_raster_baseline():
    """SC-009: byte-identical to the frozen pre-002 snapshot."""
    golden = GOLDEN.read_text(encoding="utf-8")
    assert _extract_pair01_v1() == golden


def test_vector_path_never_emits_raster_additive_keys():
    """Structural companion to the golden-file check: independent of
    whatever legitimate 001 fields are added in the future, a vector-path
    graph must never surface the feature-002 additive keys at all (they are
    omitted at their default by the model_serializer on DrawingRevision/
    DrawingEntity, not merely absent by coincidence)."""
    parsed = json.loads(_extract_pair01_v1())
    found: set[str] = set()
    _collect_keys(parsed, found)
    assert not (found & RASTER_ADDITIVE_KEYS)
