"""`hydro boundaries` turns a raw file into the processed table and the app GeoJSON."""

import json

import geopandas as gpd
from shapely.geometry import box

from hydrosense import cli


def test_hydro_boundaries_end_to_end(tmp_path):
    raw = gpd.GeoDataFrame(
        {"DISTRICT": ["Anantapur", "Nalgonda", "Kolar"], "STATE": ["AP", "Telangana", "KA"]},
        geometry=[box(77, 14, 78, 15), box(79, 16.5, 80, 17.5), box(78, 13, 79, 14)],
        crs="EPSG:4326",
    )
    src = tmp_path / "raw.geojson"
    raw.to_file(src, driver="GeoJSON")

    cli.main(
        [
            "boundaries",
            "--src",
            str(src),
            "--name-col",
            "DISTRICT",
            "--state-col",
            "STATE",
            "--vintage",
            "fixture-2026",
            "--processed",
            str(tmp_path / "districts.parquet"),
            "--artefacts",
            str(tmp_path / "artefacts"),
        ]
    )

    processed = gpd.read_parquet(tmp_path / "districts.parquet")
    assert sorted(processed["district_id"]) == ["AP-anantapur", "TG-nalgonda"]

    geo = json.loads((tmp_path / "artefacts" / "districts.geojson").read_text(encoding="utf-8"))
    props = {f["properties"]["district_id"]: f["properties"] for f in geo["features"]}
    assert set(props) == {"AP-anantapur", "TG-nalgonda"}
    assert props["TG-nalgonda"]["boundary_vintage"] == "fixture-2026"
