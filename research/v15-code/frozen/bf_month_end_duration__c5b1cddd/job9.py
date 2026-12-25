# do the lead files run when later years are added? The later rows are INVENTED yields on the published holiday calendar; no real value after 2021 is read, only the auction dates.
import sys; W = "@V15_WORK@/work/bond-flow"; sys.path.insert(0, W)
import numpy as np, v15kit as K, datetime as D_
import lead_bf_month_end_duration as M, lead_bf_month_end_duration_long_bond as L, lead_bf_auction_cycle_bond as A, lead_bf_duration_flow_calendar as C, lead_bf_duration_flow_calendar_long_only as G
P = K.load_bonds(); base = {m.__name__: m.run(m.SPEC) for m in (M, L, A, C, G)}
def holidays(y):
    n = lambda m, w, k: D_.date(y, m, 1) + D_.timedelta((w - D_.date(y, m, 1).weekday()) % 7 + 7 * (k - 1)); ob = lambda x: x - D_.timedelta(1) if x.weekday() == 5 else (x + D_.timedelta(1) if x.weekday() == 6 else x); may = D_.date(y, 5, 31); ny = D_.date(y, 1, 1)
    return [ny + D_.timedelta(1) if ny.weekday() == 6 else ny, n(1, 0, 3), n(2, 0, 3), M._easter(y) - D_.timedelta(2), may - D_.timedelta(may.weekday()), ob(D_.date(y, 6, 19)), ob(D_.date(y, 7, 4)), n(9, 0, 1), n(10, 0, 2), ob(D_.date(y, 11, 11)), n(11, 3, 4), ob(D_.date(y, 12, 25))]
hol = {np.datetime64(x) for y in range(2022, 2027) for x in holidays(y)}
for split, end in (("val", "2024-12-31"), ("final", "2026-12-22")):
    a = np.arange(np.datetime64("2022-01-01"), np.datetime64(end) + np.timedelta64(1, "D")); new = np.array([x for x in a if (x.astype(int) + 3) % 7 < 5 and x not in hol]); n = new.size; d = np.r_[P["dates"], new]; rng = np.random.default_rng(0); Q = {"dates": d, "days": np.r_[np.nan, np.diff(d).astype(float)]}
    for k, v in P.items():
        if k not in Q: Q[k] = np.r_[v, rng.normal(0, .004, n) if v is not P["rf"] else np.full(n, 1e-4)]
    K.load_bonds = lambda *_, Q=Q, **__: Q; K.ext = lambda name: (_ for _ in ()).throw(FileNotFoundError(name)); K.SPLIT = split
    for m in (M, L, A, C, G):
        o = m.run(m.SPEC); b = base[m.__name__]; z = b["dates"].size; same = np.allclose(np.nan_to_num(o["net"][:z - 1]), np.nan_to_num(b["net"][:z - 1])); late = o["dates"] >= np.datetime64("2022-01-10"); t = [q for q in o["trades"] if q["open"][:10] >= "2022-01-10"]
        print(split, m.__name__, "earlier years unchanged:", same, "| later rows", int(late.sum()), "held", int(o["traded"][late].sum()), "trades", len(t), "first", t[0]["open"][:10], t[0]["close"][:10], "last", t[-1]["open"][:10], t[-1]["close"][:10], "| finite", bool(np.isfinite(o["net"][late]).all()))
