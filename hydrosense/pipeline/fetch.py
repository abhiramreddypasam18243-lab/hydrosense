"""Download raw data once, never modify it, and record it in the manifest (spec section 6)."""

from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from hydrosense.pipeline import manifest

# Some government sites answer 403 to non-browser user agents (checked 2026-11-29).
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) HydroSense/0.1 (student project)"


@dataclass(frozen=True)
class Source:
    dataset: str
    provider: str
    url: str
    licence: str
    variables: str
    coverage: str


LGD_DISTRICTS = Source(
    dataset="district-boundaries-lgd",
    provider=(
        "Local Government Directory (Ministry of Panchayati Raj) boundaries, compiled by "
        "ramSeraph/indian_admin_boundaries, released in yashveeeeeeer/india-geodata"
    ),
    url=(
        "https://github.com/yashveeeeeeer/india-geodata/releases/download/"
        "admin/districts/LGD_Districts.geojsonl.7z"
    ),
    licence=(
        "CC0-1.0 per the india-geodata release; no licence asserted upstream; "
        "attribute LGD / Ministry of Panchayati Raj"
    ),
    variables="district polygons; dtname, stname, dist_lgd, state_lgd, dtcode11",
    coverage="India, 785 districts (file dated 2023-12; AP 2022 set of 26, Telangana 33)",
)
LGD_VINTAGE = "LGD districts, india-geodata release file dated 2023-12"
LGD_MEMBER = "LGD_Districts.geojsonl"


def download(url: str, dest: Path, timeout: int = 120) -> Path:
    """Download ``url`` to ``dest`` unless it already exists (raw files are immutable)."""
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(part, "wb") as fh:
        shutil.copyfileobj(resp, fh)
    os.replace(part, dest)
    return dest


def tar_command() -> str:
    """bsdtar opens .7z archives; Windows ships it as System32\\tar.exe."""
    windows_tar = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "tar.exe"
    if windows_tar.exists():
        return str(windows_tar)
    return shutil.which("bsdtar") or shutil.which("tar") or "tar"


def extract(archive: Path, member: str, out_dir: Path) -> Path:
    target = out_dir / member
    if not target.exists():
        out_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run([tar_command(), "-xf", str(archive), "-C", str(out_dir), member], check=True)
    return target


def relative_to_data(path: Path) -> str:
    """Manifest paths are relative to the data root, so the manifest works on any machine."""
    from hydrosense import config

    try:
        return Path(path).resolve().relative_to(config.data_root().resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def record(source: Source, path: Path, manifest_path: Path, today: dt.date) -> None:
    manifest.upsert(
        manifest_path,
        manifest.ManifestEntry(
            dataset=source.dataset,
            provider=source.provider,
            url=source.url,
            licence=source.licence,
            variables=source.variables,
            coverage=source.coverage,
            downloaded_at=today.isoformat(),
            sha256=manifest.sha256_file(path),
            local_path=relative_to_data(path),
        ),
    )


def fetch_boundaries(raw_dir: Path, manifest_path: Path, today: dt.date | None = None) -> Path:
    """Download the LGD district archive, record it, and extract the GeoJSON-lines file."""
    archive = download(LGD_DISTRICTS.url, raw_dir / "boundaries" / "LGD_Districts.geojsonl.7z")
    record(LGD_DISTRICTS, archive, manifest_path, today or dt.date.today())
    return extract(archive, LGD_MEMBER, raw_dir / "boundaries")
