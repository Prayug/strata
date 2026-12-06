"""The two study calculators agree on random plans (V11, PLAN_CALCULATION.md).

`strata.plan.study` and `strata.plan.recheck` are written from the same document by different hands, and a figure is shown
as confirmed only when they agree. Here a seeded generator (tests/v11_plan_generator.py) writes study plans over the whole
study language, and both calculators run them on a store made for trouble: clock changes in New York and in Europe on
different dates, early closes, sessions that are not whole minute sessions, a session without bars, a close outside every
bar, equal highs, volume zero, a VIX record with gaps and rows on days without a session, and a variant read with nulls.

No disagreement is open. The two this drive found (a `between` with a bound that has no value; a VWAP half-way between two
ticks) were settled by rulings in PLAN_CALCULATION.md and are pinned below as minimal plans with the document's answer for
each side. Any disagreement of a random plan, and any crash on one side only, fails. A finding that is still open would be
named in KNOWN with the rewrite that removes it, and its plans counted apart, until it is fixed: KNOWN is empty.
"""
from __future__ import annotations

import json

import pytest
from pydantic import TypeAdapter

from strata.plan import agree, recheck, schema as S, study, validate
from tests import v11_plan_generator as G

TA = TypeAdapter(S.Plan)
SEED = 20261204
N_TROUBLE, N_NULLS = 300, 100


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    root = tmp_path_factory.mktemp("fuzz_store")
    G.build_store(root)
    nroot = tmp_path_factory.mktemp("fuzz_nulls")  # its own folder: the calculators keep what they read per store
    G.build_store(nroot)
    return {"trouble": G.MarketStore(root / "market"), "nulls": G.NullStore(nroot / "market")}


def _clear():
    for m in (study, recheck):
        m.clear_cache()


def _both(plan, st):
    out = []
    for fn in (study.calculate, recheck.calculate):
        try:
            out.append((fn(plan, st), None))
        except Exception as e:  # noqa: BLE001 - a crash on one side only is itself the finding
            out.append((None, f"{type(e).__name__}: {e}"))
    return out


def _rewrite(x, fn):
    if isinstance(x, dict):
        return fn({k: _rewrite(v, fn) for k, v in x.items()})
    if isinstance(x, list):
        return [_rewrite(v, fn) for v in x]
    return x


def _between_as_two(n):
    if n.get("type") == "between":
        return {"type": "all", "of": [{"type": "compare", "left": n["value"], "op": ">=", "right": n["low"]},
                                      {"type": "compare", "left": n["value"], "op": "<=", "right": n["high"]}]}
    return n


def _vwap_as_price(n):
    return {"type": "price", "at": n["at"], "day": n.get("day", 0)} if n.get("type") == "vwap" else n


# A disagreement is put down to an open finding when rewriting that part of the plan away makes the two agree. Nothing is
# open: the rewrites of the two settled findings are kept for the test of the mechanism at the foot of this file.
KNOWN: dict = {}
SETTLED = {"a `between` with a bound that has no value": _between_as_two, "a VWAP half-way between two ticks": _vwap_as_price}


def _agrees(raw, st) -> bool:
    plan = TA.validate_python(raw)
    (a, ea), (b, eb) = _both(plan, st)
    return ea is None and eb is None and agree.compare(a, b)["agree"]


def _known_cause(raw, st) -> str | None:
    for name, fn in KNOWN.items():
        other = _rewrite(raw, fn)
        if other != raw and not validate.check(TA.validate_python(other)) and _agrees(other, st):
            return name
    return None


@pytest.mark.parametrize("kind,n,seed", [("trouble", N_TROUBLE, SEED), ("nulls", N_NULLS, SEED + 1)])
def test_random_plans_agree(stores, kind, n, seed):
    st = stores[kind]
    _clear()
    h = G.hints(st)
    symbols = ("SPY",) * 6 + ("QQQ", "IWM") if kind == "trouble" else ("SPY",)
    ran, known, bad = 0, {}, []
    for i in range(n):
        raw = G.Gen(seed * 1_000_003 + i, h, symbols, focus=bool(i % 2)).study()
        try:
            plan = TA.validate_python(raw)
        except Exception:  # noqa: BLE001 - the generator may write what the schema refuses; that is the schema's job
            continue
        if validate.check(plan):
            continue
        ran += 1
        (a, ea), (b, eb) = _both(plan, st)
        if ea and eb:
            continue  # both refuse: a refusal, not a finding
        if ea or eb:
            bad.append({"plan": raw, "study": ea, "recheck": eb})
            continue
        c = agree.compare(a, b)
        if c["agree"] and json.dumps(a, default=str) == json.dumps(b, default=str):
            continue
        cause = _known_cause(raw, st) if not c["agree"] else None
        if cause:
            known[cause] = known.get(cause, 0) + 1
            continue
        bad.append({"plan": raw, "differences": c["differences"][:3] or "agree.compare passes but the JSON differs"})
    assert ran >= n // 2, f"only {ran} of {n} generated plans passed validation: steer the generator"
    assert not bad, json.dumps(bad[:3], default=str, indent=1)


def _run(st, raw):
    _clear()
    plan = TA.validate_python(raw)
    assert not validate.check(plan)
    (a, ea), (b, eb) = _both(plan, st)
    assert ea is None and eb is None, (ea, eb)
    return a, b


# Minimal plans of the settled findings, each with what PLAN_CALCULATION.md says the answer is.
F1_LAST_SESSION = {  # 2025-02-21 is the last session: the next close has no value, and 590 <= close is false
    "kind": "study", "symbol": "SPY", "period": {"start": "2025-02-21", "end": "2025-02-21"}, "measure": {"type": "count"},
    "where": [{"type": "between", "value": "close", "low": 10000, "high": {"type": "close", "day": 1}}]}
F1_LONDON_WEEK = {  # 21:00 London is 16:00 New York except in the week Europe has changed its clocks and New York has not
    "kind": "study", "symbol": "SPY", "period": {"start": "2024-10-28", "end": "2024-11-08"}, "measure": {"type": "count"},
    "where": [{"type": "between", "value": {"type": "time_of", "what": "low"}, "low": {"type": "clock", "at": "15:59"},
               "high": {"type": "clock", "at": {"clock": "21:00", "zone": "Europe/London"}}}]}
F2_VWAP = {"kind": "study", "symbol": "SPY", "period": {"start": "2025-01-03", "end": "2025-01-03"},
           "measure": {"type": "rows", "columns": [{"label": "vwap", "value": {"type": "vwap", "at": {"anchor": "open", "minutes": 29}}}]}}


def test_between_with_a_missing_bound_is_unknown(stores):
    a, b = _run(stores["trouble"], F1_LAST_SESSION)
    assert agree.compare(a, b)["agree"]
    assert a["conditions"][0]["unknown"] == 1 and a["not_evaluable"] == ["2025-02-21"]


def test_between_with_a_zone_bound_outside_the_session_is_unknown(stores):
    a, b = _run(stores["trouble"], F1_LONDON_WEEK)
    assert agree.compare(a, b)["agree"]
    week = ["2024-10-28", "2024-10-29", "2024-10-30", "2024-10-31", "2024-11-01"]
    assert set(week) <= set(a["not_evaluable"])


def test_a_vwap_half_way_between_two_ticks_goes_to_the_even_tick(stores):
    """The VWAP before 09:59 on 2025-01-03 is 95933/160 = 599.58125, worked out exactly, a tie to the even tick: 599.5812
    (PLAN_CALCULATION.md section 3, `vwap`)."""
    a, b = _run(stores["trouble"], F2_VWAP)
    assert agree.compare(a, b)["agree"]
    assert a["measure"]["rows"][0]["values"] == [599.5812]


def test_the_known_answers_of_the_other_side(stores):
    """The side that follows the document in each finding, so that a fix to one side cannot be met by breaking the other."""
    _, b = _run(stores["trouble"], F1_LAST_SESSION)
    assert b["conditions"][0]["unknown"] == 1
    _, b = _run(stores["trouble"], F1_LONDON_WEEK)
    assert {"2024-10-28", "2024-10-29", "2024-10-30", "2024-10-31", "2024-11-01"} <= set(b["not_evaluable"])
    _, b = _run(stores["trouble"], F2_VWAP)
    assert b["measure"]["rows"][0]["values"] == [599.5812]


def test_a_symbol_without_sessions_is_refused_by_both(stores):
    plan = TA.validate_python({"kind": "study", "symbol": "DIA", "measure": {"type": "count"}})
    _clear()
    (a, ea), (b, eb) = _both(plan, stores["trouble"])
    assert a is None and b is None and ea.startswith("ValueError") and eb.startswith("ValueError")


def test_the_store_has_the_edges_it_promises(stores):
    """The trouble store is what the module says: a check of the generator, so that a change to it cannot quietly remove an edge."""
    st = stores["trouble"]
    d = st.read_daily("SPY")
    assert d.height >= 80 and G.NULL_CLOSE in set(d["date"]) and d.filter(d["date"] == G.NULL_CLOSE)["close"][0] is None
    assert G.date(2024, 11, 29) in set(d["date"]) and G.date(2024, 12, 24) in set(d["date"])   # early closes
    days = set(st.read_minutes("SPY")["ts"].dt.convert_time_zone("America/New_York").dt.date())
    assert G.NO_BARS not in days and G.NO_BARS_2 not in days
    vix = set(st.read_daily("VIX")["date"])
    assert not (G.VIX_MISSING & vix) and G.date(2024, 11, 28) in vix


def test_nothing_is_open_and_the_settled_rewrites_still_apply():
    """A random plan may not be excused by a finding: KNOWN is empty. The rewrites of the settled findings still change
    the plans they were written for, so the mechanism is ready for the next finding."""
    assert KNOWN == {}
    assert _rewrite(F1_LAST_SESSION, SETTLED["a `between` with a bound that has no value"]) != F1_LAST_SESSION
    assert _rewrite(F2_VWAP, SETTLED["a VWAP half-way between two ticks"]) != F2_VWAP
