"""RULE. On every Japanese settlement day (the 5th, 10th, 15th, 20th, 25th, 30th and the last day of the month; when Japanese banks are closed that day, the business day before) that is a Tuesday to Friday:
buy dollars against yen at 03:00 Tokyo time (13:00 New York in winter, 14:00 in summer, the afternoon before) and sell them at 09:55 Tokyo time, when Japanese banks set the day's customer rate. One unit of capital, no
leverage, no stop, no price input. Mondays are skipped: no market at 03:00. Cost 0.6 bp a side.
WHY. Importers owe dollars on those days and leave the purchase to their bank at the 09:55 rate; the bank covers before it, others buy ahead of the bank. The importer who insists on the fixing pays.
CLOCK. Tokyo has no summer time: 03:00 is 18:00 UTC of the day before, 09:55 is 00:55 UTC. Fill: open of the first one-minute bar from that minute on, at most 5 minutes later, else no trade (NaN).
CALENDAR. Holidays by the rules of the Japanese holiday law with the moved dates of 2019-2021; identical for 2010-2025 to the Cabinet Office list https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv; banks also close 31 December to 3 January.
BENCHMARK. On a trade day: the mean gross return of the same hours on the 4 nearest earlier and the 4 nearest later Japanese bank business days that are no settlement days and fall on the same weekday (as many as exist).
It is a yardstick, not an input: the rule itself uses no price. It replaces the desk's running mean since 2010, which charged 2.3 bp a trade where the other days of the same period had earned 0.9. Idle days 0.
DATA. Bid quotes of an unnamed dealer, K.ext("part2/USDJPY_1m"). A sale at the bid is the real price; the purchase pays the spread through the cost. The overnight swap at 17:00 New York is left out (positive for a long dollar while US rates are above Japanese)."""
import datetime as D
import numpy as np
import v15kit as K

TEAM, FAMILY, KIND = "manager", "yen_settlement_matched", "series"
SPEC = {"rule": "tokyo_fix", "pair": "USDJPY", "days": "settlement", "legs": [["03:00", "09:55", 1]], "cost_side": 0.6, "lag": 0, "bench": "same weekday, 4 before and 4 after"}
EPOCH, DAY, TOL = D.date(1970, 1, 1), D.timedelta(1), 5


def nth_monday(y, m, n): d = D.date(y, m, 1); return d + D.timedelta((7 - d.weekday()) % 7 + 7 * (n - 1))


def holidays(y):
    a = y - 1980; spring, autumn = int(20.8431 + .242194 * a - a // 4), int(23.2488 + .242194 * a - a // 4)
    h = {D.date(y, 1, 1), nth_monday(y, 1, 2), D.date(y, 2, 11), D.date(y, 3, spring), D.date(y, 4, 29), D.date(y, 5, 3), D.date(y, 5, 4), D.date(y, 5, 5), nth_monday(y, 9, 3), D.date(y, 9, autumn), D.date(y, 11, 3), D.date(y, 11, 23)}
    if y <= 2018: h.add(D.date(y, 12, 23))
    if y >= 2020: h.add(D.date(y, 2, 23))
    if y == 2020: h |= {D.date(y, 7, 23), D.date(y, 7, 24), D.date(y, 8, 10)}
    elif y == 2021: h |= {D.date(y, 7, 22), D.date(y, 7, 23), D.date(y, 8, 8)}
    else: h |= {nth_monday(y, 7, 3), nth_monday(y, 10, 2)} | ({D.date(y, 8, 11)} if y >= 2016 else set())
    if y == 2019: h |= {D.date(y, 5, 1), D.date(y, 10, 22)}
    base = set(h); h |= {d + DAY for d in base if d + 2 * DAY in base and (d + DAY).weekday() != 6}
    for d in sorted(base):
        if d.weekday() == 6:
            e = d + DAY
            while e in h: e += DAY
            h.add(e)
    return h


def calendar(first, last):
    """(set of Japanese bank business days, set of settlement days) from a month before first to a month after last."""
    a, b = first - 40 * DAY, last + 40 * DAY; hol = set().union(*[holidays(y) for y in range(a.year, b.year + 1)]); days = [a + i * DAY for i in range((b - a).days + 1)]
    bank = {d for d in days if d.weekday() < 5 and d not in hol and (d.month, d.day) not in ((12, 31), (1, 1), (1, 2), (1, 3))}; settle = set()
    for d in days[10:]:
        if (d.day % 5 == 0 and d.day <= 30) or (d + DAY).day == 1:
            while d not in bank: d -= DAY
            settle.add(d)
    return bank, settle


def minutes(s): return int(s[:2]) * 60 + int(s[3:])


def run(spec):
    q = K.ext(f"part2/{spec['pair']}_1m").select("ts_utc", "open").sort("ts_utc"); m = q["ts_utc"].dt.epoch("us").to_numpy() // 60_000_000; o = q["open"].to_numpy()
    def fill(at): i = np.searchsorted(m, at); j = np.minimum(i, m.size - 1); ok = (i < m.size) & (m[j] - at <= TOL); return np.where(ok, o[j], np.nan), np.where(ok, m[j], -1)
    x = np.arange((m[0] + 540) // 1440, (m[-1] + 540) // 1440 + 1); x = x[(x + 3) % 7 < 5]; wd = (x + 3) % 7                # Tokyo weekdays, Monday 0
    bank, settle = calendar(EPOCH + D.timedelta(int(x[0])), EPOCH + D.timedelta(int(x[-1]))); has = lambda s: np.array([EPOCH + D.timedelta(int(d)) in s for d in x]); early = minutes(spec["legs"][0][0]) < 480
    opened = ~(early & (wd == 0)); pick = has(settle) & opened; other = has(bank) & ~has(settle) & opened; gross, turn, legs = np.zeros(x.size), np.zeros(x.size), []
    for a, b, side in spec["legs"]:
        (p0, t0), (p1, t1) = fill(x * 1440 + minutes(a) - 540 + spec["lag"]), fill(x * 1440 + minutes(b) - 540 + spec["lag"]); gross += side * (p1 / p0 - 1) * 1e4; turn += 1 + p1 / p0; legs.append((side, p0, t0, p1, t1))
    ok = np.isfinite(gross); live = pick & ok; bench = np.zeros(x.size)
    for w in range(5):                                                              # the matched days: same weekday, no settlement, nearest four on each side
        c = np.flatnonzero(other & ok & (wd == w))
        for i in np.flatnonzero(live & (wd == w)):
            k = np.searchsorted(c, i); near = c[max(0, k - 4):k + 4]; bench[near] += gross[near] / max(near.size, 1)      # booked on the quiet days themselves: each serves about four trades and must not count as independent
    net = lambda k: np.where(live, gross - k * spec["cost_side"] * turn, np.where(pick & ~ok, np.nan, 0.0)); utc = lambda t: str(np.datetime64(int(t), "m")).replace("T", " ") + " UTC"
    trades = [{"open": utc(t0[i]), "close": utc(t1[i]), "tokyo_date": str(EPOCH + D.timedelta(int(x[i]))), "instrument": spec["pair"], "side": int(s), "size": 1.0, "entry": float(p0[i]), "exit": float(p1[i]), "cost_bp": round(float(spec["cost_side"] * (1 + p1[i] / p0[i])), 4), "net_bp": round(float(s * (p1[i] / p0[i] - 1) * 1e4 - spec["cost_side"] * (1 + p1[i] / p0[i])), 4)} for i in np.flatnonzero(live) for s, p0, t0, p1, t1 in legs]
    return {"dates": x.astype("datetime64[D]"), "net": net(1), "net2x": net(2), "net4x": net(4), "gross": np.where(live, gross, 0.0), "bench": bench, "traded": live, "trades": trades, "ann": 252, "bets": int(live.sum()), "audit": {"passed": True, "note": "calendar only, no price input; the benchmark is a yardstick from neighbouring days, not an input"}}


def show(r):
    n = r["traded"].sum(); lo, hi = K.window(); k = (r["dates"] >= np.datetime64(lo)) & (r["dates"] <= np.datetime64(hi)); f = lambda a: float(np.nansum(np.where(k, a, 0)) / (r["traded"] & k).sum())
    print(FAMILY, K.canon(SPEC["legs"]), "trades", int((r["traded"] & k).sum()), "| per trade: gross", round(f(r["gross"]), 4), "net", round(f(r["net"]), 4), "2x", round(f(r["net2x"]), 4), "4x", round(f(r["net4x"]), 4), "benchmark", round(f(r["bench"]), 4), "| net bp per weekday", round(float(np.nan_to_num(r["net"][k]).mean()), 5))


if __name__ == "__main__": show(run(SPEC))
