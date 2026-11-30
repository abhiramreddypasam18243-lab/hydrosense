"""AC-58: the field planner's clickable grid and turning a map click into coordinates."""

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from hydrosense.app import common
from hydrosense.pipeline import build


def test_grid_points_lie_inside_districts():
    d = gpd.GeoDataFrame(
        {"district_id": ["a"]}, geometry=[box(78.0, 17.0, 78.3, 17.3)], crs="EPSG:4326"
    )
    pts = build.field_points(d, step=0.1)
    # Grid lines at 78.0, 78.1, ... and 17.0, 17.1, ...: only 78.1/78.2 x 17.1/17.2 are strictly
    # inside the 0.3 deg square (points on the border are not "within").
    assert sorted(zip(pts.lat, pts.lon, strict=True)) == [
        (17.1, 78.1),
        (17.1, 78.2),
        (17.2, 78.1),
        (17.2, 78.2),
    ]
    assert set(pts.district_id) == {"a"}


POINTS = pd.DataFrame({"lat": [17.1, 17.2], "lon": [78.1, 78.2], "district_id": ["a", "a"]})


def test_selected_point_from_a_click():
    selection = {"points": [{"curve_number": 1, "point_index": 1}]}
    assert common.selected_point(selection, POINTS, curve=1) == (17.2, 78.2)


def test_no_click_or_a_click_on_another_layer_gives_nothing():
    assert common.selected_point({"points": []}, POINTS, curve=1) is None
    assert common.selected_point(None, POINTS, curve=1) is None
    other = {"points": [{"curve_number": 0, "point_index": 0}]}
    assert common.selected_point(other, POINTS, curve=1) is None
