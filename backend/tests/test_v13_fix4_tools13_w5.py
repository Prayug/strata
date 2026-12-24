"""V13 fix round 5 (users r1, second pass), the futures, account and lab tools: the account tools give the address that reopens
the Account page on the same question; the pass-rate answer leads with the rate over every start (less the named still-running
ones), and the rate over the starts both readings agree on is labelled as a subset and never offered as the pass rate; a futures
backtest's brief counts how its trades were closed and names a trade cut off by the end of the data; a lab finding's title is cut
at a word. All trades and bars here are SYNTHETIC."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from strata.account import tools as AT
from strata.futures import tools as FT
from tests.test_v13_account_tools import RULES, FakeToolkit, stored_trade

INTRADAY = {"starting_balance": 25000, "profit_target": 600, "drawdown": {"kind": "trailing_intraday", "amount": 500}}


def _store(tmp_path, trades) -> FakeToolkit:
    (tmp_path / "plan_results").mkdir(exist_ok=True)
    (tmp_path / "plan_results" / "aaaaaaaaaaaa.json").write_text(json.dumps({"kind": "backtest", "status": "confirmed", "reading": "synthetic", "_trades": trades}))
    return FakeToolkit(tmp_path)


def _days(n: int) -> list[str]:
    import datetime as dt
    d, out = dt.date(2025, 3, 3), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def _ambiguous_trades():
    # trades whose best and worst unrealised values, in an unknown order, decide a trailing-intraday account: mfe first lifts the
    # threshold so that the later mae touches it (the stricter reading fails), mae first does not (the kinder one goes on)
    out = []
    for i, d in enumerate(_days(60)):
        if i % 8 == 0:
            out.append(stored_trade(i + 1, d, 40, 300, -300))
        elif i % 8 == 1:
            out.append(stored_trade(i + 1, d, -150, 20, -170))
        else:
            out.append(stored_trade(i + 1, d, 120, 140, -60))
    return out


def _query(page: str) -> dict:
    u = urlparse(page)
    assert u.path == "/account"
    return {k: v[0] for k, v in parse_qs(u.query).items()}


def test_account_tools_give_the_address_that_reopens_the_account_page_on_the_same_question(tmp_path):
    tk = _store(tmp_path, [stored_trade(i + 1, d, (150 if i % 3 else -90), 180, -120) for i, d in enumerate(_days(8))])
    for out in (AT.account_simulate(tk, RULES, result_id="aaaaaaaaaaaa", size=5), AT.account_pass_rate(tk, RULES, result_id="aaaaaaaaaaaa", size=5)):
        q = _query(out["page"])
        assert q["backtest"] == "aaaaaaaaaaaa" and json.loads(q["rules"]) == RULES and float(q["size"]) == 5.0
    # a trade path given inline has no address to reopen
    path = AT.trades_from_stored([stored_trade(1, "2025-03-03", 100, 120, -50)])
    assert "page" not in AT.account_simulate(tk, RULES, trades=path)


def test_the_pass_rate_answer_leads_with_the_rate_over_every_start_and_never_offers_the_decided_subset_as_the_rate(tmp_path):
    pr = AT.account_pass_rate(_store(tmp_path, _ambiguous_trades()), INTRADAY, result_id="aaaaaaaaaaaa")
    assert pr["decided_starts"] < pr["starts"], "the synthetic path must hold starts the two readings end differently"
    assert list(pr)[:2] == ["input", "headline"]
    h = pr["headline"]
    con, opt = pr["conservative"], pr["optimistic"]
    # the denominator is every start less only the still-running ones, which are counted
    assert h["passed"] == con["passed"] and h["failed"] == con["failed"] and h["passed"] + h["failed"] + h["still_running"] == pr["starts"]
    assert h["pass_rate_percent"] == round(100.0 * con["passed"] / (con["passed"] + con["failed"]), 2)
    lo, hi = sorted([con["pass_rate_percent"], opt["pass_rate_percent"]])
    assert lo <= h["pass_rate_percent"] <= hi
    # V14 (A17): the sentence gives the share of the counts with one decimal, as the page does; the field keeps its two
    assert h["say_first"].startswith("Under the stricter") and f"{100.0 * con['passed'] / (con['passed'] + con['failed']):.1f}%" in h["say_first"]
    assert "decided_subset" in h["rule"] and "Never" in h["rule"]
    # the subset is renamed, labelled and carries no rate that could be quoted as the pass rate
    assert "decided" not in pr and "pass_rate" not in pr and "NOT the pass rate" in pr["decided_subset"]["what_this_is"]
    assert "pass_rate_percent" not in pr["decided_subset"] and "`decided`" not in pr["answer"] and "`pass_rate`" not in json.dumps(pr)
    assert con["passed"] > 0 and lo < hi


def test_the_tools_own_headline_divides_by_every_start_less_the_named_open_ones_when_pass_rate_gives_none():
    # the fallback for a pass_rate without its own headline: 145 passed, 570 failed, 2 still open of 717 starts (the shape of the
    # prop-trader's case in the verifier's replay), where the subset over the starts both readings agree on said 21.62%
    out = {"starts": 717, "decided_starts": 668, "conservative": {"passed": 145, "failed": 570, "unresolved_censored": 2, "pass_rate_percent": 20.28},
           "optimistic": {"passed": 146, "failed": 569, "unresolved_censored": 2, "pass_rate_percent": 20.42},
           "decided": {"passed": 144, "failed": 522, "unresolved_censored": 2, "pass_rate_percent": 21.62},
           "starts_by_day": [{"start": "2026-12-09", "status": "unresolved"}, {"start": "2026-12-10", "status": "unresolved"}]}
    h = AT._headline(out)
    assert h["pass_rate_percent"] == 20.28 and h["bounds_percent"] == [20.28, 20.42] and h["still_running"] == 2 and h["denominator"] == 715
    assert "2026-12-09, 2026-12-10" in h["denominator_is"] and "21.62" not in h["say_first"]
    AT._mark_subset(out)
    assert out["decided_subset"]["subset_pass_rate_percent"] == 21.62 and "leaves out 49 starts" in out["decided_subset"]["what_this_is"]


def test_a_short_history_is_said_in_the_same_sentence_as_the_pass_rate(tmp_path, monkeypatch):
    tk = _store(tmp_path, _ambiguous_trades())
    real = AT._path_of

    def short(*a, **k):  # what _path_of says of a stored futures backtest on the three-month sample
        path, src = real(*a, **k)
        return path, {**src, "sample": "A short sample: these trades fall on 60 trade dates. Report it as a short sample."}
    monkeypatch.setattr(AT, "_path_of", short)
    pr = AT.account_pass_rate(tk, INTRADAY, result_id="aaaaaaaaaaaa")
    assert pr["headline"]["say_first"].endswith("Report it as a short sample.")


def test_a_futures_backtest_brief_counts_its_exits_and_names_the_trade_the_end_of_the_data_closed():
    tr = [{"id": i + 1, "trade_date": "2026-12-10", "entry_time": f"2026-12-10T0{8 + i}:00:00Z", "exit_time": f"2026-12-10T0{8 + i}:20:00Z",
           "pnl": 100.0 if i % 2 else -50.0, "exit_reason": "target" if i % 2 else "stop"} for i in range(4)]
    tr.append({"id": 5, "trade_date": "2026-12-11", "entry_time": "2026-12-11T12:00:00Z", "exit_time": "2026-12-11T12:05:00Z", "pnl": 460.5,
               "exit_reason": "end_of_data"})
    rec = {"result_id": "synthetic0001", "kind": "backtest", "asset_class": "future", "status": "confirmed", "reading": "synthetic", "_trades": tr}
    b = FT.brief(rec)
    assert {r: v["trades"] for r, v in b["exits"].items()} == {"stop": 2, "target": 2, "end_of_data": 1}
    cut = b["closed_by_end_of_data"]
    assert [t["id"] for t in cut["trades"]] == [5] and "not by the plan's exits" in cut["say"]
    assert "planned flat time" not in json.dumps(cut)
    # a backtest without such a trade carries no such entry; a withheld one carries neither
    assert "closed_by_end_of_data" not in FT.brief({**rec, "_trades": tr[:4]})
    assert "exits" not in FT.brief({**rec, "status": "withheld"})


def test_futures_trades_carry_new_york_and_pacific_clock_times_beside_utc():
    t = {"id": 1, "trade_date": "2026-11-02", "entry_time": "2026-11-02T14:30:00+00:00", "exit_time": "2026-11-02T15:05:00+00:00", "pnl": 10.0,
         "marks": [{"time": "x"}]}
    rec = {"result_id": "synthetic0002", "_trades": [t]}
    row = FT.trades(rec)["items"][0]
    # 2 November 2026: New York and Los Angeles are both on standard time (UTC-5, UTC-8)
    assert row["entry_ny"] == "2026-11-02 09:30" and row["entry_pacific"] == "2026-11-02 06:30" and row["exit_pacific"] == "2026-11-02 07:05"
    assert "marks" not in row and FT.trade(rec, 1)["trade"]["exit_ny"] == "2026-11-02 10:05"


def test_lab_finding_titles_in_the_assistants_list_are_cut_at_a_word_not_mid_word(tmp_path):
    from strata.lab import investigate as I
    from strata.lab import tools as LT
    lab = I.Lab(tmp_path / "lab")
    (lab.root / "findings").mkdir(parents=True, exist_ok=True)
    text = "Gap-down opens below the prior low revert toward the prior close within the first hour on SPY " * 3
    (lab.root / "findings" / "F-synthetic.json").write_text(json.dumps({"id": "F-synthetic", "classification": "rejected", "hypothesis": text,
                                                                          "synthetic_data": True}))
    t = next(f["title"] for f in LT.findings_list(lab)["findings"] if f["id"] == "F-synthetic")
    assert len(t) <= 161 and t.endswith("\u2026") and text.startswith(t[:-1]) and text[len(t) - 1] == " "
    assert LT.short_title("short", 160) == "short"
