"""The same rule on the long bond (20-year par Treasury; the 30-year for 1987-01 to 1993-09, when no 20-year yield exists), the stand-in for TLT: bought at the close of the third session
before the month's last session, sold at the close of the last session, every month, no other condition."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lead_bf_month_end_duration as L
from lead_bf_month_end_duration import run
FAMILY = L.FAMILY; KIND = L.KIND; SPEC = {**L.SPEC, "instrument": "USTL"}
if __name__ == "__main__":
    import numpy as np, v15kit as K
    o = run(SPEC); lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); f = k.sum() / (o["traded"][k].sum() / 3)
    print(FAMILY, SPEC["instrument"], "days", int(k.sum()), "per day: net", round(float(o["net"][k].mean()), 5), "excess", round(float(np.nanmean((o["net"] - o["bench"])[k])), 5), "| per month: net", round(float(o["net"][k].mean() * f), 2), "x2", round(float(o["net2x"][k].mean() * f), 2), "x4", round(float(o["net4x"][k].mean() * f), 2), "| trades", o["bets"])
