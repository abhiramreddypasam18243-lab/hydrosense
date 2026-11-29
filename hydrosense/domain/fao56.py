"""FAO-56 reference evapotranspiration (Allen et al. 1998, chapters 3-4). Pure functions.

Equation numbers refer to FAO Irrigation and Drainage Paper 56. Units: temperature °C,
pressure and vapour pressure kPa, radiation MJ m-2 day-1, wind m/s at 2 m, ET0 mm/day.
"""

from __future__ import annotations

import math

SIGMA = 4.903e-9  # Stefan-Boltzmann constant, MJ K-4 m-2 day-1
ALBEDO = 0.23  # grass reference


def pressure(z: float) -> float:
    """Atmospheric pressure from elevation (eq. 7)."""
    return 101.3 * ((293 - 0.0065 * z) / 293) ** 5.26


def psychrometric(p: float) -> float:
    """Psychrometric constant gamma (eq. 8)."""
    return 0.000665 * p


def svp(t: float) -> float:
    """Saturation vapour pressure e°(T) (eq. 11)."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def slope_svp(t: float) -> float:
    """Slope of the saturation vapour pressure curve, Delta (eq. 13)."""
    return 4098 * svp(t) / (t + 237.3) ** 2


def es(tmax: float, tmin: float) -> float:
    """Mean saturation vapour pressure (eq. 12)."""
    return (svp(tmax) + svp(tmin)) / 2


def ea_from_rh_minmax(tmax: float, tmin: float, rh_max: float, rh_min: float) -> float:
    """Actual vapour pressure from RHmax and RHmin (eq. 17)."""
    return (svp(tmin) * rh_max / 100 + svp(tmax) * rh_min / 100) / 2


def ea_from_rh_mean(tmax: float, tmin: float, rh_mean: float) -> float:
    """Actual vapour pressure from mean relative humidity (eq. 19)."""
    return rh_mean / 100 * es(tmax, tmin)


def _sun(lat_deg: float, doy: int) -> tuple[float, float, float, float]:
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365)  # eq. 23
    delta = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)  # eq. 24
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta))))  # eq. 25
    return phi, dr, delta, ws


def extraterrestrial_radiation(lat_deg: float, doy: int) -> float:
    """Ra for a day (eq. 21)."""
    phi, dr, delta, ws = _sun(lat_deg, doy)
    return (
        24
        * 60
        / math.pi
        * 0.0820
        * dr
        * (ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws))
    )


def daylight_hours(lat_deg: float, doy: int) -> float:
    """N (eq. 34)."""
    return 24 / math.pi * _sun(lat_deg, doy)[3]


def rs_from_sunshine(n: float, big_n: float, ra: float, a: float = 0.25, b: float = 0.50) -> float:
    """Solar radiation from sunshine hours, Angstrom formula (eq. 35)."""
    return (a + b * n / big_n) * ra


def clear_sky_radiation(z: float, ra: float) -> float:
    """Rso (eq. 37)."""
    return (0.75 + 2e-5 * z) * ra


def net_longwave(tmax: float, tmin: float, ea: float, rs: float, rso: float) -> float:
    """Net outgoing longwave radiation Rnl (eq. 39); Rs/Rso is limited to 1."""
    ratio = min(rs / rso, 1.0) if rso > 0 else 1.0
    tk4 = ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
    return SIGMA * tk4 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * ratio - 0.35)


def net_radiation(rs: float, rnl: float) -> float:
    """Rn = Rns - Rnl (eqs. 38, 40)."""
    return (1 - ALBEDO) * rs - rnl


def wind_2m(uz: float, z: float) -> float:
    """Wind speed at 2 m from a measurement at height z (eq. 47)."""
    return uz * 4.87 / math.log(67.8 * z - 5.42)


def et0_penman_monteith(
    tmax: float,
    tmin: float,
    rs: float,
    u2: float,
    ea: float,
    lat_deg: float,
    doy: int,
    z: float,
    g: float = 0.0,
) -> float:
    """FAO Penman-Monteith grass reference ET0, daily (eq. 6); soil heat flux G = 0 for days."""
    tmean = (tmax + tmin) / 2
    delta = slope_svp(tmean)
    gamma = psychrometric(pressure(z))
    ra = extraterrestrial_radiation(lat_deg, doy)
    rn = net_radiation(rs, net_longwave(tmax, tmin, ea, rs, clear_sky_radiation(z, ra)))
    num = 0.408 * delta * (rn - g) + gamma * 900 / (tmean + 273) * u2 * (es(tmax, tmin) - ea)
    return num / (delta + gamma * (1 + 0.34 * u2))


def et0_hargreaves(tmax: float, tmin: float, ra: float) -> float:
    """Hargreaves ET0 (eq. 52) when only temperature is available; Ra converted to mm/day."""
    tmean = (tmax + tmin) / 2
    return 0.0023 * (tmean + 17.8) * math.sqrt(max(tmax - tmin, 0.0)) * 0.408 * ra


def _ok(*values: float) -> bool:
    return all(v is not None and not math.isnan(v) for v in values)


def et0_daily(day: dict, lat: float, doy: int, z: float) -> tuple[float, str]:
    """ET0 for one day of weather: Penman-Monteith when all inputs exist, else Hargreaves.

    ``day`` has tmax, tmin (°C), rh_mean (%), u2 (m/s) and rs (MJ m-2 day-1)."""
    tmax, tmin = day.get("tmax"), day.get("tmin")
    if not _ok(tmax, tmin):
        return math.nan, "none"
    rh, u2, rs = day.get("rh_mean"), day.get("u2"), day.get("rs")
    if _ok(rh, u2, rs):
        ea = ea_from_rh_mean(tmax, tmin, rh)
        return et0_penman_monteith(tmax, tmin, rs, u2, ea, lat, doy, z), "Penman-Monteith"
    return et0_hargreaves(tmax, tmin, extraterrestrial_radiation(lat, doy)), "Hargreaves"
