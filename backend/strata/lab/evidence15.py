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
Benjamini-Hochberg over every candidate, the holdout after Bonferroni over every strategy whose holdout was evaluated; development is never independent
evidence, because the configuration was chosen on it. Every resampled p-value is (1+k)/(1+n) (`stats.P_RULE`).

Options plans have their own protocol (`OPTIONS`), fixed on 2026-12-24 before any options result was judged by it: dollars per one-lot and percent of
the capital at risk, half-years instead of years, their own minimum numbers of trades, and "insufficient evidence" when one year of option data cannot
meet them. No benchmark is recorded for them, so the most they can show is a result above zero.

A pair of two symbols is one strategy with one budget (`evaluate_pair`): both legs entered and left at the same minutes, half of the gross amount in
each, its own costs on both legs, its benchmark the pair's average move between the same minutes, and one evaluation in its family. A session where only one leg could
be traded, or the legs were not at the same minutes, is counted and is not a pair trade.
"""
from __future__ import annotations

import hashlib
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
    "version": "options-15", "fixed": "2026-12-24",
    "units": "net dollars per one-lot of the plan (one unit of its legs) for each session it entered, and percent of the capital at risk (the most one unit can lose)",
    "min_trades": {"development": 100, "validation": 50, "holdout": 30},
    "half_year_min_trades": 15, "half_years_positive": 2,
    "meaningful_size": "the plan's own average costs of a one-lot trade, paid once more",
    "benchmark": "none is recorded for an options plan: its result is compared with zero only, and never called drift-adjusted"}

# from the weakest to the strongest
VERDICTS = ("failed a look-ahead check", "not audited", "negative", "no gain of a meaningful size", "insufficient evidence", "not distinguishable from zero",
            "positive, not better than the benchmark", "positive, smaller than a meaningful size", "positive against zero; no benchmark recorded",
            "positive on development only", "positive on validation; holdout not evaluated", "positive net value")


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
          benchmark: str = "", benchmark_missing: str = "", extra_reasons: list[str] | None = None) -> dict:
    """One split's verdict and every figure it rests on. `net`, `excess`: per-session values, NaN where no trade; `excess` None when no benchmark is
    recorded (`benchmark_missing` says why)."""
    boots = boots or {}
    zero = compare(net, boot=boots.get("net"), meaningful=meaningful, p_adjusted=p_adjusted)
    bench = None if excess is None else compare(excess, boot=boots.get("excess"), seed=8, meaningful=meaningful)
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
    if why:
        return {**out, "verdict": "insufficient evidence", "reasons": why}
    if not size["estimate_reaches_it"]:
        return {**out, "verdict": "positive, smaller than a meaningful size", "reasons": [f"{say}: above zero, but below {_say(meaningful, unit)}"]}
    if bench is None:
        return {**out, "verdict": "positive against zero; no benchmark recorded", "reasons": [f"{say}; {benchmark_missing}"]}
    if bench["reading"] != "above zero":
        b = bench
        return {**out, "verdict": "positive, not better than the benchmark",
                "reasons": [f"{say}; against its benchmark {_say(b['mean'], unit)} ({_say(b['ci_95'][0], unit)} to {_say(b['ci_95'][1], unit)}, one-sided p {_p(b['p_one_sided'])})"]}
    if split == "development":
        return {**out, "verdict": "positive on development only", "reasons": [f"{say}: it was chosen on these sessions, which is not independent evidence"]}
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


def _adjusted(registry, dev: dict, split: str) -> tuple[float | None, str]:
    """The split's p after its correction for everything tried beside it, and what the correction was over."""
    if split == "validation":
        c = registry.candidate_of(dev["family"], dev["spec_hash"])
        bh = LS.validation_bh(registry).get((c or {}).get("candidate"), {}) if c else {}
        return bh.get("p_bh"), f"Benjamini-Hochberg over {bh.get('candidates_in_adjustment', 0)} candidates"
    if split == "holdout":
        n = max(1, len(registry.holdout_specs()))
        return None, f"Bonferroni over {n} strateg{'y' if n == 1 else 'ies'} whose holdout was evaluated"
    return None, "none: this configuration was chosen on development (its family-wise p is the class's)"


def _boots(row: dict) -> dict:
    rep = (row.get("metrics") or {}).get("report") or {}
    return {k: rep[k] for k in ("net", "excess") if isinstance(rep.get(k), dict)}


def verdict(registry, dev_id: str, matched: dict | None = None) -> dict:
    """Evidence version 15 of a configuration: every split it was evaluated on, and the verdict on the most independent of them. Reads the registry only.
    `matched`: {"name": words, "excess": {split: [sessions] of each trade's net less its matched control's}}, a benchmark closer to the rule than the
    stored one (a control entered by the same policy); it takes the stored one's place on the splits it covers."""
    from strata.lab.leaderboard import lookahead_of
    from strata.lab.registry import code_fingerprint, unit_of
    dev = registry.get(dev_id)
    audited, basis = lookahead_of(registry, dev)
    out: dict[str, Any] = {"evidence_version": VERSION, "p_rule": LS.P_RULE, "bootstrap": {"draws": P.BOOT_DRAWS, "mean_block": P.BOOT_MEAN_BLOCK, "unit": "session"}, "code": code_fingerprint(),
                           "family": dev.get("family"), "spec_hash": dev.get("spec_hash"), "look_ahead": {"passed": audited, "basis": basis}, "splits": {}}
    if unit_of(dev) == "usd":
        out["protocol"] = OPTIONS["version"]
        out["splits"] = {s: r for s in ("development", "validation", "holdout") if (r := _options_split(registry, dev, s, audited)) is not None}
    else:
        out["protocol"] = f"shares-{VERSION}"
        m, why = _meaningful(dev.get("spec") or {})
        out["meaningful_size"] = {"bp": m, "why": why}
        for s in ("development", "validation", "holdout"):
            row = _first(registry, dev, s)
            if row is None:
                continue
            p_adj, over = _adjusted(registry, dev, s)
            net = registry.trade_vector(row)
            exc, missing = _excess(registry, row, net)
            boots, bench = _boots(row), "the symbol's average move between the same two minutes over the split's sessions, times the direction"
            if s in ((matched or {}).get("excess") or {}):
                exc, bench = np.asarray(matched["excess"][s], float), str(matched.get("name") or "a matched control")
                if exc.shape != net.shape or not np.array_equal(np.isfinite(exc), np.isfinite(net)):
                    raise ValueError(f"the matched control's excess on {s} is not one value for each of the rule's trades")
                boots.pop("excess", None)
            if s == "holdout":
                b = boots.get("net") or LS.bootstrap_mean(net)
                boots["net"] = b
                p_adj = None if b.get("p_one_sided") is None else min(1.0, b["p_one_sided"] * max(1, len(registry.holdout_specs())))
            r = judge(s, net, exc, unit="bp of the amount traded", meaningful=m, audited=audited, min_trades=MIN_TRADES[s], boots=boots, p_adjusted=p_adj,
                      benchmark=bench if exc is not None else "", benchmark_missing=missing)
            r.update(evaluation=row["id"], correction=over, p_adjusted=p_adj)
            out["splits"][s] = r
    best = next((s for s in SPLIT_ORDER if s in out["splits"]), None)
    out["basis"] = best
    out["verdict"] = out["splits"][best]["verdict"] if best else "insufficient evidence"
    out["reasons"] = out["splits"][best]["reasons"] if best else ["no evaluation with figures is recorded"]
    if out["verdict"] == "positive net value":  # said of the whole record only when each split later than development says it
        val = (out["splits"].get("validation") or {}).get("verdict")
        if best == "validation":
            out["verdict"] = "positive on validation; holdout not evaluated"
        elif val != "positive net value":
            out["verdict"] = "insufficient evidence"
            out["reasons"] = [*out["reasons"], f"but validation says {val or 'nothing: it was not evaluated'}: one split of the two is not enough"]
    if best in ("holdout", "validation") and "development" in out["splits"]:
        d = out["splits"]["development"]["against_zero"]["mean"]
        x = out["splits"][best]["against_zero"]["mean"]
        if d is not None and x is not None and d * x < 0:
            out["reasons"] = [*out["reasons"], f"the opposite sign of development ({_say(d, out['splits'][best]['unit'])})"]
    return out


def _meaningful(spec: dict) -> tuple[float, str]:
    if spec.get("kind") == "pair":
        c = sum(P.COST_BP.get(l.get("symbol"), 1.0) for l in spec.get("legs") or [])
        return c, "one more round trip of the protocol's costs on both legs, in bp of the gross amount traded"
    sym = spec.get("symbol")
    return MEANINGFUL_BP.get(sym, 2.0), f"one more round trip of the protocol's costs of {sym}"


def _excess(registry, row: dict, net: np.ndarray) -> tuple[np.ndarray | None, str]:
    """The paired excess over the benchmark of a share row, or why there is none: a second vector that repeats the first is not a benchmark."""
    v = np.asarray(registry.vector(row), float)
    if v.shape[0] < 2 or not np.isfinite(v[1]).any():
        return None, "no comparison with a benchmark is recorded for it"
    t = np.isfinite(net)
    if t.any() and np.array_equal(np.nan_to_num(v[1][t]), np.nan_to_num(net[t])):
        return None, "its second vector repeats its net result: no comparison with a benchmark is recorded"
    return np.where(t, v[1], np.nan), ""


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
        return {"date": list(t["date"]), "usd": [float(p) / u for p, u in zip(t["pnl"], units)],
                "percent": [100 * float(p) / r if r and r > 0 else None for p, r in zip(t["pnl"], risk)], "per_lot": True, "source": "trade table"}
    days = registry.sessions_of(row)
    v = registry.trade_vector(row)
    if days is None:
        return {"date": [], "usd": [], "percent": [], "per_lot": False, "source": "the row names no sessions"}
    au = _f((m.get("figures") or {}).get("average_units"))
    k = [i for i in range(len(v)) if np.isfinite(v[i])]
    how = "one unit a trade" if au == 1.0 else f"divided by its average size of {au:g} units" if au else "its size is not recorded: the dollars are of the plan as run"
    return {"date": [days[i] for i in k], "usd": [float(v[i]) / (au or 1.0) for i in k], "percent": [None] * len(k), "per_lot": au == 1.0 if au else None,
            "source": f"the session totals of an older row ({how})"}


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
    if dev is None:
        return "Inconclusive", ["no development evaluation with figures is recorded", by]
    z = dev["against_zero"]
    if z["mean"] is None or z["mean"] <= 0:
        return "Rejected", [f"not positive on development after costs ({_say(z['mean'], 'dollars')} per one-lot)", by]
    if dev["verdict"] == "not audited":
        return "Inconclusive", [*dev["reasons"], by]
    if dev["verdict"] == "insufficient evidence":
        return "Inconclusive", [*dev["reasons"], by]
    if not _positive(dev["verdict"]):
        return "Rejected", [f"{dev['verdict']} on development: {'; '.join(dev['reasons'])}", by]
    if e.family_p is None or e.family_p >= P.FAMILY_LEVEL:
        return "Inconclusive", [f"not significant after the family-wise correction (this configuration's max-statistic adjusted p = {e.family_p})", by]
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
    ho = s.get("holdout")
    if ho is not None and ho["against_zero"]["mean"] is not None and ho["against_zero"]["mean"] <= 0 and ho["trades"] >= OPTIONS["min_trades"]["holdout"]:
        return "Rejected", ["holdout has the opposite sign", by]
    return "Promising but unvalidated", [*(why_not or ["passed validation against zero; nothing compares an options plan with a benchmark, so it has no higher class"]), by]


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
    un = m.get("unresolved")
    if un is None:  # an older row: the engine's figures count the exits it had no price for, or nothing does
        stuck = (fig.get("exit_kinds") or {}).get("unavailable")
        un = {"count": stuck, "worst_case_usd": 0.0 if stuck == 0 else None}
        if stuck is None:
            reasons.append("the record does not say whether positions were left without an exit price")
    if un.get("count"):
        worst = _f(un.get("worst_case_usd"))
        total = float(np.nansum(net)) * au
        if worst is None or total + worst <= 0:
            reasons.append(f"{un['count']} position{'s' if un['count'] != 1 else ''} never got an exit price; "
                           + ("their loss could not be bounded" if worst is None else f"had each lost all it could, the total would be {_say(total + worst, 'dollars')}"))
    p_adj, over = _adjusted(registry, dev, split)
    if split == "holdout":
        b = LS.bootstrap_mean(net)
        p_adj = None if b["p_one_sided"] is None else min(1.0, b["p_one_sided"] * max(1, len(registry.holdout_specs())))
    if meaningful is None:
        reasons.append("the record holds no costs for it, so no meaningful size can be said")
    out = judge(split, net, None, unit="dollars per one-lot", meaningful=meaningful, audited=audited, min_trades=need, p_adjusted=p_adj,
                benchmark_missing=OPTIONS["benchmark"], extra_reasons=reasons)
    stress = next((r for r in registry.rows(family=dev["family"], split=split) if r.get("variant_of") == dev["spec_hash"] and r.get("status") == "ok"), None)
    out.update(evaluation=row["id"], correction=over, p_adjusted=p_adj, half_years=table, sessions=len(days), sessions_entered=entered, positions=trades,
               capital_at_risk_percent={"mean": float(np.mean(pct)), "trades": len(pct)} if pct else {"mean": None, "why": "the record gives no largest loss of a unit for its trades"},
               session_states=m.get("session_states"), unresolved=un, per_lot=t["per_lot"], from_=t["source"],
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
        apart = (took[0] | took[1]) & ~together & mask
        half = lambda x, y: np.where(together, 0.5 * (x + y), np.nan)
        nets = {k: half(runs[0]["net"][k], runs[1]["net"][k])[mask] for k in P.COST_STRESS}
        exc = half(runs[0]["excess"], runs[1]["excess"])[mask]
        m = St.quick_metrics(nets[1.0], nets[2.0], nets[4.0], nets[1.0], exc, ex[0]["reason"][0][mask], sess)
        m["pair"] = {"legs": [f"{l['symbol']} {l['direction']}" for l in s["legs"]], "not_together": int(apart.sum()), "not_together_dates": [str(d) for d in v.dates[apart][:20]],
                     "basis": s["basis"]}
        if full and m["trades"] > 1:
            m["report"] = LS.report(nets[1.0], exc, sess)
            t = np.isfinite(nets[1.0])
            em = ex[0]["entry_min"][mask][t]
            xm = np.where(ex[0]["reason"][0] == 4, MINUTES, ex[0]["exit_min"][0])[mask][t]
            m["report"]["placebo"] = pair_placebo([_px(v, l["symbol"])[mask] for l in s["legs"]], em, xm, [ex[i]["direction"][mask][t] for i in range(2)],
                                                  [P.COST_BP[l["symbol"]] for l in s["legs"]], float(np.nanmean(nets[1.0])), P.PLACEBO_DRAWS)
        row = registry.record([{**base, "status": "ok", "metrics": m}], np.stack([nets[1.0], exc])[None], dates=[str(d) for d in sess])[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, int(mask.sum())), np.nan))
        if split != "development":
            registry.aborted(split, role, family, h, team, (cand or {}).get("candidate"), str(err))
        raise
    return {**row, "sessions": [str(d) for d in sess]}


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
    in each, only the sessions both traded. Nothing is recorded; the two rows stay two trials of the record that made them."""
    a, b = registry.get(id_a), registry.get(id_b)
    if registry.provenance(a) != registry.provenance(b) or registry.unit_of(a) != "bp":
        raise LS.Unalignable("the legs are not on the same sessions and data, or are not share rules: they are not one pair")
    na, nb = registry.trade_vector(a), registry.trade_vector(b)
    va, vb = np.asarray(registry.vector(a), float)[1], np.asarray(registry.vector(b), float)[1]
    both = np.isfinite(na) & np.isfinite(nb)
    net, exc = (np.where(both, 0.5 * (x + y), np.nan) for x, y in ((na, nb), (va, vb)))
    m = sum(P.COST_BP.get((r.get("spec") or {}).get("symbol"), 1.0) for r in (a, b))
    r = judge(str(a.get("split")), net, exc if np.isfinite(exc).any() else None, unit="bp of the gross amount traded", meaningful=m, audited=None if any(
        (x.get("spec") or {}).get("entry", {}).get("type") == "custom" and not (x.get("lookahead_check") or {}).get("passed") for x in (a, b)) else True,
              min_trades=MIN_TRADES.get(str(a.get("split")), P.MIN_TRADES), benchmark="the pair's average move between the same minutes over the split's sessions", benchmark_missing="no excess is recorded")
    return {"legs": [id_a, id_b], "sessions_one_leg_only": int((np.isfinite(na) ^ np.isfinite(nb)).sum()), "evidence_version": VERSION, **r}


def signal_sha(fn) -> str | None:
    """A hash of a custom signal's source, so that a check recorded for one version of it is not read as a check of another."""
    import inspect
    try:
        return hashlib.sha256(inspect.getsource(fn).encode()).hexdigest()[:16]
    except (OSError, TypeError):
        return None
