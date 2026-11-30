"""`hydro build`: raw files -> processed tables and a QC report (spec section 6, AC-02, AC-12)."""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from hydrosense.pipeline import aggregate, climate, imd, wells
from hydrosense.pipeline.soil import PILOT_BBOX

GRID_KINDS = {"rain": "sum", "tmax": "mean", "tmin": "mean"}


def _years(raw_dir: Path, kind: str) -> list[int]:
    return sorted(int(p.stem) for p in (raw_dir / "imd" / kind).glob("*.grd"))


def district_daily_series(raw_dir: Path, districts: gpd.GeoDataFrame, kind: str) -> pd.DataFrame:
    """Daily area-weighted district values for every downloaded year (dates x district_id)."""
    west, south, east, north = PILOT_BBOX
    margin = imd.GRIDS[kind].step
    frames, weights = [], None
    for year in _years(raw_dir, kind):
        grid = imd.read_grid(raw_dir / "imd" / kind / f"{year}.grd", kind, year)
        grid = grid.crop(lat=(south - margin, north + margin), lon=(west - margin, east + margin))
        if weights is None:
            weights = climate.grid_weights(districts, grid.lats, grid.lons, imd.GRIDS[kind].step)
        values = climate.district_daily(grid.data, weights)
        dates = pd.date_range(f"{year}-01-01", periods=values.shape[0], freq="D")
        frames.append(pd.DataFrame(values, index=dates, columns=districts["district_id"]))
    return pd.concat(frames).sort_index()


def build_climate(raw_dir: Path, districts: gpd.GeoDataFrame, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seasonal, daily_all = [], {}
    for kind, how in GRID_KINDS.items():
        daily = district_daily_series(raw_dir, districts, kind)
        daily_all[kind] = daily
        totals = climate.window_totals(daily, how=how)
        if kind == "rain":
            totals = climate.add_anomalies(totals)
        else:
            normals = (
                totals[totals["water_year"].between(*climate.BASE_PERIOD)]
                .groupby(["district_id", "window"])["value"]
                .mean()
                .rename("normal")
                .reset_index()
            )
            totals = totals.merge(normals, on=["district_id", "window"], how="left")
            totals["anomaly_c"] = totals["value"] - totals["normal"]
        seasonal.append(totals.assign(variable=kind))
    table = pd.concat(seasonal, ignore_index=True)
    table.to_parquet(out_dir / "climate_district_window.parquet", index=False)
    long = (
        pd.concat(
            {
                k: v.rename_axis("date").reset_index().melt("date", var_name="district_id")
                for k, v in daily_all.items()
            },
            names=["variable"],
        )
        .reset_index(level=0)
        .reset_index(drop=True)
    )
    long.to_parquet(out_dir / "climate_district_daily.parquet", index=False)
    return {
        "climate_years": [int(table["water_year"].min()), int(table["water_year"].max())],
        "climate_rows": int(len(table)),
        "districts_without_rain": int(
            table[(table.variable == "rain")].groupby("district_id")["value"].count().eq(0).sum()
        ),
    }


def build_wells(raw_dir: Path, districts: gpd.GeoDataFrame, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    readings = wells.load_raw_dir(raw_dir / "indiawris" / "gwl")
    monthly = wells.monthly(readings)
    placed, placement = wells.assign_districts(monthly, districts)
    flagged = wells.flag_outliers(placed)
    flagged.to_parquet(out_dir / "wells_monthly.parquet", index=False)
    levels = aggregate.district_levels(flagged)
    levels.to_parquet(out_dir / "district_season_gw.parquet", index=False)
    changes = aggregate.paired_changes(flagged)
    changes.to_parquet(out_dir / "gw_changes.parquet", index=False)
    with_target = changes.dropna(subset=["paired_change_m"])
    per_season = with_target.groupby("season")["district_id"].count().to_dict()
    return {
        "readings": int(len(readings)),
        "readings_by_mode": {k: int(v) for k, v in readings["mode"].value_counts().items()},
        "well_months": int(len(monthly)),
        **placement,
        "flagged_outliers": int(flagged["outlier"].sum()),
        "district_seasons_with_level": int(len(levels)),
        "change_rows": int(len(changes)),
        "change_rows_with_target": int(len(with_target)),
        "targets_by_season": {k: int(v) for k, v in per_season.items()},
        "districts_with_any_target": int(with_target["district_id"].nunique()),
        "districts_total": int(len(districts)),
    }


def build_assessments(
    raw_dir: Path, districts: gpd.GeoDataFrame, out_dir: Path, crosswalk: pd.DataFrame
) -> dict:
    """District stage of extraction from every readable assessment PDF (D-17, AC-09).

    Years whose districts match the current boundaries get a district_id; older years (undivided
    or pre-2022 districts) are kept with district_id empty, for reference only."""
    from hydrosense.pipeline import assessments

    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for (year, part), _url in sorted(assessments.COMPILATIONS.items()):
        path = assessments.path_for(raw_dir, year, part)
        if part != "main" or not path.exists():
            continue
        df = assessments.parse_pdf(path, year)
        if not df.empty:
            frames.append(df)
    if not frames:
        return {"years_parsed": []}
    table = pd.concat(frames, ignore_index=True)
    names = table[["state", "district_name"]]
    matched, _ = assessments.match_districts(
        names, districts[["district_id", "name", "state"]], crosswalk
    )
    table["district_id"] = matched["district_id"].to_numpy()
    counts = table.groupby("year")["district_id"].apply(lambda s: s.notna().sum())
    # A year uses the current districts when nearly all its names match (>= 90%).
    current_years = [int(y) for y, n in counts.items() if n >= 0.9 * len(districts)]
    table.loc[~table["year"].isin(current_years), "district_id"] = None
    table["derived_category"] = [
        assessments.derived_category(s) if pd.notna(s) else None for s in table["soe_pct"]
    ]
    table.to_parquet(out_dir / "gwra_district.parquet", index=False)

    # Annexure III-B unit counts for the years that use the current districts (D-17).
    unit_frames = []
    for year in current_years:
        path = assessments.path_for(raw_dir, year, "main")
        units = assessments.parse_unit_pdf(path, year)
        if not units.empty:
            unit_frames.append(units)
    units_rows, units_inconsistent = 0, 0
    if unit_frames:
        units = pd.concat(unit_frames, ignore_index=True)
        m_units, _ = assessments.match_districts(
            units[["state", "district_name"]],
            districts[["district_id", "name", "state"]],
            crosswalk,
        )
        units["district_id"] = m_units["district_id"].to_numpy()
        units.to_parquet(out_dir / "gwra_units.parquet", index=False)
        units_rows, units_inconsistent = len(units), int((~units["consistent"]).sum())
    unmatched = sorted(
        {
            (s, n)
            for s, n, y, i in zip(
                table.state, table.district_name, table.year, table.district_id, strict=True
            )
            if y in current_years and i is None
        }
    )
    return {
        "years_parsed": sorted(int(y) for y in table["year"].unique()),
        "years_matching_current_districts": current_years,
        "rows": int(len(table)),
        "rows_inconsistent": int((~table["consistent"]).sum()),
        "unit_count_rows": int(units_rows),
        "unit_count_rows_inconsistent": units_inconsistent,
        "unmatched_names_in_current_years": [list(u) for u in unmatched],
    }


def build_trends(out_dir: Path) -> dict:
    """Regional Kendall trends per district and season from the processed well table (D-20)."""
    from hydrosense.pipeline import trends

    table = trends.trend_table(pd.read_parquet(out_dir / "wells_monthly.parquet"))
    table.to_parquet(out_dir / "trends.parquet", index=False)
    labels = table.groupby(["season", "label"]).size()
    return {f"{s}: {lab}": int(n) for (s, lab), n in labels.items()}


EXPORT_TABLES = {
    "district_season_gw.parquet": "history_levels.parquet",
    "trends.parquet": "trends.parquet",
}


def field_points(districts: gpd.GeoDataFrame, step: float = 0.1) -> pd.DataFrame:
    """A regular grid of clickable points inside the districts, for picking a field on the map
    (Streamlit reports clicks on plotted points, not on empty map positions)."""
    d = districts.to_crs("EPSG:4326")
    x0, y0, x1, y1 = d.total_bounds
    lons = np.round(np.arange(np.floor(x0 / step) * step, x1 + step, step), 4)
    lats = np.round(np.arange(np.floor(y0 / step) * step, y1 + step, step), 4)
    lon, lat = np.meshgrid(lons, lats)
    pts = gpd.GeoDataFrame(
        {"lat": lat.ravel(), "lon": lon.ravel()},
        geometry=gpd.points_from_xy(lon.ravel(), lat.ravel()),
        crs="EPSG:4326",
    )
    inside = gpd.sjoin(pts, d[["district_id", "geometry"]], predicate="within", how="inner")
    out = inside[["lat", "lon", "district_id"]].sort_values(["lat", "lon"])
    return out.drop_duplicates(["lat", "lon"]).reset_index(drop=True)


def export_history(processed: Path, artefacts: Path) -> dict:
    """Copy the small history tables the app reads into artefacts/ (spec section 6)."""
    artefacts.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for src, dst in EXPORT_TABLES.items():
        pd.read_parquet(processed / src).to_parquet(artefacts / dst, index=False)
    if (processed / "districts.parquet").exists():  # map pattern for "insufficient data"
        from hydrosense.pipeline import boundaries

        districts = gpd.read_parquet(processed / "districts.parquet")
        hatch = boundaries.hatch_lines(districts)
        (artefacts / "district_hatch.json").write_text(json.dumps(hatch), encoding="utf-8")
        field_points(districts).to_parquet(artefacts / "field_points.parquet", index=False)
        # Drawing only (AC-65): 0.01 deg (about 1 km) is under a pixel at the map's scale; field
        # lookups keep the full boundaries in districts.geojson.
        boundaries.write_app_geojson(
            boundaries.simplify_for_app(districts, 0.01),
            artefacts / "districts_display.geojson",
            precision=3,
        )
    for optional in ("soil_grid.parquet", "power_climatology.parquet"):  # field planner (step 6)
        if (processed / optional).exists():
            pd.read_parquet(processed / optional).to_parquet(artefacts / optional, index=False)
    rain = pd.read_parquet(processed / "climate_district_window.parquet")
    rain = rain[rain["variable"] == "rain"][
        ["district_id", "water_year", "window", "value", "normal", "anomaly_pct", "imd_category"]
    ]
    rain.to_parquet(artefacts / "history_rain.parquet", index=False)
    gwra_path = processed / "gwra_district.parquet"
    if gwra_path.exists():
        gwra = pd.read_parquet(gwra_path).dropna(subset=["district_id"])
        official = gwra[
            ["district_id", "year", "soe_pct", "derived_category", "extraction", "resource"]
        ]
        units_path = processed / "gwra_units.parquet"
        if units_path.exists():
            units = pd.read_parquet(units_path).dropna(subset=["district_id"])
            units = units[units["consistent"]]  # a row that fails its own check is left blank
            cols = [
                "district_id",
                "year",
                "total_units",
                "safe",
                "semi_critical",
                "critical",
                "over_exploited",
                "saline",
                "share_critical_oe",
            ]
            official = official.merge(units[cols], on=["district_id", "year"], how="left")
        official.to_parquet(artefacts / "official_soe.parquet", index=False)
    model_dir = processed / "model"
    if (model_dir / "registry.json").exists():
        sizes_note = export_predictions(processed, artefacts)
        sizes.update(sizes_note)
    for f in sorted(p for p in artefacts.rglob("*") if p.is_file()):
        sizes[f.relative_to(artefacts).as_posix()] = round(f.stat().st_size / 1e6, 3)
    return sizes


def export_predictions(processed: Path, artefacts: Path) -> dict:
    """Next-season predictions under the three rainfall scenarios (AC-22)."""
    import json as _json

    from hydrosense.models import district, forecast

    model = district.load(processed / "model")
    districts = gpd.read_parquet(processed / "districts.parquet")
    points = districts.to_crs("EPSG:4326").geometry.representative_point()
    centroids = pd.DataFrame(
        {
            "district_id": districts["district_id"],
            "lat": points.y.round(4),
            "lon": points.x.round(4),
        }
    )
    levels = pd.read_parquet(processed / "district_season_gw.parquet")
    changes = pd.read_parquet(processed / "gw_changes.parquet")
    windows = pd.read_parquet(processed / "climate_district_window.parquet")
    out = forecast.forecast(model, levels, changes, windows, centroids)
    entry = _json.loads((processed / "model" / "registry.json").read_text("utf-8"))
    out["model_version"] = entry["version"]
    out.to_parquet(artefacts / "predictions.parquet", index=False)
    # On-demand scenarios in the app (spec 8): the next-season feature rows before the scenario
    # is applied, and the base-period changes the stress class is measured against.
    rows, _ = forecast.scenario_rows(levels, changes, windows, centroids)
    rows.to_parquet(artefacts / "scenario_rows.parquet", index=False)
    centroids.to_parquet(artefacts / "district_points.parquet", index=False)  # scenario field
    forecast.base_changes(changes).to_parquet(
        artefacts / "scenario_base_changes.parquet", index=False
    )
    return {}


def write_qc(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=_jsonable) + "\n", "utf-8")


def _jsonable(x):
    if isinstance(x, np.generic):
        return x.item()
    raise TypeError(type(x))
