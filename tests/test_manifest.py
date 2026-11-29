"""Manifest skeleton (completed for AC-01 in step 2)."""

import hashlib
import json

import pytest

from hydrosense.pipeline import manifest as m


def entry(**over) -> m.ManifestEntry:
    base = dict(
        dataset="district-boundaries",
        provider="Example provider",
        url="https://example.org/districts.geojson",
        licence="CC-BY-4.0",
        variables="district polygons",
        coverage="Andhra Pradesh, Telangana",
        downloaded_at="2026-11-29",
        sha256="0" * 64,
        local_path="data/raw/boundaries/districts.geojson",
    )
    base.update(over)
    return m.ManifestEntry(**base)


def test_sha256_matches_hashlib(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"hydrosense" * 1000)
    assert m.sha256_file(f) == hashlib.sha256(b"hydrosense" * 1000).hexdigest()


def test_upsert_adds_then_replaces(tmp_path):
    path = tmp_path / "manifest.json"
    m.upsert(path, entry())
    m.upsert(path, entry(dataset="imd-rainfall", local_path="data/raw/imd/2020.grd"))
    m.upsert(path, entry(sha256="1" * 64))  # same dataset + path: replaced, not duplicated
    entries = m.load(path)
    assert len(entries) == 2
    assert {e.sha256 for e in entries if e.dataset == "district-boundaries"} == {"1" * 64}


def test_manifest_file_is_sorted_and_stable(tmp_path):
    path = tmp_path / "manifest.json"
    m.upsert(path, entry(dataset="zeta", local_path="z"))
    m.upsert(path, entry(dataset="alpha", local_path="a"))
    first = path.read_text(encoding="utf-8")
    m.upsert(path, entry(dataset="alpha", local_path="a"))
    assert path.read_text(encoding="utf-8") == first
    assert [d["dataset"] for d in json.loads(first)] == ["alpha", "zeta"]


def test_entry_requires_all_fields():
    with pytest.raises(ValueError, match="licence"):
        entry(licence="")
    with pytest.raises(ValueError, match="sha256"):
        entry(sha256="abc")
