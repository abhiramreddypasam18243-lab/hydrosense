"""SoilGrids window reads: only the pilot box is fetched, values and georeferencing are kept."""

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

from hydrosense.pipeline import soil

HOMOLOSINE = "ESRI:54052"


def make_source(path):
    """A 1 km Homolosine raster covering south India, value = row * 1000 + col."""
    left, top = transform_bounds("EPSG:4326", HOMOLOSINE, 74, 10, 88, 22)[0], 2_500_000
    rows, cols = 1500, 1600
    data = (np.arange(rows)[:, None] * 1000 + np.arange(cols)[None, :]).astype("int32")
    profile = dict(
        driver="GTiff",
        height=rows,
        width=cols,
        count=1,
        dtype="int32",
        nodata=-32768,
        crs=HOMOLOSINE,
        transform=from_origin(left, top, 1000, 1000),
    )
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
    return data, profile


def test_layer_catalogue():
    names = {(lay.variable, lay.depth) for lay in soil.LAYERS}
    for var in ("wv0033", "wv1500", "sand", "silt", "clay"):
        for depth in ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm"):
            assert (var, depth) in names
    lay = next(x for x in soil.LAYERS if x.variable == "wv1500" and x.depth == "30-60cm")
    assert lay.url == (
        "https://files.isric.org/soilgrids/latest/data_aggregated/1000m/"
        "wv1500/wv1500_30-60cm_mean_1000.tif"
    )


def test_pilot_bbox_contains_both_states():
    west, south, east, north = soil.PILOT_BBOX
    # Andhra Pradesh and Telangana lie within about 76.7-84.8 E and 12.6-19.95 N.
    assert west <= 76.7 and east >= 84.8 and south <= 12.6 and north >= 19.95


def test_read_window_keeps_values_and_georeference(tmp_path):
    src = tmp_path / "src.tif"
    data, profile = make_source(src)
    out = tmp_path / "window.tif"
    soil.read_window(str(src), (78.0, 15.0, 80.0, 17.0), out)

    with rasterio.open(out) as w:
        assert w.crs.to_string() == rasterio.crs.CRS.from_user_input(HOMOLOSINE).to_string()
        bounds = transform_bounds(w.crs, "EPSG:4326", *w.bounds)
        assert bounds[0] <= 78.0 and bounds[1] <= 15.0 and bounds[2] >= 80.0 and bounds[3] >= 17.0
        assert w.width < profile["width"] and w.height < profile["height"]  # only a window
        # The window's top-left pixel must equal the same pixel in the source.
        col0 = round((w.transform.c - profile["transform"].c) / 1000)
        row0 = round((profile["transform"].f - w.transform.f) / 1000)
        assert w.read(1)[0, 0] == data[row0, col0]
        assert w.nodata == profile["nodata"]


def test_read_window_outside_source_fails(tmp_path):
    src = tmp_path / "src.tif"
    make_source(src)
    with pytest.raises(ValueError, match="outside"):
        soil.read_window(str(src), (120.0, 40.0, 121.0, 41.0), tmp_path / "w.tif")
