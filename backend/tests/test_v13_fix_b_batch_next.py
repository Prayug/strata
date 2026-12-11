"""run_backtests of more confirmed results than one comparison takes (13 to 24): its `next` says there is no comparison and
why, instead of pointing to one. The plans and runs are stubbed (synthetic records); only the batch's own wording is under test."""
from __future__ import annotations

from strata.plan import toolkit as T
from tests.test_v11_toolkit import tk  # noqa: F401  (fixture: a toolkit on the synthetic v11 store)
from tests.test_v12_compare import _record, _trade


def _batch(tk, n: int, monkeypatch) -> dict:  # noqa: F811
    from strata.plan import schema as S
    node = S.Backtest.model_validate({"kind": "backtest", "symbol": "SPY", "legs": [{"id": "c", "side": "buy", "right": "call", "quantity": 1,
                                       "strike": {"type": "atm"}, "expiration": {"days": 0}}],
                                      "entry": {"at": [{"clock": "09:35"}]}, "exits": {"time": {"clock": "15:30"}}})
    count = iter(range(1000))
    monkeypatch.setattr(tk, "parse", lambda plan: node)
    monkeypatch.setattr(T.RS, "plan_json", lambda nd: {"i": next(count)})  # every plan its own run
    recs = iter([_record(f"r{i:02d}", [_trade(1, "2024-01-19", float(i))]) for i in range(n)])
    monkeypatch.setattr(tk, "_run", lambda *a, **k: next(recs))
    out = tk.tool_run_backtests([{}] * n)
    return out


def test_thirteen_confirmed_results_get_no_comparison_and_the_next_step_says_so(tk, monkeypatch):  # noqa: F811
    out = _batch(tk, 13, monkeypatch)
    assert "note" in out["comparison"] and "scopes" not in out["comparison"]
    assert "sets the confirmed ones side by side" not in out["next"]
    assert "There is no comparison" in out["next"] and "at most 12" in out["next"]


def test_two_confirmed_results_keep_their_comparison(tk, monkeypatch):  # noqa: F811
    out = _batch(tk, 2, monkeypatch)
    assert "scopes" in out["comparison"] and "sets the confirmed ones side by side" in out["next"]
