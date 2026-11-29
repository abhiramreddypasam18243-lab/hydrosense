"""AC-11: the offline pipeline runs end to end on a tiny region with no network.
AC-02: building twice from the same raw files gives byte-identical processed files."""

import gzip
import hashlib
import json
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from hydrosense import cli
from hydrosense.pipeline import imd

YEARS = (1991, 1992)


def write_grid(raw, kind, year, land_value):
    g = imd.GRIDS[kind]
    days = imd.days_in_year(year)
    arr = np.full((days, g.nlat, g.nlon), g.missing, dtype="<f4")
    lat = (g.lats >= 16.0) & (g.lats <= 18.5)
    lon = (g.lons >= 77.0) & (g.lons <= 80.0)
    arr[:, lat[:, None] & lon[None, :]] = land_value
    path = raw / "imd" / kind / f"{year}.grd"
    path.parent.mkdir(parents=True, exist_ok=True)
    arr.tofile(path)


def well_record(code, lat, lon, time_, depth):
    return {
        "stationCode": code,
        "latitude": lat,
        "longitude": lon,
        "dataTime": time_,
        "dataValue": depth,
        "dataAcquisitionMode": "Manual",
        "district": "X",
        "wellType": "Dug Well",
        "wellDepth": 20.0,
        "wellAquiferType": "Unconfined",
    }


def make_raw(tmp_path):
    raw = tmp_path / "raw"
    # Two Telangana districts side by side, in the LGD file's column names.
    bounds = gpd.GeoDataFrame(
        {"dtname": ["Alpha", "Beta"], "stname": ["TELANGANA", "TELANGANA"], "dist_lgd": [1, 2]},
        geometry=[box(78.0, 17.0, 78.5, 17.5), box(78.5, 17.0, 79.0, 17.5)],
        crs="EPSG:4326",
    )
    src = tmp_path / "districts.geojson"
    bounds.to_file(src, driver="GeoJSON")

    for year in YEARS:
        write_grid(raw, "rain", year, 2.0)
        write_grid(raw, "tmax", year, 32.0)
        write_grid(raw, "tmin", year, 21.0)

    # Three wells per district. May 1991 = d, Nov 1991 = d - 2 (monsoon rise), May 1992 = d + 1.
    wells = {"alpha": (78.25, [5.0, 6.0, 7.0]), "beta": (78.75, [10.0, 12.0, 14.0])}
    for name, (lon, depths) in wells.items():
        for month, stamp, shift in (
            ("1991-05", "1991-05-15T06:00:00", 0.0),
            ("1991-11", "1991-11-05T06:00:00", -2.0),
            ("1992-05", "1992-05-15T06:00:00", 1.0),
        ):
            recs = [
                well_record(f"{name}{i}", 17.25, lon, stamp, d + shift)
                for i, d in enumerate(depths)
            ]
            path = raw / "indiawris" / "gwl" / "telangana" / name / f"{month}.json.gz"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(json.dumps({"request": {}, "data": recs}).encode()))
    return raw, src


def run(tmp_path, raw, src, tag):
    processed = tmp_path / f"processed_{tag}"
    cli.main(
        [
            "pipeline",
            "--raw",
            str(raw),
            "--processed",
            str(processed),
            "--artefacts",
            str(tmp_path / f"artefacts_{tag}"),
            "--qc",
            str(tmp_path / f"qc_{tag}.json"),
            "--boundaries-src",
            str(src),
        ]
    )
    return processed


def hashes(folder):
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.parquet"))
    }


@pytest.mark.slow
def test_ac_11_and_ac_02_pipeline_end_to_end(tmp_path):
    raw, src = make_raw(tmp_path)
    start = time.time()
    first = run(tmp_path, raw, src, "a")
    assert time.time() - start < 300

    feats = pd.read_parquet(first / "features.parquet").set_index(["district_id", "season"])
    # Paired changes: Nov 1991 - May 1991 = -2 for every well; May 1992 - Nov 1991 = +3.
    assert feats.loc[("TG-alpha", "post"), "target_change_m"] == -2.0
    assert feats.loc[("TG-beta", "pre"), "target_change_m"] == 3.0
    # Rainfall: 2 mm every day, Jun-Oct 1991 = 153 days -> 306 mm.
    assert feats.loc[("TG-alpha", "post"), "window_rain_mm"] == pytest.approx(306.0)
    qc = json.loads((tmp_path / "qc_a.json").read_text("utf-8"))
    assert qc["wells"]["stations_placed"] == 6 and qc["wells"]["stations_outside"] == 0

    second = run(tmp_path, raw, src, "b")
    assert hashes(first) == hashes(second)
    assert len(hashes(first)) >= 6
