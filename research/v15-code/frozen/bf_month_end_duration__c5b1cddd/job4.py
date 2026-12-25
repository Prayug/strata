# leads of families 2 and 4 against the register; every row's position rebuilt with nothing but the calendar, holidays and announcements known at the close before; last attacks, stored as diagnostics
import sys; W = "@V15_WORK@/work/bond-flow"; sys.path.insert(0, W)
import datetime as D_, numpy as np, v15kit as K, bf
import lead_bf_duration_flow_calendar as C, lead_bf_auction_cycle_bond as A, lead_bf_month_end_duration as M, lead_bf_month_end_duration_long_bond as L
from b_diag import st
R = K.rows(); O = {}
for m in (M, L, A, C):
    row = [r for r in R if r["family"] == m.FAMILY and r["kind"] != "diagnostic" and r["spec_hash"] == K.spec_hash(m.SPEC)][-1]; d, net, exc, tr = K.load_vec(row); o = O[m.__name__] = m.run(m.SPEC); q = row["metrics"]
    print(m.__name__, row["id"], "dates equal", np.array_equal(d, o["dates"]), "max diff net", float(np.abs(np.nan_to_num(net) - np.nan_to_num(o["net"])).max()), "excess", float(np.abs(exc - np.where(np.isfinite(o["bench"]) & np.isfinite(net), np.nan_to_num(o["net"]) - np.nan_to_num(o["bench"]), 0)).max()), "register", q["per_day"], "lead", round(float(np.nan_to_num(o["net"]).mean()), 5), "| best days removed", q["top_days"], "| max drawdown", q["path"]["maxdd"], "under water", q["path"]["underwater_days"], "worst day", q["path"]["worst_day"])


def holidays(y):
    n = lambda m, w, k: D_.date(y, m, 1) + D_.timedelta((w - D_.date(y, m, 1).weekday()) % 7 + 7 * (k - 1)); ob = lambda x: x - D_.timedelta(1) if x.weekday() == 5 else (x + D_.timedelta(1) if x.weekday() == 6 else x); may = D_.date(y, 5, 31)
    h = [n(2, 0, 3), M._easter(y) - D_.timedelta(2), may - D_.timedelta(may.weekday()), ob(D_.date(y, 7, 4)), n(9, 0, 1), n(10, 0, 2), D_.date(y, 11, 11), n(11, 3, 4), ob(D_.date(y, 12, 25))]; ny = D_.date(y, 1, 1); h += [ny + D_.timedelta(1) if ny.weekday() == 6 else ny]; h += [D_.date(y, 11, 12)] if D_.date(y, 11, 11).weekday() == 6 else []; h += [n(1, 0, 3)] if y >= 1986 else []; h += [ob(D_.date(y, 6, 19))] if y >= 2022 else []; return h
HOL = {np.datetime64(x) for y in range(1980, 2028) for x in holidays(y)}; allw = np.arange(np.datetime64("1981-01-01"), np.datetime64("2022-03-01")); SCH = np.array([x for x in allw if (x.astype(int) + 3) % 7 < 5 and x not in HOL]); mo = SCH.astype("datetime64[M]").astype(int); left = np.array([mo.size - np.searchsorted(mo[::-1] * -1, -mo[k], side="left") - k for k in range(SCH.size)])   # sessions left in the month, this one included


def known(d, term, me, before, after, held_before):
    """position for the session after d[t], from the scheduled calendar and what was announced by d[t]"""
    ad, an = C.auction_days(term); p = np.zeros(d.size); idx = {x: k for k, x in enumerate(d)}; pub = {}
    for a, b in zip(ad, an): pub.setdefault(b, []).append(a)
    ann = np.array(sorted(zip(an, ad)), "datetime64[D]")
    for t in range(1, d.size - 1):
        s = np.searchsorted(SCH, d[t], side="right"); nxt = SCH[s]; v = 0
        if before or after:
            c = ann[np.searchsorted(ann[:, 0], d[t] - np.timedelta64(120, "D")):np.searchsorted(ann[:, 0], d[t], side="right")]
            for b, a in c:
                if a in idx and a <= d[t] and 0 <= t - idx[a] < after: v = 1
            if v == 0 and before:
                for b, a in c:
                    if a > d[t] and np.searchsorted(SCH, a, side="right") - s <= before: v = -1
        p[t + 1] = np.clip(v + (1 if me and left[s] <= me else 0), -1, 1)
    return p
P = K.load_bonds((10,)); d = O[M.__name__]["dates"]
for nme, args, base in (("month end", ("30y", 3, 0, 0), O[M.__name__]["traded"].astype(float)), ("ten-year auctions, eight sessions", ("10y", 0, 0, 8), O[A.__name__]["position"]), ("calendar portfolio", ("30y", 3, 5, 5), O[C.__name__]["position"])):
    z = known(d, *args, None); k = np.arange(d.size) > 6; bad = k & (z != base); mm = np.unique(d[bad].astype("datetime64[M]")); print(nme, "sessions whose position differs when only what was known the evening before is used:", int(bad.sum()), "of", int(k.sum()), "in months", [str(x) for x in mm][:30])
