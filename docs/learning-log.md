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

## Step 2: raw data fetch

**What was built**
- `hydro fetch wells`: CGWB well readings from the India-WRIS API for 49 district names
  (Andhra Pradesh and Telangana), January, May, August and November of 1994–2025, one gzip file
  per district and month, resumable.
- `hydro fetch imd`: IMD daily rainfall (0.25°) and maximum/minimum temperature (1°), 1991–2025,
  with a reader that turns each binary file into a (day, lat, lon) array.
- `hydro fetch assessments`: the 12 CGWB groundwater resource assessment PDFs (2004–2025).
- `hydro fetch soil`: 25 SoilGrids layers (field capacity, wilting point, sand, silt, clay at five
  depths) for the pilot window only.
- Every dataset has one manifest entry; a dataset made of many files gets one hash over all of
  them (SHA-256 of the sorted "path hash" lines).

**Why it is designed this way**
- *Fetch only what the model needs.* CGWB's manual readings fall in four months. Recent years are
  6-hourly telemetry, so a whole year can be dozens of pages per district; four month windows
  keep it to a few pages. Example: Anantapur, May 2023 = 3,396 records (4 pages of 1,000).
- *Names are messy, coordinates are not.* The API wants its own district names, and old and new
  names hold different wells (Anantapur 2015 had 260 May readings, "Ananthapuramu" none). Some
  stations are even labelled with the wrong district (a well at 19.55 °N 75.11 °E, in
  Maharashtra, tagged Anantapur). So all 49 names are fetched and every well is placed by its
  coordinates in step 3.
- *Check file layouts with physics, not hope.* The IMD reader was confirmed on a real file: sea
  and Pakistan cells are missing, Indian cities have data, and Kochi's 2023 total (2,803 mm) is
  more than three times Jaisalmer's (378 mm). Hyderabad came out at 893 mm.
- *Read a window, not the world.* SoilGrids' global 1 km GeoTIFF is about 174 MB per layer;
  HTTP range requests read only the pilot box (about 0.7 MB per layer, 18 MB for all 25).
- *Raw data outside OneDrive.* About 1 GB of raw files would otherwise sync to the cloud;
  `HYDROSENSE_DATA` points elsewhere and the manifest stores paths relative to it.

**One thing that could go wrong**
- A sanity check of the soil data first showed "no data" at Hyderabad, Anantapur, Guntur and
  Adilabad. The download was fine: SoilGrids masks built-up areas, and those points were town
  centres. Rural points nearby gave field capacity 0.26–0.35, wilting point 0.17–0.20 and
  sand + silt + clay = 1,000 g/kg. The field planner will need a fallback for town pixels.

## Step 3: cleaning, quality control, aggregation, features

**What was built**
- `hydro build`: wells → monthly values → districts (point in polygon) → outlier flags →
  district levels and paired-well changes; IMD grids → area-weighted daily district series →
  window totals, normals (1991–2020), anomalies and IMD categories; a QC report.
- `hydro features`: one row per district × water year × target season with history features,
  scenario inputs and the target, guarded against leakage. `hydro pipeline` runs boundaries,
  build and features in one go.
- Real data: 881,382 readings → 4,248 wells in districts (276 outside dropped) → 3,173
  district-season targets covering all 59 districts, 1994–2025.

**Why it is designed this way**
- *Paired-well change.* If a deep new well joins the network, the district median jumps even
  though no water level moved. Example: May wells 10, 12, 14 m; November the same wells at
  8, 10, 12 m plus a new well at 40 m. Medians 12 → 11 m suggest −1 m, but every well rose
  2 m. The median of per-well differences gives the true −2 m.
- *Area-weighted grid averages.* A district covering half of a 10 mm cell and half of a 20 mm
  cell gets 15 mm; if one cell is missing, the weights of the others are rescaled.
- *Leakage guard.* Every feature records the date of its newest information and must not be
  later than the prediction date (the last reading before the window). The August reading lies
  inside the June–October window, so it cannot help predict November; the guard rejects it if
  someone adds it (a test plants exactly this leak). Rainfall inside the window is allowed only
  because it is a declared scenario input.
- *Long-term mean from earlier years only.* The 2015 feature averages 2012–2014, never 2016.
- *Check the data before trusting it.* Telemetric stations report depth as a negative number
  (98.7% of their readings negative, median −7.3 m against +4.5 m for manual wells). Without
  flipping the sign, every recent well would have looked 7 m above ground.

**One thing that could go wrong**
- A single reading of −286 m slipped past the 5-MAD rule because its well had too few readings
  to judge; a physical range (−10 m to 200 m) now catches such values in any well.

- *Assessment tables:* wrapped PDF rows were read by cell position (pdfplumber), and each row was checked against itself: stage of extraction = extraction ÷ extractable resource × 100 (Alluri Sitharama Raju 2025: 2,146.48 ÷ 50,117.56 × 100 = 4.28%, as printed). All 346 rows from 8 assessment years pass. District averages hide stressed mandals (56 of 59 districts are Safe in 2025), so the official layer will also show the share of critical and over-exploited mandals.

## Step 4: historic analysis and groundwater trends

**What was built**
- `hydrosense/domain/trends.py`: Mann–Kendall test, Sen's slope, labels, and the Regional
  Kendall test across wells. `hydro build --only trends` writes a trend per district and season;
  `hydro export` writes the history tables the app reads (0.86 MB in total).
- A District page: trend badges, groundwater levels (depth drawn downward), monsoon rainfall
  coloured by IMD category against the 1991–2020 normal, and the official stage of extraction
  for 2022–2025 with the category marked as derived.

**Why it is designed this way**
- *Mann–Kendall* asks: do later values tend to be larger? For 1, 2, 3, 4, 5 every pair
  increases, so S = 10. With no trend S would scatter around 0 with variance
  n(n−1)(2n+5)/18 = 5·4·15/18 = 16.7, so Z = (10 − 1)/√16.7 = 2.20 and p ≈ 0.03.
- *Sen's slope* is the median of all pairwise slopes, so one odd year cannot swing it.
- *Regional Kendall* runs Mann–Kendall inside each long-record well and adds up S and the
  variances (two wells reading 1–5 give S = 20, variance 33.3, Z = 3.29). The slope is the
  median of all within-well pairwise slopes. No reading is ever compared with a different
  well, so the network growing from ~7 to ~30 wells per district cannot create a trend.

**One thing that could go wrong**
- The first method, a chain of yearly paired-median changes, passed its unit tests but was wrong
  on real data: Yadadri Bhuvanagiri showed "falling 0.38 m/year" while its chart clearly got
  shallower and its long-record wells had a median slope of −0.02 m/year. Summing ~30 noisy
  yearly medians, each from 3–6 wells, drifts. A screenshot exposed it; a test with pure-noise
  wells now guards against drift. Wells are treated as independent, so p-values are somewhat
  optimistic when nearby wells move together.

## Step 5: district model, stress classes, key factors, official layer

**What was built**
- `hydro train`: one LightGBM model per season (May, November) predicting the change in depth to
  the next reading, with a registry entry (version, data hash, features, parameters, metrics).
  `hydro export` writes next-season predictions (May 2026) for normal, −20% and +20% rainfall.
- Stress classes, key factors, the CGWB mandal-category counts (Annexure III-B), and a map with
  four layers plus a "Next reading" block on the District page.
- Validation (2017–2018, test years untouched): mean error 0.75 m against 1.59 m for
  persistence; the 80% range contained the truth 80.5% of the time.

**Why it is designed this way**
- *Monotonic rainfall.* A plain tree model can learn a wiggle where a little less rain predicts
  shallower water. The constraint forbids it: every split on rainfall must keep "more rain →
  no deeper". LightGBM refuses this constraint with its quantile loss, so the range comes from
  the model's own errors instead: fit on four blocks of years, predict the fifth, collect the
  errors, and take their 10th, 50th and 90th percentiles. Example: if the November errors'
  10th and 90th percentiles are −1.1 m and +1.0 m, a central change of −2.0 m gets the range
  −3.1 to −1.0 m. The bands are parallel shifts, so they cannot cross.
- *One model per season.* With a single model, normal rabi rain (about 80 mm) looked like a
  drought next to monsoon rain (about 700 mm) and showed up as a top factor. Per season, each
  factor is measured against a typical May or a typical November.
- *TreeSHAP.* For one prediction, the contributions plus the base value add up exactly to it,
  so "depth at last reading → shallower by 0.5 m" is an exact share of the prediction.
- *Classify the change, not the depth (D-22).* Every well read in November 2025 is a telemetry
  borewell; the 1991–2020 depths come mostly from shallow dug wells. Paired changes compare a
  well with itself, so "a bigger May decline than 85% of past Mays" is fair; "deeper than 85% of
  past depths" would partly measure the network change.
- *Mandal counts.* District averages hide stress (Hyderabad 2025: 98% stage of extraction, but
  15 of 16 mandals Critical or Over-exploited). Each count row is checked: categories must add
  up to the total; a 2022 row with an empty total cell was flagged and left blank.

**One thing that could go wrong**
- 15 districts have no May 2026 prediction because fewer than 3 wells were read there in
  November 2025. The app says "insufficient data" instead of guessing; adding the telemetry
  history of nearby districts would be a model change, not a display fix.

## Step 6: field water balance (FAO-56)

**What was built**
- `domain/fao56.py`: Penman–Monteith ET0 with every intermediate quantity, and Hargreaves as the
  fallback. `domain/waterbalance.py`: Kc curve, TAW and RAW, Ks, the daily root-zone balance,
  irrigation, efficiencies and the field stress table.
- `config/crops.csv` (11 crops) and `config/soil_textures.csv` (9 textures), every value cited to
  an FAO-56 table row read from the FAO web edition.
- NASA POWER client with a 24-hour cache and one retry; district climatology 2005–2024; a 0.05°
  soil grid from SoilGrids; the season engine; the Field planner page.

**Why it is designed this way**
- *Penman–Monteith, step by step.* ET0 = [0.408 Δ (Rn − G) + γ 900/(T+273) u2 (es − ea)] /
  [Δ + γ (1 + 0.34 u2)]: an energy term (sunshine) plus an air term (dry, windy air).
  FAO-56 Example 18 (Brussels, 6 July) gives 2.81 + 1.07 = 3.9 mm/day; the tests check every
  intermediate value (Δ 0.122, γ 0.0666, Ra 41.09, Rn 13.28), not just the answer.
- *Kc curve.* A crop uses little water as a seedling and most at full canopy: maize Kc 0.30 for
  20 days, rising to 1.20 over 35 days, flat for 40, falling to 0.475 over 30. Crop need ETc =
  Kc × ET0.
- *Soil bucket.* TAW = 1000 (θFC − θWP) Zr: with field capacity 0.28, wilting point 0.19 and
  roots to 1.35 m, the soil holds 1000 × 0.09 × 1.35 ≈ 122 mm the crop can use. Above RAW
  (p × TAW) the crop starts to suffer: Ks = (TAW − Dr) / ((1 − p) TAW).
- *Water must balance.* rain + irrigation − ET − drainage = change in soil storage; a property
  test checks it on 80 random seasons to 0.1 mm.
- *No invented crop numbers.* Chickpea and tur have FAO-56 crop coefficients but no stage
  lengths, so they are left out until a cited source is found.

**One thing that could go wrong**
- My own test expected irrigation to equal the whole crop need when there is no rain (480 mm),
  but the code gave 462 mm. The code was right: the crop also used 18 mm of soil water that was
  left depleted at harvest. The test now derives the answer from the water balance itself.

## Step 7: crop suggestions, one-year plan, conservation tips

**What was built**
- `config/crop_suitability.csv`: seasons and start months (MIRCA2000, Andhra Pradesh) and
  temperature and soil ranges (FAO EcoCrop) for the 11 crops, each value cited.
- `domain/crops.py`: USDA texture class, light/medium/heavy groups, eligibility with a reason,
  ranking, the "high water use" badge, plan totals. `field/suggest.py`: runs every eligible crop
  through the FAO-56 balance (one weather fetch for all), the plan, and savings.
- `config/rules.toml` + `domain/rules.py`: four conservation rules with structured triggers,
  cited sources and examples that the tests replay.
- The Field planner shows lower-water crops per season, a one-year plan and water-saving tips.

**Why it is designed this way**
- *Rank by the water a crop would need, not by "best crop".* At a clay-loam point in Ranga
  Reddy, kharif maize, soybean and sunflower needed no irrigation in 2025 while rice needed
  about 333 mm; in rabi, wheat needed 770 mm and rice 1,442 mm. The ranking is that number,
  computed by the same water balance as the field result.
- *Absolute, not optimal, ranges for eligibility.* EcoCrop's optimal soil for maize is "medium",
  but almost all of AP and Telangana is clay loam (heavy); using optimal ranges would rule out
  crops farmers there actually grow. The optimal range is still shown in the reason.
- *Savings are two runs, not a percentage.* Switching flood to drip keeps the crop's net need
  the same and changes the efficiency from 60% to 90%: gross = net / efficiency, so 300 mm net
  needs 500 mm with flood and 333 mm with drip, a saving of 167 mm (1,667 m³ per hectare).
- *Rules are data, not code.* Each rule's trigger is a set of named conditions; the examples it
  must fire for and stay silent for live next to it, and a test replays them.

**One thing that could go wrong**
- The default sowing months come from MIRCA2000, a calendar for undivided Andhra Pradesh
  around the year 2000; it lists no rabi groundnut or sunflower, so those are not suggested in
  rabi even though some farmers grow them. The source and this limit are in the spec (D-26).

## Step 8: scenarios

**What was built**
- `domain/scenario.py`: the lever ranges (rainfall −40..+40% in 5s, temperature 0..+2 °C in
  0.5s, sowing ±30 days), snapping a value onto a lever, clamping, and turning the scenario
  into URL query parameters and back.
- `models/scenario.py`: the district prediction on demand. `hydro train` now saves each
  district-season's training range of rainfall and temperature next to the model; the
  scenario is clamped to it and the notice says which value was used.
- `field/scenario.py`: the same field run twice (baseline and scenario) with one weather fetch.
- The Scenarios page: baseline and scenario side by side for the groundwater outlook and for a
  typical field at the district centre, with differences in m, class, mm and m³; the page
  address holds every lever, so a copied link reproduces the result.
- `forecast.py` was split so the precomputed predictions and the on-demand ones use the same
  function (the exported predictions file is byte-for-byte unchanged).

**Why it is designed this way**
- *Clamping.* A tree only knows the rainfall values it was trained on. Suppose Ranga Reddy's
  driest rabi season in training was −85% and its warmest was +1.97 °C. Asking for −40% rain
  is inside the range, so the model uses −40%. Asking for +2 °C is outside, so the model uses
  +1.97 °C and says so. Beyond the range the trees would return the edge value anyway, and the
  user would wrongly read "temperature has no effect". In the real data, rainfall is never
  clamped (rabi rainfall varied from about −82% to +182% of normal), but +2 °C is clamped in 43
  of 44 districts.
- *Irrigation tops up to RAW (D-27).* With TAW = 80 mm and p = 0.46, RAW = 36.8 mm. If the
  soil would end a day 40 mm short, the top-up adds 3.2 mm so it ends at 36.8 mm. The old rule
  refilled the whole 40 mm. Refilling counts water the crop never uses before harvest, so the
  season total jumped by a whole refill (about 90 mm) between −35% and −30% rain, and rose
  from 418 to 430 mm when rain went from −10% to −5%. With the top-up, more rain can only lower
  the depletion on that day and every later day, so the need can never rise. A property test
  checks this.
- *The field in a scenario is the district centre (D-28).* A link must reproduce the result
  (AC-51), but putting someone's field coordinates in a URL would store them in browser
  histories and server logs (spec 14).
- *The model now runs in the app.* LightGBM and SciPy moved to the runtime requirements.
  Predicting one row takes milliseconds; nothing is trained online.

**One thing that could go wrong**
- The district prediction is for the next reading in the data (May 2026), while the field
  season is the coming one (rabi 2026–27 or kharif 2027). Both are labelled with their own
  season and year, but a user could read them as the same season. When newer well readings
  arrive, re-running `hydro train` and `hydro export` moves the district prediction forward.

## Step 9: dashboard, comparisons, insights, accessibility

**What was built**
- D-29 first (your choice): a warmer season can never predict shallower water. The model
  version hash now includes the constraints, so a changed model gets a new version.
- `domain/insights.py`: fixed sentence templates for a district, a field and a scenario.
- `domain/accessibility.py`: WCAG contrast ratio and colour-blind simulation (Machado et al.
  2009) with a colour-difference check; tests run every palette through them.
- Compare page: up to 3 districts on the same axes, next season vs last year and normal,
  rainfall vs last year and normal, and crop vs crop for one field.
- Map: district search that opens the District page, labelled tooltips, and grey *hatched*
  districts for insufficient data. Field planner: click a point on the map, and a breakdown
  chart with need, rain, soil water, unmet need and irrigation. About page: sources, licences,
  references, limitations, snapshot date.

**Why it is designed this way**
- *Monotone temperature.* Without the constraint, +1 °C made water shallower in 35 of 44
  districts: probably warm rabi seasons happened to coincide with other things that raised
  the water table. The constraint costs almost nothing on the validation years (MAE 0.749 m
  against 0.747 m) and makes the lever physically sensible.
- *Change vs normal, not depth vs normal.* For Ranga Reddy the predicted May change is
  +4.39 m (deeper), last year's was +4.77 m and the 1991–2020 normal is +3.56 m, so this May
  is forecast to be a little better than last year but worse than normal. Comparing raw depths
  with 1991–2020 would mix old dug wells with new borewells (D-22).
- *Colour check by simulation.* WCAG contrast ratio = (L1 + 0.05) / (L2 + 0.05) from relative
  luminance; black on white is 21:1, the body text here is about 14:1 and the teal headings 5.1:1 (AA needs 4.5:1). For colour blindness,
  each colour is passed through the Machado matrix and the CIELAB distance between every pair
  of class colours must stay at least 10. The test passed, but looking at a simulated
  screenshot showed the teal "Normal" became grey, like "insufficient data" (distance only 11).
  Blue survives red-green colour blindness, so Normal became blue (distance 25–31).
- *Hatch from the pipeline.* Plotly choropleths cannot fill with a pattern, so the pipeline
  (which has shapely) clips diagonal lines to each district and the app draws them as lines.
- *Map click as a grid.* Streamlit only reports clicks on plotted points, so a 0.1° grid of
  points (about 11 km, finer than the weather data) is drawn; a click fills the coordinates.

**One thing that could go wrong**
- The pass mark of 10 colour-difference units is an *initial* choice, and the test alone missed
  the teal/grey problem that a person saw at once. Keep the dated manual check whenever a
  colour changes.

## Step 10: evaluation

**What was built**
- `domain/metrics.py`: MAE, RMSE, skill, interval coverage, confusion matrix, macro-F1 and a
  bootstrap that resamples whole districts.
- `models/evaluate.py`: tuning on validation years (it refuses any test-year row), the frozen
  configuration with a SHA-256 hash, the single test run in conditional and forecast mode, the
  baselines on the same rows, class scores, leave-regions-out and the hypothesis verdicts.
- `hydro evaluate tune|test|field`: the CLI refuses a second test run and refuses to retune once
  the test has run. `config/published_crop_water.csv`: cited, quoted crop water needs.
- The Evaluation page and `docs/evaluation.md`, both generated from `reports/evaluation/`.

**Why it is designed this way (with small examples)**
- *MAE and RMSE.* Truth 1, 2, 3 m and predictions 2, 2, 5 m: errors 1, 0, 2, so MAE = 3/3 =
  1.0 m and RMSE = √((1 + 0 + 4)/3) = 1.29 m. RMSE punishes the one big miss more.
- *Skill.* Model MAE 1.02 m, persistence 1.50 m: skill = 1 − 1.02/1.50 = 0.32, so the model
  removes about a third of persistence's error. H1 asked for at least 0.10.
- *Coverage.* If the truth falls inside the 80% range in 2 of 3 rows, coverage is 0.67; a
  well-calibrated 80% range gives about 0.8. The test years gave 0.67–0.69, so the app's ranges
  are too narrow for the telemetry era.
- *Macro-F1.* Per class, F1 = 2·TP / (2·TP + FP + FN), then the plain average over classes,
  so the rare High and Severe classes count as much as Normal. Example: Normal F1 0.5,
  Moderate 0.67, High 0 → macro-F1 0.39.
- *District bootstrap.* Rows from the same district are not independent, so each resample
  draws whole districts with replacement (1,000 times, seed 42) and recomputes the metric;
  the 2.5th and 97.5th percentiles give the 95% interval.
- *Freeze, commit, then test.* The configuration hash was committed at 01:27:42 UTC and the
  test ran at 01:28:04 UTC, once. The verdict rules were inside the frozen file, so a result
  could not be reinterpreted afterwards.

**One thing that could go wrong**
- The forecast (normal rain) beat the conditional mode (observed rain) on these years. That is
  a finding about these three years, not proof that rainfall does not matter; with only 200
  test rows and 57 districts, the intervals overlap.

## Step 11: hardening, measurements, documentation

**What was built**
- Privacy test: a field request with distinctive coordinates runs the real weather client (only
  the network is faked); every logger at DEBUG, the console, files and the page address are
  searched for the coordinates.
- Docker: the image now installs `libgomp1` (LightGBM needs it; the Scenarios page crashed in
  the container without it) and no longer copies the git-ignored `static/` folder.
- Tests for the size budget, the Dockerfile, the README sections and the map basemap; CI fails
  if domain coverage drops below 80% (it is 99%).
- The map sends its GeoJSON once and draws a lighter copy; README with architecture diagram,
  decisions, licences, model card and data card.
- Performance and memory measured on the live app.

**Why it is designed this way**
- *Search for the value, not for a log call.* A test that only checks "we never call
  logging" misses a library that logs a URL. Searching all output for 17.0537 catches any path.
  The weather service itself only receives 17.1, 78.1 (about 11 km), so the precise field
  never leaves the browser session.
- *One trace, one GeoJSON.* Plotly Express made one trace per class, each with its own copy
  of the 0.65 MB boundary file, so the map sent 2.4 MB every time. One trace with class codes
  (0, 1, 2, …) on a stepped colour scale sends it once (0.6 MB). For drawing, a 0.01° copy
  (about 1 km, under one pixel at this zoom) cut the vertices from 32,092 to 8,145; looking up
  which district a field is in still uses the full file.
- *Measure the floor first.* A text-only page takes 2.9 s warm on the live host, so a 3 s
  budget for a page with a map cannot be met by tuning the map alone. That is why AC-65 is
  recorded but left open for you to decide.

**One thing that could go wrong**
- The Docker check found a bug that every test missed, because the tests run on a machine
  where the OpenMP library already exists. Running the real image is the only way to catch
  "works on my machine" problems.
