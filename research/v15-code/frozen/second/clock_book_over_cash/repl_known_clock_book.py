"""Independent replication B, written from the rule in words and the raw tables only (numpy and polars, nothing of the research kit).
Conventions of this side, where the words leave room:
 sessions     counted back from the month's end on the exchange's published schedule (known in advance); a surprise closure does not renumber them. Counted forward on days that traded.
 daily net    bp of a constant capital: weight times SPY's return close to close (dividend added on its ex-day), no compounding, no drift of the weight inside a trade.
 cost         0.5 bp of the value traded. Entry cost sits on the first session held, exit cost on the last one held (`net`). `cost_at_trade` books it on the date of the order instead.
 ten years    one par bond bought at the previous month's last close at that day's 10-year par yield and priced again at the yield of session -6 (accrued interest included).
 opening      the daily file's open when it lies inside the range of the 09:30 minute (one cent of slack), else the first price of that minute; unchecked where no minute table exists.
 missing      a price or yield that does not exist gives a missing trade in `missing`, never a zero return in `trades`."""
import datetime as dt, json, os
import numpy as np, polars as pl
EXT = os.environ.get("V15_EXT_CLEAN", "@V15_WORK@/ext/part1/clean")
SIDE = 0.5e-4; SCALE = 0.04; DAY = dt.timedelta(1)

# ---------------------------------------------------------------- calendar: NYSE Rule 7.2 holidays, as scheduled in advance
def easter(y):
    a = y % 19; b, c = divmod(y, 100); d, e = divmod(b, 4); g = (b - (b + 8) // 25 + 1) // 3; h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4); l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451; mo, da = divmod(h + l - 7 * m + 114, 31)
    return dt.date(y, mo, da + 1)
def nth(y, m, wd, n):
    d = dt.date(y, m, 1); return d + DAY * ((wd - d.weekday()) % 7 + 7 * (n - 1))
def observed(d): return d + DAY * {5: -1, 6: 1}.get(d.weekday(), 0)
def holidays(y):
    last_may = nth(y, 5, 0, 5) if nth(y, 5, 0, 5).month == 5 else nth(y, 5, 0, 4)
    h = {nth(y, 2, 0, 3), easter(y) - 2 * DAY, last_may, observed(dt.date(y, 7, 4)), nth(y, 9, 0, 1), nth(y, 11, 3, 4), observed(dt.date(y, 12, 25))}
    if dt.date(y, 1, 1).weekday() != 5: h.add(observed(dt.date(y, 1, 1)))      # on a Saturday 31 December stays open
    if y >= 1998: h.add(nth(y, 1, 0, 3))
    if y >= 2022: h.add(observed(dt.date(y, 6, 19)))
    return h
def scheduled(y, m):
    d = dt.date(y, m, 1); h = holidays(y); out = []
    while d.month == m:
        if d.weekday() < 5 and d not in h: out.append(d)
        d += DAY
    return out
def settlement_day(y, m):
    """SPX monthly contract: third Friday, or the business day before it when the exchange is closed that Friday (Cboe specification)."""
    f = nth(y, m, 4, 3); return f if f not in holidays(y) else max(d for d in scheduled(y, m) if d < f)

# ---------------------------------------------------------------- tables
class Tables:
    def __init__(self, root, ext_splits):
        s = pl.read_parquet(f"{root}/us_daily.parquet").filter(pl.col("symbol") == "SPY").sort("date")
        self.d = s["date"].to_numpy().astype("datetime64[D]"); self.o, self.c, self.v = (s[k].to_numpy().astype(float) for k in ("open", "close", "div"))
        self.r = np.full(len(self.d), np.nan); self.r[1:] = (self.c[1:] + self.v[1:]) / self.c[:-1] - 1
        self.first = np.full((3, len(self.d)), np.nan)                          # open, high, low of the 09:30 minute
        if os.path.exists(f"{root}/us_1m/cal.npz"):
            md = np.load(f"{root}/us_1m/cal.npz")["dates"].astype("datetime64[D]"); bars = np.load(f"{root}/us_1m/SPY.npy", mmap_mode="r")
            j = np.searchsorted(self.d, md); ok = (j < len(self.d)) & (self.d[np.minimum(j, len(self.d) - 1)] == md)
            self.first[:, j[ok]] = np.array(bars[:3, :, 0])[:, ok]
        y = pl.concat([pl.read_parquet(f"{EXT}/{p}/fed_h15_treasury_cmt.parquet", columns=["date", "y10"]) for p in ext_splits]).drop_nulls().unique("date").sort("date")
        self.yd = y["date"].to_numpy().astype("datetime64[D]"); self.y = y["y10"].to_numpy() / 100
        try: m = json.load(open(f"{root}/meta.json")); self.window = np.datetime64(m["trade_from"]), np.datetime64(m["trade_to"])
        except (OSError, KeyError): self.window = self.d[0], self.d[-1]
    def upto(self, day): return int(np.searchsorted(self.d, np.datetime64(day), "right")) - 1     # last session on or before the day, -1 if none
    def ten_year(self, day):
        k = int(np.searchsorted(self.yd, np.datetime64(day), "right")) - 1      # bond holidays: the last yield before, at most a week old
        return self.y[k] if k >= 0 and (np.datetime64(day) - self.yd[k]).astype(int) <= 7 else np.nan
    def opening(self, k):
        o, (o1, h1, l1) = self.o[k], self.first[:, k]
        if not np.isfinite(o1): return (o, "daily, unchecked") if np.isfinite(o) and o > 0 else (np.nan, "none")
        return (o, "daily") if np.isfinite(o) and l1 - 0.0101 <= o <= h1 + 0.0101 else (o1, "first minute")
def bond_return(y0, y1, days):
    t = np.arange(1, 21) / 2 - days / 365.25; q = (1 + y1 / 2) ** (-2 * t)
    return float(y0 / 2 * q.sum() + q[-1] - 1)
def months(t):
    y, m = t.d[0].astype(object).year, t.d[0].astype(object).month
    while np.datetime64(dt.date(y, m, 1)) <= t.d[-1]: yield y, m; y, m = (y, m + 1) if m < 12 else (y + 1, 1)

# ---------------------------------------------------------------- the two clocks: each returns trades, missing
def month_end(t, bond=bond_return):
    trades, missing = [], []
    for y, m in months(t):
        s = scheduled(y, m); s6, s5, s1 = s[-6], s[-5], s[-1]
        if np.datetime64(s6) > t.d[-1]: break
        k0, k6, k1 = t.upto(dt.date(y, m, 1) - DAY), t.upto(s6), t.upto(s1); k5 = int(np.searchsorted(t.d, np.datetime64(s5)))
        y0, y1 = (t.ten_year(t.d[k0]), t.ten_year(t.d[k6])) if k0 >= 0 else (np.nan, np.nan)
        g = np.prod(1 + t.r[k0 + 1:k6 + 1]) - 1 - bond(y0, y1, (t.d[k6] - t.d[k0]).astype(int)) if k0 >= 0 else np.nan
        if not np.isfinite(g): missing.append({"month": f"{y}-{m:02d}", "why": "no return or no yield for the month so far"}); continue
        w = float(np.clip(g / SCALE, -1, 1)); over = np.datetime64(s1) <= t.d[-1]
        legs = [("before", k5, k1 if over else None, -w)] + ([("after", k1, k1 + 4 if k1 + 4 < len(t.d) else None, w)] if over else [])
        for name, a, b, q in legs:
            held = np.arange(a + 1, (len(t.d) - 1 if b is None else b) + 1)
            if len(held) == 0 or q == 0: continue
            trades.append(dict(rule="month end", key=f"{y}-{m:02d} {name}", g=float(g), weight=q, held=held, ret=q * t.r[held], enter=a, leave=b, sides={"first": abs(q), "last": abs(q) if b is not None else 0.0},
                               at={a: abs(q), **({b: abs(q)} if b is not None else {})}, enter_price=t.c[a], leave_price=np.nan if b is None else t.c[b], note="" if b is not None else "still open at the end of the table"))
    return trades, missing
def expiry(t, only=range(1, 13)):
    trades, missing = [], []
    for y, m in months(t):
        if m not in only: continue
        e = settlement_day(y, m)
        if np.datetime64(e) > t.d[-1]: continue
        k = t.upto(e)
        if k < 1: missing.append({"month": f"{y}-{m:02d}", "why": "before the table"}); continue
        o, src = t.opening(k)
        if not np.isfinite(o + t.c[k] + t.c[k - 1]): missing.append({"month": f"{y}-{m:02d}", "why": "no price"}); continue
        night, day = (o + t.v[k]) / t.c[k - 1] - 1, t.c[k] / o - 1
        trades.append(dict(rule="expiry", key=f"{y}-{m:02d}", weight=1.0, held=np.array([k]), ret=np.array([night - day]), enter=k - 1, leave=k, sides={"first": 1.0, "last": 3.0}, at={k - 1: 1.0, k: 3.0},
                           enter_price=t.c[k - 1], leave_price=t.c[k], open=float(o), night=1e4 * night, day=1e4 * day, dividend=1e4 * t.v[k] / t.c[k - 1], note=src + ("" if t.d[k] == np.datetime64(nth(y, m, 4, 3)) else "; Friday is a holiday")))
    return trades, missing
def record(t, trades, missing, full):
    n = len(t.d); gross, cost, cash, pos, used = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n, bool)
    for x in trades:
        h = x["held"]; assert not used[h].any(), "two trades on one session"
        gross[h] += x["ret"]; cost[h[0]] += SIDE * x["sides"]["first"]; cost[h[-1]] += SIDE * x["sides"]["last"]; used[h] = True; pos[h] = x["weight"]
        for k, a in x["at"].items(): cash[k] += SIDE * a
    lo, hi = (t.d[0], t.d[-1]) if full else t.window; keep = (t.d >= lo) & (t.d <= hi); out = []
    for x in trades:
        if keep[x["held"]].any():
            c = SIDE * sum(x["sides"].values()); f = {k: x[k] for k in ("rule", "key", "weight", "enter_price", "leave_price", "g", "open", "night", "day", "dividend", "note") if k in x}
            out.append({**f, "enter": str(t.d[x["enter"]]), "leave": str(t.d[x["held"][-1]]), "sessions": len(x["held"]), "gross_bp": 1e4 * float(x["ret"].sum()), "cost_bp": 1e4 * c, "net_bp": 1e4 * float(x["ret"].sum() - c)})
    B = 1e4
    return {"dates": t.d[keep], "net": B * (gross - cost)[keep], "bench": B * np.nan_to_num(t.r)[keep], "traded": used[keep], "trades": out, "missing": missing,
            "gross": B * gross[keep], "cost": B * cost[keep], "cost_at_trade": B * cash[keep], "position": pos[keep]}

def run(root, ext_splits=("dev",), full=False):
    """One account: the month-end legs and the expiry trade of March, June, September and December. full=True: every session of the daily table."""
    t = Tables(root, ext_splits); a, b = month_end(t), expiry(t, (3, 6, 9, 12)); return record(t, sorted(a[0] + b[0], key=lambda x: x["enter"]), a[1] + b[1], full)
