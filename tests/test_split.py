"""Water-year split (part of AC-70)."""

import pandas as pd

from hydrosense.models.split import split_years


def test_split_uses_complete_water_years_and_never_overlaps():
    rows = [(wy, s) for wy in range(2000, 2025) for s in ("post", "pre")]
    rows.append((2025, "post"))  # Nov 2025 only: water year 2025 is not complete
    table = pd.DataFrame(rows, columns=["water_year", "season"]).assign(target_change_m=1.0)
    s = split_years(table)
    assert s["test"] == [2022, 2023, 2024]
    assert s["val"] == [2020, 2021]
    assert s["train"] == list(range(2000, 2020))
    assert not set(s["train"]) & set(s["val"]) and not set(s["val"]) & set(s["test"])


def test_rows_without_targets_do_not_count():
    rows = [(wy, s, 1.0) for wy in range(2000, 2012) for s in ("post", "pre")]
    rows += [(2012, "post", 1.0), (2012, "pre", None)]
    table = pd.DataFrame(rows, columns=["water_year", "season", "target_change_m"])
    assert split_years(table)["test"] == [2009, 2010, 2011]
