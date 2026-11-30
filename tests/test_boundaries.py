"""AC-03: one boundary file, unique district IDs, recorded vintage."""

import math

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from hydrosense.pipeline import boundaries as b

VINTAGE = "fixture-2026"


def raw_frame() -> gpd.GeoDataFrame:
    """Districts as a raw source file might give them (mixed case, one bad polygon)."""
    bowtie = Polygon([(80, 15), (81, 16), (81, 15), (80, 16)])  # self-intersecting
    return gpd.GeoDataFrame(
        {
            "dist": ["Hyderabad", "Rangareddy", "Krishna", "Krishna", "Kolar", "Twisted"],
            "st": ["TELANGANA", "Telangana", "Andhra Pradesh", "Telangana", "Karnataka", "AP"],
            "code": [507, 516, 745, 999, 555, 746],
        },
        geometry=[
            box(78, 17, 79, 18),
            box(79, 17, 80, 18),  # shares the x=79 edge with Hyderabad
            box(80, 16, 81, 17),
            box(77, 16, 78, 17),  # same name as an AP district, different state
            box(76, 13, 77, 14),  # Karnataka: outside the pilot, must be dropped
            bowtie,
        ],
        crs="EPSG:4326",
    )


def standard() -> gpd.GeoDataFrame:
    return b.standardise(
        raw_frame(), name_col="dist", state_col="st", code_col="code", vintage=VINTAGE
    )


def test_ac_03_only_pilot_states_kept():
    gdf = standard()
    assert set(gdf["state"]) == {"Andhra Pradesh", "Telangana"}
    assert "Kolar" not in set(gdf["name"])


def test_ac_03_district_ids_unique_across_states():
    gdf = standard()
    assert gdf["district_id"].is_unique
    krishna = gdf[gdf["name"] == "Krishna"].set_index("state")["district_id"]
    assert krishna["Andhra Pradesh"] == "AP-krishna"
    assert krishna["Telangana"] == "TG-krishna"


def test_ac_03_vintage_recorded_on_every_row():
    assert (standard()["boundary_vintage"] == VINTAGE).all()


def test_ac_03_columns_and_crs():
    gdf = standard()
    assert list(gdf.columns) == b.COLUMNS
    assert gdf.crs.to_epsg() == 4326


def test_ac_03_invalid_geometry_is_repaired():
    gdf = standard()
    assert gdf.geometry.is_valid.all()
    assert (gdf["area_km2"] > 0).all()


def test_ac_03_duplicate_id_is_an_error():
    raw = raw_frame()
    raw.loc[1, "dist"] = "Hyderabad"  # two Telangana districts with the same name
    with pytest.raises(ValueError, match="TG-hyderabad"):
        b.standardise(raw, name_col="dist", state_col="st", vintage=VINTAGE)


def test_ac_03_area_matches_spherical_formula():
    # Area of the cell 78-79 E, 17-18 N on a sphere of radius 6371.0088 km:
    # A = R^2 * d_lon * (sin(lat2) - sin(lat1)), about 11,790 km^2.
    r = 6371.0088
    expected = r**2 * math.radians(1) * (math.sin(math.radians(18)) - math.sin(math.radians(17)))
    gdf = standard().set_index("district_id")
    assert gdf.loc["TG-hyderabad", "area_km2"] == pytest.approx(expected, rel=0.01)


def test_slug():
    assert b.slug("Sri Potti Sriramulu Nellore") == "sri-potti-sriramulu-nellore"
    assert b.slug("Y.S.R. Kadapa") == "y-s-r-kadapa"
    assert b.slug("  Medchal–Malkajgiri ") == "medchal-malkajgiri"


def test_simplified_districts_keep_shared_borders():
    gdf = standard()
    simple = b.simplify_for_app(gdf, tolerance_deg=0.05)
    pair = simple[simple["name"].isin(["Hyderabad", "Rangareddy"])].geometry.to_list()
    # No overlap and no gap: the shared edge is simplified identically on both sides.
    assert pair[0].intersection(pair[1]).area == pytest.approx(0, abs=1e-12)
    assert pair[0].union(pair[1]).area == pytest.approx(pair[0].area + pair[1].area, rel=1e-9)
    assert pair[0].touches(pair[1])


def test_ac_03_lgd_code_carried_and_optional():
    gdf = standard().set_index("district_id")
    assert gdf.loc["TG-hyderabad", "lgd_code"] == 507
    no_code = b.standardise(raw_frame(), name_col="dist", state_col="st", vintage=VINTAGE)
    assert no_code["lgd_code"].isna().all()


def test_ac_03_repair_keeps_only_polygon_parts():
    # A square with a zero-width spike: make_valid returns a polygon plus a stray line.
    spiky = Polygon([(78, 17), (79, 17), (79, 18), (78, 18), (78, 17.5), (77.5, 17.5), (78, 17.5)])
    raw = gpd.GeoDataFrame({"dist": ["Spiky"], "st": ["Telangana"]}, geometry=[spiky], crs=4326)
    gdf = b.standardise(raw, name_col="dist", state_col="st", vintage=VINTAGE)
    assert gdf.geometry.iloc[0].geom_type in ("Polygon", "MultiPolygon")
    assert gdf.geometry.iloc[0].area == pytest.approx(1.0)


def test_hatch_lines_stay_inside_their_district():
    gdf = gpd.GeoDataFrame({"district_id": ["a"]}, geometry=[box(78.0, 17.0, 78.3, 17.3)])
    hatch = b.hatch_lines(gdf, spacing_deg=0.06)["a"]
    # Lines x + y = const every 0.06 deg; offsets 0.06 .. 0.54 cross the 0.3 deg square (9 lines).
    assert len(hatch) == 9
    for seg in hatch:
        for x, y in seg:
            assert 78.0 - 1e-9 <= x <= 78.3 + 1e-9 and 17.0 - 1e-9 <= y <= 17.3 + 1e-9
        (xa, ya), (xb, yb) = seg[0], seg[-1]
        assert xa - xb == pytest.approx(-(ya - yb), abs=2e-3)  # 45-degree diagonals
