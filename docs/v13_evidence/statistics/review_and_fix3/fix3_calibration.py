"""FX-stats calibration harness (w3). SYNTHETIC data only: driftless walks, no real prices. Every figure goes through the
product's own functions (plan.result.figures for a study measure, plan.compare.paired for two backtests), so the same script
measures the frozen copy (PYTHONPATH=code_w1/backend: "before") and the live code ("after").

Part 1 (S1 + S3): outcomes A-D of the review (month's final close above this close; close above last month's final close;
close above its 20-session average; next close above today's open), E/F (close 5 / 10 sessions later above this close).
True rate 50% by symmetry. Selected sessions: an unrelated persistent condition (an independent walk below its own 50-session
average), so the 'range' is over clustered sessions and the test against the other sessions has no real effect to find.
  range missed  = share of histories whose printed 95% range (interval_95) excludes 50 (no range printed: counted apart)
  test rejected = share of histories with against_other_sessions.p_value < 0.05 (no p printed: counted as not rejecting)
Part 2 (S2): two strategies with no real difference, positions held h sessions, entered every session (and every third).
Part 3 (S3 small samples): the smallest samples that get a block range."""
import sys
from datetime import date, timedelta

import numpy as np

from strata.plan import compare as C
from strata.plan import result as R
from strata.plan import schema as S
from strata.plan import stats as ST

AFTER = hasattr(C, "pair_lag")
R_HIST = int(sys.argv[1]) if len(sys.argv) > 1 else 300


def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


MEAS = {
    "A month's final close > close": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "period_close", "unit": "month", "offset": 0}, "op": ">", "right": "close"}},
    "B close > last month's final close": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "month", "offset": -1}}},
    "C close > its 20-session average": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 20, "ending_day": 0}}},
    "D next close > today's open": {"type": "frequency", "outcome": {"type": "compare", "left": "next_close", "op": ">", "right": "open"}},
    "E close 5 later > close": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}},
    "F close 10 later > close": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 10}, "op": ">", "right": "close"}},
}
NODES = {k: S.Study.model_validate({"symbol": "SPY", "where": [], "measure": m}).measure for k, m in MEAS.items()}


def part1(n=2500, R_=R_HIST, seed=11):
    print(f"Part 1: {n} sessions, {R_} histories, 21-session 'months' (SYNTHETIC)  [{'after' if AFTER else 'before'}]")
    for k in MEAS:
        print(f"  horizon {ST.horizon(NODES[k]):3d}  {k}")
    rng = np.random.default_rng(seed)
    days = bdays(n)
    stat = {k: {"miss": 0, "given": 0, "rej": 0, "p": 0} for k in MEAS}
    for _ in range(R_):
        ov = rng.standard_normal(n + 80) * np.sqrt(0.3)
        intr = rng.standard_normal(n + 80) * np.sqrt(0.7)
        op = np.cumsum(ov + np.r_[0, intr[:-1]])
        cl = op + intr
        idx = np.arange(60, 60 + n)
        mon = idx // 21
        end = np.array([cl[(m + 1) * 21 - 1] for m in mon])
        prev_end = np.array([cl[m * 21 - 1] for m in mon])
        ma20 = np.array([cl[i - 19:i + 1].mean() for i in idx])
        outs = {"A": end > cl[idx], "B": cl[idx] > prev_end, "C": cl[idx] > ma20, "D": cl[idx + 1] > op[idx],
                "E": cl[idx + 5] > cl[idx], "F": cl[idx + 10] > cl[idx]}
        keep_all = np.ones(n, bool)
        keep_a = idx % 21 != 20  # the month's last session: its own final close equals its close (not 50%)
        w = np.cumsum(rng.standard_normal(n + 80))
        sel_all = np.array([w[i] < w[i - 49:i + 1].mean() for i in idx])
        for key in MEAS:
            o = outs[key[0]]
            keep = keep_a if key[0] == "A" else keep_all
            o, sel, dd = o[keep], sel_all[keep], [d for d, kk in zip(days, keep) if kk]
            hits = [d for d, s, u in zip(dd, sel, o) if s and u]
            misses = [d for d, s, u in zip(dd, sel, o) if s and not u]
            m = {"type": "frequency", "k": len(hits), "n": len(hits) + len(misses), "percent": 100 * len(hits) / max(1, len(hits) + len(misses)),
                 "hits": hits, "misses": misses, "unknown": [], "baseline": {"k": int(o.sum()), "n": int(o.size)}}
            f = R.figures(m, NODES[key])
            iv = f.get("interval_95")
            if iv:
                stat[key]["given"] += 1
                stat[key]["miss"] += not (iv[0] <= 50 <= iv[1])
            p = (f.get("against_other_sessions") or {}).get("p_value")
            if p is not None:
                stat[key]["p"] += 1
                stat[key]["rej"] += p < 0.05
    for k, s in stat.items():
        miss = f"{100 * s['miss'] / s['given']:.1f}% of {s['given']}" if s["given"] else "no range given"
        print(f"  {k[:36]:36s} range missed 50%: {miss:16s} | test p<0.05: {100 * s['rej'] / R_:.1f}% of {R_} (p given in {s['p']})")


def part2(R_=R_HIST, n=250, seed=5):
    print(f"Part 2: paired comparison, no real difference, {n} sessions, {R_} histories (SYNTHETIC)  [{'after' if AFTER else 'before'}]")
    for h, every in ((1, 1), (5, 1), (10, 1), (5, 3), (21, 1)):
        rng = np.random.default_rng(seed)
        days = bdays(n + h + 1)
        rej = given = ivmiss = chance = 0
        for _ in range(R_):
            c = np.r_[0, np.cumsum(rng.standard_normal(n + h))]
            ent = list(range(0, n, every))
            ta = [{"entry_date": days[i], "exit_date": days[i + h], "exit_time": days[i + h], "pnl": float(c[i + h] - c[i])} for i in ent]
            tb = [{"entry_date": t["entry_date"], "exit_date": t["exit_date"], "exit_time": t["exit_time"],
                   "pnl": 0.5 * t["pnl"] + float(rng.standard_normal() * 0.05)} for t in ta]
            a = {t["entry_date"]: t["pnl"] for t in ta}
            b = {t["entry_date"]: t["pnl"] for t in tb}
            pr = C.paired(a, b, lag=C.pair_lag(ta, tb)) if AFTER else C.paired(a, b)
            if pr["p_value"] is not None:
                given += 1
                rej += pr["p_value"] < 0.05
            if pr["interval_95"]:
                ivmiss += not (pr["interval_95"][0] <= 0 <= pr["interval_95"][1])
            chance += "unlikely to be chance alone" in pr["verdict"]
        lag = C.pair_lag(ta, tb) if AFTER else "-"
        print(f"  hold {h:2d}, entry every {every}: lag {lag}; p<0.05 in {100 * rej / R_:.1f}% (p given in {given}); range missed 0 in "
              f"{100 * ivmiss / R_:.1f}%; verdict 'unlikely to be chance alone' in {100 * chance / R_:.1f}%  (nominal 5%)")


def part3(R_=R_HIST, seed=3):
    print(f"Part 3: block range at small samples and a persistent condition, {R_} histories (SYNTHETIC)  [{'after' if AFTER else 'before'}]")
    for n, span, cond in ((2500, 2, "all"), (2500, 5, "all"), (2500, 21, "all"), (2500, 10, "below_ma50"), (180, 5, "all"), (360, 10, "all"),
                          (60, 5, "all"), (120, 10, "all"), (300, 21, "all"), (900, 21, "all")):
        rng = np.random.default_rng(seed)
        days = bdays(n + span)
        miss = given = missm = 0
        for _ in range(R_):
            c = np.cumsum(rng.standard_normal(n + span + 60))
            idx = np.arange(60, 60 + n)
            if cond == "below_ma50":
                ma = np.convolve(c, np.ones(50) / 50, "valid")
                idx = idx[np.array([c[i] < ma[i - 49] for i in idx])]
            ch = c[idx + span] - c[idx]
            d = [days[i - 60] for i in idx]
            hits = [x for x, y in zip(d, ch) if y > 0]
            mis = [x for x, y in zip(d, ch) if y <= 0]
            out = ST.allow_for_overlap({"type": "frequency", "interval_95": [0, 100]}, {"hits": hits, "misses": mis}, span)
            iv = out.get("interval_95")
            if iv is None:
                continue
            given += 1
            miss += not (iv[0] <= 50 <= iv[1])
            o2 = ST.allow_for_overlap({"type": "statistics"}, {"values": list(zip(d, ch.tolist()))}, span)
            iv2 = o2.get("mean_interval_95")
            missm += bool(iv2) and not (iv2[0] <= 0 <= iv2[1])
        print(f"  n={n:5d} span={span:2d} {cond:10s}: range given in {given}/{R_}; share range missed 50%: "
              f"{(100 * miss / given if given else float('nan')):.1f}%; mean range missed 0: {(100 * missm / given if given else float('nan')):.1f}%")


if __name__ == "__main__":
    which = sys.argv[2] if len(sys.argv) > 2 else "123"
    if "1" in which:
        part1()
    if "2" in which:
        part2()
    if "3" in which:
        part3()
