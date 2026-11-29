# HydroSense

Seasonal groundwater stress and agricultural water stress for Indian districts, starting with
**Andhra Pradesh and Telangana**. The spec is [`Spec.md`](Spec.md); the working rules are in
[`CLAUDE.md`](CLAUDE.md).

- **District view:** next-season groundwater depth (CGWB May / November readings) with an 80% range,
  a stress class and the top factors behind each prediction.
- **Field view:** FAO-56 daily soil-water balance: crop water need, irrigation need, field stress,
  lower-water crop suggestions and conservation tips.
- **Scenarios:** change rainfall, temperature, crop, irrigation method or sowing date and compare with
  the baseline.

## Setup (Windows, Python 3.12)

```powershell
py -3.12 -m venv $HOME\.venvs\hydrosense
$py = "$HOME\.venvs\hydrosense\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt
& $py -m pip install -e .
```

## Commands

| Command | What it does |
| --- | --- |
| `hydro fetch boundaries` / `wells` / `imd` / `assessments` / `soil` | Download raw data once into `$HYDROSENSE_DATA/raw` and record it in `data/manifest.json` |
| `hydro boundaries --src <file> --name-col <col> --state-col <col> --vintage <text>` | Standardise the district boundary file into `data/processed/districts.parquet` and `artefacts/districts.geojson` |
| `python -m streamlit run streamlit_app.py` | Run the app at http://localhost:8501 |
| `ruff format . ; ruff check .` | Format and lint |
| `pytest` | Fast tests (no network); `pytest -m network` runs the network tests |
| `.\deploy\azure.ps1 -SharePlanWith ipl-auction-vhbiw` | Deploy to Azure App Service on the existing B1 plan |
| `docker build -t hydrosense . ; docker run -p 8501:8501 hydrosense` | Run the app in Docker |

## Layout

```
hydrosense/domain     pure functions (FAO-56, classes, trends, metrics)
hydrosense/pipeline   fetch, clean, aggregate, features, boundaries, manifest
hydrosense/models     train, predict, explain
hydrosense/app        Streamlit pages
streamlit_app.py      app entry point
data/manifest.json    source, licence and SHA-256 of every raw file
artefacts/            what the deployed app reads
```

## Disclaimer

Estimates for planning and learning, based on public data with known gaps. Not agronomic or
official advice.
