"""V14: the figures written in an answer are looked for in the results, with the sign and the unit the words give them.

The sentences and what is to be said of each are written by hand, from one made-up result: net -$7,747 over 99 trades, 44 of them winners
(44.4%), -$78.25 a trade, profit factor 0.82, worst day -12.4%, best day +3.2%, tested from 2 Jan to 30 May 2025."""
from __future__ import annotations

import json

import pytest

from strata.ai import figures as F
from strata.data.store import MarketStore
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests import v11_fixture
from tests.test_v11_backtest import CALL, store  # noqa: F401 - `store` is the fixture of the option store

RID = "a" * 12
LOSS = {"result_id": RID, "figures": {"net_pnl": -7747.0, "trades": 99, "winners": 44, "win_rate_percent": 44.444444, "average_trade": -78.2525, "profit_factor": 0.8213, "worst_day_percent": -12.4,
                                      "best_day_percent": 3.2, "commission": 138.6}, "period": {"start": "2025-01-02", "end": "2025-05-30"}, "headline": "Net -$7,747.00 over 99 trades, after $1,204.50 of costs."}
GAIN = {"result_id": RID, "figures": {"net_pnl": 7747.0, "trades": 99, "win_rate_percent": 44.444444}}


def pool(*answers: dict, rows: bool = False) -> dict:
    out = F.new_pool()
    for a in answers:
        F.numbers_in(a, out, rows=rows)
    return json.loads(json.dumps(F.compact_pool(out)))  # as it is stored with its turn


def verdict(text: str, numbers) -> str:
    fc = F.figures_check(text, numbers)
    return "wrong" if fc["not_found"] else "not decided" if fc.get("not_checked") else "holds" if fc["checked"] else "no figure"


HOLDS = [  # every one is true of the result; a flag here would be a false alarm
    "The net was $-7,747.", "The net was -$7,747.", "The net was −$7,747.", "The net was –$7,747.", "It lost $7,747.", "It lost 7747USD.", "It lost 7,747 dollars.", "A loss of $7,747.", "A $7,747 loss.", "Net loss: $7,747.",
    "The loss was $7,747.", "It ended $7,747 in the red.", "($7,747) after costs.", "It lost about $7,700.", "It lost nearly $8,000.", "It lost 7.7k.", "It lost $7.7 thousand.", "It is down $7,747.",
    "The one that sells early gives up $7,747 in all.", "It gave up about $7,750.", "It ate up $7,747 of the account.",
    "| Net | -$7,747 |", "| Net loss | $7,747 |", "| | Net | Trades |\n|---|---|---|\n| SPY | -$7,747 | 99 |",
    "The average trade was -$78.25.", "It lost $78 a trade.", "Each trade lost $78.25 on average.", "The average trade cost $78.25.",
    "It won 44.4% of the time.", "It won 44.4 percent of the time.", "It won 44 per cent of the time.", "It won 44% of its trades.", "It lost money, although 44% of the trades made some.", "About 45% of the trades won.", "The win rate fell to 44.4%.",
    "It won forty-four percent of the time.", "44 of 99 trades won.", "44 out of 99 trades were profitable.", "It won forty-four times in ninety-nine.", "It lost over 99 trades.",
    "The worst day was -12.4%.", "The worst day fell 12.4%.", "It fell 12.4% on its worst day.", "A drop of 12.4% was the worst day.", "The best day rose 3.2%.", "The best day was +3.2%.", "The best day was 3.2%.",
    "Profit factor 0.82.", "The profit factor of 0.82 is below one.", "It lost $1,204.50 to costs.", "Costs were $1,204.50.", "Commission took $138.60 of it.", "It paid $138.60 in commission.",
    "Tested from 2025-01-02 to 2025-05-30.", "Tested from January 2, 2025 to May 30, 2025.", "Tested from 2 January 2025 to 30 May 2025.", "Tested from 1/2/2025 to 5/30/2025.", "Tested from 02.01.2025.", "From 2 Jan to 30 May.",
]
WRONG = [  # each states a figure the result does not hold: another number, another sign, or another unit
    ("It ended with a $7,747 profit.", LOSS), ("A 7,747 profit.", LOSS), ("Net profit: $7,747.", LOSS), ("The result was $7,747 in the green.", LOSS), ("It returned $7,747.", LOSS), ("It made $7,747.", LOSS),
    ("The strategy gained about $7,750.", LOSS), ("The net was +$7,747.", LOSS), ("The net was $7,747.", LOSS), ("| Net | $7,747 |", LOSS), ("| | Net | Trades |\n|---|---|---|\n| SPY | $7,747 | 99 |", LOSS),
    ("A $7,747 loss.", GAIN), ("Net loss: $7,747.", GAIN), ("The loss was $7,747.", GAIN), ("It ended $7,747 in the red.", GAIN), ("(7,747) after costs.", GAIN), ("It lost a total of $7,747.", GAIN), ("It lost $7,747.", GAIN), ("The net was –$7,747.", GAIN),
    ("The best day fell 3.2%.", LOSS), ("The worst day rose 12.4%.", LOSS), ("The worst day was +12.4%.", LOSS), ("The average trade was $78.25.", LOSS), ("The average trade made $78.25.", LOSS),
    ("It won 99 percent of the time.", LOSS), ("It won 82.13 percent.", LOSS), ("The win rate was 78.25%.", LOSS), ("It won 7% of the time.", LOSS), ("The win rate was seventy percent.", LOSS), ("It won 44.5% of the time.", LOSS),
    ("The win rate is 44.4 percentage points above chance.", LOSS), ("That is 44.4 points better than a coin flip.", LOSS), ("The average trade lost 78.25%.", LOSS), ("Profit factor $0.82.", LOSS), ("Profit factor 0.83.", LOSS),
    ("It had 2,010 trades.", LOSS), ("It lost $7,447.", LOSS), ("It lost $78.35 a trade.", LOSS), ("It returned +2.5R.", LOSS), ("The drawdown was 340pts.", LOSS), ("Slippage was 15bps.", LOSS), ("It handled $1.2B.", LOSS),
    ("The best trade made $1.2 million.", {"result_id": RID, "x": 1.2}),
    ("Tested from 2021-01-04 to 2025-05-30.", LOSS), ("Tested from January 4, 2021 to May 30, 2025.", LOSS), ("Tested from 1/4/2021 to 5/30/2025.", LOSS), ("Tested from 04.01.2021.", LOSS),
]
NOT_DECIDED = [  # written like a figure, too small or too loose to say: listed, never silently passed
    ("It won 9 of 99 trades.", "9 of 99 trades"), ("It won 5 times in 8.", "5 times in 8"), ("It lost money in 3 of 4 years.", "3 of 4 years"), ("It won ninety times in ninety-nine.", "ninety times in ninety-nine"),
    ("It won two-thirds of the time.", "two-thirds"), ("It won three times out of four.", "three times out of four"), ("It doubled the money.", "doubled"), ("Tested over 2019 to 2025.", "2019"), ("It made 2010 trades.", "2010"),
    ("It counts days with a drop of 1% or more.", "1% or more"),
]
NO_FIGURE = ["It bought at 10:00 and sold at 15:30.", "The S&P 500 and the Nasdaq-100 were not tested.", f"See result {RID}.", "1. First\n2. Second", "See [the result](/r/123456789012).", "Buy a 0DTE call at 9:45 am.",
             "The 95% interval includes zero.", "It is not significant at the 5% level.", "In 2025 it lost money."]


@pytest.mark.parametrize("text", HOLDS)
def test_a_true_sentence_is_not_flagged(text):
    assert verdict(text, pool(LOSS)) == "holds", F.figures_check(text, pool(LOSS))


@pytest.mark.parametrize("text,result", WRONG)
def test_a_figure_with_another_number_sign_or_unit_is_flagged(text, result):
    assert verdict(text, pool(result)) == "wrong", F.figures_check(text, pool(result))


@pytest.mark.parametrize("text,said", NOT_DECIDED)
def test_what_cannot_be_decided_is_listed_as_it_is_written(text, said):
    assert F.figures_check(text, pool(LOSS)).get("not_checked") == [said]


def test_a_share_of_two_small_counts_is_not_taken_for_checked_because_a_result_holds_a_three_somewhere():
    many = pool({"result_id": RID, "figures": {"trades": 99, "legs": 3, "open": 4, "wins": 9}})
    assert F.figures_check("It lost in 3 of 4 months.", many).get("not_checked") == ["3 of 4 months"]
    assert "not_checked" not in F.figures_check("It won 9 of 99 trades with 3 legs.", many)


@pytest.mark.parametrize("text", NO_FIGURE)
def test_what_is_no_figure_is_left_alone(text):
    assert F.figures_check(text, pool(LOSS)) == {"checked": 0, "not_found": []}


def test_a_profit_stated_where_the_result_holds_a_loss_is_named_as_that():
    assert F.figures_check("It made $7,747.", pool(LOSS)) == {"checked": 1, "not_found": ["$7,747"], "sign": ["$7,747"]}
    assert "sign" not in F.figures_check("It made $7,748.", pool(LOSS))


def test_a_stop_of_200_dollars_is_no_loss_of_200_dollars():
    with_stop = {"result_id": RID, "reading": "Close it when it has lost $200 (a stop loss of $200) or made $400.", "plan": {"exits": {"stop_loss": {"dollars": 200.0}, "profit_target": {"dollars": 400.0}}}}
    for text in ("It has a stop loss of $200.", "The stop is $200.", "A stop at a loss of $200.", "The profit target was $400.", "It closes when it has lost $200."):
        assert verdict(text, pool(with_stop)) == "holds", text


# ----------------------------------------------------------------------------- in which result
ONE, TWO, THREE = "1" * 12, "2" * 12, "3" * 12


def test_each_figure_is_named_with_the_result_that_holds_it():
    batch = {"results": [{"result_id": ONE, "figures": {"net_pnl": -9835.44, "trades": 250}}, {"result_id": TWO, "figures": {"net_pnl": -3909.04, "trades": 250, "win_rate_percent": 29.2}}]}
    fc = F.figures_check("Closing at 11:00 lost $3,909 instead of $9,835, over the same 250 trades; 29.2% of them won.", pool(batch))
    # 250 trades stand in both: they are named with the result that explains the most of the answer
    assert fc == {"checked": 4, "not_found": [], "in": [{"id": ONE, "figures": ["$9,835"]}, {"id": TWO, "figures": ["$3,909", "250", "29.2%"]}]}


def test_the_figures_of_a_comparison_belong_to_the_result_in_the_same_place():
    comparison = {"results": [{"result_id": ONE, "label": "15:30"}, {"result_id": TWO, "label": "11:00"}], "figures": {"net_pnl": [-9835.44, -3909.04], "trades": [250, 250]}, "paired": {"difference": 5926.4}}
    fc = F.figures_check("It lost $9,835 or $3,909, a difference of $5,926.40.", pool(comparison))
    assert fc == {"checked": 3, "not_found": [], "in": [{"id": ONE, "figures": ["$9,835"]}, {"id": TWO, "figures": ["$3,909"]}]}, "the difference is the comparison's own"


def test_this_turns_result_is_named_before_an_earlier_one_that_holds_the_same_figure():
    now, before = pool({"result_id": TWO, "figures": {"trades": 250}}), pool({"result_id": ONE, "figures": {"trades": 250}})
    assert F.figures_check("There were 250 trades.", F.merge_pools(now, before))["in"] == [{"id": TWO, "figures": ["250"]}]


def test_a_count_that_stands_only_in_the_row_of_one_trade_is_not_found_but_an_amount_of_one_trade_is():
    trades = {"result_id": ONE, "total": 250, "rows": [{"date": "2025-03-04", "strike": 480.0, "entry_price": 5.2, "contracts": 1, "minutes": 186, "net_pnl": 1311.35}, {"date": "2025-04-09", "strike": 512.0, "net_pnl": -654.5}]}
    p = pool(trades, rows=True)
    assert F.figures_check("There were 186 trades.", p)["not_found"] == ["186"]
    assert F.figures_check("There were 480 trades.", p)["not_found"] == ["480"]
    assert F.figures_check("There were 250 trades.", p)["not_found"] == []
    assert F.figures_check("The best trade, on 4 March 2025, bought the 480 strike at $5.20 and made $1,311.35.", p) == {
        "checked": 4, "not_found": [], "in": [{"id": ONE, "figures": ["4 March 2025", "480", "$5.20", "$1,311.35"]}]}
    assert F.figures_check("In total it made $1,311.35.", p)["not_found"] == ["$1,311.35"], "one trade's profit is not the total"
    assert F.figures_check("The worst trade made $654.50.", p)["sign"] == ["$654.50"]
    # a table of single days says so in its first line; a table of results does not, and one trade's profit is none of its totals
    assert F.figures_check("| Day | Result |\n|---|---:|\n| 2025-03-04 | $1,311.35 |\n| 2025-04-09 | -$654.50 |", p)["not_found"] == []
    assert F.figures_check("| Exit | Net |\n|---|---:|\n| 11:00 | $1,311.35 |", p)["not_found"] == ["$1,311.35"]
    # one trade read by itself (get_trade) is a row like the others, although it stands under the key "trade"
    assert F.figures_check("That trade made $90.10.", pool({"result_id": ONE, "trade": {"net_pnl": 90.1}}, rows=True))["not_found"] == []


def test_a_withheld_results_values_are_no_answer():
    p = pool({"result_id": ONE, "status": "unconfirmed", "unconfirmed": {"net_pnl": 512.25}, "figures": None})
    assert F.figures_check("It made $512.25.", p) == {"checked": 1, "not_found": ["$512.25"], "withheld": ["$512.25"]}


# ----------------------------------------------------------------------------- charts
@pytest.mark.parametrize("text", ["The chart above shows a steady decline.", "As you can see in the equity curve, it never recovered.", "It fell all year. The graph makes this clear.", "Most of the loss is visible in the chart.",
                                  "Looking at the chart, the loss came late."])
def test_an_answer_that_speaks_of_a_chart_as_seen_is_noted(text):
    assert F.figures_check(text, pool(LOSS))["chart"] in text


@pytest.mark.parametrize("text", ["The result's page has its charts.", "It lost money in most months.", "Open the result to see the chart of the running loss.", "A chart was not looked at.", "I have not seen a chart."])
def test_a_mention_of_charts_is_no_claim(text):
    assert "chart" not in F.figures_check(text, pool(LOSS))


# ----------------------------------------------------------------------------- turns stored before
def test_turns_stored_by_an_earlier_version_can_still_be_checked():
    flat = [7747.0, 99.0, 0.444]                                                                     # V12: sizes without a kind
    kinds = {"pct": [44.444444], "frac": [], "stat": [], "num": [-7747.0], "bare": [99.0], "withheld": [], "any": []}  # V13: kinds, not by result
    for old in (flat, kinds):
        assert F.figures_check("It lost $7,747 over 99 trades and won 44.4% of the time.", old) == {"checked": 3, "not_found": []}
    assert F.figures_check("It made $7,747.", kinds)["sign"] == ["$7,747"]
    both = F.merge_pools(pool({"result_id": ONE, "figures": {"trades": 250}}), kinds, flat)
    assert F.pool_size(both) > 5 and F.figures_check("250 trades now, 99 before.", both)["not_found"] == []


def test_a_very_long_answer_is_cut_at_its_rows_and_never_at_its_figures():
    big = {"result_id": ONE, "figures": {"net_pnl": -9835.44}, "rows": [{"net_pnl": i + 0.25} for i in range(3000)]}
    p = F.compact_pool(F.numbers_in(big, F.new_pool(), rows=True), cap=500)
    assert F.pool_size(p) == 500 and p["by"][ONE]["num"] == [-9835.44]


# ----------------------------------------------------------------------------- Strata's own sentences
def test_nothing_strata_says_about_its_own_results_is_flagged(tmp_path, store):  # noqa: F811
    """The headline, the reading and every finding of a study and of a backtest are true of them: a flag would be a false alarm."""
    v11_fixture.build(tmp_path)
    days = T.Toolkit(store=MarketStore(tmp_path / "market"), results=tmp_path / "plan_results", runner=Inline(tmp_path / "market"))
    options = T.Toolkit(store=store, results=tmp_path / "option_results", runner=Inline(store.root))
    study = days.call("run_study", {"plan": v11_fixture.NOON, "question": "down at noon, green close?"})
    trade = options.call("run_backtest", {"plan": {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}}, "question": "10:00 to the close"})
    for r in (study, trade):
        assert r.get("result_id"), r
        said = " ".join([r["headline"], r["reading"], *(str(f.get("text") or "") for f in r.get("analysis") or [])])
        fc = F.figures_check(said, pool(r))
        assert fc["checked"] >= 5 and fc["not_found"] == [] and [x["id"] for x in fc["in"]] == [r["result_id"]], (said, fc)
