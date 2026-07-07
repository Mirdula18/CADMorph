# Contract: API extensions (deltas vs. feature 001 `contracts/api.md`)

Same FastAPI surface; all changes are additive.

## Upload / validation (`POST /comparisons`)

- Raster/scanned PDFs are **accepted** (FR-001). The 001 rejection reason
  `raster_or_empty` is split:
  - truly empty page → reject `empty_page` ("no drawing content found")
  - raster content present → proceed on the raster path
- New rejection reason `quality_too_low` (per file, FR-005): message names
  the failing metric and the floor, e.g.
  `"'siteplan_r3.pdf': resolution too low (~110 DPI effective, minimum 150)"`.
- Existing reasons unchanged: `unsupported_format`, `unreadable`,
  `alignment_failed` (now also produced by raster registration, FR-007).

## Status (`GET /comparisons/{id}`)

- Stage list gains raster stages when applicable:
  `quality`, `register`, `changemask`, `recover`, `match`, `diff`, ...
- Response gains `path_disclosure` as soon as validation completes
  (FR-003 — disclosed *before* results): per-file path, comparison mode,
  reliability note for raster/mixed.

## Results (`GET /comparisons/{id}/report`)

- Body is a v1.1 `ChangeReport` (see entity-delta-v1.1.md): includes
  `path_disclosure`, `tentative_count`, per-delta `assertion`, per-state
  `field_provenance` / `unreadable_fields`.
- Query params: existing `change_type` filter unchanged; NEW
  `assertion=confident|tentative|all` (default `all`) — FR-022.

## Printable report (`GET /comparisons/{id}/report.pdf`) — NEW

- Self-contained print-formatted document (FR-020): first page carries the
  path disclosure + reliability note (FR-019), then change list and
  marked-up drawing; all three-channel flags preserved and legible in
  grayscale (FR-016 — checked by the flag-marking checklist's print items).

## Markup (`GET /comparisons/{id}/markup`)

- Unchanged shape; raster/mixed markup adds the scan-derived banner
  (FR-019), the per-highlight inference glyph channel, and tentative
  styling. Highlight↔entry ID sharing unchanged (FR-018).

## Non-changes

- No new external services (FR-024): all model inference is in-process.
- No auth/accounts (unchanged from 001).
