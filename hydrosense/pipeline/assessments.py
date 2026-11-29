"""CGWB Dynamic Ground Water Resources assessments: national compilation PDFs (spec section 4).

Links taken from https://cgwb.gov.in/ground-water-resource-assessment-0 on 2026-11-29. The tables
(stage of extraction and category per district) are parsed from these PDFs in step 3.
"""

from __future__ import annotations

from pathlib import Path

from hydrosense.pipeline.fetch import Source, download

_DOCS = "https://cgwb.gov.in/cgwbpnm/public/uploads/documents/"

# (assessment year, part) -> URL
COMPILATIONS: dict[tuple[int, str], str] = {
    (2004, "main"): _DOCS + "16872567131682691293file.pdf",
    (2009, "main"): _DOCS + "16872573081930471301file.pdf",
    (2011, "main"): _DOCS + "16872574352048276237file.pdf",
    (2013, "main"): _DOCS + "16872575211146322927file.pdf",
    (2017, "main"): _DOCS + "1687259373143689384file.pdf",
    (2020, "main"): _DOCS + "16872615581345047562file.pdf",
    (2020, "appendices"): _DOCS + "16872584842026310258file.pdf",
    (2022, "main"): _DOCS + "1686215995950835934file.pdf",
    (2022, "appendices"): _DOCS + "16872580801218253768file.pdf",
    (2023, "main"): _DOCS + "17056512151889452705file.pdf",
    (2024, "main"): _DOCS + "17387543101433268167file.pdf",
    (2025, "main"): "https://cgwb.gov.in/GWRA/GWRA_2025.pdf",
}

SOURCE = Source(
    dataset="cgwb-gwra-compilations",
    provider="Central Ground Water Board, National Compilation on Dynamic Ground Water Resources",
    url="https://cgwb.gov.in/ground-water-resource-assessment-0",
    licence="Government of India publication, free download; attribute CGWB (no licence stated)",
    variables="district stage of extraction (%) and category tables (PDF)",
    coverage="India; assessment years " + ", ".join(sorted({str(y) for y, _ in COMPILATIONS})),
)


def is_pdf(path: Path) -> bool:
    """PDF readers accept the %PDF- header anywhere in the first 1024 bytes (CGWB's 2025 file
    starts with a newline)."""
    with open(path, "rb") as fh:
        return b"%PDF-" in fh.read(1024)


def path_for(raw_dir: Path, year: int, part: str) -> Path:
    return raw_dir / "cgwb" / "gwra" / f"gwra_{year}_{part}.pdf"


def fetch_all(raw_dir: Path, log=print) -> list[Path]:
    paths = []
    for (year, part), url in sorted(COMPILATIONS.items()):
        path = download(url, path_for(raw_dir, year, part), timeout=600)
        if not is_pdf(path):
            path.unlink()
            raise ValueError(f"{url} did not return a PDF")
        log(f"GWRA {year} {part}: {path.stat().st_size / 1e6:.1f} MB")
        paths.append(path)
    return paths
