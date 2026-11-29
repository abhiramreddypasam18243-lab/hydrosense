"""CGWB assessment catalogue and PDF check."""

import pytest

from hydrosense.pipeline import assessments as a


def test_catalogue_covers_assessment_years_over_https():
    years = sorted({y for y, _ in a.COMPILATIONS})
    assert years == [2004, 2009, 2011, 2013, 2017, 2020, 2022, 2023, 2024, 2025]
    assert all(
        url.startswith("https://") and url.endswith(".pdf") for url in a.COMPILATIONS.values()
    )
    assert len(set(a.COMPILATIONS.values())) == len(a.COMPILATIONS)


def test_non_pdf_download_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(a, "COMPILATIONS", {(2025, "main"): "https://example.org/x.pdf"})

    def fake_download(url, dest, timeout=0):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"<html>blocked</html>")
        return dest

    monkeypatch.setattr(a, "download", fake_download)
    with pytest.raises(ValueError, match="did not return a PDF"):
        a.fetch_all(tmp_path, log=lambda m: None)
    assert not a.path_for(tmp_path, 2025, "main").exists()


def test_pdf_header_may_follow_a_newline(tmp_path):
    good = tmp_path / "g.pdf"
    good.write_bytes(b"\n%PDF-1.7\n...")
    bad = tmp_path / "b.pdf"
    bad.write_bytes(b"<html>" + b" " * 2000 + b"%PDF-")
    assert a.is_pdf(good)
    assert not a.is_pdf(bad)
