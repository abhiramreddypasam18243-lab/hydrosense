"""The deployed app installs only requirements.txt, so the modules its pages import must not
need the pipeline-only packages (geopandas, shapely, rasterio, pdfplumber, ...)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_ONLY = ["geopandas", "shapely", "pyogrio", "pyproj", "rasterio", "pdfplumber"]
APP_MODULES = [
    "hydrosense.app.common",
    "hydrosense.app.field_suggestions",
    "hydrosense.field.season",
    "hydrosense.field.suggest",
    "hydrosense.field.scenario",
    "hydrosense.models.district",
    "hydrosense.models.forecast",
    "hydrosense.models.scenario",
    "hydrosense.domain.scenario",
    "hydrosense.domain.insights",
    "hydrosense.domain.accessibility",
    "hydrosense.field.compare",
    "hydrosense.pipeline.manifest",
]


def test_app_modules_import_without_pipeline_packages():
    code = (
        "import sys\n"
        f"for name in {PIPELINE_ONLY!r}:\n"
        "    sys.modules[name] = None  # any import of it now raises ImportError\n"
        f"for module in {APP_MODULES!r}:\n"
        "    __import__(module)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr


def test_runtime_requirements_have_no_pipeline_packages():
    runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert not any(f"{name}==" in runtime for name in PIPELINE_ONLY)
