"""India-WRIS groundwater fetcher: URLs, paging, retries, resumable raw files (AC-01, AC-02)."""

import datetime as dt
import gzip
import json
from urllib.parse import parse_qs, urlparse

import pytest

from hydrosense.pipeline import indiawris as w


def rec(i, mode="Manual"):
    return {"stationCode": f"S{i}", "dataValue": float(i), "dataAcquisitionMode": mode}


class FakeServer:
    """Answers like India-WRIS: pages of `size` records, then a short page or 'No data'."""

    def __init__(self, total, fail_first=0):
        self.total = total
        self.fail_first = fail_first
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        if self.fail_first:
            self.fail_first -= 1
            raise OSError("connection reset")
        q = parse_qs(urlparse(url).query)
        page, size = int(q["page"][0]), int(q["size"][0])
        chunk = [rec(i) for i in range(page * size, min(self.total, (page + 1) * size))]
        if not chunk:
            return {
                "statusCode": 500,
                "message": "No data found for the given criteria.",
                "data": [],
            }
        return {"statusCode": 200, "message": "Data fetched successfully", "data": chunk}


def test_build_url_encodes_names_and_dates():
    url = w.build_url(
        "Andhra Pradesh", "East Godavari", dt.date(2015, 5, 1), dt.date(2015, 5, 31), 2, 1000
    )
    parsed = urlparse(url)
    assert parsed.path == "/Dataset/Ground%20Water%20Level"
    q = parse_qs(parsed.query)
    assert q["stateName"] == ["Andhra Pradesh"]
    assert q["districtName"] == ["East Godavari"]
    assert q["agencyName"] == ["CGWB"]
    assert q["startdate"] == ["2015-05-01"] and q["enddate"] == ["2015-05-31"]
    assert q["page"] == ["2"] and q["size"] == ["1000"] and q["download"] == ["false"]


def test_benchmark_windows_are_the_four_cgwb_months():
    wins = w.benchmark_windows(2016)
    assert [(s.isoformat(), e.isoformat()) for s, e in wins] == [
        ("2016-01-01", "2016-01-31"),
        ("2016-05-01", "2016-05-31"),
        ("2016-08-01", "2016-08-31"),
        ("2016-11-01", "2016-11-30"),
    ]


@pytest.mark.parametrize("total,pages", [(0, 1), (5, 1), (10, 2), (23, 3)])
def test_fetch_window_pages_until_short_page(total, pages):
    server = FakeServer(total)
    out = w.fetch_window(
        "Telangana",
        "Medak",
        dt.date(2005, 1, 1),
        dt.date(2005, 1, 31),
        post=server,
        size=10,
        sleep=lambda s: None,
    )
    assert [r["stationCode"] for r in out] == [f"S{i}" for i in range(total)]
    assert len(server.calls) == pages


def test_fetch_window_retries_transient_errors():
    server = FakeServer(3, fail_first=2)
    out = w.fetch_window(
        "Telangana",
        "Medak",
        dt.date(2005, 1, 1),
        dt.date(2005, 1, 31),
        post=server,
        size=10,
        sleep=lambda s: None,
    )
    assert len(out) == 3


def test_fetch_window_gives_up_after_retries():
    server = FakeServer(3, fail_first=10)
    with pytest.raises(OSError):
        w.fetch_window(
            "Telangana",
            "Medak",
            dt.date(2005, 1, 1),
            dt.date(2005, 1, 31),
            post=server,
            size=10,
            retries=3,
            sleep=lambda s: None,
        )


def test_fetch_window_stops_at_max_pages():
    server = FakeServer(10_000)
    with pytest.raises(RuntimeError, match="max_pages"):
        w.fetch_window(
            "Telangana",
            "Medak",
            dt.date(2024, 1, 1),
            dt.date(2024, 1, 31),
            post=server,
            size=10,
            max_pages=5,
            sleep=lambda s: None,
        )


def test_fetch_all_saves_raw_files_and_skips_existing(tmp_path):
    server = FakeServer(4)
    names = {"Telangana": ["Medak"]}
    stats = w.fetch_all(
        names, [2005], tmp_path, post=server, size=10, sleep=lambda s: None, log=lambda m: None
    )
    assert stats == {"fetched": 4, "skipped": 0, "records": 16}
    path = tmp_path / "telangana" / "medak" / "2005-05.json.gz"
    saved = json.loads(gzip.decompress(path.read_bytes()))
    assert saved["request"]["districtName"] == "Medak"
    assert saved["request"]["startdate"] == "2005-05-01"
    assert len(saved["data"]) == 4

    calls = len(server.calls)
    again = w.fetch_all(
        names, [2005], tmp_path, post=server, size=10, sleep=lambda s: None, log=lambda m: None
    )
    assert again == {"fetched": 0, "skipped": 4, "records": 0}
    assert len(server.calls) == calls  # nothing re-downloaded


def test_probe_reports_names_with_data():
    def post(url):
        district = parse_qs(urlparse(url).query)["districtName"][0]
        if district == "Medak":
            return {"statusCode": 200, "data": [rec(1)]}
        return {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}

    assert w.probe("Telangana", "Medak", [2005], post=post, sleep=lambda s: None)
    assert not w.probe("Telangana", "Nowhere", [2005], post=post, sleep=lambda s: None)
