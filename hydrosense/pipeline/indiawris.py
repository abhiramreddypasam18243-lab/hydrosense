"""CGWB groundwater levels from the India-WRIS public API (spec section 4, verified 2026-11-29).

The API needs a state and a district name and returns pages of well readings. CGWB's manual
readings fall in January, May, August and November, so only those four months are fetched per
year; recent years also carry dense telemetry, which this keeps small.
"""

from __future__ import annotations

import calendar
import datetime as dt
import gzip
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from urllib.parse import quote, urlencode

from hydrosense.pipeline.boundaries import slug
from hydrosense.pipeline.fetch import USER_AGENT, Source

BASE = "https://indiawris.gov.in/Dataset/"
DATASET = "Ground Water Level"
AGENCY = "CGWB"
BENCHMARK_MONTHS = (1, 5, 8, 11)

Post = Callable[[str], dict]

SOURCE = Source(
    dataset="cgwb-groundwater-levels",
    provider="Central Ground Water Board, via the India-WRIS public API (indiawris.gov.in)",
    url=BASE + quote(DATASET),
    licence="Not stated by India-WRIS (checked 2026-11-29); attribute India-WRIS and CGWB",
    variables="depth to water level (m below ground) per well and date; coordinates; well type",
    coverage="Andhra Pradesh and Telangana district names in config/indiawris_districts.json; "
    "January, May, August and November of each year",
)


def build_url(
    state: str,
    district: str,
    start: dt.date,
    end: dt.date,
    page: int,
    size: int,
    dataset: str = DATASET,
    agency: str = AGENCY,
) -> str:
    query = {
        "stateName": state,
        "districtName": district,
        "agencyName": agency,
        "startdate": start.isoformat(),
        "enddate": end.isoformat(),
        "download": "false",
        "page": page,
        "size": size,
    }
    return BASE + quote(dataset) + "?" + urlencode(query, quote_via=quote)


def http_post_json(url: str, timeout: int = 90) -> dict:
    """POST with an empty body. 'No data' can come back as an HTTP error with a JSON body."""
    req = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:
        body = err.read()
        try:
            parsed = json.loads(body)
        except ValueError:
            raise err from None
        if "no data" in str(parsed.get("message", "")).lower():
            return parsed
        raise


def benchmark_windows(year: int) -> list[tuple[dt.date, dt.date]]:
    return [
        (dt.date(year, m, 1), dt.date(year, m, calendar.monthrange(year, m)[1]))
        for m in BENCHMARK_MONTHS
    ]


def fetch_window(
    state: str,
    district: str,
    start: dt.date,
    end: dt.date,
    *,
    post: Post = http_post_json,
    size: int = 1000,
    max_pages: int = 300,
    retries: int = 4,
    delay: float = 0.3,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """All records for one window: page until a short page, retrying transient errors."""
    records: list[dict] = []
    for page in range(max_pages):
        url = build_url(state, district, start, end, page, size)
        for attempt in range(retries):
            try:
                resp = post(url)
                break
            except (OSError, ValueError):
                if attempt == retries - 1:
                    raise
                sleep(2**attempt)
        data = resp.get("data") or []
        records.extend(data)
        if len(data) < size:
            return records
        sleep(delay)
    raise RuntimeError(f"more than max_pages={max_pages} pages for {district} {start}")


def window_path(out_dir: Path, state: str, district: str, start: dt.date) -> Path:
    return out_dir / slug(state) / slug(district) / f"{start:%Y-%m}.json.gz"


def save_window(path: Path, request: dict, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    payload = {"request": request, "data": records}
    part.write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False).encode(), mtime=0))
    os.replace(part, path)


def fetch_all(
    names: dict[str, list[str]],
    years: Iterable[int],
    out_dir: Path,
    *,
    post: Post = http_post_json,
    size: int = 1000,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> dict[str, int]:
    """Fetch every (district, benchmark month); files already on disk are never re-fetched."""
    stats = {"fetched": 0, "skipped": 0, "records": 0}
    for state, districts in names.items():
        for district in districts:
            for year in years:
                for start, end in benchmark_windows(year):
                    path = window_path(out_dir, state, district, start)
                    if path.exists():
                        stats["skipped"] += 1
                        continue
                    records = fetch_window(
                        state, district, start, end, post=post, size=size, sleep=sleep
                    )
                    request = {
                        "dataset": DATASET,
                        "stateName": state,
                        "districtName": district,
                        "agencyName": AGENCY,
                        "startdate": start.isoformat(),
                        "enddate": end.isoformat(),
                    }
                    save_window(path, request, records)
                    stats["fetched"] += 1
                    stats["records"] += len(records)
            log(f"{state} / {district}: {stats}")
    return stats


def probe(
    state: str,
    district: str,
    years: Iterable[int],
    *,
    post: Post = http_post_json,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Does the API know this district name? (It expects its own, partly pre-2022, names.)"""
    for year in years:
        url = build_url(state, district, dt.date(year, 1, 1), dt.date(year, 12, 31), 0, 1)
        if post(url).get("data"):
            return True
        sleep(0.3)
    return False
