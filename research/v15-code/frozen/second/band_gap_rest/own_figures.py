"""My own figures, written to disk BEFORE any registry file is opened."""
import sys, os, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, out = sys.argv[1], os.path.dirname(os.path.abspath(__file__))
rng = np.random.default_rng(20261224)

def boot(t, sel, L, B=20000):
    """circular block bootstrap over consecutive sessions: difference of mean net per trade, aligned minus complement, and each mean"""
    a, b, x = t["aligned"][sel], t["complement"][sel], np.where(np.isnan(t["net"][sel]), 0.0, t["net"][sel])
    S = len(x); k = int(np.ceil(S / L))
    cols = np.stack([a * x, a.astype(float), b * x, b.astype(float)])
    cs = np.concatenate([np.zeros((4, 1)), np.cumsum(np.concatenate([cols, cols[:, :L]], axis=1), axis=1)], axis=1)
    blk = cs[:, L:L + S] - cs[:, :S]                         # sum over the block that starts at s
    st = rng.integers(0, S, size=(B, k))
    tot = blk[:, st].sum(2)
    ma, mb = tot[0] / tot[1], tot[2] / tot[3]
    d = ma - mb
    q = lambda v: [round(float(z), 2) for z in np.percentile(v, [2.5, 97.5])]
    return dict(L=L, diff_ci95=q(d), aligned_ci95=q(ma), complement_ci95=q(mb), share_diff_le_0=round(float((d <= 0).mean()), 4), se=round(float(d.std()), 2))

def perm(t, sel, B=20000):
    """labels shuffled among the break days of the same calendar year"""
    ix = np.where(sel & (t["aligned"] | t["complement"]))[0]
    y = t["dates"][ix].astype("datetime64[D]").astype("datetime64[Y]").astype(int); x = t["net"][ix]; a = t["aligned"][ix]
    obs = x[a].mean() - x[~a].mean(); sa = np.zeros(B); 
    for yy in np.unique(y):
        j = np.where(y == yy)[0]; na = int(a[j].sum())
        if na == 0: continue
        order = np.argsort(rng.random((B, len(j))), axis=1)[:, :na]
        sa += x[j][order].sum(1)
    n1 = a.sum(); d = sa / n1 - (x.sum() - sa) / (len(x) - n1)
    return round(float((d >= obs).mean()), 4)

def summary(t, sel):
    o = {}
    ns = int(sel.sum())
    lost = [(str(np.datetime64(int(t["dates"][j]), "D")), str(t["reason"][j])) for j in np.where(sel & (t["reason"] != "") & (t["reason"] != "warm-up"))[0]]
    o["sessions"] = ns; o["warmup"] = int((sel & (t["reason"] == "warm-up")).sum()); o["missing"] = lost
    for g in ("aligned", "complement"):
        m = sel & t[g]; x = t["net"][m]
        s = np.sort(x)[::-1]
        o[g] = dict(trades=int(m.sum()), mean_net_bp=round(float(x.mean()), 3), sd_bp=round(float(x.std(ddof=1)), 1), sum_bp=round(float(x.sum()), 1), mean_per_session_bp=round(float(x.sum() / ns), 3),
                    share_positive=round(float((x > 0).mean()), 3), share_stopped=round(float(t["stopped"][m].mean()), 3), median_net_bp=round(float(np.median(x)), 2),
                    mean_without_best_5=round(float(s[5:].mean()), 2), mean_without_best_10=round(float(s[10:].mean()), 2), best=round(float(s[0]), 1), worst=round(float(s[-1]), 1),
                    long=[int((t["side"][m] > 0).sum()), round(float(x[t["side"][m] > 0].mean()), 2)], short=[int((t["side"][m] < 0).sum()), round(float(x[t["side"][m] < 0].mean()), 2)])
    o["diff_mean_net_bp"] = round(o["aligned"]["mean_net_bp"] - o["complement"]["mean_net_bp"], 3)
    yr = t["dates"].astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    o["by_year"] = {int(y): [int((sel & t["aligned"] & (yr == y)).sum()), round(float(t["net"][sel & t["aligned"] & (yr == y)].mean()), 2), int((sel & t["complement"] & (yr == y)).sum()),
                             round(float(t["net"][sel & t["complement"] & (yr == y)].mean()), 2)] for y in np.unique(yr[sel])}
    return o

U, P = R._table(root, "us", "official", "any", 0), R._table(root, "proxy", "official", "any", 0)
def between(t, a, b): return (t["dates"] >= np.datetime64(a, "D").astype(np.int64)) & (t["dates"] <= np.datetime64(b, "D").astype(np.int64))
cases = {"proxy_2011_2015": (P, between(P, "2011-01-01", "2015-12-31")), "qqq_2016_2021": (U, between(U, "2016-01-01", "2021-12-31")), "proxy_2016_2021_same_years_other_prices": (P, between(P, "2016-01-01", "2021-12-31"))}
res = {}
for k, (t, sel) in cases.items():
    o = summary(t, sel); o["bootstrap"] = [boot(t, sel, L) for L in (20, 5, 60)]; o["label_permutation_p_within_year"] = perm(t, sel); res[k] = o
    np.savez(os.path.join(out, "own_%s.npz" % k), dates=t["dates"][sel], net_aligned=np.where(t["aligned"], t["net"], 0.0)[sel], net_complement=np.where(t["complement"], t["net"], 0.0)[sel], aligned=t["aligned"][sel], complement=t["complement"][sel],
             missing=((t["reason"] != "") & (t["reason"] != "warm-up"))[sel], **{q: t[q][sel] for q in ("gap", "D", "atr", "side", "minute", "entry", "stop", "exit", "exit_minute", "stopped", "gross", "hold")})
# both sets one after the other (2011-2015 proxy, then 2016-2021 QQQ)
(a, sa), (b, sb) = cases["proxy_2011_2015"], cases["qqq_2016_2021"]
J = {q: np.concatenate([a[q][sa], b[q][sb]]) for q in ("dates", "aligned", "complement", "net", "stopped", "side", "reason")}
al = np.ones(len(J["dates"]), bool); o = summary(J, al); o["bootstrap"] = [boot(J, al, L) for L in (20, 5, 60)]; o["label_permutation_p_within_year"] = perm(J, al); res["joined_2011_2021"] = o
# wording choices: how much do they move?
w = {}
for name, kw in {"prev_close=minute (QQQ)": dict(data="us", prev_close="minute"), "last_check=30 min before an early close (QQQ)": dict(data="us", last_check="30"), "last_check=30 (proxy)": dict(data="proxy", last_check="30"),
                 "proxy_div=1": dict(data="proxy", proxy_div=1)}.items():
    base = U if kw["data"] == "us" else P; t = R._table(root, kw["data"], kw.get("prev_close", "official"), kw.get("last_check", "any"), kw.get("proxy_div", 0))
    sel = cases["qqq_2016_2021" if kw["data"] == "us" else "proxy_2011_2015"][1]
    ch = sel & ((t["aligned"] != base["aligned"]) | (t["complement"] != base["complement"]) | (np.abs(np.nan_to_num(t["net"]) - np.nan_to_num(base["net"])) > 0.1))
    m1, m0 = t["net"][sel & t["aligned"]], t["net"][sel & t["complement"]]
    w[name] = dict(days_changed=int(ch.sum()), aligned=[len(m1), round(float(m1.mean()), 3)], complement=[len(m0), round(float(m0.mean()), 3)], diff=round(float(m1.mean() - m0.mean()), 3))
res["wording_choices"] = w
json.dump(res, open(os.path.join(out, "own_figures.json"), "w"), indent=1)
print(json.dumps(res, indent=1))
