"""Independent rebuild of evn_release_night from its words. SPY, close of the session before a planned US jobs / ISM manufacturing / GDP release -> next session's official open.
run(root, ext_splits) returns dates (exit sessions from 1994 on), net and bench in bp of capital per day, traded, trades.
Calendar: JOBS and GDP below (built from public sources by src/build_calendar.py, evidence for each date in calendar_H.csv) and the ISM rule computed from the table's own sessions.
A release on a day when the exchange is closed (Good Friday) is held from the last close before it to the first open after it."""
import datetime as dt, os, sys
from pathlib import Path
import numpy as np, polars as pl
HERE = Path(__file__).resolve().parent
C = 0.5e-4            # cost a side
FIRST = dt.date(1994, 1, 1)
EPOCH = dt.date(1970, 1, 1)
# planned releases at 08:30 New York; jobs report of October 1998 left out (planned 1998-11-06, leaked and published 1998-11-05: no night on which it was still ahead and known)
JOBS = """
1994: 0107 0204 0304 0401 0506 0603 0708 0805 0902 1007 1104 1202
1995: 0106 0203 0310 0407 0505 0602 0707 0804 0901 1006 1103 1208
1996: 0119 0202 0308 0405 0503 0607 0705 0802 0906 1004 1101 1206
1997: 0110 0207 0307 0404 0502 0606 0703 0801 0905 1003 1107 1205
1998: 0109 0206 0306 0403 0508 0605 0702 0807 0904 1002 1204
1999: 0108 0205 0305 0402 0507 0604 0702 0806 0903 1008 1105 1203
2000: 0107 0204 0303 0407 0505 0602 0707 0804 0901 1006 1103 1208
2001: 0105 0202 0309 0406 0504 0601 0706 0803 0907 1005 1102 1207
2002: 0104 0201 0308 0405 0503 0607 0705 0802 0906 1004 1101 1206
2003: 0110 0207 0307 0404 0502 0606 0703 0801 0905 1003 1107 1205
2004: 0109 0206 0305 0402 0507 0604 0702 0806 0903 1008 1105 1203
2005: 0107 0204 0304 0401 0506 0603 0708 0805 0902 1007 1104 1202
2006: 0106 0203 0310 0407 0505 0602 0707 0804 0901 1006 1103 1208
2007: 0105 0202 0309 0406 0504 0601 0706 0803 0907 1005 1102 1207
2008: 0104 0201 0307 0404 0502 0606 0703 0801 0905 1003 1107 1205
2009: 0109 0206 0306 0403 0508 0605 0702 0807 0904 1002 1106 1204
2010: 0108 0205 0305 0402 0507 0604 0702 0806 0903 1008 1105 1203
2011: 0107 0204 0304 0401 0506 0603 0708 0805 0902 1007 1104 1202
2012: 0106 0203 0309 0406 0504 0601 0706 0803 0907 1005 1102 1207
2013: 0104 0201 0308 0405 0503 0607 0705 0802 0906 1022 1108 1206
2014: 0110 0207 0307 0404 0502 0606 0703 0801 0905 1003 1107 1205
2015: 0109 0206 0306 0403 0508 0605 0702 0807 0904 1002 1106 1204
2016: 0108 0205 0304 0401 0506 0603 0708 0805 0902 1007 1104 1202
2017: 0106 0203 0310 0407 0505 0602 0707 0804 0901 1006 1103 1208
2018: 0105 0202 0309 0406 0504 0601 0706 0803 0907 1005 1102 1207
2019: 0104 0201 0308 0405 0503 0607 0705 0802 0906 1004 1101 1206
2020: 0110 0207 0306 0403 0508 0605 0702 0807 0904 1002 1106 1204
2021: 0108 0205 0305 0402 0507 0604 0702 0806 0903 1008 1105 1203
2022: 0107 0204 0304 0401 0506 0603 0708 0805 0902 1007 1104 1202
2023: 0106 0203 0310 0407 0505 0602 0707 0804 0901 1006 1103 1208
2024: 0105 0202 0308 0405 0503 0607 0705 0802 0906 1004 1101 1206
2025: 0110 0207 0307 0404 0502 0606 0703 0801 0905 1120 1216
2026: 0109 0211 0306 0403 0508 0605 0702 0807 0904 1002 1106 1204
"""
# a advance, s second (preliminary), t third (final), i the single first estimate after a shutdown
GDP = """
1994: 0128a 0301s 0331t 0428a 0527s 0629t 0729a 0826s 0929t 1028a 1130s 1222t
1995: 0127a 0301s 0331t 0428a 0531s 0630t 0728a 0830s 0929t 1027a
1996: 0119s 0223a 0402t 0502a 0530s 0628t 0801a 0829s 0927t 1030a 1127s 1220t
1997: 0131a 0228s 0328t 0430a 0530s 0627t 0731a 0828s 0926t 1031a 1126s 1223t
1998: 0130a 0227s 0326t 0430a 0528s 0625t 0731a 0827s 0924t 1030a 1124s 1223t
1999: 0129a 0226s 0331t 0430a 0527s 0625t 0729a 0826s 0930t 1028a 1124s 1222t
2000: 0128a 0225s 0330t 0427a 0525s 0629t 0728a 0825s 0928t 1027a 1129s 1221t
2001: 0131a 0228s 0329t 0427a 0525s 0629t 0727a 0829s 0928t 1031a 1130s 1221t
2002: 0130a 0228s 0328t 0426a 0524s 0627t 0731a 0829s 0927t 1031a 1126s 1220t
2003: 0130a 0228s 0327t 0425a 0529s 0626t 0731a 0828s 0926t 1030a 1125s 1223t
2004: 0130a 0227s 0325t 0429a 0527s 0625t 0730a 0827s 0929t 1029a 1130s 1222t
2005: 0128a 0225s 0330t 0428a 0526s 0629t 0729a 0831s 0929t 1028a 1130s 1221t
2006: 0127a 0228s 0330t 0428a 0525s 0629t 0728a 0830s 0928t 1027a 1129s 1221t
2007: 0131a 0228s 0329t 0427a 0531s 0628t 0727a 0830s 0927t 1031a 1129s 1220t
2008: 0130a 0228s 0327t 0430a 0529s 0626t 0731a 0828s 0926t 1030a 1125s 1223t
2009: 0130a 0227s 0326t 0429a 0529s 0625t 0731a 0827s 0930t 1029a 1124s 1222t
2010: 0129a 0226s 0326t 0430a 0527s 0625t 0730a 0827s 0930t 1029a 1123s 1222t
2011: 0128a 0225s 0325t 0428a 0526s 0624t 0729a 0826s 0929t 1027a 1122s 1222t
2012: 0127a 0229s 0329t 0427a 0531s 0628t 0727a 0829s 0927t 1026a 1129s 1220t
2013: 0130a 0228s 0328t 0426a 0530s 0626t 0731a 0829s 0926t 1107a 1205s 1220t
2014: 0130a 0228s 0327t 0430a 0529s 0625t 0730a 0828s 0926t 1030a 1125s 1223t
2015: 0130a 0227s 0327t 0429a 0529s 0624t 0730a 0827s 0925t 1029a 1124s 1222t
2016: 0129a 0226s 0325t 0428a 0527s 0628t 0729a 0826s 0929t 1028a 1129s 1222t
2017: 0127a 0228s 0330t 0428a 0526s 0629t 0728a 0830s 0928t 1027a 1129s 1221t
2018: 0126a 0228s 0328t 0427a 0530s 0628t 0727a 0829s 0927t 1026a 1128s 1221t
2019: 0228i 0328t 0426a 0530s 0627t 0726a 0829s 0926t 1030a 1127s 1220t
2020: 0130a 0227s 0326t 0429a 0528s 0625t 0730a 0827s 0930t 1029a 1125s 1222t
2021: 0128a 0225s 0325t 0429a 0527s 0624t 0729a 0826s 0930t 1028a 1124s 1222t
2022: 0127a 0224s 0330t 0428a 0526s 0629t 0728a 0825s 0929t 1027a 1130s 1222t
2023: 0126a 0223s 0330t 0427a 0525s 0629t 0727a 0830s 0928t 1026a 1129s 1221t
2024: 0125a 0228s 0328t 0425a 0530s 0627t 0725a 0829s 0926t 1030a 1127s 1219t
2025: 0130a 0227s 0327t 0430a 0529s 0626t 0730a 0828s 0925t 1223i
2026: 0122t 0220a 0313s 0409t 0430a 0528s 0625t 0730a 0826s 0930t 1029a 1125s
"""
ISM_JANUARY_SECOND_SESSION_FROM = 2018      # January report on the second business day (ISM holiday)
# days with a Fed statement 1994-2009 (federalreserve.gov/monetarypolicy/fomchistoricalYYYY.htm); later ones from ext/part2/clean/events.parquet
FED = """
1994: 0204 0322 0418 0517 0816 1115
1995: 0201 0706 1219
1996: 0131
1997: 0325
1998: 0929 1015 1117
1999: 0518 0630 0824 1005 1116 1221
2000: 0202 0321 0516 0628 0822 1003 1115 1219
2001: 0103 0131 0320 0418 0515 0627 0821 0917 1002 1106 1211
2002: 0130 0319 0507 0626 0813 0924 1106 1210
2003: 0129 0318 0506 0625 0812 0916 1028 1209
2004: 0128 0316 0504 0630 0810 0921 1110 1214
2005: 0202 0322 0503 0630 0809 0920 1101 1213
2006: 0131 0328 0510 0629 0808 0920 1025 1212
2007: 0131 0321 0509 0628 0807 0810 0817 0918 1031 1211
2008: 0122 0130 0311 0318 0430 0625 0805 0916 1008 1029 1216
2009: 0128 0318 0429 0624 0812 0923 1104 1216
"""
def parse(txt): return [(dt.date(int(ln[:4]), int(m[:2]), int(m[2:4])), m[4:]) for ln in txt.strip().splitlines() for m in ln.split(":")[1].split()]
def num(x): return (x - EPOCH).days
def load(root):
    t = pl.read_parquet(Path(root) / "us_daily.parquet", columns=["symbol", "date", "open", "close", "div"]).filter(pl.col("symbol").is_in(["SPY", "VIX"])).sort("date")
    s = t.filter(pl.col("symbol") == "SPY"); v = t.filter((pl.col("symbol") == "VIX") & pl.col("close").is_not_null())
    D = np.array([num(x) for x in s["date"].to_list()]); o, c, div = (s[k].to_numpy().astype(float).copy() for k in ("open", "close", "div"))
    fixed = []
    f = Path(root) / "us_1m" / "SPY.npy"
    if f.exists():      # official open wrong in the daily table: first minute instead (more than 10 bp apart)
        md = np.load(Path(root) / "us_1m" / "cal.npz")["dates"].astype(int); first = np.array(np.load(f, mmap_mode="r")[0, :, 0])
        for d, p in zip(md, first):
            i = np.searchsorted(D, d)
            if i < len(D) and D[i] == d and np.isfinite(p) and not abs(o[i] / p - 1) <= 10e-4: fixed.append(int(d)); o[i] = p
    return D, o, c, div, np.array([num(x) for x in v["date"].to_list()]), v["close"].to_numpy().astype(float), fixed
def ism_days(D):
    """first session of a month; from 2018 the January report comes on the second business day"""
    ym = np.array([(EPOCH + dt.timedelta(int(d))).year * 100 + (EPOCH + dt.timedelta(int(d))).month for d in D]); out = []
    for i in range(len(D)):
        if (ym[i] != ym[i - 1]) if i else (EPOCH + dt.timedelta(int(D[0]))).day <= 4:      # a table may begin with the first sessions of a month
            j = i + 1 if (ym[i] % 100 == 1 and ym[i] // 100 >= ISM_JANUARY_SECOND_SESSION_FROM) else i
            if j < len(D): out.append(int(D[j]))
    return out
def calendar(D):
    ev = [(num(d), "jobs") for d, _ in parse(JOBS)] + [(num(d), "gdp_" + k) for d, k in parse(GDP)]
    last = max(e[0] for e in ev); ev += [(d, "ism") for d in ism_days(D)]
    return sorted(ev), last
def nights(D, days):
    """index of the exit session of the night that holds each day: last session before the day -> first session on or after it"""
    j = np.searchsorted(D, np.asarray(days, int), side="left"); return [int(k) if 1 <= k < len(D) else -1 for k in j]
def noise_days(D):
    """days that may not be benchmark nights: Fed statements (all years), CPI and PPI (from 2010), only up to the table's last day"""
    out = [num(d) for d, _ in parse(FED)]
    f = Path(os.environ.get("V15_W", HERE.parents[1])) / "ext/part2/clean/events.parquet"
    e = pl.read_parquet(f, columns=["date", "type"]).filter(pl.col("type").is_in(["us_cpi", "us_ppi", "fomc_statement", "fomc_unscheduled_statement"]) & (pl.col("date") <= EPOCH + dt.timedelta(int(D[-1]))))
    return out + [num(x) for x in e["date"].to_list()]
def vix_tercile(D, vd, vc):
    """tercile (0,1,2) of the entry evening's VIX close among all closes since 1990 up to and including it; index = exit session"""
    t = np.full(len(D), -1)
    for i in range(1, len(D)):
        k = np.searchsorted(vd, D[i - 1], side="right")
        if k > 100:
            q = (vc[:k] <= vc[k - 1]).mean(); t[i] = 0 if q <= 1 / 3 else (1 if q <= 2 / 3 else 2)
    return t
def night_returns(o, c, div):
    n = np.full(len(o), np.nan); n[1:] = ((o[1:] * (1 - C) + div[1:]) / (c[:-1] * (1 + C)) - 1) * 1e4; return n
def bench_of(ev_idx, ctl, net, wd, ter, pool=None):
    """matched benchmark: mean net of the control nights of the same weekday and VIX tercile (what one control night a trade earns on average); pool = mask of admissible control nights"""
    ok = ctl & np.isfinite(net) & (True if pool is None else pool); b = np.full(len(net), np.nan)
    for w in range(5):
        for q in range(3):
            m = ok & (wd == w) & (ter == q)
            if m.any(): b[ev_idx[(wd[ev_idx] == w) & (ter[ev_idx] == q)]] = net[m].mean()
    return b
def build(root, since=None):
    D, o, c, div, vd, vc, fixed = load(root); ev, last = calendar(D)
    kinds = {}; lost = 0
    for (day, k), i in zip(ev, nights(D, [e[0] for e in ev])):
        if day < num(FIRST): continue
        if i < 0: lost += 1; continue      # before the table's second session or after its last
        kinds.setdefault(i, []).append((k, day))
    net = night_returns(o, c, div); use = D >= (num(FIRST) if since is None else num(dt.date.fromisoformat(since)))
    is_ev = np.zeros(len(D), bool); is_ev[list(kinds)] = True; is_ev &= use
    noisy = np.zeros(len(D), bool)
    for i in nights(D, noise_days(D)):
        if i >= 0: noisy[i] = True
    wd = np.array([(EPOCH + dt.timedelta(int(d))).weekday() for d in D]); ter = vix_tercile(D, vd, vc); ctl = use & ~is_ev & ~noisy
    return dict(D=D, o=o, c=c, div=div, net=net, use=use, is_ev=is_ev, ctl=ctl, wd=wd, ter=ter, kinds=kinds, fixed=fixed, lost=lost, last_cal=last)
def run(root, ext_splits=("dev",), since=None):
    """since="2022-01-01": trades, days and benchmark nights only from that day on (the VIX terciles still use every close since 1990)"""
    b = build(root, since=since); D, net, use = b["D"], b["net"], b["use"]
    e = np.where(b["is_ev"])[0]; bench = bench_of(e, b["ctl"], net, b["wd"], b["ter"])
    missing = [i for i in e if not np.isfinite(net[i])]; e = np.array([i for i in e if np.isfinite(net[i])])
    tr = np.zeros(len(D), bool); tr[e] = True
    day = lambda d: (EPOCH + dt.timedelta(int(d))).isoformat()
    if D[-1] > b["last_cal"] + 31: print("WARNING: the jobs/GDP calendar ends", day(b["last_cal"]), "before the table does")
    trades = [dict(entry=day(D[i - 1]), exit=day(D[i]), kinds="+".join(sorted({k for k, _ in b["kinds"][i]})), buy=float(b["c"][i - 1]), sell=float(b["o"][i]), div=float(b["div"][i]), net=float(net[i]), bench=float(bench[i])) for i in e]
    return {"dates": D[use], "net": np.where(tr, np.nan_to_num(net), 0.0)[use], "bench": np.where(tr, np.nan_to_num(bench), 0.0)[use], "traded": tr[use], "trades": trades,
            "missing_price": len(missing), "opens_replaced": b["fixed"], "events_outside_table": b["lost"], "control_nights": int(b["ctl"].sum())}
if __name__ == "__main__":
    r = run(sys.argv[1]); t = r["traded"]; print(len(r["dates"]), t.sum(), r["net"][t].mean(), r["bench"][t].mean(), r["missing_price"], len(r["opens_replaced"]), r["events_outside_table"], r["control_nights"])
