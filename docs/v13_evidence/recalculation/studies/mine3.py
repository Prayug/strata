"""Q22 (reference, written before the Strata plan): after a 2% down day in a high-volatility environment.
High volatility: VIX close (cboe daily record) on the PREVIOUS SPY session's date > 25 (what was known before the open).
Outcome: close > previous close. Sessions 2016-01-04..2026-12-10. A session whose previous SPY date has no VIX row: no value."""
import json, numpy as np, pandas as pd
D = "<scratch>/sandbox/recompute-studies/market/datasets"
d = pd.read_parquet(f"{D}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"); d["date"] = pd.to_datetime(d.date); d = d.sort_values("date").reset_index(drop=True)
v = pd.read_parquet(f"{D}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"); print(v.columns.tolist(), v.tail(2).to_dict("records"))
v["date"] = pd.to_datetime(v["date"]); vix = v.set_index("date")["close"].round(4)
c = d.close.round(4); d["ret"] = (c / c.shift(1) - 1) * 100; d["prev_ret"] = d.ret.shift(1); d["prev_date"] = d.date.shift(1)
d["vix_prev"] = d.prev_date.map(vix)
P = d[(d.date >= "2016-01-04") & (d.date <= "2026-12-10")]
hv = P[np.round(P.vix_prev, 6) > 25]; sel = hv[np.round(hv.prev_ret, 6) <= -2]
noval = P[P.vix_prev.isna()]
out = {"vix_prev_gt25": len(hv), "selected": len(sel), "up": int((sel.ret > 0).sum()), "no_vix_value": len(noval),
       "no_vix_dates": noval.date.dt.strftime("%Y-%m-%d").tolist(), "days": sel.date.dt.strftime("%Y-%m-%d").tolist()}
json.dump(out, open("mine_22.json", "w"), indent=1); print({k: (v if not isinstance(v, list) or len(v) < 15 else len(v)) for k, v in out.items()})
