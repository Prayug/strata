"""V11: the guide a model reads before it writes a plan (strata.plan.guide).

Every example must be a plan the tools accept as written (schema, static checks, and for studies the toolkit's own parse on
the small fixture store), its reading must render, the text may only name fields and values the schema has, and the guide
must stay short enough for a small local model."""
from __future__ import annotations

import itertools
import json
import re
import typing

import pytest
from pydantic import BaseModel, TypeAdapter

from strata.plan import guide as G
from strata.plan import render as R
from strata.plan import schema as S
from strata.plan import toolkit as T
from strata.plan import validate as V
from strata.plan.worker import Inline
from tests import v11_fixture as F

PLAN = TypeAdapter(S.Plan)
# what the tools accept before the schema sees a plan (Toolkit._prepare): a period counted back, and an earlier result's dates
PREPARED = {"last", "years", "months", "sessions", "from_result", "which", "group"}
# budgets: about 2,500 words with the examples (JSON counted word by word as written), for a small model to hold
WORDS, CHARS = 2780, 19600  # 2,700 and 19,500 until four rules found on V10's held-out questions were added (a lone Pacific time, a bare "200% stop", the new figures, shares held throughout)


_N = itertools.count(1)


def _fill(node, last: bool = True):
    """The plan as the tools hand it to the schema: an earlier result's dates written out (different ones each time, as two
    groups of an earlier result have), and, unless `last` is False, a period counted back as dates."""
    if isinstance(node, list):
        return [_fill(x, last) for x in node]
    if not isinstance(node, dict):
        return node
    if node.get("type") == "dates" and "from_result" in node:
        k, days = next(_N) % 20, F.sessions()  # trading days of the fixture store
        return {"type": "dates", "dates": [str(days[k]), str(days[k + 20])], "label": f"the {node.get('which')} of an earlier result"}
    out = {key: _fill(v, last) for key, v in node.items()}
    if last and isinstance(out.get("period"), dict) and "last" in out["period"]:
        out["period"] = {"start": "2020-12-01", "end": "2025-11-28"}
    return out


def _names() -> set[str]:
    """Every field name (and alias) and every literal value of the schema's models."""
    out: set[str] = set()

    def literals(tp) -> None:
        if typing.get_origin(tp) is typing.Literal:
            out.update(str(a) for a in typing.get_args(tp))
        for a in typing.get_args(tp):
            literals(a)
    for obj in vars(S).values():
        if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
            for name, f in obj.model_fields.items():
                out.add(name)
                if f.alias:
                    out.add(f.alias)
                literals(f.annotation)
    return out | set(S.NAMED)


@pytest.fixture
def tk(tmp_path):
    st = F.build(tmp_path)
    return T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


@pytest.mark.parametrize("question,plan", G.EXAMPLES, ids=[q[:50] for q, _ in G.EXAMPLES])
def test_every_example_is_a_plan_the_static_checks_accept_and_its_reading_renders(question, plan):
    node = PLAN.validate_python(_fill(plan))
    assert node.kind == plan["kind"]
    assert [str(p) for p in V.check(node)] == []
    text = R.sentence(node)
    assert text.startswith(f"On {plan['symbol']}") and text.endswith(".") and len(text) > 60
    assert R.parts(node)
    assert list(node.assumptions) == plan.get("assumptions", [])


@pytest.mark.parametrize("question,plan", G.STUDY_EXAMPLES, ids=[q[:50] for q, _ in G.STUDY_EXAMPLES])
def test_every_study_example_passes_the_toolkits_own_parse(tk, question, plan):
    """On the fixture store, which holds SPY only: the instrument is set to SPY; `last` is turned into dates by the toolkit."""
    node = tk.parse({**_fill(plan, last=False), "symbol": "SPY"})
    assert node.symbol == "SPY"
    if "last" in plan.get("period", {}):
        assert node.period.start is not None and str(node.period.end) == str(F.sessions()[-1])


def test_dates_from_an_earlier_result_are_filled_in_by_the_toolkit(tk):
    rid = tk.call("run_study", {"plan": F.UP_DAY})["result_id"]
    q, plan = next((q, p) for q, p in G.STUDY_EXAMPLES if "from_result" in json.dumps(p))
    plan = json.loads(json.dumps(plan).replace('"<result_id>"', json.dumps(rid)).replace('"losers"', '"misses"').replace('"winners"', '"hits"'))
    node = tk.parse(plan)
    assert [len(g.where[0].dates) for g in node.groups] == [20, 20]


def test_the_guide_is_given_by_topic_and_shows_every_example():
    study, backtest, both = G.guide("study"), G.guide("backtest"), G.guide("all")
    assert study == G.study_guide() and backtest == G.backtest_guide() and both == study + "\n\n" + backtest
    assert "HOW TO WRITE A STUDY PLAN" in study and "HOW TO WRITE A BACKTEST PLAN" not in study
    assert "HOW TO WRITE A BACKTEST PLAN" in backtest and "HOW TO WRITE A STUDY PLAN" not in backtest
    assert G.EXAMPLES == G.STUDY_EXAMPLES + G.BACKTEST_EXAMPLES
    for q, plan in G.STUDY_EXAMPLES:
        assert q in study and json.dumps(plan, separators=(", ", ": ")) in study
    for q, plan in G.BACKTEST_EXAMPLES:
        assert q in backtest and json.dumps(plan, separators=(", ", ": ")) in backtest
    assert all(p["kind"] == "study" for _, p in G.STUDY_EXAMPLES) and all(p["kind"] == "backtest" for _, p in G.BACKTEST_EXAMPLES)


def test_the_guide_names_only_fields_and_values_the_plan_language_has():
    known = _names() | PREPARED | {t["name"] for t in T.TOOLS} | {"underlying_change_per_100_shares"}  # a figure of a backtest result (test_v11_backtest holds it to that)
    text = G.guide("all")
    quoted = set(re.findall(r"`([^`\s]+)`", text))
    keys = set(re.findall(r'"([A-Za-z_]+)"\s*:', text))
    assert quoted and keys
    assert sorted(quoted - known) == [] and sorted(keys - known) == []


def test_the_guide_stays_short_enough_for_a_small_model():
    for text in (G.study_guide(), G.backtest_guide()):
        assert len(text.split()) <= WORDS and len(text) <= CHARS


def _has(examples, test) -> bool:
    def walk(n):
        if test(n):
            return True
        if isinstance(n, dict):
            return any(walk(v) for v in n.values())
        return isinstance(n, list) and any(walk(v) for v in n)
    return any(walk(p) for _, p in examples)


@pytest.mark.parametrize("what,test", [
    ("several measures", lambda n: isinstance(n, dict) and isinstance(n.get("measure"), list)),
    ("groups", lambda n: isinstance(n, dict) and bool(n.get("groups"))),
    ("split by a calendar unit", lambda n: isinstance(n, dict) and isinstance(n.get("split_by"), dict)),
    ("a period counted back", lambda n: isinstance(n, dict) and "last" in n),
    ("an explicit start", lambda n: isinstance(n, dict) and "start" in n),
    ("a range", lambda n: isinstance(n, dict) and n.get("type") == "between"),
    ("a whole month", lambda n: isinstance(n, dict) and n.get("type") == "period_close"),
    ("an earlier result's dates", lambda n: isinstance(n, dict) and "from_result" in n),
    ("a time in another zone", lambda n: isinstance(n, dict) and n.get("zone") not in (None, S.NY)),
    ("a moving average", lambda n: isinstance(n, dict) and n.get("type") == "rolling" and n.get("stat") == "mean"),
    ("a streak", lambda n: isinstance(n, dict) and n.get("type") == "streak"),
    ("a race", lambda n: isinstance(n, dict) and n.get("type") == "race"),
] + [(f"the measure {m}", (lambda m: lambda n: isinstance(n, dict) and n.get("type") == m)(m))
     for m in ("frequency", "statistics", "time_distribution", "path", "race", "rows", "count")])
def test_the_study_examples_cover_what_people_ask(what, test):
    assert _has(G.STUDY_EXAMPLES, test), what


@pytest.mark.parametrize("what,test", [
    ("a strike by delta", lambda n: isinstance(n, dict) and n.get("type") == "delta"),
    ("a strike percent out of the money", lambda n: isinstance(n, dict) and n.get("type") == "percent_otm"),
    ("a strike in dollars from the money", lambda n: isinstance(n, dict) and n.get("type") == "atm" and n.get("points")),
    ("a strike in listed strikes from the money", lambda n: isinstance(n, dict) and n.get("type") == "atm" and n.get("strikes")),
    ("a strike from another leg", lambda n: isinstance(n, dict) and n.get("type") == "from_leg"),
    ("a butterfly body", lambda n: isinstance(n, dict) and n.get("quantity") == 2),
    ("an expiration in days", lambda n: isinstance(n, dict) and "days" in n and "side" not in n),
    ("an expiration in sessions", lambda n: isinstance(n, dict) and "sessions" in n and "side" not in n),
    ("an expiration by weekday", lambda n: isinstance(n, dict) and n.get("weekday") in S.WEEKDAYS),
    ("an expiration pick", lambda n: isinstance(n, dict) and "pick" in n),
    ("several entry times", lambda n: isinstance(n, dict) and isinstance(n.get("at"), list) and len(n["at"]) > 1),
    ("a trigger", lambda n: isinstance(n, dict) and "trigger" in n),
    ("a condition at the moment of entry", lambda n: n == "entry"),
    ("max_open", lambda n: isinstance(n, dict) and "max_open" in n),
    ("alternative positions", lambda n: isinstance(n, dict) and "positions" in n),
    ("shares", lambda n: isinstance(n, dict) and n.get("shares")),
    ("a target in percent", lambda n: isinstance(n, dict) and "percent" in (n.get("profit_target") or {})),
    ("a stop as a multiple", lambda n: isinstance(n, dict) and "multiple" in (n.get("stop_loss") or {})),
    ("a stop in percent", lambda n: isinstance(n, dict) and "percent" in (n.get("stop_loss") or {})),
    ("an underlying move", lambda n: isinstance(n, dict) and "underlying_up" in n and "underlying_down" in n),
    ("an exit time", lambda n: isinstance(n, dict) and "time" in n and "sessions_later" not in n),
    ("an exit sessions later", lambda n: isinstance(n, dict) and "sessions_later" in n),
    ("an exit on the expiration day", lambda n: isinstance(n, dict) and n.get("on_expiration_day")),
    ("an exit after minutes", lambda n: isinstance(n, dict) and "after_minutes" in n),
    ("held to expiration", lambda n: isinstance(n, dict) and n.get("hold_to_expiration")),
    ("risk sizing", lambda n: isinstance(n, dict) and str(n.get("type")).startswith("risk_")),
    ("sizing by the loss at the stop", lambda n: isinstance(n, dict) and n.get("basis") == "stop_loss"),
    ("premium sizing", lambda n: isinstance(n, dict) and n.get("type") == "premium_dollars"),
    ("an account", lambda n: isinstance(n, dict) and "daily_loss_limit" in n and n.get("reinvest") is False),
    ("costs", lambda n: isinstance(n, dict) and "slippage_dollars" in n),
])
def test_the_backtest_examples_cover_what_people_ask(what, test):
    assert _has(G.BACKTEST_EXAMPLES, test), what


def test_the_backtest_examples_use_both_price_sources():
    from strata.plan.prices import price_mode
    modes = {price_mode(PLAN.validate_python(p))[0] for _, p in G.BACKTEST_EXAMPLES}
    assert modes == {"intraday", "end_of_day"}


def test_the_rules_that_prevent_the_commonest_wrong_plans_are_stated():
    study, backtest = (" ".join(t.split()) for t in (G.study_guide(), G.backtest_guide()))  # line breaks do not matter
    for words in ("AVERAGE", "`statistics`", "`frequency`", "COMPARISON", "`groups`", '"<=" -1', '"<" -1', "assumptions"):
        assert words in study, words
    for words in ("multiple 2", "percent 200", "America/Los_Angeles", "max_open"):
        assert words in backtest or words in study, words
    # found on V10's held-out questions: a zone question nobody needed ("6:40" can only be Pacific), and a "200% stop" read
    # one way without asking, where two question authors meant different things by it
    assert "in only one of the mainland United States zones, Pacific" in study and "two or three of them: ask which" in study
    assert 'A bare "200% stop" on a SOLD position' in backtest and "Ask which is meant" in backtest
    for declined in ("RSI", "MACD", "EMA", "premarket", "VIX during the day", "Fed", "another time zone", "live prices", "SPY when"):
        assert declined in study, declined
    for declined in ("the bid, the ask or the mid", "an instrument without that kind of price", "21 days are left", "another instrument"):
        assert declined in backtest, declined
    # which instruments have option prices is written by the toolkit from the store, never in fixed words: the guide once
    # said "SPY only ... QQQ or IWM options cannot be tested" on a store that held all three
    assert "SPY only" not in backtest and "QQQ" not in G.BACKTEST_GUIDE and G.STORED_MARK in G.BACKTEST_GUIDE and G.STORED_MARK not in backtest
    assert "STORED NOW: XYZ: intraday trades 2024-01-18 to 2024-02-01. Nothing else." in " ".join(G.backtest_guide("XYZ: intraday trades 2024-01-18 to 2024-02-01. Nothing else.").split())
