"""CGWB Dynamic Ground Water Resources assessments: national compilation PDFs (spec section 4).

Links taken from https://cgwb.gov.in/ground-water-resource-assessment-0 on 2026-11-29. The tables
(stage of extraction and category per district) are parsed from these PDFs in step 3.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from hydrosense.pipeline.boundaries import slug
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


PILOT_STATE_HEADINGS = {"ANDHRA PRADESH": "Andhra Pradesh", "TELANGANA": "Telangana"}
SOE_TOLERANCE = 0.6  # percentage points: the printed SoE is rounded to 2 decimals
MIN_CONSISTENT_SHARE = 0.8


def numeric(cell) -> float | None:
    if cell is None:
        return None
    text = str(cell).replace(",", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def district_rows(table: list[list]) -> list[tuple[int, str, list[float | None]]]:
    """Rows that start with a serial number and a district name; numbers keep their positions."""
    out = []
    for row in table:
        if not row or len(row) < 4:
            continue
        sno, name = str(row[0] or "").strip(), str(row[1] or "").replace("\n", " ").strip()
        if not sno.isdigit() or not any(ch.isalpha() for ch in name):
            continue
        if name.lower().startswith("total"):
            continue
        out.append((int(sno), " ".join(name.split()), [numeric(c) for c in row[2:]]))
    return out


def soe_columns(rows: list[tuple[int, str, list[float | None]]]) -> tuple[int, int]:
    """Find (extraction, resource) columns: the pair whose ratio x 100 reproduces the printed
    stage of extraction (the last number) for the most rows."""
    width = min(len(r[2]) for r in rows)
    best, best_hits = None, -1
    for i in range(width - 1):
        for j in range(width - 1):
            if i == j:
                continue
            hits = 0
            for _, _, nums in rows:
                ext, res, soe = nums[i], nums[j], nums[width - 1]
                if ext is not None and res and soe is not None:
                    hits += abs(ext / res * 100 - soe) <= SOE_TOLERANCE
            if hits > best_hits:
                best, best_hits = (i, j), hits
    if best is None or best_hits < MIN_CONSISTENT_SHARE * len(rows):
        raise ValueError(f"no column pair reproduces the stage of extraction ({best_hits} rows)")
    return best


def parse_table(table: list[list], state: str, year: int) -> pd.DataFrame:
    rows = district_rows(table)
    i_ext, i_res = soe_columns(rows)
    records = []
    for sno, name, nums in rows:
        soe, ext, res = nums[len(nums) - 1], nums[i_ext], nums[i_res]
        consistent = bool(
            soe is not None
            and ext is not None
            and res
            and abs(ext / res * 100 - soe) <= SOE_TOLERANCE
        )
        records.append(
            {
                "year": year,
                "state": state,
                "s_no": sno,
                "district_name": name,
                "soe_pct": soe,
                "extraction": ext,
                "resource": res,
                "consistent": consistent,
            }
        )
    return pd.DataFrame(records)


UNIT_COLUMNS = ["safe", "semi_critical", "critical", "over_exploited", "saline"]


def parse_unit_table(table: list[list], state: str, year: int) -> pd.DataFrame:
    """Annexure III-B: number of assessment units (mandals) per category for each district.

    Layout after the name: total, then (number, %) for Safe, Semi-critical, Critical,
    Over-exploited, Saline; blank cells are 0. Each row is checked: whole numbers that add up to
    the total. A table where most rows fail (for example volumes) is rejected."""
    rows = district_rows(table)
    records = []
    for sno, name, nums in rows:
        if len(nums) < 11:
            continue
        vals = [0.0 if v is None else v for v in nums[:11]]
        total, counts = vals[0], vals[1::2][: len(UNIT_COLUMNS)]
        whole = all(float(c).is_integer() for c in [total, *counts])
        consistent = bool(whole and total > 0 and abs(sum(counts) - total) < 1e-9)
        rec = {
            "year": year,
            "state": state,
            "s_no": sno,
            "district_name": name,
            "total_units": int(total) if whole else total,
            "consistent": consistent,
        }
        rec.update({c: int(n) if whole else n for c, n in zip(UNIT_COLUMNS, counts, strict=True)})
        rec["share_critical_oe"] = (
            (rec["critical"] + rec["over_exploited"]) / total if total else None
        )
        records.append(rec)
    df = pd.DataFrame(records)
    if df.empty or df["consistent"].mean() < MIN_CONSISTENT_SHARE:
        raise ValueError("not a unit-count table (counts are not whole numbers adding to totals)")
    return df


def parse_unit_pdf(pdf_path: Path, year: int) -> pd.DataFrame:
    """All Annexure III-B rows for the pilot states in one assessment PDF."""
    import pdfplumber

    frames = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, state in find_table_pages(pdf_path, must=("Safe", "District", "Total")):
            for table in pdf.pages[page_no].extract_tables():
                if len(district_rows(table)) < 3:
                    continue
                try:
                    frames.append(parse_unit_table(table, state, year).assign(page=page_no + 1))
                except ValueError:
                    continue
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(subset=["state", "district_name"], keep="first")


def derived_category(soe_pct: float) -> str:
    """CGWB's assessment-unit thresholds applied to a district's SoE (labelled derived, D-17)."""
    if soe_pct <= 70:
        return "Safe"
    if soe_pct <= 90:
        return "Semi-critical"
    if soe_pct <= 100:
        return "Critical"
    return "Over-exploited"


def match_districts(
    names: pd.DataFrame, districts: pd.DataFrame, crosswalk: pd.DataFrame
) -> tuple[pd.DataFrame, list[tuple[str, str]]]:
    """Map (state, district_name) to district_id: exact slug match, else the crosswalk."""
    by_slug = {(r.state, slug(r.name)): r.district_id for r in districts.itertuples()}
    by_cross = {(r.state, r.source_name): r.district_id for r in crosswalk.itertuples()}
    ids = []
    for r in names.itertuples():
        ids.append(
            by_slug.get((r.state, slug(r.district_name)))
            or by_cross.get((r.state, r.district_name))
        )
    out = names.assign(district_id=pd.Series(ids, index=names.index, dtype=object))
    unmatched = sorted(
        {(s, n) for s, n, i in zip(out.state, out.district_name, ids, strict=True) if i is None}
    )
    return out, unmatched


def find_table_pages(
    pdf_path: Path, must: tuple[str, ...] = ("Stage", "District")
) -> list[tuple[int, str]]:
    """Pages with a district SoE table for a pilot state (fast text scan with pypdfium2)."""
    import pypdfium2

    pages = []
    pdf = pypdfium2.PdfDocument(str(pdf_path))
    try:
        for i in range(len(pdf)):
            text = pdf[i].get_textpage().get_text_range()
            if not all(word.upper() in text.upper() for word in must):
                continue
            upper = text.upper()
            states = [s for heading, s in PILOT_STATE_HEADINGS.items() if heading in upper]
            # A page naming both states is a state-wise summary, not a district table.
            if len(states) == 1:
                pages.append((i, states[0]))
    finally:
        pdf.close()
    return pages


def parse_pdf(pdf_path: Path, year: int) -> pd.DataFrame:
    """All district SoE rows for the pilot states in one assessment PDF."""
    import pdfplumber

    frames = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, state in find_table_pages(pdf_path):
            for table in pdf.pages[page_no].extract_tables():
                if len(district_rows(table)) < 3:
                    continue
                try:
                    frames.append(parse_table(table, state, year).assign(page=page_no + 1))
                except ValueError:
                    continue  # another table on the page (for example unit counts)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(subset=["state", "district_name"], keep="first")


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
