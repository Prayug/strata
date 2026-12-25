"""V14, the fifth reading: two groups of a study are set against each other on the days both could be judged on, and a day in both is one draw, not two. All days and
prices are SYNTHETIC."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest
from scipy import stats as sp

from strata.plan import affected as AF
from strata.plan import insight as I
from strata.plan import result as R
from strata.plan import schema as S
from strata.plan import stats as ST

DAYS = [f"2024-{m:02d}-{d:02d}" for m in range(1, 13) for d in range(1, 29)]


def group(label: str, outcome: dict, blind: list = ()) -> dict:
    hits, misses = [d for d, v in outcome.items() if v], [d for d, v in outcome.items() if not v]
    return {"label": label, "selected": sorted(outcome), "not_evaluable": sorted(blind),
            "measure": {"type": "frequency", "hits": hits, "misses": misses, "k": len(hits), "n": len(outcome), "percent": 100 * len(hits) / len(outcome) if outcome else None}}


def raw(*groups: dict) -> dict:
    return {"selected": DAYS, "groups": list(groups), "measure": groups[-1]["measure"]}


def test_a_group_that_begins_later_is_compared_on_the_days_both_could_be_judged_on():
    up = {d: int(i % 2 == 0 if i < 300 else i % 3 == 0) for i, d in enumerate(DAYS)}   # 336 days: half of them up to October, a third after it
    late = DAYS[300:]
    a = raw(group("above 10:00", {d: up[d] for d in late[::2]}, blind=DAYS[:300]), group("every day", up))
    g = I.same_ground(a)
    assert (g["unjudged"], g["of"], g["days"]) == ([("above 10:00", 300)], 336, 36)
    assert [(r["label"], r["k"], r["n"]) for r in g["rows"]] == [("above 10:00", 6, 18), ("every day", 12, 36)]   # a third of both, by hand
    words = I.ground_words(g, lambda i, x: "")
    assert words == ("\u201cabove 10:00\u201d could not be judged on 300 of the 336 days, so the groups do not rest on the same days. On the 36 days on which both could be: "
                     "above 10:00 33.3% (6 of 18) and every day 33.3% (12 of 36), a difference of 0.0 percentage points.")
    d = I.groups_apart(a)
    assert d["difference_points"] == pytest.approx(0) and d["on_days"] == 36 and d["p_value"] == pytest.approx(1)


def test_days_outside_the_conditions_the_groups_share_are_not_counted_as_days_that_could_not_be_judged():
    """The shared condition could be judged from day 100 on and holds on every second of them; one group knows its own condition on two thirds of those."""
    asked = DAYS[100::2]
    up = {d: i % 2 for i, d in enumerate(asked)}
    a = {**raw(group("a", {d: up[d] for d in asked[40:]}, blind=[*DAYS[:100], *asked[:40]]), group("b", up, blind=DAYS[:100])), "selected": asked}
    g = I.same_ground(a)
    assert (g["unjudged"], g["of"], g["days"]) == ([("a", 40)], 118, 78) and I.ground_words(g, lambda i, x: "").startswith("\u201ca\u201d could not be judged on 40 of the 118 days")
    assert I.same_ground({**raw(group("a", {d: up[d] for d in asked[::2]}, blind=DAYS[:100]), group("b", up, blind=DAYS[:100])), "selected": asked}) is None


def test_a_day_or_two_that_could_not_be_judged_change_nothing_and_no_day_in_common_is_said():
    up = {d: i % 2 for i, d in enumerate(DAYS)}
    assert I.same_ground(raw(group("a", {d: up[d] for d in DAYS[2::2]}, blind=DAYS[:2]), group("every day", up))) is None
    apart = I.same_ground(raw(group("a", {d: up[d] for d in DAYS[:100]}, blind=DAYS[100:]), group("b", {d: up[d] for d in DAYS[100:]}, blind=DAYS[:100])))
    assert I.ground_words(apart, lambda i, x: "").endswith("There is no day on which both could be, so they are not set against each other.")
    assert I.groups_apart(raw(group("a", {d: up[d] for d in DAYS[:100]}, blind=DAYS[100:]), group("b", {d: up[d] for d in DAYS[100:]}, blind=DAYS[:100]))) is None


def test_groups_that_miss_the_same_number_of_days_are_named_together():
    up = {d: i % 2 for i, d in enumerate(DAYS)}
    late = lambda label, n: group(label, {d: up[d] for d in DAYS[n:]}, blind=DAYS[:n])  # noqa: E731
    say = lambda *g: I.ground_words(I.same_ground(raw(*g, group("every day", up))), lambda i, x: "").split(", so")[0]  # noqa: E731
    assert say(late("a", 100), late("b", 100)) == "\u201ca\u201d and \u201cb\u201d could not be judged on 100 of the 336 days"
    assert say(late("a", 100), late("b", 120)) == "\u201ca\u201d could not be judged on 100 and \u201cb\u201d could not be judged on 120 of the 336 days"


def test_averages_are_compared_on_the_same_days_too():
    value = {d: (1.0 if i < 200 else 3.0) for i, d in enumerate(DAYS)}
    st = lambda label, days, blind=(): {"label": label, "selected": days, "not_evaluable": list(blind), "measure": {"type": "statistics", "values": [[d, value[d]] for d in days]}}  # noqa: E731
    a = {"selected": DAYS, "groups": [st("late", DAYS[250:300], DAYS[:200]), st("every day", DAYS)]}
    assert [(r["n"], r["mean"]) for r in I.same_ground(a)["rows"]] == [(50, 3.0), (136, 3.0)]
    assert "late 3.00 (50 days) and every day 3.00 (136 days)." in I.ground_words(I.same_ground(a), lambda i, x: f"{x:.2f}")
    assert I.groups_apart(a)["difference_of_means"] == 0


def test_a_group_inside_the_other_is_tested_against_the_days_outside_it():
    a, b = {d: int(i < 120) for i, d in enumerate(DAYS[:168])}, {d: int(i < 120 or 168 <= i < 252) for i, d in enumerate(DAYS)}   # 120 of 168, and 204 of 336
    t, by_hand = ST.two_groups(a, b, True), ST.two_proportions(120, 168, 84, 168)
    assert t["difference"] == pytest.approx(100 * (120 / 168 - 204 / 336)) and t["p_value"] == pytest.approx(by_hand["p_value"]) and t["method"] == "z_outside"
    assert ST.two_proportions(120, 168, 204, 336)["p_value"] > 100 * t["p_value"]      # as it was: two samples that have nothing in common
    assert ST.two_groups(b, a, True)["p_value"] == pytest.approx(t["p_value"]) and ST.two_groups(b, a, True)["difference"] == pytest.approx(-t["difference"])


def test_two_rules_on_the_same_days_are_tested_by_the_days_they_part_on():
    rng = random.Random(4)
    a, b = {d: rng.randint(0, 1) for d in DAYS}, {d: rng.randint(0, 1) for d in DAYS}
    first, second = sum(a[d] > b[d] for d in DAYS), sum(a[d] < b[d] for d in DAYS)
    assert ST.two_groups(a, b, True)["p_value"] == pytest.approx(float(sp.binomtest(first, first + second).pvalue)) and ST.two_groups(a, b, True)["method"] == "sign_test"
    x, y = {d: rng.gauss(0, 1) for d in DAYS}, {d: rng.gauss(0.1, 1) for d in DAYS}
    assert ST.two_groups(x, y, False)["p_value"] == pytest.approx(float(sp.ttest_rel([x[d] for d in DAYS], [y[d] for d in DAYS]).pvalue))


def test_groups_without_a_day_in_common_are_tested_as_before():
    a, b = {d: int(i % 3 == 0) for i, d in enumerate(DAYS[:150])}, {d: int(i % 2 == 0) for i, d in enumerate(DAYS[150:])}
    old = ST.two_proportions(50, 150, 93, 186)
    assert ST.two_groups(a, b, True) == {"difference": old["difference_points"], "p_value": old["p_value"], "method": "z"}
    x, y = {d: float(i % 7) for i, d in enumerate(DAYS[:150])}, {d: float(i % 5) for i, d in enumerate(DAYS[150:])}
    assert ST.two_groups(x, y, False)["p_value"] == ST.two_means(list(x.values()), list(y.values()))["p_value"]


@pytest.mark.parametrize("shares", [True, False], ids=["shares", "averages"])
@pytest.mark.parametrize("same", [True, False], ids=["one outcome", "two outcomes"])
def test_where_nothing_differs_a_gap_is_called_rare_about_five_times_in_a_hundred(shares, same):
    """336 days, 200 of them in the first group and 220 in the second, 84 in both; both have the same true share or average."""
    rng = np.random.default_rng(11)
    trials, rare = 1500, 0
    for _ in range(trials):
        one = rng.random(336) if shares else rng.standard_normal(336)
        two = one if same else 0.6 * one + 0.4 * rng.random(336) if shares else (one if same else 0.6 * one + 0.8 * rng.standard_normal(336))
        cut = np.median(two) if shares else 0
        a = {d: (int(one[i] > 0.5) if shares else float(one[i])) for i, d in enumerate(DAYS[:200])}
        b = {d: (int(two[116 + i] > (0.5 if same else cut)) if shares else float(two[116 + i])) for i, d in enumerate(DAYS[116:])}
        p = ST.two_groups(a, b, shares)["p_value"]
        rare += p < 0.05
    assert 0.03 <= rare / trials <= 0.07, rare / trials


def test_too_few_days_for_a_test_get_none():
    a, b = {d: 1 for d in DAYS[:4]}, {**{d: 0 for d in DAYS[2:300]}, DAYS[2]: 1}
    assert ST.two_groups(a, b, True)["p_value"] is None and ST.two_groups({}, b, True) is None
    assert ST.two_groups(a, dict(a), True)["p_value"] is None      # the same group twice


def record(a: dict, engine: str) -> dict:
    plan = {"kind": "study", "symbol": "SPY", "period": {}, "where": [], "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}},
            "groups": [{"label": g["label"], "where": [{"type": "compare", "left": "close", "op": ">", "right": {"type": "price", "at": {"clock": "10:00"}}}]} if g["not_evaluable"] else {"label": g["label"]} for g in a["groups"]]}
    parsed = S.Study.model_validate(plan)
    old = ST.two_proportions(*(x for g in a["groups"] for x in (g["measure"]["k"], g["measure"]["n"])))
    figures = {"measure": a["measure"], "groups": [{"label": g["label"], "not_evaluable": len(g["not_evaluable"]), "measure": {k: v for k, v in g["measure"].items() if k not in ("hits", "misses")}} for g in a["groups"]],
               "difference": {"between": [g["label"] for g in a["groups"]], "difference_points": old["difference_points"], "p_value": old["p_value"], "method": old["method"]}}
    return {"kind": "study", "status": "confirmed", "symbol": "SPY", "engine_version": engine, "plan": plan, "figures": figures, "_raw": {"first": a}, "headline": R.headline(parsed, a)}


def test_a_stored_result_is_read_with_the_fair_comparison_and_is_told_what_changed():
    up = {d: int(i % 2 == 0 if i < 100 else i % 3 == 0) for i, d in enumerate(DAYS)}
    a = raw(group("above 10:00", {d: up[d] for d in DAYS[100::2]}, blind=DAYS[:100]), group("every day", up))
    rec = record(a, "7.2.4")
    assert "The difference is" not in rec["headline"] and "On the 236 days on which both could be:" in rec["headline"]
    short, finding = I._group_short(rec), next(f for f in I.study(rec)["findings"] if f["id"] == "groups")["text"]
    assert short[1].startswith("\u201cabove 10:00\u201d could not be judged on 100 of the 336 days") and "On the 236 days on which both could be:" in finding
    said = [s for _, s in AF.corrections(rec)]
    assert any("could not be judged on every day another one counts" in s for s in said) and any("have days in common" in s for s in said)
    assert {level for level, s in AF.corrections(rec) if "groups" in s} == {AF.LEVEL_OF["report"]}
    assert AF.corrections({**rec, "engine_version": AF.current()}) == []
    apart = raw(group("up days", {d: up[d] for d in DAYS[::2]}), group("other days", {d: up[d] for d in DAYS[1::2]}))
    assert not [s for _, s in AF.corrections(record(apart, "7.2.4")) if "groups" in s]


def test_a_very_small_gap_is_not_a_division_by_zero():
    same = {d: 1 for d in DAYS}
    assert ST.two_groups({d: 1 for d in DAYS[:200]}, {d: 1 for d in DAYS[100:]}, True)["p_value"] is None
    assert ST.two_groups(same, {d: 1 for d in DAYS[:50]}, True)["p_value"] is None
    assert ST.two_groups({d: 2.0 for d in DAYS[:200]}, {d: 2.0 for d in DAYS[100:]}, False)["p_value"] is None
    assert not math.isnan(ST.two_groups(same, {d: 0 for d in DAYS}, True)["p_value"])
