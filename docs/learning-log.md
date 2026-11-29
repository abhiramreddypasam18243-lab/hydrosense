# Learning log

## Step 1: skeleton, boundaries, manifest, app shell, deploy script

**What was built**
- Project layout (`hydrosense/domain`, `pipeline`, `models`, `app`), pinned dependencies split into
  app (`requirements.txt`), pipeline and dev files, ruff, pytest and GitHub Actions CI.
- `hydro fetch boundaries` downloads the LGD district file once into `data/raw/` and records it in
  `data/manifest.json` with its SHA-256 and licence. `hydro boundaries --lgd` turns it into
  `data/processed/districts.parquet` (59 districts: 26 Andhra Pradesh, 33 Telangana) and a 0.72 MB
  `artefacts/districts.geojson` for the app.
- A Streamlit app with a Map page and an About page (method, sources, limitations, disclaimer,
  build id), a Dockerfile, and `deploy/azure.ps1` for Azure App Service.

**Why it is designed this way**
- *One boundary file, readable IDs.* Every dataset joins to the districts, so the districts are
  defined once. An ID such as `TG-hyderabad` is readable and stays unique when two states share a
  district name; the official LGD code is kept too, because codes are safer than names for joins.
- *Areas in an equal-area projection.* Degrees are not equal in size (a degree of longitude shrinks
  towards the poles), so areas are computed after projecting to an Albers equal-area projection.
  Check: the test cell 78–79 °E, 17–18 °N should be R² · Δλ · (sin 18° − sin 17°)
  = 6371² × 0.01745 × 0.01665 ≈ 11,790 km², and the code agrees within 1%. On the real data the
  state totals (162,938 km² and 112,126 km²) are within 0.05% of the published areas.
- *Coverage simplification.* Simplifying each district on its own moves the two copies of a shared
  border differently and leaves slivers and gaps. `coverage_simplify` simplifies the shared edge
  once for both neighbours, so the map stays gap-free while shrinking from 5.7 MB to 0.72 MB.
- *Raw data is immutable.* `download` never overwrites an existing raw file, and the manifest's
  hash proves which exact file every later result came from.
- *Precomputed artefacts.* The deployed app only reads small files; nothing heavy runs online.

**One thing that could go wrong**
- Repairing an invalid polygon with `make_valid` can return a mix of polygons and stray lines; the
  simplifier then crashes. This happened on the real file and is now handled by keeping only the
  polygon parts (test `test_ac_03_repair_keeps_only_polygon_parts`). Also: the file has the 2022 set
  of AP districts, so the two districts created in December 2025 are missing (open question).

**Deployed** 2026-11-29: https://hydrosense-pgxts.azurewebsites.net (Azure App Service, shared IPL B1 plan, resource group hydrosense-rg). The first zip deploy returned a Kudu 504 although the build succeeded; the script now uploads with `--async` and judges success only by the live build id.
