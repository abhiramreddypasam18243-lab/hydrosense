"""`hydro` command line: the pipeline steps of spec section 6."""

from __future__ import annotations

import argparse
from pathlib import Path


def cmd_fetch(args: argparse.Namespace) -> None:
    from hydrosense.pipeline import fetch

    if args.target == "boundaries":
        path = fetch.fetch_boundaries(Path(args.raw), Path(args.manifest))
        print(f"boundaries -> {path}")


def cmd_boundaries(args: argparse.Namespace) -> None:
    import geopandas as gpd

    from hydrosense.pipeline import boundaries, fetch

    if args.lgd:
        args.src = args.src or str(Path(args.raw) / "boundaries" / fetch.LGD_MEMBER)
        args.name_col, args.state_col, args.code_col = "dtname", "stname", "dist_lgd"
        args.vintage = args.vintage or fetch.LGD_VINTAGE
    missing = [f for f in ("src", "name_col", "state_col", "vintage") if not getattr(args, f)]
    if missing:
        raise SystemExit(f"missing options: {', '.join(missing)} (or use --lgd)")

    raw = gpd.read_file(args.src)
    gdf = boundaries.standardise(
        raw,
        name_col=args.name_col,
        state_col=args.state_col,
        code_col=args.code_col,
        vintage=args.vintage,
    )
    out = Path(args.processed)
    out.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(out)
    simple = boundaries.simplify_for_app(gdf, tolerance_deg=args.tolerance)
    geojson = boundaries.write_app_geojson(simple, Path(args.artefacts) / "districts.geojson")
    print(f"{len(gdf)} districts -> {out}, {geojson} ({geojson.stat().st_size / 1e6:.2f} MB)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="hydro", description="HydroSense data pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="download raw data into data/raw and record it")
    f.add_argument("target", choices=["boundaries"])
    f.add_argument("--raw", default="data/raw")
    f.add_argument("--manifest", default="data/manifest.json")
    f.set_defaults(func=cmd_fetch)

    p = sub.add_parser("boundaries", help="standardise the district boundary file (AC-03)")
    p.add_argument("--lgd", action="store_true", help="use the fetched LGD file and its columns")
    p.add_argument("--src", help="raw boundary file (GeoJSON, GeoJSON lines, shapefile, ...)")
    p.add_argument("--name-col")
    p.add_argument("--state-col")
    p.add_argument("--code-col", help="official district code column (LGD), optional")
    p.add_argument("--vintage", help="source and date of the boundaries")
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--processed", default="data/processed/districts.parquet")
    p.add_argument("--artefacts", default="artefacts")
    p.add_argument("--tolerance", type=float, default=0.002, help="simplification, degrees")
    p.set_defaults(func=cmd_boundaries)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
