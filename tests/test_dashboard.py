"""Dashboard pages: map legend, pattern, tooltip and search; field map; about page; units
(AC-55 to AC-58, AC-60, AC-63)."""

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from hydrosense.app import common
from tests.test_app_smoke import artefacts, field_artefacts  # noqa: F401 (fixtures)

ROOT = Path(__file__).resolve().parents[1]
MAP = str(ROOT / "hydrosense/app/views/map.py")


def _figure(at, index=0):
    return json.loads(at.get("plotly_chart")[index].proto.spec)


def _hatch(fig):
    return [t for t in fig["data"] if t["type"] == "scattergeo" and t.get("mode") == "lines"]


def _legend(fig):
    return [t for t in fig["data"] if t["type"] == "scattergeo" and t.get("showlegend")]


def test_ac_55_every_district_has_a_class_and_a_labelled_legend(artefacts):  # noqa: F811
    at = AppTest.from_file(MAP, default_timeout=60).run()
    fig = _figure(at)
    choropleths = [t for t in fig["data"] if t["type"] == "choropleth"]
    assert len(choropleths) == 1  # the GeoJSON is sent once
    assert set(choropleths[0]["locations"]) == {"TG-hyderabad"}  # every district in the file
    legend = _legend(fig)
    assert [t["name"] for t in legend] == ["Normal"]  # the fixture's only class, labelled
    assert legend[0]["marker"]["color"] == common.PSS_COLORS["Normal"]


def test_ac_55_insufficient_data_is_grey_and_hatched(artefacts):  # noqa: F811
    (artefacts / "district_hatch.json").write_text(
        json.dumps({"TG-hyderabad": [[[78.41, 17.3], [78.4, 17.31]]]}), encoding="utf-8"
    )
    at = AppTest.from_file(MAP, default_timeout=60).run()
    at.radio[0].set_value("Groundwater trend (May)").run()  # fixture: Hyderabad May trend exists
    assert not at.exception, at.exception[0].message
    assert not _hatch(_figure(at))  # Hyderabad has a trend: no hatch
    at.radio[0].set_value("Last monsoon rainfall").run()
    assert not _hatch(_figure(at))
    at.radio[0].set_value("Official: critical + over-exploited mandals").run()
    assert not at.exception
    import pandas as pd

    trends = pd.read_parquet(artefacts / "trends.parquet")
    trends.assign(district_id="TG-other").to_parquet(artefacts / "trends.parquet")  # none here
    at = AppTest.from_file(MAP, default_timeout=60).run()
    at.radio[0].set_value("Groundwater trend (May)").run()
    assert not at.exception
    fig = _figure(at)
    choropleth = next(t for t in fig["data"] if t["type"] == "choropleth")
    grey = common.TREND_COLORS["Insufficient history"]
    assert {c for _, c in choropleth["colorscale"]} == {grey}  # the only class: grey
    assert [t["name"] for t in _legend(fig)] == ["Insufficient history"]
    hatch = _hatch(fig)
    assert hatch and hatch[0]["lon"][:2] == [78.41, 78.4]
    assert "hatched" in " ".join(c.value for c in at.caption)


def test_ac_80_maps_draw_no_basemap_borders(field_artefacts):  # noqa: F811
    """Only the LGD district file is drawn: Plotly's own basemap (Natural Earth country lines,
    not India's official boundary) stays switched off on both maps."""
    import pandas as pd

    pd.DataFrame({"lat": [17.05], "lon": [78.05], "district_id": "TG-x"}).to_parquet(
        field_artefacts / "field_points.parquet"
    )
    for page in (MAP, str(ROOT / "hydrosense/app/views/field.py")):
        at = AppTest.from_file(page, default_timeout=60).run()
        geo = _figure(at)["layout"]["geo"]
        assert geo["visible"] is False, page
        assert not geo.get("showcountries") and not geo.get("showcoastlines"), page


def test_ac_65_map_draws_the_light_geojson_when_exported(artefacts):  # noqa: F811
    full = json.loads((artefacts / "districts.geojson").read_text(encoding="utf-8"))
    light = json.loads(json.dumps(full))
    light["features"][0]["properties"]["display"] = True  # marks the drawing copy
    (artefacts / "districts_display.geojson").write_text(json.dumps(light), encoding="utf-8")
    at = AppTest.from_file(MAP, default_timeout=60).run()
    choropleth = next(t for t in _figure(at)["data"] if t["type"] == "choropleth")
    assert choropleth["geojson"]["features"][0]["properties"]["display"] is True


def test_ac_56_tooltip_has_value_unit_class_range_and_factors(artefacts):  # noqa: F811
    at = AppTest.from_file(MAP, default_timeout=60).run()
    trace = next(t for t in _figure(at)["data"] if t["type"] == "choropleth")
    template = trace["hovertemplate"]
    for part in ("State", "Season", "Predicted depth", "Top factors", "Stress class"):
        assert part in template, part
    row = trace["customdata"][0]
    text = " ".join(str(x) for x in row)
    assert "Telangana" in text and "10.5 m below ground (80% range 9.5–11.5 m)" in text
    assert "May 2026 (pre-monsoon)" in text and "shallower by 0.5 m" in text


def test_ac_57_search_opens_the_district_page(artefacts):  # noqa: F811
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=60).run()
    search = next(s for s in at.selectbox if s.label == "Find a district")
    assert search.value is None and search.placeholder.startswith("Type a district name")
    search.set_value("TG-hyderabad").run()
    assert not at.exception
    assert any(t.value == "District history" for t in at.title)
    assert at.query_params["district"] in ("TG-hyderabad", ["TG-hyderabad"])


def test_ac_58_field_planner_has_a_clickable_map(field_artefacts):  # noqa: F811
    import pandas as pd

    pd.DataFrame({"lat": [17.05, 17.15], "lon": [78.05, 78.25], "district_id": "TG-x"}).to_parquet(
        field_artefacts / "field_points.parquet"
    )
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=60).run()
    assert not at.exception
    chart = at.get("plotly_chart")[0].proto
    assert "points" in [str(m).lower() for m in chart.selection_mode] or chart.selection_mode
    fig = json.loads(chart.spec)
    assert fig["data"][1]["type"] == "scattergeo" and fig["data"][1]["mode"] == "markers"
    assert "click to pick" in fig["data"][1]["hovertemplate"]


def test_ac_58_field_result_shows_the_section_12_outputs(field_artefacts):  # noqa: F811
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/field.py"), default_timeout=120).run()
    next(s for s in at.selectbox if s.label == "Irrigation").set_value("flood")
    at.button[0].click().run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    for need in (
        "Field stress",
        "Crop water need (ETc)",
        "Rain-fed deficit",
        "Irrigation to apply",
    ):
        assert need in labels
    breakdown = json.loads(at.get("plotly_chart")[0].proto.spec)["data"][0]["y"]
    assert breakdown == [
        "Crop water need (ETc)",
        "Rain used",
        "Stored soil water used",
        "Not met if rain-fed",
        "Irrigation needed (net)",
    ]
    headers = [h.value for h in at.subheader]
    assert "Lower-water crops for this field" in headers and "One-year plan" in headers
    assert "Water-saving tips" in headers
    assert any("needs about" in m.value for m in at.markdown)  # insight sentence


def test_ac_60_about_page(artefacts):  # noqa: F811
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/about.py"), default_timeout=60).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Data snapshot" in text and "May 2017 (pre-monsoon)" in text
    for part in ("Allen, R.G.", "Portmann", "Pai, D.S.", "Paddy", "Disclaimer", "SHAP"):
        assert part in text, part
    assert common.DISCLAIMER in text
    headers = [h.value for h in at.subheader]
    assert headers == ["How it works", "Data sources, licences and attribution", "Limitations"]
    sources = at.dataframe[0].value
    assert {"Licence and attribution", "Provider", "Source"} <= set(sources.columns)


def test_ac_63_district_prediction_has_units_range_and_season(artefacts):  # noqa: F811
    at = AppTest.from_file(str(ROOT / "hydrosense/app/views/district.py"), default_timeout=60).run()
    text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
    assert "80% range: 9.5–11.5 m below ground" in text
    assert any("May 2026 (pre-monsoon)" in s.value for s in at.subheader)
    assert "Predicted depth in Hyderabad (Telangana) for May 2026 (pre-monsoon): 10.5 m" in text
