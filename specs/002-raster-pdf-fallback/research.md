# Phase 0 Research: Raster Fallback Path (feature 002)

All NEEDS CLARIFICATION items from Technical Context resolved. Format per
decision: Decision / Rationale / Alternatives considered.

## R1. Path decision & scan-quality gate (FR-002, FR-005)

- **Decision**: Evolve `extraction/validation.py` from reject-on-raster to a
  per-file **path decision**: `vector` if the compared page has usable vector
  drawings or text (the existing `page.get_drawings() / get_text("words")`
  check, unchanged), else `raster` — followed by a raster **quality gate**
  computed deterministically with OpenCV: effective-DPI estimate (page media
  box vs. embedded image resolution), sharpness (variance of Laplacian),
  dynamic range/contrast, and skew estimate (dominant line angle via Hough).
  Each metric gets a floor; failing any floor declines the comparison with
  the metric named in the user message ("resolution too low: ~110 DPI
  effective, minimum 150"). Floors are calibrated on FR-025 degraded
  fixtures: run the full pipeline across the degradation grid, plot SC-002/003
  attainment vs. each metric, and set the floor where attainment collapses.
  **Floor values are proposed with their fixture distributions and reviewed
  before locking** (project workflow requirement).
- **Rationale**: Deterministic, explainable metrics keep the gate itself out
  of inference (Constitution IV) and produce actionable rejection messages
  (FR-005). Calibrating floors against measured pipeline attainment ties
  "too poor" to evidence, not intuition.
- **Alternatives considered**: A learned quality classifier — rejected:
  unexplainable rejections, needs its own validation gate, and the
  deterministic metrics already correlate with pipeline failure on fixtures.
  Fixed literature thresholds — rejected: our floor must reflect *this*
  pipeline's tolerance, which is exactly what the fixtures measure.

## R2. Registration: SuperPoint + LightGlue + seeded RANSAC (FR-006/007)

- **Decision**: Keypoint registration for raster-raster and mixed pairs:
  SuperPoint keypoints/descriptors on downscaled grayscale pages (long edge
  ~2048 px), LightGlue matching, similarity transform via seeded RANSAC
  (reusing 001's `register/ransac.py` estimator and its
  inlier-ratio/residual acceptance gates), then transform rescaled to full
  sheet coordinates. For **mixed pairs**, the vector revision is rendered to
  a matching-resolution image in `raster/render.py` **solely** to extract
  keypoints for transform estimation (Complexity Tracking entry #1); the
  transform maps raster pixel space → vector sheet space, so all downstream
  reasoning happens in the vector sheet's exact coordinate frame.
  **Weights**: LightGlue and the SuperPoint *code* are Apache-2.0 (cvg/
  LightGlue, per proposal review), but the original MagicLeap SuperPoint
  *weights* are non-commercial — the plan therefore retrains SuperPoint via
  homographic-adaptation self-supervision on synthgen raster renders (clean
  + degraded), which simultaneously fixes the licensing question and the
  domain gap (natural-image keypoints transfer poorly to sparse line
  drawings). LightGlue is then fine-tuned/retrained on synthetic
  correspondences from the same fixtures, where ground-truth homographies
  are known by construction.
- **Rationale**: Keypoint+RANSAC is robust to the degradations scans
  actually exhibit (noise, skew, resolution deltas — FR-006) and emits the
  same `SimilarityTransform`/`RegistrationResult` models as 001, so the
  alignment-failure path (FR-007) is shared. Retrained weights make the
  licensing state uniform (everything Apache-2.0 code + own weights) and
  domain-matched. Cross-modal registration through a rendered image is the
  only reliable option (see Complexity Tracking).
- **Alternatives considered**: Classical features (ORB/SIFT) — rejected:
  drawings are self-similar (repeated symbols, parallel lines) where
  learned matchers demonstrably outperform ratio-test matching; SIFT also
  had patent history that made the team's licensing review favor the
  Apache-2.0 stack. Dense/FFT correlation (phase correlation) — rejected:
  handles translation well but is brittle under skew + local content
  changes (the changes are what we're trying to find). Using MagicLeap
  weights as-is — rejected on license grounds above.
- **Validation gate (Constitution V)**: on fixture pairs with known
  synthetic transforms (offset/rotation/scale/skew grid × degradation
  levels): transform recovered within tolerance (residual ≤ 0.2% of sheet
  diagonal) on ≥98% of in-quality-gate pairs; alignment-failure correctly
  reported on unrelated-sheet pairs.

## R3. Change localization: BIT, in-repo, trained from scratch (FR-008/011)

- **Decision**: Implement the BIT (Bitemporal Image Transformer)
  architecture in-repo (CNN backbone + token-based transformer
  encoder/decoder over bitemporal features + change mask head) and train it
  **from scratch exclusively on FR-025 fixtures** — registered clean/
  degraded raster pair renders with per-pixel change masks derived from
  synthgen's known injected changes. No aerial/satellite pretrained weights
  (per direction; the domain gap from overhead imagery to line drawings is
  large, and from-scratch training on dense synthetic supervision is
  cheaper than fighting negative transfer). Inference runs tiled (512×512,
  64 px overlap, deterministic tile order, max-blend on overlaps) over the
  registered pair; mask → connected change regions with per-region mean
  change probability as the region's confidence input (R6). Two scans of
  the same sheet across the degradation grid form the **null-pair training
  negatives**, directly optimizing FR-011/SC-003 (noise must not read as
  change).
- **Rationale**: BIT gives region-level change evidence that is robust to
  the residual misregistration and stroke-width jitter that defeat pixel
  differencing; in-repo implementation keeps licensing clean (architecture
  from the paper, ~small model) and the codebase free of unvetted research
  repos. Synthgen supervision provides unlimited exact masks — the one
  setting where from-scratch training is well-posed.
- **Alternatives considered**: Registered image differencing +
  morphological cleanup — kept as the *baseline gate reference* (BIT must
  beat it on fixtures to earn its place; if it cannot, the constitution's
  validation-gate rule says ship the simpler baseline), but expected to
  fail SC-003's null-pair requirement under degradation. Siamese U-Net —
  viable, but BIT's token bottleneck handles long-range context (a moved
  entity changes two distant regions) better at similar size; BIT was the
  proposal-review selection.
- **Validation gate**: pixel/region P-R on held-out fixture pairs:
  region-level recall ≥95% for supra-annotation-size changes, ≥85% overall
  (upstream budget for SC-002); zero asserted regions on ≥95% of null
  pairs (SC-003); beats the differencing baseline on all three.

## R4. Entity recovery: detector licensing resolution + OCR (FR-009/010)

### YOLOv11-OBB licensing analysis (requested decision)

- **Finding**: Ultralytics YOLOv11 (including the OBB variants) is
  AGPL-3.0-licensed code with a paid commercial-license alternative.
  CADMorph's deployment model is **conveyance**: the backend is delivered
  into AEC customers' own infrastructure (spec FR-024 self-contained
  deployments). Importing `ultralytics` as a library makes the backend a
  combined/derivative work; conveying it under AGPL-3.0 obligates offering
  the *entire backend's* source under AGPL-3.0 to every recipient — not a
  tenable default for commercial single-tenant deployments. The
  alternative, an Ultralytics commercial license, removes the copyleft but
  adds recurring per-product cost and procurement dependency — **for zero
  technical benefit here**, because the model would be retrained from
  scratch on synthgen fixtures anyway (same domain-gap reasoning as R3), so
  Ultralytics' pretrained weights and training conveniences are not the
  value they usually are.
- **Decision — do not budget for the Ultralytics license; adopt a
  permissively-licensed detector**: primary choice is a **DETR-family
  Apache-2.0 detector (D-FINE, with RT-DETR as the in-family fallback)
  extended with a small in-repo OBB regression head** (angle + box refine),
  trained from scratch on FR-025 fixtures with synthgen's exact oriented
  boxes as supervision. **Gated fallback**: MMRotate's Rotated-FCOS
  (Apache-2.0) if the OBB-head variant misses its fixture gate — accepted
  reluctantly because MMRotate's mmcv/mmdet version pinning is a
  maintenance liability. The commitment point is the R4 validation gate,
  not this document: whichever candidate passes the gate first is the
  design (both are license-clean; YOLOv11 is eliminated *now*, before any
  design work builds on it).
- **Rationale for OBB at all**: registration deskews the sheet globally,
  but rotated text/dimensions along non-horizontal walls remain locally
  oriented; axis-aligned boxes over-merge dense parallel annotations.
  Where the OBB need is text-only, docTR's rotated text detection covers
  it — which is why the axis-aligned+OBB-head DETR route is expected to
  suffice without MMRotate.

### OCR & recovered entities

- **Decision**: docTR (Apache-2.0, PyTorch — matches the stack) for text
  detection+recognition inside recovered regions, its recognition head
  fine-tuned on synthgen-rendered annotation text (dimensions, labels)
  across the degradation grid; a deterministic dimension parser (regex over
  recognized text, reusing 001's dimension-token rules) turns OCR strings
  into candidate dimension readings. Every recovered attribute — kind (from
  the detector), text (from OCR), dimension value (parsed) — is emitted as
  a `LabeledValue(provenance="inference", confidence=…)`; recognition
  below a calibrated confidence floor emits the explicit **unreadable**
  state instead of a value (FR-010 — floor calibrated per R6, biased so
  that "wrong value shown" is rarer than "unreadable shown").
  **Recovered-entity IDs are deterministic**: `sha1(revision_id | kind |
  quantized region polygon)` — stable across reruns (Constitution III/IV).
- **Alternatives considered**: Tesseract — rejected: weak on rotated,
  sparse, dimension-style text without heavy preprocessing. PaddleOCR —
  strong, but drags the Paddle framework into a torch codebase (two DL
  runtimes to maintain and seed). Training a custom recognizer from
  scratch — unnecessary; docTR fine-tuning on synthetic text is the
  cheaper path to the same domain fit.
- **Validation gate**: on fixture regions: detector mAP@0.5 ≥0.85 per kind;
  OCR exact-string ≥90% clean / ≥80% at max in-gate degradation; dimension
  parse accuracy ≥95% on recognized strings; **zero** values emitted below
  the unreadable floor.

## R5. Mixed-pair matching mechanism (first-class design; FR-004/015)

**The problem is genuinely new**: 001's cascade assumes both sides carry
exact geometry (signature hashing, `shape_equivalent`, exact text equality,
Siamese embeddings over exact attributed graphs). The raster side has none
of that — it offers inferred kind, OCR'd text, an oriented region box, and
confidences. Neither existing case (vector-vector: exact×exact;
raster-raster: recovered×recovered, both symmetric) covers **exact ×
recovered**, which is asymmetric in information content and in error model.

- **Decision — dedicated asymmetric cascade in `match/mixed.py`, operating
  in the vector sheet's coordinate frame** (registration R2 maps raster
  regions into it). The vector side is the **identity anchor**: matched
  deltas anchor on the vector entity's stable ID and exact state; the
  raster side contributes the recovered state with per-field provenance.
  Tiers, cheapest first, all thresholds fixture-calibrated (R6):

  1. **Tier X1 — spatial+kind gate**: candidate pairs are (vector entity,
     recovered entity) with region IoU ≥ floor OR center distance ≤ ε·diag,
     and *compatible* kinds — compatibility is a confusion-tolerant
     relation (e.g., recovered `text` may match vector `dimension`)
     derived from the detector's measured confusion matrix on fixtures,
     not assumed.
  2. **Tier X2 — content corroboration**: for text-bearing candidates,
     normalized edit similarity between exact `text_payload` and OCR text
     (OCR-aware: confusable glyph classes 0/O, 1/I/l, 5/S collapse before
     scoring); for geometry-bearing candidates, coverage of the vector
     entity's rendered-extent bbox by the recovered region. Produces a
     per-pair score in [0,1].
  3. **Tier X3 — assignment**: Hungarian assignment (deterministic, as in
     001 tier 3) over the combined score `w_s·spatial + w_c·content +
     w_k·kind-confidence`; weights and the acceptance floor calibrated on
     mixed fixtures (vector original × degraded raster render of the
     mutated sheet — synthgen gives exact correspondence ground truth).
     Accepted pairs → `EntityMatch` with new tier literal `"cross-modal"`
     and `similarity` as a `LabeledValue` (inference + confidence).
  4. **Fragmentation rule (one-to-many)**: recovery legitimately fragments
     one vector entity into several detections (a dimension = line + arrows
     + text). Before X3, recovered entities whose regions jointly and
     exclusively overlap a single vector entity's extent (each ≥80% inside
     it) are **consolidated** into one composite recovered entity (union
     region; text fields merged by reading order; confidence = min of
     parts). Consolidation is recorded on the composite for traceability.

  **Leftover semantics (the asymmetry rule)**: an unmatched **vector**
  entity is evidence of a real removal/addition *only if* the BIT change
  mask (R3) marks its region as changed — otherwise it is presumed a
  **recovery miss** and emitted as *tentative* at most (or suppressed below
  a floor), because the raster side failing to see something is weak
  evidence. An unmatched **recovered** entity is evidence of
  addition/removal weighted by its own detector confidence AND change-mask
  support. This two-signal rule is validated **bidirectionally** on
  fixtures: (a) injected changes must surface (missed-change direction),
  (b) unchanged entities must not surface as changes when recovery drops
  or hallucinates a detection (fabricated-change direction) — both
  directions get explicit fixture cases and both P-R numbers are reported
  at the gate.

  **Delta semantics for matched pairs**: `modified` is asserted only when
  the discrepancy exceeds what recovery noise explains: text/dimension
  discrepancy requires OCR confidence ≥ floor AND change-mask support at
  the region; geometry/position discrepancy requires displacement > the
  registration residual bound. Below those: the pair is either `unchanged`
  or a *tentative* modification (FR-012) — never a confident assertion
  built on a low-confidence reading. Within one modified delta, the before
  (vector) state renders exact and the after (raster) state renders
  flagged — or vice versa depending on which revision is which (FR-015).

- **Rationale**: Anchoring identity on the exact side maximizes
  traceability (Constitution III) and satisfies SC-010 (vector-side values
  byte-equal to vector-vector runs, because they come from the identical
  extraction). Requiring change-mask corroboration before asserting
  from-absence changes is what keeps mixed-pair false positives inside the
  SC-003 budget despite the recovery side's noise — the scanned side bounds
  reliability, exactly as the spec's clarified contract states.
- **Alternatives considered**: (a) Rasterize the vector side and run the
  symmetric raster-raster path — rejected: destroys exact values
  (violates FR-015/023, SC-010, Constitution I) purely for implementation
  convenience. (b) "Vectorize" the raster side into path geometry and run
  the vector cascade — rejected: fabricates exact-looking geometry from
  inference (the worst provenance failure mode: inference dressed as
  exact), and stroke tracing on degraded scans is far less reliable than
  region-level recovery. (c) Treat mixed as raster-raster with the vector
  values swapped in afterward — rejected: matching quality would be bounded
  by a needless second recovery pass on the vector side, and "swap in
  afterward" is exactly the afterthought design this plan was told to
  avoid.
- **Validation gate**: on mixed fixtures: match precision ≥95% / recall
  ≥90% against known correspondences; SC-010 exactness check (vector-side
  values byte-equal to the vector-vector run of the same underlying pair);
  bidirectional leftover P-R as above; SC-002/003 attainment on mixed
  pairs specifically (the spec's clarified contract holds mixed to the
  raster targets).

## R6. Confidence calibration & assertion levels (FR-012/014)

- **Decision**: All model confidences (detector, OCR, BIT region, match
  similarity) are **calibrated on held-out FR-025 fixtures** (temperature
  scaling per source, reliability diagrams reviewed) before any threshold
  is set on them. A delta's **assertion level** (`confident` vs
  `tentative`) is the floor of its weakest supporting signal, mapped
  through calibrated thresholds; user-facing confidence per value uses
  three named levels (high/medium/low) derived from calibrated bands —
  presentation-level, per the spec's assumption. The unreadable floor
  (R4), quality-gate floors (R1), matcher weights/floors (R5), and the
  tentative/confident boundary are ALL locked only after their fixture
  distributions are presented and reviewed (project workflow requirement:
  calibrated thresholds shown with distributions before locking).
- **Rationale**: FR-012's tentative bucket only means something if
  "confidence 0.7" is comparable across sources — calibration makes the
  weakest-signal rule principled. Named levels avoid implying spurious
  precision to reviewers (a raw 0.83 reads as more exact than we can
  defend).
- **Alternatives considered**: Raw softmax scores — rejected: known to be
  miscalibrated, and cross-source thresholds become meaningless. A single
  global threshold — rejected: sources have different error profiles;
  per-source calibration to a common scale is the minimum.

## R7. Data model & contract evolution (FR-013 traceability into the model)

- **Decision**: **Additive-only** extension, v1.1 of the frozen
  entity-delta contract (details in data-model.md and
  contracts/entity-delta-v1.1.md), following the existing `LabeledValue`
  pattern exactly as directed:
  - `Provenance` literal unchanged (`"vector-exact" | "inference"`) — the
    raster path *is* inference; no third value needed, path identity lives
    on the revision.
  - `DrawingRevision` + `path: "vector" | "raster"` and raster quality
    metadata (drives FR-003/019 disclosure).
  - `EntityState` + `field_provenance: dict[field_name, LabeledValue]` —
    per-field provenance/confidence for `kind`, `text_payload`,
    `dimension_value`, `bbox`; plus `unreadable_fields: list[field_name]`
    (FR-010). Existing plain fields keep holding the display value so 001
    consumers are untouched; **renderers MUST consult the map** — the
    flag-marking checklist and automated flag-presence tests enforce it.
  - `EntityDelta` + `assertion: "confident" | "tentative"` (default
    `confident` → 001 outputs unchanged).
  - `EntityMatch.tier` + `"cross-modal"` literal (R5).
  - Vector-path outputs serialize byte-identically to today (new fields
    default-empty and are omitted-when-default in canonical_json) —
    enforced by the SC-009 determinism regression test.
- **Rationale**: Additive evolution keeps the 001 contract frozen in
  spirit (old documents remain valid; old byte-streams unchanged) while
  giving every raster-recovered field the provenance+confidence structure
  FR-013/016 requires, traceably: the renderer's three channels are a pure
  function of `field_provenance`.
- **Alternatives considered**: Replacing plain fields with `LabeledValue`
  everywhere — rejected: breaking change to the frozen contract and to
  every 001 consumer for zero user-visible gain. A parallel
  "RasterEntityDelta" type — rejected: two delta types would fork the
  entire downstream (summarize/report/frontend) and invite drift.

## R8. Three-channel flag rendering (FR-016) + SC-006 gates

- **Decision**: One rendering rule, implemented once per surface, driven
  only by `field_provenance`: **text channel** — value prefixed `~` with
  label "read from scan · {level} confidence" (Jinja summary templates,
  report document, frontend `InferredValue` component, markup callout
  text); **glyph channel** — a dotted-underline + ⨂-style badge glyph on
  the entry and its markup highlight (SVG overlay + printable render);
  **color channel** — reinforcement tint only, never load-bearing.
  Unreadable fields render the fixed string "value could not be read from
  scan" (never a value). The **flag-marking checklist**
  (contracts/flag-marking-checklist.md) enumerates every surface ×
  channel including the grayscale-print item (SC-006a);
  **automated flag-presence tests** walk generated benchmark outputs
  (change list JSON, summary text, markup SVG, printable report) and
  assert marker+glyph presence on 100% of inference-provenance values
  (SC-006b), and their absence on 100% of vector-exact values (the
  bidirectional check — over-flagging exact values would erode the
  distinction's meaning).
- **Rationale**: A single provenance-driven rule makes FR-016 testable and
  makes "flag can't drift out of sync with data" structural. The inverse
  assertion (exact values never flagged) protects the vector path's
  credibility, per the project's bidirectional-validation practice.
- **Alternatives considered**: Per-surface ad-hoc styling — rejected:
  untestable, guaranteed drift. Color-plus-tooltip only — rejected by
  FR-016 (fails grayscale print and color-vision cases).

## R9. Synthgen raster/degradation extension (FR-025) — early & blocking

- **Decision**: New `tools/synthgen/synthgen/raster.py`: render each
  synthetic revision PDF to grayscale images at DPI ∈ {150, 200, 300, 400}
  via PyMuPDF, then apply a **seeded degradation pipeline** with named
  profiles (`clean`, `office-scan`, `worn`, `harsh`): Gaussian +
  salt-pepper noise, Gaussian blur, skew (±3°) and small rotation, contrast
  /brightness drift, JPEG round-trip artifacts, vignette/edge shadow,
  speckle blotches, scanline banding. Parameters drawn from a seeded RNG
  recorded in the pair's manifest (reproducible fixtures, Constitution IV
  for tests). Ground truth carries over unchanged from synthgen's existing
  injected-change records, plus per-pixel change masks rasterized from the
  known entity mutations (R3 supervision) and oriented boxes per entity
  (R4 supervision). Emitted fixture kinds: raster-raster pairs, mixed
  pairs (vector PDF × raster render), and **null pairs** (same sheet, two
  independent degradation draws — the SC-003 measurement instrument).
  **Blocking**: mirrors feature 001's ordering — every model task (R2
  retraining, R3, R4, R5 calibration, R6) declares the fixture task as its
  prerequisite. The exact blocking edges (including fixtures → detector →
  measured confusion matrix → mixed kind-gate calibration) are specified
  normatively in plan.md § Dependency Gates, which /speckit-tasks MUST
  encode as task dependencies.
- **Rationale**: Every gate in R1–R6 is defined against these fixtures;
  without them nothing can be trained, calibrated, or trusted
  (Constitution V and the feature's own FR-025).
- **Alternatives considered**: Collecting real scans — kept as a
  supplementary honesty check (spec Assumptions: real pairs inform, don't
  gate) but they lack answer keys and can't supervise training. Physical
  print-scan loops — valuable later for realism validation, unusable as a
  blocking dependency (slow, unversionable).

## R10. Performance & deployment envelope (SC-008)

- **Decision**: CPU-only must meet SC-008 (<5 min/sheet). Budget at A1@300
  DPI (~9900×7000 px): quality gate + registration on downscaled images
  (≤10 s), BIT tiled inference ≈ 280 tiles ×2 revisions (target ≤150 s CPU
  with a compact backbone; tile batch parallelism across workers), detector
  + OCR only on changed regions (bounded by change count, target ≤60 s
  typical), matching/deltas/report ≤20 s. Model sizing is chosen to the
  budget (BIT with ResNet18-class backbone; D-FINE small variant); a
  budget test on fixtures runs in CI with the SC-008 wall-clock gate.
  GPU, when present, is an accelerator — outputs must be identical
  (deterministic kernels, fixed seeds) or the GPU path is disabled.
- **Rationale**: Self-hosted AEC deployments cannot assume GPUs; sizing
  models to the CPU budget up front avoids a late rescue. Changed-region-
  only recovery keeps the expensive stages proportional to actual change.
- **Alternatives considered**: Requiring GPU — rejected (deployment
  reality). Full-page detection instead of changed-region-only — rejected:
  3–5× the inference cost and invites false recoveries in unchanged areas.
