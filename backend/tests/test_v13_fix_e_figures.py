"""V13 fixes (ai-bridge-1, ai-bridge-2): the figures check of a Claude Code turn (strata.ai.claude_code.figures_check).

The check says which figures of an answer occur in the conversation's calculated results. Before, its pool was every number of
every tool result, without sign or kind, so the unconfirmed values of a WITHHELD result, a profit stated as a loss, and most
invented whole percentages all counted as checked. The tool results here are hand-made (SYNTHETIC) except where the toolkit's
own `_withheld_brief` builds one."""
from __future__ import annotations

import json
import threading

from strata.ai import claude_code as CC
from strata.plan import toolkit as T

WITHHELD_REC = {"result_id": "aaaaaaaaaaaa", "kind": "backtest", "status": "withheld", "reading": "Buy one call at the open, close it at the close.",
                "figures": {}, "unconfirmed_figures": {"trades": 412, "net_pnl": 18734.55, "win_rate_percent": 63.4},
                "check": {"agree": False, "checks": [{"name": "profit and loss", "ok": False, "checked": 412, "failed": 37, "detail": "37 trades differ"}]}}
BACKTEST = {"result_id": "bbbbbbbbbbbb", "status": "confirmed", "headline": "SPY: 120 trades, net result $5,256.00.",
            "figures": {"trades": 120, "net_pnl": 5256.0, "win_rate_percent": 41.7, "max_drawdown_dollars": 1210.5, "average_pnl": 43.8}}


def _run_with_steps() -> tuple[dict, dict]:
    run = {"lock": threading.Lock(), "turn": {"steps": [], "results": []}, "events": [], "batches": {}, "seen": set(), "data_dir": "/nonexistent"}
    st = {"steps": {}, "numbers": CC.new_pool()}
    return run, st


def _feed(run: dict, st: dict, tool: str, out) -> None:
    sid = f"t{len(st['steps']) + 1}"
    step = {"id": sid, "tool": tool, "label": tool, "status": "running", "seconds": None, "result_id": None}
    st["steps"][sid] = (step, 0.0)
    run["turn"]["steps"].append(step)
    CC._tool_result(run, st, {"type": "tool_result", "tool_use_id": sid, "content": [{"type": "text", "text": out if isinstance(out, str) else json.dumps(out)}]})


def test_the_values_of_a_withheld_result_are_not_counted_as_found_and_are_named_as_withheld():
    run, st = _run_with_steps()
    _feed(run, st, "run_backtest", T._withheld_brief(WITHHELD_REC))
    fc = CC.figures_check("The strategy made $18,734.55 over 412 trades, winning 63.4% of them.", st["numbers"])
    assert fc["checked"] == 3
    assert fc["not_found"] == ["$18,734.55", "412", "63.4%"] and fc["withheld"] == ["$18,734.55", "412", "63.4%"]


def test_a_withheld_item_of_a_batch_does_not_lend_its_values_to_the_answer():
    run, st = _run_with_steps()
    batch = {"batch": "cccccccccccc", "results": [{"label": "a", **{k: v for k, v in BACKTEST.items()}},
                                                  {"label": "b", "result_id": "dddddddddddd", "status": "withheld",
                                                   "unconfirmed": {"figures": {"net_pnl": 9876.54}}}]}
    _feed(run, st, "run_backtests", batch)
    fc = CC.figures_check("Plan a made $5,256.00; plan b made $9,876.54.", st["numbers"])
    assert fc["not_found"] == ["$9,876.54"] and fc["withheld"] == ["$9,876.54"]


def test_a_profit_stated_as_a_loss_is_not_found():
    run, st = _run_with_steps()
    _feed(run, st, "run_backtest", BACKTEST)
    assert CC.figures_check("The backtest lost $5,256.00.", st["numbers"])["not_found"] == ["$5,256.00"]
    assert CC.figures_check("The backtest made $5,256.00.", st["numbers"])["not_found"] == []
    assert CC.figures_check("Its net result was $5,256.00.", st["numbers"])["not_found"] == [], "an unsigned figure matches by size"
    assert CC.figures_check("Its net result was -$5,256.00.", st["numbers"])["not_found"] == ["-$5,256.00"]


def test_a_loss_stated_as_a_loss_is_found():
    run, st = _run_with_steps()
    _feed(run, st, "run_backtest", {**BACKTEST, "figures": {**BACKTEST["figures"], "net_pnl": -2351.9}, "headline": "SPY: lost $2,351.90."})
    assert CC.figures_check("The backtest lost $2,351.90 after costs.", st["numbers"])["not_found"] == []
    assert CC.figures_check("The backtest made $2,351.90 after costs.", st["numbers"])["not_found"] == ["$2,351.90"]


def test_a_percentage_is_looked_for_among_percentages_only():
    run, st = _run_with_steps()
    _feed(run, st, "run_backtest", BACKTEST)  # 43.8 is a dollar average, 41.7 the win rate in percent
    assert CC.figures_check("It won 41.7% of its trades.", st["numbers"])["not_found"] == []
    assert CC.figures_check("It won 44% of its trades.", st["numbers"])["not_found"] == ["44%"], "44% is no percentage of the result"
    assert CC.figures_check("It won 42% of its trades.", st["numbers"])["not_found"] == [], "rounding of 41.7%"


def test_the_guide_and_ids_and_trade_numbers_are_not_figures():
    run, st = _run_with_steps()
    _feed(run, st, "plan_guide", "A delta of 0.30 is written 30. Use 45 days. For example 63% of sessions.")
    _feed(run, st, "get_trades", {"result_id": "eeeeeeeeeeee", "rows": [{"trade": 377, "pnl": 12.5}]})
    fc = CC.figures_check("63% of sessions; there were 377 trades, and one trade made $12.50.", st["numbers"])
    assert fc["not_found"] == ["63%", "377"]


def test_abbreviated_figures_are_read():
    run, st = _run_with_steps()
    _feed(run, st, "run_backtest", BACKTEST)
    assert CC.figures_check("It made about 5k.", st["numbers"]) == {"checked": 1, "not_found": [], "in": [{"id": "bbbbbbbbbbbb", "figures": ["5k"]}]}  # V14: and where
    assert CC.figures_check("It made about 15k.", st["numbers"]) == {"checked": 1, "not_found": ["15k"]}
    assert CC.figures_check("On 15m bars.", st["numbers"])["checked"] == 0, "15m is a bar size, not 15 million"


def test_turns_stored_before_kinds_were_kept_still_count_as_earlier_results():
    legacy = sorted(CC.numbers_in({"percent": 50.91911764705882, "net_pnl": -2351.900000006}))
    assert all(isinstance(x, float) and x >= 0 for x in legacy)
    pool = CC.merge_pools(legacy, CC.new_pool())
    assert CC.figures_check("50.9% of the time; it lost $2,351.90.", pool) == {"checked": 2, "not_found": []}
    assert CC.compact_pool(pool)["any"] == legacy


def test_a_percentage_stated_from_a_studys_statistics_is_found():
    run, st = _run_with_steps()
    study = {"result_id": "ffffffffffff", "status": "confirmed", "figures": {"measure": {"type": "statistics", "n": 250, "mean": 0.42,
             "median": 0.31, "percentiles": {"p90": 1.83}, "share_positive": 0.556}}}
    _feed(run, st, "run_study", study)
    fc = CC.figures_check("It averaged 0.42% (median 0.31%), the 90th percentile was 1.83%, and it rose on 55.6% of sessions.", st["numbers"])
    assert fc == {"checked": 4, "not_found": [], "in": [{"id": "ffffffffffff", "figures": ["0.42%", "0.31%", "1.83%", "55.6%"]}]}  # V14: and where
