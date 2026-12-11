"""REAL data (sandbox) + hand cases. (1) raw option bars at or after the close on early-close sessions. (2) every place a largest
fall is shown, against a naive loop that starts at the starting capital."""
import os, copy
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl
from datetime import date, timezone
from strata.data.store import MarketStore
from strata.core import calendar as cal
from strata.plan import backtest as B, schema as S, compare as C, insight as I
st = MarketStore()
for sym in ("SPY", "QQQ", "IWM"):
    ds = st.option_dataset(sym, "trade", None); n_after = n_before = 0; days = 0
    for d in (date(2024, 7, 3), date(2024, 11, 29), date(2024, 12, 24), date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24), date(2026, 11, 27)):
        p = st.dataset_dir(ds) / "data" / f"{d.year}" / f"{d.isoformat()}.parquet"
        if not p.exists(): continue
        days += 1
        o, c = (x.astimezone(timezone.utc) for x in cal.session_bounds(d))
        df = pl.read_parquet(p, columns=["ts"])
        n_after += df.filter(pl.col("ts") >= c).height; n_before += df.filter(pl.col("ts") < o).height
    print(f"{sym}: {days} early-close sessions stored; raw bars stamped at or after the 13:00 close: {n_after}; before the open: {n_before}")
def naive(points, cap):
    peak, dd = cap, 0.0
    for v in points:
        peak = max(peak, v); dd = max(dd, peak - v)
    return dd
base = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2025-09-02", "end": "2025-10-31"}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3}}
plans = {"0DTE call 10:00->15:30": {**base, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["10:00"]}, "exits": {"time": "15:30"}},
         "1DTE call 15:00 -> next session 15:00 (held overnight)": {**base, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}], "entry": {"at": ["15:00"], "max_open": 1}, "exits": {"time": "15:00", "sessions_later": 1}}}
recs = []
for name, p in plans.items():
    r = B.run(S.Backtest.model_validate(p), st); r["result_id"] = name[:6]; recs.append(r)
    eq = [float(v) for _, v in r["_raw"]["equity"]]
    cap = 100000.0
    print(f"\n{name}: {r['status']}, {len(r['_trades'])} trades; figures max_drawdown_dollars {r['figures']['max_drawdown_dollars']:.2f} / {r['figures']['max_drawdown_percent']:.4f}% ; naive from the capital over the daily account {naive(eq, cap):.2f}; "
          f"naive with the peak begun at the first close {naive(eq, eq[0]):.2f}; first day's account {eq[0]:.2f}")
    s = I.series(r); print("   insight.series: deepest point of the drawdown chart", round(min(x[1] for x in s["drawdown"]), 4), "% ; account start", s["account"]["start"])
    # by exit date, from the trades alone
    by = {}
    for t in r["_trades"]: by[t["exit_time"][:10]] = by.get(t["exit_time"][:10], 0) + t["pnl"]
    run, pts = cap, []
    for d in sorted(by): run += by[d]; pts.append(run)
    print("   naive from the trades booked on their exit date:", round(naive(pts, cap), 2), "| audit summary:", (r.get("check") or {}).get("summary", {}).get("max_drawdown_dollars"))
v = C.view(recs)
print("view keys:", list(v.keys()))
sc = [x for x in v.values() if isinstance(x, dict) and "items" in x] or [x for x in (v.get("scopes") or {}).values()] if not isinstance(v.get("scopes"), list) else v["scopes"]
for it in v["items"]:
    f = sc[0]["items"][it["id"]]; c = sc[1]["items"][it["id"]]
    print(f"compare.view {it['id']}: full max_drawdown_dollars {f['max_drawdown_dollars']:.2f} ({f.get('drawdown_basis')}); shared sessions {c['max_drawdown_dollars']:.2f} ({c.get('drawdown_basis')})")
print("hand cases: scope_figures of two losses -100, -50 on two days ->", C.scope_figures([{"pnl": -100, "before_costs": -100, "date": "2025-01-02"}, {"pnl": -50, "before_costs": -50, "date": "2025-01-03"}])["max_drawdown_dollars"], "(right: 150)")
print("            one loss -100 ->", C.scope_figures([{"pnl": -100, "before_costs": -100, "date": "2025-01-02"}])["max_drawdown_dollars"], "(right: 100); no rows ->", C.scope_figures([])["max_drawdown_dollars"])
print("            B._drawdown: one day, account 99,546 from 100,000 ->", B._drawdown([("2025-01-02", 99546.0)], 100000.0), "(right: 454, 0.454%)")
