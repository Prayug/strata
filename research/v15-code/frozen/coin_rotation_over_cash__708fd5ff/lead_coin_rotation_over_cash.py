"""The rule of lead_crypto_rotation_defensive.py unchanged, same trades and costs; its result counted over cash: for every calendar night the money sits in the position, one night of the US policy rate is taken off (a short position gets it). The yardstick is treated alike with the share of coins it really holds.
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util, numpy as np, overnight as N
_s = importlib.util.spec_from_file_location("old", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead_crypto_rotation_defensive.py")); old = importlib.util.module_from_spec(_s); _s.loader.exec_module(old)
TEAM, FAMILY, KIND = "manager", "coin_rotation_over_cash", "series"
SPEC = {**old.SPEC, "interest": "less one night of the US policy rate for every night held"}

def run(spec):
    q = {k: v for k, v in spec.items() if k != "interest"}; o = old.run(q); w = old.work(q); c = N.cash(o["dates"]); return N.add(o, -w["share"][:, :2].sum(1) * c, -w["bshare"][:, :2].sum(1) * c)


if __name__ == "__main__": o = run(SPEC); k = np.isfinite(o["net"]); print(FAMILY, "days", int(k.sum()), "net", round(float(o["net"][k].mean()), 4), "interest", round(float(o["interest"][k].mean()), 4), "excess", round(float(np.nanmean(o["net"] - o["bench"])), 4))
