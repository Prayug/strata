"""How decisive is a three-year window?  Three-year samples (756 sessions, blocks of 20) drawn from my own QQQ 2016-2021 record; no later price is read."""
import os, json, numpy as np
here = os.path.dirname(os.path.abspath(__file__)); z = np.load(os.path.join(here, "own_qqq_2016_2021.npz")); rng = np.random.default_rng(3)
a, b = z["aligned"][15:], z["complement"][15:]; x = np.where(a, z["net_aligned"][15:], z["net_complement"][15:]); S, L, k, B = len(x), 20, 38, 20000
def draws(shift):
    y = x + a * shift; c = np.stack([a * y, a * 1.0, a * y * y, b * y, b * 1.0, b * y * y]); cs = np.concatenate([np.zeros((6, 1)), np.cumsum(np.concatenate([c, c[:, :L]], 1), 1)], 1); t = (cs[:, L:L + S] - cs[:, :S])[:, rng.integers(0, S, (B, k))].sum(2)
    ma, mb = t[0] / t[1], t[3] / t[4]; se = np.sqrt((t[2] / t[1] - ma ** 2) / t[1] + (t[5] / t[4] - mb ** 2) / t[4]); d = ma - mb; return d, se, t[1].mean(), t[4].mean()
o = {}
for name, sh in (("effect as in 2016-2021", 0.0), ("half of it", -0.5 * (x[a].mean() - x[b].mean())), ("no effect", -(x[a].mean() - x[b].mean()))):
    d, se, na, nb = draws(sh); o[name] = dict(true_diff=round(float(x[a].mean() + sh - x[b].mean()), 2), se_3y=round(float(d.std()), 2), share_diff_le_0=round(float((d <= 0).mean()), 3), share_t_over_1_96=round(float((d / se > 1.96).mean()), 3), trades=[round(float(na)), round(float(nb))])
json.dump(o, open(os.path.join(here, "power3y.json"), "w"), indent=1); print(json.dumps(o, indent=1))
