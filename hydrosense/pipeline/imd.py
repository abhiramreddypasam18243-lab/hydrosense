"""IMD gridded daily rainfall (0.25°) and temperature (1°) (spec section 4, verified 2026-11-29).

File layout (IMD binary): one record per day; within a day the values run west to east along
each latitude row, rows from south to north, as little-endian float32. Missing values are -999
for rainfall and 99.9 for temperature. Cite: Pai et al. (2014), Mausam 65(1), 1-18.
"""

from __future__ import annotations

import calendar
import os
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from hydrosense.pipeline.fetch import USER_AGENT, Source

BASE = "https://imdpune.gov.in/cmpg/Griddata/"


@dataclass(frozen=True)
class GridSpec:
    url: str
    field: str
    lat0: float
    lon0: float
    step: float
    nlat: int
    nlon: int
    missing: float

    @property
    def lats(self) -> np.ndarray:
        return np.round(self.lat0 + self.step * np.arange(self.nlat), 4)

    @property
    def lons(self) -> np.ndarray:
        return np.round(self.lon0 + self.step * np.arange(self.nlon), 4)


GRIDS = {
    "rain": GridSpec(BASE + "rainfall.php", "rain", 6.5, 66.5, 0.25, 129, 135, -999.0),
    "tmax": GridSpec(BASE + "maxtemp.php", "maxtemp", 7.5, 67.5, 1.0, 31, 31, 99.9),
    "tmin": GridSpec(BASE + "mintemp.php", "mintemp", 7.5, 67.5, 1.0, 31, 31, 99.9),
}

SOURCES = {
    "rain": Source(
        dataset="imd-rainfall-0.25",
        provider="India Meteorological Department, Pune (gridded data, Pai et al. 2014)",
        url=GRIDS["rain"].url,
        licence="Free download from IMD Pune; cite Pai et al. (2014) (terms on the IMD page)",
        variables="daily rainfall (mm), 0.25 degree grid",
        coverage="India",
    ),
    "tmax": Source(
        dataset="imd-tmax-1.0",
        provider="India Meteorological Department, Pune (gridded data)",
        url=GRIDS["tmax"].url,
        licence="Free download from IMD Pune; cite IMD (terms on the IMD page)",
        variables="daily maximum temperature (deg C), 1 degree grid",
        coverage="India",
    ),
    "tmin": Source(
        dataset="imd-tmin-1.0",
        provider="India Meteorological Department, Pune (gridded data)",
        url=GRIDS["tmin"].url,
        licence="Free download from IMD Pune; cite IMD (terms on the IMD page)",
        variables="daily minimum temperature (deg C), 1 degree grid",
        coverage="India",
    ),
}


def days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


@dataclass
class Grid:
    data: np.ndarray  # (day, lat, lon), NaN where missing
    lats: np.ndarray
    lons: np.ndarray
    year: int

    def lat_index(self, lat: float) -> int:
        return int(np.argmin(np.abs(self.lats - lat)))

    def lon_index(self, lon: float) -> int:
        return int(np.argmin(np.abs(self.lons - lon)))

    def crop(self, lat: tuple[float, float], lon: tuple[float, float]) -> Grid:
        li = (self.lats >= lat[0] - 1e-6) & (self.lats <= lat[1] + 1e-6)
        lo = (self.lons >= lon[0] - 1e-6) & (self.lons <= lon[1] + 1e-6)
        return Grid(self.data[:, li][:, :, lo], self.lats[li], self.lons[lo], self.year)


def expected_bytes(kind: str, year: int) -> int:
    g = GRIDS[kind]
    return days_in_year(year) * g.nlat * g.nlon * 4


def read_grid(path: Path, kind: str, year: int) -> Grid:
    g = GRIDS[kind]
    size = Path(path).stat().st_size
    if size != expected_bytes(kind, year):
        raise ValueError(f"{path}: {size} bytes, expected {expected_bytes(kind, year)}")
    data = np.fromfile(path, dtype="<f4").reshape(days_in_year(year), g.nlat, g.nlon)
    data = data.astype("float32")
    if g.missing < 0:
        data[data <= g.missing + 0.5] = np.nan
    else:
        data[data >= g.missing - 0.05] = np.nan
    return Grid(data, g.lats, g.lons, year)


def http_post_form(url: str, form: dict[str, str], timeout: int = 300) -> bytes:
    body = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def download_year(
    kind: str,
    year: int,
    raw_dir: Path,
    post: Callable[[str, dict[str, str]], bytes] = http_post_form,
) -> Path:
    """Download one year's binary file once; refuse anything that is not the expected size."""
    g = GRIDS[kind]
    dest = raw_dir / "imd" / kind / f"{year}.grd"
    if dest.exists():
        return dest
    content = post(g.url, {g.field: str(year)})
    if len(content) != expected_bytes(kind, year):
        raise ValueError(
            f"IMD {kind} {year}: got {len(content)} bytes, expected {expected_bytes(kind, year)}"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(content)
    os.replace(part, dest)
    return dest
