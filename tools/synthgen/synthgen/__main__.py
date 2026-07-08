"""CLI: python -m synthgen make-pair --preset floorplan --mutations dim-change,add --out data/gt/pair01"""

from __future__ import annotations

import argparse

from synthgen.pairs import make_pair
from synthgen.raster import (
    DECORATION_STYLES,
    PROFILES,
    make_decorative_vector_scan,
    make_null_pair,
    make_raster_variant,
)


def main() -> None:
    parser = argparse.ArgumentParser(prog="synthgen")
    sub = parser.add_subparsers(dest="command", required=True)

    mp = sub.add_parser("make-pair", help="generate a ground-truth revision pair + answer key")
    mp.add_argument("--preset", required=True, choices=["floorplan", "site", "dense", "unrelated"])
    mp.add_argument("--mutations", default="", help="comma-separated: dim-change,add,remove,move,text-edit,style,redline or 'none'")
    mp.add_argument("--out", required=True)
    mp.add_argument("--seed", type=int, default=7)
    mp.add_argument("--entities", type=int, default=10000, help="entity count for the dense preset")
    mp.add_argument("--move-distance", type=float, default=20.0)
    mp.add_argument("--export-offset", default="0,0", help="dx,dy in points applied to v2")
    mp.add_argument("--export-scale", type=float, default=1.0)
    mp.add_argument("--raster", action="store_true", help="also emit raster variants of v2 (R9/FR-025)")
    mp.add_argument("--dpi", default="200", help="comma-separated DPI list for --raster")
    mp.add_argument("--degrade", default="office-scan", help=f"comma-separated profiles: {','.join(PROFILES)}")
    mp.add_argument("--coarse-rotations", default="0", help="comma-separated: 0,90,180,270")

    rp = sub.add_parser("make-null-pair", help="two independent scans of the SAME unmutated sheet (SC-003)")
    rp.add_argument("--preset", required=True, choices=["floorplan", "site", "dense", "unrelated"])
    rp.add_argument("--out", required=True)
    rp.add_argument("--seed-a", type=int, required=True)
    rp.add_argument("--seed-b", type=int, required=True)
    rp.add_argument("--dpi", type=float, default=200.0)
    rp.add_argument("--degrade", default="office-scan", choices=list(PROFILES))
    rp.add_argument("--gen-seed", type=int, default=7, help="seed for the underlying sheet generator")

    dv = sub.add_parser("make-decorative-vector-fixture", help="scan wrapped in a decorative vector border (H1)")
    dv.add_argument("--preset", required=True, choices=["floorplan", "site", "dense", "unrelated"])
    dv.add_argument("--out", required=True, help="output PDF path")
    dv.add_argument("--seed", type=int, default=1)
    dv.add_argument("--dpi", type=float, default=150.0)
    dv.add_argument("--gen-seed", type=int, default=7, help="seed for the underlying sheet generator")
    dv.add_argument("--decoration-style", default="thin_border", choices=list(DECORATION_STYLES))

    args = parser.parse_args()

    if args.command == "make-pair":
        mutations = [m for m in args.mutations.split(",") if m and m != "none"]
        dx, dy = (float(v) for v in args.export_offset.split(","))
        key_path = make_pair(
            args.preset, mutations, args.out,
            seed=args.seed, entities=args.entities, move_distance=args.move_distance,
            export_offset=(dx, dy), export_scale=args.export_scale,
        )
        print(f"answer key written: {key_path}")
        if args.raster:
            dpi_list = [float(v) for v in args.dpi.split(",")]
            profiles = [v for v in args.degrade.split(",") if v]
            rotations = [int(v) for v in args.coarse_rotations.split(",")]
            manifest_path = make_raster_variant(
                args.out, dpi_list=dpi_list, profiles=profiles, seed=args.seed,
                coarse_rotations=rotations,
            )
            print(f"raster variants written: {manifest_path}")

    elif args.command == "make-null-pair":
        from synthgen.pairs import make_pair as _make_pair

        _make_pair(args.preset, [], args.out, seed=args.gen_seed)
        manifest_path = make_null_pair(
            f"{args.out}/v1.pdf", 0, args.out,
            dpi=args.dpi, profile=args.degrade, seed_a=args.seed_a, seed_b=args.seed_b,
        )
        print(f"null-pair manifest written: {manifest_path}")

    elif args.command == "make-decorative-vector-fixture":
        from synthgen.pairs import make_pair as _make_pair

        _make_pair(args.preset, [], args.out, seed=args.gen_seed)
        out_pdf = make_decorative_vector_scan(
            f"{args.out}/v1.pdf", 0, f"{args.out}/decorative_scan.pdf",
            dpi=args.dpi, seed=args.seed, decoration_style=args.decoration_style,
        )
        print(f"decorative-vector fixture written: {out_pdf}")


if __name__ == "__main__":
    main()
