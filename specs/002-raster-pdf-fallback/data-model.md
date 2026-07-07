# Data Model: Raster Fallback Path (feature 002)

Additive-only evolution of feature 001's models (`backend/src/cadmorph/models.py`,
`deltas/models.py`). Rule of the release: **vector-path outputs serialize
byte-identically to today** — every new field is optional with a default that
`canonical_json` omits or that 001 outputs already imply. Enforced by the
SC-009 determinism regression test.

## Modified entities

### DrawingRevision (extended)

| New field | Type | Notes |
|-----------|------|-------|
| `path` | `Literal["vector","raster"]` (default `"vector"`) | Per-file path decision (FR-002/003). Drives all disclosure surfaces. |
| `raster_quality` | `RasterQuality \| None` (default None) | Present iff `path="raster"`. |

### RasterQuality (new)

| Field | Type | Notes |
|-------|------|-------|
| `effective_dpi` | `float` | R1 estimate |
| `sharpness` | `float` | variance of Laplacian |
| `contrast` | `float` | dynamic-range metric |
| `skew_degrees` | `float` | pre-correction estimate |
| `gate` | `Literal["pass","declined"]` | FR-005 outcome |
| `decline_reason` | `str \| None` | user-facing metric-named message |

### DrawingEntity / EntityState (extended — the FR-016 traceability core)

| New field | Type | Notes |
|-----------|------|-------|
| `field_provenance` | `dict[str, LabeledValue]` (default `{}`) | Keys: `"kind"`, `"text_payload"`, `"dimension_value"`, `"bbox"`. Each `LabeledValue` reuses the existing pattern verbatim: `provenance="inference"` REQUIRES `confidence` (existing validator). Vector-path entities leave the map empty ⇒ every field is vector-exact by 001's construction; raster-recovered entities MUST populate an entry for every populated recovered field. |
| `unreadable_fields` | `list[str]` (default `[]`) | FR-010: fields recovery attempted but could not read reliably. A field name MUST NOT appear both here and populated with a value. |
| `consolidated_from` | `list[str]` (default `[]`) | R5 fragmentation rule: source recovered-entity IDs merged into this composite. Traceability for the one-to-many case. |

**Invariants** (model validators):
- `path="raster"` revision ⇒ every entity with a populated `kind`/`text_payload`/`dimension_value` has a matching `field_provenance` entry with `provenance="inference"`.
- `field_provenance[k].provenance="inference"` ⇒ `confidence` present (inherited from `LabeledValue`).
- `unreadable_fields ∩ populated fields = ∅`.

**Renderer contract**: the three FR-016 channels are a pure function of
`field_provenance` + `unreadable_fields`. Plain fields keep the display
value (001 consumers untouched); flag rendering never inspects anything else.

### EntityDelta (extended)

| New field | Type | Notes |
|-----------|------|-------|
| `assertion` | `Literal["confident","tentative"]` (default `"confident"`) | FR-012. `tentative` iff the weakest calibrated supporting signal falls below the confident floor (R6). |
| `change_evidence` | `ChangeEvidence \| None` (default None) | Raster/mixed only: what supports this delta. |

### ChangeEvidence (new)

| Field | Type | Notes |
|-------|------|-------|
| `mask_support` | `LabeledValue \| None` | BIT region probability (inference + confidence) |
| `match_similarity` | `LabeledValue \| None` | mirror of `EntityMatch.similarity` |
| `weakest_signal` | `str` | which signal set the assertion level (audit trail for R6) |

### EntityMatch (extended)

- `tier` literal gains `"cross-modal"` (R5 mixed cascade). Existing tiers untouched.

### ChangeReport (extended)

| New field | Type | Notes |
|-----------|------|-------|
| `path_disclosure` | `PathDisclosure \| None` (default None) | FR-003/019; None for pure vector runs keeps 001 bytes identical. |
| `tentative_count` | `int` (default 0) | FR-012/022 filter support. |

### PathDisclosure (new)

| Field | Type | Notes |
|-------|------|-------|
| `old_path` / `new_path` | `Literal["vector","raster"]` | per-file |
| `comparison_mode` | `Literal["vector","raster","mixed"]` | derived |
| `reliability_note` | `str` | fixed user-facing text: mixed/raster runs carry the scan-comparison reliability statement (clarified FR-015 contract) |

## New raster-internal entities (never cross the delta contract)

| Entity | Purpose | Key fields |
|--------|---------|-----------|
| `ChangeRegion` | BIT output unit (R3) | region polygon (sheet coords), mean probability, tile provenance |
| `RecoveredEntity` | detector+OCR output pre-graph (R4) | deterministic ID `sha1(revision_id \| kind \| quantized polygon)`, oriented region, kind `LabeledValue`, OCR text `LabeledValue`, parsed dimension `LabeledValue`, unreadable flags |
| `MixedMatchCandidate` | R5 cascade working record | vector entity ID, recovered entity ID, spatial/content/kind scores, tier reached |

`RecoveredEntity` is converted into a standard `DrawingEntity` (with
`field_provenance` populated) by `raster/recover.py`, so everything
downstream of extraction consumes only `DrawingGraph` — preserving 001's
single-seam architecture. `ChangeRegion` additionally feeds R5's leftover
rule and `ChangeEvidence.mask_support`.

## State transitions

```
upload → validation: per-file {vector | raster+quality-gate | declined(reason)}
       → registration: {aligned | failed → declined("not same sheet")}
       → [raster/mixed only] change mask → recovery (changed regions only)
       → matching: vector-vector cascade | mixed cascade (R5) | raster-raster cascade
       → deltas: assertion ∈ {confident, tentative}; values ∈ {exact, flagged-inferred, unreadable}
       → summarize/markup/report: flags rendered from field_provenance only
```

Declines at any stage produce `outcome="declined"` with the stage's
user-facing reason — same contract as 001, two new reason kinds
(`quality_too_low`, unchanged `alignment_failed`).
