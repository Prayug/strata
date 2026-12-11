"""Which stored V12 backtests have trades that overlap in time or share a session, so that the stored p-value and 95% range
(a t-test that treats every trade as an independent draw) rest on an assumption the trades do not meet?
Reads a SNAPSHOT of the library (sandbox copy; read-only use). For each confirmed backtest: trades, sessions with more than
one trade, the share of trades open while another is open, the stored p-value, and two p-values that allow for it:
  by session   a t-test on the profit summed by entry session (trades of one session are one observation)
  HAC          Newey-West on those session sums with as many lags as the longest hold in sessions"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats as st

D = Path(sys.argv[1])
rows = []
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    try:
        r = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        continue
    if r.get("kind") != "backtest" or r.get("status") != "confirmed":
        continue
    ts = [t for t in r.get("_trades") or [] if t.get("pnl") is not None]
    if len(ts) < 3:
        continue
    f = r.get("figures") or {}
    by: dict = {}
    for t in ts:
        by.setdefault(t["entry_date"], []).append(float(t["pnl"]))
    multi = sum(1 for v in by.values() if len(v) > 1)
    iv = sorted((float(t["entry_ts"]), float(t["exit_ts"])) for t in ts if t.get("entry_ts") and t.get("exit_ts"))
    over = 0
    for i, (a, b) in enumerate(iv):
        if (i > 0 and iv[i - 1][1] > a) or (i + 1 < len(iv) and iv[i + 1][0] < b):
            over += 1
    days = sorted(by)
    x = np.array([sum(by[d]) for d in days])
    hold = max((int(round((b - a) / 86400)) for a, b in iv), default=0)
    p_sess = float(st.ttest_1samp(x, 0).pvalue) if len(x) > 2 and x.std() > 0 else None
    L = min(max(hold, 0), len(x) - 1)
    dm = x - x.mean()
    s = float(dm @ dm) / len(x) + sum(2 * (1 - k / (L + 1)) * float(dm[k:] @ dm[:-k]) / len(x) for k in range(1, L + 1))
    p_hac = float(2 * st.t.sf(abs(x.mean()) / math.sqrt(max(s, 1e-300) / len(x)), len(x) - 1)) if len(x) > 2 and s > 0 else None
    rows.append((p.stem, len(ts), len(days), multi, over, hold, f.get("p_value"), p_sess, p_hac))

print(f"confirmed stored backtests with 3 or more trades: {len(rows)}")
aff = [r for r in rows if r[3] or r[4]]
print(f"with sessions holding more than one trade, or trades open while another is open: {len(aff)}")
print("  id            trades sessions multi-trade-sessions overlapping longest-hold-days stored-p   by-session-p   HAC-p")
for rid, n, nd, multi, over, hold, p0, p1, p2 in sorted(aff, key=lambda r: -(r[3] + r[4]))[:25]:
    fmt = lambda v: "   n/a " if v is None else f"{v:7.4f}"  # noqa: E731
    flip = "  <- stored p < 0.05, not once sessions are the unit" if (p0 is not None and p0 < 0.05 and ((p1 is not None and p1 >= 0.05) or (p2 is not None and p2 >= 0.05))) else ""
    print(f"  {rid}  {n:6d} {nd:8d} {multi:20d} {over:11d} {hold:17d}   {fmt(p0)}       {fmt(p1)}   {fmt(p2)}{flip}")
