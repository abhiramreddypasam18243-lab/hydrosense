# HydroSense evaluation report

Generated from `reports/evaluation/` (frozen configuration, tuning grid, single test run, field check). Spec section 9; AC-70 to AC-77.

## Protocol

- Split by water year: train 1994–2016, validation 2017, 2018, test 2022, 2023, 2024; incomplete years 2019–2021 are in no set.
- Tuning: 18 configurations (num_leaves × min_data_in_leaf × learning_rate), trained on training years, scored on validation years only. Best: num_leaves 7, min_data_in_leaf 40, learning_rate 0.03, validation MAE 0.717 m.
- Frozen configuration hash `d6299b5e3ec22fce87bca4cdecb54442c3db6851a7d4fcf39d3d142d42ee1751` (frozen 2026-11-30T01:27:31+00:00), committed to git before the test run (commit c232699, 2026-11-30T01:27:42Z); test run 2026-11-30T01:28:04+00:00, once.
- Test model: trained on training + validation years with the frozen parameters. Baselines on exactly the same rows: persistence (same change as last year) and climatology (the district's mean change for that season over the training + validation years).
- Rows: 200 district-seasons in 57 districts (rows where all systems have a prediction). Intervals: 1,000 bootstrap resamples of districts, seed 42.
- Deployed model: version `fd02934f57e9`, the frozen parameters trained on all years.

## Errors on the test years

| System | MAE (m) | RMSE (m) | Skill vs persistence | Skill vs climatology | 80% coverage |
| --- | --- | --- | --- | --- | --- |
| Persistence | 1.50 (1.31 to 1.68) | 1.87 (1.65 to 2.08) | — | — | — |
| Climatology | 1.11 (0.97 to 1.25) | 1.44 (1.28 to 1.59) | — | — | — |
| Model, conditional (observed rain) | 1.02 (0.87 to 1.16) | 1.36 (1.17 to 1.54) | 0.32 (0.22 to 0.40) | 0.08 (-0.06 to 0.21) | 0.67 |
| Model, forecast (normal rain) | 0.99 (0.87 to 1.10) | 1.28 (1.13 to 1.42) | 0.34 (0.27 to 0.40) | 0.11 (0.01 to 0.20) | 0.69 |

## Hypotheses (rules fixed before the test run)

- **H1: supported, conclusive.** Conditional mode: skill = 1 - MAE(model) / MAE(persistence) >= 0.10. Supported if the point estimate is >= 0.10; conclusive if the lower end of its 95% interval is >= 0.10. Result: 0.32 (0.22 to 0.40).
- **H2: supported, conclusive.** Forecast mode: MAE(model) < MAE(climatology). Supported if the point estimate of MAE(climatology) - MAE(model) is > 0; conclusive if the lower end of its 95% interval is > 0. Result: 0.12 (0.01 to 0.24).

## Stress classes

200 test rows with at least 10 past seasons. Macro-F1: conditional 0.39, forecast 0.25, persistence 0.22.

Confusion matrix, conditional mode (rows observed, columns predicted; Normal, Moderate, High, Severe):

| Observed \ Predicted | Normal | Moderate | High | Severe |
| --- | --- | --- | --- | --- |
| Normal | 116 | 10 | 3 | 0 |
| Moderate | 15 | 8 | 0 | 0 |
| High | 17 | 8 | 2 | 0 |
| Severe | 8 | 5 | 4 | 4 |

## Leaving whole regions out (training and validation years only)

| Held out | Districts | Rows | Model MAE (m) | Persistence MAE (m) | Skill |
| --- | --- | --- | --- | --- | --- |
| Andhra Pradesh | 26 | 1257 | 0.84 | 1.26 | 0.33 |
| Telangana | 33 | 1411 | 1.16 | 1.83 | 0.37 |
| North-west block | 15 | 628 | 1.00 | 2.02 | 0.51 |
| North-east block | 15 | 681 | 0.78 | 1.32 | 0.41 |
| South-west block | 14 | 618 | 1.01 | 2.03 | 0.50 |
| South-east block | 15 | 741 | 0.72 | 1.00 | 0.28 |

## Field model vs published crop water needs (AC-77)

District average weather 2005–2024 (NASA POWER), default sowing (MIRCA2000), no observed weather. FAO TM3 = Brouwer and Heibloem (1986), Training Manual 3, Table 14. A finding, not a target.

| Crop | Season | Location | Model ETc (mm) | Published (mm) | Difference | FAO TM3 (mm) | Source | Caveat |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Groundnut | kharif | Anantapur region | 481.8 | 591.3 | -18.5% | 500–700 | Babu, R.G., Veeranna, J., Kumar, K.N.R., Rao, I.B. (2014). Estimation of water requirement for different crops using CROPWAT model in Anantapur region. Asian Journal of Environmental Science 9(2): 75-79. doi:10.15740/HAS/AJES/9.2/75-79 | Abstract page only read (2026-11-30); ET0 method not seen |
| Groundnut | kharif | Anantapur, sown 4 Aug 1987 | 481.8 | 455–600 | -8.7% | 500–700 | Ramachandra Reddy, P. (1988). Computing water requirement of groundnut. Annals of Arid Zone 27(3&4): 247-251 | One season (1987); later sowing than the MIRCA2000 default |
| Maize | kharif | Anantapur region | 463.1 | 679.3 | -31.8% | 500–800 | Babu, R.G., Veeranna, J., Kumar, K.N.R., Rao, I.B. (2014). Asian Journal of Environmental Science 9(2): 75-79 | Crop matched to value by list order; season not stated for maize (kharif assumed) |
| Cotton | kharif | Anantapur region | 698.1 | 878.6 | -20.5% | 700–1300 | Babu, R.G., Veeranna, J., Kumar, K.N.R., Rao, I.B. (2014). Asian Journal of Environmental Science 9(2): 75-79 | Crop matched to value by list order |
| Rice | kharif | Anantapur region | 729.5 | 1110.6 | -34.3% | 450–700 | Babu, R.G., Veeranna, J., Kumar, K.N.R., Rao, I.B. (2014). Asian Journal of Environmental Science 9(2): 75-79 | CROPWAT rice requirement may include land preparation, which FAO-56 ETc excludes |
| Rice | kharif | Mahabubnagar | 663.5 | 727.4 | -8.8% | 450–700 | Pavani, K., Nath, S. (2021). Estimation of Water Requirements in Rice and Groundnut Crops over Telangana. Biological Forum 13(3b): 217-221 | Low confidence: the paper's Table 1 does not match its text |
| Sorghum | rabi | ICRISAT centre (Patancheru, Sangareddy district), deep Vertisol, irrigated | 573.1 | 321 | +78.5% | 450–650 | Siva Kumar, M.V.K., Seetharama, N., Singh, S., Bidinger, F.R. (1979). Water relations, growth, and dry matter accumulation of sorghum under post-rainy season conditions. Agronomy Journal 71(5): 843-847 | Soil water extracted, not exactly ETc; abstract only; district from the ICRISAT location (interpretation) |

## What the results say

- **The model beats both baselines.** In forecast mode (normal rainfall, the honest one-season-
  ahead setting) the error is 0.99 m against 1.50 m for persistence and 1.11 m for
  climatology. H2's interval only just clears zero (0.01 m), so the gain over climatology is
  real but small.
- **Knowing the actual rainfall did not help on these years.** Conditional mode (1.02 m) is no
  better than forecast mode (0.99 m). Rainfall windows in 2022–2024 were close enough to
  normal, and the depth-history features carry most of the signal; the rainfall effect is also
  constrained to one direction, which limits how much it can move a prediction.
- **The 80% ranges are too narrow on the test years** (coverage 0.67–0.69 against 0.82 on the
  validation years). The test years coincide with the switch to telemetry borewells, whose
  seasonal changes are larger and noisier; ranges learned from older years understate that.
  The app's ranges should be read as optimistic.
- **Stress classes are hard.** Macro-F1 0.39 (conditional) against 0.22 for persistence: the
  model finds most Normal seasons but rarely calls High or Severe correctly (2 of 27 High,
  4 of 21 Severe).
- **Generalisation.** Trained without a whole state or block of districts, the model still beats
  persistence everywhere (skill 0.28–0.51 on training and validation years).
- **Field model.** For kharif crops at Anantapur, FAO-56 ETc from 2005–2024 average weather is
  18–34% below the CROPWAT values of Babu et al. (2014) and Mahabubnagar rice is 9% below Pavani
  and Nath (2021); kharif groundnut (482 mm) falls inside
  the 455–600 mm measured in the field by Ramachandra Reddy (1988). Possible reasons: different
  climate periods and weather sources, crop stage lengths from FAO-56's non-Indian rows, and
  CROPWAT rice figures that may include land preparation. Rabi sorghum is 79% above the 321 mm
  of soil water an irrigated crop extracted at ICRISAT, which is not the same quantity as ETc.

## Limitations (spec 9.6)

- **Data gaps:** water years 2019–2021 are incomplete (no May 2020 targets, no readings for
  2020, no November 2021 targets) and are in no set; 2023–2024 cover fewer districts.
- **Network change:** since 2023 nearly all readings come from telemetry borewells; changes are
  measured on paired wells, but test and training years differ in this respect.
- **Weather resolution:** district rainfall from IMD 0.25° grids, temperature from 1° grids;
  field weather from NASA POWER (about 50 km).
- **Clamping:** scenario rainfall and temperature are limited to each district-season's training
  range; +2 °C is beyond the warmest rabi season in 43 of 44 districts.
- **Paddy:** FAO-56 ETc excludes puddling, ponding and percolation, so paddy needs are low.
- **Boundaries:** 2022 districts (26 Andhra Pradesh, 33 Telangana); two December 2025 AP
  districts are missing; older name-keyed tables are matched through a crosswalk.
- **Forecast mode depends on normal rainfall:** a very wet or dry season will move the real
  reading away from the forecast; the Scenarios page shows by how much.
- **Bootstrap:** districts are resampled as independent units; neighbouring districts share
  weather, so the intervals are somewhat optimistic.
