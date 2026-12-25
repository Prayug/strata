"""Evidence version 15: what the recorded figures show, said apart from the protocol's class.

The class (`leaderboard.classify`) keeps the meaning of the protocol of 2026-12-11, so that old records read as they were written: "Survived historical
validation" says that the holdout had the sign of the validation and that its interval held the validation's estimate. A holdout of 0.01 bp with an
interval from -3 to +4 does that, and shows nothing. This file answers the other question, for each split in its own unit:

  - against zero: the mean net result, its session-clustered interval and one-sided p;
  - against the matched benchmark: each trade's result less what its benchmark made for the same trade, with its own interval and p. Unless a
    matched control is given (`verdict(..., matched=...)`), the benchmark is the one the registry stores: the symbol's average move between the same
    two minutes over the split's sessions, times the trade's direction;
  - whether the interval is too wide to say anything: it holds both a loss and a gain of at least the size that would matter;
  - the size that would matter: the costs of the rule paid once more (a share rule: one more round trip of the protocol's costs), and whether the
    estimate and the whole interval reach it.

A verdict is "positive net value" only when the estimate is above zero and above the benchmark, both with their intervals above zero, reaches the
meaningful size, has enough trades, and was audited for look-ahead. Nothing qualifies for being consistent with a range. Validation is judged after
Benjamini-Hochberg over every candidate, the holdout after Bonferroni over every strategy whose holdout was evaluated, against zero and against the benchmark
alike, in this registry and the older records it follows; a correction that is due and cannot be worked out leaves "insufficient evidence". Development is
judged after its family's search and is never independent evidence, because the configuration was chosen on it. Every resampled p-value is (1+k)/(1+n) (`stats.P_RULE`).

Options plans have their own protocol (`OPTIONS`), fixed on 2026-12-24 before any options result was judged by it: dollars per one-lot and percent of
the capital at risk, half-years instead of years, their own minimum numbers of trades, and "insufficient evidence" when one year of option data cannot
meet them. No benchmark is recorded for them, so the most they can show is a result above zero.

A pair of two symbols is one strategy with one budget (`evaluate_pair`): both legs entered and left at the same minutes, half of the gross amount in
each, its own costs on both legs, its benchmark the pair's average move between the same minutes, and one evaluation in its family. A session where only one leg could
be traded, or the legs were not at the same minutes, is counted and is not a pair trade.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from strata.lab import protocol as P
from strata.lab import stats as LS

VERSION = 15
LEVEL = 0.05  # one-sided, after the split's correction
SPLIT_ORDER = ("holdout", "validation", "development")  # the most independent evidence first
MEANINGFUL_BP = {k: 2 * v for k, v in P.COST_BP.items()}  # SPY 1.0, QQQ 1.0, IWM 2.0: one more round trip
MIN_TRADES = {"development": P.MIN_TRADES, "validation": P.MIN_TRADES_VALIDATION, "holdout": P.MIN_TRADES_HOLDOUT}

OPTIONS: dict[str, Any] = {
    "version": "options-15.2", "fixed": "2026-12-24",
    "amended": "2026-12-24, after a review on made-up trades and before any recorded options result was judged by it: `rare_loss`, `costs`, and positions without a result booked at "
               "their largest loss. Its author reports having seen by accident, before these numbers were written, the 2025 result of one recorded options plan, and not having used it. "
               "15.2, the same day, from made-up plans only: the bound on rare losses is asked for until 20 of them were seen, not 5. Five limits (5, 10, 15, 20, 30) were compared on a "
               "validation year of 1,000 plans without an edge for each of seven shapes of loss: 2.8% to 5.7% of them were called positive with 5, 2.8% to 4.7% with 20 (each rate is "
               "known to about 0.7 points). It has a price: of eleven kinds of plan that do earn, up to 5 in 100 fewer are found",
    "units": "net dollars per one-lot of the plan (one unit of its legs) for each session it entered, and percent of the capital at risk (the most one unit can lose)",
    "min_trades": {"development": 100, "validation": 50, "holdout": 30},
    "half_year_min_trades": 15, "half_years_positive": 2,
    "meaningful_size": "the plan's own average costs of a one-lot trade, paid once more",
    "costs": "at least the application's standard costs (strata.plan.schema.Costs): a plan that sets its own below them is not judged as positive",
    "rare_loss": "a plan that wins small amounts and once in a while loses everything looks good until the loss comes, and no resampling of its trades shows one that has not come yet. "
                 "With fewer than 20 trades that lost 90% or more of what they could, the mean must stay above zero when such losses are as frequent as the upper 95% bound of their "
                 "count (Clopper-Pearson). Where the largest loss of a trade is not recorded or not limited, nothing bounds it",
    "rare_loss_seen_enough": 20, "rare_loss_share": 0.9,
    "benchmark": "none is recorded for an options plan: its result is compared with zero only, and never called drift-adjusted"}

# from the weakest to the strongest
CARRIED = "cannot be judged by the audit: the program carries fixed values"
INCOMPLETE = "incomplete prices"
MODELED = "priced by a model, not by trades"
ITSELF = "above zero; no benchmark other than itself"
ON_ITS_DATES = ", on dates the program sets"  # put behind the word of a rule whose dates are declared to be a calendar (`strategy.register_signal(..., calendar=...)`)
VERDICTS = ("failed a look-ahead check", "not audited", "negative", "no gain of a meaningful size", "insufficient evidence", "not distinguishable from zero",
            CARRIED, INCOMPLETE, MODELED, ITSELF, "positive, not better than the benchmark", "positive, smaller than a meaningful size", "positive against zero; no benchmark recorded",
            "positive on development only", "positive on validation; holdout not evaluated", "positive net value")


INCOMPLETE_SHARE, INCOMPLETE_MIN = 0.02, 3  # more trades than this (and at least three) at prices the tape does not hold: the mean is not that of the rule
HALTS = ("2020-03-09", "2020-03-12", "2020-03-16", "2020-03-18")  # the whole market stopped for fifteen minutes: nobody had a price, and none is missing
OWN_SHARE = 0.9  # of the sessions traded at the same minutes on the same side: from here on a rule is its own benchmark


def is_its_benchmark(row: dict) -> bool:
    """Whether a recorded share evaluation traded nearly every session at the same minutes and on the same side (`strategy.same_every_session`): the average
    session, which every benchmark of the lab is made of, is then the rule itself. An evaluation made before this was recorded says nothing about it."""
    s = _f((row.get("metrics") or {}).get("same_every_session"))
    return s is not None and s >= OWN_SHARE


def incomplete(row: dict) -> tuple[int, int, str] | None:
    """(how many, of how many, in words) of the trades of a share evaluation rest on prices the tape does not hold, when they are more than a small share: filled or
    closed at the first price after a hole, held through one while a stop, a target or a trailing stop was to be watched, or, of a pair, traded on one leg
    only. None: hardly any, or the row does not say. A clock exit is what it is whatever is missing in between."""
    m, spec = row.get("metrics") or {}, row.get("spec") or {}
    if spec.get("kind") == "options_plan":
        return None
    n, t = int(m.get("trades") or 0), m.get("tape") or {}
    apart = int((m.get("pair") or {}).get("not_together") or 0)
    if apart and apart >= INCOMPLETE_MIN and apart > INCOMPLETE_SHARE * (n + apart):
        return apart, n + apart, f"on {apart} of the {n + apart} sessions ({_share(apart, n + apart)}) on which the pair was to trade only one leg had its prices, and none of them is in the mean"
    watched = any(k in (spec.get("exit") or {}) for k in ("stop", "target", "trail"))
    held = 0
    for k in ("late_fill", "delayed_exit", *(("held_through_hole", "thin") if watched else ())):
        x = t.get(k) if isinstance(t.get(k), dict) else {}
        held += max(0, int(x.get("trades") or 0) - sum(d in HALTS for d in x.get("dates") or []))
    if held < INCOMPLETE_MIN or held <= INCOMPLETE_SHARE * n:
        return None
    return held, n, f"{held} of its {n} trades ({_share(held, n)}) were filled, held or closed through a hole in the prices" + (", in which a stop or a target cannot be seen" if watched else "")


def _share(k: int, n: int) -> str:
    return f"{100 * k / n:.0f}%" if 100 * k >= n else f"{100 * k / n:.1f}%"


def _checks(registry, row: dict) -> list[dict]:
    """The look-ahead checks that speak for a row: its own, or, where it has none, those of the same rules and the same program (`leaderboard.lookahead_of`)."""
    from strata.lab.leaderboard import _audit_of
    if _audit_of(row.get("lookahead_check")) is not None or registry is None:
        return [row.get("lookahead_check") or {}]
    return [r["lookahead_check"] for r in registry.rows(spec=row.get("spec_hash")) if _audit_of(r.get("lookahead_check")) and r.get("signal_sha") == row.get("signal_sha")]


def carried(registry, row: dict) -> str:
    """Why the answers of a recorded custom signal may be fixed values it carries, or "". No replay can tell a table of answers from knowledge of the day, so
    only a signal that was seen to answer otherwise on other prices is judged by its figures. A rule that goes by the calendar declares it
    (`strategy.register_signal(..., calendar=...)`), and the verdict then says that its dates come from the program (`calendar_of`)."""
    if ((row.get("spec") or {}).get("entry") or {}).get("type") != "custom":
        return ""
    for chk in _checks(registry, row):
        who, cal = chk.get("signal") or {}, chk.get("calendar") or {}
        if who.get("outside"):
            return f"it reads a table from outside the history, stated to be {who['outside']!r}, and nothing checked that"
        if cal and not cal.get("holds"):
            return f"its dates are declared to be a calendar ({cal.get('stated')}), and they are not one: {cal.get('why')}"
        if cal or chk.get("same_every_day"):
            continue
        if chk.get("fixed_pattern"):
            return "its answers were nearly the same when every price of the history was replaced: they come from the dates or from values it carries, not from the market"
        if chk.get("knows_the_days"):
            return "what it answered when every price of the history was replaced still earns on the real prices: it knows the days, from the dates or from values it carries"
        if chk.get("reads_its_data") is not True:
            return "nothing shows that its entries react to the prices it is given: they come from the dates or from values it carries"
    return ""


def calendar_of(registry, row: dict) -> str:
    """What a rule's declared calendar is said to be, when it held (`strategy.audit_signal`), or ""."""
    if ((row.get("spec") or {}).get("entry") or {}).get("type") != "custom":
        return ""
    return next((c["calendar"]["stated"] for c in _checks(registry, row) if (c.get("calendar") or {}).get("holds")), "")


def in_the_way(registry, rows: list[tuple[str, dict]]) -> list[str]:
    """Why nothing good may be said of a share rule whatever its figures are, over the evaluations [(split, row)] its class reads. No figure of the holdout is in
    a reason: the assistant reads them."""
    out = []
    fixed = next((w for _, r in rows if (w := carried(registry, r))), "")
    if fixed:
        out.append(f"{CARRIED}: {fixed}")
    for split, r in rows:
        if (gap := incomplete(r)):
            out.append(f"{INCOMPLETE} on {split}: " + ("more than a small share of its trades rest on prices the tape does not hold" if split == "holdout" else gap[2]))
    return out


def _f(x: Any) -> float | None:
    return float(x) if isinstance(x, (int, float, np.floating, np.integer)) and math.isfinite(float(x)) else None


def compare(x, *, boot: dict | None = None, seed: int = 7, meaningful: float | None, p_adjusted: float | None = None) -> dict:
    """The mean of per-session values (NaN: no trade) against zero, and how to read its interval. `boot`: a stored bootstrap of the same values
    (stats.bootstrap_mean writes the same figures), so that a finding and its verdict never differ by a seed."""
    b = boot if boot and boot.get("mean") is not None else LS.bootstrap_mean(np.asarray(x, float), seed=seed)
    lo, hi = (b.get("ci") or [None, None])[:2]
    n = b.get("trades") if b.get("trades") is not None else int(np.isfinite(np.asarray(x, float)).sum())
    out = {"mean": _f(b.get("mean")), "ci_95": [_f(lo), _f(hi)], "p_one_sided": _f(b.get("p_one_sided")), "trades": int(n), "p_rule": LS.P_RULE,
           "draws": b.get("draws"), "reason": b.get("reason")}
    if p_adjusted is not None:
        out["p_adjusted"] = _f(p_adjusted)
    if out["ci_95"][0] is None or out["p_one_sided"] is None:
        out["reading"] = "too few trades"
        return out
    lo, hi, p = out["ci_95"][0], out["ci_95"][1], out["p_adjusted"] if p_adjusted is not None else out["p_one_sided"]
    out["half_width"] = (hi - lo) / 2
    if hi < 0:
        out["reading"] = "below zero"
    elif lo > 0 and p is not None and p < LEVEL:
        out["reading"] = "above zero"
    elif meaningful is not None and lo <= -meaningful and hi >= meaningful:
        out["reading"] = "too wide"
    elif meaningful is not None and hi < meaningful:
        out["reading"] = "no gain of a meaningful size"
    else:
        out["reading"] = "not distinguishable from zero"
    return out


def judge(split: str, net, excess, *, unit: str, meaningful: float | None, audited: bool | None, min_trades: int, boots: dict | None = None, p_adjusted: float | None = None,
          p_benchmark: float | None = None, benchmark: str = "", benchmark_missing: str = "", extra_reasons: list[str] | None = None,
          barred: tuple[str, str] | None = None, itself: bool = False) -> dict:
    """One split's verdict and every figure it rests on. `net`, `excess`: per-session values, NaN where no trade; `excess` None when no benchmark is
    recorded (`benchmark_missing` says why). `p_adjusted`, `p_benchmark`: the p against zero and against the benchmark after the split's correction.
    `extra_reasons`: what stands in the way of a positive verdict (a correction that is due and could not be worked out, too few half-years, ...).
    `barred`: (verdict, reason) of a result that is above zero for a reason that is not the rule's (fixed values, missing prices, a model's prices): it takes the
    place of every positive word. `itself`: the benchmark is the rule itself."""
    boots = boots or {}
    zero = compare(net, boot=boots.get("net"), meaningful=meaningful, p_adjusted=p_adjusted)
    bench = None if excess is None else compare(excess, boot=boots.get("excess"), seed=8, meaningful=meaningful, p_adjusted=p_benchmark)
    m = zero["mean"]
    size = {"size": meaningful, "unit": unit, "estimate_reaches_it": None if meaningful is None else m is not None and m >= meaningful,
            "interval_reaches_it": None if meaningful is None else zero["ci_95"][0] is not None and zero["ci_95"][0] >= meaningful}
    out = {"split": split, "trades": zero["trades"], "unit": unit, "against_zero": zero, "against_benchmark": bench if bench is not None else {"reading": "not recorded", "why": benchmark_missing},
           "benchmark": benchmark or None, "meaningful_size": size, "too_wide": zero["reading"] == "too wide", "independent": split != "development"}
    why = list(extra_reasons or [])
    if audited is False:
        return {**out, "verdict": "failed a look-ahead check", "reasons": why}
    if audited is None:
        return {**out, "verdict": "not audited", "reasons": why or ["no look-ahead check of its signal is recorded"]}
    n = zero["trades"]
    if n < min_trades or zero["reading"] == "too few trades":
        return {**out, "verdict": "insufficient evidence", "reasons": [f"{n} trades on {split} (fewer than {min_trades})", *why]}
    lo, hi = zero["ci_95"]
    say = f"{_say(m, unit)} per trade on {split}, 95% interval {_say(lo, unit)} to {_say(hi, unit)}"
    if zero["reading"] == "too wide":
        return {**out, "verdict": "insufficient evidence", "reasons": [f"{say}: it holds both a loss and a gain of {_say(meaningful, unit)} or more, so it says nothing about the sign", *why]}
    if zero["reading"] == "below zero":
        return {**out, "verdict": "negative", "reasons": [f"{say}: below zero", *why]}
    if zero["reading"] == "no gain of a meaningful size":
        return {**out, "verdict": "no gain of a meaningful size", "reasons": [f"{say}: any gain is smaller than {_say(meaningful, unit)}", *why]}
    if zero["reading"] == "not distinguishable from zero":
        p = zero.get("p_adjusted", zero["p_one_sided"])
        return {**out, "verdict": "not distinguishable from zero", "reasons": [f"{say}; one-sided p {_p(p)}", *why]}
    if barred:
        return {**out, "verdict": barred[0], "reasons": [barred[1], f"its figures stand as they are and say nothing about the rule: {say}", *why]}
    if why:
        return {**out, "verdict": "insufficient evidence", "reasons": why}
    if not size["estimate_reaches_it"]:
        return {**out, "verdict": "positive, smaller than a meaningful size", "reasons": [f"{say}: above zero, but below {_say(meaningful, unit)}"]}
    if itself:
        return {**out, "verdict": ITSELF, "reasons": [f"{say}; it trades nearly every session at the same minutes and on the same side, so the average session it would be compared with is the rule itself"]}
    if bench is None:
        return {**out, "verdict": "positive against zero; no benchmark recorded", "reasons": [f"{say}; {benchmark_missing}"]}
    if bench["reading"] != "above zero":
        b = bench
        return {**out, "verdict": "positive, not better than the benchmark",
                "reasons": [f"{say}; against its benchmark {_say(b['mean'], unit)} ({_say(b['ci_95'][0], unit)} to {_say(b['ci_95'][1], unit)}, one-sided p {_p(b.get('p_adjusted', b['p_one_sided']))})"]}
    if split == "development":
        return {**out, "verdict": "positive on development only", "reasons": [f"{say}, family-wise p {_p(zero.get('p_adjusted', zero['p_one_sided']))}: it was chosen on these sessions, which is not independent evidence"]}
    return {**out, "verdict": "positive net value", "reasons": [f"{say}, above zero and above its benchmark" + ("" if size["interval_reaches_it"] else "; its size is not established to be meaningful")]}


def _say(x: float | None, unit: str) -> str:
    if x is None:
        return "none"
    return f"${x:,.2f}" if unit.startswith("dollars") else f"{x:.2f} bp" if unit.startswith("bp") else f"{x:.2f}%"


def _p(p: float | None) -> str:
    return "none" if p is None else f"{p:.4f}"


def _first(registry, dev: dict, split: str) -> dict | None:
    """The split's evaluation the evidence reads: the first with figures (a later one is a rerun)."""
    if split == "development":
        return dev if dev.get("status") == "ok" else None
    return next((r for r in registry.rows(family=dev["family"], split=split, spec=dev["spec_hash"]) if r.get("status") == "ok"), None)


def scope_of(registry) -> dict:
    """Which records the corrections count: a merged programme, this registry with the older ones it follows, or this registry alone. `not_counted`: the
    older records it follows that are not there, and the program's own record when this registry neither is it nor follows it."""
    older = registry.older()
    lost, home = list(registry.absent), registry.uncounted()
    words = ("the merged program record" if registry.program is not None else "this registry") + (
        f" and the {len(older)} older record{'s' if len(older) != 1 else ''} it follows" if older else "" if registry.program is not None or getattr(registry, "closed", None) is not None
        else " only: it follows no older record, and nothing tried elsewhere is counted")
    return {"words": words, "older_records": [str(r.path) for r in older], "not_counted": [*lost, *([home] if home else [])], "alone": not older and registry.program is None and getattr(registry, "closed", None) is None}


def _adjusted(registry, dev: dict, split: str) -> tuple[float | None, str, str]:
    """The split's p after its correction for everything tried beside it, what the correction was over, and, when it is due and cannot be worked out, why:
    a p without its correction is not taken in its place."""
    lost = f"the older record it follows is not there ({', '.join(registry.absent)}): the correction for what was tried in it cannot be worked out" if registry.absent else ""
    if split == "validation":
        c = registry.candidate_of(dev["family"], dev["spec_hash"])
        bh = LS.validation_bh(registry).get((c or {}).get("candidate"), {}) if c else {}
        n = bh.get("candidates_in_adjustment", 0)
        p = bh.get("p_bh")
        gone = "" if p is not None else ("no candidate line is recorded for it: a validation is corrected over the candidates put forward, and nothing says this was one" if not c
                                         else "its p after the correction over the candidates could not be worked out")
        return p, f"Benjamini-Hochberg over {n} candidate{'s' if n != 1 else ''}", lost or gone
    if split == "holdout":
        n = len(registry.program_holdouts() | {dev["spec_hash"]})
        return None, f"Bonferroni over {n} strateg{'y' if n == 1 else 'ies'} whose holdout was evaluated", lost
    p, elsewhere = LS.searched_family_p(registry, dev["family"], dev)
    n = registry.trials(dev["family"])
    over = f"family-wise over the {n} configuration{'s' if n != 1 else ''} of its family (max-statistic)" + (f", and as it was tried in {', '.join(sorted(elsewhere))}" if elsewhere else "")
    return p, over, "" if p is not None else "its p after the correction for its family's search could not be worked out"


def _spent(registry, dev: dict) -> str:
    """Why the holdout of this configuration is not independent evidence, or "": it was registered after a holdout of the same strategy had been seen, by its
    own team or, in a merged record, by another."""
    c = registry.candidate_of(dev["family"], dev["spec_hash"])
    if not c:
        return ""
    if c.get("holdout_spent"):
        return "it was registered after the holdout of its family, of its rules at other values or of nearly the same trades had been seen"
    if registry.program is not None:
        from strata.lab.merge import program_checks
        pc = LS._memo(registry, ("program_checks",), lambda: program_checks(registry))["by_candidate"].get(c["candidate"], {})
        if pc.get("holdout_spent_by_another_team"):
            return "another team had seen the holdout of the same strategy before it was registered"
    return ""


def not_a_benchmark(net, second, cost: float) -> str:
    """Why a second vector is no comparison with a benchmark, or "". What it takes off each trade's net result is the benchmark it implies. Nothing at all,
    the rule's own costs handed back, or a share of the result itself is not something else's result. The same amount off every trade can be one: a rule
    of fixed minutes has one average move."""
    net, second = np.asarray(net, float), np.asarray(second, float)
    t = np.isfinite(net) & np.isfinite(second)
    if not t.any():
        return ""
    x, b = net[t], net[t] - second[t]
    if np.all(np.abs(b) <= 1e-3 + 1e-3 * np.abs(x)):
        return "it repeats its net result"
    if cost > 0 and np.all(np.minimum(np.abs(b + cost), np.abs(b + cost + 0.5)) <= 0.02 * cost):  # 0.5 bp more on a stop fill
        return "it is the result before its costs"
    if x.size >= 10 and x.std() > 0 and b.std() > 1e-6 and abs(np.corrcoef(x, b)[0, 1]) >= 0.999:
        return "it is a multiple of its net result"
    return ""


def _boots(row: dict, benchmark: dict) -> dict:
    """The bootstraps stored with a row: of its net result, and of its excess over the benchmark the verdict reads (`stats.benchmark_of`)."""
    rep = (row.get("metrics") or {}).get("report") or {}
    return {k: b for k, b in (("net", rep.get("net")), ("excess", benchmark.get("boot"))) if isinstance(b, dict)}


def _with_open_trades(registry, row: dict, net: np.ndarray, exc: np.ndarray | None, m: float | None, ups: tuple[float, float]) -> tuple[dict | None, str]:
    """The trades of a share evaluation that never got a usable exit price (`metrics.tape.unresolved`) are in no mean: a rule whose losses fall on the days on which the tape
    stopped would look good without them. It is judged again with each of them on its own day at the worst the tape allows (`strategy._bounds`), against zero and against
    its benchmark, as an options plan is with the largest loss of a position left open. Returns the figures, and why they stand in the way of a positive verdict or "".
    `ups`: how much its correction raises the p against zero and the p against the benchmark."""
    un = ((row.get("metrics") or {}).get("tape") or {}).get("unresolved") or {}
    n = int(un.get("trades") or 0)
    if not n:
        return None, ""
    said = f"{n} trade{'s' if n != 1 else ''} never got a usable exit price and {'are' if n != 1 else 'is'} in no mean; "
    at, day, mean = un.get("at_worst") or [], {d: i for i, d in enumerate(registry.sessions_of(row) or [])}, _f(un.get("mean_bp_worst"))
    if mean is None or any(_f(w) is None for _, w in at):
        return {"trades": n}, said + "how bad they could have been is not known"
    if len(at) != n:
        return {"trades": n, "mean_with_them": mean}, said + f"with each at the worst the tape allows the mean would be {_say(mean, 'bp')}, and the record does not name them one by one, so nothing can be said about its range"
    if any(str(d) not in day for d, _ in at):
        return {"trades": n}, said + "the record does not say which of its sessions they belong to, so the rule cannot be judged with them in it"
    x, y = net.copy(), None if exc is None else exc.copy()
    drift = 0.0 if exc is None or not np.isfinite(exc).any() else float(np.nanmean(net - exc))
    for d, w in at:
        x[day[str(d)]] = float(w)
        if y is not None:
            y[day[str(d)]] = float(w) - drift  # its own benchmark is not recorded: the average one of the trades that have an exit stands for it
    out: dict[str, Any] = {"trades": n}
    for name, v, up, seed in (("against_zero", x, ups[0], 7), ("against_benchmark", y, ups[1], 8)):
        if v is None:
            continue
        b = LS.bootstrap_mean(v, seed=seed)
        out[name] = compare(v, boot=b, meaningful=m, p_adjusted=None if b["p_one_sided"] is None else min(1.0, b["p_one_sided"] * up))
    for name, what in (("against_zero", "the mean would be"), ("against_benchmark", "its excess over the benchmark would be")):
        if name in out and out[name]["reading"] != "above zero":
            r, u = out[name], "bp of the amount traded"
            return out, said + f"with each at the worst the tape allows, {what} {_say(r['mean'], u)} ({_say(r['ci_95'][0], u)} to {_say(r['ci_95'][1], u)})"
    return out, ""


def verdict(registry, dev_id: str, matched: dict | None = None) -> dict:
    """Evidence version 15 of a configuration: every split it was evaluated on, and the verdict on the most independent of them. Reads the registry only.
    `matched`: {"name": words, "excess": {split: [sessions] of each trade's net less its matched control's}}, a benchmark closer to the rule than the
    stored one (a control entered by the same policy); it takes the stored one's place on the splits it covers."""
    with LS.remembering(registry):
        return LS._memo(registry, ("verdict", dev_id), lambda: _verdict(registry, dev_id, None)) if matched is None else _verdict(registry, dev_id, matched)


def _verdict(registry, dev_id: str, matched: dict | None) -> dict:
    from strata.lab.leaderboard import lookahead_of
    from strata.lab.registry import code_fingerprint, unit_of
    dev = registry.get(dev_id)
    if dev.get("split") != "development":  # every figure would be told as another split's
        raise P.ProtocolError(f"{dev_id} is an evaluation on {dev.get('split')}: a verdict is asked for by the development evaluation, and finds the others itself.")
    audited, basis = lookahead_of(registry, dev)
    out: dict[str, Any] = {"evidence_version": VERSION, "p_rule": LS.P_RULE, "bootstrap": {"draws": P.BOOT_DRAWS, "mean_block": P.BOOT_MEAN_BLOCK, "unit": "session"}, "code": code_fingerprint(),
                           "family": dev.get("family"), "spec_hash": dev.get("spec_hash"), "look_ahead": {"passed": audited, "basis": basis},
                           "corrections_over": scope_of(registry), "splits": {}}
    if unit_of(dev) == "usd":
        out["protocol"] = OPTIONS["version"]
        out["splits"] = {s: r for s in ("development", "validation", "holdout") if (r := _options_split(registry, dev, s, audited)) is not None}
    else:
        out["protocol"] = f"shares-{VERSION}"
        m, why = _meaningful(dev.get("spec") or {})
        out["meaningful_size"] = {"bp": m, "why": why}
        found = [(s, r) for s in ("development", "validation", "holdout") if (r := _first(registry, dev, s)) is not None]
        fixed, dates = next((w for _, r in found if (w := carried(registry, r))), ""), next((w for _, r in found if (w := calendar_of(registry, r))), "")
        for s in ("development", "validation", "holdout"):
            row = _first(registry, dev, s)
            if row is None:
                continue
            p_adj, over, undone = _adjusted(registry, dev, s)
            net, bm = registry.trade_vector(row), LS.benchmark_of(registry, row)
            exc, missing = _excess(bm["excess"], net, m)
            boots, bench, seed, basis = _boots(row, bm), bm["words"], bm["seed"], bm["basis"]
            if s in ((matched or {}).get("excess") or {}):
                exc, bench = np.asarray(matched["excess"][s], float), str(matched.get("name") or "a matched control")
                if exc.shape != net.shape or not np.array_equal(np.isfinite(exc), np.isfinite(net)):
                    raise ValueError(f"the matched control's excess on {s} is not one value for each of the rule's trades")
                if (no := not_a_benchmark(net, exc, m)):
                    raise ValueError(f"the matched control's excess on {s} compares the rule with nothing: {no}")
                boots.pop("excess", None)
                seed, basis = LS.EXCESS_SEED, "matched control"
            gap = incomplete(row)
            boots["net"] = boots.get("net") or LS.bootstrap_mean(net)
            p_bench = None
            if exc is not None:
                boots["excess"] = boots.get("excess") or LS.bootstrap_mean(exc, seed=seed)
                p_bench = boots["excess"].get("p_one_sided")
            if s == "validation":  # chosen among candidates, and compared with the benchmark among them too
                p_bench = LS.benchmark_bh(registry, dev["spec_hash"], p_bench)
            if s == "holdout":
                n = len(registry.program_holdouts() | {dev["spec_hash"]})
                p_adj = None if boots["net"].get("p_one_sided") is None else min(1.0, boots["net"]["p_one_sided"] * n)
                p_bench = None if p_bench is None else min(1.0, p_bench * n)
            up = lambda adj, k: adj / p if adj is not None and (p := (boots.get(k) or {}).get("p_one_sided")) else 1.0
            left, left_open = _with_open_trades(registry, row, net, exc, m, (up(p_adj, "net"), up(p_bench, "excess")))
            r = judge(s, net, exc, unit="bp of the amount traded", meaningful=m, audited=audited, min_trades=MIN_TRADES[s], boots=boots, p_adjusted=p_adj, p_benchmark=p_bench,
                      benchmark=bench if exc is not None else "", benchmark_missing=missing, extra_reasons=[x for x in (undone, left_open) if x] or None,
                      barred=(CARRIED, fixed) if fixed else (INCOMPLETE, gap[2]) if gap else None, itself=is_its_benchmark(row) and basis != "matched control")
            r["prices_the_tape_does_not_hold"] = None if gap is None else {"trades": gap[0], "of": gap[1], "share": round(gap[0] / gap[1], 4)}
            r.update(evaluation=row["id"], correction=over, p_adjusted=p_adj, p_benchmark_adjusted=p_bench, benchmark_basis=basis if exc is not None else None,
                     with_unresolved_at_their_worst=left, trades_without_an_exit_price=(left or {}).get("trades", 0) if "tape" in (row.get("metrics") or {}) else
                     "not said: the evaluation was made before they were told apart from trades that ended at a real price")
            out["splits"][s] = r
    spent = _spent(registry, dev) if "holdout" in out["splits"] else ""
    if spent:  # its figures stand, and it is not read as what no one had seen
        out["splits"]["holdout"].update(independent=False, spent=spent)
    best = next((s for s in SPLIT_ORDER if s in out["splits"] and not (s == "holdout" and spent)), None)
    out["basis"] = best
    if best:
        out["verdict"], out["reasons"] = out["splits"][best]["verdict"], out["splits"][best]["reasons"]
    elif audited is False:  # the audit runs before the evaluation: a rule that reads the future has no figures, and that is why
        out["verdict"], out["reasons"] = "failed a look-ahead check", [f"refused before any figure was worked out: {out['look_ahead']['basis']}"]
    else:
        out["verdict"], out["reasons"] = "insufficient evidence", ["no evaluation with figures is recorded"]
    if out["verdict"] == "positive net value":  # said of the whole record only when each split later than development says it
        val = (out["splits"].get("validation") or {}).get("verdict")
        if best == "validation":
            out["verdict"] = "positive on validation; holdout not evaluated"
        elif val != "positive net value":
            out["verdict"] = "insufficient evidence"
            out["reasons"] = [*out["reasons"], f"but validation says {val or 'nothing: it was not evaluated'}: one split of the two is not enough"]
    elif best == "holdout" and good(out["verdict"]) and not good(val := (out["splits"].get("validation") or {}).get("verdict") or ""):
        out["verdict"], out["reasons"] = "insufficient evidence", [*out["reasons"], f"but validation says {val or 'nothing: it was not evaluated'}: one split of the two is not enough"]
    if good(out["verdict"]):
        _not_against_the_class(registry, dev, out)
    if best in ("holdout", "validation") and "development" in out["splits"]:
        d = out["splits"]["development"]["against_zero"]["mean"]
        x = out["splits"][best]["against_zero"]["mean"]
        if d is not None and x is not None and d * x < 0:
            out["reasons"] = [*out["reasons"], f"the opposite sign of development ({_say(d, out['splits'][best]['unit'])})"]
    if out["verdict"].startswith("positive") and isinstance((unsaid := (out["splits"].get(best) or {}).get("trades_without_an_exit_price")), str):
        out["reasons"] = [*out["reasons"], f"trades without an exit price: {unsaid}"]
    if spent:
        out["reasons"] = [*out["reasons"], f"its holdout is spent and is not read as evidence ({out['splits']['holdout']['verdict']} there): {spent}"]
    if out["corrections_over"]["alone"] and out["verdict"].startswith("positive"):
        out["reasons"] = [*out["reasons"], f"its corrections count {out['corrections_over']['words']}"]
    if unit_of(dev) != "usd" and dates:  # the reader sees in the word itself where its dates come from
        out["calendar"] = dates
        for r in (*out["splits"].values(), out):
            if good(r["verdict"]):
                r["verdict"], r["reasons"] = r["verdict"] + ON_ITS_DATES, [*r["reasons"], f"its dates come from the program, declared to be a calendar: {dates}"]
    return out


def good(verdict: str) -> bool:
    """Whether a word of `VERDICTS` says something good."""
    return verdict.startswith(("positive", "above zero"))


def _not_against_the_class(registry, dev: dict, out: dict) -> None:
    """A good word gives way when another split's prices are incomplete, or when the protocol rejects the same rule: the class and the verdict of one record do
    not contradict each other. A rule that is rejected for being no better than the market may be called just that."""
    from strata.lab import leaderboard as LB
    for s, r in out["splits"].items():
        if r["verdict"] == INCOMPLETE:
            out["verdict"], out["reasons"] = INCOMPLETE, [f"on {s} {r['reasons'][0]}", *out["reasons"]]
            return
    if registry.unit_of(dev) == "usd":
        lost = [s for s, r in out["splits"].items() if (r["against_zero"]["mean"] or 0) <= 0 and r["trades"] >= OPTIONS["min_trades"][s]]
        no = [f"it is not above zero on {s}" for s in lost]
    else:
        no = [w for kind, w in LB.refusals(LB.figures(registry, dev["family"], dev["id"])) if kind == "net" or out["verdict"] != "positive, not better than the benchmark"]
    if no:
        out["verdict"], out["reasons"] = "insufficient evidence", [*out["reasons"], f"but the protocol rejects it: {'; '.join(no)}"]


def _meaningful(spec: dict) -> tuple[float, str]:
    if spec.get("kind") == "pair":
        c = sum(P.COST_BP.get(l.get("symbol"), 1.0) for l in spec.get("legs") or [])
        return c, "one more round trip of the protocol's costs on both legs, in bp of the gross amount traded"
    sym = spec.get("symbol")
    return MEANINGFUL_BP.get(sym, 2.0), f"one more round trip of the protocol's costs of {sym}"


def _excess(second: np.ndarray | None, net: np.ndarray, cost: float) -> tuple[np.ndarray | None, str]:
    """The paired excess over the benchmark of a share row (`stats.benchmark_of`), or why there is none (`not_a_benchmark`)."""
    if second is None or not np.isfinite(second).any():
        return None, "no comparison with a benchmark is recorded for it"
    if (no := not_a_benchmark(net, second, cost)):
        return None, f"its second vector is no comparison with a benchmark: {no}"
    return np.where(np.isfinite(net), second, np.nan), ""


# ----------------------------------------------------------------------------- options plans
def half_year(d: str) -> str:
    return f"{d[:4]}H{1 if int(d[5:7]) <= 6 else 2}"


def _options_table(registry, row: dict) -> dict:
    """The trades of an options evaluation by session: date, net dollars per one-lot, percent of the capital at risk. From the trade table a row
    keeps since version 15; from an older row, its vector's dollars as run and its figures' average size (said, `per_lot` False when it is not one)."""
    m = row.get("metrics") or {}
    t = m.get("trade_table")
    if isinstance(t, dict) and t.get("date"):
        units = [_f(u) or 1.0 for u in t["units"]]
        risk = [_f(x) for x in t["max_loss"]]
        k = [i for i, p in enumerate(t["pnl"]) if _f(p) is not None]  # a trade without a result is in `unresolved`, not here as 0
        pick = lambda xs: [xs[i] for i in k]
        return {"date": pick(list(t["date"])), "usd": [float(p) / u for p, u in zip(pick(t["pnl"]), pick(units))], "risk": [r / u if r and r > 0 else None for r, u in zip(pick(risk), pick(units))],
                "percent": [100 * float(p) / r if r and r > 0 else None for p, r in zip(pick(t["pnl"]), pick(risk))], "per_lot": True, "source": "trade table"}
    days = registry.sessions_of(row)
    v = registry.trade_vector(row)
    if days is None:
        return {"date": [], "usd": [], "risk": [], "percent": [], "per_lot": False, "source": "the row names no sessions"}
    au = _f((m.get("figures") or {}).get("average_units"))
    k = [i for i in range(len(v)) if np.isfinite(v[i])]
    how = "one unit a trade" if au == 1.0 else f"divided by its average size of {au:g} units" if au else "its size is not recorded: the dollars are of the plan as run"
    return {"date": [days[i] for i in k], "usd": [float(v[i]) / (au or 1.0) for i in k], "risk": [None] * len(k), "percent": [None] * len(k), "per_lot": au == 1.0 if au else None,
            "source": f"the session totals of an older row ({how})"}


def upper_share(k: int, n: int, level: float = 0.95) -> float:
    """The upper bound of a share of which `k` of `n` were seen (Clopper-Pearson, one-sided): the share at which so few would be seen 1 - level of the time."""
    if k >= n:
        return 1.0
    seen = lambda p: sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if seen(mid) > 1 - level else (lo, mid)
    return hi


def rare_loss(usd: list[float], risk: list[float | None]) -> tuple[dict, str]:
    """What a loss of everything that has hardly been seen yet could do to the mean (`OPTIONS["rare_loss"]`): the figures, and why they stand in the way of
    a positive result, or ""."""
    n = len(usd)
    if not n:
        return {}, ""
    unknown = sum(1 for r in risk if r is None)
    if unknown:
        return {"trades_without_a_recorded_largest_loss": unknown}, (f"the largest loss of {unknown} of its {n} trades is not recorded or not limited: a rare large loss that has not come yet cannot be bounded")
    k = sum(1 for u, r in zip(usd, risk) if u <= -OPTIONS["rare_loss_share"] * r)
    out = {"full_losses": k, "trades": n}
    if k >= OPTIONS["rare_loss_seen_enough"]:
        return out, ""
    mean, all_, top = float(np.mean(usd)), float(np.mean(risk)), upper_share(k, n)
    worst = mean - (top - k / n) * (mean + all_)
    out.update(upper_95_share=round(top, 5), mean_at_that_share=round(worst, 4), average_largest_loss=round(all_, 2))
    if mean > 0 >= worst:
        return out, (f"it lost everything it could in {k} of {n} trades, which leaves room for {100 * top:.1f}% of them (upper 95% bound): with that many losses of {_say(all_, 'dollars')} "
                     f"its mean would be {_say(worst, 'dollars')}")
    return out, ""


def _positive(verdict: str) -> bool:
    return verdict.startswith("positive")


def options_validation(v: dict) -> tuple[bool, list[str]]:
    """Whether an options plan passed its validation under `OPTIONS`: its verdict there is a result above zero (after Benjamini-Hochberg over every
    candidate, with enough trades and every counted half-year positive)."""
    s = (v.get("splits") or {}).get("validation")
    if s is None:
        return False, ["not taken to validation"]
    if _positive(s["verdict"]):
        return True, []
    return False, [f"validation: {s['verdict']} ({'; '.join(s['reasons'])})"]


def options_class(e) -> tuple[str, list[str]]:
    """The protocol's class of an options plan from its evidence in dollars (`OPTIONS`), in the order `leaderboard.classify` uses for a share rule. A
    plan has no matched placebo and no benchmark, which a share rule must pass: "Promising but unvalidated" is the highest class it can have."""
    v = e.options
    s = v.get("splits") or {}
    dev, val = s.get("development"), s.get("validation")
    by = f"judged in dollars per one-lot by {OPTIONS['version']}"
    ho = s.get("holdout")
    if ho is not None and ho["against_zero"]["mean"] is not None and ho["against_zero"]["mean"] <= 0 and ho["trades"] >= OPTIONS["min_trades"]["holdout"]:
        return "Rejected", ["holdout has the opposite sign", by]
    if dev is None:
        return "Inconclusive", ["no development evaluation with figures is recorded", by]
    z = dev["against_zero"]
    if z["mean"] is None or z["mean"] <= 0:
        return "Rejected", [f"not positive on development after costs ({_say(z['mean'], 'dollars')} per one-lot)", by]
    if dev["verdict"] == "not audited":
        return "Inconclusive", [*dev["reasons"], by]
    if dev["verdict"] in ("insufficient evidence", MODELED):
        return "Inconclusive", [*([dev["verdict"]] if dev["verdict"] == MODELED else []), *dev["reasons"], by]
    if e.family_p is None or e.family_p >= P.FAMILY_LEVEL:  # before the readings that follow: they carry the same correction (`_adjusted`)
        return "Inconclusive", [f"not significant after the family-wise correction (this configuration's max-statistic adjusted p = {e.family_p})", by]
    if not _positive(dev["verdict"]):
        return "Rejected", [f"{dev['verdict']} on development: {'; '.join(dev['reasons'])}", by]
    why = []
    if dev["verdict"] == "positive, smaller than a meaningful size":
        why.append("smaller than one more round trip of its own costs on development")
    if e.stable is not True:
        why.append("fails the neighbourhood rule" if e.stable is False else "stability not established")
    x2 = dev.get("at_double_slippage")
    if x2 is None:
        why.append("not run at 2x slippage")
    elif x2["mean_usd"] is None or x2["mean_usd"] <= 0:
        why.append("not positive at 2x slippage")
    if val is None:
        why.append("not taken to validation")
    if why:
        return "Exploratory", [*why, by]
    if val["against_zero"]["mean"] is not None and val["against_zero"]["mean"] <= 0:
        return "Rejected", ["validation has the opposite sign", by]
    ok, why_not = options_validation(v)
    return "Promising but unvalidated", [*(why_not or ["passed validation against zero; nothing compares an options plan with a benchmark, so it has no higher class"]), by]


def modeled(row: dict) -> bool:
    """Whether an options evaluation was priced by a model: the plan asks for it, or the engine says that it did (`run_plan` keeps what it used)."""
    said = (row.get("metrics") or {}).get("prices")
    return "modeled" in (((row.get("spec") or {}).get("plan") or {}).get("prices"), said.get("used") if isinstance(said, dict) else said)


def _options_split(registry, dev: dict, split: str, audited: bool | None) -> dict | None:
    row = _first(registry, dev, split)
    if row is None:
        return None
    m = row.get("metrics") or {}
    fig = m.get("figures") or {}
    t = _options_table(registry, row)
    days = registry.sessions_of(row) or []
    at = {d: i for i, d in enumerate(days)}
    net = np.full(len(days), np.nan)
    for d, u in zip(t["date"], t["usd"]):
        if d in at:
            net[at[d]] = u if not np.isfinite(net[at[d]]) else net[at[d]] + u
    pct = [p for p in t["percent"] if p is not None]
    trades = int(m.get("trades") if m.get("trades") is not None else len(t["date"]))
    entered = int(np.isfinite(net).sum())
    costs = _f(fig.get("total_costs"))
    au = _f(fig.get("average_units")) or 1.0
    meaningful = costs / trades / au if costs is not None and trades else None
    halves: dict[str, dict] = {}
    for d, u in zip(days, net):  # by session entered, as the interval and the minimum are
        if np.isfinite(u):
            h = halves.setdefault(half_year(d), {"trades": 0, "sum": 0.0})
            h["trades"] += 1
            h["sum"] += float(u)
    table = {h: {"trades": v["trades"], "mean_usd": round(v["sum"] / v["trades"], 4)} for h, v in sorted(halves.items())}
    counted = {h: v for h, v in table.items() if v["trades"] >= OPTIONS["half_year_min_trades"]}
    positive = [h for h, v in counted.items() if v["mean_usd"] > 0]
    need = OPTIONS["min_trades"][split]
    reasons: list[str] = []
    if entered < need:
        reasons.append(f"the plan entered on {entered} of the {len(days) or 'recorded'} sessions of {split}: one year of option data does not give it the {need} this protocol needs")
    if len(counted) < OPTIONS["half_years_positive"]:
        reasons.append(f"{len(counted)} half-year{'s' if len(counted) != 1 else ''} of {split} with at least {OPTIONS['half_year_min_trades']} trades (needs {OPTIONS['half_years_positive']})")
    elif len(positive) < len(counted):
        reasons.append(f"positive in {len(positive)} of the {len(counted)} half-years with at least {OPTIONS['half_year_min_trades']} trades (every one is needed)")
    p_adj, over, undone = _adjusted(registry, dev, split)
    if undone:
        reasons.append(undone)
    b = LS.bootstrap_mean(net)
    if split == "holdout":
        p_adj = None if b["p_one_sided"] is None else min(1.0, b["p_one_sided"] * len(registry.program_holdouts() | {dev["spec_hash"]}))
    if meaningful is None:
        reasons.append("the record holds no costs for it, so no meaningful size can be said")
    from strata.lab.options import costs_below
    if (low := costs_below((row.get("spec") or {}).get("plan"))):
        reasons.append(f"it was run at costs below the application's standard ({low})")
    rare, room = rare_loss(t["usd"], t["risk"])
    if room:
        reasons.append(room)
    un = m.get("unresolved")
    if un is None:  # an older row: the engine's figures count the exits it had no price for, or nothing does
        stuck = (fig.get("exit_kinds") or {}).get("unavailable")
        un = {"count": stuck, "worst_case_usd": 0.0 if stuck == 0 else None}
        if stuck is None:
            reasons.append("the record does not say whether positions were left without an exit price")
    booked = None
    if un.get("count"):
        s_ = "s" if un["count"] != 1 else ""
        at_loss = [(x.get("date"), _f(x.get("max_loss")), _f(x.get("units")) or 1.0) for x in un.get("positions") or []]
        if len(at_loss) != un["count"] or any(w is None for _, w, _ in at_loss) or any(d not in at for d, _, _ in at_loss):
            reasons.append(f"{un['count']} position{s_} never got an exit price; " + ("their loss could not be bounded" if _f(un.get("worst_case_usd")) is None else
                           "the record does not say on which days, so the plan cannot be judged with their losses in it"))
        else:  # judged again with each of them at the most it could lose, on its own day
            net2 = net.copy()
            for d, w, u in at_loss:
                net2[at[d]] = (net2[at[d]] if np.isfinite(net2[at[d]]) else 0.0) - abs(w) / u
            b2 = LS.bootstrap_mean(net2)
            up = p_adj / b["p_one_sided"] if p_adj is not None and b["p_one_sided"] else 1.0
            booked = compare(net2, boot=b2, meaningful=meaningful, p_adjusted=None if b2["p_one_sided"] is None else min(1.0, b2["p_one_sided"] * up))
            if booked["reading"] != "above zero":
                lo, hi = booked["ci_95"]
                reasons.append(f"{un['count']} position{s_} never got an exit price; had each lost all it could, the mean would be {_say(booked['mean'], 'dollars')} "
                               f"({_say(lo, 'dollars')} to {_say(hi, 'dollars')})")
    out = judge(split, net, None, unit="dollars per one-lot", meaningful=meaningful, audited=audited, min_trades=need, p_adjusted=p_adj,
                benchmark_missing=OPTIONS["benchmark"], extra_reasons=reasons,
                barred=(MODELED, "the plan's option prices are theoretical, worked out by a model from the underlying's price: nobody traded or quoted them, so its result is no result on real prices")
                if modeled(row) else None)
    stress = registry.stress_of({"family": dev["family"], "split": split, "spec_hash": dev["spec_hash"]})
    out.update(evaluation=row["id"], correction=over, p_adjusted=p_adj, half_years=table, sessions=len(days), sessions_entered=entered, positions=trades,
               capital_at_risk_percent={"mean": float(np.mean(pct)), "trades": len(pct)} if pct else {"mean": None, "why": "the record gives no largest loss of a unit for its trades"},
               session_states=m.get("session_states"), unresolved=un, with_unresolved_at_their_loss=booked, rare_loss=rare, per_lot=t["per_lot"], from_=t["source"],
               at_double_slippage={"evaluation": stress["id"], "mean_usd": _f(((stress.get("metrics") or {}).get("figures") or {}).get("average_pnl"))} if stress else None)
    return out


# ----------------------------------------------------------------------------- a pair as one portfolio
def pair_spec(leg_a: dict | None = None, leg_b: dict | None = None) -> dict:
    """Two legs as one strategy: each a clock entry and a clock exit on its own symbol, at the same minutes, without a stop or target of its own (one
    leg stopped would leave the other without its hedge). Raises ValueError with the reason."""
    from strata.lab.strategy import normalise
    if not isinstance(leg_a, dict) or not isinstance(leg_b, dict):
        raise ValueError("a pair has two legs, each a strategy spec")
    legs = [normalise(leg_a), normalise(leg_b)]
    if legs[0]["symbol"] == legs[1]["symbol"]:
        raise ValueError("the legs of a pair are two different symbols")
    for leg in legs:
        if leg["entry"]["type"] != "time":
            raise ValueError("a pair enters both legs at one clock time; an event on one symbol does not happen at the same minute on the other")
        if any(k in leg["exit"] for k in ("stop", "target", "trail")):
            raise ValueError("a pair's legs leave together: a stop or target on one leg would leave the other without its hedge")
    if legs[0]["entry"]["at"] != legs[1]["entry"]["at"] or legs[0]["exit"]["at"] != legs[1]["exit"]["at"]:
        raise ValueError("the legs of a pair enter and leave at the same minutes")
    return {"kind": "pair", "legs": legs, "weights": [0.5, 0.5], "basis": "bp of the gross amount traded, half of it in each leg"}


def _px(data, sym: str) -> np.ndarray:
    b = data.symbols[sym]
    S = len(data)
    last = np.where(b.last_bar >= 0, b.close[np.arange(S), np.maximum(b.last_bar, 0)], np.nan)
    return np.concatenate([np.asarray(b.open, float), last[:, None]], axis=1)


def pair_placebo(px: list[np.ndarray], entry: np.ndarray, exit_: np.ndarray, dirs: list[np.ndarray], costs: list[float], actual: float, draws: int, seed: int = 13) -> dict:
    """The pair's own entry minutes, exit minutes and directions on sessions drawn at random, both legs on the same drawn session."""
    n = entry.size
    if n < 2:
        return {"p": None, "draws": 0}
    rng = np.random.default_rng(seed)
    S = px[0].shape[0]
    means = np.empty(draws)
    for i in range(draws):
        s = rng.choice(S, size=n, replace=n > S)
        tot = np.zeros(n)
        with np.errstate(all="ignore"):
            for p, d, c in zip(px, dirs, costs):
                rel = p[s, exit_] / p[s, entry]
                tot += 0.5 * (d * (rel - 1) * 1e4 - c - c * rel)
        means[i] = np.nanmean(tot)
    means = means[np.isfinite(means)]
    return {"p": float((1 + np.sum(means >= actual)) / (1 + means.size)), "placebo_mean_bp": float(means.mean()), "placebo_95": [float(np.quantile(means, q)) for q in (0.025, 0.975)],
            "draws": int(means.size), "p_rule": LS.P_RULE}


def evaluate_pair(leg_a: dict, leg_b: dict, data, split: str = "development", *, registry, team: str, family: str, role: str = "research", token: str | None = None,
                  full: bool = True, note: str = "") -> dict:
    """Evaluate two legs as one portfolio on one split and record it as ONE evaluation: the registry decides first, as for any rule, and the
    row's vectors are the pair's net and its excess over the pair's average move between the same minutes. Figures are in bp of the gross amount
    traded. A pair held on every session has by construction little left over that benchmark: what it must beat is being held at any time."""
    from strata.lab import strategy as St
    from strata.lab.data import MINUTES
    from strata.lab.registry import code_fingerprint, spec_hash
    s = pair_spec(leg_a, leg_b)
    h = spec_hash(s)
    cand = registry.authorize(split, role, family, h, team, token)
    v, mask = P.view(data, split, role)
    sess = v.dates[mask]
    base = {"team": team, "family": family, "role": role, "split": split, "asset": "underlying", "spec": s, "spec_hash": h, "candidate": (cand or {}).get("candidate"),
            "data_fingerprint": data.fingerprint, "protocol": P.fingerprint(), "code": code_fingerprint(), "note": note, "kind": "single"}
    try:
        for leg in s["legs"]:
            if leg["symbol"] not in v.symbols:
                raise LookupError(f"the lab holds no bars of {leg['symbol']}")
        runs = [St.run(leg, v, mask, _via=St._EVALUATOR) for leg in s["legs"]]
        ex = [r["ex"] for r in runs]
        took = [np.isfinite(r["net"][1.0]) for r in runs]
        both = took[0] & took[1]
        opposite = ex[0]["direction"] == -ex[1]["direction"]
        if (both & ~opposite & mask).any():
            raise ValueError(f"the legs take the same side on {int((both & ~opposite & mask).sum())} sessions: that is a basket, not a pair")
        together = both & (ex[0]["entry_min"] == ex[1]["entry_min"]) & (ex[0]["exit_min"][0] == ex[1]["exit_min"][0]) & (ex[0]["reason"][0] == ex[1]["reason"][0])
        stuck = [r["ex"]["reason"][0] >= St.UNRESOLVED for r in runs]
        open_ = (took[0] | stuck[0]) & (took[1] | stuck[1]) & (stuck[0] | stuck[1]) & mask  # both legs entered, and one of them at least never got an exit price
        apart = (took[0] | took[1]) & ~together & ~open_ & mask
        half = lambda x, y: np.where(together, 0.5 * (x + y), np.nan)
        nets = {k: half(runs[0]["net"][k], runs[1]["net"][k])[mask] for k in P.COST_STRESS}
        exc = half(runs[0]["excess"], runs[1]["excess"])[mask]
        exct = half(runs[0]["excess_trailing"], runs[1]["excess_trailing"])[mask]
        m = St.quick_metrics(nets[1.0], nets[2.0], nets[4.0], nets[1.0], exc, ex[0]["reason"][0][mask], sess, exct)
        m["tape"] = _pair_tape(s["legs"], v, runs, open_, stuck, nets[1.0])
        m["pair"] = {"legs": [f"{l['symbol']} {l['direction']}" for l in s["legs"]], "not_together": int(apart.sum()), "not_together_dates": [str(d) for d in v.dates[apart][:20]],
                     "basis": s["basis"]}
        m["same_every_session"] = round(m["trades"] / max(1, int(mask.sum())), 4)  # both legs always trade between the same two minutes
        if full and m["trades"] > 1:
            m["report"] = LS.report(nets[1.0], exc, sess)
            m["report"]["excess_trailing"] = {**LS.bootstrap_mean(exct, seed=LS.TRAILING_SEED), "basis": "against the average paths of earlier sessions only; `excess` uses the whole split, later sessions included"}
            t = np.isfinite(nets[1.0])
            em = ex[0]["entry_min"][mask][t]
            xm = np.where(ex[0]["reason"][0] == 4, MINUTES, ex[0]["exit_min"][0])[mask][t]
            m["report"]["placebo"] = pair_placebo([_px(v, l["symbol"])[mask] for l in s["legs"]], em, xm, [ex[i]["direction"][mask][t] for i in range(2)],
                                                  [P.COST_BP[l["symbol"]] for l in s["legs"]], float(np.nanmean(nets[1.0])), P.PLACEBO_DRAWS)
        row = registry.record([{**base, "status": "ok", "metrics": m}], np.stack([nets[1.0], exc, exct])[None], dates=[str(d) for d in sess])[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, int(mask.sum())), np.nan), dates=[str(d) for d in sess])
        if split != "development":
            registry.aborted(split, role, family, h, team, (cand or {}).get("candidate"), str(err))
        raise
    return {**row, "sessions": [str(d) for d in sess]}


def _pair_tape(legs: list[dict], v, runs: list[dict], open_: np.ndarray, stuck: list[np.ndarray], net: np.ndarray) -> dict:
    """What the tape did to a pair: each leg's own report (`strategy.tape_report`), and the sessions on which both legs were entered and one never got a usable exit price. They
    are in no mean; at worst each such leg made the worst its own tape allows, both on the same day."""
    from strata.lab import strategy as St
    out: dict[str, Any] = {"unresolved": {"trades": int(open_.sum())}, "legs": [St.tape_report(l, v, r) for l, r in zip(legs, runs)]}
    if open_.any():
        worst = [{b["date"]: b["bp_worst"] for b in St._bounds(l, v, r, np.flatnonzero(open_ & k))} for l, r, k in zip(legs, runs, stuck)]
        at = []
        for i in np.flatnonzero(open_):
            d = str(v.dates[i])
            parts = [w.get(d) if k[i] else float(r["net"][1.0][i]) for w, k, r in zip(worst, stuck, runs)]
            at.append([d, None if any(p is None for p in parts) else round(0.5 * sum(parts), 3)])
        done = net[np.isfinite(net)]
        known = not any(w is None for _, w in at)
        out["unresolved"].update(at_worst=at, dates=[d for d, _ in at][:50], mean_bp_worst=(float(done.sum()) + sum(w for _, w in at)) / (done.size + len(at)) if known else None)
    return out


def pair_with(spec: dict, path: str, value) -> dict:
    """A pair with one parameter changed on both legs at once ("entry.at", "exit.at", "days"): they stay one pair."""
    import copy

    from strata.lab.strategy import _set
    s = copy.deepcopy(spec)
    for leg in s["legs"]:
        _set(leg, path, value)
    return s


def evaluate_pair_grid(leg_a: dict, leg_b: dict, axes: dict[str, list], data, *, registry, team: str, family: str, note: str = "") -> dict:
    """A pair's parameter grid on development: each axis changes both legs together, every combination is recorded as one evaluation, and the grid is
    recorded for the neighbourhood rule (robust.stability)."""
    import itertools
    base = pair_spec(leg_a, leg_b)
    rows, bad = [], []
    for combo in itertools.product(*axes.values()):
        s = base
        for path, value in zip(axes, combo):
            s = pair_with(s, path, value)
        try:
            pair_spec(*s["legs"])
        except (ValueError, KeyError) as e:
            bad.append({"parameters": dict(zip(axes, combo)), "error": str(e)[:300]})
            continue
        rows.append(evaluate_pair(*s["legs"], data, registry=registry, team=team, family=family, full=False, note=note))
    if rows:
        registry.record_grid(family, team, "development", base, axes, [r["id"] for r in rows])
    return {"rows": rows, "invalid": bad}


def pair_of_legs(registry, id_a: str, id_b: str) -> dict:
    """The pair of two recorded legs (an older record kept them as two evaluations), read from their vectors and judged as one: half of the gross amount
    in each, only the sessions both traded. The legs must be a pair by the rules of `pair_spec`, one bought and one sold. Nothing is recorded, so nothing counts how
    many pairs were read this way: it is a reading of old rows, never evidence. A pair to be judged is evaluated as one (`evaluate_pair`)."""
    a, b = registry.get(id_a), registry.get(id_b)
    pair_spec(a.get("spec") or {}, b.get("spec") or {})
    if {(x.get("spec") or {}).get("direction") for x in (a, b)} != {"long", "short"}:
        raise ValueError("a pair read from two rows is one leg bought and one sold: two legs on the same side are two trades, not a pair")
    if registry.provenance(a) != registry.provenance(b) or registry.unit_of(a) != "bp":
        raise LS.Unalignable("the legs are not on the same sessions and data, or are not share rules: they are not one pair")
    na, nb = registry.trade_vector(a), registry.trade_vector(b)
    va, vb = np.asarray(registry.vector(a), float)[1], np.asarray(registry.vector(b), float)[1]
    both = np.isfinite(na) & np.isfinite(nb)
    net, exc = (np.where(both, 0.5 * (x + y), np.nan) for x, y in ((na, nb), (va, vb)))
    m = sum(P.COST_BP.get((r.get("spec") or {}).get("symbol"), 1.0) for r in (a, b))
    from strata.lab.leaderboard import lookahead_of
    legs = [lookahead_of(registry, x)[0] for x in (a, b)]  # a leg without a recorded pass is not audited, and one that failed fails the pair
    r = judge(str(a.get("split")), net, exc if np.isfinite(exc).any() else None, unit="bp of the gross amount traded", meaningful=m, audited=False if False in legs else None if None in legs else True,
              min_trades=MIN_TRADES.get(str(a.get("split")), P.MIN_TRADES), benchmark="the pair's average move between the same minutes over the split's sessions", benchmark_missing="no excess is recorded")
    if _positive(r["verdict"]):
        r.update(verdict="insufficient evidence", reasons=[*r["reasons"], "read from two recorded legs, with no correction for the other pairs that could be read this way: a reading, not evidence"])
    r.update(independent=False)
    return {"legs": [id_a, id_b], "sessions_one_leg_only": int((np.isfinite(na) ^ np.isfinite(nb)).sum()), "evidence_version": VERSION, **r}


def signal_sha(fn) -> str | None:
    """A hash of the program a custom signal is (`registry.program_sha`), which every row of a custom signal carries: a check recorded for one version of it
    is not read as a check of another."""
    from strata.lab.registry import program_sha
    return program_sha(fn)
