"""Deployment budgets and the Docker image recipe (AC-67, AC-68)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MB = 1_000_000


def test_ac_67_artefacts_within_size_budget():
    files = [p for p in (ROOT / "artefacts").rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    assert files, "artefacts/ is empty"
    assert total <= 150 * MB, f"artefacts are {total / MB:.1f} MB"
    assert (ROOT / "artefacts" / "districts.geojson").stat().st_size <= 10 * MB


DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_ac_68_image_has_what_the_app_reads():
    for part in ("streamlit_app.py", ".streamlit", "hydrosense", "config", "artefacts"):
        assert f"COPY {part}" in DOCKERFILE, part
    assert "data/manifest.json" in DOCKERFILE  # About page sources
    assert "--server.port=8501" in DOCKERFILE and "EXPOSE 8501" in DOCKERFILE


def test_ac_68_image_installs_the_lightgbm_runtime():
    runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    if "lightgbm" in runtime:
        assert "libgomp1" in DOCKERFILE  # found when the Scenarios page crashed in Docker


def test_ac_82_readme_sections():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for heading in (
        "## Setup",
        "## Pipeline commands",
        "## Architecture",
        "## Key decisions",
        "## Data licences and attribution",
        "## Model card",
        "## Data card",
    ):
        assert heading in readme, heading
    assert "```mermaid" in readme  # the architecture diagram


def test_ac_68_image_copies_nothing_git_ignores():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "static/build.json" in ignored
    assert "COPY static" not in DOCKERFILE  # a fresh clone has no static/ folder
