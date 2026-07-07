# Feature Specification: Scanned & Raster PDF Change Detection (Raster Fallback Path)

**Feature Branch**: `002-raster-pdf-fallback`

**Created**: 2026-07-06

**Status**: Draft

**Input**: User description: "Extend CADMorph to accept rasterized or scanned PDF drawings as input (currently rejected outright at validation) and produce the same category of change report as the vector path — added, removed, and modified entities with as much grounded detail as can be reliably recovered from pixels, a marked-up drawing, and a printable report. Users are the same architects/civil engineers, now also working with scanned or flattened drawings when no vector export is available. Values recovered on this path (text, dimensions, entity type) are inference-derived and MUST be visibly and distinctly flagged as such in the output, never presented with the same certainty as the vector path's exact values. Do not specify libraries, model architectures, or algorithms in the spec — capability and user-visible behavior only."

## Clarifications

### Session 2026-07-06

- Q: How is SC-006 (reviewers can tell exact vs. scan-read values apart) validated? → A: Documented design checklist plus automated flag-presence tests, enforced as a build/release gate — no formal user study in v1. Concrete marking rule: inline text marker + non-color glyph, with color as reinforcement only (see FR-016, SC-006).
- Q: Do mixed vector/raster pairs need the matching-tier design resolved in the spec? → A: Pin the user-visible contract now — mixed-pair reliability is bounded by the scanned side, raster-pair targets (SC-002, SC-003) govern mixed pairs, and the path disclosure says so; the matching mechanism itself is a plan-phase design decision (see FR-015).
- Q: Is extending synthetic ground-truth generation to produce rasterized pairs with realistic scan degradation part of this feature or a prerequisite? → A: In scope of this feature — the fixtures are an explicit work item here, must exist before raster detection implementation per the constitution's workflow rules, and all raster success criteria are measured against them (see FR-025).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Compare Two Scanned Revisions and Get a Flagged Change List (Priority: P1)

A civil engineer has two revisions of a drawing sheet that exist only as
scans — the originals were issued on paper, or the PDF was flattened during
export. Today the system rejects both files at upload. With this feature, the
engineer uploads both scans, the system tells them the comparison will run on
the raster (scan) path rather than the exact vector path, and they receive a
change list in the same form as a vector comparison: every detected change
names the affected entity, states the change type (added / removed /
modified), and shows the recovered before/after detail. Every value recovered
from pixels — an entity's type, its text, a dimension's reading — is visibly
marked as inference-derived with an indication of how confident the system
is, so the engineer always knows which statements are exact and which are the
system's best reading of the scan.

**Why this priority**: This is the entire point of the feature — inputs that
are rejected today become usable. A trustworthy, honestly-flagged change list
for scanned pairs is a viable product on its own, even before markup and
printing.

**Independent Test**: Can be fully tested by scanning (or rasterizing) a
revision pair with known differences, uploading the pair, and verifying that
(a) the pair is accepted rather than rejected, (b) the user is told the
raster path is in use, (c) the change list reports the known differences with
correct change types, and (d) every recovered value in the list carries a
visible inference marker — none is presented as an exact reading.

**Acceptance Scenarios**:

1. **Given** two scanned revisions of the same sheet, **When** the user
   uploads them, **Then** the system accepts both files and clearly informs
   the user, before results are shown, that the comparison ran on the raster
   path because no usable vector content was found.
2. **Given** two scanned revisions where one dimension's annotated value
   changed, **When** the user runs a comparison, **Then** the change list
   contains an entry for that dimension marked "modified", showing the
   recovered prior and new readings, each visibly flagged as
   inference-derived with a confidence indication.
3. **Given** two scanned revisions where an entity exists in only one
   revision, **When** the user runs a comparison, **Then** the change list
   contains an "added" or "removed" entry (as appropriate) identifying the
   entity by its recovered type and its location on the sheet, with the
   recovered type flagged as inference-derived.
4. **Given** a changed entity whose text or value cannot be reliably read
   from the pixels, **When** the user views its change entry, **Then** the
   entry states that the value could not be read — it never shows a guessed
   value, with or without a flag.
5. **Given** two scans of the same unchanged drawing (e.g., two separate
   scan sessions of the same sheet), **When** the user runs a comparison,
   **Then** the system reports no changes — scanner noise, speckle, and
   slight tonal differences are not reported as drawing changes.
6. **Given** any completed raster-path comparison, **When** the user reads
   any change entry, **Then** they can tell at a glance — without consulting
   documentation — that the entry's values are inferred rather than exact,
   and this distinction does not rely on color alone.

---

### User Story 2 - Review Raster-Path Changes on a Marked-Up Drawing and Printable Report (Priority: P2)

An architect who has run a scanned-pair comparison wants the same review
experience the vector path offers: a marked-up drawing showing where each
change sits on the sheet, color-coded by change type, plus a printable report
they can take to a site meeting. On the raster path, both outputs carry the
same inference flagging as the change list: the markup and the printed pages
make clear that the comparison was scan-based and that recovered values are
readings, not exact data — and the distinction survives black-and-white
printing.

**Why this priority**: Spatial context and a portable report are how these
reviewers already work with the vector path; the raster path is not "the same
category of change report" without them. Builds directly on P1's change data.

**Independent Test**: Can be tested by running a raster comparison on a pair
with known differences and verifying the marked-up drawing highlights each
known change at the correct location with the correct change-type coding, the
printable report reproduces the change list and markup, and every recovered
value in both outputs keeps its inference marker — including when printed in
grayscale.

**Acceptance Scenarios**:

1. **Given** a completed raster-path comparison with at least one change of
   each type, **When** the user opens the marked-up drawing, **Then** every
   change in the list appears as a highlight at the affected location,
   added/removed/modified changes are visually distinguishable, and the
   drawing carries a prominent notice that results are scan-derived.
2. **Given** a marked-up drawing from the raster path, **When** the user
   selects a highlight or a change-list entry, **Then** they can identify
   the corresponding entry or highlight via a shared identifier, exactly as
   on the vector path.
3. **Given** any raster-path comparison, **When** the user downloads the
   printable report, **Then** it contains the change list and the marked-up
   drawing, states on its first page that results came from the raster
   (scan) path, and preserves every per-value inference flag in a form that
   remains legible when printed in black and white.
4. **Given** the web review screen on a raster-path result, **When** the
   user filters by change type (added / removed / modified), **Then**
   filtering works exactly as it does for vector-path results.

---

### User Story 3 - Compare a Scanned Revision Against a Vector Revision (Priority: P3)

An engineer has the current revision as a proper CAD-exported vector PDF but
the previous revision exists only as a scan from the project archive. They
upload the mixed pair and receive a change report in which detail taken from
the vector file is presented as exact (as on the vector path), while detail
recovered from the scan is flagged as inference-derived — each side of every
before/after pair carries its own provenance.

**Why this priority**: "The old revision only exists on paper" is a common
real situation, but the capability builds on both existing paths and the P1
raster machinery; scanned-pair support delivers value without it.

**Independent Test**: Can be tested by taking a vector revision pair with
known differences, rasterizing only one side, running the comparison, and
verifying the known changes are reported with the vector side's values shown
as exact and the raster side's values flagged as inferred.

**Acceptance Scenarios**:

1. **Given** one vector revision and one scanned revision of the same sheet,
   **When** the user uploads the pair, **Then** the system accepts it and
   informs the user which input is being read exactly and which is being
   read from pixels.
2. **Given** a mixed pair where a dimension changed, **When** the user views
   the change entry, **Then** the value taken from the vector file is
   presented as exact and the value recovered from the scan is flagged as
   inference-derived — within the same entry.
3. **Given** a mixed pair, **When** the comparison runs, **Then** the
   vector input is never degraded to pixels for value extraction: values
   reported from the vector side match what a vector-vector comparison
   would report for that file.

---

### Edge Cases

- **Skewed, rotated, or upside-down scan**: the system corrects ordinary
  scan misalignment (skew, rotation, offset, scale) before comparing; page
  placement artifacts of scanning are not reported as drawing changes. If
  reliable alignment cannot be established, the system declines to produce a
  report and says the inputs could not be aligned — same behavior as the
  vector path's alignment failure.
- **Scan quality too poor to read**: if an input is too low-resolution,
  blurry, or degraded for reliable recovery, the system tells the user which
  file is unusable and why (e.g., resolution too low), and does not emit a
  report built on unreliable recovery.
- **Scanner noise and artifacts**: speckle, dust, hole punches, binder
  shadows, and photocopier edge darkening are not reported as added/removed
  entities.
- **Handwritten redlines on a scan**: hand markings present in one revision
  and not the other are genuine content differences and are reported as
  changes, with their recovered type flagged as inferred like any other
  raster-derived detail.
- **PDF with partial or decorative vector content**: the system decides per
  file whether usable vector drawing content exists; a file whose vector
  content is unusable for comparison is processed on the raster path, and
  the user is told which path each file took.
- **Two revisions scanned at different resolutions or scales**: alignment
  absorbs the difference; changes are still reported at correct sheet
  locations.
- **Unrelated drawings submitted**: alignment failure is detected and the
  system reports that the inputs do not appear to be revisions of the same
  sheet, as on the vector path.
- **Detection the system is unsure about**: a possible change that falls
  below reliable confidence is presented as a distinctly-marked tentative
  ("possible") change rather than silently dropped or asserted as certain.
- **Multi-page scanned PDF**: the system compares one corresponding page per
  run and tells the user which page was compared, matching vector-path
  behavior.
- **Vector-capable file submitted alongside this feature**: nothing
  regresses — a file with usable vector content is still read exactly and is
  never routed to the raster path.

## Requirements *(mandatory)*

### Functional Requirements

#### Input acceptance & path selection

- **FR-001**: System MUST accept rasterized or scanned PDF drawings as
  comparison inputs instead of rejecting them at validation, for both inputs
  or either one.
- **FR-002**: System MUST determine, per input file, whether usable vector
  drawing content exists, and MUST read each file on the exact (vector) path
  when it does and on the raster path only when it does not. A file with
  usable vector content MUST never be processed via the raster path.
- **FR-003**: System MUST disclose to the user, before or alongside results,
  which path (exact or raster) was used for each input file. Raster-path use
  MUST never be silent.
- **FR-004**: System MUST support all three pairings: both inputs raster,
  both inputs vector (existing behavior, unchanged), and one of each.
- **FR-005**: System MUST assess whether each raster input is of sufficient
  quality for reliable recovery; when it is not, the system MUST decline to
  compare and tell the user which file is unusable and why, rather than
  producing a report from unreliable recovery.

#### Alignment

- **FR-006**: System MUST align raster inputs before comparison, absorbing
  ordinary scanning artifacts — offset, rotation, skew, and scale or
  resolution differences — so they are not reported as drawing changes.
- **FR-007**: On alignment failure, system MUST decline to produce a change
  report and inform the user that the inputs do not appear to be revisions
  of the same sheet, matching vector-path behavior.

#### Change detection & recovery

- **FR-008**: System MUST detect entities that were added, removed, or
  modified between the two revisions on the raster path, and classify each
  detected change as exactly one of those three types — the same categories
  as the vector path.
- **FR-009**: For each detected change, system MUST recover as much detail
  as can be reliably read from the pixels — entity type, text content,
  dimension readings, and sheet location — and record the change as a
  specific entity with its before and after state, traceable from every
  user-facing report item.
- **FR-010**: Where a value or text cannot be reliably read, the change
  entry MUST state that the value is unreadable; the system MUST NOT emit a
  guessed value in its place.
- **FR-011**: Scanner noise and reproduction artifacts (speckle, dust,
  shadows, tonal differences) MUST NOT be reported as drawing changes; two
  scans of the same unchanged sheet MUST yield a "no changes" result.
- **FR-012**: A detection whose confidence is too low to assert MUST be
  presented as a distinctly-marked tentative ("possible") change, separated
  from confident findings — neither silently discarded nor presented as
  certain.

#### Provenance & flagging

- **FR-013**: Every value recovered on the raster path (entity type, text,
  dimension reading, and any other recovered attribute) MUST be visibly and
  distinctly flagged as inference-derived everywhere it appears — change
  list, marked-up drawing, printable report, and web review screen — and
  MUST never be presented with the same certainty as a vector-path exact
  value.
- **FR-014**: Each inference-derived value MUST carry a user-visible
  indication of the system's confidence in that reading.
- **FR-015**: In mixed vector/raster comparisons, provenance MUST be carried
  per side: within a single change entry, the vector-side value is presented
  as exact and the raster-side value is flagged as inferred. Mixed-pair
  comparison reliability is bounded by the scanned side: the raster-pair
  quality targets (SC-002, SC-003) govern mixed pairs, and the path
  disclosure (FR-003) MUST tell the user that overall detection reliability
  is that of a scan comparison even though one input is vector.
- **FR-016**: Every inference-derived value MUST be marked through three
  concurrent channels wherever it appears: (1) an inline text marker — the
  value prefixed with "~" and accompanied by a short text label stating it
  was read from the scan and its confidence level; (2) a non-color
  glyph/badge on the change entry and on its markup highlight; (3) color
  styling as reinforcement only. The distinction MUST remain legible when
  any single channel is unavailable — grayscale/black-and-white printing of
  the printable report, color-vision deficiency, or plain-text rendering of
  a value.

#### Outputs

- **FR-017**: System MUST produce, for raster-path comparisons, the same
  category of outputs as the vector path: a human-readable change list, a
  marked-up drawing with changes highlighted at their sheet locations and
  visually distinguished by change type, and a downloadable printable
  report — all carrying the flagging required by FR-013–FR-016.
- **FR-018**: Each highlight in the marked-up drawing MUST share an
  identifier with its corresponding change-list entry, as on the vector
  path.
- **FR-019**: The marked-up drawing and the printable report MUST each carry
  a prominent overall notice that results were produced from scanned/raster
  input (or, for mixed pairs, which side was scanned).
- **FR-020**: The printable report MUST be a self-contained document
  suitable for printing, containing the change list, the marked-up drawing,
  the identification of the two input revisions and which was treated as
  earlier, and the path disclosure of FR-003.
- **FR-021**: When no changes are detected, system MUST state this
  explicitly in the change list, the marked-up drawing, and the printable
  report, matching vector-path behavior.
- **FR-022**: In the web review screen, change-type filtering (added /
  removed / modified) MUST work for raster-path results exactly as for
  vector-path results, and users MUST additionally be able to distinguish
  and filter tentative ("possible") changes from confident ones.

#### Non-regression & processing constraints

- **FR-023**: Existing vector-path behavior MUST be unchanged by this
  feature: a vector-vector comparison produces the same results it produces
  today, and vector inputs are never rasterized for extraction.
- **FR-024**: All processing of drawing content MUST remain within the
  system operator's own infrastructure; drawing content MUST NOT be
  transmitted to third-party external services.

#### Validation fixtures

- **FR-025**: This feature MUST include extending the project's synthetic
  ground-truth generation to produce rasterized versions of its
  ground-truth drawing pairs with realistic scan degradation (noise and
  speckle, skew, rotation, resolution variation). These fixtures MUST exist
  before raster-path change detection is implemented (per the
  constitution's fixtures-precede-implementation rule), and the raster-path
  success criteria (SC-002 through SC-005) are measured against them.

### Key Entities

- **Raster Drawing Revision**: One version of a drawing sheet supplied as a
  scanned or flattened PDF; carries the input role (earlier/later), a
  quality assessment outcome, and the path used to read it (raster).
- **Recovered Entity**: A drawing element reconstructed from pixels — with
  an inferred entity type, a sheet location, and recovered attributes (text,
  dimension reading), each attribute carrying provenance (inference-derived)
  and a confidence indication, or an explicit "unreadable" state.
- **Entity Change (extended)**: The existing unit of comparison output,
  extended so that each before/after value carries per-side provenance
  (exact vs. inference-derived) and, for inferred values, a confidence
  indication; additionally carries an assertion level (confident vs.
  tentative).
- **Path Disclosure**: The user-facing record of which path (exact vector or
  raster) was used for each input file and why, shown with results and
  embedded in outputs.
- **Printable Report**: A self-contained, print-ready document bundling the
  change list, marked-up drawing, revision identification, path disclosure,
  and all provenance flags in a form legible in grayscale.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Scanned revision pairs that are legible to a practicing
  engineer are accepted and produce a change report in at least 95% of
  cases, instead of today's 100% rejection.
- **SC-002**: On benchmark scanned and mixed vector/raster pairs with known
  (ground-truth) change sets, the system detects at least 85% of all
  changes; missed changes are
  concentrated in fine detail, not gross geometry (at least 95% detection
  for changes affecting entities larger than typical annotation text).
- **SC-003**: On benchmark scanned and mixed pairs, at most 10% of confidently
  asserted changes are false positives, and two independent scans of the
  same unchanged sheet produce zero asserted changes in at least 95% of
  trials.
- **SC-004**: 100% of values recovered from pixels are flagged as
  inference-derived in every output — zero unflagged inferred values across
  the benchmark set — and zero recovered values are presented as exact.
- **SC-005**: Where a value cannot be reliably read, 100% of the
  corresponding entries state "unreadable" rather than showing a guess —
  zero fabricated values across the benchmark set.
- **SC-006**: Flag-marking conformance is validated by gate, not
  aspiration: (a) a documented flag-marking checklist — enumerating every
  surface an inferred value can appear on (change list, marked-up drawing
  callouts, web tooltips and filters, printable report including a
  grayscale print test) and asserting the three-channel rule of FR-016 on
  each — passes 100% of its items in team review before release; and (b)
  automated tests verify the presence of the text marker and non-color
  glyph on 100% of inference-derived values in generated benchmark
  outputs. No formal user study is required for v1.
- **SC-007**: Every raster-path change entry is traceable to a specific
  recovered entity with before/after state and sheet location; no
  untraceable or aggregate-only entries appear in any report.
- **SC-008**: A raster-path comparison of a single standard sheet completes
  in under 5 minutes end to end.
- **SC-009**: Vector-vector comparisons produce byte-identical results
  before and after this feature ships — zero regression across the existing
  benchmark set.
- **SC-010**: In mixed vector/raster comparisons, 100% of vector-side
  values match the values a vector-vector comparison reports for that file.

## Assumptions

- **Scan quality baseline**: inputs are flat-bed or feeder scans (or
  flattened exports) of engineering drawings that a practicing engineer can
  read; roughly 200 DPI-equivalent or better. Lower-quality inputs may be
  declined with a stated reason (FR-005) — photographs of drawings taken at
  an angle are out of scope for v1.
- **Recovery is best-effort by design**: the raster path is expected to
  recover less than the vector path reads exactly; honesty about what was
  and wasn't recovered (flags, confidence, "unreadable") is the contract,
  not parity of precision. Detection and precision targets are accordingly
  lower than the vector path's.
- **Tentative-change handling**: below-confidence detections are shown as
  distinctly-marked "possible" changes rather than silently dropped,
  because a missed change is costlier to these reviewers than a flagged
  uncertain one.
- **Mixed pairs are in scope**: one-scanned-one-vector is a primary real
  scenario (archived paper originals vs. current CAD exports) and is
  supported in v1 with per-side provenance.
- **Delivery surface unchanged**: same web application as the vector
  feature — upload in browser, review interactively, download the report;
  no user accounts or persistent review state in v1.
- **Single sheet per comparison**: multi-page PDFs compare one
  corresponding page per run, with the compared page reported, matching the
  vector feature.
- **Confidence presentation**: confidence is conveyed in user-meaningful
  form (e.g., a small set of named levels); exact presentation is a design
  decision, but per-value visibility is required.
- **Units**: readings are reported in the units as annotated on the
  drawing; the system does not convert units.
- **Printable report scope**: "printable" means a self-contained document
  formatted for standard paper printing, added on both paths but required
  here; it contains human-readable content only — structured
  machine-readable export remains out of scope for v1.
- **Benchmark fixture definition**: "benchmark scanned pairs" in the
  success criteria means the rasterized synthetic ground-truth pairs
  produced under FR-025 (known injected changes, realistic scan
  degradation), optionally supplemented by real scanned pairs where
  available — real pairs inform but do not replace the ground-truth gate.
- **Constitutional alignment**: this feature is the raster fallback path
  the project constitution already anticipates (Principles I and IV):
  fallback is explicit and disclosed, inference-derived values are flagged
  with confidence, and vector data is never rasterized when usable.
