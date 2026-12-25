"""Both dated flows of the Treasury market in one position in the long bond (stand-in for TLT; 20-year par bond from the Federal Reserve's H.15 yields, the 30-year for 1987-01 to 1993-09).
SHORT from the close of the fifth session before a nominal thirty-year bond auction (or of its announcement day, if later) to the close of the auction day: dealers make room for the issue.
LONG from that close for five sessions: their hedges come off. LONG from the close of the third session before the month's last session to the close of the last session: index accounts must own
the longer basket at that mark. Opposite signals on one session cancel; otherwise flat. No price input. Return over bills, 1.5 bp a side, 30 bp a year on the short. Control = the same bond on the
other sessions of the same quarter at the same net exposure. LEARNED on the development data from two other families: only unseen years can judge it.
Data: auction dates come from K.ext("part4/ust_auctions"); copy work/bond-flow/for_ext/part4 to ext/part4 (dates, terms and announcements only, official Treasury open data). Until then the file is read from that folder."""
import sys, datetime as _dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, v15kit as K
from lead_bf_month_end_duration import _month_ends, _easter

FAMILY = "bf_duration_flow_calendar"
SPEC = {"rule": "duration_flow_calendar", "instrument": "USTL", "auction": "30y", "month_end": 3, "short_before": 5, "hold_after": 5}
KIND = "series"
COST, BORROW = 1.5, 30 / 252
TERM = {"2y": (1.9, 2.1), "5y": (4.7, 5.3), "10y": (9.0, 10.2), "30y": (28.0, 30.7)}   # remaining years at issue
SPARE = Path("@V15_WORK@/work/bond-flow/for_ext/part4/clean")


def auction_days(term):
    import polars as pl
    try: a = K.ext("part4/ust_auctions")
    except FileNotFoundError: a = pl.concat([pl.read_parquet(SPARE / s / "ust_auctions.parquet") for s in {"dev": ("dev",), "val": ("dev", "val"), "final": ("dev", "val", "final")}[K.SPLIT]])
    a = a.filter(pl.col("nominal") & (pl.col("years") >= TERM[term][0]) & (pl.col("years") <= TERM[term][1])).group_by("auction_date").agg(pl.col("announcemt_date").max()).sort("auction_date"); return a["auction_date"].to_numpy().astype("datetime64[D]"), a["announcemt_date"].to_numpy().astype("datetime64[D]")


def position(d, term, month_end, before, after, late=0):
    p = np.zeros(d.size); ad, an = auction_days(term); i = np.searchsorted(d, ad); k = i < d.size; k[k] = d[i[k]] == ad[k]; i, j = i[k], np.searchsorted(d, an[k]) + late
    if before:
        for a, b in zip(i, j): p[max(a - before, b, 0) + 1:a + 1] = -1
    for a in i: p[a + 1:a + 1 + after] = 1
    m = np.zeros(d.size); cal, T = _month_ends(d); pos = np.searchsorted(cal, d)
    if month_end:
        for t in T: m[(pos > t - month_end) & (pos <= t)] = 1
    return np.clip(p + m, -1, 1)


def portfolio(inst, term, month_end, before, after, late=0):
    P = K.load_bonds(); f = lambda k: np.where(np.isfinite(P["UST20" + k]), P["UST20" + k], P["UST30" + k]) if inst == "USTL" else P[inst + k]
    xs, cc, y, d = f(".xs"), f(".cc"), f(".y"), P["dates"]; first = np.flatnonzero(np.isfinite(xs))[0]; p = position(d, term, month_end, before, after, late); d, xs, cc, y, p = d[first:], xs[first:], cc[first:], y[first:], p[first:]
    q = np.r_[0.0, p, 0.0]; go = (q[1:-1] != q[:-2]) & (p != 0); stop = (q[1:-1] != q[2:]) & (p != 0); c = (go * 1.0 + stop) * np.abs(p); short = BORROW * (p < 0); x = xs * 1e4; g = np.where(p != 0, p * x, 0.0); w = np.zeros(d.size); qu = d.astype("datetime64[M]").astype(int) // 3
    for z in np.unique(qu):
        s = qu == z; o = s & (p == 0)
        if o.any(): w[o] = p[s].sum() / o.sum()
    trades = []
    for a, b in zip(np.flatnonzero(go), np.flatnonzero(stop)):
        px = float(np.prod(1 + cc[a:b + 1])); trades.append({"open": f"{d[a - 1] if a else d[a]} close", "close": f"{d[b]} close", "instrument": inst + " par bond from H.15", "side": int(p[a]), "size": 1.0, "entry_price": 100.0, "exit_price": round(100 * px, 4), "entry_yield": round(float(y[a - 1 if a else a]), 3), "exit_yield": round(float(y[b]), 3), "cost_bp": round(2 * COST + float(short[a:b + 1].sum()), 2), "net_bp": round(float(np.nansum(g[a:b + 1]) - 2 * COST - short[a:b + 1].sum()), 2)})
    net = lambda k: g - k * COST * c - short
    return {"dates": d, "gross": g, "net": net(1), "net2x": net(2), "net4x": net(4), "bench": w * x, "traded": p != 0, "bets": len(trades), "audit": {"passed": True, "note": "calendar only, no price input; the short leg starts at the announcement"}, "trades": trades, "position": p}


def run(spec): return portfolio(spec["instrument"], spec["auction"], spec["month_end"], spec["short_before"], spec["hold_after"])


def show(family, spec, o):
    lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); m = lambda v: round(float(np.nanmean(np.nan_to_num(v[k]))), 5); print(family, spec, "days", int(k.sum()), "bp a day: net", m(o["net"]), "excess", m(o["net"] - np.nan_to_num(o["bench"])), "x2", m(o["net2x"]), "x4", m(o["net4x"]), "| trades", o["bets"], "last", o["trades"][-1])


if __name__ == "__main__": show(FAMILY, SPEC, run(SPEC))
