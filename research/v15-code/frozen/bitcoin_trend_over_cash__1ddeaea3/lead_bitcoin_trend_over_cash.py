"""The rule of lead_crypto_trend_ensemble.py unchanged, same trades and costs; its result counted over cash: for every calendar night the money sits in the position, one night of the US policy rate is taken off (a short position gets it). The yardstick holds the same money on average and is treated alike, so the excess stays as it was.
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util, numpy as np, overnight as N
_s = importlib.util.spec_from_file_location("old", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead_crypto_trend_ensemble.py")); old = importlib.util.module_from_spec(_s); _s.loader.exec_module(old)
TEAM, FAMILY, KIND = "manager", "bitcoin_trend_over_cash", "series"
SPEC = {**old.SPEC, "interest": "less one night of the US policy rate for every night held"}

def run(spec):
    o = old.run({k: v for k, v in spec.items() if k != "interest"}); d = np.asarray(o["dates"], "datetime64[D]"); w = np.zeros(d.size); at = {str(k): i for i, k in enumerate(d)}
    for t in o["trades"]:
        s = np.datetime64(t["open"][:10]) - np.timedelta64(1 if "00:00" in t["open"] else 0, "D"); w[at[str(s)]] = t["size"]     # the early daily prices are stamped one day later
    return N.add(o, -w * N.cash(d))


if __name__ == "__main__": o = run(SPEC); k = np.isfinite(o["net"]); print(FAMILY, "days", int(k.sum()), "net", round(float(o["net"][k].mean()), 4), "interest", round(float(o["interest"][k].mean()), 4), "excess", round(float(np.nanmean(o["net"] - o["bench"])), 4))
