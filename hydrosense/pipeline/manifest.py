"""Data manifest: where every raw file came from, under which licence, with its hash (AC-01)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DEFAULT_PATH = Path("data/manifest.json")


@dataclass(frozen=True)
class ManifestEntry:
    dataset: str
    provider: str
    url: str
    licence: str
    variables: str
    coverage: str
    downloaded_at: str  # ISO date
    sha256: str
    local_path: str

    def __post_init__(self) -> None:
        for f in fields(self):
            if not str(getattr(self, f.name)).strip():
                raise ValueError(f"manifest field {f.name!r} is empty")
        if not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise ValueError("sha256 must be 64 lower-case hex characters")

    @property
    def key(self) -> tuple[str, str]:
        return (self.dataset, self.local_path)


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def sha256_tree(folder: Path) -> str:
    """One hash for a dataset made of many files: SHA-256 over sorted 'path sha' lines."""
    lines = sorted(
        f"{p.relative_to(folder).as_posix()} {sha256_file(p)}"
        for p in Path(folder).rglob("*")
        if p.is_file() and not p.name.endswith(".part")
    )
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def load(path: Path = DEFAULT_PATH) -> list[ManifestEntry]:
    if not Path(path).exists():
        return []
    return [ManifestEntry(**row) for row in json.loads(Path(path).read_text(encoding="utf-8"))]


def upsert(path: Path, entry: ManifestEntry) -> None:
    """Add an entry, or replace the one with the same dataset and local path."""
    entries = {e.key: e for e in load(path)}
    entries[entry.key] = entry
    rows = [asdict(entries[k]) for k in sorted(entries)]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
