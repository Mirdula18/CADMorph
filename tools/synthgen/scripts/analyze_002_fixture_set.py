"""T007: measure distributions over the generated data/fixtures/002 set.

Prints actual numbers (ink coverage, supra-annotation thresholds, DPI/
rotation/mutation-kind coverage) for GATE.md — nothing here is asserted,
only measured and reported.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fitz  # noqa: E402
import numpy as np  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = REPO_ROOT / "data" / "fixtures" / "002"
NULL_DIR = REPO_ROOT / "data" / "fixtures" / "002-null"


def true_ink_coverage(pdf_path: Path) -> float:
    doc = fitz.open(pdf_path)
    page = doc[0]
    drawings = page.get_drawings()
    page_area = page.rect.width * page.rect.height
    ink = 0.0
    for d in drawings:
        r = d["rect"]
        if d.get("fill") is not None:
            ink += r.width * r.height
        else:
            ink += 2 * (r.width + r.height) * (d.get("width") or 0.0)
    # text also contributes real ink; approximate via glyph bbox areas
    for block in page.get_text("words"):
        x0, y0, x1, y1 = block[:4]
        ink += (x1 - x0) * (y1 - y0)
    doc.close()
    return 100.0 * ink / page_area


def supra_annotation_threshold(entities_v2: list[dict]) -> tuple[float, float]:
    """Replicates annotate_supra_annotation's threshold computation for
    reporting (the stored data has the bool flag but not the threshold)."""
    heights = [e["bbox"][3] - e["bbox"][1] for e in entities_v2 if e["kind"] in ("text", "dimension")]
    median_h = statistics.median(heights) if heights else 1.0
    threshold = 1.5 * median_h
    frac_flagged = sum(1 for e in entities_v2 if e.get("supra_annotation")) / max(len(entities_v2), 1)
    return threshold, frac_flagged


def main() -> None:
    pair_dirs = sorted(p for p in OUT_DIR.iterdir() if p.is_dir() and p.name.startswith("pair"))
    print(f"=== {len(pair_dirs)} mutated pairs found ===\n")

    # 1. Ink coverage: genuine vector pages (v1.pdf + v2.pdf, both sides) vs decorative fixture
    ink_values: list[float] = []
    for pd in pair_dirs:
        for fname in ("v1.pdf", "v2.pdf"):
            ink_values.append(true_ink_coverage(pd / fname))
    ink_values.sort()
    print("--- 1. Ink coverage (%) across genuine vector pages ---")
    print(f"n = {len(ink_values)} (v1+v2 across {len(pair_dirs)} pairs)")
    print(f"min={ink_values[0]:.3f}  p10={ink_values[len(ink_values)//10]:.3f}  "
          f"median={statistics.median(ink_values):.3f}  "
          f"p90={ink_values[9*len(ink_values)//10]:.3f}  max={ink_values[-1]:.3f}")
    hist_bins = [0, 1, 2, 5, 10, 20, 50, 100]
    hist = Counter()
    for v in ink_values:
        for lo, hi in zip(hist_bins, hist_bins[1:]):
            if lo <= v < hi:
                hist[f"{lo}-{hi}%"] += 1
                break
    for k in sorted(hist, key=lambda k: hist_bins.index(int(k.split("-")[0]))):
        print(f"  {k}: {hist[k]}")

    decorative_pdf = OUT_DIR / "decorative_vector_fixture" / "decorative_scan.pdf"
    decorative_ink = true_ink_coverage(decorative_pdf)
    print(f"\nDECORATIVE-VECTOR FIXTURE ink coverage: {decorative_ink:.3f}%")
    print(f"  -> {sum(1 for v in ink_values if v <= decorative_ink)}/{len(ink_values)} genuine vector "
          f"pages have LOWER ink coverage than the decorative fixture (should be ~0)")
    print()

    # 2. Supra-annotation thresholds per pair
    thresholds: list[float] = []
    fractions: list[float] = []
    for pd in pair_dirs:
        entities_v2 = json.loads((pd / "entities-v2.json").read_text(encoding="utf-8"))
        thr, frac = supra_annotation_threshold(entities_v2)
        thresholds.append(thr)
        fractions.append(frac)
    print("--- 2. Supra-annotation threshold (1.5x median text height, pt) per pair ---")
    print(f"n = {len(thresholds)}")
    print(f"min={min(thresholds):.2f}  median={statistics.median(thresholds):.2f}  max={max(thresholds):.2f}  "
          f"stdev={statistics.pstdev(thresholds):.2f}")
    print("fraction of entities flagged supra_annotation per pair:")
    print(f"  min={min(fractions):.3f}  median={statistics.median(fractions):.3f}  max={max(fractions):.3f}")
    print()

    # 3. DPI / profile / rotation coverage across all pairs' raster manifests
    dpi_counter: Counter = Counter()
    profile_counter: Counter = Counter()
    rotation_counter: Counter = Counter()
    total_variants = 0
    for pd in pair_dirs:
        manifest = json.loads((pd / "raster" / "manifest.json").read_text(encoding="utf-8"))
        for v in manifest["variants"]:
            dpi_counter[int(v["dpi"])] += 1
            profile_counter[v["profile"]] += 1
            rotation_counter[v["coarse_rotation"]] += 1
            total_variants += 1
    print("--- 3. Raster variant coverage (all pairs' manifests) ---")
    print(f"total variants: {total_variants}")
    print(f"by DPI: {dict(sorted(dpi_counter.items()))}")
    print(f"by profile: {dict(sorted(profile_counter.items()))}")
    print(f"by coarse_rotation: {dict(sorted(rotation_counter.items()))}")
    print()

    # 4. Mutation-kind coverage
    plan = json.loads((OUT_DIR / "GENERATION_PLAN.json").read_text(encoding="utf-8"))
    kind_counter: Counter = Counter()
    preset_counter: Counter = Counter()
    for spec in plan["plan"]:
        preset_counter[spec["preset"]] += 1
        for m in spec["mutations"]:
            kind_counter[m] += 1
    print("--- 4. Mutation-kind coverage across 50 pairs (a pair may have >1 kind) ---")
    for k, v in sorted(kind_counter.items()):
        print(f"  {k}: {v}")
    print(f"presets: {dict(preset_counter)}")
    print()

    # 5. Null pairs
    null_dirs = sorted(p for p in NULL_DIR.iterdir() if p.is_dir() and p.name.startswith("null"))
    zero_change_count = 0
    diff_pixel_fracs = []
    for nd in null_dirs:
        manifest = json.loads((nd / "manifest.json").read_text(encoding="utf-8"))
        if manifest["expected_changes"] == []:
            zero_change_count += 1
        from PIL import Image
        a = np.asarray(Image.open(nd / "scan_a.png"), dtype=np.int16)
        b = np.asarray(Image.open(nd / "scan_b.png"), dtype=np.int16)
        if a.shape == b.shape:
            diff_pixel_fracs.append(float(np.mean(np.abs(a - b) > 10)))
    print("--- 5. Null pairs (SC-003 instrument) ---")
    print(f"n = {len(null_dirs)}, expected_changes==[] for {zero_change_count}/{len(null_dirs)}")
    if diff_pixel_fracs:
        print(f"fraction of pixels differing by >10 gray levels between scan_a/scan_b "
              f"(pure noise floor, same-shape pairs only, n={len(diff_pixel_fracs)}): "
              f"min={min(diff_pixel_fracs):.4f} median={statistics.median(diff_pixel_fracs):.4f} "
              f"max={max(diff_pixel_fracs):.4f}")


if __name__ == "__main__":
    main()
