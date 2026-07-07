# Implementation Plan: Scanned & Raster PDF Change Detection (Raster Fallback Path)

**Branch**: `002-raster-pdf-fallback` | **Date**: 2026-07-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-raster-pdf-fallback/spec.md`

## Summary

Accept scanned/rasterized PDFs (currently rejected at validation) and produce
the same category of change report as the vector path, with every
pixel-recovered value provenance-flagged per FR-013–FR-016. Pipeline:
per-file path decision + scan-quality gate; registration via
SuperPoint+LightGlue keypoints + seeded RANSAC (cross-modal for mixed pairs:
the vector revision is rendered to pixels for *transform estimation only* —
a guarded, justified Constitution-I exception recorded in Complexity
Tracking); change localization via a BIT (Bitemporal Image Transformer)
implemented in-repo and retrained from scratch on synthgen's new
rasterized/degraded fixtures (FR-025, early blocking work); entity recovery
in changed regions via a permissively-licensed OBB detector (**YOLOv11
rejected on AGPL-3.0 grounds** — see research R4) + docTR OCR; a new
**mixed-pair matching cascade** (first-class design, research R5) correlates
inference-recovered raster entities with exact vector entities; deltas reuse
the frozen `EntityDelta` contract with additive provenance/assertion
extensions so summarization, markup, report, and frontend render the
three-channel flags from structured data only.

## Technical Context

**Language/Version**: Python 3.11+ (backend, synthgen), TypeScript/React
(frontend) — unchanged from feature 001

**Primary Dependencies (new)**: OpenCV (image ops, warping, quality
metrics), LightGlue + SuperPoint (Apache-2.0 code; weights retrained/verified
per research R2), BIT change-detection architecture implemented in-repo on
PyTorch (retrained from scratch, no aerial/satellite weights), permissive
OBB detector — D-FINE/RT-DETR-family (Apache-2.0) with in-repo OBB head,
MMRotate (Apache-2.0) as gated fallback (research R4; **no Ultralytics/AGPL
dependency**), docTR (Apache-2.0) for local OCR. Existing: PyMuPDF (also
renders PDF pages to images), PyTorch, Pydantic v2, FastAPI, structlog

**Storage**: Same filesystem job store; raster jobs add intermediate
artifacts (rendered pages, change masks, recovered-entity JSON) under the
comparison ID

**Testing**: pytest; extended `tools/synthgen` producing rasterized +
degraded ground-truth pairs (FR-025) as the validation gate for every raster
stage (Constitution V); automated flag-presence tests over generated outputs
(SC-006b); vector-path regression suite must stay byte-identical (SC-009)

**Target Platform**: Same self-hosted server; CPU-only inference must stay
inside the SC-008 budget (GPU optional accelerator, never required)

**Project Type**: Web application (backend + frontend) — extends feature 001

**Performance Goals**: Raster comparison of one standard sheet (up to A1 @
~300 DPI) completes in under 5 minutes end to end (SC-008); detection ≥85%
overall on degraded fixtures, ≥95% for supra-annotation-size entities,
false positives ≤10% of confident assertions, zero asserted changes on
re-scan pairs in ≥95% of trials (SC-002/003)

**Constraints**: Raster path only when a file has no usable vector content
(Constitution I, FR-002/023); every pixel-recovered value flagged via the
`LabeledValue` provenance+confidence pattern and rendered through three
channels (FR-013–016); unreadable values stated, never guessed (FR-010);
all inference local to operator infrastructure (FR-024); thresholds
calibrated on fixture distributions and reviewed before locking; matcher
validation run in both directions (missed-change AND fabricated-change)

**Scale/Scope**: Sheets up to A1 at 150–400 DPI scans; one page per
comparison; raster pairs, vector pairs (unchanged), and mixed pairs

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | Principle | Status | How the design complies |
|---|-----------|--------|-------------------------|
| I | Vector-Native First | PASS (one justified exception) | Path decision is per-file: usable vector content ⇒ vector extraction, always (FR-002/023). The raster path activates only for files with no usable vector layer — exactly the sanctioned fallback. All raster outputs are labeled raster-derived (FR-003/013). **Exception**: in mixed pairs the vector revision is rendered to pixels solely to estimate the registration transform (research R2); no entity, value, or delta is ever derived from that rendering. Justified in Complexity Tracking. |
| II | Grounded Outputs | PASS | Summarization still consumes only typed `EntityDelta` records; the raster path feeds recovered values INTO deltas as `LabeledValue`s (provenance=`inference`, confidence required by the existing model validator). Unreadable ⇒ explicit `unreadable` state in the delta, template renders "value could not be read" (FR-010). The summarizer gains no pixel access; module-boundary tests from 001 extended to the raster provider. |
| III | Entity-Level Traceability | PASS | Recovered raster entities get deterministic IDs (hash of revision + region geometry, research R4). Every raster/mixed delta carries entity ID, change type, before/after `EntityState`, and anchor bbox; markup highlights and report lines share delta IDs exactly as in 001. Tentative detections (FR-012) are still full delta records — flagged, never aggregate claims. |
| IV | Determinism Where Possible | PASS | Vector path untouched (SC-009 byte-identical regression gate). Raster inference is the constitutionally sanctioned domain ("permitted only where deterministic extraction is impossible") and every inferred value is flagged with confidence via `LabeledValue`. Raster stages are engineered deterministic anyway: seeded RANSAC, fixed weights in eval mode, deterministic tiling/ordering — same discipline as 001's models. |
| V | Ground-Truth Validation Before Trust | PASS | FR-025 fixtures (rasterized + degraded synthgen pairs with known injected changes) are an early **blocking** work item, mirroring 001 where synthgen preceded all model-dependent tasks. Per-stage gates with precision/recall: quality gate, registration, BIT change mask, entity recovery (detector+OCR), mixed matcher, deltas, flag rendering. No stage is built upon before its gate passes. |

**FR-016 traceability gate**: the three-channel flag (text marker `~`+label,
non-color glyph, color reinforcement) is rendered exclusively from
`LabeledValue.provenance`/`confidence` fields present in the delta contract —
if a value's flag can't be traced to a provenance field, the design is wrong
(see data-model.md and contracts/flag-marking-checklist.md).

**Post-design re-check (after Phase 1)**: PASS — the `EntityDelta` contract
extension is additive-only (v1.1: per-field provenance map, `assertion`,
revision `path`) so 001 outputs remain schema-valid and byte-identical; the
mixed-matcher design confines the rendered vector image to `register/`
(transform out, nothing else); the flag-marking checklist enumerates every
surface and is itself a versioned contract artifact. No new violations
introduced by the design.

## Project Structure

### Documentation (this feature)

```text
specs/002-raster-pdf-fallback/
├── plan.md              # This file
├── research.md          # Phase 0 output (R1–R10)
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output (validation scenarios)
├── contracts/
│   ├── api-extensions.md            # API deltas vs 001 contract
│   ├── entity-delta-v1.1.md         # additive schema extension
│   └── flag-marking-checklist.md    # SC-006a release-gate checklist
└── tasks.md             # Phase 2 output (/speckit-tasks — NOT created here)
```

### Source Code (repository root)

```text
backend/src/cadmorph/
├── extraction/
│   ├── validation.py        # MODIFIED: reject → per-file path decision (vector|raster) + quality gate hook (FR-002/005)
│   └── raster_provider.py   # NEW: RasterExtractionProvider → DrawingGraph of recovered entities (plugs the 001 seam)
├── raster/                  # NEW package — everything pixel-touching lives here
│   ├── quality.py           # scan-quality gate: DPI estimate, blur, contrast (FR-005, R1)
│   ├── render.py            # PDF page → image; ALSO vector→image for registration ONLY (guarded, R2)
│   ├── registration.py      # SuperPoint+LightGlue+seeded RANSAC → SimilarityTransform (R2)
│   ├── changemask.py        # BIT architecture (in-repo) + tiled inference → change regions (R3)
│   ├── detect.py            # OBB detector wrapper (permissive family, R4)
│   ├── ocr.py               # docTR text recognition + dimension parsing (R4)
│   └── recover.py           # change regions → RecoveredEntity → DrawingGraph w/ provenance (R4)
├── match/
│   └── mixed.py             # NEW: mixed-pair matching cascade (R5) — vector-exact × raster-recovered
├── deltas/
│   ├── models.py            # MODIFIED additively: field provenance map, assertion, path (R7)
│   └── compute.py           # MODIFIED: raster/mixed delta rules, tentative assertion (R5/R6)
├── report/                  # MODIFIED: three-channel flags in markup + printable report (R8)
├── summarize/               # MODIFIED: templates render ~marker/label/unreadable from provenance (R8)
├── pipeline.py              # MODIFIED: path decision stage, raster/mixed stage graph, disclosure
└── api/routes.py            # MODIFIED: path disclosure, tentative filter, new rejection reasons

backend/tests/
├── groundtruth/             # NEW gates: registration, changemask, recovery, mixed-match, raster e2e
├── unit/                    # quality gate, recover, mixed cascade, flag rendering, provenance
└── determinism/             # vector-path byte-identity regression (SC-009) + seeded raster repeatability

tools/synthgen/synthgen/
├── raster.py                # NEW: page rendering + seeded degradation ops (FR-025, R9)
└── __main__.py              # MODIFIED: --raster / --degrade profiles

frontend/src/
├── components/InferredValue.tsx   # NEW: three-channel flag component (R8)
├── components/PathBanner.tsx      # NEW: path disclosure banner (FR-003/019)
└── components/ChangeList.tsx      # MODIFIED: tentative filter (FR-022), flag rendering
```

**Structure Decision**: extend the existing backend+frontend web application.
All pixel-consuming code is quarantined in `backend/src/cadmorph/raster/`
(plus the one guarded render call for registration), preserving 001's
module-boundary rule that summarization/report code can never import
pixel-touching modules.

## Dependency Gates (binding for /speckit-tasks)

The task list generated from this plan MUST encode the following blocking
edges as explicit task dependencies — none of these orderings is optional
or satisfiable in parallel. An artifact on the left must exist and have
**passed its validation gate** before any task on the right starts.

```text
D0  synthgen raster/degradation extension (R9, FR-025)
    — fixtures generated: raster pairs, mixed pairs, null pairs,
      change masks, oriented boxes, manifests
     │
     ├─► D1a SuperPoint retrain + LightGlue tuning (R2)  ─► D2 registration gate
     ├─► D1b BIT training from scratch (R3)              ─► D3 change-mask gate
     └─► D1c OBB detector training from scratch (R4)     ─► D4 recovery gate
                                                              │
D4  recovery gate ─► D5 detector confusion matrix MEASURED on held-out
                     fixtures (per-kind confusion counts, published with
                     the gate report)
                      │
D5  confusion matrix ─► D6 mixed-cascade kind-compatibility relation
                        DERIVED from D5 (tier X1) + spatial/content
                        weights and floors calibrated on mixed fixtures
                        (tier X3), distributions reviewed before locking
                         │
D2 + D3 + D6 ──────────► D7 mixed-pair matcher gate (R5): P/R,
                         bidirectional leftover P-R, SC-010 byte-equality
                          │
D7 ────────────────────► D8 delta/assertion calibration (R6) ─► e2e gates
```

Explicit statement of the chain the review asked about:
**D0 (fixtures) → D1c (detector trained) → D4/D5 (gate passed, confusion
matrix measured) → D6 (kind gate calibrated from that matrix) → D7 (mixed
cascade validated)**. The confusion matrix is a *produced artifact* of the
D4 gate report, not a side effect: the D6 task consumes it by file
reference, so the dependency is mechanical, not conventional.

D8 is split in two passes: a **base pass after D4** calibrates the
raster-raster signal sources (detector/OCR/BIT) so US1 can gate and ship,
and a **completion pass after D7** adds cross-modal match similarity as a
source. The graph's `D7 → D8` edge refers to the completion pass; tasks.md
encodes the split as T026 (base) and T047 (complete).

Rules for tasks.md:
- Every training/calibration task lists its D-node prerequisite by name.
- No implementation task for a stage may close before its gate task (D2,
  D3, D4, D7) passes — mirroring feature 001's synthgen-first ordering.
- Threshold-locking tasks (quality floors, unreadable floor, D6 weights,
  tentative boundary) each include a "distributions presented and
  reviewed" completion criterion (R1/R6 workflow requirement).

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Constitution I (letter): mixed pairs render the vector revision to an image inside `raster/render.py` | Cross-modal registration (scan ↔ vector sheet) needs a common representation to estimate the alignment transform; keypoint matching is the only reliable way to align a degraded scan to a clean sheet. The rendering's ONLY output is a `SimilarityTransform`; no entity, text, value, bbox, or delta is derived from vector pixels — vector-side extraction stays fully vector-native (FR-015/023, SC-010 gate). Guarded by module boundary + a test asserting the rendered image object never reaches recovery/delta code paths. | (a) Matching vector entity anchors directly to raster keypoints without rendering: no cross-modal descriptor exists for "exact path geometry ↔ scanned pixels"; hand-built anchor detectors on scans were 001-rejected territory (unreliable on degraded input). (b) Rejecting mixed pairs: descoped by clarification 2026-07-06 — mixed pairs are in scope. |
| Constitution IV (scope): broad inference on the raster path (change mask, detector, OCR, kind labels) | This is precisely the fallback domain Principle IV sanctions: deterministic extraction from pixels is impossible. Every inferred value flows through `LabeledValue` (provenance=`inference`, mandatory confidence) — enforced by the existing model validator, extended per-field in v1.1. | A "deterministic-only" raster path (pure pixel diff, no recovery) cannot name entities, types, or values at all — it would fail FR-008/009 and produce untraceable blob-level claims, violating Principle III. |
