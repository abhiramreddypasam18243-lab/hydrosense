# SPEC.md: HydroSense (Water Scarcity and Agricultural Water Stress Prediction for India)

**Version:** 1.5 (changes in section 24; the original 0.1 text is in Appendix A)
**Last updated:** 2026-11-30
**Methodology:** Spec-Driven Development. Every requirement has an ID, and every acceptance criterion (AC) becomes at least one automated test or one recorded measurement.

> Numbers marked *initial* (thresholds, targets, limits) are starting values. If one changes after measuring, record it in the Decisions Log (section 21). Evaluation results are **findings**, not targets: report them whichever way they fall. Data-source facts (section 4) change, so treat them as things to re-check, not guarantees.

---

## 1. Overview

A public web application that predicts groundwater-based water scarcity for districts of India one season ahead (starting with Andhra Pradesh and Telangana, D-13), estimates agricultural water stress for any field, and lets users explore "what if" scenarios.

- **Pilot region (D-13).** v1 covers the districts of Andhra Pradesh and Telangana, two drought-prone states. The pipeline is written for any state, so more states are added by adding their data, not by changing code.
- **District view (the map).** Each district is coloured by its predicted seasonal groundwater stress for the next season. Hovering a district shows the predicted groundwater depth with an uncertainty range, the stress class, and the top three factors behind the prediction. The official CGWB groundwater category, last season's rainfall anomaly and the long-term groundwater trend are extra map layers.
- **Field view (the planner).** A user clicks a field on the map (or types coordinates) and picks a crop, sowing date and irrigation method. The app runs a daily soil-water balance (FAO-56) for the season and returns the crop water need, how much of it rain covers, the irrigation needed (mm and m³), a field stress level, lower-water crop suggestions for the season, a one-year crop plan and conservation suggestions.
- **Scenario view.** The user changes rainfall, temperature, crop, irrigation method or sowing date and sees the result next to the baseline.

The design rests on three ideas:

1. **Predict something measurable.** The district model predicts the groundwater depth that CGWB will actually measure at its next benchmark reading. Predictions can therefore be scored against real observations and compared with simple baselines. An invented composite index cannot be checked, so it is not used as a prediction target.
2. **Use ML where there are labels and physics where there are none.** There is no field-level ground truth for crop water stress in India, so the field view uses the FAO-56 crop water balance, a standard, explainable formula. ML is used for the district groundwater model, where years of well observations exist.
3. **The scenario is the forecast.** Next season's rainfall is unknown when the prediction is made. Instead of pretending to know it, the app uses normal rainfall as the baseline and lets the user choose a deficit or an excess. "Prediction" and "scenario simulation" are the same mechanism.

### Aim

Build a reliable, publicly accessible web application that predicts next-season groundwater stress for Indian districts with a model that is evaluated honestly against baselines, estimates field-level agricultural water stress and irrigation need with FAO-56, suggests suitable lower-water crops and conservation measures, and lets users explore hypothetical rainfall, temperature, crop and irrigation scenarios on an interactive map.

### Inputs

**From the user (in the app)**

| Input | Details |
| --- | --- |
| District | Chosen on the map or by name search |
| Field location | A map click or latitude/longitude; must lie inside India |
| Crop | From the crop catalogue (section 7.5) |
| Sowing date | Defaults to the usual sowing window of the chosen crop and season |
| Irrigation method | Rain-fed, flood/surface, sprinkler or drip; irrigated fields also give the water source (groundwater or surface water) |
| Field area | Optional, in hectares; used to turn mm into m³ |
| Soil texture | Optional override of the soil fetched for the location |
| Scenario levers | Rainfall change, temperature change, crop, irrigation method, sowing date (section 8) |

**Fetched by the system (never typed by the user)**

| Data | Used for |
| --- | --- |
| Groundwater levels from CGWB monitoring wells | District model target and features, trends |
| CGWB groundwater resource assessments (stage of extraction, category) | Official category layer and a static feature |
| Gridded rainfall and temperature (IMD) | District seasonal rainfall, anomalies, model features |
| Daily point weather (NASA POWER) | Reference evapotranspiration and rainfall for the field water balance |
| Soil properties (SoilGrids, or a texture table) | Soil water-holding capacity for the water balance |
| Crop parameters (FAO-56 tables) | Crop coefficients, stage lengths, rooting depth |
| District crop statistics | Context such as irrigated share and main crops |
| District boundaries | The map, and spatial joins of wells and grids to districts |

The crop water demand for a soil and crop is **calculated** (section 7.2), not entered.

### Outputs

| Output | Details |
| --- | --- |
| District stress map | Predicted seasonal groundwater stress class for every district with data; layers for official category, rainfall anomaly and trend |
| District prediction | Next-season groundwater depth (m below ground) with an 80% range, change from the last reading, stress class |
| Key factors | Top three factors for each district prediction (SHAP), and a water-balance breakdown for each field result |
| Groundwater trends | Per-district trend in m/year (Sen's slope) with Mann–Kendall significance, and historic series |
| Historic analysis | Seasonal rainfall with IMD categories, groundwater series, official category history |
| Comparisons | District vs district, season vs the same season last year and vs normal, scenario vs baseline, crop vs crop |
| Field stress | Deficit ratio, field stress class, net and gross irrigation need (mm, m³) |
| Crop suggestions and plan | Ranked suitable crops for the season with water need and reasons; a one-year plan |
| Conservation suggestions | Rule-based tips with computed water savings where possible |
| Insights | Short, templated text summaries of each result |
| Evaluation results | Error metrics against baselines with confidence intervals, interval coverage, class F1 |
| Deployed app | A public URL, with no login |

## 2. Goals, Scope and Non-Goals

**Goals**
1. A reproducible data pipeline from open sources, with a data manifest and a quality-control report.
2. A district groundwater model that predicts the next CGWB benchmark reading with an uncertainty range and explanations.
3. Clear, defined stress classes and the official CGWB categories, kept separate.
4. A field water balance (FAO-56) with field stress and irrigation need.
5. Crop suggestions, a one-year crop plan and conservation suggestions that are explainable.
6. Scenario simulation that never pretends to extrapolate beyond the data.
7. Historic analysis, trends and comparisons.
8. An interactive map and dashboard with a clean, accessible UI.
9. An honest evaluation against baselines with a time-based split.
10. A tested, documented, publicly deployed system.

**Non-goals (v1)**
- Surface water and reservoir storage, drinking-water supply, floods.
- IoT sensors or real-time field measurements.
- Market prices, profit or yield prediction.
- States other than Andhra Pradesh and Telangana in v1 (added after the pilot, D-13).
- Sub-district (block, village) resolution.
- User accounts, saved farms, notifications.
- Languages other than English (stretch).
- Agronomic advice: outputs are advisory (section 14).

**Target users**
- **Primary:** water planners, researchers and students who use the district view and scenarios.
- **Secondary:** farmers and extension workers who use the field planner (simple wording, units explained).

## 3. Definitions (D-01)

| Term | Meaning in this project |
| --- | --- |
| **Water scarcity** | Not enough water available to meet demand. In v1 it is measured through groundwater availability, because groundwater supplies most irrigation in India. |
| **Water stress** | Pressure on the resource: how much is used relative to how much is renewably available. CGWB measures it as the stage of extraction. |
| **Agricultural water stress** | A crop's water need is not met by rain and soil water (rain-fed) or by reliable irrigation (irrigated). |
| **Stage of extraction (SoE)** | CGWB: annual groundwater extraction ÷ annual extractable groundwater resource × 100%. |
| **Official CGWB category** | CGWB categorises assessment units (mandals, blocks), not districts: Safe (SoE ≤ 70%), Semi-critical (70–90%), Critical (90–100%), Over-exploited (> 100%); some units are Saline. At district level CGWB publishes the district SoE and the number of units in each category. The app's district category is **derived** from the district SoE with the same thresholds and labelled as derived (D-17). |
| **Depth to water level** | Metres below ground level (m bgl). A larger depth means less accessible groundwater. |
| **Benchmark readings** | CGWB measures wells about four times a year. v1 predicts the **pre-monsoon (May)** and **post-monsoon (November)** readings. |
| **Water year** | June of year *y* to May of year *y + 1*. |
| **Seasons** | Kharif (June–October), Rabi (November–March), Zaid (March–June). |
| **Prediction window** | The months between the last reading and the target reading: June–October for a November target, November–April for a May target. |
| **Rainfall anomaly** | (Season rainfall − normal) ÷ normal × 100%. The normal is the mean over the base period (open question; 1991–2020 suggested). |
| **IMD rainfall category** | Large excess (≥ +60%), Excess (+20% to +59%), Normal (−19% to +19%), Deficient (−20% to −59%), Large deficient (−60% to −99%), No rain (−100%). Anomalies are rounded to whole percent first. |
| **ET0** | Reference evapotranspiration (mm/day), FAO-56 Penman–Monteith. |
| **Kc, ETc** | Crop coefficient; crop evapotranspiration ETc = Kc × ET0. |
| **TAW, RAW** | Total and readily available soil water in the root zone (mm), FAO-56 chapter 8. |
| **Deficit ratio R** | 1 − (Σ actual crop ET ÷ Σ ETc) over the season for a rain-fed crop, from 0 (no deficit) to 1. |
| **Predicted seasonal stress (PSS)** | The class of the predicted depth within the district's own history for that season (section 7.1, D-11). |

## 4. Data Sources and Facts to Re-check

| Dataset | Provider | Variables | Resolution | Use |
| --- | --- | --- | --- | --- |
| Groundwater levels | CGWB, via India-WRIS | Depth to water level per well and date | Well points, ~4 readings per year | Target, features, trends |
| Groundwater resource assessments | CGWB (published reports and tables) | Stage of extraction, category | District / assessment unit, about every 1–2 years | Official layer, static feature |
| Gridded rainfall | IMD (via the `imdlib` package) | Daily rainfall | 0.25° | District seasonal rainfall, anomalies |
| Gridded temperature | IMD (via `imdlib`) | Daily Tmax, Tmin | 1° | District features |
| Point weather | NASA POWER API | Daily Tmax, Tmin, humidity, wind, solar radiation, rainfall | ~0.5° | Field ET0 and rainfall |
| Soil | ISRIC SoilGrids | Texture; water retention where available | 250 m | Field TAW |
| Crop parameters | FAO-56 (Allen et al., 1998), tables 11, 12, 22 | Kc, stage lengths, rooting depth, depletion fraction p | Per crop | Field water balance |
| Crop statistics | ICRISAT District Level Database; data.gov.in crop production statistics | Area, irrigated area by crop and season | District, yearly | Context, crop catalogue checks |
| District boundaries | One fixed file (open question) | Polygons | District | Map, joins |

**Checked 2026-11-29 from the development machine:** NASA POWER, IMD Pune, India-WRIS, CGWB, geoBoundaries, GitHub and Open-Meteo were reachable; the SoilGrids REST API timed out, so soil comes from a downloaded SoilGrids raster or the FAO-56 texture table.

**Verified 2026-11-29 by downloading samples:**
- *Boundaries:* the LGD district file (D-15) has the 2022 set of 26 Andhra Pradesh districts and Telangana's 33, with LGD codes. Andhra Pradesh created two more districts (Polavaram, Markapuram) in December 2025; no open boundary file has them yet.
- *Groundwater:* India-WRIS has a public API (`https://indiawris.gov.in/Dataset/Ground%20Water%20Level`, no key) returning per-well depth, coordinates and dates, with CGWB manual readings four times a year from 1994 and 6-hourly telemetry in recent years. It expects pre-2022 district names, and some stations carry the wrong district label, so every well is placed by its coordinates (point in polygon). Its licence terms are not stated. Telemetric stations report depth below ground as a **negative** number (98.7% of telemetric readings negative, median −7.3 m; manual readings 0.3%, median +4.5 m), so their sign is flipped to the manual convention.
- *CGWB:* yearbooks and the groundwater resource assessments (2004 to 2025) are PDFs only; table rows wrap, so they are read with pdfplumber by cell position (D-18), and every row is checked against its own columns (SoE = extraction ÷ extractable resource). Parsed: 2009 and 2011 (22 districts of undivided Andhra Pradesh), 2013 (13 + 9), 2017 (13 + 31), 2022–2025 (the current 26 + 33, matched to the boundaries through `config/name_crosswalk.csv`); all 346 rows self-consistent. The 2004 report is scanned (no text) and the 2020 table could not be read. At district level 56 of 59 districts are Safe in 2025: averages hide stressed mandals, so the share of critical and over-exploited units (Annexure III-B) belongs in the official layer.
- *Data gap:* there are no May 2020 targets, no readings for water year 2020 and no November 2021 targets (probably COVID-era field disruption); since 2023 nearly all readings are telemetry (all 682 wells read in November 2025).
- *IMD:* gridded rainfall (0.25°) and temperature (1°) download for 1901 to 2025 through the URLs that `imdlib` uses; cite Pai et al. (2014).
- *SoilGrids:* WCS fails on the server; texture tiles (250 m) and water-retention layers (1 km and 5 km only) download from `files.isric.org` (CC BY 4.0). The 1 km files answer HTTP range requests, so only the pilot window is read. Built-up areas (town centres) and water bodies are no-data in SoilGrids, so a field there needs a fallback (nearest valid pixel or the texture table).
- *Raw data location:* raw and processed data live outside the repository and outside OneDrive (`HYDROSENSE_DATA`, here `C:\Users\abhir\hydrosense-data`); manifest paths are relative to it.

**Facts to re-check before step 2 (record the date checked):**
- How CGWB well data can be downloaded from India-WRIS (bulk or per state), for which years, and under what terms.
- Whether `imdlib` still downloads IMD gridded data, and for which years.
- NASA POWER API rate limits and whether a key is required (none at the time of writing).
- Whether the SoilGrids REST API is available; otherwise use a downloaded raster for India or the texture table.
- The licence and attribution text for every dataset (for example, SoilGrids is CC-BY 4.0).
- The hosting platform's memory, storage and sleep limits (section 13).

**Boundaries (D-05, D-15):** one district boundary file is used everywhere, and its source, vintage and licence are recorded in the manifest. In the pilot this matters a lot: Telangana was formed from Andhra Pradesh in 2014, Telangana created new districts in 2016, and Andhra Pradesh reorganised its districts in 2022. Well, rainfall and soil data are joined spatially, so they fit the current boundaries; name-keyed tables need the crosswalk. The map must show India's external boundaries as officially depicted by the Survey of India.

## 5. Spatial and Temporal Framework

- **Spatial unit:** the district (D-05). Wells and grid cells are joined to districts **spatially** (point in polygon; area-weighted overlap), so they work with any boundary vintage. Tables keyed by district name (assessments, crop statistics) are joined through a **name crosswalk**, with every unmatched name listed in the QC report.
- **Grid to district:** a district's value is the area-weighted mean of the grid cells it overlaps.
- **Wells to district:** a district's level is the median over its valid wells. The district **change** between two readings is the median over wells that have both readings ("paired wells"). This avoids false jumps when wells are added to or dropped from the network.
- **Prediction date:** the date of the last reading before the window (May for a November target, November for a May target). Every non-scenario feature must use only information up to that date; the leakage guard enforces it.
- **Prediction horizon (D-04):** the next benchmark reading (May or November). Rainfall and temperature in the prediction window are **scenario inputs**: normal by default, or changed by the user.
- **Field time frame:** one cropping season from the sowing date. Days up to yesterday use observed NASA POWER weather; later (or missing) days use the **district's** daily climatology from NASA POWER 2005–2024 (*initial*, D-23), with the scenario's rainfall and temperature changes applied to those days only.

## 6. Data Pipeline

Commands (one CLI, each step idempotent):

| Command | Does |
| --- | --- |
| `hydro fetch` | Downloads raw data into `data/raw/` (never modified afterwards) and writes the manifest entry with a SHA-256 hash |
| `hydro build` | Cleans, runs quality control, aggregates to districts and seasons, writes `data/processed/` and the QC report |
| `hydro features` | Builds the model feature table with the leakage guard |
| `hydro train` | Trains the models and writes a model registry entry |
| `hydro evaluate` | Runs the evaluation (section 9) |
| `hydro export` | Writes the app artefacts: predictions for the next season and standard scenarios, trends, simplified GeoJSON |

**Quality control rules (*initial*):**
- Wells with missing or invalid coordinates, or coordinates outside India, are dropped and counted.
- A reading more than 5 median absolute deviations from that well's own median is flagged and excluded (MAD floored at 0.1 m; wells with at least 5 readings).
- A depth outside −10 m to 200 m is physically implausible and is flagged in any well.
- Telemetric wells are reduced to the median of their readings in each benchmark month.
- A district-season with fewer than 3 paired wells has no target and shows "insufficient data" in the app.
- A district with fewer than 10 years of same-season history has no percentile class ("insufficient history").

## 7. Models and Methods

### 7.1 District groundwater model (D-02, D-04, D-06, D-11)

- **Target:** the paired-well median change in depth, Δ (m), from the last reading to the target reading. The predicted level is the last district median + Δ. Predicting the change, not the level, lets one model work for districts with very different depths.
- **Rows:** one per district × water year × target season (May or November).
- **Features (all known before the target date, except the declared scenario inputs):**
  - last district median depth; depth at the same season last year; change over the last year
  - the most recent off-season reading **before** the window: January for a November target, August for a May target (the other one lies inside the window and would leak)
  - window rainfall (mm) and window rainfall anomaly (%): **scenario inputs**
  - window mean Tmax and Tmin anomaly: **scenario inputs**
  - previous window's rainfall anomaly
  - long-term mean depth for the district and season
  - (not in v1, D-19) official category and SoE: a consistent history for the current districts exists only from 2022
  - district centroid latitude and longitude, target season flag
- **Model (D-21):** one LightGBM model per target season (May, November), squared-error loss, so each has its own baseline. LightGBM forbids monotonic constraints with its quantile objective, so the 0.1, 0.5 and 0.9 quantiles are the central estimate plus the empirical quantiles of its out-of-fold errors (folds of whole water years), per season. The three bands are parallel shifts, so they never cross and all stay monotonic in rainfall.
- **Monotonic constraints (D-08, D-29):** more window rainfall can never give a deeper predicted water level (constraint −1 on the rainfall features), and a warmer window can never give a shallower one (constraint +1 on the Tmax and Tmin anomalies).
- **Stress class (PSS, D-11 updated by D-22):** the percentile of the predicted median seasonal **change** within the district's own paired-well changes for the same season in the base period (a bigger May decline or a weaker November recharge than usual is stress). Depths are not compared, because the network moved from shallow dug wells to deeper telemetry borewells:

  | Percentile | Class |
  | --- | --- |
  | < 70 | Normal |
  | 70 to < 85 | Moderate |
  | 85 to < 95 | High |
  | ≥ 95 | Severe |

  The official CGWB category is **not** derived from the prediction. It depends on extraction, which is not predicted, so it is shown as its own layer.
- **Key factors:** TreeSHAP contributions from LightGBM (`pred_contrib`, the same algorithm as SHAP's TreeExplainer) on the season's model; the median offset is part of the base value, so contributions plus base value equal the median exactly. The top three by absolute value are shown in plain words with a direction ("monsoon rainfall 23% below normal → deeper by 1.4 m").

### 7.2 Field water balance (D-03, D-12)

1. **ET0:** FAO-56 Penman–Monteith from NASA POWER daily data. If an input is missing, the Hargreaves equation is used and the method is shown.
2. **Kc curve:** FAO-56 single crop coefficient. It is constant in the initial stage, linear through development, constant at mid-season and linear in the late stage, using the stage lengths from the crop catalogue.
3. **ETc** = Kc × ET0 for each day.
4. **Soil:** TAW = 1000 × (θFC − θWP) × Zr, with θFC and θWP from SoilGrids water retention (1 km, five layers weighted by thickness down to Zr, sampled to a 0.05° grid; a town point uses the nearest rural cell within about 20 km) or from the FAO-56 texture table (Table 19), and the rooting depth Zr from the crop catalogue. RAW = p × TAW, with p adjusted daily: p = p_table + 0.04 (5 − ETc), limited to 0.1–0.8 (FAO-56 Table 22 footnote). The season starts at field capacity.
5. **Daily root-zone balance (FAO-56 chapter 8):** depletion Dr(i) = Dr(i−1) − rain(i) − irrigation(i) + ETa(i), kept between 0 and TAW. Water above field capacity becomes deep percolation. Runoff and capillary rise are ignored (assumption). The stress coefficient is Ks = (TAW − Dr) ÷ ((1 − p) × TAW) when Dr > RAW, otherwise 1. ETa = Ks × ETc.
6. **Rain-fed result:** the deficit ratio R = 1 − ΣETa ÷ ΣETc.
7. **Irrigation need:** the net irrigation that keeps Dr ≤ RAW: the smallest such amount, so a day that would end above RAW is topped up to RAW (D-27). Gross = net ÷ efficiency, with field application efficiencies surface (flood) 0.60, sprinkler 0.75, drip 0.90 (Brouwer, Prins and Heibloem 1989, FAO Training Manual 4, Annex I, Table 8). Volume (m³) = mm × hectares × 10.
8. **Field stress class:**

   | Situation | Class |
   | --- | --- |
   | Rain-fed | From R: Low (< 0.25), Moderate (0.25 to < 0.50), High (0.50 to < 0.75), Severe (≥ 0.75) |
   | Irrigated, R < 0.25 | Low (rain covers most of the need) |
   | Irrigated from groundwater, R ≥ 0.25 | The district's PSS class mapped Normal → Low, Moderate → Moderate, High → High, Severe → Severe; "Unknown" if the district has insufficient data |
   | Irrigated from surface water, R ≥ 0.25 | Moderate, with a note that surface water is not modelled in v1 |

9. **Breakdown:** a chart shows ETc, rain used, soil water used, irrigation needed and unmet deficit for the season.

**Known limitation:** for paddy, FAO-56 ET does not include water for puddling, ponding and percolation, so the paddy need is underestimated. A notice is shown whenever rice is chosen (open question).

### 7.3 Trends and historic analysis

- For each district and season: the **Regional Kendall test** (Helsel and Frans, 2006) over the wells with at least 10 years of readings in that season (at least 3 such wells, else "insufficient history"): Mann–Kendall S and variance summed over wells, slope = median of all within-well pairwise slopes (m/year). Comparisons stay within a well, so the changing network cannot bias the trend (D-20). Wells are treated as independent, so p-values are somewhat optimistic. The label is "Falling water table" (slope > 0 and p < 0.05), "Rising water table" (slope < 0 and p < 0.05) or "No significant trend".
- Historic series: the four readings a year, seasonal rainfall with IMD category colours, and the official category history.

### 7.4 Comparisons

District vs district (up to 3 on shared axes), predicted season vs the same season last year and vs normal, scenario vs baseline, and crop vs crop (water need for the same field).

### 7.5 Crop catalogue, suggestions and plan (D-09)

- **Catalogue** (`config/crops.csv`, D-24): 11 crops whose stage lengths, Kc and rooting depth are all in FAO-56 Tables 11, 12 and 22 (rice, wheat, maize, sorghum, pearl millet, groundnut, cotton, soybean, sugarcane, lentil, sunflower), read from the FAO web edition on 2026-11-29; India-specific Table 11 rows are used where they exist; ranges become midpoints, blank Kc ini takes the crop group's value. Chickpea and tur have Kc but no stage lengths in FAO-56, so they wait for a cited source. Suitability (`config/crop_suitability.csv`, D-25, D-26): temperature and soil ranges from FAO EcoCrop (UKCEH copy of the database, cross-checked with the Recocrop copy), seasons and season start months from MIRCA2000 for Andhra Pradesh (Portmann et al. 2010). **Every value cites its source.**
- **Eligibility (D-25):** the season matches (MIRCA2000; sugarcane is a whole-year crop and is not a seasonal suggestion), the field's topsoil texture group (USDA class from SoilGrids sand/silt/clay, grouped light/medium/heavy) is in the crop's EcoCrop **absolute** texture range, and the mean temperature over the crop's growing period (district climatology) is inside its EcoCrop **absolute** range; the reason says whether it is also inside the optimal range. Default sowing is the 15th of the MIRCA2000 season start month (D-26).
- **Ranking:** the eligible crops are run through the field water balance and ranked by gross irrigation need (ascending), with ties broken by R. Each suggestion shows the need (mm, m³), R and a one-line reason. When the district PSS is High or Severe, crops above the season's median need get a "high water use" badge.
- **One-year plan:** one crop per season (Kharif, Rabi, optional Zaid), defaulting to the top-ranked crop. The user can swap crops; the annual totals and the difference from another plan update.
- No market data and no Kaggle "crop recommendation" dataset: its provenance is unknown.

### 7.6 Conservation suggestions

A rule catalogue (`config/rules.toml`, read with Python's built-in `tomllib`) in which each rule has a structured trigger, a tip, a rationale, a source, and examples it must fire for and stay silent for. Examples: flood irrigation with R ≥ 0.25 → drip or sprinkler; district Over-exploited or PSS Severe → recharge structures and avoiding high-water summer crops; high ET season → mulching. Savings that can be computed (for example, a change of irrigation method or crop) come from the water balance and are never hard-coded.

### 7.7 Insights

Templated sentences filled from results, for example: *"Predicted pre-monsoon depth in Kolar: 18.2 m (80% range 16.9–19.8 m), 2.1 m deeper than last year. Main factor: last monsoon's rainfall was 23% below normal."* The same inputs always give the same text.

## 8. Scenario Simulation (D-08)

| Lever | Range (*initial*) | Affects |
| --- | --- | --- |
| Window rainfall change | −40% to +40%, step 5% | District model and field balance |
| Temperature change | 0 to +2 °C, step 0.5 | District model and field ET0 (humidity held constant) |
| Crop | Catalogue | Field balance |
| Irrigation method | Rain-fed, flood, sprinkler, drip | Field balance |
| Sowing date | ±30 days from the default | Field balance |

- **Clamping:** for the district model, the scenario rainfall and temperature are clamped to the range seen for that district and season in training. When a value is clamped, the app says so and shows the value used. Tree models cannot extrapolate: beyond the training range their output goes flat, which would look like "no effect".
- **Consistency:** less rainfall never gives a shallower predicted depth (monotonic constraint) and never gives a smaller field deficit (physics); a warmer season never gives a shallower predicted depth (D-29).
- **Display:** baseline and scenario side by side, with the differences (m, class change, mm, m³).
- **Sharing:** the scenario state is stored in URL query parameters, so a link reproduces it.
- **Precomputed:** baseline (normal), −20% and +20% rainfall for every district. Other values are computed on demand from the exported model, its next-season feature rows and the training ranges (LightGBM runs in the app; no training online).
- **Field in a scenario (D-28):** a typical field at the district's representative point, for the current or next occurrence of the chosen season, so a shared link carries no one's coordinates. The baseline is the chosen crop and method, sown on the default date, with normal weather; the scenario's crop, method and sowing shift change only the scenario side. The field's groundwater class on each side uses that side's district class.

## 9. Evaluation Design (D-07)

### 9.1 Split
- By **water year**, never shuffled. Test = the last 3 complete water years with data (both targets present), validation = the 2 complete years before them, train = all earlier years. Incomplete years in between (2019–2021, see section 4) are in none of the three.
- Hyperparameters are tuned on validation only. The test set is used **once**, on the frozen configuration, whose hash is recorded.

### 9.2 Systems compared
- **Persistence:** Δ equal to the change over the same window last year.
- **Climatology:** Δ equal to the district's mean change for that season over the training years.
- **The model** in two modes:
  - **conditional:** observed window rainfall and temperature, answering "how good is the model if the scenario is right?"
  - **forecast:** normal window rainfall and temperature, giving the true one-season-ahead skill.

### 9.3 Metrics
- MAE and RMSE (m) of the predicted level; skill = 1 − MAE(model) ÷ MAE(persistence).
- Coverage of the 80% range (a well-calibrated model gives about 0.8).
- PSS class macro-F1 and confusion matrix, compared with persistence classes.
- 95% confidence intervals from a bootstrap that resamples districts (1,000 resamples, fixed seed).
- **Secondary:** grouped cross-validation leaving whole regions out, for generalisation to unseen areas. In the two-state pilot the groups are the two states plus spatial blocks of neighbouring districts.

### 9.4 Hypotheses
- **H1:** In conditional mode, the model's test MAE is at least 10% (*initial*) lower than persistence.
- **H2:** In forecast mode, the model's test MAE is lower than climatology.

Both are reported with intervals whichever way they fall. Decision rules, fixed before the test run (D-31): a hypothesis is *supported* if its point estimate passes the line and *conclusive* if the whole 95% interval does.

### 9.7 Results (single test run, 2026-11-30; full report in `docs/evaluation.md`)
Frozen configuration `d6299b5e3ec2` (num_leaves 7, min_data_in_leaf 40, learning_rate 0.03; validation MAE 0.717 m), committed before the run. Test water years 2022–2024, 200 district-seasons in 57 districts. MAE: persistence 1.50 m, climatology 1.11 m, model conditional 1.02 m (0.87–1.16), model forecast 0.99 m (0.87–1.10). **H1 supported, conclusive** (skill 0.32, 0.22–0.40). **H2 supported, conclusive** (climatology − model 0.12 m, 0.01–0.24). 80% range coverage 0.67 (conditional) and 0.69 (forecast): too narrow on the telemetry-era test years. Class macro-F1 0.39 (model) against 0.22 (persistence). Leaving out a state or block: skill 0.28–0.51 against persistence. Field check: kharif ETc 18–34% below the Anantapur CROPWAT values of Babu et al. (2014); groundnut inside the field-measured 455–600 mm.

### 9.5 Field model checks
- ET0 matches the FAO-56 chapter 4 worked examples within ±0.1 mm/day.
- For at least 3 crop–region pairs, the seasonal crop water need is compared with published values (cited). This is a finding, not a target.

### 9.6 Honest reporting
The report states data gaps per state, the coarse resolution of the weather data, clamping, the paddy limitation, boundary issues, and the fact that the forecast mode depends on normal rainfall.

## 10. Data Model

Stored as Parquet and queried with DuckDB.

| Table | Key columns |
| --- | --- |
| `districts` | district_id, name, state, geometry, area_km2, boundary_vintage |
| `name_crosswalk` | source, source_name, source_state, district_id, note |
| `wells` | well_id, lat, lon, district_id |
| `well_readings` | well_id, date, season_tag (Jan/May/Aug/Nov), depth_m_bgl, qc_flag |
| `district_season_gw` | district_id, water_year, season, median_depth_m, paired_change_m, n_wells, n_paired |
| `climate_district_season` | district_id, water_year, window, rain_mm, rain_normal_mm, anomaly_pct, imd_category, tmax_mean, tmin_mean |
| `gw_assessment` | district_id, assessment_year, soe_pct, category, source_doc |
| `features` | district_id, water_year, season, feature columns, target_change_m |
| `predictions` | district_id, water_year, season, scenario_id, q10, q50, q90 (level and Δ), pss_percentile, pss_class, top_factors (JSON), model_version |
| `trends` | district_id, season, n_years, sen_slope_m_per_yr, mk_p, label |
| `crops` | crop, seasons, sowing window, kc_ini, kc_mid, kc_end, stage lengths, root_depth_m, p, soil_textures, t_min, t_max, sources |
| `rules` | rule_id, trigger, tip, rationale, source |
| `data_manifest` | dataset, provider, url, licence, variables, coverage, downloaded_at, sha256 |
| `model_registry` | version, trained_at, data_hash, features, params, validation metrics, test metrics |

## 11. Architecture

```
            OFFLINE (run on a laptop; later a scheduled job)
 open sources ──► hydro fetch ──► data/raw (immutable) ──► hydro build ──► data/processed
                                                                    │
                                    hydro features ──► hydro train ──► hydro evaluate
                                                                    │
                                                              hydro export
                                                                    ▼
                                       artefacts/ (predictions, trends, models, GeoJSON)
                                                                    │
            ONLINE (the deployed app)                               ▼
 browser ◄──► Streamlit app ── reads artefacts (fast, no training online)
                     │
                     └── field planner ──► NASA POWER / SoilGrids (cached; fallback to climatology)
```

**Technology stack (D-10):** Python 3.12, pandas, GeoPandas, xarray, `imdlib`, LightGBM, SHAP, `pymannkendall`, DuckDB and Parquet, Streamlit with pydeck or Plotly maps, rasterio and pdfplumber (pipeline only, D-16, D-18), LightGBM with its built-in TreeSHAP (also in the app, for on-demand scenarios), pytest, ruff, GitHub Actions; hosted on Azure App Service (Linux).

**Code layout:**
```
hydrosense/
  domain/      pure functions: fao56, waterbalance, classes, trends, crops, rules, insights, metrics
  pipeline/    fetch, clean, aggregate, features
  models/      train, predict, explain
  app/         Streamlit pages
config/        crops.csv, rules.yaml, settings.toml
data/raw/      (git-ignored)   data/processed/   artefacts/
tests/         unit, property, pipeline (fixtures), app
```

## 12. Dashboard and UI

| Page | Contents |
| --- | --- |
| **Map** (home) | All-India choropleth with layers (PSS default, official category, rainfall anomaly, trend), legend, district search, tooltips |
| **District** | Groundwater series with trend line, rainfall series with IMD categories, next-season prediction with range, key factors, official category history, insights |
| **Field planner** | Map click or coordinates; crop, sowing date, irrigation method, optional area and soil; stress class, R, irrigation need, breakdown chart, crop suggestions, plan, tips |
| **Scenarios** | Levers, baseline vs scenario, clamping notices, shareable link |
| **Compare** | Up to 3 districts, season vs normal, crop vs crop |
| **Evaluation** | Section 9 tables and plots, model version |
| **About and data** | Sources, licences and attributions, method summary, limitations, disclaimer, data snapshot date |

**UI rules:** a clean, consistent theme. Class colours are colour-blind safe and always paired with a text label: every pair of class colours in a palette differs by at least ΔE 10 (CIE76, *initial*) for normal vision and for simulated protanopia, deuteranopia and tritanopia (Machado et al. 2009, severity 1.0, applied in linear RGB), and text meets WCAG AA (4.5:1). Every number has units, every prediction shows its range, and every result says which season and year it is for. "Insufficient data" is shown in grey with a diagonal hatch (lines exported by the pipeline, since Plotly choropleths have no fill patterns), never as a fake value. The layout works at phone width.

## 13. Deployment

- **Host (D-10):** Azure App Service (Linux, Python 3.12) in a region the IISc Azure for Students tenant allows (India South Central). It can share the existing B1 App Service plan of the IPL auction app at no extra cost, or use its own plan (open question). Web sockets must be on (Streamlit needs them); the startup command runs Streamlit on the port App Service provides.
- **Deploy:** a PowerShell script (`deploy/azure.ps1`) builds a zip with forward-slash paths and runs a zip deploy with the Azure CLI. The app shows its build id so a deploy can be checked. Creating any Azure resource needs the owner's approval.
- **Code:** a public GitHub repository (D-14); CI runs in GitHub Actions. The app needs no API keys or secrets.
- **Size budget (*initial*):** deployed artefacts ≤ 150 MB; the district GeoJSON is simplified to ≤ 10 MB.
- **Memory budget:** peak memory measured during the demo journey; ≤ 700 MB *initial*, because a shared B1 plan has 1.75 GB for all its apps.
- **Local:** a Dockerfile runs the same app at `http://localhost:8501`.
- **Refresh:** the pipeline runs on demand; a scheduled monthly refresh is a stretch goal.

## 14. Privacy and Responsible Use

- No accounts. Field coordinates are kept only in the session and cache, and are not logged or stored.
- A disclaimer on the field planner and scenario pages: *"Estimates for planning and learning, based on public data with known gaps. Not agronomic or official advice."*
- Data attribution as each licence requires.
- Official India boundaries on the map (section 4).
- External API calls are cached and limited, to respect provider limits.

## 15. Functional Requirements

| ID | Requirement |
| --- | --- |
| FR-01 | Data acquisition from open sources with a manifest |
| FR-02 | Cleaning, quality control and aggregation to districts and seasons |
| FR-03 | District groundwater prediction with uncertainty, without leakage |
| FR-04 | Stress classes, kept separate from official categories |
| FR-05 | Key factors for each prediction |
| FR-06 | Trends and historic analysis |
| FR-07 | Field water balance, field stress and irrigation need |
| FR-08 | Crop suggestions and one-year plan |
| FR-09 | Conservation suggestions |
| FR-10 | Scenario simulation |
| FR-11 | Comparisons and insights |
| FR-12 | Interactive map and dashboard pages |
| FR-13 | Public deployment |
| FR-14 | Evaluation |
| FR-15 | Privacy, responsible use and quality |

## 16. Acceptance Criteria

### Data and pipeline
- [x] **AC-01** (FR-01) Every dataset has a manifest entry: provider, URL, licence, variables, coverage, download date and SHA-256.
- [x] **AC-02** (FR-01) Raw files are never modified. Running `hydro build` twice on the same raw files gives identical processed files (same hashes).
- [x] **AC-03** (FR-02) One boundary file is used everywhere; every district has a unique ID; the vintage is recorded.
- [x] **AC-04** (FR-02) Grid-to-district values are area-weighted. A synthetic district covering half a cell of value 10 and half a cell of value 20 gets 15.
- [x] **AC-05** (FR-02) Wells are assigned to districts by point in polygon. Wells with invalid coordinates or outside India are dropped and counted in the QC report.
- [x] **AC-06** (FR-02) Readings more than 5 MADs from the well's median are flagged and excluded (unit test with a planted outlier).
- [x] **AC-07** (FR-02) The district change uses paired wells. A fixture where a deep well joins the network shows no artificial jump in the change.
- [x] **AC-08** (FR-02) A district-season with fewer than 3 paired wells has no target, and the app shows "insufficient data".
- [x] **AC-09** (FR-02) Name-keyed tables join through the crosswalk; every unmatched name is listed in the QC report.
- [x] **AC-10** (FR-06) Rainfall anomalies and IMD categories are correct at the boundaries: −19.4% → Normal, −19.6% → Deficient (rounds to −20%), +20% → Excess, −60% → Large deficient, −100% → No rain.
- [x] **AC-11** (FR-02) The whole pipeline runs with one command on a small fixture region, with no network, in under 5 minutes in CI.
- [x] **AC-12** (FR-02) Each build writes a QC report: wells, readings, dropped and flagged counts, and districts with data per season.

### District model
- [x] **AC-13** (FR-03) The leakage guard fails the build if any non-scenario feature is dated on or after the target reading date (test with a planted leak).
- [x] **AC-14** (FR-03) No assessment-derived model feature in v1 (D-19); if one is added later, it uses only assessments published before the target year.
- [x] **AC-15** (FR-03) The model outputs the 0.1, 0.5 and 0.9 quantiles of Δ; level = last median + Δ; q10 ≤ q50 ≤ q90 always (property test).
- [x] **AC-16** (FR-03) Lowering window rainfall never gives a shallower predicted median depth (property test over 200 random rows and a grid of rainfall values).
- [x] **AC-17** (FR-03) Training twice with the same data and seed gives identical predictions.
- [x] **AC-18** (FR-03) Each trained model has a registry entry: version, data hash, features, parameters, metrics.
- [x] **AC-19** (FR-04) PSS classes at the boundaries: 69.9 → Normal, 70 → Moderate, 85 → High, 95 → Severe; fewer than 10 years of history → "insufficient history".
- [x] **AC-20** (FR-04) The official category is shown only from assessments and is never derived from a prediction.
- [x] **AC-21** (FR-05) Each prediction lists its top three SHAP factors with plain-language labels and directions; the base value plus the SHAP values equals the prediction within 1e-6.
- [x] **AC-22** (FR-03) Artefacts contain predictions for every district with data for the next season under baseline, −20% and +20% rainfall.

### Trends and historic analysis
- [x] **AC-23** (FR-06) A synthetic series falling 0.5 m/year with noise (fixed seed) gives a Sen's slope of 0.5 ± 0.05 and p < 0.05; a flat series with noise gives "No significant trend".
- [x] **AC-24** (FR-06) Trends are computed only with at least 10 years of data (per well; at least 3 such wells per district, D-20); otherwise "insufficient history".
- [x] **AC-25** (FR-06) The district page shows the groundwater series, the rainfall series with IMD categories and the official category history.

### Field water balance
- [x] **AC-26** (FR-07) The ET0 Penman–Monteith function matches the FAO-56 chapter 4 worked examples within ±0.1 mm/day.
- [x] **AC-27** (FR-07) Hargreaves is used only when a Penman–Monteith input is missing, and the result names the method used.
- [x] **AC-28** (FR-07) The Kc curve is correct at every stage boundary for a fixture crop.
- [x] **AC-29** (FR-08) Every crop row has all required fields and a source for each value (schema test).
- [x] **AC-30** (FR-07) TAW comes from SoilGrids water retention or the FAO-56 texture table, and the source is shown; a user soil override replaces it.
- [x] **AC-31** (FR-07) Depletion always stays between 0 and TAW, and the water balance closes (rain + irrigation − ETa − deep percolation = change in storage, within 0.1 mm) (property test).
- [x] **AC-32** (FR-07) Ks equals 1 when Dr ≤ RAW and follows the FAO-56 formula otherwise (unit test).
- [x] **AC-33** (FR-07) R is in [0, 1]; R = 0 for a fixture where rain meets ETc every day; R never decreases when rainfall decreases (property test).
- [x] **AC-34** (FR-07) Gross need = net ÷ configured efficiency; 1 mm over 1 ha = 10 m³ (unit tests).
- [x] **AC-35** (FR-07) Past days use observed weather and future days use climatology scaled by the scenario; the result shows the split date.
- [x] **AC-36** (FR-07) The field stress class follows the table in section 7.2 for every combination (table-driven test).
- [x] **AC-37** (FR-07) A point outside India is rejected with a message; a point in a district with insufficient data still gets a field result, with the district context marked "insufficient data".
- [x] **AC-38** (FR-07) If a weather or soil API fails, the app retries once, then falls back to cached data or climatology with a visible notice, and never crashes (mocked failure test).
- [x] **AC-39** (FR-07) API responses are cached per rounded location and date range for 24 hours (*initial*).
- [x] **AC-40** (FR-07) Choosing rice shows the paddy limitation notice.

### Crops, plan and conservation
- [x] **AC-41** (FR-08) Suggestions include only crops that meet all eligibility rules; an out-of-season crop is never suggested.
- [x] **AC-42** (FR-08) Suggestions are ranked by gross need (ties by R); at least 3 are shown when at least 3 are eligible, each with need (mm, m³), R and a reason; if fewer are eligible, the app says so.
- [x] **AC-43** (FR-08) When the district PSS is High or Severe, crops above the season's median need show the "high water use" badge.
- [x] **AC-44** (FR-08) The one-year plan defaults to the top crop for each season; swapping a crop updates the annual totals and the difference from another plan.
- [x] **AC-45** (FR-09) Each conservation rule fires on its trigger and not otherwise (one test per rule); each tip shows a rationale and a source.
- [x] **AC-46** (FR-09) Water savings shown for a change of irrigation method or crop equal the difference of two water-balance runs.

### Scenarios
- [x] **AC-47** (FR-10) The levers have the ranges and steps in section 8.
- [x] **AC-48** (FR-10) District scenario rainfall and temperature outside the training range are clamped, and the app shows the value used.
- [x] **AC-49** (FR-10) Baseline and scenario are shown side by side with differences in m, class, mm and m³.
- [x] **AC-50** (FR-10) Moving rainfall from −40% to +40% gives a non-increasing predicted depth and a non-increasing field deficit (end-to-end test on a fixture).
- [x] **AC-51** (FR-10) A scenario link with query parameters reproduces the same scenario and results.
- [x] **AC-52** (FR-10) The same inputs always give the same outputs on every page.

### Comparisons, insights and dashboard
- [x] **AC-53** (FR-11) The compare page shows up to 3 districts on shared axes, season vs the same season last year and vs normal, and crop vs crop for a field.
- [x] **AC-54** (FR-11) Insights are templated; template tests with fixtures give the expected text.
- [x] **AC-55** (FR-12) The map shows every district in the boundary file with the selected layer, a labelled legend, and "insufficient data" in grey with a pattern.
- [x] **AC-56** (FR-12) The tooltip shows district, state, value with unit, class, 80% range and top three factors.
- [x] **AC-57** (FR-12) District search by name with autocomplete opens the district page.
- [x] **AC-58** (FR-12) The field planner accepts a map click or coordinates and shows all the outputs listed in section 12.
- [x] **AC-59** (FR-12) The evaluation page shows the frozen run's results and model version.
- [x] **AC-60** (FR-12) The about page lists sources, licences, attributions, method summary, limitations, disclaimer and the data snapshot date.
- [x] **AC-61** (FR-12) Class colours are colour-blind safe and always have text labels; text meets WCAG AA contrast (automated check plus a dated manual check). *Manual check 2026-11-30: map screenshot simulated for deuteranopia and protanopia; Normal (teal) turned grey like "insufficient data", so Normal became blue #7FB2D9; neutral trend and IMD Normal became cream #EFE3B8.*
- [x] **AC-62** (FR-12) Every page is usable at 375 px width without horizontal scrolling (dated manual check). *Checked 2026-11-30 (local build, Edge at 375 × 800): Map, District, Field planner, Scenarios, Compare and About have page width 375 px and no horizontal overflow; wide tables scroll inside their own frame.*
- [x] **AC-63** (FR-12) Every number shows units; every prediction shows its range and the season and year it is for.

### Deployment
- [x] **AC-64** (FR-13) The app is served at a public URL with no login.
- [ ] **AC-65** (FR-13) Measured and recorded (*initial*): map page ≤ 10 s cold and ≤ 3 s warm; district page ≤ 2 s; field result ≤ 8 s uncached and ≤ 3 s cached. *Measured 2026-11-30 on the live app (build after commit 4f53929, Edge on the development machine; host in India South Central): map 16.1 s on the first load after a deploy, 8.8–8.9 s for a new browser, 4.0–4.2 s warm; district 2.0–2.9 s; field result 1.5–3.5 s uncached, 0.4 s cached. A text-only page (About) takes 2.9 s warm, so Streamlit's start-up alone nearly fills the 3 s map budget. Field budgets met; map and district budgets not met. Already done: the map sends its GeoJSON once (2.4 → 0.6 MB) and draws a 0.01° display copy (32,092 → 8,145 vertices). Budget change awaits the owner (section 22).*
- [x] **AC-66** (FR-13) Peak memory during the demo journey stays within the budget in section 13 (measured). *2026-11-30: Azure MemoryWorkingSet maximum 310 MB during three live journeys (map, district, scenarios, field planner with suggestions); locally the Streamlit process peaked at 252–277 MB.*
- [x] **AC-67** (FR-13) Deployed artefacts ≤ 150 MB and GeoJSON ≤ 10 MB. *About 3 MB and 0.7 MB (automated test).*
- [x] **AC-68** (FR-13) The Dockerfile runs the same app locally at `http://localhost:8501`. *Checked 2026-11-30 with Docker 29.1.3 (WSL): image 1.1 GB, health 200, Map and Scenarios pages render; the container serves on 8501 and was mapped to host port 8502 because another local container held 8501. Found and fixed: `libgomp1` missing for LightGBM, `COPY static` failing on a fresh clone.*
- [x] **AC-69** (FR-13) No secrets in the repository; the app runs with no API keys.

### Evaluation
- [x] **AC-70** (FR-14) The split is by water year as in section 9.1; no test-year row is used in training or tuning; the frozen configuration hash is recorded before the single test run.
- [x] **AC-71** (FR-14) Persistence and climatology baselines are computed on exactly the same rows as the model.
- [x] **AC-72** (FR-14) MAE, RMSE and skill are reported with 95% district-bootstrap intervals for both conditional and forecast modes.
- [x] **AC-73** (FR-14) The coverage of the 80% range is reported.
- [x] **AC-74** (FR-14) PSS macro-F1 and the confusion matrix are reported against persistence classes.
- [x] **AC-75** (FR-14) Leave-states-out cross-validation results are reported.
- [x] **AC-76** (FR-14) H1 and H2 are reported whichever way they fall, with the limitations in section 9.6.
- [x] **AC-77** (FR-14) The field-model comparison with published crop water needs for at least 3 crop–region pairs is reported with citations.

### Privacy, responsible use and quality
- [x] **AC-78** (FR-15) Field coordinates are not written to logs or storage (test that inspects the logs after a field request). *The test runs the real weather client with a fake network, captures every logger at DEBUG, stdout and stderr, files and the page address; the weather service receives the location rounded to 0.1°.*
- [x] **AC-79** (FR-15) The disclaimer is visible on the field planner and scenario pages.
- [x] **AC-80** (FR-15) The map shows India's official external boundaries (dated manual check, naming the boundary source). *Checked 2026-11-30: the maps draw only the LGD district file (Local Government Directory, Ministry of Panchayati Raj); Plotly's basemap with Natural Earth country lines is switched off (automated test); the pilot states have no international land border. An official all-India outline is needed only when more states are shown (section 22).*
- [x] **AC-81** (FR-15) CI runs lint and the fast test suite with no network on every push; domain-package coverage is at least 80% (*initial*). *Domain coverage 99%, enforced by `coverage report --include=hydrosense/domain/* --fail-under=80` in CI.*
- [x] **AC-82** (FR-15) The README covers setup, pipeline commands, architecture diagram, decisions, data licences, a model card and a data card.

## 17. Traceability to the Design Decisions

| Decision | Acceptance criteria |
| --- | --- |
| D-01 Definitions | AC-10, AC-19, AC-20 |
| D-02 Groundwater target | AC-07, AC-08, AC-15, AC-22 |
| D-03 FAO-56 field balance | AC-26 to AC-36 |
| D-04 Seasonal horizon, rainfall as scenario | AC-13, AC-35, AC-72 |
| D-05 District unit, one boundary file | AC-03, AC-05, AC-09, AC-80 |
| D-06 LightGBM quantiles, SHAP | AC-15, AC-17, AC-21 |
| D-07 Time split, baselines | AC-70 to AC-76 |
| D-08 Clamped, monotonic scenarios | AC-16, AC-48, AC-50 |
| D-09 Rule-based crops | AC-41 to AC-44 |
| D-10 Streamlit, precomputed artefacts | AC-64 to AC-69 |
| D-11 Percentile stress classes | AC-19, AC-20 |
| D-12 NASA POWER for fields | AC-26, AC-38, AC-39 |

## 18. Non-Functional Requirements

| Area | Requirement |
| --- | --- |
| Correctness | All formulas (FAO-56, classes, trends, metrics) live in the pure `domain` package, with worked numbers as tests |
| Reproducibility | Raw-data hashes, seeds, a model registry and the frozen evaluation configuration |
| Honesty | Baselines, intervals, "insufficient data" instead of guesses, limitations stated |
| Performance | AC-65 budgets; precomputed artefacts; cached API calls |
| Reliability | Fallbacks for external APIs; the app never crashes on missing data |
| Accessibility | Colour-blind safe palette, text labels, contrast, phone layout |
| Privacy | Section 14 |

## 19. Testing Strategy

| Layer | What it checks |
| --- | --- |
| Unit (domain) | ET0, Kc curve, Ks, balance, classes, IMD categories, trends, metrics, templates |
| Property | Balance closes, 0 ≤ Dr ≤ TAW, quantiles ordered, monotonic rainfall, R in [0, 1] |
| Pipeline | Fixture region end to end, QC rules, paired wells, crosswalk, leakage guard |
| Model | Determinism, registry, SHAP additivity, clamping |
| App | Page smoke tests, URL scenario round trip, API failure fallbacks, no coordinates in logs |
| Evaluation | Split integrity, baselines on the same rows, bootstrap |
| Manual (dated) | Accessibility, phone layout, official boundaries, performance budgets |

Fast tests use small fixture files, so the normal suite needs no downloads and no network.

## 20. Build Order

| Step | Build | Acceptance criteria |
| --- | --- | --- |
| 1 | Repo, tooling, CI, code layout, boundary file, manifest skeleton, a "hello" Streamlit app deployed to the public URL (walking skeleton) | AC-03, AC-64, AC-69, AC-81 (start) |
| 2 | Data fetch: wells, assessments, IMD rainfall and temperature, crop statistics, soil | AC-01, AC-02 |
| 3 | Cleaning, QC, aggregation, crosswalk, features, leakage guard | AC-04 to AC-14 |
| 4 | Historic analysis and trends | AC-23 to AC-25 |
| 5 | District model, classes, SHAP, export | AC-15 to AC-22 |
| 6 | Field water balance | AC-26 to AC-40 |
| 7 | Crop catalogue, suggestions, plan, conservation rules | AC-41 to AC-46 |
| 8 | Scenarios | AC-47 to AC-52 |
| 9 | Dashboard pages, comparisons, insights, UI polish | AC-53 to AC-63 |
| 10 | Evaluation: tuning on validation, frozen config, single test run | AC-70 to AC-77 |
| 11 | Deployment hardening, performance, privacy, documentation | AC-65 to AC-68, AC-78 to AC-82 |
| 12 | Stretch | None required |

**If scope must be cut:** the Zaid season, leave-states-out cross-validation, the temperature lever, the one-year plan, Docker. Never cut the time split, the baselines, the leakage guard, honest reporting, "insufficient data" handling, the disclaimer or the official boundaries.

**Stretch:** GRACE satellite water-storage layer, SPI drought index, reservoir storage, Hindi and Kannada UI, scheduled monthly refresh, an LSTM compared with the trees, block-level resolution.

## 21. Decisions Log

| ID | Date | Decision | Alternatives | Why |
| --- | --- | --- | --- | --- |
| D-01 | 2026-11-29 | Define scarcity, stress and agricultural stress separately (section 3) | Use the words interchangeably | They are different quantities; vague terms make the model untestable. Accepted by the user |
| D-02 | 2026-11-29 | District ML target = next CGWB benchmark depth, predicted as a paired-well change | Composite index; CGWB category as the target | Measured, public and scoreable; categories are assessed too rarely to be a seasonal target. Accepted by the user |
| D-03 | 2026-11-29 | Field stress from the FAO-56 daily water balance, not ML | Train ML on field data | No field-level ground truth exists; FAO-56 is standard and explainable. Accepted by the user |
| D-04 | 2026-11-29 | Horizon = next benchmark reading (May or November); window rainfall and temperature are scenario inputs, normal by default | Monthly or yearly horizon; depend on an external rainfall forecast | Matches CGWB data and Indian seasons; turns the unknown future rain into the scenario feature. Accepted by the user |
| D-05 | 2026-11-29 | The district is the spatial unit; one recorded boundary file; spatial joins for wells and grids, a name crosswalk for tables | Mix boundary vintages; block level | New districts keep being created; mixing vintages is a silent bug. Accepted by the user |
| D-06 | 2026-11-29 | LightGBM with 0.1/0.5/0.9 quantiles; SHAP for key factors | Random forest; LSTM | Best on small tabular data, fast, explainable; deep learning needs more data. Accepted by the user |
| D-07 | 2026-11-29 | Split by water year; persistence and climatology baselines; district bootstrap | Random split | A random split leaks the future; without baselines, accuracy means nothing. Accepted by the user |
| D-08 | 2026-11-29 | Scenarios clamped to the training range; monotonic rainfall constraint; crop and irrigation levers through FAO-56 | Unclamped sliders | Trees cannot extrapolate; physics handles levers the ML model never saw. Accepted by the user |
| D-09 | 2026-11-29 | Rule-based crop eligibility and ranking by water need; no prices; no Kaggle crop dataset | An ML crop classifier | Explainable; that dataset's provenance is unknown. Accepted by the user |
| D-10 | 2026-11-29 | Streamlit with pydeck or Plotly; precomputed artefacts; hosted on Azure App Service (Linux), deployed with a zip-deploy script | FastAPI + React + MapLibre; Streamlit Community Cloud; Render | Fastest route to a working app; the user chose Azure (already used for the IPL auction app, Azure for Students). Accepted by the user; host changed from Streamlit Cloud in v0.3 |
| D-11 | 2026-11-29 | Predicted stress classes are percentiles of the district's own same-season history; the official CGWB category is a separate layer | Map predicted depth to CGWB categories | Accepted by the user. CGWB categories depend on the extraction ratio, not depth, so a depth prediction cannot produce them honestly |
| D-12 | 2026-11-29 | Field weather from NASA POWER (point data, no key, all Penman–Monteith inputs); district rainfall and temperature from IMD grids | IMD for fields too; Open-Meteo | Accepted by the user. One point API is simple to deploy; IMD is more accurate for India but too heavy to ship daily grids to the app |
| D-13 | 2026-11-29 | Pilot region: Andhra Pradesh and Telangana; the pipeline stays state-agnostic and grows state by state | All-India from the start; Karnataka pilot | Chosen by the user: both states are drought-prone; a smaller region makes data collection and checking faster |
| D-14 | 2026-11-29 | Public GitHub repository | Private repository | Chosen by the user |
| D-15 | 2026-11-29 | District boundaries: the LGD districts file (india-geodata release, file dated 2023-12), giving 26 Andhra Pradesh districts (2022 set) and 33 Telangana districts with LGD codes; district IDs are `<state code>-<slug>` and the LGD code is kept for joins | geoBoundaries ADM2 (old AP districts); DataMeet (Census 2011); udit-001 maps (no licence) | Only open file with the current districts and official codes; its total areas match the published state areas within 0.05%. **Default chosen while building, to confirm:** the two December 2025 AP districts are missing, and the licence is CC0 only per the release (no licence asserted upstream) |
| D-16 | 2026-11-29 | Add rasterio to the pipeline (not the app) to read SoilGrids GeoTIFFs by window | FAO-56 texture table only | Chosen by the user; real soil water-holding capacity per location |
| D-17 | 2026-11-29 | District official layer = CGWB district stage of extraction (%) with a category derived from CGWB's unit thresholds, labelled as derived, plus the share of over-exploited and critical units | Show only unit counts | Accepted by the user: CGWB categorises units, not districts |
| D-18 | 2026-11-29 | Add pdfplumber to the pipeline (not the app) to read the CGWB assessment tables by cell position | Plain text extraction; hand entry | Chosen by the user: wrapped rows otherwise land on the wrong district |
| D-19 | 2026-11-29 | CGWB stage of extraction is a map layer, not a model feature, in v1 | Map older (undivided or pre-2022) district values onto current districts | **Default chosen while building, to confirm:** consistent history for the current districts starts in 2022, so the feature would be missing for almost all training rows; spreading one old district's value over several new ones would be guesswork |
| D-20 | 2026-11-29 | District trends by the Regional Kendall test on wells with 10+ years of same-season readings (at least 3 wells) | Mann–Kendall on the yearly district median (spec 0.7); a chain of yearly paired-median changes | **Default chosen while building, to confirm.** The median mixes a network that grew from ~7 to ~30 wells per district; the chain drifted (Yadadri Bhuvanagiri: +0.38 m/yr against a per-well median of −0.02 m/yr) |
| D-21 | 2026-11-29 | One LightGBM model per season with the monotonic rainfall constraint; quantiles from out-of-fold error quantiles per season (parallel bands); TreeSHAP from LightGBM | Three LightGBM quantile models (D-06) | **Default chosen while building, to confirm:** LightGBM refuses monotonic constraints with the quantile objective; a single model across seasons made rainfall look important just because rabi rain is small |
| D-22 | 2026-11-29 | Stress class from the predicted seasonal change against the district's own past changes (1991–2020) | Predicted depth against past depths (D-11) | Chosen by the user: all wells read in November 2025 are newer telemetry borewells, so depths are not comparable with the dug-well history; paired changes are |
| D-23 | 2026-11-29 | Future and missing days of a field season use the district's NASA POWER 2005–2024 daily climatology (precomputed), which is also the fallback when the weather service is down | A 20-year POWER request for each clicked point | **Default chosen while building, to confirm:** POWER's grid (about 50 km) is close to district size; a precomputed table is fast and works offline |
| D-24 | 2026-11-29 | Crop catalogue limited to crops fully covered by FAO-56 Tables 11, 12 and 22 (11 crops), values cited row by row | Fill gaps (chickpea, tur) from memory or other crops | **Default chosen while building, to confirm:** no invented crop parameters |
| D-25 | 2026-11-29 | Crop eligibility from FAO EcoCrop **absolute** temperature and texture ranges (optimal shown in the reason); USDA textures grouped light (sand, loamy sand, sandy loam), medium (loam, silt loam, silt, sandy clay loam), heavy (clay loam, silty clay loam, sandy clay, silty clay, clay); sorghum uses the plain species record (EcoPortCode 48747) | Optimal ranges (excluded maize, groundnut, soybean on the mostly clay-loam soils of AP and Telangana) | **Default chosen while building, to confirm** |
| D-26 | 2026-11-29 | Seasons and default sowing from MIRCA2000 (Andhra Pradesh unit 356001): sowing on the 15th of the season's start month; lentil from the generic pulses row | ICAR-CRIDA district contingency plans (5 crops, old districts); IMD bulletins (short-lived) | **Default chosen while building, to confirm:** the only open calendar covering all crops; it predates the 2014 split and lists no rabi groundnut or sunflower |
| D-27 | 2026-11-29 | Irrigation need = the smallest net irrigation that keeps Dr ≤ RAW (top up to RAW on the day it would be exceeded) | Refill the root zone to field capacity whenever RAW is used up (step 6) | **Default chosen while building, to confirm:** refilling counts water still unused at harvest, so the seasonal need jumped by a whole refill (about 90 mm) between neighbouring rainfall levels and sometimes rose when rain increased (test fixture, maize with flood irrigation: −10% rain → 418 mm, −5% → 430 mm); the top-up need never rises with rain |
| D-28 | 2026-11-29 | Scenario page compares a typical field at the district's representative point for the current or next season; the district model and the field share the rainfall and temperature levers; crop choices are the crops of that season | The user's own field from the planner | **Default chosen while building, to confirm:** a shareable link (AC-51) would otherwise put field coordinates in the address (spec 14) |
| D-29 | 2026-11-30 | Monotonic constraint +1 on the window Tmax and Tmin anomalies: a warmer season can never predict shallower water | Leave temperature unconstrained; drop the temperature lever | Chosen by the user: unconstrained, +1 °C gave shallower water in 35 of 44 districts (median −0.16 m), against the physics (more evaporation and pumping). With the constraint, +1 °C gives deeper water in all 44 (median +0.10 m); validation MAE 0.749 m (0.747 m before), 80% coverage 0.82 (0.81); decided before the test years were used |
| D-30 | 2026-11-30 | Map click in the field planner = a click on a 0.1° grid of points inside the districts (exported by the pipeline); typed coordinates stay exact | A map component outside the stack (e.g. folium) | **Default chosen while building, to confirm:** Streamlit reports clicks on plotted points, not on empty map positions; 0.1° (about 11 km) is finer than the weather grid (about 50 km) |
| D-31 | 2026-11-30 | Hypothesis verdicts: *supported* when the point estimate passes the line, *conclusive* when the 95% district-bootstrap interval does; leave-regions-out groups = the two states plus four blocks split at the median latitude and longitude of district centres; tuning grid num_leaves {7, 15, 31} × min_data_in_leaf {10, 20, 40} × learning_rate {0.03, 0.05} | One verdict from the point estimate only; k-means blocks | **Default chosen while building, to confirm:** fixed in the frozen configuration before the test run, so the verdict cannot be chosen after seeing the results |

## 22. Open Questions

- [x] Confirm **D-11** (percentile stress classes) and **D-12** (NASA POWER for fields). → both accepted
- [x] Which district boundary file? → D-15 (LGD districts, to confirm)
- [ ] Is the LGD file's licence position (CC0 per the release, nothing asserted upstream, attribute LGD) acceptable, and is it fine to show 26 AP districts until a file with Polavaram and Markapuram appears?
- [ ] India's official external boundary: needed only when the map shows more than the pilot states (DataMeet's Survey of India outline is a candidate).
- [x] All-India from the start, or a pilot region first? → D-13 (Andhra Pradesh and Telangana)
- [ ] How will CGWB well data be downloaded, and for which years? At least 15 years is suggested.
- [ ] Base period for normals and percentiles: 1991–2020 is suggested (the WMO standard normal period).
- [ ] The final crop list (about 12 suggested in section 7.5).
- [ ] Rice: model puddling and percolation (needs extra *initial* values) or only show the limitation?
- [ ] Is a groundwater-extraction scenario lever needed? It needs yearly extraction data, which the model does not use yet.
- [x] Deployment host and repository? → D-10 (Azure App Service), D-14 (public repository)
- [x] Azure: share the IPL auction app's B1 plan (no extra cost) or create a separate plan? → shared (app hydrosense-pgxts in resource group hydrosense-rg)
- [ ] English only for v1?
- [ ] Main demo persona for the viva: planner or farmer?
- [ ] Which items from the scope-cut list (section 20) do you accept in advance, given the deadline?
- [ ] AC-65 budgets: the live map takes 4.0–4.2 s warm and 16 s on the first load after a deploy, the district page 2.0–2.9 s, while a text-only page already takes 2.9 s. Revise the *initial* budgets (for example map ≤ 20 s cold and ≤ 5 s warm, district ≤ 3 s), or invest in a faster host or front end?

## 23. Definition of Done

- [ ] AC-01 to AC-82 pass or have a recorded measurement (manual checks dated).
- [ ] The leakage guard, monotonicity, water-balance closure and determinism tests pass in the normal suite.
- [ ] The app is live at the public URL and the demo journey works: map → district → scenario → field planner → crop suggestions.
- [ ] The evaluation has been run once on the frozen configuration and is reported with intervals and limits, whichever way H1 and H2 fall.
- [ ] README, diagrams, decisions, data licences, model card and data card are complete.
- [ ] You can explain every formula, metric, class threshold and decision without notes.

## 24. Change History

| Version | Date | Changes |
| --- | --- | --- |
| 0.1 | 2026-11-29 | First draft: goal, inputs, outputs, requirements, three acceptance criteria (Appendix A) |
| 0.2 | 2026-11-29 | After review: full spec. Terms defined (D-01); measurable district target with paired-well change (D-02); FAO-56 field balance (D-03); seasonal horizon with rainfall as the scenario (D-04); district unit and single boundary file (D-05); LightGBM quantiles and SHAP (D-06); time-split evaluation with baselines and hypotheses (D-07); clamped, monotonic scenarios (D-08); rule-based crops (D-09); Streamlit stack and deployment (D-10). New proposals D-11 and D-12. User inputs separated from fetched data; "water demand" moved from input to calculated output; vague outputs (comparisons, trends, insights) defined; data sources, data model, architecture, UI, privacy, non-goals, 82 testable ACs, build order, open questions added. |
| 0.3 | 2026-11-29 | D-11 and D-12 accepted; D-10 host changed to Azure App Service with a zip-deploy script (section 13 rewritten, memory budget 700 MB); D-13 pilot region Andhra Pradesh and Telangana (overview, non-goals, boundary history note, grouped CV in the pilot); D-14 public repository; SoilGrids REST unreachable, raster or texture table used; open questions updated. |
| 0.4 | 2026-11-29 | Step 1: D-15 boundary file (LGD, to confirm); section 4 records what was verified about boundaries, India-WRIS, CGWB, IMD and SoilGrids; new open questions on the boundary licence and the two new AP districts. |
| 0.5 | 2026-11-29 | Step 2: D-16 rasterio; SoilGrids window reads and urban no-data noted; raw data kept outside the repository (HYDROSENSE_DATA). |
| 0.6 | 2026-11-29 | Step 3 so far: telemetry sign convention, physical depth range and telemetry monthly median added to QC; prediction date defined; off-season reading before the window (not January and August both); D-17 district official layer (derived category), D-18 pdfplumber. |
| 0.7 | 2026-11-29 | Step 3 done: assessment years parsed and matched (2022–2025), district SoE mostly Safe so unit shares are needed; D-19 (no SoE feature in v1, to confirm); AC-02, AC-04 to AC-14 ticked. |
| 0.8 | 2026-11-29 | Step 4: trends by Regional Kendall over long-record wells (D-20, to confirm); AC-23 to AC-25 ticked. |
| 0.9 | 2026-11-29 | Step 5: one model per season with monotonic rainfall and error-quantile ranges (D-21, to confirm); stress class from the predicted change (D-22, user); data gap 2019–2021 and telemetry switch noted; split excludes incomplete years; AC-15 to AC-22 ticked. |
| 1.0 | 2026-11-29 | Step 6: FAO-56 field water balance with cited crop and soil tables, NASA POWER weather with cache and district-climatology fallback (D-23), soil grid with town fallback, Field planner page; crop catalogue limited to FAO-56-covered crops (D-24); AC-26 to AC-40 ticked. |
| 1.1 | 2026-11-29 | Step 7: crop suitability from FAO EcoCrop and MIRCA2000 (D-25, D-26, to confirm), suggestions ranked by irrigation need with badges, one-year plan, conservation rules in TOML with cited sources and replayed examples, savings from two balance runs; irrigation efficiencies cited (FAO Training Manual 4); AC-41 to AC-46 ticked. |
| 1.2 | 2026-11-29 | Step 8: Scenarios page with levers, clamping to each district-season's training range with the value used shown, baseline and scenario side by side for the district and a typical field, shareable links, determinism; irrigation need tops up to RAW (D-27, to confirm); scenario field at the district centre (D-28, to confirm); LightGBM in the app runtime; AC-47 to AC-52 and AC-79 ticked. |
| 1.3 | 2026-11-30 | D-29 temperature constraint (user). Step 9: Compare page (3 districts on shared axes, next season vs last year and normal, rainfall vs last year and normal, crop vs crop), templated insights, map search, hatch for insufficient data, labelled tooltips, field planner map click (D-30, to confirm) and full breakdown chart, About page with sources, licences, references, limitations and snapshot date, colour checks (CVD simulation and WCAG), 375 px check; AC-53 to AC-58 and AC-60 to AC-63 ticked (AC-59 waits for the evaluation). |
| 1.4 | 2026-11-30 | Step 10: metrics module, tuning on validation years, frozen configuration d6299b5e3ec2 committed before the single test run, persistence and climatology on the same rows, district bootstrap, coverage, class F1, leave-regions-out, H1 and H2 both supported (D-31 decision rules), field check against cited crop water needs (`config/published_crop_water.csv`), Evaluation page, `docs/evaluation.md`; production model retrained with the frozen parameters; AC-59 and AC-70 to AC-77 ticked. |
| 1.5 | 2026-11-30 | Step 11: privacy log test, Docker image fixed and run, size, README and basemap tests, domain coverage gate in CI, README with architecture, decisions, licences, model card and data card; map sends its GeoJSON once and draws a 0.01° display copy; performance and memory measured on the live app; AC-66 to AC-68, AC-78, AC-80 to AC-82 ticked; AC-65 recorded but its map and district budgets are not met (open question). |

## Appendix A: Original 0.1 Text (kept verbatim)

> Goal: I want to build a AI-powered application that predicts water scarcity, agricultural water stress,using climate,weather, rainfall,ground water and other environmental data, focus on INDIA primarily
>
> inputs: location, rainfall dat, groundwater data,weather,climate,soildata,crop details, water demand for that soil and crop, coordinates of field
> Outputs:prediucted waterstress levels, district wise water scarcity predictions, key factors,groundwaterb trends, comparisions , suggested water conservation, suggested crop for that season, planning of crops, interactive map showing reginal water stress levels
>
> requirements: data collection from open sources ,ML model development,evaluation,water stress prection,historic data analysis,scenario simulation,interactive dashboard and geographical vizualization,web deployment, insights, reliable and cosistent predicyions, users must also can be explorable hypothetical scenarios
>
> acceptance criteria:application is publicly accessible by a URL, system collects data and processes all relevant data , predictions qnd visualisations work correctly,
