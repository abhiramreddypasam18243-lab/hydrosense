"""Well readings: parsing, monthly reduction, district assignment, outliers (AC-05, AC-06)."""

import gzip
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from hydrosense.pipeline import wells as w


def raw(code, time, value, mode="Manual", lat=17.5, lon=78.5, district="MEDAK"):
    return {
        "stationCode": code,
        "latitude": lat,
        "longitude": lon,
        "dataTime": time,
        "dataValue": value,
        "dataAcquisitionMode": mode,
        "district": district,
        "wellType": "Dug Well",
        "wellDepth": 15.0,
        "wellAquiferType": "Unconfined",
    }


def test_parse_drops_missing_values_and_duplicates():
    recs = [
        raw("A", "2015-05-15T06:00:00", 10.0),
        raw("A", "2015-05-15T06:00:00", 10.0),  # same reading fetched under two district names
        raw("B", "2015-05-15T06:00:00", None),
        raw("C", "2015-05-15T06:00:00", "n/a"),
    ]
    df = w.parse_records(recs)
    assert list(df["station_code"]) == ["A"]
    assert df.loc[0, "depth_m"] == 10.0
    assert df.loc[0, "time"] == pd.Timestamp("2015-05-15 06:00")


def test_telemetric_depths_are_converted_to_positive_below_ground():
    recs = [
        raw("T", "2023-05-01T00:00:00", -7.3, mode="Telemetric"),
        raw("M", "2023-05-15T06:00:00", 4.5, mode="Manual"),
    ]
    df = w.parse_records(recs).set_index("station_code")
    assert df.loc["T", "depth_m"] == 7.3
    assert df.loc["M", "depth_m"] == 4.5


def test_load_raw_dir_reads_all_windows(tmp_path):
    for name, recs in {
        "a/x/2015-05.json.gz": [raw("A", "2015-05-15T06:00:00", 10.0)],
        "a/y/2015-05.json.gz": [
            raw("A", "2015-05-15T06:00:00", 10.0),
            raw("B", "2015-05-15T06:00:00", 4.0),
        ],
    }.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(gzip.compress(json.dumps({"request": {}, "data": recs}).encode()))
    df = w.load_raw_dir(tmp_path)
    assert sorted(df["station_code"]) == ["A", "B"]  # duplicate across files removed


def test_monthly_reduction_takes_median_of_telemetry():
    # Telemetry arrives negative (API convention); after the sign flip: 10, 11, 30, 12, 13 m.
    recs = [
        raw("T", f"2023-05-{d:02d}T00:00:00", v, mode="Telemetric")
        for d, v in [(1, -10.0), (2, -11.0), (3, -30.0), (4, -12.0), (5, -13.0)]
    ]
    recs.append(raw("M", "2023-05-15T06:00:00", 7.5))
    monthly = w.monthly(w.parse_records(recs)).set_index("station_code")
    assert monthly.loc["T", "depth_m"] == 12.0  # median of 10, 11, 30, 12, 13
    assert monthly.loc["T", "n_raw"] == 5
    assert monthly.loc["T", "mode"] == "Telemetric"
    assert monthly.loc["M", "depth_m"] == 7.5
    assert (monthly["month"] == 5).all() and (monthly["year"] == 2023).all()


def test_ac_05_wells_assigned_by_coordinates_and_outside_dropped():
    districts = gpd.GeoDataFrame(
        {"district_id": ["TG-a", "AP-b"]},
        geometry=[box(78, 17, 79, 18), box(79, 17, 80, 18)],
        crs="EPSG:4326",
    )
    recs = [
        raw("IN_A", "2015-05-15T06:00:00", 5.0, lat=17.5, lon=78.5, district="ANANTAPUR"),
        raw("IN_B", "2015-05-15T06:00:00", 6.0, lat=17.5, lon=79.5),
        raw("MAHA", "2015-05-15T06:00:00", 2.4, lat=19.55, lon=75.11, district="ANANTAPUR"),
        raw("ZERO", "2015-05-15T06:00:00", 3.0, lat=0.0, lon=0.0),
    ]
    monthly = w.monthly(w.parse_records(recs))
    placed, report = w.assign_districts(monthly, districts)
    assert dict(zip(placed["station_code"], placed["district_id"], strict=True)) == {
        "IN_A": "TG-a",  # labelled Anantapur by the API, but its coordinates say otherwise
        "IN_B": "AP-b",
    }
    assert report == {"stations_in": 4, "stations_placed": 2, "stations_outside": 2}


def test_ac_06_outlier_more_than_5_mad_is_flagged():
    # Well X: depths 10, 11, 12, 13, 14, 60. Median 12.5; absolute deviations 2.5, 1.5, 0.5,
    # 0.5, 1.5, 47.5 -> MAD 1.5; 5 MAD = 7.5, so only 60 (47.5 away) is an outlier.
    depths = [10.0, 11.0, 12.0, 13.0, 14.0, 60.0]
    df = pd.DataFrame(
        {"station_code": "X", "year": range(2010, 2016), "month": 5, "depth_m": depths}
    )
    out = w.flag_outliers(df)
    assert list(out["outlier"]) == [False] * 5 + [True]


def test_ac_06_constant_well_does_not_flag_small_changes():
    # MAD is 0 for a well that repeats one value; a floor of 0.1 m keeps 5 MAD at 0.5 m.
    df = pd.DataFrame(
        {
            "station_code": "Y",
            "year": range(2010, 2016),
            "month": 5,
            "depth_m": [5.0, 5.0, 5.0, 5.0, 5.3, 9.0],
        }
    )
    out = w.flag_outliers(df)
    assert list(out["outlier"]) == [False, False, False, False, False, True]


def test_physically_impossible_depths_flagged_even_in_short_series():
    df = pd.DataFrame(
        {
            "station_code": ["P", "P", "Q"],
            "year": [2010, 2011, 2010],
            "month": 5,
            "depth_m": [-286.2, 6.0, 250.0],
        }
    )
    assert list(w.flag_outliers(df)["outlier"]) == [True, False, True]


def test_ac_06_short_series_not_judged():
    df = pd.DataFrame(
        {"station_code": "Z", "year": [2010, 2011], "month": 5, "depth_m": [1.0, 50.0]}
    )
    assert not w.flag_outliers(df)["outlier"].any()


def test_season_mapping():
    assert w.water_year_season(2015, 11) == (2015, "post")
    assert w.water_year_season(2016, 5) == (2015, "pre")
    assert w.water_year_season(2016, 1) == (2015, "jan")
    assert w.water_year_season(2015, 8) == (2015, "aug")
    with pytest.raises(ValueError):
        w.water_year_season(2015, 3)
    assert np.isnan(np.nan)  # keep numpy import used
