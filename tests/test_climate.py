"""Grid -> district aggregation, seasonal windows, anomalies, IMD categories (AC-04, AC-10)."""

import datetime as dt

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from hydrosense.pipeline import climate as c


def two_cell_case():
    lats = np.array([17.5])
    lons = np.array([78.5, 79.5])  # 1-degree cells: [78, 79] and [79, 80], 17-18 N
    district = gpd.GeoDataFrame(
        {"district_id": ["TG-half"]}, geometry=[box(78.5, 17.0, 79.5, 18.0)], crs="EPSG:4326"
    )
    return lats, lons, district


def test_ac_04_half_and_half_gives_15():
    lats, lons, district = two_cell_case()
    w = c.grid_weights(district, lats, lons, step=1.0)
    assert w.shape == (1, 2)
    assert w[0] == pytest.approx([0.5, 0.5], abs=1e-3)
    daily = np.array([[[10.0, 20.0]]])  # (day, lat, lon)
    out = c.district_daily(daily, w)
    assert out[0, 0] == pytest.approx(15.0, abs=0.01)


def test_ac_04_missing_cell_renormalises():
    lats, lons, district = two_cell_case()
    w = c.grid_weights(district, lats, lons, step=1.0)
    daily = np.array([[[10.0, np.nan]]])
    assert c.district_daily(daily, w)[0, 0] == pytest.approx(10.0)
    all_missing = np.array([[[np.nan, np.nan]]])
    assert np.isnan(c.district_daily(all_missing, w)[0, 0])


def test_weights_are_area_weighted_not_cell_counts():
    # A district covering 3/4 of cell A and 1/4 of cell B (same latitude, so equal cell areas).
    lats, lons, _ = two_cell_case()
    d = gpd.GeoDataFrame({"district_id": ["x"]}, geometry=[box(78.25, 17, 79.25, 18)], crs=4326)
    w = c.grid_weights(d, lats, lons, step=1.0)
    assert w[0] == pytest.approx([0.75, 0.25], abs=1e-3)


def test_window_sums_follow_water_years():
    days = pd.date_range("2015-06-01", "2016-05-31", freq="D")
    daily = pd.DataFrame({"TG-a": 1.0}, index=days)  # 1 mm every day
    out = c.window_totals(daily, how="sum").set_index(["district_id", "water_year", "window"])
    # Jun-Oct 2015 = 30+31+31+30+31 = 153 days; Nov 2015-Apr 2016 = 30+31+31+29+31+30 = 182.
    assert out.loc[("TG-a", 2015, "monsoon"), "value"] == 153.0
    assert out.loc[("TG-a", 2015, "rabi"), "value"] == 182.0


def test_incomplete_window_is_missing():
    days = pd.date_range("2015-06-01", "2015-09-30", freq="D")  # October missing
    daily = pd.DataFrame({"TG-a": 1.0}, index=days)
    out = c.window_totals(daily, how="sum")
    row = out[(out.water_year == 2015) & (out.window == "monsoon")]
    assert row.empty or row["value"].isna().all()


def test_anomaly_against_base_period_normal():
    df = pd.DataFrame(
        {
            "district_id": "TG-a",
            "water_year": [1991, 1992, 1993, 2015],
            "window": "monsoon",
            "value": [800.0, 1000.0, 1200.0, 750.0],
        }
    )
    out = c.add_anomalies(df, base=(1991, 1993)).set_index("water_year")
    assert out.loc[2015, "normal"] == 1000.0
    assert out.loc[2015, "anomaly_pct"] == pytest.approx(-25.0)
    assert out.loc[2015, "imd_category"] == "Deficient"


@pytest.mark.parametrize(
    "anomaly,category",
    [
        (-19.4, "Normal"),
        (-19.6, "Deficient"),  # rounds to -20
        (19.0, "Normal"),
        (20.0, "Excess"),
        (59.0, "Excess"),
        (60.0, "Large excess"),
        (-59.0, "Deficient"),
        (-60.0, "Large deficient"),
        (-99.0, "Large deficient"),
        (-100.0, "No rain"),
    ],
)
def test_ac_10_imd_categories(anomaly, category):
    assert c.imd_category(anomaly) == category


def test_window_dates():
    assert c.window_dates(2015, "monsoon") == (dt.date(2015, 6, 1), dt.date(2015, 10, 31))
    assert c.window_dates(2015, "rabi") == (dt.date(2015, 11, 1), dt.date(2016, 4, 30))
