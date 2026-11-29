"""CGWB Annexure III-B: mandal (assessment unit) counts per category per district (D-17)."""

import pytest

from hydrosense.pipeline import assessments as a

HEADER = [
    [
        "S.No",
        "Name of District",
        "Total No.\nof",
        "Safe",
        None,
        "SemiCritical",
        None,
        "Critical",
        None,
        "OverExploited",
        None,
        "Saline",
        None,
    ],
    [None, None, None, "No.", "%", "No.", "%", "No.", "%", "No.", "%", "No.", "%"],
]
# Rows of the 2025 Telangana table as pdfplumber returns them (values from the PDF).
ROWS = [
    ["1", "Adilabad", "21", "19", "90.48", "", "", "1", "4.76", "1", "4.76", "", ""],
    ["2", "Bhadradri\nKothagudem", "23", "19", "82.61", "4", "17.39", "", "", "", "", "", ""],
    ["4", "Hyderabad", "16", "", "", "1", "6.25", "7", "43.75", "8", "50.00", "", ""],
    ["26", "Rangareddy", "27", "14", "51.85", "9", "33.33", "", "", "4", "14.81", "", ""],
]


def test_unit_counts_parse_and_check_themselves():
    df = a.parse_unit_table([*HEADER, *ROWS], state="Telangana", year=2025)
    hyd = df.set_index("district_name").loc["Hyderabad"]
    assert (hyd.total_units, hyd.safe, hyd.semi_critical, hyd.critical, hyd.over_exploited) == (
        16,
        0,
        1,
        7,
        8,
    )
    assert hyd.share_critical_oe == pytest.approx(15 / 16)
    assert df["consistent"].all()
    assert list(df["district_name"])[1] == "Bhadradri Kothagudem"


def test_counts_that_do_not_add_up_are_flagged():
    # Enough good rows that the table itself is still recognised (one bad row in nine).
    extra = [[str(30 + k), f"Copy {k}", *ROWS[3][2:]] for k in range(5)]
    bad = [r[:] for r in ROWS] + extra
    bad[0][3] = "18"  # Adilabad: 18 + 1 + 1 = 20, not 21
    df = a.parse_unit_table([*HEADER, *bad], state="Telangana", year=2025)
    assert not df.set_index("district_name").loc["Adilabad", "consistent"]


def test_a_table_of_volumes_is_rejected():
    volumes = [
        ["1", "Adilabad", "1234.5", "1100.2", "89.1", "", "", "70.3", "5.7", "64.0", "5.2", "", ""]
        for _ in range(4)
    ]
    with pytest.raises(ValueError):
        a.parse_unit_table([*HEADER, *volumes], state="Telangana", year=2025)
