"""Conservation rules (spec 7.6): structured triggers, no code evaluation. Pure functions.

A trigger is a set of conditions that must all hold; an ``any`` list holds alternatives of
which at least one must hold. A condition on a value that is unknown (None) is false.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CONDITIONS = {
    "irrigation_in": lambda ctx, v: ctx.get("irrigation") in v,
    "min_deficit": lambda ctx, v: _ge(ctx.get("deficit_ratio"), v),
    "district_pss_in": lambda ctx, v: ctx.get("district_pss") in v,
    "min_share_critical_oe": lambda ctx, v: _ge(ctx.get("share_critical_oe"), v),
    "min_mean_et0": lambda ctx, v: _ge(ctx.get("mean_et0"), v),
    "crop_high_water": lambda ctx, v: bool(ctx.get("crop_high_water")) == v,
}


def _ge(value, threshold) -> bool:
    return value is not None and value >= threshold


@dataclass(frozen=True)
class Rule:
    id: str
    when: dict
    tip: str
    rationale: str
    source: str
    fires_for: list = field(default_factory=list)
    silent_for: list = field(default_factory=list)


def _holds(conditions: dict, ctx: dict) -> bool:
    for key, value in conditions.items():
        if key == "any":
            if not any(_holds(alt, ctx) for alt in value):
                return False
        elif key not in CONDITIONS:
            raise KeyError(f"unknown condition {key!r}")
        elif not CONDITIONS[key](ctx, value):
            return False
    return True


def fires(rule: Rule, ctx: dict) -> bool:
    return _holds(rule.when, ctx)


def applicable(rules: list[Rule], ctx: dict) -> list[Rule]:
    return [r for r in rules if fires(r, ctx)]
