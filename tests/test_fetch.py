"""Raw downloads are immutable and recorded in the manifest (AC-01, AC-02 skeleton)."""

import datetime as dt
import hashlib

import pytest

from hydrosense.pipeline import fetch, manifest


def test_download_then_never_overwrite(tmp_path):
    src = tmp_path / "source.bin"
    src.write_bytes(b"version one")
    dest = tmp_path / "raw" / "file.bin"

    fetch.download(src.as_uri(), dest)
    assert dest.read_bytes() == b"version one"

    src.write_bytes(b"version two")  # the source changes upstream
    fetch.download(src.as_uri(), dest)
    assert dest.read_bytes() == b"version one"  # the raw copy is not replaced
    assert not dest.with_suffix(".bin.part").exists()


def test_record_writes_hash_and_licence(tmp_path):
    raw = tmp_path / "file.bin"
    raw.write_bytes(b"abc")
    mpath = tmp_path / "manifest.json"
    fetch.record(fetch.LGD_DISTRICTS, raw, mpath, dt.date(2026, 11, 29))
    (entry,) = manifest.load(mpath)
    assert entry.sha256 == hashlib.sha256(b"abc").hexdigest()
    assert entry.downloaded_at == "2026-11-29"
    assert "CC0" in entry.licence


@pytest.mark.network
def test_fetch_lgd_boundaries_live(tmp_path):
    path = fetch.fetch_boundaries(tmp_path / "raw", tmp_path / "manifest.json")
    assert path.exists() and path.stat().st_size > 10_000_000
