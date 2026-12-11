"""Outcomes that neighbouring sessions share but plan.stats.horizon() does not see (it reads only `day`/`ending_day` keys).
Part 1: horizon() of validated plan measures. Part 2 (SYNTHETIC driftless walk, true rate 50%): how often the Wilson '95% range'
that the product then prints misses 50%, and how often its z-test against the other sessions says p < 0.05 for a no-effect condition.
Part 3 (REAL SPY data, sandbox): what run_study returns for such a measure."""
import os, sys, numpy as np
from strata.plan import stats as ST, schema as S
M = {
 "A close above the month's final close... (close < period_close month 0)": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "period_close", "unit": "month", "offset": 0}, "op": ">", "right": "close"}},
 "B close above last month's final close (period_close month -1)": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "month", "offset": -1}}},
 "C close above its own 20-session average (rolling, ending_day 0)": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 20, "ending_day": 0}}},
 "D next close above today's OPEN (open day 0 -> close day 1)": {"type": "frequency", "outcome": {"type": "compare", "left": "next_close", "op": ">", "right": "open"}},
 "E close 5 sessions later above close (the case the fix covers)": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}},
}
plans = {}
for k, m in M.items():
    p = S.Study.model_validate({"symbol": "SPY", "where": [], "measure": m})
    plans[k] = p
    print(f"horizon = {ST.horizon(p.measure)}   {k}")

print("\nSYNTHETIC null (driftless walk, 2,500 sessions, 21-session 'months', intraday 70% of a session's variance), 400 histories")
rng = np.random.default_rng(11); R = 400; n = 2500
miss = {k: 0 for k in "ABCD"}; rej = {k: 0 for k in "ABCD"}
for _ in range(R):
    ov = rng.standard_normal(n + 60) * np.sqrt(0.3); intr = rng.standard_normal(n + 60) * np.sqrt(0.7)
    op = np.cumsum(ov + np.r_[0, intr[:-1]]); cl = op + intr      # open_t = close_{t-1} + overnight_t ; close_t = open_t + intraday_t
    idx = np.arange(40, 40 + n); mon = idx // 21
    end = np.array([cl[(m + 1) * 21 - 1] for m in mon]); prev_end = np.array([cl[m * 21 - 1] for m in mon])
    ma20 = np.array([cl[i - 19:i + 1].mean() for i in idx])
    out = {"A": (end > cl[idx])[idx % 21 != 20], "B": cl[idx] > prev_end, "C": cl[idx] > ma20, "D": cl[idx + 1] > op[idx]}
    # a no-effect condition for the z-test: an unrelated, persistent state (an independent walk below its own 50-session average)
    w = np.cumsum(rng.standard_normal(n + 60)); sel_all = np.array([w[i] < w[i - 49:i + 1].mean() for i in idx])
    for k, o in out.items():
        sel = sel_all[idx % 21 != 20] if k == "A" else sel_all
        lo, hi = ST.wilson(int(o.sum()), len(o))
        truth = 50.0
        miss[k] += (lo > truth or hi < truth)
        tp = ST.two_proportions(int(o[sel].sum()), int(sel.sum()), int(o[~sel].sum()), int((~sel).sum()))
        rej[k] += bool(tp and tp["p_value"] is not None and tp["p_value"] < 0.05)
for k in "ABCD":
    print(f"  {k}: Wilson 95% range misses the true 50%: {100*miss[k]/R:.1f}%   z-test p<0.05 for an unrelated condition: {100*rej[k]/R:.1f}%   (nominal 5%)")

if os.environ.get("STRATA_DATA_DIR", "").startswith("/private/tmp/"):
    from strata.data.store import MarketStore
    from strata.plan import result
    st = MarketStore()
    print("\nREAL SPY (sandbox), where: previous close below its 50-session average")
    cond = {"type": "compare", "left": "prev_close", "op": "<", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 50, "ending_day": -1}}
    for k, m in M.items():
        r = result.run_study(S.Study.model_validate({"symbol": "SPY", "where": [cond], "measure": m}), st)
        f = (r.get("figures") or r.get("unconfirmed") or {})
        f = f.get("measure", f) if isinstance(f, dict) else f
        o = f.get("against_other_sessions") or {}
        print(f"  {k[:1]} status={r.get('status')} k/n={f.get('k')}/{f.get('n')} percent={f.get('percent')} interval_95={f.get('interval_95')} interval_method={'block' if f.get('interval_method') else None} p_value={o.get('p_value')} withheld={'yes' if o.get('p_value_withheld') else 'no'}")
