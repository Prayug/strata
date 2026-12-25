"""Coins against dollars and against each other, spot only. Never short, no borrowed money.
Every day at 00:00 UTC (16:00 or 17:00 Pacific): u = share of the four look-backs (7, 14, 21, 28 days) over which the plain average of ETH's and BTC's returns was above zero (0, 0.25, 0.5, 0.75 or 1): so much of the account belongs in coins, the rest in dollars (no interest). Of the coin part, 0.5 + 0.5 x s belongs in ETH, the rest in BTC, where s is the average of the four votes below.
Trade only when half the sum of the three absolute differences (ETH, BTC, dollars) between the wished shares and the shares held, as they stand at midnight prices, is at least 0.25; then trade all the way to the wished shares at 01:00 UTC.
Prices: Kraken, dollars, one-hour bars. "Price at midnight" is the last trade before 00:00 UTC (of the hour 23:00; if it had no trade, of the last hour that had one). "Price at 01:00" is the first trade at or after 01:00 UTC. A day's return is midnight to midnight, simple.
Beta: slope (with intercept) of ETH's last 60 daily returns on BTC's, kept between 0.2 and 3. Vote of k days: +1 if ETH's return over k days less beta times BTC's return over k days is above zero, -1 if below; k = 7, 14, 21, 28.
Cost: `cost_bp` of every dollar of coins sold or bought. Benchmark: an account with the rule's own average share of coins so far (expanding mean over all days since the start, 50% on the first day), half of it ETH and half BTC, the rest dollars, reset on the first day of each month at 01:00 UTC, same cost. Both start from dollars at 01:00 UTC on the start date.
A row of the result is the return of the account from 01:00 UTC of that date to 01:00 UTC of the next date, in bp."""
import numpy as np
import v15kit as K

FAMILY = "crypto_rotation_defensive"; KIND = "series"
SPEC = {"rule": "rising share times rotation", "venue": "kraken", "days": [7, 14, 21, 28], "signal": "beta_adjusted", "beta_days": 60, "beta_range": [0.2, 3.0], "size": "steps", "every": "day", "threshold": 0.25,
        "holding": "actual share", "cash": "part of the rule", "cost_bp": 40, "start": "2016-01-01", "decide_utc": "00:00", "trade_hour_utc": 1}
VENUES = {"kraken": ("part1/kraken_spot_ETHUSD_1h", "part1/kraken_spot_BTCUSD_1h"), "binance": ("part1/binance_spot_ETHUSDT_1h", "part1/binance_spot_BTCUSDT_1h")}


def daily(name, hour):
    """Per UTC day: last price known at the end of the day (only hours that have ended), the first price traded at or after `hour`:00, and when that was."""
    d = K.ext(name).select("ts", "open", "close").sort("ts"); ts = d["ts"].dt.epoch("s").to_numpy(); o, c = (d[k].to_numpy().astype(float) for k in ("open", "close"))
    day = np.arange(ts[0] // 86400 + 1, ts[-1] // 86400 + 1); i = np.searchsorted(ts, (day + 1) * 86400 - 3600, "right") - 1; j = np.searchsorted(ts, day * 86400 + int(hour) * 3600); ok = j < ts.size; j = np.minimum(j, ts.size - 1)
    return day, c[i], np.where(ok, o[j], np.nan), np.where(ok, ts[j], 0)


def panel(spec):
    a, b = (daily(n, spec["trade_hour_utc"]) for n in VENUES[spec["venue"]]); lo, hi = max(a[0][0], b[0][0]), min(a[0][-1], b[0][-1]); p = {"dates": np.arange(lo, hi + 1).astype("datetime64[D]")}; when = {}
    for k, x in (("E", a), ("B", b)): m = (x[0] >= lo) & (x[0] <= hi); p[k + ".c"], p[k + ".f"], when[k] = x[1][m], x[2][m], x[3][m]
    return p, when


def lag(a, k):
    out = np.full(a.shape, np.nan)
    if k < a.shape[0]: out[k:] = a[:a.shape[0] - k]
    return out


def targets(p, spec):
    """Wished share of ETH and BTC on every date, from closes of earlier dates only. NaN: nothing to say (not enough history, or a tie of an all-or-nothing rule): keep what is held."""
    E, B = lag(p["E.c"], 1), lag(p["B.c"], 1); days = spec["days"]; R = {k: (E / lag(E, k) - 1, B / lag(B, k) - 1) for k in {*days, 28}}; ok = np.isfinite(sum(R[k][0] + R[k][1] for k in R)); T = E.size
    def eth_part():
        beta = np.ones(T)
        if spec["signal"] == "beta_adjusted":
            n = spec["beta_days"]; x, y = B / lag(B, 1) - 1, E / lag(E, 1) - 1; beta = np.full(T, np.nan)
            if T >= n: v = np.lib.stride_tricks.sliding_window_view; X, Y = v(x, n), v(y, n); X = X - X.mean(1, keepdims=True); beta[n - 1:] = np.clip((X * Y).sum(1) / (X * X).sum(1), *spec["beta_range"])
        s = np.mean([np.sign(R[k][0] - beta * R[k][1]) for k in days], 0); return np.where(np.isfinite(beta), .5 + .5 * s, np.nan)
    def rising(): return np.mean([(R[k][0] + R[k][1]) > 0 for k in days], 0)
    with np.errstate(invalid="ignore"):
        if spec["rule"] == "rotation":
            w = eth_part()
            if spec["size"] == "all": w = np.where(w > .5, 1.0, np.where(w < .5, 0.0, np.nan))
            e, b = w, 1 - w
            if spec["cash"] == "weaker coin when both fell over 28 days": both = (R[28][0] < 0) & (R[28][1] < 0); e, b = np.where(both & (R[28][0] < R[28][1]), 0, e), np.where(both & (R[28][0] >= R[28][1]), 0, b)
        elif spec["rule"] == "best of three":
            e = np.mean([(R[k][0] >= R[k][1]) & (R[k][0] > 0) for k in days], 0); b = np.mean([(R[k][1] > R[k][0]) & (R[k][1] > 0) for k in days], 0)
            if spec["size"] == "all": q = np.stack([e, b, 1 - e - b], 1); top = q.max(1, keepdims=True); one = (q > top - 1e-9).sum(1) == 1; e, b = (np.where(one, (q[:, i] > top[:, 0] - 1e-9) * 1.0, np.nan) for i in (0, 1))
        elif spec["rule"] == "half and half or dollars": e = b = rising() / 2
        elif spec["rule"] == "rising share times rotation": w, u = eth_part(), rising(); e, b = u * w, u * (1 - w)
        else: raise ValueError(spec["rule"])
    ok = ok & np.isfinite(e) & np.isfinite(b); return np.where(ok, e, np.nan), np.where(ok, b, np.nan)


def walk(p, e, b, go, thr, t0, holding="actual share", first=(.5, .5)):
    """The account from row t0. Returns shares decided at 00:00 [T, 3], shares after the trade at the prices of 01:00 [T, 3], dollars traded over both coins as a share of the account, growth to the next 01:00, traded flags."""
    Ec, Ef, Bc, Bf = p["E.c"], p["E.f"], p["B.c"], p["B.f"]; T = Ec.size; dec, aft = np.zeros((T, 3)), np.zeros((T, 3)); legs, grow, did = np.zeros(T), np.full(T, np.nan), np.zeros(T, bool); h = (0., 0., 1.); last = h
    for t in range(t0, T):
        now = pre = h
        if t > t0:
            x, y = h[0] * Ec[t - 1] / Ef[t - 1], h[1] * Bc[t - 1] / Bf[t - 1]; v = x + y + h[2]; now = (x / v, y / v, h[2] / v)              # as it stands at 00:00
            x, y = h[0] * Ef[t] / Ef[t - 1], h[1] * Bf[t] / Bf[t - 1]; v = x + y + h[2]; pre = (x / v, y / v, h[2] / v); grow[t - 1] = v     # as it stands at 01:00
        want = (e[t], b[t]) if np.isfinite(e[t]) and np.isfinite(b[t]) else (first if t == t0 else None)
        if want is not None and (go[t] or t == t0):
            want = (want[0], want[1], 1 - want[0] - want[1]); ref = last if holding == "last target" else now
            if t == t0 or .5 * sum(abs(want[i] - ref[i]) for i in range(3)) >= thr - 1e-9: legs[t] = abs(want[0] - pre[0]) + abs(want[1] - pre[1]); h = last = now = want; did[t] = legs[t] > 1e-12
            else: h = pre
        else: h = pre
        dec[t], aft[t] = now, h
    return dec, aft, legs, grow, did


def begin(p, spec, e): return int(np.flatnonzero((p["dates"] >= np.datetime64(spec["start"])) & np.isfinite(lag(p["E.c"], max(28, spec["beta_days"], *spec["days"]) + 2)))[0])
def go_days(p, spec): return (p["dates"].astype("datetime64[D]").astype(int) + 3) % 7 == 0 if spec["every"] == "Monday" else np.ones(p["dates"].size, bool)
def held(p, spec): e, b = targets(p, spec); return walk(p, e, b, go_days(p, spec), spec["threshold"], begin(p, spec, e), spec["holding"])[0]          # what the audit replays


def work(spec):
    p, when = panel(spec); e, b = targets(p, spec); t0 = begin(p, spec, e); dec, aft, legs, grow, did = walk(p, e, b, go_days(p, spec), spec["threshold"], t0, spec["holding"]); T = legs.size
    m = np.full(T, 1.0); first = (p["dates"] - p["dates"].astype("datetime64[M]").astype("datetime64[D]")).astype(int) == 0
    if spec["rule"] != "rotation": inv = aft[t0:, :2].sum(1); m[t0:] = np.concatenate([[.5], np.cumsum(inv)[:-1] / np.arange(1, inv.size)])                # the rule's own average share of coins so far
    _, baft, blegs, bgrow, bdid = walk(p, m / 2, m / 2, first, 0.0, t0)
    k = slice(t0, T - 1)                                                                                                                                        # the last date has no next 01:00 yet
    return {"dates": p["dates"][k], "legs": legs[k], "grow": grow[k], "blegs": blegs[k], "bgrow": bgrow[k], "share": aft[k], "bshare": baft[k], "did": did[k], "bdid": bdid[k], "E.f": p["E.f"][t0:T], "B.f": p["B.f"][t0:T], "when": {a: w[t0:T] for a, w in when.items()}, "panel": p}


def bp(legs, grow, cost): return ((1 - cost / 1e4 * legs) * grow - 1) * 1e4


def trades(w, cost):
    """One line per period between two trades: what was held from one 01:00 to the other."""
    at = np.flatnonzero(w["did"]); end = np.append(at[1:], w["legs"].size); net = bp(w["legs"], w["grow"], cost); out = []; iso = lambda k, i: str(np.datetime64(int(max(w["when"]["E"][i], w["when"]["B"][i])), "s"))
    for a, z in zip(at, end): out.append({"open": iso("E", a), "close": iso("E", z), "instrument": "ETH and BTC, spot", "side": "long", "size": {"ETH": round(float(w["share"][a, 0]), 4), "BTC": round(float(w["share"][a, 1]), 4)}, "entry": {"ETH": float(w["E.f"][a]), "BTC": float(w["B.f"][a])}, "exit": {"ETH": float(w["E.f"][z]), "BTC": float(w["B.f"][z])},
                                          "traded_share": float(w["legs"][a]), "cost_bp": float(w["legs"][a] * cost), "net_bp": float((np.prod(1 + net[a:z] / 1e4) - 1) * 1e4)})
    return out


def run(spec):
    w = work(spec); c = spec["cost_bp"]; b = lambda k: bp(w["legs"], w["grow"], c * k); need = {k: v for k, v in w["panel"].items()}
    return {"dates": w["dates"], "net": b(1), "bench": bp(w["blegs"], w["bgrow"], c), "net2x": b(2), "net4x": b(4), "gross": b(0), "traded": np.ones(w["legs"].size, bool), "trades": trades(w, c), "ann": 365, "bets": int(w["did"].sum()), "audit": K.audit_weights(held, need, spec, n=40, known=-1)}


if __name__ == "__main__":
    r = run(SPEC); lo, hi = K.window(); k = (r["dates"] >= np.datetime64(lo)) & (r["dates"] <= np.datetime64(hi)); print(FAMILY, r["dates"][k][0], r["dates"][k][-1], "days", int(k.sum()), "net", round(float(r["net"][k].mean()), 4), "benchmark", round(float(r["bench"][k].mean()), 4), "excess", round(float((r["net"] - r["bench"])[k].mean()), 4), "bp a day; trades", len(r["trades"]), "audit", r["audit"]["passed"])
