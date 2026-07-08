"""T006: generate the versioned raster fixture set for feature 002.

Produces 50 mutated pairs (base DPI x profile grid on all 50, plus a
targeted coarse-rotation pass on a 15-pair subset), 20 null pairs, and the
decorative-vector fixture, all under data/fixtures/002[-null]/ with
per-pair manifest checksums. Deterministic: reruns with unchanged code
reproduce identical bytes (Constitution IV).
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synthgen.pairs import make_pair  # noqa: E402
from synthgen.raster import make_decorative_vector_scan, make_null_pair, make_raster_variant  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = REPO_ROOT / "data" / "fixtures" / "002"
NULL_DIR = REPO_ROOT / "data" / "fixtures" / "002-null"

BASE_DPI = [150.0, 200.0, 300.0, 400.0]
BASE_PROFILES = ["office-scan", "worn", "harsh"]
ROTATION_DPI = 300.0
ROTATION_PROFILE = "worn"
ROTATION_SET = [90, 180, 270]  # 0 already covered by the base grid

FLOORPLAN_COMBOS = [
    ["dim-change"], ["add"], ["remove"], ["move"], ["text-edit"], ["style"],
    ["dim-grow"], ["dim-change-move"], ["twin"], ["redline"],
    ["dim-change", "add"], ["remove", "move"], ["text-edit", "style"], ["redline", "add"],
    ["dim-grow", "redline"], ["twin", "style"], ["move", "redline"], ["dim-change", "redline"],
    ["add", "remove"], ["style", "redline"],
]  # 20 combos x 2 seed rounds = 40 pairs

SITE_COMBOS = [
    ["dim-change"], ["add"], ["redline"], ["move"], ["dim-change-move"],
    ["add", "redline"], ["move", "redline"], ["dim-change", "redline"],
]  # 8 pairs; only mutations confirmed compatible with the site() preset

DENSE_COMBOS = [["dim-change"], ["redline"]]  # 2 pairs, reduced entity count


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_plan() -> list[dict]:
    plan: list[dict] = []
    idx = 0
    for round_ in (0, 1):
        for combo in FLOORPLAN_COMBOS:
            idx += 1
            plan.append({"name": f"pair{idx:03d}", "preset": "floorplan", "mutations": combo, "seed": 1000 + idx, "gen_kwargs": {}})
    for combo in SITE_COMBOS:
        idx += 1
        plan.append({"name": f"pair{idx:03d}", "preset": "site", "mutations": combo, "seed": 2000 + idx, "gen_kwargs": {}})
    for combo in DENSE_COMBOS:
        idx += 1
        plan.append({"name": f"pair{idx:03d}", "preset": "dense", "mutations": combo, "seed": 3000 + idx, "gen_kwargs": {"entities": 60}})
    assert len(plan) == 50, len(plan)
    return plan


def main() -> None:
    t_start = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    NULL_DIR.mkdir(parents=True, exist_ok=True)
    plan = _build_plan()

    rotation_subset_names = {plan[i]["name"] for i in range(0, 50, 3)}  # ~17 pairs get rotation coverage
    checksums: dict[str, str] = {}

    for i, spec in enumerate(plan, start=1):
        pair_dir = OUT_DIR / spec["name"]
        t0 = time.time()
        make_pair(spec["preset"], spec["mutations"], pair_dir, seed=spec["seed"], **spec["gen_kwargs"])
        make_raster_variant(pair_dir, dpi_list=BASE_DPI, profiles=BASE_PROFILES, seed=spec["seed"], coarse_rotations=[0])
        if spec["name"] in rotation_subset_names:
            make_raster_variant(
                pair_dir, dpi_list=[ROTATION_DPI], profiles=[ROTATION_PROFILE],
                seed=spec["seed"] + 1, coarse_rotations=ROTATION_SET,
            )
        for fname in ("answer-key.json", "raster/manifest.json"):
            fpath = pair_dir / fname
            checksums[f"{spec['name']}/{fname}"] = _sha256(fpath)
        elapsed = time.time() - t0
        print(f"[{i}/50] {spec['name']} ({spec['preset']}, {'+'.join(spec['mutations']) or 'none'}) "
              f"rotation_subset={spec['name'] in rotation_subset_names} -- {elapsed:.1f}s", flush=True)

    print(f"\n50 mutated pairs done in {time.time()-t_start:.1f}s total. Generating 20 null pairs...", flush=True)

    t_null = time.time()
    for i in range(1, 21):
        null_dir = NULL_DIR / f"null{i:03d}"
        base_dir = null_dir / "_base"
        make_pair("floorplan", [], base_dir, seed=9000 + i)
        dpi = 200.0 if i % 2 else 300.0
        profile = "office-scan" if i % 2 else "worn"
        manifest_path = make_null_pair(
            base_dir / "v1.pdf", 0, null_dir, dpi=dpi, profile=profile,
            seed_a=10_000 + i, seed_b=20_000 + i,
        )
        checksums[f"null{i:03d}/manifest.json"] = _sha256(manifest_path)
        print(f"  null{i:03d}: dpi={dpi} profile={profile}", flush=True)
    print(f"20 null pairs done in {time.time()-t_null:.1f}s.", flush=True)

    print("Generating decorative-vector fixture...", flush=True)
    dv_dir = OUT_DIR / "decorative_vector_fixture"
    make_pair("floorplan", [], dv_dir, seed=42)
    out_pdf = make_decorative_vector_scan(dv_dir / "v1.pdf", 0, dv_dir / "decorative_scan.pdf", seed=42)
    checksums["decorative_vector_fixture/decorative_scan.pdf"] = _sha256(out_pdf)

    (OUT_DIR / "CHECKSUMS.sha256.json").write_text(
        json.dumps(checksums, indent=2, sort_keys=True), encoding="utf-8"
    )
    (OUT_DIR / "GENERATION_PLAN.json").write_text(
        json.dumps({"plan": plan, "rotation_subset": sorted(rotation_subset_names)}, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(f"\nTOTAL generation time: {time.time()-t_start:.1f}s ({(time.time()-t_start)/60:.1f} min)", flush=True)
    print(f"Checksums for {len(checksums)} files written to {OUT_DIR / 'CHECKSUMS.sha256.json'}")


if __name__ == "__main__":
    main()
