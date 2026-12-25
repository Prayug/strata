"""Plain bar-by-bar loop of the same words, written separately; compared with the vectorised version on every day."""
import sys, os, math, numpy as np, polars as pl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root = sys.argv[1]
d = pl.read_parquet(root + "/us_daily.parquet").filter(pl.col("symbol") == "QQQ").sort("date")
rows = [(int(np.datetime64(a, "D").astype(np.int64)), b, c, e) for a, b, c, e in d.select("date", "open", "close", "div").iter_rows()]
pos = {r[0]: k for k, r in enumerate(rows)}
def sessions(data):
    if data == "us":
        c = np.load(root + "/us_1m/cal.npz"); a = np.load(root + "/us_1m/QQQ.npy", mmap_mode="r")
        for j in range(len(c["dates"])): yield int(c["dates"][j]), int(c["nm"][j]), np.array(a[:4, j, :int(c["nm"][j])])
    else:
        c = np.load(root + "/ix_24h/cal.npz"); a = np.load(root + "/ix_24h/NQ.npy", mmap_mode="r")
        for j in range(len(c["dates"])):
            n = int(c["cash"][j])
            if n > 0: yield int(c["dates"][j]), n, np.array(a[:4, j, 930:930 + n])
for data in ("us", "proxy"):
    A = R.run(root, data=data, group="aligned"); B = R.run(root, data=data, group="complement")
    hist = []          # (day position, high, low, last close, true range)
    worst = 0.0; diff = 0; nt = [0, 0]; ff = 0; j = -1; stops = 0; worse_open = 0; samebar = 0
    for day, n, b in sessions(data):
        j += 1
        p = pos[day]; O, H, L, C = b.tolist()
        good = [k for k in range(n) if C[k] == C[k]]
        dv = rows[p][3] if data == "us" else 0.0
        prevs = hist[-1] if hist and hist[-1][0] == p - 1 else None
        hh = max(H[k] for k in good) if good else math.nan; ll = min(L[k] for k in good) if good else math.nan; cc = C[good[-1]] if good else math.nan
        tr = math.nan
        if prevs is not None and good:
            q = prevs[3] - dv; tr = max(hh, q) - min(ll, q)
        res = None
        last14 = [h[4] for h in hist[-14:]]
        atr = sum(last14) / 14 if len(last14) == 14 else math.nan
        op = next((O[k] for k in range(5) if O[k] == O[k]), math.nan)
        pc = (rows[p - 1][2] if data == "us" else (prevs[3] if prevs is not None else math.nan)) - dv
        D = sum(abs(r[2] / r[1] - 1) for r in rows[p - 20:p]) / 20
        if atr == atr and op == op and pc == pc:
            gap = op / pc - 1
            for m in range(30, 361, 15):
                if m >= n: break
                c = math.nan
                for k in range(m - 1, -1, -1):
                    if C[k] == C[k]: c = C[k]; ff += (k != m - 1); break
                u = max(op, pc) * (1 + D * math.sqrt(m / 390)); lo = min(op, pc) * (1 - D * math.sqrt(m / 390))
                s = 1 if c > u else -1 if c < lo else 0
                if s == 0: continue
                e = O[m]
                if e != e: res = ("lost",); break
                st = e - s * 0.15 * atr; out = None
                for k in range(m, n):
                    if L[k] != L[k]: continue
                    if (s > 0 and L[k] <= st) or (s < 0 and H[k] >= st):
                        f = min(st, O[k]) if s > 0 else max(st, O[k]); worse_open += f != st; samebar += k == m
                        out = f * (1 - s * 0.5e-4); stops += 1; break
                if out is None: out = cc
                net = (s * (out / e - 1) - 0.5e-4 * (1 + out / e)) * 1e4
                al = (gap > 0) == (s > 0) and gap != 0 and abs(gap) >= 0.0025
                res = ("A" if al else "B", net); break
        a = A["net"][j] if A["traded"][j] else None; bb = B["net"][j] if B["traded"][j] else None
        mine = ("A", a) if a is not None else ("B", bb) if bb is not None else None
        if res is None or res[0] == "lost":
            diff += mine is not None
        else:
            nt[res[0] == "B"] += 1
            if mine is None or mine[0] != res[0]: diff += 1
            else: worst = max(worst, abs(mine[1] - res[1]))
        hist.append((p, hh, ll, cc, tr))
    print(data, "loop trades aligned/complement", nt, "days that disagree", diff, "largest net difference bp %.2e" % worst, "| checks using an older close", ff, "stops", stops, "filled at a worse open", worse_open, "stopped in the entry minute", samebar)
    print("   missing:", A["missing"])
