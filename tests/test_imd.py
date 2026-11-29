"""IMD gridded rainfall and temperature: file layout, missing values, downloads (AC-01)."""

import numpy as np
import pytest

from hydrosense.pipeline import imd


def write_grid(path, kind, year, fill):
    g = imd.GRIDS[kind]
    days = imd.days_in_year(year)
    arr = np.full((days, g.nlat, g.nlon), fill, dtype="<f4")
    return arr, g, days


def test_days_in_year():
    assert imd.days_in_year(2024) == 366
    assert imd.days_in_year(2023) == 365
    assert imd.days_in_year(1900) == 365
    assert imd.days_in_year(2000) == 366


def test_grid_coordinates():
    rain = imd.GRIDS["rain"]
    assert rain.lats[0] == 6.5 and rain.lats[-1] == 38.5 and len(rain.lats) == 129
    assert rain.lons[0] == 66.5 and rain.lons[-1] == 100.0 and len(rain.lons) == 135
    tmax = imd.GRIDS["tmax"]
    assert tmax.lats[0] == 7.5 and tmax.lats[-1] == 37.5
    assert tmax.lons[0] == 67.5 and tmax.lons[-1] == 97.5


def test_read_rain_layout_and_missing(tmp_path):
    # IMD layout: each day is one record; within a day the first value is (6.5 N, 66.5 E), the
    # second (6.5 N, 66.75 E), ..., i.e. rows of longitude for each latitude, south to north.
    arr, g, days = write_grid(tmp_path, "rain", 2023, -999.0)
    lat_i, lon_i = 44, 48  # 17.5 N, 78.5 E (Hyderabad area)
    arr[0, lat_i, lon_i] = 12.5
    arr[364, lat_i, lon_i] = 3.0
    path = tmp_path / "2023.grd"
    arr.tofile(path)

    grid = imd.read_grid(path, "rain", 2023)
    assert grid.data.shape == (365, 129, 135)
    assert grid.lats[lat_i] == 17.5 and grid.lons[lon_i] == 78.5
    assert grid.data[0, lat_i, lon_i] == pytest.approx(12.5)
    assert grid.data[364, lat_i, lon_i] == pytest.approx(3.0)
    assert np.isnan(grid.data[1, lat_i, lon_i])  # -999 is missing (sea / outside India)
    assert np.isnan(grid.data).sum() == 365 * 129 * 135 - 2


def test_read_temperature_missing_is_99_9(tmp_path):
    arr, g, days = write_grid(tmp_path, "tmax", 2024, 99.9)
    arr[10, 10, 11] = 34.2  # 17.5 N, 78.5 E
    path = tmp_path / "2024.grd"
    arr.tofile(path)
    grid = imd.read_grid(path, "tmax", 2024)
    assert grid.data.shape == (366, 31, 31)
    assert grid.lats[10] == 17.5 and grid.lons[11] == 78.5
    assert grid.data[10, 10, 11] == pytest.approx(34.2)
    assert np.isnan(grid.data[0, 0, 0])


def test_read_rejects_wrong_size(tmp_path):
    path = tmp_path / "bad.grd"
    np.zeros(1000, dtype="<f4").tofile(path)
    with pytest.raises(ValueError, match="expected"):
        imd.read_grid(path, "rain", 2023)


def test_crop_to_bbox(tmp_path):
    arr, g, days = write_grid(tmp_path, "rain", 2023, 1.0)
    path = tmp_path / "2023.grd"
    arr.tofile(path)
    grid = imd.read_grid(path, "rain", 2023).crop(lat=(12.5, 20.0), lon=(76.5, 85.0))
    assert grid.lats[0] == 12.5 and grid.lats[-1] == 20.0
    assert grid.lons[0] == 76.5 and grid.lons[-1] == 85.0
    assert grid.data.shape == (365, 31, 35)


def test_download_posts_year_and_checks_size(tmp_path):
    seen = {}
    g = imd.GRIDS["tmin"]
    good = np.zeros(365 * g.nlat * g.nlon, dtype="<f4").tobytes()

    def post(url, form):
        seen.update(url=url, form=form)
        return good

    path = imd.download_year("tmin", 2023, tmp_path, post=post)
    assert seen["url"].endswith("/mintemp.php") and seen["form"] == {"mintemp": "2023"}
    assert path.read_bytes() == good

    def short(url, form):
        return b"<html>error</html>"

    with pytest.raises(ValueError, match="expected"):
        imd.download_year("tmin", 2022, tmp_path, post=short)
    assert not (tmp_path / "imd" / "tmin" / "2022.grd").exists()


@pytest.mark.network
def test_live_rain_file_orientation(tmp_path):
    # Layout check on a real file: sea and foreign cells are missing, Indian cities have data,
    # and the Kerala coast is much wetter than the Thar desert.
    path = imd.download_year("rain", 2023, tmp_path)
    grid = imd.read_grid(path, "rain", 2023)
    day0 = grid.data[0]

    def cell(lat, lon):
        return grid.lat_index(lat), grid.lon_index(lon)

    for lat, lon in [(15.0, 70.0), (15.0, 88.0), (30.0, 68.0)]:  # Arabian Sea, Bay, Pakistan
        assert np.isnan(day0[cell(lat, lon)])
    for lat, lon in [(17.5, 78.5), (10.0, 76.25), (28.5, 77.25), (27.0, 71.0)]:
        assert not np.isnan(day0[cell(lat, lon)])
    total = np.nansum(grid.data, axis=0)
    assert total[cell(10.0, 76.25)] > 3 * total[cell(27.0, 71.0)]  # Kochi vs Jaisalmer
