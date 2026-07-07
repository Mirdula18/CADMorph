# Quickstart: validating the raster fallback path (feature 002)

Runnable scenarios proving the feature end to end. Prerequisites: feature
001 environment (`backend` venv, `tools/synthgen` installed editable),
plus this feature's model weights present under `backend/models/` once
training tasks complete.

## 0. Fixtures first (FR-025 — blocking for everything below)

```powershell
python -m synthgen --pairs 50 --out data/fixtures/002 --raster --dpi 150,200,300,400 --degrade office-scan,worn,harsh --seed 20260706
python -m synthgen --null-pairs 20 --out data/fixtures/002-null --raster --degrade office-scan,worn --seed 20260707
```

Expected: each pair directory contains vector PDFs, raster renders per
DPI/profile, `truth.json` (injected changes, correspondences), per-pixel
change masks, oriented boxes, and the degradation manifest (seed +
parameters). Re-running with the same seed reproduces bytes.

## 1. Per-stage validation gates (Constitution V — run in this order)

```powershell
pytest backend/tests/groundtruth -k quality      # R1: gate floors vs. attainment distributions
pytest backend/tests/groundtruth -k registration # R2: transform residual ≤0.2% diag on ≥98%
pytest backend/tests/groundtruth -k changemask   # R3: region recall/null-pair gates; beats differencing baseline
pytest backend/tests/groundtruth -k recovery     # R4: detector mAP, OCR accuracy, zero sub-floor values
pytest backend/tests/groundtruth -k mixed_match  # R5: P≥95/R≥90 + bidirectional leftover P-R + SC-010 byte-equality
pytest backend/tests/groundtruth -k raster_e2e   # SC-002/003/008 on fixture benchmark
```

Each gate prints measured precision/recall (and threshold distributions
where applicable) — numbers are reviewed before the stage is built upon.

## 2. End-to-end scenarios (running app)

Start: `uvicorn cadmorph.api.app:app` + `npm run dev` in `frontend/`.

| Scenario | Input | Expected |
|----------|-------|----------|
| Raster pair (US1) | two degraded renders of a mutated fixture pair | accepted; path disclosure "raster" before results; known changes listed with `~`-flagged values + confidence bands; unreadable where truth text was destroyed by degradation |
| Null scan pair (FR-011) | same sheet, two degradation draws | "no changes detected" |
| Poor scan (FR-005) | 75 DPI render | declined naming the metric and floor |
| Mixed pair (US3) | vector PDF × degraded render | accepted; disclosure names which side is scanned + reliability note; changed entries show exact side unflagged, scanned side flagged (both in one entry) |
| Vector regression (SC-009) | 001 benchmark pair | report byte-identical to pre-002 baseline: `pytest backend/tests/determinism` |
| Tentative filter (FR-012/022) | fixture pair with sub-floor injected change | change appears under "possible changes"; filterable; excluded from confident counts |
| Printable report (FR-020) | any raster/mixed run | `GET /comparisons/{id}/report.pdf`; verify against contracts/flag-marking-checklist.md print section, including the grayscale item |

## 3. Flag conformance (SC-006)

```powershell
pytest backend/tests/unit -k flag_presence   # SC-006b: 100% inferred flagged, 0% exact flagged, unreadable never valued
```

Then execute contracts/flag-marking-checklist.md manually against the
running app + a printed report; append the review record.

## References

- Data shapes: [data-model.md](./data-model.md)
- Contracts: [contracts/](./contracts/)
- Decision rationale: [research.md](./research.md)
