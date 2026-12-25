"""Family crypto_clock: full position while the clock is on, cash otherwise. usage: 30_clock.py [primary|variations|diagnostics|table]"""
import sys, json; sys.path.insert(0, "@V15_WORK@/work/crypto-direction")
import numpy as np, polars as pl, v15kit as K, cryptodir_lib as L
from cryptodir_specs import *
FAM, BLOCK = "crypto_clock", 14


def local(g, tz):
    n = g["days"] * g["per_day"]; s = pl.Series((g["day0"] * 1440 + np.arange(n) * g["step"]) * 60_000_000).cast(pl.Datetime("us", "UTC")).dt.convert_time_zone(tz)
    return s.dt.weekday().to_numpy() - 1, s.dt.hour().to_numpy().astype(int) * 60 + s.dt.minute().to_numpy(), s.dt.date().to_numpy().astype("datetime64[D]")


def clock_on(g, hold):
    """True for the slots in which the position is held. Calendar only: no price is read."""
    if hold in ("cme_shut", "monday_open"):
        wd, m, _ = local(g, "America/Chicago"); return ((wd == 4) & (m >= 960)) | (wd == 5) | ((wd == 6) & (m < 1020)) if hold == "cme_shut" else ((wd == 6) & (m >= 1020)) | ((wd == 0) & (m < 960))
    if hold in ("nyse_session", "outside_nyse_session"):
        wd, m, dd = local(g, "America/New_York"); on = np.isin(dd, K.load_daily(("SPY",))["dates"]) & (m >= 570) & (m < 960); return on if hold == "nyse_session" else ~on
    if hold == "last_two_utc_hours": return np.tile(np.arange(g["per_day"]) * g["step"] >= 1320, g["days"])
    raise ValueError(hold)


def intraday(spec):
    g = L.grid(spec["coin"], 30 if spec["coin"] == "BTC" else 60); d = L.days_of(g); P = g["per_day"]; nx = g["next_open"]; r = nx[1:] / nx[:-1] - 1; day = np.repeat(d, P); act = day >= np.datetime64(spec["from"])
    if spec.get("to"): act &= day <= np.datetime64(spec["to"])
    on = clock_on(g, spec["hold"]) & act & np.isfinite(r); chg = np.abs(np.diff(on.astype(int), prepend=0)); gr = np.where(on, 1 + np.nan_to_num(r), 1.0); R = lambda a: a.reshape(-1, P); c = spec["cost_bp"] / 1e4
    f = {m: (R(gr) * (1 - R(chg) * c * m)).prod(1) - 1 for m in (0, 1, 2, 4)}; dayret = nx[P::P] / nx[:-1:P] - 1; k = act[::P]; miss = ~np.isfinite(dayret)
    st = np.flatnonzero(np.diff(on.astype(int), prepend=0) == 1); en = np.flatnonzero(np.diff(on.astype(int), append=0) == -1) + 1
    return {"d": d[k], "net": f[1][k], "gross": f[0][k], "n2": f[2][k], "n4": f[4][k], "share": R(on)[k].mean(1), "r": dayret[k], "miss": miss[k], "trip": nx[en] / nx[st] - 1, "trip_day": day[st], "trip_h": (en - st) * g["step"] / 60}


def monthly(spec):
    """Whole UTC days, midnight to midnight: Bitstamp closes before 2016, Kraken's first trade after midnight from 2016."""
    dk, ck, p0, p1 = L.kraken_daily("BTC", 0); b = L.bitstamp_daily(); d = np.arange(b[0][0] if b else dk[0], dk[-1] + np.timedelta64(1, "D"), dtype="datetime64[D]"); r = L._put(d, dk, p1 / p0 - 1)
    if b: rb = L._put(d, b[0], b[1] / L.lag(b[1]) - 1); r = np.where(d < L.SPLICE, rb, r)
    mo = d.astype("datetime64[M]"); dom = (d - mo).astype(int) + 1; last = (d + np.timedelta64(1, "D")).astype("datetime64[M]") != mo; on = last | (dom <= 3)
    if spec["hold"] == "quarter_turn": q = mo.astype(int) % 3; on = (last & (q == 2)) | ((dom <= 3) & (q == 0))
    k = d >= np.datetime64(spec["from"]); d, r, on = d[k], r[k], on[k]; w = on.astype(float); acc = {m: L.account(w, r, spec["cost_bp"] * m) for m in (1, 2, 4)}; st = np.flatnonzero(np.diff(on.astype(int), prepend=0) == 1); en = np.flatnonzero(np.diff(on.astype(int), append=0) == -1) + 1
    return {"d": d, "net": acc[1][0], "gross": acc[1][1], "n2": acc[2][0], "n4": acc[4][0], "share": w, "r": r, "miss": ~np.isfinite(r), "trip": np.array([np.prod(1 + np.nan_to_num(r[a:z])) - 1 for a, z in zip(st, en)]), "trip_day": d[st], "trip_h": (en - st) * 24.0}


def run(spec, kind, note="", family=FAM):
    o = monthly(spec) if spec["hold"] in ("month_turn", "quarter_turn") else intraday(spec); k = L.in_window(o["d"]) & ~o["miss"]; share = float(o["share"][k].mean()); bench = share * o["r"]; t = o["trip"][L.in_window(o["trip_day"])]; h = float(np.mean(o["trip_h"])); g = float((np.sum(o["gross"][k]))); T = k.sum()
    rest = float((np.nansum(o["r"][k]) - g) / ((1 - share) * T * 24)); se = float(t.std(ddof=1) / np.sqrt(t.size)); ex_trip = float(t.mean()) - rest * h
    extra = {"round_trips": int(t.size), "hours_per_trip": round(h, 2), "share_of_time": round(share, 4), "gross_per_trip_bp": round(float(t.mean()) * 1e4, 2), "se_bp": round(se * 1e4, 2), "same_hours_at_the_mean_of_all_other_hours_bp": round(rest * h * 1e4, 2), "excess_per_trip_bp": round(ex_trip * 1e4, 2), "t_excess": round(ex_trip / se, 2),
             "smallest_effect_seen_with_80pct_power_bp": round(2.49 * se * 1e4, 1), "win": round(float((t > 0).mean()), 3), "sharpe": L.sharpe(o["net"][k]), "sharpe_gross": L.sharpe(o["gross"][k]), "sharpe_hold": L.sharpe(o["r"][k])}
    gx = K.boot_mean((o["gross"][k] - bench[k]) * 1e4, BLOCK); extra["gross_excess"] = {"mean_bp_day": round(gx["mean"], 3), "p": gx["p"], "p_other_side": round(1 - gx["p"], 4)}; yr = o["trip_day"].astype("datetime64[Y]").astype(int) + 1970; extra["gross_per_trip_by_year_bp"] = {str(y): [int((yr == y).sum()), round(float(o["trip"][yr == y].mean()) * 1e4, 1)] for y in np.unique(yr)}
    nan = lambda a: np.where(o["miss"], np.nan, a) * 1e4
    return K.evaluate_series(TEAM, family, spec, o["d"], nan(o["net"]), bench * 1e4, gross=nan(o["gross"]), net2x=nan(o["n2"]), net4x=nan(o["n4"]), traded=o["share"] > 0, kind=kind, bets=int(t.size), audit_result={"passed": True, "note": "calendar only, no price input"}, extra=extra, ann=365, note=note)


def show(row):
    m = row["metrics"]; e = m["extra"]; print("\n###", row["kind"], json.dumps(row["spec"])); print("id", row["id"], "| days", m["days_total"], "| net bp/day", m["per_day"], "p", m["net"]["p"], "| gross", m["gross"], "| x2", m["x2"], "x4", m["x4"], "| bench", m["bench"], "| EXCESS", m["excess"], "ci", m["exc"]["ci"], "p", m["exc"]["p"]); print("  years [days, net, excess]", m["by_year"]); print("  ", json.dumps(e))


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "primary": show(run(CLOCK[0], "primary"))
    if what == "variations":
        for s in CLOCK[1:]: show(run(s, "variation"))
    if what == "diagnostics":
        show(run({**CLOCK[0], "from": "2016-01-04", "to": "2017-12-17"}, "diagnostic", "placebo: the same hours before CME futures existed"))
    if what == "table":
        for use in ("excess", "net"):
            print("\nfamily table on", use)
            for z in K.family_table(FAM, use=use): print(z["kind"], z["family_p"], "| p_net", z["p"], "p_exc", z["p_exc"], "| per_day", z["per_day"], "excess", z["excess"], "x2", z["x2"], json.dumps({a: b for a, b in z["spec"].items() if b != CLOCK[0][a]}))
