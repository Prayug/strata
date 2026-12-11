"""REAL market data through the sandbox (development only: no validation or holdout figure is evaluated here).
(1) split boundaries and the embargo; (2) the recorded metrics of one development evaluation recomputed by plain loops."""
import tempfile, math, numpy as np
from pathlib import Path
from datetime import date
from strata.lab import data as D, strategy as St, protocol as P, options as LO
from strata.lab.registry import Registry
SC = Path("<scratch>/review/lab-account")
data = D.load(cache_dir=SC / "labcache")
print("sessions", len(data), "first", data.dates[0], "last", data.dates[-1], "fingerprint", data.fingerprint)
for sp in ("development", "validation", "holdout"):
    a, b = P.bounds(sp)
    inside = data.dates[(data.dates >= np.datetime64(a)) & (data.dates <= np.datetime64(b))]
    m = P.split_mask(data.dates, sp); tr = data.dates[m]
    print(f" {sp}: {inside.size} stored sessions in {a}..{b}; tradable {tr.size}: {tr[0]} .. {tr[-1]}; dropped at the start: {[str(x) for x in inside[:inside.size - tr.size]]}")
print(" options split periods:", {sp: tuple(str(x) for x in LO.split_period(sp)) for sp in ("development", "validation", "holdout")})
v, mask = P.view(data, "development")
print(" development view ends", v.dates[-1], "| sessions after it present in the view:", int((v.dates > np.datetime64("2021-12-31")).sum()))

reg = Registry(Path(tempfile.mkdtemp(prefix="lab_e_")))
spec = {"symbol": "QQQ", "entry": {"type": "time", "at": "10:00"}, "direction": "follow", "signal": "first_n", "signal_minutes": 30, "exit": {"at": "15:00", "stop": {"kind": "pct", "value": 0.4}}}
r = St.evaluate(spec, data, "development", registry=reg, team="review", family="review", full=True, trades=True)
m = r["metrics"]; T = r["trades"]; sess = r["sessions"]
net = {t["date"]: t["net_bp"] for t in T}
x = np.array([t["net_bp"] for t in T]); daily = np.array([net.get(s, 0.0) for s in sess])
eq = np.cumsum(daily); dd = 0.0; pk = 0.0
for e in eq:
    pk = max(pk, e); dd = max(dd, pk - e)
naive = {"trades": len(T), "mean_bp": x.mean(), "win_rate": (x > 0).mean(), "profit_factor": x[x > 0].sum() / -x[x < 0].sum(), "sharpe_annual": daily.mean() / daily.std(ddof=1) * math.sqrt(252),
         "max_drawdown_bp": dd, "worst_day_bp": x.min(), "cvar5_bp": np.sort(x)[: math.ceil(0.05 * len(x))].mean()}
for k, val in naive.items():
    print(f"  {k}: recorded {m[k]:.6f} | by loop {val:.6f} | {'same' if abs(m[k] - val) < 1e-6 * max(1, abs(val)) else 'DIFFERENT'}")
# costs on both sides, from the trade list: gross - c - c*rel - stop extra
b = data.symbols["QQQ"]; c = P.COST_BP["QQQ"]; worst = 0.0
for t in T:
    rel = t["exit_px"] / t["entry_px"]; g = t["direction"] * (rel - 1) * 1e4 - c - c * rel - (P.STOP_EXTRA_BP * rel if t["reason"] == "stop" else 0.0)
    worst = max(worst, abs(g - t["net_bp"]))
print("  largest |net_bp - hand formula with a cost on each side| over", len(T), "trades:", f"{worst:.2e}")
# the signal: sign of close[bar 29]/open[bar 0]-1 (closed at 10:00), fill at the open of bar 30; the direction must not depend on bar 30 or later
i = {str(d): k for k, d in enumerate(data.dates)}; bad = 0
for t in T:
    k = i[t["date"]]; sgn = np.sign(b.close[k, 29] / b.open[k, 0] - 1)
    bad += (sgn != t["direction"]) or abs(t["entry_px"] - b.open[k, t["entry_min"]]) > 1e-9 or t["entry_min"] < 30
print("  trades whose direction is not sign(first 30 minutes) or whose fill is not the open of the fill bar (>= bar 30):", bad)
# drift excess by loop: mean over ALL development sessions of log(price at exit minute / open at entry minute), same clock minutes as each trade
lc = np.array([b.close[k, b.last_bar[k]] if b.last_bar[k] >= 0 else np.nan for k in range(len(data))])
px = np.concatenate([np.asarray(b.open), lc[:, None]], axis=1)[: len(v)][mask]
exc = []
for t in T:
    xm = 390 if t["reason"] == "eod" else t["exit_min"]
    with np.errstate(all="ignore"):
        base = math.exp(np.nanmean(np.log(px[:, xm] / px[:, t["entry_min"]]))) - 1
    exc.append(t["net_bp"] - t["direction"] * base * 1e4)
print(f"  excess over drift: recorded {m['excess_mean_bp']:.4f} | by loop {np.mean(exc):.4f}")
rep = m["report"]; print("  report:", {"net_p": rep["net"]["p_one_sided"], "excess_p": rep["excess"]["p_one_sided"], "placebo": rep["placebo"], "by_year": {y: (d["trades"], round(d["mean_bp"], 2)) for y, d in rep["by_year"].items()}})
