"""REAL data (sandbox copy of the market store, read only). How often does the engine's ladder-hole rule (selection._in_hole with
selection._ladder_step) refuse a strike on the stored 0DTE ladders of SPY, QQQ, IWM? The underlying's price is taken as the session's
official close (a proxy for the entry price: this measures the rule's rate, it is not an entry decision)."""
import sys, os
sys.path.insert(0, "<scratch>/code_c2/backend")
import numpy as np, polars as pl
from pathlib import Path
from strata.data.store import MarketStore
from strata.engine.selection import _in_hole, _ladder_step
root = Path(os.environ["STRATA_DATA_DIR"])
cand = [p for p in (root / "market", root) if p.exists()]
st = MarketStore(cand[0])
for sym in ("SPY", "QQQ", "IWM"):
    idx = st.option_bar_index(sym)
    if idx is None or idx.is_empty(): print(sym, "no index"); continue
    oc = {r[0]: float(r[1]) for r in st.official_closes(sym).select("date", "close").iter_rows()}
    z = idx.filter(pl.col("expiration") == pl.col("date"))
    offs = [0.0, 0.5, 1.0, 2.0, 3.0]
    res = {o: [0, 0, 0] for o in offs}  # ok, hole, beyond
    n_sess = 0; steps = {}; hole_examples = []; wide = 0
    for (d, right), g in z.group_by(["date", "right"]):
        s = oc.get(d)
        if s is None: continue
        lk = np.unique(g["strike"].to_numpy().astype(float))
        if lk.size < 2: continue
        n_sess += 1
        step = _ladder_step(lk)
        steps[step] = steps.get(step, 0) + 1
        gaps = np.diff(lk)
        if (gaps > step + 1e-9).any(): wide += 1
        for o in offs:
            want = s * (1 + o / 100) if right == "C" else s * (1 - o / 100)
            if not lk[0] <= want <= lk[-1]: res[o][2] += 1
            else:
                h = _in_hole(lk, want, step)
                if h is None: res[o][0] += 1
                else:
                    res[o][1] += 1
                    if len(hole_examples) < 4: hole_examples.append((str(d), right, round(want, 2), h, step, float(lk[0]), float(lk[-1]), int(lk.size)))
    print(f"{sym}: 0DTE session-sides {n_sess}; usual spacing (median) counts {dict(sorted(steps.items()))}; ladders with some gap wider than the usual spacing: {wide} ({100 * wide / max(n_sess, 1):.1f}%)")
    for o in offs:
        ok, hole, bey = res[o]
        print(f"   {o:g}% out of the money: taken {ok}, refused as IN A GAP {hole} ({100 * hole / max(ok + hole + bey, 1):.2f}%), beyond the stored range {bey} ({100 * bey / max(ok + hole + bey, 1):.2f}%)")
    print("   gap examples (date, right, strike wanted, (below, above), usual spacing, lowest, highest, strikes):", hole_examples)
