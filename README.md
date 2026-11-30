# HydroSense

Seasonal groundwater stress and agricultural water stress for Indian districts, starting with
**Andhra Pradesh and Telangana** (59 districts). Live app:
<https://hydrosense-pgxts.azurewebsites.net>. The spec is [`Spec.md`](Spec.md) (82 acceptance
criteria, decisions D-01 to D-31); the working rules are in [`CLAUDE.md`](CLAUDE.md); what was
built in each step and why is in [`docs/learning-log.md`](docs/learning-log.md).

- **Map and District:** next-season groundwater depth at CGWB's May or November reading, with an
  80% range, a stress class and the top three factors; official CGWB stage of extraction, trends
  and rainfall history.
- **Field planner:** FAO-56 daily soil-water balance for a clicked field: crop water need,
  irrigation need (mm and m³), field stress, lower-water crops, a one-year plan and water-saving tips.
- **Scenarios:** change rainfall, temperature, crop, irrigation method or sowing date and compare
  with the baseline; the page address is a shareable link.
- **Compare:** up to three districts, next season vs last year and normal, crop vs crop.
- **Evaluation:** the single test run against persistence and climatology
  ([`docs/evaluation.md`](docs/evaluation.md)).

## Setup (Windows, Python 3.12)

```powershell
py -3.12 -m venv $HOME\.venvs\hydrosense
$py = "$HOME\.venvs\hydrosense\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt     # app + pipeline + tests
& $py -m pip install -e .
python -m streamlit run streamlit_app.py           # the app at http://localhost:8501
```

The app needs only `requirements.txt` and the committed `artefacts/`; no keys or secrets.
Docker: `docker build -t hydrosense . ; docker run -p 8501:8501 hydrosense`.

## Pipeline commands

Raw and processed data live outside the repository: `$env:HYDROSENSE_DATA = "C:\...\hydrosense-data"`.

| Command | What it does |
| --- | --- |
| `hydro fetch boundaries\|wells\|imd\|assessments\|soil\|power` | Download raw data once into `$HYDROSENSE_DATA/raw` and record source, licence and SHA-256 in `data/manifest.json` |
| `hydro boundaries --lgd` | Standardise the LGD district file (`districts.parquet`, `artefacts/districts.geojson`) |
| `hydro build [--only climate\|wells\|trends\|assessments\|soil\|power]` | Clean, QC, aggregate to districts and seasons; writes `data/qc_report.json` |
| `hydro features` | Model feature table with the leakage guard |
| `hydro evaluate tune` → `hydro evaluate test` → `hydro evaluate field` | Tune on validation years and freeze; the single test run (refuses a second); field check |
| `hydro train` | Production model with the frozen parameters and its registry entry |
| `hydro export` | App artefacts: predictions, scenario rows, trends, history, hatch, field grid |
| `hydro pipeline` | boundaries → build → features → export in one go |
| `ruff format . ; ruff check . ; pytest` | Format, lint, fast tests (no network); `pytest -m network` for live downloads |
| `.\deploy\azure.ps1 -SharePlanWith ipl-auction-vhbiw` | Zip deploy to Azure App Service (shared B1 plan) |

## Architecture

```mermaid
flowchart LR
  subgraph Offline["Offline (laptop)"]
    S[(India-WRIS / CGWB<br>IMD grids<br>SoilGrids<br>NASA POWER<br>LGD boundaries)] --> F[hydro fetch<br>raw + SHA-256]
    F --> B[hydro build<br>QC, districts, seasons]
    B --> X[hydro features<br>leakage guard]
    X --> E[hydro evaluate<br>tune, freeze, test once]
    E --> T[hydro train<br>frozen params]
    T --> A[hydro export]
  end
  A --> R[(artefacts/<br>predictions, model,<br>trends, GeoJSON)]
  subgraph Online["Azure App Service"]
    R --> APP[Streamlit app]
    APP -->|field weather, cached 24 h| P[NASA POWER API]
  end
  U((Browser)) <--> APP
```

```
hydrosense/domain     pure functions: fao56, waterbalance, classes, trends, crops, rules,
                      scenario, insights, metrics, accessibility (no I/O, no Streamlit)
hydrosense/pipeline   fetch, wells, climate, assessments, soil, power, features, build
hydrosense/models     district model, forecast, scenario, split, evaluate
hydrosense/field      catalogue, weather, soil, season, suggest, scenario, compare, published
hydrosense/app        Streamlit pages (Map, District, Field planner, Scenarios, Compare,
                      Evaluation, About)
config/               crops, soil textures, suitability, rules, crosswalk, published values
artefacts/            what the deployed app reads (about 3 MB)
reports/evaluation/   frozen configuration, tuning grid, test results, field check
```

## Key decisions

Full log with alternatives and reasons: Spec section 21.

| ID | Decision |
| --- | --- |
| D-02 | Predict CGWB's next measured depth, as the paired-well change (measurable, scoreable) |
| D-03 | Field stress from the FAO-56 water balance, not ML (no field ground truth exists) |
| D-04 | Window rainfall and temperature are scenario inputs: normal by default |
| D-05, D-15 | District unit; one boundary file (LGD, 2022 districts) |
| D-07 | Split by water year; persistence and climatology baselines; district bootstrap |
| D-08, D-29 | Monotonic: more rain never deeper, warmer never shallower; scenarios clamped to training range |
| D-11, D-22 | Stress class = percentile of the predicted change in the district's own 1991–2020 changes |
| D-13 | Pilot: Andhra Pradesh and Telangana |
| D-20 | Trends by the Regional Kendall test on long-record wells |
| D-21 | One LightGBM model per season; ranges from out-of-fold error quantiles |
| D-27 | Irrigation need = smallest amount that keeps depletion at or below RAW |

## Data licences and attribution

| Data | Source | Licence / attribution |
| --- | --- | --- |
| Groundwater levels | CGWB via India-WRIS public API | Not stated by India-WRIS (checked 2026-11-29); attribute India-WRIS and CGWB |
| Groundwater resource assessments | CGWB National Compilations 2009–2025 | Government of India publication; attribute CGWB |
| District boundaries | Local Government Directory (Ministry of Panchayati Raj), via india-geodata | CC0-1.0 per the release; attribute LGD |
| Rainfall 0.25°, temperature 1° | India Meteorological Department, Pune | Free download; cite Pai et al. (2014) for rainfall |
| Point weather | NASA POWER (power.larc.nasa.gov) | Free to use; cite the NASA Langley Research Center POWER Project |
| Soil | ISRIC SoilGrids 2.0 | CC BY 4.0; attribute ISRIC – World Soil Information |
| Crop parameters | FAO-56 (Allen et al. 1998), Tables 11, 12, 19, 22 | Cited row by row in `config/crops.csv` |
| Crop suitability | FAO EcoCrop (UKCEH copy, OGL-UK-3.0); MIRCA2000 (CC BY 4.0) | Cited row by row in `config/crop_suitability.csv` |

## Model card: district groundwater model

- **Predicts:** the change in district median groundwater depth (m) between CGWB's last reading
  and the next May or November reading, on paired wells; level = last depth + change. Quantiles
  0.1 / 0.5 / 0.9.
- **Model:** LightGBM, one model per target season, squared-error loss; frozen parameters
  `num_leaves 7, min_data_in_leaf 40, learning_rate 0.03`, 300 rounds, seed 42 (configuration
  `d6299b5e3ec2`); monotonic: rain −1, temperature +1. Ranges = central estimate + out-of-fold
  error quantiles. Key factors: LightGBM TreeSHAP.
- **Features:** last depth, depth and change in the same season last year, off-season depth before
  the window, long-term mean depth, previous window's rainfall anomaly, district location;
  scenario inputs: window rainfall (mm, % of normal) and temperature anomalies.
- **Training data:** 3,173 district-season targets, 1994–2025, 59 districts.
- **Evaluation** (test water years 2022–2024, 200 district-seasons, once): MAE 0.99 m in forecast
  mode (normal rain) against 1.11 m for climatology and 1.50 m for persistence; skill vs
  persistence 0.32 (0.22–0.40) in conditional mode; H1 and H2 supported. 80% ranges covered only
  67–69% of test cases, so they are optimistic. Class macro-F1 0.39 (persistence 0.22).
- **Intended use:** planning, teaching and exploring scenarios for districts in the pilot states.
  **Not for:** well-level decisions, official categorisation (that is CGWB's stage of
  extraction), or areas outside the pilot.
- **Limitations:** data gaps 2019–2021; the network moved to telemetry borewells from 2023;
  forecasts assume normal rainfall; districts with fewer than 3 wells read show insufficient data.

## Data card

- **Groundwater:** 881,382 readings (757,051 telemetric, 124,331 manual) from 4,248 stations
  placed in districts by coordinates (276 outside the pilot dropped); 3,113 readings flagged as
  outliers (5 MAD); telemetry reduced to monthly medians; 7,160 district-season levels.
- **Assessments:** 346 district rows parsed (2009, 2011, 2013, 2017, 2022–2025), all
  self-consistent; unit counts for 236 rows (1 inconsistent row left blank).
- **Climate:** IMD rainfall and temperature aggregated to districts by area-weighted overlap,
  12,213 district-window rows, normals 1991–2020; IMD rainfall categories.
- **Field weather:** NASA POWER daily, 2005–2024 district climatology (21,594 rows).
- **Soil:** SoilGrids 1 km water retention and texture sampled to a 0.05° grid (16,967 of
  26,847 points with data; towns and water bodies use the nearest rural cell or the FAO-56
  texture table).
- **Known gaps:** no May 2020 targets, no water-year 2020 readings, no November 2021 targets;
  two December 2025 AP districts are not in any open boundary file.
- **Privacy:** field coordinates stay in the browser session; the weather service receives a
  location rounded to 0.1°; nothing is logged or stored (tested).

## Disclaimer

Estimates for planning and learning, based on public data with known gaps. Not agronomic or
official advice.
