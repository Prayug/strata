"""Corrected clock tables. The first version (rows 'clock and exit at 14:00' of 20_gate and 30_look) left out the loss of a trade stopped inside its entry minute when that minute was a clock mark, so its parts did not add up to the gross. Exits at 14:00 were simulated and are not touched."""
import os, sys, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import *
X = cash_pack(*NEW); F = K.load_intraday(("QQQ",)); tab = {}
for era, pk in (("2011-2015, index proxy", X), ("2016-2021, QQQ", F)):
    for part in ("aligned", "rest", "all"):
        t, r, v = daily(pk, fn(pk, {**PRIMARY, "keep": part})); c, e, l = clock(pk, t, r); ok = r["clean"]; seg = [c[f"{hh(a)}-{hh(z)}"]["mean"] for a, z in zip(MARKS[:-1], MARKS[1:])]
        assert abs(sum(seg) - c["gross"]["mean"]) < 1e-9 and abs(c["10:00-14:00"]["mean"] + c["14:00-16:00"]["mean"] - c["gross"]["mean"]) < 1e-9, "parts do not add up"
        inside = int(((r["xm"] == r["fill"]) & (r["why"] == 1)).sum()); after = K.boot_mean(l[ok], 5, 10000); dif = K.boot_mean((e - l)[ok], 5, 10000); tab[f"{era}, {part}"] = {**{k: [round(z["mean"], 3), round(z["t"], 2)] for k, z in c.items()}, "trades": int(ok.sum()), "stopped inside the entry minute": inside, "after 14:00": {k: after[k] for k in ("mean", "ci", "p")}, "10-14 less 14-16": {k: dif[k] for k in ("mean", "ci", "p")}, "share of the gross earned by 14:00": float(c["10:00-14:00"]["mean"] / c["gross"]["mean"])}
a = daily(X, fn(X, PRIMARY))[2]; gap = inputs(X, "QQQ")["gap"]; t = K.take(*(lambda z: (z, X.eligible()[z["s"]]))(fn(X, {**PRIMARY, "keep": "rest"}))); r = K.simulate(X, t); nogap = ~np.isfinite(gap[t["s"]]); g = gap[t["s"]] * t["side"]
tab["rest, 2011-2015, by gap"] = {"no quote in the first five minutes, gap unknown": cell(r["net"][nogap]), "against the gap": cell(r["net"][lt(g, 0)]), "gap of 0 to 25 bp the same way": cell(r["net"][~lt(g, 0) & ~nogap])}
w = store("clock, corrected", X, a["net"], a["exc"], tab, note="replaces the clock part of the earlier tables, whose parts did not add up"); print(w["id"]); [print(k, "|", json.dumps(z)) for k, z in w["metrics"]["extra"].items()]
