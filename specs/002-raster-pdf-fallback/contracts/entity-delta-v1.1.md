# Contract: EntityDelta schema v1.1 (additive extension of 001's frozen v1.0)

Base: `specs/001-pdf-change-detection/contracts/entity-delta.schema.json`.
v1.1 adds fields; it removes and redefines nothing. **Compatibility
guarantee**: every valid v1.0 document is a valid v1.1 document, and the
vector path continues to emit byte-identical `canonical_json` (new fields
are default-omitted) — gated by the SC-009 determinism regression test.

## Additions

### EntityState
```jsonc
{
  "field_provenance": {            // NEW, default {}
    "<field>": {                   // field ∈ kind|text_payload|dimension_value|bbox
      "value": "string|number",
      "provenance": "inference",   // raster-recovered fields are always inference
      "confidence": 0.0            // REQUIRED when provenance=inference (v1.0 rule)
    }
  },
  "unreadable_fields": ["string"], // NEW, default [] — FR-010; disjoint from populated fields
  "consolidated_from": ["string"]  // NEW, default [] — R5 fragmentation traceability
}
```

### EntityDelta
```jsonc
{
  "assertion": "confident|tentative",  // NEW, default "confident" (FR-012)
  "change_evidence": {                 // NEW, optional, raster/mixed only
    "mask_support":    { "$ref": "LabeledValue" },
    "match_similarity":{ "$ref": "LabeledValue" },
    "weakest_signal":  "string"
  }
}
```

### EntityMatch
```jsonc
{ "tier": "exact|attribute|learned|cross-modal" }  // literal EXTENDED
```

### ChangeReport
```jsonc
{
  "path_disclosure": {                       // NEW, optional (absent on pure vector runs)
    "old_path": "vector|raster",
    "new_path": "vector|raster",
    "comparison_mode": "vector|raster|mixed",
    "reliability_note": "string"             // FR-015 scan-reliability statement
  },
  "tentative_count": 0                       // NEW, default 0
}
```

### DrawingRevision
```jsonc
{
  "path": "vector|raster",       // NEW, default "vector"
  "raster_quality": {            // NEW, optional; present iff path=raster
    "effective_dpi": 0.0, "sharpness": 0.0, "contrast": 0.0,
    "skew_degrees": 0.0, "gate": "pass|declined", "decline_reason": "string|null"
  }
}
```

## Consumer obligations (normative)

1. **Renderers** (summary templates, markup, printable report, frontend)
   MUST derive the FR-016 three-channel flag exclusively from
   `field_provenance` / `unreadable_fields`. A renderer that shows a value
   whose provenance entry is `inference` without the text marker AND glyph
   fails the flag-presence test suite (SC-006b).
2. **Renderers MUST NOT flag** values with no `field_provenance` entry
   (vector-exact by construction) — over-flagging is a test failure too
   (bidirectional rule, research R8).
3. `unreadable_fields` members render the fixed unreadable string; emitting
   any value for them is a contract violation (FR-010).
4. `assertion="tentative"` deltas MUST be visually separated and filterable
   (FR-012/022); they count in `tentative_count`.
5. Summarizers remain restricted to this contract as their ONLY input
   (Constitution II) — pixels, masks, and recovered-entity internals are
   not part of this schema and must never be.

Implementation lands as an updated `entity-delta.schema.json` beside 001's
plus the Pydantic model changes in `deltas/models.py` (data-model.md).
