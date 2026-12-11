"""SYNTHETIC null: a driftless symmetric walk. Outcome: close `span` sessions later is higher (true rate exactly 50%).
How often does the block-resampled '95% range' (plan.stats.allow_for_overlap) miss 50%? Also the mean change (true mean 0)."""
import sys, numpy as np
from datetime import date, timedelta
from strata.plan import stats as S

def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d.isoformat())
        d += timedelta(days=1)
    return out

def run(n, span, reps, cond="all", seed=3):
    rng = np.random.default_rng(seed)
    days = bdays(n + span)
    miss = missm = wh = 0; blocks = set(); wil = 0
    for _ in range(reps):
        r = rng.standard_normal(n + span + 60)
        c = np.cumsum(r)
        idx = np.arange(60, 60 + n)
        if cond == "below_ma50":   # a persistent condition: close below its 50-session average
            ma = np.convolve(c, np.ones(50) / 50, "valid")  # ma[i] = mean c[i..i+49]
            sel = np.array([c[i] < ma[i - 49] for i in idx])
            idx = idx[sel]
        ch = c[idx + span] - c[idx]
        d = [days[i - 60] for i in idx]
        hits = [dd for dd, x in zip(d, ch) if x > 0]; misses = [dd for dd, x in zip(d, ch) if x <= 0]
        k, m = len(hits), len(d)
        w = S.wilson(k, m)
        if w and (w[0] > 50 or w[1] < 50): wil += 1
        out = S.allow_for_overlap({"type": "frequency", "interval_95": list(w)}, {"hits": hits, "misses": misses}, span)
        iv = out.get("interval_95")
        if iv is None: wh += 1; continue
        blocks.add(out.get("interval_method", "(none)").split("(")[1].split(")")[0])
        if iv[0] > 50 or iv[1] < 50: miss += 1
        o2 = S.allow_for_overlap({"type": "statistics"}, {"values": list(zip(d, ch.tolist()))}, span)
        iv2 = o2.get("mean_interval_95")
        if iv2 and (iv2[0] > 0 or iv2[1] < 0): missm += 1
    done = reps - wh
    print(f"n={n:5d} span={span:2d} cond={cond:10s} blocks~{sorted(blocks)[:1]} withheld={wh}  block range misses 50%: {miss}/{done} = {100*miss/max(done,1):.1f}% | mean range misses 0: {100*missm/max(done,1):.1f}% | (old Wilson: {100*wil/reps:.1f}%)  nominal 5%", flush=True)

if __name__ == "__main__":
    R = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    run(2500, 1, 200)   # control: below OVERLAP_SPAN nothing changes
    for span in (2, 5, 10, 21):
        run(2500, span, R)
    run(2500, 5, R, cond="below_ma50")
    run(2500, 10, R, cond="below_ma50")
    run(60, 5, R)       # 12 one-week blocks: the smallest sample that is given a range
    run(120, 10, R)     # 12 two-week blocks
    run(300, 21, R)     # 12 five-week blocks
