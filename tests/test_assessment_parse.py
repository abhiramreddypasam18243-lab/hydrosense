"""Parsing CGWB district tables: rows, self-consistency, name crosswalk (AC-09, AC-14, AC-20)."""

import pandas as pd

from hydrosense.pipeline import assessments as a

HEADER = [
    "S. No.",
    "Name of District",
    "Ground Water Recharge",
    None,
    None,
    None,
    None,
    "Total Natural\nDischarges",
    "Annual\nExtractable",
    "Current Annual Ground Water Extraction",
    None,
    None,
    None,
    "Allocation",
    "Net",
    "Stage of\nGround\nWater\nExtraction\n(%)",
]

# First rows of the 2025 Andhra Pradesh table as pdfplumber returns them (values from the PDF).
ROWS_2025_AP = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16"],
    [
        "1",
        "Alluri Sitharama Raju",
        "44343.14",
        "4295.79",
        "1850.65",
        "2266.03",
        "52755.61",
        "2638.05",
        "50117.56",
        "566.49",
        "0.00",
        "1579.66",
        "2146.48",
        "2173.35",
        "47784.38",
        "4.28",
    ],
    [
        "2",
        "Anakapalli",
        "20898.07",
        "32462.58",
        "14295.05",
        "5241.75",
        "72897.45",
        "3645.22",
        "69252.24",
        "16276.54",
        "489.46",
        "4957.88",
        "21723.97",
        "8163.16",
        "45060.58",
        "31.37",
    ],
    [
        "3",
        "Ananthapuramu",
        "41668.06",
        "44121.60",
        "641.38",
        "39688.98",
        "126120.02",
        "6306.09",
        "119813.93",
        "37624.87",
        "727.29",
        "3466.80",
        "41819.10",
        "3466.80",
        "78907.83",
        "34.90",
    ],
    [
        "4",
        "Annamayya",
        "44650.83",
        "18221.52",
        "2879.64",
        "23640.84",
        "89392.83",
        "4469.87",
        "84922.96",
        "29286.36",
        "137.75",
        "3825.77",
        "33249.92",
        "4539.70",
        "51486.28",
        "39.15",
    ],
    [
        "6",
        "Chittoor",
        "52452.86",
        "14110.99",
        "1199.53",
        "15263.08",
        "83026.46",
        "4151.47",
        "78874.99",
        "37804.69",
        "1413.43",
        "4286.80",
        "43504.74",
        "6210.52",
        "35646.03",
        "55.16",
    ],
    ["", "Total", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14"],
]


def test_numeric_cells():
    assert a.numeric("1,234.50") == 1234.5
    assert a.numeric(" 4.28 ") == 4.28
    assert a.numeric("-") is None and a.numeric(None) is None and a.numeric("") is None


def test_district_rows_skip_headers_and_totals():
    rows = a.district_rows([HEADER, *ROWS_2025_AP])
    assert [r[1] for r in rows] == [
        "Alluri Sitharama Raju",
        "Anakapalli",
        "Ananthapuramu",
        "Annamayya",
        "Chittoor",
    ]


def test_soe_columns_found_by_self_consistency():
    rows = a.district_rows([HEADER, *ROWS_2025_AP])
    i_ext, i_res = a.soe_columns(rows)
    # In the numbers after the name: extraction total is the 11th value, resource the 7th.
    assert (i_ext, i_res) == (10, 6)


def test_parse_table_gives_soe_and_consistency():
    df = a.parse_table([HEADER, *ROWS_2025_AP], state="Andhra Pradesh", year=2025)
    row = df.set_index("district_name").loc["Chittoor"]
    assert row["soe_pct"] == 55.16
    assert row["extraction"] == 43504.74 and row["resource"] == 78874.99
    assert bool(row["consistent"])
    assert df["consistent"].all()


def test_misassigned_row_is_caught():
    bad = [r[:] for r in ROWS_2025_AP]
    bad[2][-1] = "34.90"  # Anakapalli given Ananthapuramu's stage of extraction
    df = a.parse_table([HEADER, *bad], state="Andhra Pradesh", year=2025)
    assert not df.set_index("district_name").loc["Anakapalli", "consistent"]


def test_derived_category_uses_cgwb_thresholds():
    assert a.derived_category(70.0) == "Safe"
    assert a.derived_category(70.01) == "Semi-critical"
    assert a.derived_category(90.0) == "Semi-critical"
    assert a.derived_category(95.0) == "Critical"
    assert a.derived_category(100.0) == "Critical"
    assert a.derived_category(100.5) == "Over-exploited"


def test_ac_09_crosswalk_matches_and_lists_unmatched():
    districts = pd.DataFrame(
        {
            "district_id": ["AP-anantapur", "AP-chittoor", "TG-jangoan"],
            "name": ["Anantapur", "Chittoor", "Jangoan"],
            "state": ["Andhra Pradesh", "Andhra Pradesh", "Telangana"],
        }
    )
    crosswalk = pd.DataFrame(
        {
            "source": ["cgwb-gwra"],
            "source_name": ["Ananthapuramu"],
            "state": ["Andhra Pradesh"],
            "district_id": ["AP-anantapur"],
            "note": ["LGD spelling"],
        }
    )
    names = pd.DataFrame(
        {
            "state": ["Andhra Pradesh", "Andhra Pradesh", "Telangana", "Telangana"],
            "district_name": ["Ananthapuramu", "Chittoor", "Jangaon", "Nowhere"],
        }
    )
    matched, unmatched = a.match_districts(names, districts, crosswalk)
    assert list(matched["district_id"]) == ["AP-anantapur", "AP-chittoor", None, None]
    assert unmatched == [("Telangana", "Jangaon"), ("Telangana", "Nowhere")]
