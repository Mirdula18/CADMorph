# Contract: Flag-Marking Checklist (SC-006a release gate)

The clarified SC-006 replaces a user study with this checklist plus the
automated flag-presence tests (SC-006b). This document is the checklist; it
is reviewed against the built product and MUST pass 100% before release.
Companion automated suite: `backend/tests/unit/test_flag_presence.py`
(planned) walks generated benchmark outputs and asserts rules 1–3 below
mechanically.

**The rule under test (FR-016)** — every inference-derived value renders
through three concurrent channels:
1. **Text**: value prefixed `~` + label "read from scan · {high|medium|low}
   confidence"; unreadable fields render "value could not be read from scan".
2. **Glyph**: non-color badge/dotted-underline on the entry AND its markup
   highlight.
3. **Color**: reinforcement tint only — never the sole carrier.

And the inverse: values with vector-exact provenance carry NO flag.

## Checklist

### Web change list
- [ ] Every inferred value shows `~` prefix + confidence label inline
- [ ] Every inferred value shows the glyph; glyph present on tentative entries' assertion badge too
- [ ] No flag on any vector-exact value (mixed pairs: exact side of the same entry unflagged)
- [ ] Unreadable fields show the fixed unreadable string, never a value
- [ ] Tentative deltas visually separated and filterable (FR-012/022)

### Marked-up drawing (web overlay)
- [ ] Highlights for deltas containing inferred values carry the glyph channel
- [ ] Scan-derived banner visible (FR-019), states which side(s) were scanned
- [ ] Highlight↔entry shared ID preserved on raster/mixed paths (FR-018)

### Printable report
- [ ] Page 1: path disclosure + reliability note (FR-019/020, FR-015 note for mixed)
- [ ] All text-channel markers present in the document body
- [ ] All glyph-channel badges present
- [ ] **Grayscale print test**: report printed/exported in B&W — inferred vs. exact values remain distinguishable on paper
- [ ] Unreadable renders correctly in print

### Web review screen (general)
- [ ] Distinction perceivable with color vision deficiency simulated (no color-only cues)
- [ ] Path disclosure shown before/alongside results (FR-003)
- [ ] Confidence levels render as named bands (high/medium/low), not raw floats

### Data-side (automated, SC-006b)
- [ ] 100% of `field_provenance` inference entries surface marker+glyph in every output artifact
- [ ] 0% of vector-exact values flagged (bidirectional rule)
- [ ] `unreadable_fields` never co-occur with a rendered value

**Review record**: reviewer, date, build/commit, and per-item pass/fail are
appended below at each release review.

| Date | Build | Reviewer | Result | Notes |
|------|-------|----------|--------|-------|
| —    | —     | —        | —      | —     |
