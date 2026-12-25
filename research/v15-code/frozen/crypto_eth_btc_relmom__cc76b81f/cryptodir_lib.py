"""Shared code of the desk "crypto-direction". Everything is loaded through the kit (K.ext, plus K.ROOT/btc_daily.parquet for the years before 2016).

Clock. Hours are UTC. next_open(h) is the price of the first trade at or after hour h (what a market order sent at h gets; after an outage it is the first trade when
the venue is back). last_close(h) is the last trade before hour h (what is known at h). A decision at 00:00 UTC of day t uses last_close at 00:00 of t and earlier.
Weights of row t are held from 01:00 UTC of day t to 01:00 UTC of day t+1 (before 2016, where only the Bitstamp daily file is dense: from the CLOSE of day t to the close of
day t+1, a full day after the decision, which is the later and therefore the more careful choice). Row t is dated t.
"""
from __future__ import annotations
import numpy as np, polars as pl
import v15kit as K

DAY0 = np.datetime64("1970-01-01")
SPLICE = np.datetime64("2016-01-01")          # first day on which Kraken's hourly file is dense: a fact about the data, not a fitted date
_C = {}


# ------------------------------------------------------------------------------------------------ prices
def grid(coin: str, step_min=60, venue="kraken") -> dict:
    """Prices on a complete grid of `step_min` minutes from Kraken's dollar market: next_open[i] and last_close[i] at the start of slot i, volume of slot i; slot 0 is 00:00 UTC of `day0`.
    venue="binance" (diagnostics only): the Tether market of Binance from 2017-08-17."""
    key = (coin, step_min) if venue == "kraken" else (coin, step_min, venue)
    if key in _C: return _C[key]
    x = K.ext(f"part1/kraken_spot_{coin}USD_{'1h' if step_min == 60 else '1m'}" if venue == "kraken" else f"part1/binance_spot_{coin}USDT_1h").select("ts", "open", "close", "volume").sort("ts")
    m = x["ts"].dt.epoch("s").to_numpy() // 60; o = x["open"].to_numpy(); c = x["close"].to_numpy(); v = x["volume"].to_numpy()
    d0 = int(m[0] // 1440); d1 = int(m[-1] // 1440) + 1; n = (d1 - d0) * 1440 // step_min; start = d0 * 1440 + np.arange(n + 1) * step_min
    i = np.searchsorted(m, start, side="left")                                # first bar that starts at or after the slot
    nx = np.where(i < m.size, o[np.minimum(i, m.size - 1)], np.nan); wait = np.where(i < m.size, m[np.minimum(i, m.size - 1)] - start, 10 ** 6)
    lc = np.where(i > 0, c[np.maximum(i - 1, 0)], np.nan)                     # last bar that started before the slot (and has therefore ended)
    cv = np.concatenate([[0.0], np.cumsum(v)]); vol = np.diff(cv[i])
    _C[key] = {"day0": d0, "days": d1 - d0, "per_day": 1440 // step_min, "next_open": nx, "last_close": lc, "volume": vol, "wait_min": wait, "step": step_min}
    return _C[key]


def days_of(g): return DAY0 + np.arange(g["day0"], g["day0"] + g["days"])


def slot(g, day_index, minute): return ((np.asarray(day_index) - g["day0"]) * 1440 + np.asarray(minute)) // g["step"]


def at(a, i):
    i = np.asarray(i); ok = (i >= 0) & (i < a.size); return np.where(ok, a[np.clip(i, 0, a.size - 1)], np.nan)


def kraken_daily(coin, fill_hour=1, shift_h=0, venue="kraken"):
    """Per UTC day: close known at 24:00, fill price at `fill_hour`, on the grid's days. shift_h (diagnostics only) moves the whole clock: the day then ends at shift_h instead of midnight."""
    g = grid(coin, 60, venue); d = np.arange(g["day0"], g["day0"] + g["days"]); z = 60 * shift_h; return DAY0 + d, at(g["last_close"], slot(g, d + 1, z)), at(g["next_open"], slot(g, d, 60 * fill_hour + z)), at(g["next_open"], slot(g, d + 1, 60 * fill_hour + z))


def bitstamp_daily():
    f = K.ROOT / "btc_daily.parquet"
    if not f.exists(): return None
    x = pl.read_parquet(f).sort("date"); return x["date"].to_numpy().astype("datetime64[D]"), x["close"].to_numpy().astype(float), x["open"].to_numpy().astype(float)


def panel(coin: str, delay_h=1, early="close", shift_h=0, venue="kraken") -> dict:
    """One row per UTC day: closes of both sources (known at the end of the row's day), `era` (True where the hourly file is used) and `ret`, the return of a full position over the row's holding interval."""
    if coin == "BTC" and bitstamp_daily() is not None:
        dB, cB, oB = bitstamp_daily(); dk, ck, p0, p1 = kraken_daily("BTC", delay_h, shift_h, venue); d = np.arange(min(dB[0], dk[0]), max(dB[-1], dk[-1]) + np.timedelta64(1, "D"), dtype="datetime64[D]"); T = d.size
        put = lambda dd, a: _put(d, dd, a)
        C1, O1, C2, P0, P1 = put(dB, cB), put(dB, oB), put(dk, ck), put(dk, p0), put(dk, p1); era = d >= SPLICE
        r_day = (_lead(C1) / C1 - 1) if early == "close" else (_lead(O1) / O1 - 1)      # from the close of day t to the close of t+1 (early="open": at once, at the first trade after midnight)
        r = np.where(era, P1 / P0 - 1, r_day);
        if early == "close": r[d == SPLICE - np.timedelta64(1, "D")] = 0.0              # that interval overlaps with the first hourly one
    else:
        d, ck, p0, p1 = kraken_daily(coin, delay_h, shift_h, venue); C1 = np.full(d.size, np.nan); C2 = ck; era = d >= SPLICE; r = np.where(era, p1 / p0 - 1, np.nan)
    return {"dates": d, "c_early": C1, "c_late": C2, "era": era, "ret": r}


def _put(d, dd, a): out = np.full(d.size, np.nan); out[(dd - d[0]).astype(int)] = a; return out
def _lead(a): return np.concatenate([a[1:], [np.nan]])
def lag(a, k=1): return np.concatenate([np.full(k, np.nan), a[:-k]]) if k else a


def sma(c, n):
    """Mean of the last n closes including the row's own; NaN until n consecutive closes exist."""
    f = np.isfinite(c); cs = np.concatenate([[0.0], np.cumsum(np.where(f, c, 0.0))]); cn = np.concatenate([[0], np.cumsum(f)]); out = np.full(c.size, np.nan); i = np.arange(n, c.size + 1); ok = cn[i] - cn[i - n] == n; out[n - 1:] = np.where(ok, (cs[i] - cs[i - n]) / n, np.nan); return out


def roll_std(x, n):
    m = sma(x, n); m2 = sma(x * x, n); return np.sqrt(np.maximum(m2 - m * m, 0) * n / (n - 1))


# ------------------------------------------------------------------------------------------------ family 1: trend weights
def trend_target(c, spec):
    """The wanted weight, known at the END of the row's day (shifted by one row in trend_weights)."""
    with np.errstate(all="ignore"):
        r = c / lag(c) - 1
        if spec["signal"] == "ma": k = [np.where(np.isfinite(a), c > a * (1 + 1e-12), np.nan) for a in (sma(c, n) for n in spec["days"])]      # a price equal to its average is not above it (3 days of 2011-12 were counted as above by rounding)
        elif spec["signal"] == "past_return": k = [np.where(np.isfinite(lag(c, n)), c > lag(c, n), np.nan) for n in spec["days"]]
        else: k = [np.where(np.isfinite(sma(c, 100)), 1.0, np.nan)]                     # "always": volatility target alone (a diagnostic)
        s = np.mean(k, axis=0)
        if spec.get("short"): s = 2 * s - 1
        if spec["vol_target"]:
            vol = roll_std(r, spec["vol_days"]) * np.sqrt(365); s = s * np.minimum(spec["cap"], spec["vol_target"] / vol)
    return s


def trend_weights(p, spec):
    """Weights of row t from closes up to row t-1. Same function for the audit."""
    w = np.where(p["era"], lag(trend_target(p["c_late"], spec)), lag(trend_target(p["c_early"], spec)))
    if spec.get("every") == "Monday": wd = (p["dnum"] + 3) % 7; w = hold(np.where(wd == 0, w, np.nan), p["dnum"])
    if spec.get("band"): w = banded(w, spec["band"])
    return w


def hold(w, dnum):
    out = np.full(w.size, np.nan); last = np.nan
    for i in range(w.size):
        if np.isfinite(w[i]): last = w[i]
        out[i] = last
    return out


def banded(w, band):
    """Trades to the target only when it is further than `band` from the weight held (or the target is 0)."""
    out = np.full(w.size, np.nan); h = 0.0
    for i in range(w.size):
        if not np.isfinite(w[i]): continue
        if abs(w[i] - h) > band or (w[i] == 0 and h != 0): h = w[i]
        out[i] = h
    return out


# ------------------------------------------------------------------------------------------------ accounts
def account(W, R, cost_bp):
    """Weights [T,N] held over returns [T,N]; daily net return of one unit of capital, rebalanced at every row from the drifted weights. Costs = cost_bp times traded notional. Returns net, gross, turnover (fractions)."""
    W = np.asarray(W, float); R = np.asarray(R, float); W = W.reshape(W.shape[0], -1); R = R.reshape(R.shape[0], -1); T, N = W.shape; bad = ~np.isfinite(R).all(1) | ~np.isfinite(W).all(1)
    w = np.where(bad[:, None], 0, W); r = np.where(bad[:, None], 0, R); g = (w * r).sum(1); drift = np.zeros_like(w); drift[1:] = w[:-1] * (1 + r[:-1]) / (1 + g[:-1])[:, None]; tn = np.abs(w - drift).sum(1); return g - tn * cost_bp / 1e4, g, tn, bad


def timing_control(w, r, cost, draws=2000, seed=11, min_shift=30):
    """The same path of positions laid over the returns at a random other time (circular shift): same exposure, same number of switches, same costs. p = share of draws at least as good as the rule."""
    rng = np.random.default_rng(seed); n = w.size; act = float(np.mean(w * r - cost)); s = rng.integers(min_shift, n - min_shift, draws); m = np.array([np.mean(np.roll(w, k) * r) for k in s]) - float(np.mean(cost)); return {"p": round(float((1 + (m >= act).sum()) / (1 + draws)), 4), "mean_bp": round(float(m.mean()) * 1e4, 3), "sd_bp": round(float(m.std()) * 1e4, 3)}


def two_sample(a, b, draws=4000, seed=3):
    """One-sided p that mean(a) <= mean(b), both resampled independently (events, not days)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 10 or b.size < 10: return None
    rng = np.random.default_rng(seed); d = a.mean() - b.mean(); q = a[rng.integers(0, a.size, (draws, a.size))].mean(1) - b[rng.integers(0, b.size, (draws, b.size))].mean(1); return {"diff_bp": round(float(d) * 1e4, 2), "se_bp": round(float(q.std()) * 1e4, 2), "p": round(float((1 + (q - d >= d).sum()) / (1 + draws)), 4)}


def in_window(d): lo, hi = K.window(); return (d >= np.datetime64(lo)) & (d <= np.datetime64(hi))
def sharpe(x): x = np.asarray(x, float); s = x.std(ddof=1); return round(float(x.mean() / s * np.sqrt(365)), 3) if s > 0 else None
def ann(x): return round(float(np.mean(x)) * 365 * 100, 2)            # simple percent a year


ERAS = (("2011-2013", "2011-01-01", "2013-12-31"), ("2014-2017", "2014-01-01", "2017-12-31"), ("2018-2021", "2018-01-01", "2021-12-31"), ("2019-2021", "2019-01-01", "2021-12-31"))
BEARS = (("bear 2011", "2011-08-18", "2011-11-30"), ("bear 2013-15", "2013-12-05", "2015-01-14"), ("bear 2018", "2017-12-17", "2018-12-15"), ("crash 2020-03", "2020-02-13", "2020-03-16"), ("fall 2021", "2021-04-14", "2021-07-20"))


def describe(d, net, w, r, cost1, turn, block):
    """Everything a reader needs beside the daily vector; goes into the register as `extra`. net and r are fractions, w the gross signed exposure of the long leg."""
    f = lambda v: round(float(v), 5); wbar = float(w.mean()); k = float(net.std() / r.std()); ex = net - wbar * r; ev = net - k * r; b = K.boot_mean(ev * 1e4, block); worse = net - max(wbar, k) * r
    out = {"mean_exposure": f(wbar), "vol_matched_exposure": f(k), "turnover_per_day": f(turn.mean()), "switches": int((np.abs(np.diff(w)) > .02).sum()), "sharpe_net": sharpe(net), "sharpe_hold": sharpe(r), "ann_net_pct": ann(net), "ann_excess_exposure_pct": ann(ex), "ann_excess_volmatched_pct": ann(ev),
           "volmatched": {"mean_bp": round(b["mean"], 3), "p": b["p"], "se": b["se"] and round(b["se"], 3)}, "cost40_net_ann_pct": ann(net + turn * (cost1 - 40) / 1e4), "cost40_excess_ann_pct": ann(ex + turn * (cost1 - 40) / 1e4), "cost80_excess_ann_pct": ann(ex + turn * (cost1 - 80) / 1e4), "timing": timing_control(w, r, turn * cost1 / 1e4)}
    e = K.boot_mean(ex * 1e4 + turn * (cost1 - 40), block); out["cost40_excess"] = {"mean_bp": round(e["mean"], 3), "p": e["p"]}
    for n, a, z in ERAS:
        q = (d >= np.datetime64(a)) & (d <= np.datetime64(z))
        if q.sum() > 200: b = K.boot_mean(ex[q] * 1e4, block); wq = w[q].mean(); out[n] = {"days": int(q.sum()), "net_ann": ann(net[q]), "excess_ann": ann(ex[q]), "excess_own_exposure_ann": ann(net[q] - wq * r[q]), "p_excess": round(b["p"], 4), "sharpe": sharpe(net[q]), "sharpe_hold": sharpe(r[q]), "cost40_excess_ann": ann(ex[q] + turn[q] * (cost1 - 40) / 1e4)}
    tot = ex.sum()
    for n, a, z in BEARS:
        q = (d >= np.datetime64(a)) & (d <= np.datetime64(z))
        if q.sum() > 20: out[n] = {"days": int(q.sum()), "share_of_total_excess": f(ex[q].sum() / tot) if tot else None, "excess_sum_pct": round(float(ex[q].sum()) * 100, 1), "hold_sum_pct": round(float(r[q].sum()) * 100, 1)}
    q = np.zeros(d.size, bool)
    for n, a, z in BEARS: q |= (d >= np.datetime64(a)) & (d <= np.datetime64(z))
    if (~q).sum() > 300: b = K.boot_mean(ex[~q] * 1e4, block); out["without_all_bears"] = {"excess_ann": ann(ex[~q]), "p": b["p"]}
    worst = max(BEARS, key=lambda z: ex[(d >= np.datetime64(z[1])) & (d <= np.datetime64(z[2]))].sum()); q = (d >= np.datetime64(worst[1])) & (d <= np.datetime64(worst[2])); b = K.boot_mean(ex[~q] * 1e4, block); out["without_best_bear"] = {"which": worst[0], "excess_ann": ann(ex[~q]), "p": b["p"]}
    return out
