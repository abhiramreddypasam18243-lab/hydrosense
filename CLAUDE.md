# CLAUDE.md: HydroSense (Water Scarcity and Agricultural Water Stress Prediction for India)

@Spec.md

The spec above is the source of truth. If the code and the spec disagree, stop and tell me which one should change. Do not quietly change either.

## About me and this project

I am an undergraduate student building this as a graded project. I will be questioned on it in a viva, so I must understand every module. I want to finish as fast as possible, so keep the pace high and the explanations short.

## How to work

1. **Follow the build order in section 20 of the spec**, one step at a time. Finish a step (all its acceptance criteria passing) before starting the next. Do not stop in the middle of a step unless you are blocked or the spec has an open question you need me to answer.
2. **Tests first.** For each acceptance criterion, write the failing test, then the code that makes it pass. Name each test after its AC ID (for example `test_ac_26_et0_fao56_example`).
3. **Derive expected values by calculation or from a published worked example** (for example FAO-56), as the acceptance criteria do. Never copy the application's own output into a test as the expected answer, and never edit a test value or a threshold to make a test pass. If a test seems wrong, tell me.
4. **Fast tests use small fixture files**, so the normal suite needs no downloads and no network. Tests that need the network or real data are marked and skipped by default.
5. **Run all checks after every change:** formatting, lint and tests. Show me the results at the end of each step.
6. **Move fast.** Do not pause for review between modules. At the end of each step, give me a short summary: files changed, tests passing, anything I should check.
7. **Ask before deciding.** If the spec leaves a choice open (section 22), ask me. When we decide, add a row to the Decisions Log in `Spec.md`.
8. **Do not add features** that are not in the spec. Suggest them at the end instead.

## Learning rules

- At the end of each step, add a short entry to `docs/learning-log.md`: what was built, why it is designed that way, and one thing that could go wrong. No quiz questions.
- I said "you write it" for the core modules (FAO-56 ET0 and water balance, stress classes, trends, metrics). Write them, and explain each one in its learning-log entry with a small worked example.
- If I ask "why", explain with a small concrete example, not just a definition.

## Data and integrity rules (never relax these)

- **No invented data.** Never invent data values, dataset licences, crop parameters or benchmark numbers. Every value in `config/crops.csv` cites its source. Never state a data-source fact (availability, limits, licence) as verified unless it was checked; record the check date in spec section 4.
- **Raw data is immutable.** Files in `data/raw/` are never edited; every dataset has a manifest entry with its SHA-256.
- **No leakage.** Features use only data known before the target date, except the declared scenario inputs. The leakage guard must stay in the build.
- **Evaluation integrity.** Never tune on the test years or give tuning code a path to them, never pick a configuration after seeing test results, and report outcomes whichever way they fall.
- **Honest outputs.** Show "insufficient data" instead of a guessed value; every prediction shows its range; the disclaimer stays on the field planner and scenario pages.
- **Privacy.** Field coordinates are never written to logs or storage.
- **Official boundaries.** The map shows India's external boundaries as officially depicted.

## Project rules

- **Layering:** `hydrosense/domain` contains pure functions (no Streamlit, no network, no file I/O). Pipeline, models and app code call into it.
- **Determinism:** fixed seeds; the same inputs give the same outputs.
- **Dependencies:** pin versions and ask before adding a new dependency that is not in spec section 11.
- **Cloud:** ask before creating or changing any Azure resource.

## Commands

Verified in step 1 (venv at `C:\Users\abhir\.venvs\hydrosense`, Python 3.12):

- Install: `pip install -r requirements-dev.txt` then `pip install -e .`
- Format and lint: `ruff format .` and `ruff check .`
- Tests: `pytest` (fast, no network); `pytest -m network` for live downloads
- Data root: set `$env:HYDROSENSE_DATA = "C:\Users\abhir\hydrosense-data"` (raw data stays outside OneDrive)
- Data: `hydro fetch boundaries|wells|imd|assessments|soil|power`, then `hydro boundaries --lgd`, `hydro build`, `hydro features`
- Model: `hydro evaluate tune|test|field` (the test run is done; it refuses to run again), `hydro train`, `hydro export`
- App: `python -m streamlit run streamlit_app.py`
- Deploy: `.\deploy\azure.ps1` (ask before the first run: it creates Azure resources)

## Git

Commit after each completed step, with a message that names the AC IDs, for example `Add FAO-56 water balance (AC-26 to AC-36)`.
