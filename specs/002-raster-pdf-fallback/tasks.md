# Tasks: Scanned & Raster PDF Change Detection (Raster Fallback Path)

**Input**: Design documents from `specs/002-raster-pdf-fallback/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: INCLUDED — Constitution V mandates ground-truth gates per stage;
SC-009 mandates a vector-path byte-identity regression; SC-006b mandates
automated flag-presence tests. Not optional for this project.

**Dependency Gates**: plan.md § Dependency Gates (D0–D8) is binding. Each
D-node is annotated on its task below; the mapping table at the bottom is
normative. A gate task must PASS before any task listing it as a
prerequisite may start.

**Organization**: Grouped by user story. US1 = raster-raster pairs (MVP);
US2 = markup + printable report on the raster path; US3 = mixed
vector/raster pairs. US3 deliberately builds on US1 model components
(detector, OCR, BIT) — mirroring 001, where US3 replaced US1's identity
registration.

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Add raster-path dependencies (opencv-python-headless, lightglue,
      python-doctr; pin versions; NO ultralytics — research R4 license
      decision) in backend/pyproject.toml
- [X] T002 [P] Extend import-linter contract: cadmorph.summarize AND
      cadmorph.report may never import cadmorph.raster (pixel quarantine,
      Constitution II) in backend/pyproject.toml

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL — contains D0.** No model training, calibration, or user-story
work starts before the fixture gate (T007) passes; every stage consumes the
v1.1 contract models (T008–T009).

- [X] T003 [D0] synthgen degradation ops: seeded noise/blur/skew/rotation/
      contrast/JPEG/vignette/speckle/banding with named profiles (clean,
      office-scan, worn, harsh), plus coarse-rotation variants (90/180/
      270°) as an orthogonal axis (spec edge case: rotated/upside-down
      scans) in tools/synthgen/synthgen/raster.py (R9)
- [X] T004 [D0] synthgen raster emission: DPI grid renders, per-pixel change
      masks from injected mutations, per-entity oriented boxes, degradation
      manifests (seed+params), null pairs (same sheet, two draws), mixed
      pairs (vector PDF × raster render) — CLI flags --raster/--dpi/
      --degrade/--null-pairs in tools/synthgen/synthgen/raster.py and
      tools/synthgen/synthgen/__main__.py. Also: freehand-redline mutation
      kind (seeded scribble polylines with truth records — spec edge case)
      in tools/synthgen/synthgen/pairs.py; decorative-vector fixture (scan
      page wrapped in a vector border/title block, for T011); truth.json
      gains a per-entity supra_annotation flag (bbox long edge > 1.5×
      median annotation text height on the sheet — THE SC-002 size
      threshold, referenced by T018 and T030)
- [X] T005 [P] [D0] Fixture reproducibility + label-alignment test: same
      seed → byte-identical outputs; masks/OBBs align with truth.json
      injected changes in tools/synthgen/tests/test_raster_fixtures.py
- [X] T006 [D0] Generate versioned fixture set (50 mutated pairs × DPI ×
      profiles + 20 null pairs + mixed variants) via quickstart.md § 0 into
      data/fixtures/002/ with manifest checksums
- [X] T007 [D0-GATE] Fixture gate review: coverage vs. R1–R6 gate needs
      (per-kind mutation counts, degradation grid, null/mixed counts)
      recorded in data/fixtures/002/GATE.md — **blocks T013+**
- [X] T008 Additive model extensions per data-model.md: DrawingRevision.path
      + RasterQuality; EntityState field_provenance/unreadable_fields/
      consolidated_from + invariant validators in
      backend/src/cadmorph/models.py
- [ ] T009 Delta contract v1.1: assertion, ChangeEvidence, PathDisclosure,
      tentative_count, EntityMatch tier "cross-modal" in
      backend/src/cadmorph/deltas/models.py; write
      specs/002-raster-pdf-fallback/contracts/entity-delta.schema.json
      (v1.1) + conformance test in backend/tests/unit/test_delta_schema_v11.py
- [X] T010 SC-009 regression: run the 001 benchmark pair pre/post model
      changes, assert byte-identical canonical_json (new fields
      default-omitted) in backend/tests/determinism/test_vector_regression.py
- [X] T011 Path decision rework: validation.py raster_or_empty →
      {raster-path | empty_page}; "usable vector content" becomes a
      measurable criterion, not mere presence. Per
      data/fixtures/002/GATE.md §2c: vector-entity-count AND ink-coverage
      alone is CONFIRMED INSUFFICIENT — an adversarial decoration style
      (elaborate_titleblock: multi-cell title-block grid, no genuine
      drawing content) measured ink=4.15% (exceeds genuine max 3.83%) AND
      count=52 (inside genuine range 15-83) simultaneously. The criterion
      MUST include embedded full-page-raster-image coverage as the
      primary signal (measured gap: decorative fixtures ~99.46% vs.
      genuine pages 0.000% — the only signal that survived the
      adversarial case), with entity count and ink coverage as secondary
      corroborating signals, not a sufficient pair on their own. All
      floor VALUES remain provisional here (confirmed in T029 with
      distributions reviewed before locking) — only the three-signal
      shape of the criterion is fixed by this evidence. Per-file path
      result; provider dispatch for path="raster" stub in
      backend/src/cadmorph/extraction/validation.py + integration test
      (scan accepted, empty rejected, vector unchanged, ALL 6 decorative
      variants incl. elaborate_titleblock → RASTER path) in
      backend/tests/integration/test_path_decision.py
- [X] T012 [P] Scan-quality gate with PROVISIONAL floors (effective-DPI,
      Laplacian sharpness, contrast, Hough skew; metric-named decline
      messages, FR-005) in backend/src/cadmorph/raster/quality.py + unit
      tests in backend/tests/unit/test_quality_gate.py (final floors: T029)

**Checkpoint**: fixtures gated (D0 ✅), v1.1 contract live, vector path
provably untouched — model work can start

---

## Phase 3: User Story 1 — Scanned Pair → Flagged Change List (P1) 🎯 MVP

**Goal**: Two scans accepted, compared on the raster path, change list with
every recovered value ~-flagged + confidence, unreadable never guessed
(FR-001..014, FR-017 list part, FR-022).

**Independent Test**: quickstart § 2 rows 1–3 — degraded fixture pair yields
the known changes flagged; null pair yields "no changes"; 75 DPI declined.

### Registration (D1a → D2)

- [ ] T013 [P] [US1] [D1a; needs T007] SuperPoint retrain via homographic
      adaptation on fixture renders + LightGlue tune on synthetic
      correspondences; training scripts + pinned weights in
      backend/src/cadmorph/raster/keypoint_train.py, weights under
      backend/models/002/ (R2 — resolves the MagicLeap weights license)
- [X] T014 [P] [US1] Page rendering (scan page → normalized grayscale
      image, downscale strategy) in backend/src/cadmorph/raster/render.py
- [ ] T015 [US1] [D2-GATE; needs T013,T014] Raster registration:
      SuperPoint+LightGlue+seeded RANSAC (reuse register/ransac.py
      estimator + acceptance gates) → SimilarityTransform in
      backend/src/cadmorph/raster/registration.py; gate test (residual
      ≤0.2% diag on ≥98% in-gate pairs INCLUDING coarse-rotation
      (90/180/270°) variants; unrelated sheets → failed) in
      backend/tests/groundtruth/test_raster_registration.py

### Change localization (D1b → D3)

- [X] T016 [P] [US1] [D1b] BIT architecture in-repo (CNN backbone + token
      transformer + mask head, CPU-budget sizing per R10) in
      backend/src/cadmorph/raster/changemask.py
- [X] T017 [US1] [D1b; needs T007,T016] BIT training from scratch on fixture
      masks incl. null-pair negatives; training script + pinned weights in
      backend/src/cadmorph/raster/changemask_train.py
- [ ] T018 [US1] [D3-GATE; needs T015,T017] Tiled deterministic inference
      (512px/64 overlap, fixed order) + region extraction; gate test:
      region recall ≥95% on supra_annotation-flagged entities (per
      truth.json, T004) / ≥85% overall, ≥95% of null
      pairs zero regions, AND beats registered-differencing baseline
      (baseline implemented in-test) in
      backend/tests/groundtruth/test_changemask.py

### Entity recovery (D1c → D4 → D5)

- [X] T019 [P] [US1] [D1c] Permissive OBB detector: D-FINE-family wrapper +
      in-repo OBB head (angle+refine); record license provenance of all
      weights/code in backend/models/002/LICENSES.md in
      backend/src/cadmorph/raster/detect.py (R4 — YOLOv11 excluded);
      models load from local paths only — no download-on-first-use
- [ ] T020 [US1] [D1c; needs T007,T019] Detector training from scratch on
      fixture OBBs in backend/src/cadmorph/raster/detect_train.py; if the
      D4 gate fails after tuning, switch to the MMRotate fallback per R4
      and re-gate (decision recorded in research.md addendum)
- [ ] T021 [P] [US1] [needs T007] docTR OCR wrapper + recognition fine-tune
      on fixture annotation text + deterministic dimension parser (reuse
      001 token rules) + unreadable floor plumbing in
      backend/src/cadmorph/raster/ocr.py; models load from local paths
      only — no download-on-first-use
- [ ] T022 [US1] [needs T019,T021] Recovery assembly: changed-region-only
      detect+OCR → RecoveredEntity (deterministic sha1 IDs) → DrawingEntity
      with field_provenance populated for every recovered field +
      unreadable_fields (FR-009/010) → DrawingGraph via
      backend/src/cadmorph/raster/recover.py and
      backend/src/cadmorph/extraction/raster_provider.py (plugs 001 seam)
- [ ] T023 [US1] [D4-GATE + D5; needs T020,T022] Recovery gate measured on
      GROUND-TRUTH regions from fixtures — decoupled from BIT so detector/
      OCR error is not confounded with mask error (matches plan.md graph:
      D4 independent of D3; the BIT-coupled integration check lives in
      T030): mAP@0.5 ≥0.85/kind, OCR ≥90% clean / ≥80% max-degradation,
      dimension parse ≥95%, ZERO values below unreadable floor; **emits
      the per-kind confusion matrix as
      backend/models/002/confusion_matrix.json (D5 artifact — consumed by
      T041)** in backend/tests/groundtruth/test_recovery.py

### Matching, deltas, calibration (raster-raster + D8 base)

- [ ] T024 [US1] [needs T023] Symmetric raster-raster matcher: spatial/
      content/kind scoring components (shared later by mixed cascade) +
      Hungarian assignment in backend/src/cadmorph/match/raster_scores.py
- [ ] T025 [US1] [needs T024] Raster delta rules in
      backend/src/cadmorph/deltas/compute.py: change-mask-corroborated
      add/remove, discrepancy-vs-noise modified rule, ChangeEvidence
      populated, assertion mapping (weakest calibrated signal)
- [ ] T026 [US1] [D8-base; needs T023,T025] Confidence calibration:
      temperature scaling per source (detector/OCR/BIT) on held-out
      fixtures; reliability diagrams + threshold distributions written to
      backend/models/002/calibration_report.md — completion criterion:
      **distributions presented and reviewed before floors locked** (R6)
- [ ] T027 [P] [US1] Summary templates: ~ marker + "read from scan · {level}
      confidence" label, fixed unreadable string, rendered ONLY from
      field_provenance in backend/src/cadmorph/summarize/templates/ and
      backend/src/cadmorph/summarize/render.py (FR-013/016 text channel)
- [ ] T028 [US1] [needs T011,T012,T015,T018,T022,T025] Pipeline raster stage
      graph (quality→register→changemask→recover→match→diff→summarize) +
      API: accept raster uploads, quality_too_low reason, path_disclosure
      in status (FR-003 before results), assertion filter param in
      backend/src/cadmorph/pipeline.py and backend/src/cadmorph/api/routes.py
- [ ] T029 [US1] [needs T028] FINAL quality-gate floors: run pipeline across
      degradation grid, plot SC-002/003 attainment vs. each metric, set
      floors at attainment collapse; distributions reviewed before locking
      (R1); assert SC-001 with the locked floors — ≥95% of the legible
      fixture slice (office-scan/worn profiles, ≥150 DPI) is accepted and
      produces a report; confirm T011's usable-vector floors on ALL 6
      decorative-vector variants (including the elaborate_titleblock
      adversarial case, data/fixtures/002/GATE.md §2c) AND on real-world
      vector exports with small legitimate embedded images (logos,
      photos) to calibrate the image-coverage floor as a PERCENTAGE
      threshold, not "any embedded image" — the synthetic corpus alone
      cannot supply that calibration (GATE.md §2c caveat) in
      backend/tests/groundtruth/test_quality_calibration.py
- [ ] T030 [US1] [needs T015,T026,T028,T029] US1 e2e ground-truth gate:
      SC-002 (≥85% overall / ≥95% on supra_annotation-flagged entities per
      truth.json), SC-003 (≤10% FP, ≥95% null pairs clean — REQUIRES both
      sides of each null pair registered via T015 before comparison; raw
      scan_a/scan_b differ in pixel dimensions from independent skew draws
      per data/fixtures/002-null/GATE.md §5, so an unregistered pixel-diff
      is not a valid SC-003 measurement — T015 is listed explicitly here,
      not only transitively through T028, so this gate cannot be run or
      considered done before registration exists), SC-004/005 (100%
      flagged, zero fabricated values), freehand-redline changes reported,
      recovery exercised through BIT regions (integration counterpart of
      T023's truth-region gate), seeded repeat-run consistency in
      backend/tests/groundtruth/test_raster_e2e.py
- [ ] T031 [P] [US1] InferredValue component (three channels: ~+label,
      glyph/dotted underline, tint) + PathBanner in
      frontend/src/components/InferredValue.tsx and
      frontend/src/components/PathBanner.tsx
- [ ] T032 [US1] [needs T031] ChangeList: flag rendering, unreadable
      display, tentative separation + filter (FR-012/022), confidence
      bands in frontend/src/components/ChangeList.tsx

**Checkpoint**: US1 = MVP — scanned pairs produce honest flagged change lists

---

## Phase 4: User Story 2 — Marked-Up Drawing + Printable Report (P2)

**Goal**: Raster-path markup with glyph channel + scan banner; printable
report with disclosure page, grayscale-safe flags (FR-016..021).

**Independent Test**: quickstart § 2 printable row + § 3; flag-marking
checklist print section passes.

- [ ] T033 [US2] [needs T030] Raster markup: highlights on scan underlay,
      glyph channel per highlight, scan-derived banner, shared delta IDs
      (FR-018/019) in backend/src/cadmorph/report/markup.py and
      backend/src/cadmorph/report/overlay_render.py
- [ ] T034 [US2] [needs T033] Printable report: disclosure first page,
      change list + markup, grayscale-legible flag styling, no-changes
      state; GET /comparisons/{id}/report.pdf in
      backend/src/cadmorph/report/document.py and
      backend/src/cadmorph/api/routes.py (FR-020/021)
- [ ] T035 [P] [US2] Frontend viewer: raster underlay, highlight glyphs,
      banner, tentative styling in frontend/src/components/SheetViewer.tsx
- [ ] T036 [US2] [SC-006b; needs T034] Automated flag-presence suite over
      ALL artifacts (list JSON, summary text, markup SVG, report PDF):
      100% inference values marker+glyph, 0% exact values flagged
      (bidirectional), unreadable never valued in
      backend/tests/unit/test_flag_presence.py
- [ ] T037 [US2] [SC-006a; needs T036] Execute
      contracts/flag-marking-checklist.md against the running app + a
      grayscale-printed report; append review record to the checklist file
- [ ] T038 [US2] [needs T034] US2 e2e gate: highlight↔entry ID 1:1,
      no-changes rendering, print artifacts complete in
      backend/tests/integration/test_raster_report.py

**Checkpoint**: raster path has full report parity with flags everywhere

---

## Phase 5: User Story 3 — Mixed Vector/Raster Pairs (P3)

**Goal**: One scanned + one vector revision compared; vector side exact,
raster side flagged, within single entries (FR-004/015, SC-010).

**Independent Test**: quickstart § 2 mixed row; D7 gate.

- [ ] T039 [US3] Guarded vector→image render for registration ONLY +
      boundary test asserting the rendered image object cannot reach
      recovery/delta code paths (Complexity Tracking #1) in
      backend/src/cadmorph/raster/render.py and
      backend/tests/unit/test_render_guard.py
- [ ] T040 [US3] [needs T015,T039] Cross-modal registration (scan ↔
      rendered vector; transform into vector sheet frame) + gate on mixed
      fixtures in backend/src/cadmorph/raster/registration.py and
      backend/tests/groundtruth/test_xmodal_registration.py
- [ ] T041 [US3] [D6a; needs T023] Kind-compatibility relation DERIVED from
      backend/models/002/confusion_matrix.json (file-reference dependency
      on the D5 artifact — fails loudly if absent) in
      backend/src/cadmorph/match/mixed.py
- [ ] T042 [US3] [needs T024,T041] Mixed cascade tiers X1–X3 + one-to-many
      consolidation rule (consolidated_from recorded) emitting
      tier="cross-modal" matches in backend/src/cadmorph/match/mixed.py
- [ ] T043 [US3] [needs T018,T042] Leftover asymmetry rule: unmatched-vector
      requires change-mask corroboration else tentative/suppressed;
      unmatched-recovered weighted by detector confidence + mask support in
      backend/src/cadmorph/match/mixed.py and
      backend/src/cadmorph/deltas/compute.py
- [ ] T044 [US3] [D6b-GATE; needs T042,T043] Calibrate X3 weights + floors
      on mixed fixtures; distributions reviewed before locking in
      backend/tests/groundtruth/test_mixed_calibration.py
- [ ] T045 [US3] [D7-GATE; needs T040,T044] Mixed matcher gate: precision
      ≥95% / recall ≥90% vs. known correspondences; BIDIRECTIONAL leftover
      P-R (missed-change AND fabricated-change fixture cases); SC-010
      byte-equality of vector-side values vs. the vector-vector run in
      backend/tests/groundtruth/test_mixed_match.py
- [ ] T046 [US3] [needs T045] Mixed delta semantics: per-side provenance in
      one entry (FR-015), mixed PathDisclosure + reliability note, raster
      targets govern (spec clarification) in
      backend/src/cadmorph/deltas/compute.py and pipeline wiring
- [ ] T047 [US3] [D8-complete; needs T045] Recalibrate assertion mapping
      including cross-modal similarity as a signal source; updated
      calibration_report.md reviewed before locking (R6)
- [ ] T048 [US3] [needs T046,T047] US3 e2e gate: mixed fixtures meet
      SC-002/003 (clarified contract) + frontend renders exact-unflagged /
      inferred-flagged within one entry in
      backend/tests/groundtruth/test_mixed_e2e.py

**Checkpoint**: all three pairings live

---

## Phase 6: Polish & Cross-Cutting

- [ ] T049 SC-008 budget test: A1@300DPI fixture comparison wall-clock <5
      min CPU-only, per-stage timings recorded in
      backend/tests/integration/test_raster_budget.py
- [ ] T050 [P] Seeded raster repeatability: identical inputs → identical
      reports across runs in backend/tests/determinism/test_raster_repeat.py
- [ ] T051 Full quickstart.md validation run; record measured gate numbers
      in specs/002-raster-pdf-fallback/quickstart.md results appendix
- [ ] T052 [P] Update README.md raster-path section + operator notes
      (deployment, CPU sizing, license inventory pointer)
- [ ] T053 [P] Offline-inference test (FR-024 / self-contained deployment):
      run a raster e2e comparison with all network access blocked (socket
      guard fixture); assert zero outbound attempts, including model-weight
      fetches, in backend/tests/integration/test_offline.py

---

## Dependency Gates mapping (normative; plan.md § Dependency Gates)

| D-node | Meaning | Task(s) | Blocks |
|--------|---------|---------|--------|
| D0 | fixtures exist + gated | T003–T007 | T013+ (all training/calibration) |
| D1a | keypoint models trained | T013 | T015 |
| D1b | BIT trained | T016–T017 | T018 |
| D1c | detector trained | T019–T020 | T023 |
| D2 | registration gate | T015 (ext. T040) | T018, T028, T030, T040 |
| D3 | change-mask gate | T018 | T028, T043 (T023 gates on truth regions) |
| D4 | recovery gate | T023 | T024, D5 |
| D5 | confusion matrix artifact | T023 output: backend/models/002/confusion_matrix.json | T041 |
| D6 | kind gate + weights calibrated | T041 (D6a), T044 (D6b) | T045 |
| D7 | mixed matcher gate | T045 | T046–T048 |
| D8 | assertion calibration | T026 (base), T047 (complete) | T030, T048 |

**The reviewed chain, in task form**: T006/T007 (fixtures) → T020 (detector
trained) → T023 (gate passes, confusion_matrix.json emitted) → T041 (kind
gate derived from that file) → T044 → T045 (mixed cascade validated).

## Dependencies & Execution Order

- Phase 2 blocks everything; T007 (fixture gate) explicitly blocks all
  training tasks (T013, T017, T020, T021 fine-tune).
- US1 → US2 (markup consumes US1 deltas); US1 → US3 (mixed reuses detector/
  OCR/BIT/scoring); US2 and US3 are mutually independent after US1.
- Threshold-locking tasks (T026, T029, T044, T047) each carry the
  "distributions presented and reviewed" completion criterion.

## Parallel Opportunities

- After T007: T013 ∥ T016+T017 ∥ T019+T020 ∥ T021 (four training tracks).
- Frontend T031 ∥ backend T024–T028 (contract v1.1 already fixed in Phase 2).
- After US1: US2 (T033–T038) ∥ US3 (T039–T048) with different owners.

## Implementation Strategy

MVP = Phase 1 + 2 + US1 (T001–T032): scanned pairs produce flagged change
lists — deployable value. US2 adds report parity; US3 adds mixed pairs.
Stop-and-validate at each checkpoint; no gate, no build-on (Constitution V).
