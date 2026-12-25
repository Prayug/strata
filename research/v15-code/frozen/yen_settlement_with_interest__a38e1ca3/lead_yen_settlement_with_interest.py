"""The rule of lead_yen_settlement.py unchanged, same trades and costs; the night's interest is counted. The position spans 17:00 New York, when spot quotes move to the next value date and fall by one night's difference between US and Japanese interest (three nights on Wednesdays); the holder of dollars is paid that difference, and a yen future shows no such fall. Added at the official policy rates of the day before, to the rule and to its yardstick alike, so the excess stays as it was.
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util, numpy as np, overnight as N
_s = importlib.util.spec_from_file_location("old", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead_yen_settlement.py")); old = importlib.util.module_from_spec(_s); _s.loader.exec_module(old)
TEAM, FAMILY, KIND = "manager", "yen_settlement_with_interest", "series"
SPEC = {**old.SPEC, "interest": "US less Japanese policy rate for each New York roll"}

def run(spec):
    o = old.run({k: v for k, v in spec.items() if k != "interest"}); d = np.asarray(o["dates"], "datetime64[D]"); eve = d - np.timedelta64(1, "D"); nights = np.where((eve.astype(int) + 3) % 7 == 2, 3, 1)
    x = (N.last(N.policy("US"), eve) - N.last(N.policy("JP"), eve)) * 100 / 360 * nights; return N.add(o, np.where(np.asarray(o["traded"], bool), x, 0.0))


if __name__ == "__main__": o = run(SPEC); k = np.isfinite(o["net"]); print(FAMILY, "days", int(k.sum()), "net", round(float(o["net"][k].mean()), 4), "interest", round(float(o["interest"][k].mean()), 4), "excess", round(float(np.nanmean(o["net"] - o["bench"])), 4))
