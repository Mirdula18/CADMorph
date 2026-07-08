"""Raster fallback path (feature 002) additive model extensions (T008)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from cadmorph.deltas.models import canonical_json
from cadmorph.models import (
    DrawingEntity,
    DrawingGraph,
    DrawingRevision,
    LabeledValue,
    RasterQuality,
)


def _revision(path: str = "vector", raster_quality: RasterQuality | None = None) -> DrawingRevision:
    return DrawingRevision(
        revision_id="old",
        source_filename="a.pdf",
        format="pdf",
        sheet_width=100.0,
        sheet_height=100.0,
        sheet_diagonal=141.4,
        content_hash="abc123",
        path=path,
        raster_quality=raster_quality,
    )


def _quality(gate: str = "pass") -> RasterQuality:
    return RasterQuality(
        effective_dpi=200.0, sharpness=50.0, contrast=0.6, skew_degrees=0.5, gate=gate
    )


def _entity(text_payload: str | None = "D14", field_provenance=None) -> DrawingEntity:
    return DrawingEntity(
        entity_id="e-1",
        kind="text",
        bbox=(0.0, 0.0, 10.0, 10.0),
        geometry_signature="sig",
        text_payload=text_payload,
        field_provenance=field_provenance or {},
    )


def test_raster_quality_matches_path_both_directions():
    with pytest.raises(ValidationError):
        _revision(path="raster", raster_quality=None)
    with pytest.raises(ValidationError):
        _revision(path="vector", raster_quality=_quality())
    _revision(path="raster", raster_quality=_quality())
    _revision(path="vector", raster_quality=None)


def test_unreadable_fields_cannot_be_populated():
    with pytest.raises(ValidationError):
        DrawingEntity(
            entity_id="e-1",
            kind="text",
            bbox=(0, 0, 10, 10),
            geometry_signature="sig",
            text_payload="D14",
            unreadable_fields=["text_payload"],
        )


def test_raster_graph_missing_field_provenance_entry_fails():
    """A populated field with NO field_provenance entry at all must fail —
    not just a present-but-wrong entry."""
    entity = _entity(text_payload="D14", field_provenance={})
    with pytest.raises(ValidationError, match="lacks an inference field_provenance entry"):
        DrawingGraph(
            revision=_revision(path="raster", raster_quality=_quality()),
            entities=[entity],
            edges=[],
        )


def test_raster_graph_wrong_provenance_value_fails():
    entity = _entity(
        text_payload="D14",
        field_provenance={"text_payload": LabeledValue(value="D14", provenance="vector-exact")},
    )
    with pytest.raises(ValidationError, match="lacks an inference field_provenance entry"):
        DrawingGraph(
            revision=_revision(path="raster", raster_quality=_quality()),
            entities=[entity],
            edges=[],
        )


def test_raster_graph_with_correct_provenance_passes():
    entity = _entity(
        text_payload="D14",
        field_provenance={
            "kind": LabeledValue(value="text", provenance="inference", confidence=0.95),
            "text_payload": LabeledValue(value="D14", provenance="inference", confidence=0.9),
        },
    )
    graph = DrawingGraph(
        revision=_revision(path="raster", raster_quality=_quality()),
        entities=[entity],
        edges=[],
    )
    assert graph.entities[0].field_provenance["text_payload"].confidence == 0.9


def test_vector_graph_skips_provenance_check():
    entity = _entity(text_payload="D14", field_provenance={})
    graph = DrawingGraph(revision=_revision(path="vector"), entities=[entity], edges=[])
    assert graph.entities[0].text_payload == "D14"


def test_raster_graph_serializes_populated_provenance_fields():
    """Bidirectional companion to the vector-path omission tests: a
    RASTER-path entity/revision with non-empty raster fields must still
    carry those keys in canonical_json. The model_serializer must omit
    only defaults, not blanket-suppress the keys."""
    entity = DrawingEntity(
        entity_id="e-1",
        kind="text",
        bbox=(0.0, 0.0, 10.0, 10.0),
        geometry_signature="sig",
        text_payload="D14",
        field_provenance={
            "kind": LabeledValue(value="text", provenance="inference", confidence=0.95),
            "text_payload": LabeledValue(value="D14", provenance="inference", confidence=0.9),
        },
        unreadable_fields=["dimension_value"],
        consolidated_from=["r-1", "r-2"],
    )
    graph = DrawingGraph(
        revision=_revision(path="raster", raster_quality=_quality()),
        entities=[entity],
        edges=[],
    )
    dumped = json.loads(canonical_json(graph))
    assert dumped["revision"]["path"] == "raster"
    assert dumped["revision"]["raster_quality"]["gate"] == "pass"
    e = dumped["entities"][0]
    assert e["field_provenance"]["kind"]["provenance"] == "inference"
    assert e["field_provenance"]["text_payload"]["value"] == "D14"
    assert e["unreadable_fields"] == ["dimension_value"]
    assert e["consolidated_from"] == ["r-1", "r-2"]
