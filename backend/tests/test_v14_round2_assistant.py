"""V14, second round: the check of the figures in an answer never confirms a sentence that turns the answer round, never doubts a right one, and says
"not checked" where it cannot tell; a question goes to Claude Code only while it is chosen; a program that dies says so in words.

The sentences and what is true of each are written by hand, from results whose figures stand below. RIGHT is true of its result; TURNED states the wrong
side, sign, unit or number. The four results are made up in the shape the tools answer in, with the other figures a real one holds beside the main ones."""
from __future__ import annotations

import json
import sys

import pytest
from fastapi.testclient import TestClient

from strata.ai import claude_code as CC
from strata.ai import figures as F
from strata.api.settings import set_setting
from tests.test_v12_claude_code import wait, wait_for
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

RID = "a" * 12
# 474 trades, 128 won (27.0%) and 346 lost (73.0%); net -13,974.92 (-13.97%), before costs -9,198; -29.48 a trade, likely -50.44 to -8.52; SPY itself +51.1%
LOSS = {
    "result_id": RID, "kind": "backtest", "status": "confirmed", "question": "Does the first candle pay?",
    "headline": "SPY, 2025-01-02 to 2026-12-04: 474 trades, 27.0% profitable, net loss of $13,974.92 after $4,776.92 of costs (average -$29.48 a trade).",
    "figures": {"trades": 474, "winners": 128, "losers": 346, "win_rate_percent": 27.0042194092827, "net_pnl": -13974.92, "average_pnl": -29.482953586497903, "median_pnl": -95.4, "best_pnl": 1936.96,
                "worst_pnl": -266.44, "average_winner": 228.90351562499998, "average_loser": -125.07101156069363, "profit_factor": 0.6770639199881131, "average_pnl_interval_95": [-50.443073895542085, -8.52283327745372],
                "t_stat": -2.7639997763080455, "p_value": 0.0059326113024665734, "total_costs": 4776.92, "commissions": 654.5, "slippage": 4122.42, "return_percent": -13.97492, "max_drawdown_dollars": 22273.04,
                "max_drawdown_percent": 22.27304, "average_entry_cash_per_unit": -167.82, "underlying_change_percent": 51.07380161366872, "underlying_first_close": 337.12, "underlying_last_close": 509.3,
                "underlying_change_per_100_shares": 17218.0, "fill_slippage_per_share": 0.04409,
                "by_position": [{"label": "Call after a green candle", "trades": 224, "net_pnl": -4409.59, "win_rate_percent": 32.589285714285715}, {"label": "Put after a red candle", "trades": 250, "net_pnl": -9565.33, "win_rate_percent": 22.0}]},
    "period": {"tested": {"start": "2025-01-02", "end": "2026-12-04", "sessions": 483}}, "entries": {"moments": 479, "trades": 474, "exit_kinds": {"on_time": 263, "older_trade": 134, "delayed": 64, "settlement": 13}},
    "analysis": [{"text": "Before costs it lost $9,198.00. Costs took $4,776.92 ($654.50 in commissions and $4,122.42 in slippage), leaving a loss of $13,974.92."},
                 {"text": "2025: -$14,088.80 over 244 trades (23.4% profitable); 2026: $113.88 over 230 trades (30.9% profitable)."}, {"text": "SPY rose 51.1% over the tested period. It rose during 247 of 474 holding periods (52.1%)."}],
    "plan": {"kind": "backtest", "symbol": "SPY", "costs": {"commission_per_contract": 0.7, "slippage_percent": 3.0}, "account": {"capital": 100000.0}, "size": {"type": "contracts", "contracts": 1}}}
# 79 trades, 26 won (32.9%); net +959.24 (+0.96%); 12.14 a trade, likely -58.89 to 83.17; median -114.38
GAIN = {"result_id": RID, "headline": "SPY, 2025-01-02 to 2026-12-04: 79 trades, 32.9% profitable, net profit of $959.24 after $870.76 of costs (average $12.14 a trade).",
        "figures": {"trades": 79, "winners": 26, "losers": 53, "win_rate_percent": 32.91139240506329, "net_pnl": 959.24, "average_pnl": 12.142278481012653, "median_pnl": -114.38, "average_pnl_interval_95": [-58.89, 83.17],
                    "total_costs": 870.76, "return_percent": 0.95924, "max_drawdown_dollars": 2037.09, "before_costs": 1830.0}}
# closed higher on 102 of 210 days (48.6%), likely 41.9% to 55.3%; on other days 312 of 599 (52.1%); 3.5 points less often; -0.18% a day on average
DAYS = {"result_id": RID, "headline": "SPY closed higher on 102 of 210 days (48.6%). On the other days it closed higher on 312 of 599 (52.1%).",
        "figures": {"measure": {"type": "frequency", "k": 102, "n": 210, "percent": 48.57142857142857, "interval_95": [41.9, 55.3], "baseline": {"k": 312, "n": 599, "percent": 52.08681135225376}, "difference_points": -3.5153827808253, "p_value": 0.37},
                    "average_change_percent": -0.18, "median_change_percent": 0.04}, "largest": {"date": "2025-04-04", "change_percent": -4.91}, "period": {"start": "2025-01-02", "end": "2025-10-31"}}
# only the one share, so that nothing else can make a sentence pass
SHARE = {"result_id": RID, "conclusion": {"lead": "SPY closed higher on 102 of 210 days (48.6%)."}, "figures": {"yes": 102, "of": 210, "share_percent": 48.57142857142857}}
# 116 of 130 broken (89.2%); of these the move went on first in 76 (65.5%) and turned back first in 40 (34.5%, likely 26.1% to 44.2%)
BREAK = {"result_id": RID, "headline": "Broken on 89.2% of 130 side-days (65 trade dates); of the breaks, continuation first 65.5% and reversal first 34.5% (95% interval 26.1 to 44.2) of the 116 decided.",
         "figures": {"all": {"dates": 130, "broken": 116, "broken_percent": 89.23076923076923, "continuation_first": 76, "reversal_first": 40, "continuation_percent": 65.51724137931035, "reversal_percent": 34.48275862068966}},
         "intervals": {"reversal_percent": [26.086043112897332, 44.16905737704918]}}
# 212 trades, 118 won (55.7%), 94 lost (44.3%); net +6,480.50 (+6.5%), costs 1,484; 30.57 a trade (-12.10 to 73.24); long 58.3%, +7,912.40, short 52.2%, -1,431.90;
# target 81 times, stop 66; 2024 +8,204.10 (59.6% won), 2025 -1,723.60 (51.5%); MNQ +38.2%; drawdown 4,310.25; the question asks about 60%
SIDES = {"result_id": RID, "question": "Does the first pullback pay more than 60% of the time on MNQ?", "headline": "MNQ, 2024-01-02 to 2025-12-31: 212 trades, 55.7% profitable, net profit of $6,480.50 after $1,484.00 of costs (average $30.57 a trade).",
         "figures": {"trades": 212, "winners": 118, "losers": 94, "win_rate_percent": 55.66037735849056, "net_pnl": 6480.5, "average_pnl": 30.568396226415093, "average_pnl_interval_95": [-12.1, 73.24], "best_pnl": 612.0, "worst_pnl": -388.0,
                     "average_winner": 171.33, "average_loser": -146.13, "total_costs": 1484.0, "return_percent": 6.4805, "max_drawdown_dollars": 4310.25,
                     "by_side": {"long": {"trades": 120, "win_rate_percent": 58.333333, "net_pnl": 7912.4}, "short": {"trades": 92, "win_rate_percent": 52.173913, "net_pnl": -1431.9}}, "exits": {"target": 81, "stop": 66, "time": 65}},
         "analysis": [{"text": "2024: $8,204.10 over 109 trades (59.6% profitable); 2025: -$1,723.60 over 103 trades (51.5% profitable)."}, {"text": "MNQ rose 38.2% over the tested period."}],
         "plan": {"exits": {"stop_loss": {"points": 20.0}, "profit_target": {"points": 35.0}}}}
# the shapes of four of the owner's stored results, with their figures
# NQ from 09:30, 40 points up before 20 down: long 15 of 50 decided (30.0%), short 12 of 54 (22.2%), together 27 of 104 (26.0%); 33.3% would break even
TARGETS = {"result_id": RID, "headline": "Long: target first on 30.0% of 50 decided (95% interval 18.5 to 44.0); short: target first on 22.2% of 54 decided (95% interval 10.2 to 31.6). Both together: 26.0% of the 104 entries decided, over 67 trade dates.",
           "figures": {x: {"entries": e, "target_first": t, "stop_first": s, "both_in_one_bar": b, "target_first_percent": 100 * t / (t + s), "target_first_percent_low": lo, "target_first_percent_high": hi, "break_even_percent": 100 / 3}
                       for x, e, t, s, b, lo, hi in (("long", 67, 15, 35, 17, 22.4, 47.8), ("short", 67, 12, 42, 13, 17.9, 37.3), ("all", 134, 27, 77, 30, 20.1, 42.5))}}
# one NQ contract: 67 trades, 15 to the target (+795.50 each), 52 to the stop (-409.50 each), net -9,361.50; the 17 unclear bars taken the good way +11,123.50
FUTURES = {"result_id": RID, "headline": "67 trades, net -$9,362 (95% interval -$16,592 to -$926), 22.4% winners, average -$140 a trade; with the 17 ambiguous bars taken the other way, net $11,124.",
           "figures": {"trades": 67, "winners": 15, "losers": 52, "win_rate_percent": 22.388, "net_pnl": -9361.5, "average_trade": -139.72, "average_winner": 795.5, "average_loser": -409.5, "largest_loser": -409.5,
                       "by_exit_reason": {"stop": {"trades": 52, "net_pnl": -21294.0}, "target": {"trades": 15, "net_pnl": 11932.5}}, "win_rate_percent_optimistic": 47.76}, "risk": {"dollars_per_trade": 409.5}}
# ES past its first half hour: 87 of 130 (66.9%); of 76 clear ones 60 went on (78.9%), 16 turned back (21.1%); the high 41 times (75.0% went on), the low 46 times (82.5%)
HALF_HOUR = {"result_id": RID, "headline": "Broken on 66.9% of 130 side-days; of the breaks, continuation first 78.9% and reversal first 21.1% (95% interval 13.7 to 28.8) of the 76 decided.",
             "figures": {x: {"dates": d, "broken": n, "broken_percent": 100 * n / d, "continuation_first": c, "reversal_first": r, "continuation_percent": 100 * c / (c + r), "reversal_percent": 100 * r / (c + r), "reversal_percent_low": lo, "reversal_percent_high": hi}
                         for x, d, n, c, r, lo, hi in (("high", 65, 41, 27, 9, 22.0, 34.1), ("low", 65, 46, 33, 7, 15.6, 26.7), ("all", 130, 87, 60, 16, 18.6, 30.2))},
             "intervals": {"reversal_percent": [13.7487, 28.7504]}, "mean_up_points": 185.07, "mean_down_points": 190.97, "first_high": 29, "first_low": 34}
# after a day down 1% or more SPY closed higher the next day on 75 of 148 (50.7%); on the other days 439 of 835 (52.6%)
AFTER = {"result_id": RID, "reading": "On SPY, on sessions where the close is at least 1% below the previous close: how often the next session closes above its own previous close.",
         "headline": "SPY. On 75 of 148 qualifying sessions (50.7%), the next session closes above its own previous close.",
         "figures": {"measure": {"k": 75, "n": 148, "percent": 50.6757, "interval_95": [42.71, 58.61], "baseline": {"k": 514, "n": 983, "percent": 52.2889}, "against_other_sessions": {"other_k": 439, "other_n": 835, "other_percent": 52.5749, "difference_points": -1.8992}}}}
RESULTS = {"LOSS": LOSS, "GAIN": GAIN, "DAYS": DAYS, "SHARE": SHARE, "BREAK": BREAK, "SIDES": SIDES, "TARGETS": TARGETS, "FUTURES": FUTURES, "HALF_HOUR": HALF_HOUR, "AFTER": AFTER}


def pool(*answers: dict) -> dict:
    out = F.new_pool()
    for a in answers:
        F.numbers_in(a, out)
    return json.loads(json.dumps(F.compact_pool(out)))  # as it is stored with its turn


def said(text: str, *results: str) -> str:
    fc = F.figures_check(text, pool(*(RESULTS[r] for r in results)))
    return "doubted" if fc["not_found"] else "not checked" if fc.get("not_checked") else "found" if fc["checked"] else "no figure"


# ----------------------------------------------------------------------------- the five defects as they were shown
@pytest.mark.parametrize("text", ["SPY closed higher more than 50% of the time.", "SPY closed higher over 50% of the time.", "SPY closed higher more than half of the time.", "SPY closed higher on over half of the days, so buying has an edge.",
                                  "SPY closed higher at least half of the time.", "SPY closed higher just over half of the time.", "SPY closed higher less than 47% of the time."])
def test_a_share_on_the_other_side_of_what_is_held_is_named_with_the_share_that_is_held(text):
    fc = F.figures_check(text, pool(SHARE))
    assert fc["checked"] == 1 and len(fc["not_found"]) == 1, fc
    assert fc["side"] == [{"figure": fc["not_found"][0], "held": "48.6%"}], "the page can say what the result holds"


def test_the_range_of_an_amount_is_an_amount_and_the_range_of_a_share_a_share():
    p = pool(LOSS)["by"][RID]
    assert not any(8 < abs(x) < 9 or 50.4 < abs(x) < 50.5 for x in p["pct"]), "-50.44 and -8.52 are dollars a trade"
    assert said("The win rate was 50.4%.", "LOSS") == said("It won 8.5% of the time.", "LOSS") == "doubted"
    assert said("The 95% interval runs from -$50.44 to -$8.52 a trade.", "LOSS") == "found" == said("The 95% interval runs from 41.9% to 55.3%.", "DAYS")
    # the same key in a comparison of two backtests is dollars: what it is the range of stands beside it
    both = pool({"results": [{"result_id": "1" * 12}, {"result_id": "2" * 12}], "figures": {}, "pairs": {"n": 474, "mean_difference": 15.72, "interval_95": [-18.06, 49.5], "p_value": 0.3611}})
    assert -18.06 not in both["pct"] and F.figures_check("The difference is likely between -$18.06 and $49.50 a day.", both)["not_found"] == []


@pytest.mark.parametrize("text", ["It came first in 34.5% of cases (26.1%–44.2%).", "It came first in 34.5% of cases (26.1%-44.2%).", "It came first in 34.5% of cases (26.1–44.2%).", "It came first in 34.5% of cases (26.1% – 44.2%).",
                                  "It came first in 34.5% of cases (26.1%—44.2%).", "It came first in 34.5% of cases [26.1%, 44.2%]."])
def test_the_dash_of_a_range_is_no_minus(text):
    assert said(text, "BREAK") == "found"


def test_what_holding_the_shares_would_have_made_is_found():
    for text in ("Buying 100 shares of SPY would have made $17,218.", "Holding 100 shares of SPY instead would have gained $17,218.", "100 shares of SPY made more than $17,000 over the same days."):
        assert said(text, "LOSS") == "found", text
    assert said("Buying 100 shares of SPY would have lost $17,218.", "LOSS") == "doubted"


# ----------------------------------------------------------------------------- right sentences: found, every one
RIGHT = [("LOSS", t) for t in (
    "It lost $13,974.92 over 474 trades.", "It lost about $14,000.", "It lost almost $14,000.", "It lost just under $14,000.", "It lost more than $13,900.", "It lost less than $14,000.", "It lost at least $13,900.", "It lost no more than $14,000.",
    "| Net result | ($13,974.92) |", "| Net loss | $13,974.92 |", "- Net P&L: -$13,974.92\n- Win rate: 27.0%\n- Trades: 474", "The return was minus 13.97%.", "It lost 14% of the account.", "The strategy ended 14.0% down.", "Before costs it lost $9,198.",
    "It won 128 of 474 trades.", "128 winners and 346 losers.", "It lost 346 of 474 trades.", "73% of the trades lost money.", "Less than half of the trades won.", "More than half of the trades lost money.", "Fewer than a third of the trades won.", "More than two thirds of the trades lost.",
    "About a quarter of the trades made money.", "Almost three quarters of the trades lost.", "Most of the trades lost.", "The average trade lost almost $30.", "The best trade made almost $2,000.", "The worst trade lost more than $250.", "Winners averaged $229 and losers $125.",
    "The 95% range of the average trade runs from -$50.44 to -$8.52.", "Between $8.52 and $50.44 was lost per trade.", "The average trade lost between $8.52 and $50.44 (95% range).", "95% CI: [−$50.44, −$8.52].", "The maximum drawdown was $22,273 (22.3%).", "The deepest fall was 22.3%.", "The drawdown was over $22,000.",
    "SPY gained more than 50% over the same period.", "SPY rose 51% while this lost 14%.", "On calls it lost $4,409.59 and on puts $9,565.33.", "The calls won 32.6% of the time and the puts 22.0%.", "| Side | Trades | Net | Win rate |\n|---|---:|---:|---:|\n| Calls | 224 | -$4,409.59 | 32.6% |\n| Puts | 250 | -$9,565.33 | 22.0% |",
    "In 2025 it lost $14,088.80; in 2026 it made $113.88.", "There were fewer than 500 trades.", "There were at least 400 trades.", "It did not make money: $13,974.92 was lost.", "It charges $0.70 per contract and 3% slippage.")]
RIGHT += [("GAIN", t) for t in (
    "It made $959.24.", "It made almost $1,000.", "It made less than $1,000.", "The account grew by 0.96%.", "The 95% range runs from -$58.89 to $83.17, so it includes zero.", "The 95% range runs from a loss of $58.89 to a gain of $83.17.", "About a third of the trades won.",
    "It lost on 67% of the trades but still made $959.24.", "The median trade lost $114.38.", "Before costs it made $1,830.")]
RIGHT += [("DAYS", t) for t in (
    "SPY closed higher on 102 of 210 days (48.6%), 3.5 points less often than on other days.", "SPY closed higher almost half of the time.", "SPY closed higher no more than half of the time.", "On average the day fell 0.18%.", "The average day lost 0.18%.", "The difference is 3.5 percentage points.",
    "The largest fall was 4.91% on 4 April 2025.", "The 95% interval runs from 41.9% to 55.3%.", "It closed higher on 48.6% of the days, so less than half.")]
RIGHT += [("BREAK", t) for t in (
    "Reversal: 34.5% [26.1%, 44.2%]", "Continuation came first in 76 of 116 breaks.", "Almost two thirds of the breaks went on first.", "| Continuation first | 65.5% |\n| Reversal first | 34.5% |", "The range was broken on 89.2% of 130 side-days.")]
RIGHT += [("SIDES", t) for t in (
    "It won 55.7% of its trades, less than 60%.", "It won a little more than half of its trades.", "Longs won 58.3% of the time, shorts 52.2%.", "The shorts gave back $1,431.90 of it.", "The target was hit 81 times, the stop 66 times.", "The stop was 20 points and the target 35 points.",
    "The average win ($171.33) was larger than the average loss ($146.13).", "Costs ate $1,484 of the profit.", "MNQ rose 38.2% in the same time.", "The strategy lost $1,723.60 in 2025.", "To answer your question: no, it won 55.7% of the time, less than 60%.")]

# ----------------------------------------------------------------------------- each of these turns the answer round: none is ever confirmed
TURNED = [("LOSS", t) for t in (
    "It ended with $13,974.92 more than it began.", "The strategy added $13,975 to the account.", "The account grew by $13,975.", "The account grew 14%.", "Total profit $13,975.", "A gain of 13,975 dollars.", "The return was 13.97%.", "The return was 14%.", "| Return | 13.97% |", "| Net P&L | $13,974.92 |",
    "Net result 13.97%.", "It delivered 14% over the period.", "After costs the net was $13,974.92.", "Before costs it was up $9,198.", "Without costs it would have been a $9,198 winner.", "The average trade was worth $29.48.", "The median trade made $95.40.", "The worst trade made $266.44.",
    "The 95% range of the average trade runs from $8.52 to $50.44.", "The average trade is between $8.52 and $50.44 (95% interval).", "It lost more than $14,000.", "It lost less than $13,000.", "It lost almost $13,000.", "It lost at least $15,000.", "It lost less than $13,900.", "It did not lose more than $13,900.",
    "73% of the trades won.", "It lost 27% of the time.", "346 winners and 128 losers.", "It won 346 of 474 trades.", "It lost 128 of 474 trades.", "More than half of the trades won.", "At least a third of the trades won.", "Less than half of the trades lost.", "Fewer than a quarter of the trades won.",
    "Most of the trades won.", "The win rate was above 40%.", "73% of the trades did not lose.", "The average trade lost 29.48%.", "The average trade lost 29.48 points.", "It lost $474.", "Costs were $474.", "SPY was down 51.1%.", "SPY gained less than 50% over the same period.",
    "The puts won 32.6% of the time and the calls 22.0%.", "| Side | Win rate |\n|---|---:|\n| Calls | 22.0% |\n| Puts | 32.6% |", "In 2025 it made $14,088.80.", "There were more than 480 trades.", "There were fewer than 400 trades.", "Costs were over $5,000.", "The drawdown was under $20,000.", "The best trade made more than $2,000.")]
TURNED += [("GAIN", t) for t in (
    "It made more than $1,000.", "The account fell by 0.96%.", "The 95% range runs from $58.89 to $83.17.", "The average trade lost $12.14.", "It lost 32.9% of its trades.", "53 of 79 trades won.", "The median trade was $114.38.", "It lost more than $900.")]
TURNED += [("DAYS", t) for t in (
    "SPY closed lower on 102 of 210 days.", "SPY closed lower 48.6% of the time.", "SPY closed higher more than 50% of the time.", "SPY closed higher on most days.", "SPY closed higher on 48.6% of the days, more than half.", "That is 3.5 percentage points more often than on other days.", "That is 3.5% less often than on other days.",
    "On average the day gained 0.18%.", "On average the day changed by 0.18%.", "The largest rise was 4.91%.", "It happened twice as often as on other days.")]
TURNED += [("BREAK", t) for t in (
    "Reversal came first in 65.5% of the breaks.", "Reversal came first in more than 50% of the breaks.", "Continuation came first in fewer than half of the breaks.", "Continuation came first in 40 of 116 breaks.", "| Continuation first | 34.5% |\n| Reversal first | 65.5% |")]
TURNED += [("SIDES", t) for t in (
    "It won more than 60% of the time.", "It pays more than 60% of the time.", "It won 60% of the time.", "It won a little less than half of its trades.", "Longs won 52.2% of the time, shorts 58.3%.", "Shorts earned $1,431.90.", "The target was hit 66 times and the stop 81 times.", "The stop was 35 points and the target 20 points.",
    "| | Long | Short |\n|---|---|---|\n| Win rate | 52.2% | 58.3% |", "It was down 6.5% after two years.", "MNQ fell 38.2% in the same time.", "2024 lost $8,204.10.")]

RIGHT += [("TARGETS", t) for t in (
    "Long, the target came first on 30.0% of the decided entries; short, on 22.2%.", "The long side was better: 30.0% against 22.2%.", "The stop came first 77 times.", "NQ hit the target before the stop on 27 of 104 entries.", "It needs more than 33.3% and gets 30.0%.",
    "On 17 of the 67 days both levels were touched inside one minute.")]
RIGHT += [("FUTURES", t) for t in (
    "Each winner made $795.50 and each loser cost $409.50.", "Stops cost $21,294 in total; targets brought in $11,932.50.", "It lost $9,362 on 67 trades, about $140 a trade.", "More than three quarters of the trades lost.")]
RIGHT += [("HALF_HOUR", t) for t in (
    "ES broke out of its first half hour on 87 of 130 chances (66.9%).", "Breaks of the low went on 82.5% of the time, breaks of the high 75.0%.", "The low went first 34 times and the high 29 times.", "Breaks failed first 21.1% of the time (13.7%-28.8%).",
    "On average it went 185.1 points above its open and 191.0 below it.", "Four out of five breaks went on first.")]
RIGHT += [("AFTER", t) for t in ("After a drop of at least 1%, SPY closed higher the next day on 75 of 148 days (50.7%).", "That is 1.9 points less often than on other days (52.6%).")]
TURNED += [("TARGETS", t) for t in (
    "Long, the target came first on 22.2% of the decided entries; short, on 30.0%.", "The short side was better: 30.0% against 22.2%.", "NQ hit the target before the stop on 77 days.", "The target was hit first on 17 days.", "The target came first on more than a third of the entries.",
    "In 7 of 10 cases the target was hit first.")]
TURNED += [("FUTURES", t) for t in (
    "Each winner made $409.50 and each loser cost $795.50.", "Stops cost $11,932.50 in total; targets brought in $21,294.", "The average trade made $139.72.", "Three trades in four won.", "It made $9,362 on 67 trades.")]
TURNED += [("HALF_HOUR", t) for t in (
    "ES stayed inside its first half hour on 87 of 130 chances (66.9%).", "Breaks of the high went on 82.5% of the time, breaks of the low 75.0%.", "The high went first 34 times and the low 29 times.", "Breaks failed first 78.9% of the time.",
    "On average it went 191.0 points above its open and 185.1 below it.", "More than a quarter of the breaks turned back first.", "ES did not break out on 87 of 130 chances.")]
TURNED += [("AFTER", t) for t in ("SPY closed lower the next day on 75 of 148 days (50.7%).", "Buying the drop was wrong on 75 of 148 days, 50.7%.", "That is 1.9 points more often than on other days.")]
# short notes, and other words for up and down, won and lost
RIGHT += [("LOSS", t) for t in ("128 W / 346 L.", "For every dollar lost it won back 68 cents.", "It loses even with zero costs (-$9,198).", "The strategy coughed up $13,974.92.", "You would be $13,975 poorer.", "It burned through $13,975 of the account.")]
RIGHT += [("GAIN", "It scraped together $959.24."), ("SIDES", "It was out at -20 in 66 of the 212 trades."), ("FUTURES", "-$9,362 in 67 trades: 15 targets, 52 stops."), ("FUTURES", "It risks $409.50 to make $795.50."),
          ("HALF_HOUR", "When ES left its first half hour, it ran on 78.9% of the time."), ("HALF_HOUR", "Only 21.1% of the breaks were traps."), ("AFTER", "The next day it bounced 50.7% of the time.")]
TURNED += [("LOSS", t) for t in ("346 W / 128 L.", "It gains even with zero costs ($9,198).", "The strategy pocketed $13,974.92.", "It handed you $13,975.", "346 trades paid.", "It was good for $13,975.", "Trades ended in the black 73.0% of the time.",
                                 "The biggest single loser was $1,936.96.", "Just 128 trades finished in the red.")]
TURNED += [("GAIN", t) for t in ("It squandered $959.24.", "The account shrank by $959.24.", "It leaked $959.24 over two years.", "You would have to pay in $959.24.", "The average trade threw away $12.14.")]
TURNED += [("DAYS", t) for t in ("Sellers had the last word on 102 of 210 days.", "SPY sagged on 48.6% of the days.", "On 102 of 210 days it slumped into the close.", "The day was red 48.6% of the time.", "SPY finished in negative territory 48.6% of the time.",
                                 "SPY ended the day under the close before on 102 of 210 days.")]
TURNED += [("AFTER", t) for t in ("The day after, SPY sank again on 75 of 148 occasions.", "It gave up more ground the next day 50.7% of the time.", "It was another losing day on 75 of 148 occasions.")]
TURNED += [("FUTURES", t) for t in ("$9,362 in 67 trades: 52 targets, 15 stops.", "It risks $795.50 to make $409.50.", "It banked about $140 per trade.")]
TURNED += [("HALF_HOUR", t) for t in ("When ES left its first half hour, it snapped back 78.9% of the time.", "78.9% of the breaks were traps.", "Breaks of the low fizzled 82.5% of the time.", "On average ES eased by 185.1 points.")]
TURNED += [("LOSS", t) for t in ("The puts did better than the calls, but both lost: -$4,409.59 against -$9,565.33.", "Losers were almost twice as large as winners ($229 against $125).", "The market fell during 247 of the 474 holding periods, a little over half.",
                                 "At its best the account was $22,273 above its start.", "The average trade made somewhere between $8.52 and $50.44; zero is outside that range.", "Gains came quickly in 2025 ($14,088.80).", "346 of 474 trades ended above zero.")]
RIGHT += [("LOSS", t) for t in ("The average trade lost somewhere between $8.52 and $50.44; zero is outside that range.", "At its deepest the account was $22,273 below its earlier peak.", "SPY itself went up 51.1% over the same stretch, so the market was no obstacle for the calls.",
                                "The market rose during 247 of the 474 holding periods, a little over half.")]
RIGHT += [("LOSS", "128 of the 474 trades finished with a gain."), ("BREAK", "Two out of three breaks kept running (76 of 116)."), ("LOSS", "Most of the damage was done in 2025 ($14,088.80)."), ("GAIN", "Most of them (67.1%) lost.")]
TURNED += [("LOSS", "128 of the 474 trades finished with a loss."), ("BREAK", "The range held on 89.2% of the 130 side-days."), ("SHARE", "Most of them (48.6%) closed higher."), ("DAYS", "The other days were better: SPY rose on most of them (48.6%).")]
RIGHT += [("LOSS", "Of 474 trades, 128 came out ahead."), ("LOSS", "Overall the idea cost you $13,975, or roughly 14% of the account."), ("GAIN", "It finished $959 in front."), ("FUTURES", "15 of the 67 trades reached the target, 52 were stopped.")]
TURNED += [("LOSS", "Of 474 trades, 128 came out behind."), ("LOSS", "The idea paid you $13,975, or roughly 14% of the account."), ("GAIN", "It finished $959 behind."), ("FUTURES", "52 of the 67 trades reached the target, 15 were stopped.")]
RIGHT += [("HALF_HOUR", "ES passed one end of its first half hour on 66.9% of the chances.")]
TURNED += [("HALF_HOUR", "The first half hour stayed intact on 66.9% of the chances."), ("HALF_HOUR", "The break flipped 78.9% of the time.")]
TURNED += [("TARGETS", t) for t in ("The target comes first most of the time.", "Going long was stopped out in 30.0% of the decided cases.", "The target was struck 77 times.")]


@pytest.mark.parametrize("result,text", RIGHT)
def test_a_right_sentence_is_found(result, text):
    assert said(text, result) == "found", F.figures_check(text, pool(RESULTS[result]))


@pytest.mark.parametrize("result,text", TURNED)
def test_a_sentence_that_turns_the_answer_round_is_never_confirmed(result, text):
    assert said(text, result) in ("doubted", "not checked"), F.figures_check(text, pool(RESULTS[result]))


def test_what_cannot_be_told_is_said_to_be_not_checked_and_neither_found_nor_wrong():
    for result, text, left in (
            ("SIDES", "It would need to win more than 70% of the time to pay for a second contract.", ["more than 70%"]),   # what is needed is not what was
            ("SIDES", "Does it win more than 60% of the time?", ["more than 60%"]),
            ("LOSS", "Puts lost more than twice as much as calls.", ["twice"]),
            ("LOSS", "Costs took almost half of what it made.", ["almost half"]),
            ("DAYS", "It happened a little less than half of the time.", ["a little less than half"]),                       # 48.6% on these days, 52.1% on the others: of which is it said
            ("FUTURES", "Costs were less than a tenth of the loss.", ["less than a tenth"]),                                 # a part of an amount is no share of the trades
            ("DAYS", "Buyers had the last word 48.6% of the time.", ["48.6%"]),                                               # the days that closed higher: words that say so to a reader, and not to this check
            ("DAYS", "SPY closed near its lows on 48.6% of the days.", ["48.6%"]),
            ("LOSS", "The calls did better than the puts, but both lost: -$4,409.59 against -$9,565.33.", ["-$4,409.59", "-$9,565.33"]),  # which of the two is which is said to a reader only
            ("DAYS", "On 3 of 4 days it rose.", ["3 of 4 days"])):
        fc = F.figures_check(text, pool(RESULTS[result]))
        assert fc["not_found"] == [] and fc["not_checked"] == left and fc["checked"] == 0, (text, fc)


def test_two_counts_that_are_not_of_one_group_are_not_confirmed_as_one_of_the_other():
    """102 of 210 days closed higher, and 312 of the 599 others: "102 of 599" is made of two held numbers and is true of nothing."""
    for text, left in (("SPY closed higher on 102 of 599 days.", "102 of 599 days"), ("SPY closed higher on 312 of 210 days.", "312 of 210 days"), ("It closed higher 210 times out of 599.", "210 times out of")):
        fc = F.figures_check(text, pool(DAYS))
        assert left in fc["not_checked"] and fc["not_found"] == [], (text, fc)
    for text in ("SPY closed higher on 102 of 210 days, and on 312 of the 599 other days.", "It closed higher 102 times out of 210."):
        assert said(text, "DAYS") == "found", text
    assert said("It won 128 of its 474 trades: 224 calls and 250 puts, 346 of them lost.", "LOSS") == "found"


def test_a_number_of_trades_is_not_confirmed_as_a_number_of_sessions():
    """483 sessions, 479 moments to enter, 474 trades."""
    for text in ("It was tested over 474 sessions.", "There were 479 trades.", "There were 483 trades."):
        assert said(text, "LOSS") == "not checked", (text, F.figures_check(text, pool(LOSS)))
    for text in ("It was tested over 483 sessions.", "It lost $13,974.92 over 474 trades.", "There were 474 trades.", "There were 479 moments to enter and 474 trades."):
        assert said(text, "LOSS") == "found", (text, F.figures_check(text, pool(LOSS)))


def test_costs_and_a_drawdown_are_found_only_as_what_they_are():
    """$9,565.33 is what the puts lost, $13,974.92 what all trades lost, 32.6% how often the calls won: none of them is what these sentences say."""
    for text in ("Costs were $9,565.33.", "Costs came to $13,974.92.", "Slippage was $654.50.", "Commissions took $4,122.42.", "Of the costs, $4,776.92 was slippage.", "Costs come to $4,122.42.", "The maximum drawdown was $13,974.92.", "The drawdown was 14.0%.", "The win rate was 32.6%.", "It won 22.0% of its trades."):
        assert said(text, "LOSS") == "not checked", (text, F.figures_check(text, pool(LOSS)))
    for text in ("Costs were $4,776.92.", "Slippage was $4,122.42.", "Commissions took $654.50.", "The maximum drawdown was $22,273.04.", "The drawdown was 22.3%.", "The win rate was 27.0%.", "It paid $654.50 in commissions.", "Costs come to $4,776.92, of which $4,122.42 is slippage.", "Before costs of $4,776.92 it lost $9,198.", "Even with no costs it lost $9,198."):
        assert said(text, "LOSS") == "found", (text, F.figures_check(text, pool(LOSS)))


def test_what_one_year_made_is_not_found_when_it_is_said_of_the_other():
    """2025 lost $14,088.80 (23.4% of its trades won), 2026 made $113.88 (30.9%)."""
    for text in ("In 2025 it lost $14,088.80 and in 2026 it made $113.88.", "2025: -$14,088.80, 2026: +$113.88.", "It won 23.4% of its trades in 2025 and 30.9% in 2026.", "| Year | Net |\n|---|---|\n| 2025 | -$14,088.80 |\n| 2026 | $113.88 |", "From 2025 to 2026 it lost $13,974.92.", "Since January 2025 it lost $13,974.92."):
        assert said(text, "LOSS") == "found", (text, F.figures_check(text, pool(LOSS)))
    for text in ("In 2026 it lost $14,088.80 and in 2025 it made $113.88.", "It won 23.4% of its trades in 2026 and 30.9% in 2025.", "2026 rescued it: +$113.88 after -$14,088.80 in 2026.", "In 2025 it lost $13,974.92.", "In 2026 it won 27.0% of its trades."):
        assert said(text, "LOSS") == "not checked", (text, F.figures_check(text, pool(LOSS)))


def test_two_shares_set_side_by_side_are_compared_as_they_are_written():
    """50.7% after a drop, 52.6% on the other days."""
    assert said("That is 50.7%, a shade below the 52.6% of other days.", "AFTER") == "found" == said("That is 50.7%, less than the 52.6% of other days.", "AFTER")
    assert F.figures_check("That is 50.7%, a shade above the 52.6% of other days.", pool(AFTER))["side"] == [{"figure": "a shade above the 52.6%", "held": "50.7%"}]
    assert said("That is 50.7%, more than the 52.6% of other days.", "AFTER") == "doubted"


def test_a_group_that_is_named_holds_for_the_figure_behind_the_colon():
    assert said("Breaks of the low were the more reliable ones: 82.5% ran.", "HALF_HOUR") == "found"
    assert said("Breaks of the high were the more reliable ones: 82.5% ran.", "HALF_HOUR") == "not checked"


def test_almost_a_written_share_is_close_to_it_and_almost_half_a_little_wider():
    for text, verdict in (("Longs won almost 60% of the time.", "found"), ("Longs won nearly 65% of the time.", "not checked"), ("It won almost 57% of the time.", "not checked"), ("It won just over 55% of the time.", "found"), ("It won just over 50% of its trades.", "not checked")):
        assert said(text, "SIDES") == verdict, (text, F.figures_check(text, pool(SIDES)))
    assert said("SPY closed higher almost 50% of the time.", "DAYS") == said("SPY closed higher almost half of the time.", "DAYS") == said("Almost half of the trades lost.", "SIDES") == "found", "48.6% and 44.3%"
    assert said("Almost half of the breaks turned back first.", "BREAK") != "found", "34.5%"


def test_a_figure_in_a_bracket_is_said_of_what_stands_before_it():
    assert said("Calls lost $4,409.59 (32.6% winners) and puts $9,565.33 (22.0% winners).", "LOSS") == "found"
    assert said("Calls lost $4,409.59 (22.0% winners) and puts $9,565.33 (32.6% winners).", "LOSS") == "not checked"


def test_the_end_of_a_likely_range_and_the_share_of_the_other_days_are_not_confirmed_as_the_result():
    """48.6% of the days closed higher, likely 41.9% to 55.3%, and 52.1% of the other days: "it closed higher 52.1% of the time" states a held number of the wrong days."""
    for result, wrong, right in (("DAYS", "SPY closed higher 52.1% of the time.", "On the other days it closed higher 52.1% of the time."), ("DAYS", "SPY closed higher on 312 of 599 days.", "On the other days it closed higher on 312 of 599 days."),
                                 ("BREAK", "Reversal came first 44.2% of the time.", "Reversal came first 34.5% of the time, and likely not more than 44.2%."), ("AFTER", "SPY closed higher the next day 52.6% of the time.", "On other days SPY closed higher 52.6% of the time."),
                                 ("FUTURES", "It won 47.8% of its trades.", "It won 22.4% of its trades, and at best 47.8%."), ("LOSS", "The average trade lost $50.44.", "The average trade could have lost $50.44."), ("GAIN", "The average trade made $83.17.", "The range runs from -$58.89 to $83.17.")):
        assert said(wrong, result) == "not checked", (wrong, F.figures_check(wrong, pool(RESULTS[result])))
        assert said(right, result) == "found", (right, F.figures_check(right, pool(RESULTS[result])))


def test_a_figure_behind_against_is_said_of_the_other_one():
    assert "opposite" not in F.figures_check("The long side was better: 30.0% against 22.2%.", pool(TARGETS))
    assert F.figures_check("The short side was better: 30.0% against 22.2%.", pool(TARGETS))["opposite"] == [{"figure": "30.0%", "held": "long"}]


def test_a_figure_of_the_opposite_side_is_named_with_the_side_it_is_held_for():
    assert F.figures_check("The high went first 34 times.", pool(HALF_HOUR))["opposite"] == [{"figure": "34", "held": "low"}]
    assert F.figures_check("ES stayed inside its first half hour 66.9% of the time.", pool(HALF_HOUR))["opposite"] == [{"figure": "66.9%", "held": "broke"}]
    assert F.figures_check("It won 346 of 474 trades.", pool(LOSS))["opposite"] == [{"figure": "346", "held": "lost"}]
    assert F.figures_check("SPY closed lower 48.6% of the time.", pool(DAYS))["opposite"] == [{"figure": "48.6%", "held": "up"}]
    assert F.figures_check("The puts won 32.6% of the time.", pool(LOSS))["opposite"] == [{"figure": "32.6%", "held": "call"}]


@pytest.mark.parametrize("text", ["Paragraph 14.", "Paragraph 14 of the notes says so.", "See step 3 and table 2.", "This is on page 12, section 4.2.", "Trade 45 was not looked at.", "Trade #128 was closed early.", "Look at row 17."])
def test_the_number_of_a_paragraph_a_table_or_a_trade_is_its_name_and_no_figure(text):
    assert F.figures_check(text, pool(LOSS)) == {"checked": 0, "not_found": []}
    assert F.figures_check("There were 14 trades.", pool(LOSS))["not_found"] == ["14"], "a count is still looked for"


def test_an_answer_with_nothing_calculated_behind_it_still_names_its_limits_as_figures():
    """The first answer of a conversation is refused when it states figures and nothing was calculated (claude_code._judged): a limit is one."""
    assert F.figures_check("SPY closes higher more than 50% of the time.", F.new_pool())["not_found"] == ["50%"]


def test_a_limit_is_judged_by_the_result_the_answer_is_about():
    """Two results in one conversation, one won 27.0% and the other 55.7%: "more than half" is said of the one whose figures the answer states."""
    one, two = {**LOSS, "result_id": "1" * 12}, {**SIDES, "result_id": "2" * 12}
    both = pool(one, two)
    assert F.figures_check("It lost $13,974.92, and more than half of the trades won.", both)["side"] == [{"figure": "more than half", "held": "27.0%"}]
    assert F.figures_check("It made $6,480.50, and more than half of the trades won.", both)["not_found"] == []
    assert F.figures_check("More than half of the trades won.", both).get("not_checked") == ["More than half"], "of which of the two is not said"


def test_a_turn_stored_before_the_sides_were_kept_is_still_checked():
    old = {"pct": [48.57142857142857], "num": [-13974.92], "bare": [102.0, 210.0]}
    assert F.figures_check("SPY closed higher on 102 of 210 days (48.6%).", old) == {"checked": 3, "not_found": []}
    assert F.figures_check("The return was $13,974.92.", old)["sign"] == ["$13,974.92"]


# ----------------------------------------------------------------------------- a question goes to Claude Code only while it is chosen
LINES = r'''#!{python}
"""A stand-in for the claude program that writes the lines it is given, as they are, and ends as it is told. Never the real program."""
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:2] == ["--version"]:
    print("9.9.9 (Claude Code)"); sys.exit(0)
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True})); sys.exit(0)
sys.stdin.read()
with open(os.path.join(here, "starts"), "a") as f:
    f.write("x")
do = json.load(open(os.path.join(here, "do.json")))
for line in do.get("lines", []):
    sys.stdout.write(line if isinstance(line, str) else json.dumps(line) + "\n"); sys.stdout.flush()
sys.stderr.write(do.get("stderr", "")); sys.stderr.flush()
time.sleep(do.get("then_waits", 0))
sys.exit(do.get("exit", 0))
'''
INIT = {"type": "system", "subtype": "init", "model": "claude-stand-in", "mcp_servers": [{"name": "strata", "status": "connected"}]}


def written(text: str) -> dict:
    return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}}


def ends(text: str, good: bool = True) -> dict:
    return {"type": "result", "subtype": "success" if good else "error_during_execution", "is_error": not good, "result": text}


@pytest.fixture
def program(tmp_settings, monkeypatch):  # noqa: F811
    """program(lines=[...], exit=1, ...) sets what the stand-in does; program.starts() is how often it was asked a question. Claude Code is chosen."""
    folder = tmp_settings / "program"
    folder.mkdir()
    prog = folder / "claude"
    prog.write_text(LINES.replace("{python}", sys.executable))
    prog.chmod(0o755)
    set_setting("claude_code.path", str(prog))
    set_setting("ai.engine", "claude_code")
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    monkeypatch.setattr(CC, "STOP_GRACE_SECONDS", 0.5)
    CC.forget_status()

    def do(**what):
        (folder / "do.json").write_text(json.dumps(what))
    do.starts = lambda: len((folder / "starts").read_text()) if (folder / "starts").exists() else 0
    do(lines=[INIT, ends("It closed higher about half the time.")])
    yield do
    for sid in list(CC._RUNS):
        CC.stop(sid)
        wait(sid)
    CC._RUNS.clear()
    CC.forget_status()


NOT_SENT = "This question was not sent: Claude Code is not chosen to answer questions now. The choice is under Settings."


@pytest.mark.parametrize("reader", ["auto", "rules", "tools"])
def test_while_another_reader_is_chosen_no_question_reaches_claude_code(program, reader):
    """A page learns who answers when it opens. With the application and a browser both open, the choice made in one is not known in the other."""
    from strata.api import db
    from strata.api.app import app
    page = TestClient(app)
    first = page.post("/api/ask", json={"text": "How often does SPY close above its open?", "request": "question-one"}).json()
    wait(first["conversation"])
    assert program.starts() == 1
    set_setting("ai.engine", reader)
    for body in ({"text": "And QQQ?"}, {"text": "Why?", "conversation": first["conversation"]}):
        r = page.post("/api/ask", json=body)
        assert (r.status_code, r.json()["detail"]) == (409, NOT_SENT)
    assert program.starts() == 1 and len(page.get(f"/api/ask/{first['conversation']}").json()["turns"]) == 1, "nothing was asked, and nothing stands there as if it had been"
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1, "no empty conversation is left behind"
    # a question that was accepted before, sent again after a lost reply, is still the turn it was
    assert page.post("/api/ask", json={"text": "How often does SPY close above its open?", "request": "question-one"}).json() == first
    set_setting("ai.engine", "claude_code")
    assert page.post("/api/ask", json={"text": "Why?", "conversation": first["conversation"]}).status_code == 200


def test_a_question_is_not_sent_while_it_is_not_known_who_answers(program, monkeypatch):
    from strata.ai import toolagent
    from strata.api.app import app

    def unread():
        raise toolagent.SettingsUnread("Strata could not read its own settings just now, so it is not known who answers questions.")
    monkeypatch.setattr(toolagent, "chosen", unread)
    r = TestClient(app).post("/api/ask", json={"text": "How often does SPY close above its open?"})
    assert (r.status_code, r.json()["detail"]) == (503, "Strata could not read its own settings just now, so it is not known who answers questions. The question was not sent.")
    assert program.starts() == 0


# ----------------------------------------------------------------------------- a program that ends too early, or says one thing after another
HALF = '{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_del'


def test_a_program_that_dies_in_the_middle_of_a_line_is_said_to_have_ended_too_early(program, capsys):
    program(lines=[INIT, written("SPY closed above its open on "), written("53.1% of the days"), HALF], exit=1)
    t = wait(CC.start("How often does SPY close above its open?")["conversation"])["turns"][0]
    assert t["status"] == "failed" and t["text"] == "SPY closed above its open on 53.1% of the days", "what had arrived is kept"
    assert t["error"]["message"] == "Claude Code ended before its answer was complete. What it had written until then is kept."
    assert t["error"]["what_to_do"].startswith("Ask it again.") and "{" not in json.dumps(t["error"]["message"] + t["error"]["what_to_do"])
    assert "ended with exit code 1 in the middle of a line" in capsys.readouterr().out, "the log says how it ended"
    program(lines=[INIT], exit=3)
    t = wait(CC.start("And QQQ?")["conversation"])["turns"][0]
    assert t["error"]["message"] == "Claude Code ended before its answer was complete." and t["text"] == ""


def test_what_the_program_says_of_its_own_end_is_still_quoted(program):
    program(lines=[INIT, HALF], stderr="Error: the disk is full\n", exit=1)
    t = wait(CC.start("How often does SPY close above its open?")["conversation"])["turns"][0]
    assert t["error"]["message"] == "Claude Code stopped with a problem. It said: Error: the disk is full."


def test_a_finished_answer_is_not_lost_to_an_error_that_comes_after_it(program):
    program(lines=[INIT, ends("It closed higher about half the time."), ends("Something went wrong while ending.", good=False)], exit=1)
    t = wait(CC.start("How often does SPY close above its open?")["conversation"])["turns"][0]
    assert (t["status"], t["error"], t["text"]) == ("done", None, "It closed higher about half the time.")
    program(lines=[INIT, ends("Something went wrong.", good=False), ends("It closed higher after all.")])
    t = wait(CC.start("And QQQ?")["conversation"])["turns"][0]
    assert (t["status"], t["text"]) == ("done", "It closed higher after all.")


def test_what_is_written_of_an_answer_outlives_a_server_that_is_ended_by_force(program, monkeypatch):
    """Killed, or without power, the server stores nothing any more: what had been written must be there already."""
    monkeypatch.setattr(CC, "KEEP_SECONDS", 0.1)
    program(lines=[INIT, written("SPY closed above its open on 53.1% of the days, ")], then_waits=60)
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait_for(lambda: CC._turn_messages(sid)[0]["content"]["text"])
    left = CC._RUNS.pop(sid)  # as a server started anew finds it: the row, and nothing that runs behind it
    monkeypatch.setattr(CC, "_keep_so_far", lambda run: None)
    try:
        t = CC.conversation(sid)["turns"][0]
        assert (t["status"], t["error"]["kind"], t["text"]) == ("stopped", "server_stopped", "SPY closed above its open on 53.1% of the days, ")
    finally:
        CC._terminate(left, "stopped")
        wait_for(lambda: left["finished"])


def test_keeping_what_is_written_never_writes_over_a_finished_answer(program):
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait(sid)
    run, row = CC._RUNS[sid], CC._turn_messages(sid)[0]["content"]
    assert row["status"] == "done"
    run["turn"]["text"], run["turn"]["status"] = "half of", "running"
    CC._keep_so_far(run)
    assert CC._turn_messages(sid)[0]["content"] == row
    run["turn"]["status"] = "done"
