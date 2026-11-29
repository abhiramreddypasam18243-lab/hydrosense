"""Conservation rules engine (AC-45): structured triggers, AND of conditions, `any` groups."""

import pytest

from hydrosense.domain import rules as r

DRIP = r.Rule(
    id="micro",
    when={"irrigation_in": ["flood"], "min_deficit": 0.25},
    tip="Switch to drip",
    rationale="r",
    source="s",
)
RECHARGE = r.Rule(
    id="recharge",
    when={"any": [{"district_pss_in": ["High", "Severe"]}, {"min_share_critical_oe": 0.25}]},
    tip="Recharge",
    rationale="r",
    source="s",
)


def test_all_conditions_must_hold():
    assert r.fires(DRIP, {"irrigation": "flood", "deficit_ratio": 0.4})
    assert not r.fires(DRIP, {"irrigation": "drip", "deficit_ratio": 0.4})
    assert not r.fires(DRIP, {"irrigation": "flood", "deficit_ratio": 0.1})


def test_any_group_needs_one_alternative():
    assert r.fires(RECHARGE, {"district_pss": "Severe"})
    assert r.fires(RECHARGE, {"district_pss": "Normal", "share_critical_oe": 0.4})
    assert not r.fires(RECHARGE, {"district_pss": "Normal", "share_critical_oe": 0.1})


def test_unknown_values_do_not_fire():
    assert not r.fires(DRIP, {"irrigation": "flood", "deficit_ratio": None})
    assert not r.fires(RECHARGE, {})


def test_unknown_condition_is_an_error():
    bad = r.Rule("x", {"rainbow": 1}, "t", "r", "s")
    with pytest.raises(KeyError):
        r.fires(bad, {})


def test_applicable_keeps_order():
    ctx = {"irrigation": "flood", "deficit_ratio": 0.5, "district_pss": "High"}
    assert [x.id for x in r.applicable([DRIP, RECHARGE], ctx)] == ["micro", "recharge"]


def test_ac_45_every_configured_rule_fires_on_its_trigger_and_not_otherwise():
    from hydrosense.field import catalogue

    rules = catalogue.load_rules()
    assert {x.id for x in rules} >= {"micro_irrigation", "recharge", "lower_water_crop", "mulching"}
    for rule in rules:
        assert rule.fires_for and rule.silent_for, rule.id
        for ctx in rule.fires_for:
            assert r.fires(rule, ctx), (rule.id, ctx)
        for ctx in rule.silent_for:
            assert not r.fires(rule, ctx), (rule.id, ctx)
        assert rule.tip and rule.rationale and rule.source, rule.id
