# CADMorph — CAD Drawing Change Detection

CADMorph compares two revisions of a CAD-exported **vector PDF** sheet and
produces a grounded change report: a marked-up drawing with color-coded,
delta-labeled highlights, and a human-readable change list where every
value is taken verbatim from the drawing's coordinate and text data —
never fabricated.

Feature 001 (this repo's current scope) covers the vector path: PDF in,
change report out, via a local web app. Raster/scanned input support is a
future feature behind the same extraction interface.

## How it works

A comparison runs through a deterministic staged pipeline:

1. **validation** — reject raster-only, corrupt, or non-PDF inputs, naming
   the offending file
2. **extraction** — parse exact vector geometry and text (PyMuPDF) into an
   attributed drawing graph
3. **classify** — GAT symbol-spotting labels entity types (confidence-flagged
   as inference-derived)
4. **register** — anchor correspondences + seeded RANSAC align offset/scaled
   exports; unalignable inputs are declined, never force-compared
5. **match** — three-tier cascade (exact / attribute / learned Siamese +
   Hungarian) pairs entities across revisions
6. **diff** — typed deltas (added / removed / modified, incl. the
   moved-vs-removed rule) with full before/after states
7. **summarize** — Jinja2 templates over deltas only (structurally isolated:
   the summarizer cannot see files or pixels)
8. **report** — markup.pdf, report.pdf, report.json, metrics.json, job.log

Identical inputs produce byte-identical reports (seeded stochastic
components, pinned eval-mode model weights).

## Quick start

Prerequisites: Python 3.11+, Node 20+.

```bash
pip install -e backend[dev,ml]
pip install -e tools/synthgen
npm install --prefix frontend

uvicorn cadmorph.api.app:app --port 8000     # backend
npm run dev --prefix frontend                # frontend (proxies /api)
```

Runnable validation scenarios (ground truth, alignment, determinism,
grounding, performance) live in
[specs/001-pdf-change-detection/quickstart.md](specs/001-pdf-change-detection/quickstart.md).
Synthetic test pairs with answer keys come from `tools/synthgen`
(see its [README](tools/synthgen/README.md)).

## Deployment notes

- **Self-contained by design (FR-016)**: all processing — including both ML
  models and summary generation — runs in-process on your infrastructure.
  No drawing content ever leaves the deployment; no CORS grants are issued.
  Tested by `backend/tests/integration/test_self_contained.py`.
- **Storage**: filesystem only, under `CADMORPH_DATA_DIR` (default `data/`),
  one directory per comparison. No database, no accounts.
- **Retention**: artifacts are ephemeral; a background sweep removes
  comparisons past their TTL. Running jobs are never swept.
- **Scale posture**: single-tenant, one comparison at a time per worker.
  A 10,000-entity sheet compares in ~12 s on commodity hardware
  (budget: <120 s, SC-006).
- **Model weights**: pinned under `backend/models/`, hash-checked at load;
  the report's `pipeline_version` embeds code + weight hashes for audit.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `CADMORPH_DATA_DIR` | `data` | job store root |
| `CADMORPH_TTL_HOURS` | `24` | artifact retention window |
| `CADMORPH_CLEANUP_INTERVAL_S` | `3600` | TTL sweep interval |
| `CADMORPH_MAX_UPLOAD_MB` | `50` | per-file upload cap (413 beyond) |

## Testing

```bash
pytest backend/tests            # unit, integration, determinism, groundtruth
```

The groundtruth suites gate every pipeline stage against synthgen answer
keys (precision/recall), per the project constitution's
ground-truth-before-trust principle. Feature docs: spec, plan, research,
data model, and API contract under `specs/001-pdf-change-detection/`.
