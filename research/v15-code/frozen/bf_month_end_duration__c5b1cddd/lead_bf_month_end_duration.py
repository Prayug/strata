"""Own Treasury duration into the month-end index mark. On the third session before the last session of every month buy the ten-year Treasury (IEF, or the ten-year future) at the close; sell
it at the close of the month's last session. Three sessions a month, no other condition, no price input. Bond index funds, insurers and liability-matched accounts are measured at that mark
and must own the longer basket by then. Return over bills, 1.5 bp a side; control = the same bond spread evenly over the other sessions of the same month (three position-days, no cost).
Here the ten-year is a par bond rebuilt every day from the Federal Reserve's H.15 yield: a proxy for the fund, not a traded price."""
import datetime as _dt
import numpy as np, v15kit as K

FAMILY = "bf_month_end_duration"
SPEC = {"rule": "month_end_long", "instrument": "UST10", "enter": 3, "exit": 0, "months": "all"}
KIND = "series"
COST = 1.5                              # bp a side
CLOSED_WITHOUT_NOTICE = ("2012-10-30",)   # Hurricane Sandy: decided after the entry would have been made, so it still counts as a session of the schedule


def _easter(y):
    a = y % 19; b, c = divmod(y, 100); d, e = divmod(b, 4); g = (b - (b + 8) // 25 + 1) // 3; h = (19 * a + b - d - g + 15) % 30; i, k = divmod(c, 4); l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451; mo, da = divmod(h + l - 7 * m + 114, 31); return _dt.date(y, mo, da + 1)


def _open_weekday(d):
    """a weekday on which the bond market is due to trade, as far as it matters for the end of a month"""
    x = d.astype(object); return x.weekday() < 5 and x != _easter(x.year) - _dt.timedelta(2) and not (x.month == 5 and x.weekday() == 0 and x.day > 24) and not (x.month == 12 and (x.day == 25 or (x.day == 26 and x.weekday() == 0)))


def _month_ends(dates):
    cal = np.unique(np.concatenate([dates, np.array([x for x in CLOSED_WITHOUT_NOTICE if dates[0] <= np.datetime64(x) <= dates[-1]], "datetime64[D]")])); m = cal.astype("datetime64[M]"); T = np.flatnonzero(np.r_[m[1:] != m[:-1], True])
    rest = np.arange(cal[-1] + np.timedelta64(1, "D"), (m[-1] + np.timedelta64(1, "M")).astype("datetime64[D]")); return cal, (T[:-1] if any(_open_weekday(x) for x in rest) else T)   # a month that is not over yet has no last session


def run(spec):
    P = K.load_bonds(); inst = spec["instrument"]; f = lambda k: np.where(np.isfinite(P["UST20" + k]), P["UST20" + k], P["UST30" + k]) if inst == "USTL" else P[inst + k]
    xs, cc, y, d = f(".xs"), f(".cc"), f(".y"), P["dates"]; cal, T = _month_ends(d); first = np.flatnonzero(np.isfinite(xs))[0]
    if spec["months"] == "refunding": T = T[np.isin(cal[T].astype("datetime64[M]").astype(int) % 12 + 1, (2, 5, 8, 11))]
    pos = np.searchsorted(cal, d); held = np.zeros(d.size, bool); cost = np.zeros(d.size); trades = []
    for t in T:
        r = np.flatnonzero((pos > t - spec["enter"]) & (pos <= t + spec["exit"])); r = r[r >= first]
        if not r.size: continue
        held[r] = True; cost[r[0]] += 1; cost[r[-1]] += 1; a = r[0] - 1; px = 100 * float(np.prod(1 + cc[r])); g = float(xs[r].sum() * 1e4)
        trades.append({"open": f"{d[a]} close", "close": f"{d[r[-1]]} close", "instrument": inst + " par bond from H.15", "side": 1, "size": 1.0, "entry_price": 100.0, "exit_price": round(px, 4), "entry_yield": round(float(y[a]), 3), "exit_yield": round(float(y[r[-1]]), 3), "cost_bp": 2 * COST, "net_bp": round(g - 2 * COST, 2)})
    x = xs * 1e4; w = np.zeros(d.size); m = d.astype("datetime64[M]").astype(int); k = np.arange(d.size) >= first
    for q in np.unique(m[k]):
        s = k & (m == q); o = s & ~held
        if o.any(): w[o] = held[s].sum() / o.sum()
    g = np.where(held, x, 0.0); net = lambda c: (g - c * COST * cost)[k]
    return {"dates": d[k], "gross": g[k], "net": net(1), "net2x": net(2), "net4x": net(4), "bench": (w * x)[k], "traded": held[k], "bets": len(trades), "audit": {"passed": True, "note": "calendar only, no price input"}, "trades": trades}


if __name__ == "__main__":
    o = run(SPEC); lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); n = o["traded"][k].sum() / 3; f = k.sum() / n
    print(FAMILY, SPEC["instrument"], "days", int(k.sum()), "per day: net", round(float(o["net"][k].mean()), 5), "excess", round(float(np.nanmean((o["net"] - o["bench"])[k])), 5), "| per month: net", round(float(o["net"][k].mean() * f), 2), "x2", round(float(o["net2x"][k].mean() * f), 2), "x4", round(float(o["net4x"][k].mean() * f), 2), "| trades", o["bets"], "last", o["trades"][-1])
