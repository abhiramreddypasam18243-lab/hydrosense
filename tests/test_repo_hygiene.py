"""AC-69: no secrets in the repository; the app needs no API keys."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"AccountKey=[A-Za-z0-9+/=]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]"),
]


def tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [ROOT / p for p in out.splitlines() if p]


def test_ac_69_no_env_file_tracked():
    names = {p.name for p in tracked_files()}
    assert ".env" not in names
    assert "secrets.toml" not in names


def test_ac_69_no_secret_patterns():
    hits = []
    for path in tracked_files():
        if path.suffix in {".parquet", ".png", ".jpg", ".zip"} or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if path.name == "test_repo_hygiene.py":
            continue
        hits += [f"{path.name}: {p.pattern}" for p in SECRET_PATTERNS if p.search(text)]
    assert hits == []


def test_ac_69_app_reads_no_key_settings():
    app_code = [ROOT / "streamlit_app.py", *(ROOT / "hydrosense").rglob("*.py")]
    for path in app_code:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?i)environ.*(key|token|secret|password)", text), path
