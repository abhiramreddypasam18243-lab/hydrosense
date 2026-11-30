"""Colour checks for AC-61: WCAG contrast and colour-vision-deficiency (CVD) simulation.

- Contrast ratio (WCAG 2.x): (L1 + 0.05) / (L2 + 0.05) from the relative luminance of sRGB
  colours; AA needs 4.5:1 for normal text and 3:1 for large text.
- CVD simulation: Machado, Oliveira and Fernandes (2009), Table 1, severity 1.0 (dichromacy),
  applied to linear RGB (the page with the matrices does not say; linear is assumed).
- Distinguishability: CIE76 colour difference (Euclidean distance in CIELAB, D65 white).
"""

from __future__ import annotations

import itertools
import math

AA_NORMAL = 4.5
AA_LARGE = 3.0
MIN_DELTA_E = 10.0  # *initial*: smallest CIE76 difference between two class colours

# https://www.inf.ufrgs.br/~oliveira/pubs_files/CVD_Simulation/CVD_Simulation.html (2026-11-30)
MACHADO_2009 = {
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritanopia": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    return tuple(int(c[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def relative_luminance(color: str) -> float:
    r, g, b = (_to_linear(c) for c in hex_to_rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def simulate(color: str, deficiency: str) -> tuple[float, float, float]:
    """The sRGB colour (0-1) a person with the given dichromacy would see."""
    lin = [_to_linear(c) for c in hex_to_rgb(color)]
    m = MACHADO_2009[deficiency]
    out = [sum(m[i][j] * lin[j] for j in range(3)) for i in range(3)]
    return tuple(_to_srgb(c) for c in out)


def _lab(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = (_to_linear(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.dist(_lab(a), _lab(b))


def min_difference(colors: list[str], deficiency: str | None = None) -> float:
    """Smallest CIE76 difference between any two colours, as seen with the deficiency."""
    seen = [hex_to_rgb(c) if deficiency is None else simulate(c, deficiency) for c in colors]
    return min(delta_e(a, b) for a, b in itertools.combinations(seen, 2))
