"""A dataset made of many files gets one manifest hash over all of them."""

import hashlib

from hydrosense.pipeline import manifest as m


def test_tree_hash_changes_when_any_file_changes(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "1.bin").write_bytes(b"one")
    (tmp_path / "2.bin").write_bytes(b"two")
    first = m.sha256_tree(tmp_path)

    lines = sorted(
        [
            f"2.bin {hashlib.sha256(b'two').hexdigest()}",
            f"a/1.bin {hashlib.sha256(b'one').hexdigest()}",
        ]
    )
    assert first == hashlib.sha256("\n".join(lines).encode()).hexdigest()

    (tmp_path / "2.bin").write_bytes(b"TWO")
    assert m.sha256_tree(tmp_path) != first


def test_tree_hash_ignores_partial_downloads(tmp_path):
    (tmp_path / "x.bin").write_bytes(b"x")
    before = m.sha256_tree(tmp_path)
    (tmp_path / "y.bin.part").write_bytes(b"half")
    assert m.sha256_tree(tmp_path) == before
