"""`hydro` command line: the pipeline steps of spec section 6."""

from __future__ import annotations

import argparse
from pathlib import Path


def cmd_fetch(args: argparse.Namespace) -> None:
    import datetime as dt
    import json

    from hydrosense import config
    from hydrosense.pipeline import fetch, indiawris, manifest

    raw = Path(args.raw)
    if args.target == "boundaries":
        path = fetch.fetch_boundaries(raw, Path(args.manifest))
        print(f"boundaries -> {path}")
    elif args.target == "assessments":
        from hydrosense.pipeline import assessments

        assessments.fetch_all(raw)
        src = assessments.SOURCE
        manifest.upsert(
            Path(args.manifest),
            manifest.ManifestEntry(
                dataset=src.dataset,
                provider=src.provider,
                url=src.url,
                licence=src.licence,
                variables=src.variables,
                coverage=src.coverage,
                downloaded_at=dt.date.today().isoformat(),
                sha256=manifest.sha256_tree(raw / "cgwb" / "gwra"),
                local_path="raw/cgwb/gwra",
            ),
        )
    elif args.target == "power":
        import geopandas as gpd
        import pandas as pd

        from hydrosense.pipeline import power

        districts = gpd.read_parquet(config.processed_dir() / "districts.parquet")
        pts = districts.to_crs("EPSG:4326").geometry.representative_point()
        centroids = pd.DataFrame(
            {"district_id": districts["district_id"], "lat": pts.y.round(4), "lon": pts.x.round(4)}
        )
        out = power.fetch_districts(centroids, raw)
        src = power.SOURCE
        manifest.upsert(
            Path(args.manifest),
            manifest.ManifestEntry(
                dataset=src.dataset,
                provider=src.provider,
                url=src.url,
                licence=src.licence,
                variables=src.variables,
                coverage=src.coverage,
                downloaded_at=dt.date.today().isoformat(),
                sha256=manifest.sha256_tree(out),
                local_path="raw/power",
            ),
        )
    elif args.target == "soil":
        from hydrosense.pipeline import soil

        soil.fetch_all(raw)
        src = soil.SOURCE
        manifest.upsert(
            Path(args.manifest),
            manifest.ManifestEntry(
                dataset=src.dataset,
                provider=src.provider,
                url=src.url,
                licence=src.licence,
                variables=src.variables,
                coverage=src.coverage,
                downloaded_at=dt.date.today().isoformat(),
                sha256=manifest.sha256_tree(raw / "soilgrids"),
                local_path="raw/soilgrids",
            ),
        )
    elif args.target == "imd":
        from hydrosense.pipeline import imd

        for kind in ("rain", "tmax", "tmin"):
            for year in range(args.start, args.end + 1):
                imd.download_year(kind, year, raw)
            src = imd.SOURCES[kind]
            manifest.upsert(
                Path(args.manifest),
                manifest.ManifestEntry(
                    dataset=src.dataset,
                    provider=src.provider,
                    url=src.url,
                    licence=src.licence,
                    variables=src.variables,
                    coverage=f"{src.coverage}; {args.start}-{args.end}",
                    downloaded_at=dt.date.today().isoformat(),
                    sha256=manifest.sha256_tree(raw / "imd" / kind),
                    local_path=f"raw/imd/{kind}",
                ),
            )
            print(f"imd {kind} {args.start}-{args.end} done", flush=True)
    elif args.target == "wells":
        names = json.loads((config.ROOT / "config" / "indiawris_districts.json").read_text("utf-8"))
        names = {
            state: districts
            for state, districts in names.items()
            if not state.startswith("_") and (not args.state or state == args.state)
        }
        if args.reverse:
            names = {s: list(reversed(d)) for s, d in reversed(names.items())}
        out = raw / "indiawris" / "gwl"
        stats = indiawris.fetch_all(names, range(args.start, args.end + 1), out)
        src = indiawris.SOURCE
        manifest.upsert(
            Path(args.manifest),
            manifest.ManifestEntry(
                dataset=src.dataset,
                provider=src.provider,
                url=src.url,
                licence=src.licence,
                variables=src.variables,
                coverage=f"{src.coverage}; {args.start}-{args.end}",
                downloaded_at=dt.date.today().isoformat(),
                sha256=manifest.sha256_tree(out),
                local_path="raw/indiawris/gwl",
            ),
        )
        print(f"wells -> {out}: {stats}")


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


def cmd_build(args: argparse.Namespace) -> None:
    import json

    import geopandas as gpd

    from hydrosense import config
    from hydrosense.pipeline import build

    processed = Path(args.processed)
    districts = gpd.read_parquet(processed / "districts.parquet")
    qc_path = Path(args.qc) if args.qc else config.ROOT / "data" / "qc_report.json"
    report = json.loads(qc_path.read_text("utf-8")) if qc_path.exists() else {}
    if args.only in (None, "climate"):
        report["climate"] = build.build_climate(Path(args.raw), districts, processed)
    if args.only in (None, "wells"):
        report["wells"] = build.build_wells(Path(args.raw), districts, processed)
    if args.only in (None, "trends"):
        report["trends"] = build.build_trends(processed)
    if args.only in (None, "assessments"):
        import pandas as pd

        crosswalk = pd.read_csv(config.ROOT / "config" / "name_crosswalk.csv")
        report["assessments"] = build.build_assessments(
            Path(args.raw), districts, processed, crosswalk
        )
    raw = Path(args.raw)
    if args.only in (None, "soil") and (raw / "soilgrids").exists():
        from hydrosense.pipeline import soil

        grid = soil.sample_grid(raw)
        grid.to_parquet(processed / "soil_grid.parquet", index=False)
        report["soil"] = {
            "grid_points": int(len(grid)),
            "points_with_data": int(grid["fc_0-5cm"].notna().sum()),
        }
    if args.only in (None, "power") and (raw / "power").exists():
        from hydrosense.pipeline import power

        clim = power.build_climatology(raw)
        clim.to_parquet(processed / "power_climatology.parquet", index=False)
        report["power"] = {"districts": int(clim["district_id"].nunique()), "rows": int(len(clim))}
    build.write_qc(report, qc_path)
    print(json.dumps(report, indent=2))


def cmd_features(args: argparse.Namespace) -> None:
    import geopandas as gpd
    import pandas as pd

    from hydrosense.pipeline import features

    processed = Path(args.processed)
    districts = gpd.read_parquet(processed / "districts.parquet")
    points = districts.to_crs("EPSG:4326").geometry.representative_point()
    centroids = pd.DataFrame(
        {
            "district_id": districts["district_id"],
            "lat": points.y.round(4),
            "lon": points.x.round(4),
        }
    )
    climate_windows = pd.read_parquet(processed / "climate_district_window.parquet")
    table = features.build_features(
        pd.read_parquet(processed / "district_season_gw.parquet"),
        pd.read_parquet(processed / "gw_changes.parquet"),
        climate_windows,
        centroids,
    )
    table.to_parquet(processed / "features.parquet", index=False)
    print(f"{len(table)} feature rows, {int(table['target_change_m'].notna().sum())} with a target")


def cmd_train(args: argparse.Namespace) -> None:
    """Fixed-parameter model: validation metrics from a train-years fit (test years untouched),
    then the production model on all rows (AC-17, AC-18)."""
    import json

    import numpy as np
    import pandas as pd

    from hydrosense.models import district, split

    processed = Path(args.processed)
    table = pd.read_parquet(processed / "features.parquet")
    years = split.split_years(table)
    params, source = None, "fixed defaults"
    frozen_path = Path(args.reports) / "frozen.json"
    if frozen_path.exists():  # step 10: the production model uses the frozen configuration
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        params, source = frozen["params"], f"frozen configuration {frozen['hash'][:12]}"
    train_rows = table[table.water_year.isin(years["train"])]
    val_rows = table[table.water_year.isin(years["val"])].dropna(subset=["target_change_m"])
    val_model = district.train(train_rows, params=params)
    pred = district.predict(val_model, val_rows)
    truth = val_rows["target_change_m"].to_numpy()
    persistence = val_rows["change_last_year_m"].to_numpy()
    ok = ~np.isnan(persistence)
    metrics = {
        "split": years,
        "val_rows": int(len(val_rows)),
        "val_mae_m": float(np.mean(np.abs(pred["q50"].to_numpy() - truth))),
        "val_mae_persistence_m": float(np.mean(np.abs(persistence[ok] - truth[ok]))),
        "val_coverage_80": float(np.mean((truth >= pred["q10"]) & (truth <= pred["q90"]))),
        "params_from": source,
    }
    results_path = Path(args.reports) / "test_results.json"
    if results_path.exists():
        result = json.loads(results_path.read_text(encoding="utf-8"))
        metrics["test"] = {
            "frozen_hash": result["frozen_hash"],
            "years": result["test_years"],
            "conditional_mae_m": result["scores"]["conditional"]["mae"],
            "forecast_mae_m": result["scores"]["forecast"]["mae"],
            "persistence_mae_m": result["scores"]["persistence"]["mae"],
        }
    from hydrosense.models import scenario

    fit_rows = table[~table.water_year.isin(years["test"])] if args.exclude_test else table
    model = district.train(fit_rows, params=params)
    entry = district.registry_entry(model, table, metrics)
    ranges = scenario.training_ranges(fit_rows)  # scenario clamping (spec 8, AC-48)
    for folder in (processed / "model", Path(args.artefacts) / "model"):
        district.save(model, folder, entry)
        ranges.to_parquet(folder / "training_ranges.parquet", index=False)
    print(json.dumps({k: entry[k] for k in ("version", "rows", "metrics")}, indent=2))


def _write_json(path: Path, obj) -> None:
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def cmd_evaluate(args: argparse.Namespace) -> None:
    """Spec 9: ``tune`` (validation years only, then freeze), ``test`` (the single test run),
    ``field`` (published crop water needs). Results go to reports/ and the app artefacts."""
    import json

    import pandas as pd

    from hydrosense.models import evaluate, forecast, split

    processed, reports = Path(args.processed), Path(args.reports)
    frozen_path, results_path = reports / "frozen.json", reports / "test_results.json"
    table = pd.read_parquet(processed / "features.parquet")
    years = split.split_years(table)
    if args.stage == "tune":
        if results_path.exists():
            raise SystemExit("The test run has happened; the configuration cannot change now.")
        dev = table[~table.water_year.isin(years["test"])]  # tuning never sees test years
        params, results = evaluate.tune(dev, years)
        _write_json(reports / "tuning.json", {"split": years, "grid": results})
        frozen = evaluate.freeze(params, years, dev)
        _write_json(frozen_path, frozen)
        print(
            f"frozen {frozen['hash'][:12]}: {json.dumps({k: params[k] for k in evaluate.GRID[0]})}"
        )
    elif args.stage == "test":
        if results_path.exists():
            raise SystemExit(f"{results_path} exists: the test years are used once (spec 9.1).")
        if not frozen_path.exists():
            raise SystemExit("Freeze the configuration first: hydro evaluate tune")
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        windows = pd.read_parquet(processed / "climate_district_window.parquet")
        base = forecast.base_changes(pd.read_parquet(processed / "gw_changes.parquet"))
        result = evaluate.run_test(table, windows, base, frozen)
        dev = table[~table.water_year.isin(frozen["split"]["test"])]
        result["leave_regions_out"] = evaluate.leave_regions_out(
            dev, frozen["params"], frozen["split"]
        )
        _write_json(results_path, result)
        print(json.dumps(result["hypotheses"], indent=2))
    elif args.stage == "field":
        from hydrosense.field import published

        art = Path(args.artefacts)
        check = published.run(
            pd.read_parquet(art / "district_points.parquet"),
            geo=json.loads((art / "districts.geojson").read_text(encoding="utf-8")),
            soil_grid=pd.read_parquet(art / "soil_grid.parquet"),
            climatology=pd.read_parquet(art / "power_climatology.parquet"),
        )
        _write_json(reports / "field_check.json", check.to_dict("records"))
        print(check[["crop", "location", "model_etc_mm", "published_mm", "fao_tm3_mm"]])
    # The app's Evaluation page reads one combined file.
    combined = {
        name: json.loads((reports / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("frozen", "tuning", "test_results", "field_check")
        if (reports / f"{name}.json").exists()
    }
    registry = Path(args.artefacts) / "model" / "registry.json"
    if registry.exists():
        combined["model_version"] = json.loads(registry.read_text(encoding="utf-8"))["version"]
    _write_json(Path(args.artefacts) / "evaluation.json", combined)


def cmd_export(args: argparse.Namespace) -> None:
    from hydrosense.pipeline import build

    sizes = build.export_history(Path(args.processed), Path(args.artefacts))
    print(f"artefacts (MB): {sizes}, total {sum(sizes.values()):.2f} MB")


def cmd_pipeline(args: argparse.Namespace) -> None:
    """Offline steps in order: boundaries -> build -> features (AC-11)."""
    common = ["--raw", args.raw]
    main(
        [
            "boundaries",
            "--lgd",
            *common,
            "--processed",
            str(Path(args.processed) / "districts.parquet"),
            "--artefacts",
            args.artefacts,
        ]
        + (["--src", args.boundaries_src] if args.boundaries_src else [])
    )
    main(["build", *common, "--processed", args.processed] + (["--qc", args.qc] if args.qc else []))
    main(["features", "--processed", args.processed])
    main(["export", "--processed", args.processed, "--artefacts", args.artefacts])


def main(argv: list[str] | None = None) -> None:
    from hydrosense import config

    parser = argparse.ArgumentParser(prog="hydro", description="HydroSense data pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="download raw data into data/raw and record it")
    f.add_argument("target", choices=["boundaries", "wells", "imd", "assessments", "soil", "power"])
    f.add_argument("--raw", default=str(config.raw_dir()))
    f.add_argument("--manifest", default=str(config.MANIFEST))
    f.add_argument("--start", type=int, default=1994, help="first year")
    f.add_argument("--end", type=int, default=2025, help="last year")
    f.add_argument("--state", help="only this state (wells)")
    f.add_argument("--reverse", action="store_true", help="fetch districts in reverse order")
    f.set_defaults(func=cmd_fetch)

    p = sub.add_parser("boundaries", help="standardise the district boundary file (AC-03)")
    p.add_argument("--lgd", action="store_true", help="use the fetched LGD file and its columns")
    p.add_argument("--src", help="raw boundary file (GeoJSON, GeoJSON lines, shapefile, ...)")
    p.add_argument("--name-col")
    p.add_argument("--state-col")
    p.add_argument("--code-col", help="official district code column (LGD), optional")
    p.add_argument("--vintage", help="source and date of the boundaries")
    p.add_argument("--raw", default=str(config.raw_dir()))
    p.add_argument("--processed", default=str(config.processed_dir() / "districts.parquet"))
    p.add_argument("--artefacts", default="artefacts")
    p.add_argument("--tolerance", type=float, default=0.002, help="simplification, degrees")
    p.set_defaults(func=cmd_boundaries)

    b = sub.add_parser("build", help="raw -> processed tables and QC report (AC-02, AC-12)")
    b.add_argument("--only", choices=["climate", "wells", "trends", "assessments", "soil", "power"])
    b.add_argument("--raw", default=str(config.raw_dir()))
    b.add_argument("--processed", default=str(config.processed_dir()))
    b.add_argument("--qc", help="QC report path (default data/qc_report.json in the repo)")
    b.set_defaults(func=cmd_build)

    ft = sub.add_parser("features", help="processed tables -> features.parquet (AC-13)")
    ft.add_argument("--processed", default=str(config.processed_dir()))
    ft.set_defaults(func=cmd_features)

    tr = sub.add_parser("train", help="train the district model and write the registry (AC-18)")
    tr.add_argument("--processed", default=str(config.processed_dir()))
    tr.add_argument("--artefacts", default="artefacts")
    tr.add_argument("--reports", default="reports/evaluation")
    tr.add_argument(
        "--exclude-test",
        action="store_true",
        help="leave the test years out of the production model too",
    )
    tr.set_defaults(func=cmd_train)

    ev = sub.add_parser("evaluate", help="tune on validation, freeze, test once (spec 9)")
    ev.add_argument("stage", choices=["tune", "test", "field"])
    ev.add_argument("--processed", default=str(config.processed_dir()))
    ev.add_argument("--artefacts", default="artefacts")
    ev.add_argument("--reports", default="reports/evaluation")
    ev.set_defaults(func=cmd_evaluate)

    ex = sub.add_parser("export", help="processed tables -> app artefacts")
    ex.add_argument("--processed", default=str(config.processed_dir()))
    ex.add_argument("--artefacts", default="artefacts")
    ex.set_defaults(func=cmd_export)

    pl = sub.add_parser("pipeline", help="boundaries + build + features in one go (AC-11)")
    pl.add_argument("--raw", default=str(config.raw_dir()))
    pl.add_argument("--processed", default=str(config.processed_dir()))
    pl.add_argument("--artefacts", default="artefacts")
    pl.add_argument("--qc")
    pl.add_argument("--boundaries-src", help="override the LGD boundary file (fixtures)")
    pl.set_defaults(func=cmd_pipeline)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
