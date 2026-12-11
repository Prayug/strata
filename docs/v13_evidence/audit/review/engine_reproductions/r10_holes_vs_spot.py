"""REAL data (sandbox). On how many sessions did the underlying trade INSIDE a hole of the stored 0DTE ladder (a gap between two
consecutive stored strikes wider than the usual spacing), so that 'the listed strike nearest the money' is not the strike nearest
the money the exchange listed? Minute bars, regular session only."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
from strata.core import calendar as cal
st = MarketStore()
for sym in ("SPY", "QQQ", "IWM"):
    idx = st.option_bar_index(sym, dataset=st.option_dataset(sym, "trade", None))
    zero = idx.filter(pl.col("expiration") == pl.col("date"))
    hit, tot, ex = 0, 0, []
    for (d, r), g in zero.group_by(["date", "right"]):
        k = np.sort(np.unique(g["strike"].to_numpy()))
        if len(k) < 3: continue
        tot += 1
        sp = float(np.median(np.diff(k)))
        holes = [(float(a), float(b)) for a, b in zip(k[:-1], k[1:]) if b - a > sp + 1e-9]
        if not holes: continue
        m = st.read_minutes(sym, d, d)
        if m is None or m.is_empty(): continue
        from datetime import timezone as _tz; o, c = (x.astimezone(_tz.utc) for x in cal.session_bounds(d))
        m = m.filter((pl.col("ts") >= o) & (pl.col("ts") < c))
        lo, hi = float(m["low"].min()), float(m["high"].max())
        # inside a hole and further than half the usual spacing from both stored strikes: the nearest stored strike is not the nearest listed one
        inside = [(a, b) for a, b in holes if lo < b - sp / 2 and hi > a + sp / 2]
        if inside:
            cl = m["close"].to_numpy()
            n = int(sum(((cl > a + sp / 2) & (cl < b - sp / 2)).sum() for a, b in inside))
            if n:
                hit += 1; ex.append((d.isoformat(), r, inside[:2], round(lo, 2), round(hi, 2), n))
    print(f"{sym}: {hit} of {tot} (session, right) 0DTE ladders had the underlying more than half a spacing inside a hole for at least one minute")
    for e in sorted(ex)[-8:]: print("    date, right, hole(s), session low, high, minutes inside:", e)
