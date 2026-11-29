"""Water-year split (spec 9.1, D-07): test = last 3 complete water years, validation = the 2
before, train = everything earlier. A water year is complete when both of its target readings
(November and the next May) have targets."""

from __future__ import annotations

import pandas as pd

N_TEST, N_VAL = 3, 2


def split_years(table: pd.DataFrame) -> dict[str, list[int]]:
    rows = table.dropna(subset=["target_change_m"])
    seasons = rows.groupby("water_year")["season"].nunique()
    complete = sorted(int(y) for y, n in seasons.items() if n == 2)
    test = complete[-N_TEST:]
    val = complete[-(N_TEST + N_VAL) : -N_TEST]
    train = sorted(int(y) for y in rows["water_year"].unique() if y < min(val))
    return {"train": train, "val": val, "test": test}
