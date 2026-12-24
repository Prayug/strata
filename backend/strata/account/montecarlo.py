"""Monte Carlo simulations of an account: simulated trade paths run through the same simulator as the history.

Each method states its assumptions in its output. Every simulated account is followed for at most `horizon_days` trading
days; one still running then is censored (counted apart, never as a pass or a failure).

  block_days   whole historical trading days drawn in blocks of `block_days` consecutive days, with replacement. Keeps the
               dependence inside a day and between neighbouring days (up to the block length), the trades' own paths, and the
               historical number of trades a day. The default, and the one to prefer.
  iid_trades   single historical trades drawn independently, with replacement, the number on each day drawn from the
               historical counts (or fixed by `trades_per_day`). Assumes the trades are independent and identically
               distributed: it breaks any streaks, clustering of losses or day-level dependence. It is run only together with
               a measurement of that dependence (`dependence`) and is marked not appropriate when the dependence is material.
  parametric   trades that win `avg_win` with probability `win_rate` or lose `avg_loss` (each optionally spread by a normal
               of `payoff_sd`, never changing sign), independent, `trades_per_day` a day. A trade is assumed to go straight
               to its result: it never goes beyond it while open, so intraday rules see only the exit.

With `max_calendar_days` in the rules the simulated days must keep calendar time, so the resampling methods draw from every
session of the history, the ones without trades included (weekdays from the first day of the history to the last stand for
the sessions, a holiday being a weekday without trades; when the path has trades on weekend dates, every calendar day), and
the simulated calendar is consecutive weekdays (or calendar days); `horizon_days` then counts those days, traded or not. A simulated
account is opened on a day with a trade, as in the history, and every simulated weekday is taken from the same weekday of the history:
a strategy that trades on Fridays trades on every simulated Friday, not twice in one week and never in the next.
Without that rule the days without trades are left out, which changes nothing the other rules look at. The parametric method,
and `trades_per_day`, assume trades on every simulated day: under a calendar limit that assumption is stated with the figures.

All are seeded: the same arguments give the same figures.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import numpy as np

from strata.account.passrate import KINDER_ONLY, share, undecided_words
from strata.account.rules import parse_rules, reading
from strata.account.simulate import WHY, Path, Trade, _R, compile_path, ending, judge, weekdays

METHODS = ("block_days", "iid_trades", "parametric")
OPENED = "each simulated account is opened, as in the history, on a day with a trade, and each simulated weekday is drawn from the same weekday of the history"
MAX_ACCOUNTS = 20000
MAX_ACCOUNT_DAYS = 5_000_000


def _runs_test(signs: np.ndarray) -> dict | None:
    """Wald-Wolfowitz runs test on wins (1) and losses (0): too few runs means streaks, too many means alternation."""
    n1, n0 = int(signs.sum()), int(len(signs) - signs.sum())
    n = n1 + n0
    if n1 == 0 or n0 == 0 or n < 10:
        return None
    runs = 1 + int(np.count_nonzero(signs[1:] != signs[:-1]))
    mu = 2.0 * n1 * n0 / n + 1
    var = 2.0 * n1 * n0 * (2.0 * n1 * n0 - n) / (n * n * (n - 1))
    z = (runs - mu) / math.sqrt(var) if var > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    return {"runs": runs, "expected_runs": round(mu, 2), "z": round(z, 3), "p_value": round(p, 4)}


def _acf(x: np.ndarray, lags: int) -> list[float]:
    x = x - x.mean()
    d = float(x @ x)
    return [round(float(x[:-k] @ x[k:]) / d, 4) if d > 0 and len(x) > k else 0.0 for k in range(1, lags + 1)]


def dependence(path: Path, lags: int = 5) -> dict:
    """How far the historical trades are from independent: the autocorrelation of daily P&L (over the days that traded) and
    of trade P&L, a Ljung-Box statistic on the daily series, and a runs test on wins and losses; and, because independent
    signs do not make independent trades when large results come in spells, the same for the SIZE of the results: the lag-1
    autocorrelation of |daily P&L| and of |trade P&L|, a Ljung-Box statistic on |daily P&L|, and the lag-1 autocorrelation of
    the number of trades a day. `material` is true when any of them is beyond its 95% band (the bands are approximate for a
    series this short, and with this many measurements an independent history is flagged more often than 1 time in 20)."""
    daily = np.array([sum(t.pnl for t in ts) for _, _, ts in path.days])
    pnl = np.array([t.pnl for _, _, ts in path.days for t in ts])
    out: dict[str, Any] = {"trading_days": len(daily), "trades": len(pnl)}
    if len(daily) < 20:
        out["material"] = None
        out["note"] = "Fewer than 20 trading days: the dependence cannot be measured, so independent resampling cannot be justified."
        return out
    band = 1.96 / math.sqrt(len(daily))
    acf_d = _acf(daily, lags)
    acf_t = _acf(pnl, lags)
    q = len(daily) * (len(daily) + 2) * sum(a * a / (len(daily) - k) for k, a in enumerate(acf_d, start=1))
    from scipy.stats import chi2
    lb_p = float(chi2.sf(q, lags))
    runs = _runs_test((pnl > 0).astype(int))
    flags = []
    if abs(acf_d[0]) > band:
        flags.append(f"daily P&L lag-1 autocorrelation {acf_d[0]} is outside +/-{band:.3f}")
    if lb_p < 0.05:
        flags.append(f"Ljung-Box on daily P&L over {lags} lags: p = {lb_p:.4f}")
    tband = 1.96 / math.sqrt(len(pnl))
    if abs(acf_t[0]) > tband:
        flags.append(f"trade P&L lag-1 autocorrelation {acf_t[0]} is outside +/-{tband:.3f}")
    if runs and runs["p_value"] < 0.05:
        flags.append(f"runs test on wins and losses: z = {runs['z']}, p = {runs['p_value']}")
    counts = np.array([len(ts) for _, _, ts in path.days])
    # dependence in the size of results (volatility clustering): signs may be independent while big days follow big days
    acf_ad = _acf(np.abs(daily), lags)
    acf_at = _acf(np.abs(pnl), 1)
    q_a = len(daily) * (len(daily) + 2) * sum(a * a / (len(daily) - k) for k, a in enumerate(acf_ad, start=1))
    lb_pa = float(chi2.sf(q_a, lags))
    acf_c = _acf(counts.astype(float), 1)
    if abs(acf_ad[0]) > band:
        flags.append(f"|daily P&L| lag-1 autocorrelation {acf_ad[0]} is outside +/-{band:.3f} (large days come in spells)")
    if lb_pa < 0.05:
        flags.append(f"Ljung-Box on |daily P&L| over {lags} lags: p = {lb_pa:.4f}")
    if abs(acf_at[0]) > tband:
        flags.append(f"|trade P&L| lag-1 autocorrelation {acf_at[0]} is outside +/-{tband:.3f} (large trades come in spells)")
    if abs(acf_c[0]) > band:
        flags.append(f"trades-per-day lag-1 autocorrelation {acf_c[0]} is outside +/-{band:.3f}")
    out.update({"daily_pnl_autocorrelation": acf_d, "daily_band_95": round(band, 4), "ljung_box": {"lags": lags, "q": round(q, 3), "p_value": round(lb_p, 4)},
                "trade_pnl_autocorrelation": acf_t, "trade_band_95": round(tband, 4), "runs_test": runs,
                "abs_daily_pnl_autocorrelation": acf_ad, "abs_daily_ljung_box": {"lags": lags, "q": round(q_a, 3), "p_value": round(lb_pa, 4)},
                "abs_trade_pnl_autocorrelation_lag1": acf_at[0], "trades_per_day_autocorrelation_lag1": acf_c[0],
                "trades_per_day": {"mean": round(float(counts.mean()), 3), "max": int(counts.max())},
                "material": bool(flags), "findings": flags})
    return out


def _quant(xs: list, qs=(0.1, 0.25, 0.5, 0.75, 0.9)) -> dict | None:
    if not xs:
        return None
    v = np.quantile(xs, qs)
    return {f"p{int(q * 100)}": float(x) for q, x in zip(qs, v)} | {"mean": round(float(np.mean(xs)), 2)}


def _tally(results: list[dict | None], n: int) -> dict | None:
    if any(r is None for r in results):
        return None
    p = sum(r["status"] == "passed" for r in results)
    f = sum(r["status"] == "failed" for r in results)
    u = n - p - f
    se = lambda k, of: round(100.0 * math.sqrt(k / of * (1 - k / of) / of), 3)
    rules: dict[str, int] = {}
    for r in results:
        if r["status"] == "failed":
            rules[r["rule"]] = rules.get(r["rule"], 0) + 1
    return {"accounts": n, "passed": p, "failed": f, "still_open": u, "finished": p + f,
            "pass_percent_of_resolved": round(100.0 * p / (p + f), 3) if p + f else None, "pass_se_of_resolved": se(p, p + f) if p + f else None,
            "pass_percent": round(100.0 * p / n, 3), "pass_se": se(p, n), "fail_percent": round(100.0 * f / n, 3), "fail_se": se(f, n),
            "censored_percent": round(100.0 * u / n, 3),
            "risk_of_ruin_percent": round(100.0 * (rules.get("drawdown", 0) + rules.get("no_money", 0)) / n, 3),
            "failed_by_rule": rules,
            "trading_days_to_pass": _quant([r["trading_days"] for r in results if r["status"] == "passed"]),
            "trading_days_to_fail": _quant([r["trading_days"] for r in results if r["status"] == "failed"]),
            "mean_trading_days_to_resolve": round(float(np.mean(ends)), 3) if (ends := [r["trading_days"] for r in results if r["status"] != "unresolved"]) else None,
            "daily_limit_stops_per_account": round(float(np.mean([r["daily_limit_stops"] for r in results])), 3)}


def _answer(con: dict | None, opt: dict, survival: bool, days: str) -> str:
    """What the simulation says, with what each share is a share of. The rate is of the accounts that finished, as in the history: a share of
    all simulated accounts beside it once made 99.9% read as 95.3%, and the difference was put down to the order of the days (V14 A18)."""
    t = con or opt
    n, f, u, done = t["accounts"], t["failed"], t["still_open"], t["finished"]
    alike = con and (con["passed"], con["failed"]) == (opt["passed"], opt["failed"])
    head = f"{'Of' if alike else 'Under the stricter reading, of' if con else 'Under ' + KINDER_ONLY + ', of'} {n:,} simulated accounts "
    if survival:
        said = (head + f"{f:,} failed ({share(f, n)}) and {u:,} survived all {days} ({share(u, n)}). The rules have no profit target, so no account can pass.")
        return said + (f" Under the kinder reading {opt['failed']:,} failed ({share(opt['failed'], n)})." if con and opt["failed"] != f else "")
    if not done:
        return head + f"none finished within {days}: all were still open, so there is no rate."
    who = "them" if done == n else f"the {done:,} that finished"
    said = head + f"{'all' if done == n else format(done, ',')} finished within {days}: {share(t['passed'], done)} of {who} passed ({t['passed']:,} passed, {f:,} failed)."
    if u:
        said += f" The other {u:,} ({share(u, n)} of all) were still open and are left out of that rate, as the starts still running are in the history."
    if con and opt["finished"] and share(opt["passed"], opt["finished"]) != share(t["passed"], done):
        said += f" Under the kinder reading {share(opt['passed'], opt['finished'])} of the {opt['finished']:,} that finished passed."
    return said


class _Days:
    """The simulated days of one account, drawn only as far as the account gets (most end long before the horizon) and kept,
    so that both readings of the account see the same days. `draw()` gives the trades of the next day."""

    def __init__(self, draw, n: int, calendar: list):
        self.draw, self.n, self.calendar, self.made = draw, n, calendar, []

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, i: int):
        while len(self.made) <= i:
            d = self.calendar[len(self.made)]
            self.made.append((d, d.toordinal(), tuple(self.draw())))
        return self.made[i]


class _Week:
    """Which session of the history each simulated day is, when the rules hold a calendar limit. The history's sessions follow each other without a
    gap, so places a whole week apart are the same weekday."""

    def __init__(self, rng, traded: list[bool], week: int, block: int):
        self.rng, self.n, self.block = rng, len(traded), block
        self.week = week if len(traded) >= week else 1  # a history shorter than a week has no other day of the same weekday: any day is drawn
        self.with_trades = [i for i, t in enumerate(traded) if t]
        self.at = self.left = 0

    def open(self) -> int:
        """The session an account is opened on: one with a trade, and the first of its block."""
        self.at, self.left = self.with_trades[int(self.rng.integers(0, len(self.with_trades)))], self.block
        return self.at

    def next(self) -> int:
        if not self.left:
            same = range(self.at % self.week, self.n, self.week)
            self.at, self.left = same[int(self.rng.integers(0, len(same)))], self.block
        here, self.left = self.at, self.left - 1
        self.at += 1
        if self.at == self.n:  # past the last session: whole weeks back, to the same weekday near the first
            self.at -= self.week * (self.n // self.week)
        return here


def _parametric_day(rng, k: int, p: float, win: float, loss: float, sd: float, fee: float, contracts: float) -> list[Trade]:
    day = []
    for j in range(k):
        w = rng.random() < p
        x = (win if w else -loss) + (rng.normal(0, sd) if sd else 0.0)
        x = (max(x, 0.0) if w else min(x, 0.0)) - fee
        # straight to its result: the path is known (a loss falls to x, a win never dips below 0 and is realised at the exit), so it is
        # given as one bar whose high, 0, cannot raise a threshold; as mae/mfe the conservative reading would let a win come back to 0
        day.append(Trade(None, float(j), j + 0.5, x, contracts, min(0.0, x), max(0.0, x), ((min(x, 0.0), 0.0, min(x, 0.0)),), "marks"))
    return day


FEW_TRADES = 30  # below this a resampled history mostly repeats its own few trades: the result says so in words (users r2 A4)


def monte_carlo(rules: Any, trades: Any = None, method: str = "block_days", n_sims: int = 2000, horizon_days: int = 250, block_days: int = 5,
                size: float = 1.0, trades_per_day: int | None = None, win_rate: float | None = None, avg_win: float | None = None,
                avg_loss: float | None = None, payoff_sd: float = 0.0, seed: int = 7, allow_iid_with_dependence: bool = False) -> dict:
    """`n_sims` simulated accounts under `rules` by one `method` (see the module's text). Returns one sentence (`answer`), the share that passed, failed
    (by rule; `risk_of_ruin_percent` is the share ended by the drawdown or with no money left) and were censored at `horizon_days`, the trading days
    to pass and to fail, each with its Monte Carlo standard error, the assumptions, and for the resampling methods the
    measured dependence of the history. With trades whose unrealised path is known only as mae/mfe, both readings are given."""
    if method not in METHODS:
        raise ValueError(f"`method` is one of {', '.join(METHODS)}")
    if not 1 <= n_sims <= MAX_ACCOUNTS:
        raise ValueError(f"`n_sims` is from 1 to {MAX_ACCOUNTS}")
    if not 1 <= horizon_days <= 5000:
        raise ValueError("`horizon_days` is from 1 to 5000")
    if n_sims * horizon_days > MAX_ACCOUNT_DAYS:
        raise ValueError(f"`n_sims` times `horizon_days` is at most {MAX_ACCOUNT_DAYS:,} (a bound on the time one call may take)")
    if method == "block_days" and block_days < 1:
        raise ValueError("`block_days` is 1 or more")
    if trades_per_day is not None and not 1 <= trades_per_day <= 100:
        raise ValueError("`trades_per_day` is from 1 to 100")
    r = parse_rules(rules)
    R = _R(r)
    rng = np.random.default_rng(seed)
    out: dict[str, Any] = {"reading": reading(r), "method": method, "seed": seed, "simulated_accounts": n_sims, "horizon_trading_days": horizon_days,
                           "what_this_is": "A Monte Carlo simulation: simulated trade sequences, not the historical order of trades. It describes the spread of "
                                           "outcomes under its stated assumptions; it is not a forecast and promises no payout."}
    overlap = False  # whether a simulated day can hold trades that were open at the same time
    calendar_rule = r.max_calendar_days is not None
    every_day = False  # the simulated calendar: consecutive weekdays, or every calendar day when the history trades on weekend dates
    week: _Week | None = None  # set when the sessions of the history are drawn by their weekday
    if method == "parametric":
        if win_rate is None or avg_win is None or avg_loss is None:
            raise ValueError("the parametric method needs `win_rate`, `avg_win` and `avg_loss`")
        if not 0 < win_rate < 1 or avg_win <= 0 or avg_loss <= 0:
            raise ValueError("`win_rate` is between 0 and 1; `avg_win` and `avg_loss` are dollars above zero (the loss as a positive number)")
        k = trades_per_day or 1
        out["assumptions"] = [f"each trade wins {avg_win * size:g} with probability {win_rate:g} or loses {avg_loss * size:g}" + (f", spread by a normal of sd {payoff_sd * size:g} that never changes the sign" if payoff_sd else ""),
                              "trades are independent and identically distributed", f"{k} trade(s) every trading day",
                              "a trade goes straight to its result: it is never worse than its loss or better than its win while open",
                              f"the rules' commission per contract is taken off every trade ({size:g} contract{'' if size == 1 else 's'} each)"]
        def draw():
            return _parametric_day(rng, k, win_rate, avg_win * size, avg_loss * size, payoff_sd * size, r.fees.commission_per_contract * size, size)
    else:
        if trades is None:
            raise ValueError(f"the {method} method resamples a trade path: give `trades`")
        path = trades if isinstance(trades, Path) else compile_path(trades, size, r.fees.commission_per_contract)
        if len(path.days) < 2:
            raise ValueError("the trade path has fewer than two trading days: there is nothing to resample")
        dep = dependence(path)
        out["dependence"] = dep
        out["history"] = {"first_day": path.days[0][0].isoformat(), "last_day": path.days[-1][0].isoformat(), "trading_days": len(path.days),
                          "trades": path.trades, "level_of_detail": path.level()}
        if path.trades < FEW_TRADES:
            # users r2 A4: "100.0% of the simulated accounts passed (standard error 0 points)" from 12 trades picked after seeing a weekday table
            out["few_trades"] = (f"Only {path.trades} trades are resampled: every simulated account is built from these same {path.trades} trades, so the "
                                 "simulation says little more than they do, and its standard errors do not cover how few they are. If the trades were picked "
                                 "after looking at results (one weekday from a table, say), the simulation inherits that choice.")
        hist_days = [list(ts) for _, _, ts in path.days]
        if calendar_rule:
            # the calendar limit counts days whether or not anything was traded: the days without trades are part of what is drawn,
            # or a strategy that trades once a week would cover in 10 simulated days what took 10 weeks
            every_day = any(d.weekday() >= 5 for d, _, _ in path.days)
            by_day = {d: list(ts) for d, _, ts in path.days}
            first, last = path.days[0][0], path.days[-1][0]
            sessions = [d for i in range((last - first).days + 1) if (d := first + timedelta(days=i)).weekday() < 5 or every_day]
            hist_days = [by_day.get(d, []) for d in sessions]
            if not trades_per_day or method == "block_days":
                week = _Week(rng, [bool(ts) for ts in hist_days], 7 if every_day else 5, max(1, min(block_days, len(hist_days))) if method == "block_days" else 1)
            out["history"]["sessions_drawn_from"] = len(hist_days)
            out["history"]["sessions_without_trades"] = len(hist_days) - len(path.days)
        if method == "block_days":
            b = max(1, min(block_days, len(hist_days)))
            overlap = path.overlapping > 0
            out["assumptions"] = [f"whole historical trading days are drawn in blocks of {b} consecutive days, with replacement (a block may wrap from the last day to the first)",
                                  "dependence inside a day and between days less than a block apart is kept; dependence longer than a block is not",
                                  (f"max_calendar_days is in the rules, so every {'calendar day' if every_day else 'weekday'} from the first day of the history to the last "
                                   f"is drawn, the {len(hist_days) - len(path.days)} without trades included: the simulated calendar keeps calendar time"
                                   + ("" if every_day else " (a holiday inside the history is a weekday without trades)") + f"; {OPENED}") if calendar_rule else
                                  "the days without trades in the history are left out: the simulated calendar is the sequence of trading days (no rule here counts calendar days)",
                                  "the trades keep their own recorded ups and downs while open (bar by bar where a trade carries its bars, otherwise only its largest unrealised "
                                  "gain and loss) and their order inside the day"]
            n = len(hist_days)

            queue: list = []

            def draw():
                if week:
                    return hist_days[week.next()]
                if not queue:
                    s = int(rng.integers(0, n))
                    queue.extend(hist_days[(s + j) % n] for j in range(b)[::-1])
                return queue.pop()
        else:
            if dep.get("material") is not False:
                out["iid_appropriate"] = False
                out["iid_warning"] = ("The historical trades are not independent by the measurements in `dependence` (or it could not be measured): resampling single "
                                      "trades independently breaks that dependence, so this simulation is not appropriate for these trades. Use block_days.")
                if not allow_iid_with_dependence:
                    out["status"] = "not_run"
                    return out
            else:
                out["iid_appropriate"] = True
            flat = [t for d in hist_days for t in d]
            counts = np.array([len(d) for d in hist_days])
            out["assumptions"] = ["single historical trades are drawn independently with replacement (IID)",
                                  f"{trades_per_day} trade(s) every trading day" if trades_per_day else
                                  (f"the number of trades each day is drawn from the historical counts of every session, the days without trades (0) included; {OPENED}"
                                   if calendar_rule else "the number of trades each day is drawn from the historical counts"),
                                  "the trades keep their own recorded unrealised paths; no two are open together"]

            def draw():
                k = trades_per_day or int(counts[week.next() if week else rng.integers(0, len(counts))])
                return [flat[int(i)] for i in rng.integers(0, len(flat), size=k)]
    if calendar_rule and (method == "parametric" or trades_per_day):
        out["assumptions"].append(f"max_calendar_days is simulated on the assumption above that there are trades on every weekday; a strategy that trades "
                                  "less often reaches the target later in calendar time than this says")
    out["assumptions"].append(f"each simulated account is followed for at most {horizon_days} "
                              + (("calendar days" if every_day else "weekdays, traded or not") if calendar_rule and method != "parametric" else "days with a trade")
                              + ("; one still running then is reported as still open (counted apart, never as a pass or a failure)" if r.profit_target is not None else
                                 "; one still running then has survived"))
    cons, opts, differ, why_not = [], [], 0, dict.fromkeys(WHY, 0)
    monday = date(2001, 1, 1)
    if every_day:  # the history trades on weekend dates: simulated days are consecutive calendar days
        calendars = [[monday + timedelta(days=w + i) for i in range(horizon_days)] for w in range(7)]
    else:
        calendars = [weekdays(horizon_days, monday + timedelta(days=w)) for w in range(5 if week else 1)]
    calendar = calendars[0]
    for _ in range(n_sims):
        if week:  # its first day is the weekday of the session it is opened on
            calendar = calendars[sessions[week.open()].weekday()]
        elif method == "block_days":
            queue.clear()  # a block is never carried from one account to the next
        days = _Days(draw, horizon_days, calendar)
        con, opt, why = judge(days, 0, R, overlap=overlap)
        cons.append(None if con is None else {k: con[k] for k in ("status", "rule", "trading_days", "daily_limit_stops")})
        opts.append({k: opt[k] for k in ("status", "rule", "trading_days", "daily_limit_stops")})
        differ += con is not None and ending(con) != ending(opt)
        for code, _ in why:
            why_not[code] += 1
    con, opt = _tally(cons, n_sims), _tally(opts, n_sims)
    days = f"{horizon_days:,} " + (("calendar days" if every_day else "weekdays") if calendar_rule and method != "parametric" else "days with a trade")
    out["answer"] = _answer(con, opt, r.profit_target is None, days)
    out["conservative"], out["optimistic"] = con, opt
    out["shares_are"] = ("pass_percent_of_resolved is the share of the simulated accounts that finished, the basis of the historical pass rate: lead with `answer`. pass_percent, "
                         "fail_percent, censored_percent and risk_of_ruin_percent are shares of all simulated accounts, the ones still open included")
    out["accounts_where_the_two_readings_differ"] = differ
    out["accounts_not_decided_by"] = {c: k for c, k in why_not.items() if k}
    if out["accounts_not_decided_by"]:
        out["not_decided"] = undecided_words(out["accounts_not_decided_by"], "simulated account", r.payout is not None)
    out["status"] = "ok"
    out["standard_errors"] = ("pass_se, fail_se and pass_se_of_resolved are the Monte Carlo standard errors of those shares in percent points (from the number of simulated "
                              "accounts only; they do not cover the uncertainty of the history itself).")
    return out
