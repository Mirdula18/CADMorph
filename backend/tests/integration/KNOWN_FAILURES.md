# Known pre-existing test failures (unrelated to feature 002)

Confirmed 2026-07-07 during feature 002 (raster fallback path) work — these
5 tests fail on a clean checkout of `main`, before any feature-002 change
(verified via `git stash` back to the pre-T008 commit and re-running).
**Not console-encoding artifacts** — an earlier pass in this work
mischaracterized them as such from how a couple of assertion messages
rendered in a terminal; the actual cause is a real content mismatch, root-
caused below. Re-verify against this note instead of re-diagnosing from
scratch each time a full suite run surfaces them.

## Failing tests

- `tests/integration/test_report_pdf.py::test_page_structure_matches_specified_sequence`
- `tests/integration/test_report_pdf.py::test_cover_metrics_equal_report_exactly`
- `tests/integration/test_report_pdf.py::test_ch_map_and_delta_ids_1to1`
- `tests/integration/test_report_pdf.py::test_confidence_absent_everywhere_not_explicitly_allowed`
- `tests/integration/test_markup_traceability.py::test_report_pdf_contains_grouped_summary_lines`

## Root cause

`backend/src/cadmorph/report/document.py` and these two test files disagree
about report content — not an encoding bug:

- `document.py:236` renders the title `"AI-POWERED DRAWING REVISION
  INTELLIGENCE REPORT"`; the test expects `"AI-Powered Drawing Change
  Detection Report"` — a different title, not a case difference.
- The cover page has no `"Source Format"` field the test looks for.
- The CH-map text (`f"CH-{i+1:03d} = {delta_id}"`) isn't present in the
  rendered PDF text in the form the test expects.
- `report["revisions"]["old"]["source_filename"]` doesn't appear in the
  rendered PDF text.
- `_confidence_cell()` (`document.py:150-157`) returns `""` for non-learned
  matches; the test expects `"—"` (em dash placeholder).

This looks like `report/document.py` was redesigned/rebranded (commits
`365595c` "report modules added", `8318d2e` "documents and severity
analyser files added") without these specific tests being updated to
match — a pre-existing gap from before feature 002, not introduced by it.

## Scope

Out of scope for feature 002 (raster fallback path) — nothing in
`specs/002-raster-pdf-fallback/` touches `report/document.py`'s title,
cover layout, or confidence-cell rendering. Fixing requires reconciling
the report template with 5 separate content assertions (title, cover
field, CH-mapping, filename, confidence placeholder), which is real work
belonging to whoever owns the report redesign, not a side effect of this
feature's tasks.
