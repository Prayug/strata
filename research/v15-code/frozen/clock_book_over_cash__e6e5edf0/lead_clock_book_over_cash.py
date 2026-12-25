"""The rule of lead_known_clock_book.py unchanged, same trades and costs; its result counted over cash: for every calendar night the money sits in the position, one night of the US policy rate is taken off (a short position gets it). The yardstick holds the same money on average and is treated alike, so the excess stays as it was.
"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util, numpy as np, overnight as N
_s = importlib.util.spec_from_file_location("old", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lead_known_clock_book.py")); old = importlib.util.module_from_spec(_s); _s.loader.exec_module(old)
TEAM, FAMILY, KIND = "manager", "clock_book_over_cash", "series"
SPEC = {**old.SPEC, "interest": "less one night of the US policy rate for every night held"}

def run(spec):
    q = {k: v for k, v in spec.items() if k != "interest"}; o = old.run(q); import cfdaily as E; p = E.panel(); r = E.path(p, q); d = p["dates"].astype("datetime64[D]"); prev = np.concatenate([d[:1] - np.timedelta64(1, "D"), d[:-1]])
    return N.add(o, (-r["w1"] * N.span(prev, d))[r["ok"]])                                            # w1: the share of the money held over the night before each session


if __name__ == "__main__": o = run(SPEC); k = np.isfinite(o["net"]); print(FAMILY, "days", int(k.sum()), "net", round(float(o["net"][k].mean()), 4), "interest", round(float(o["interest"][k].mean()), 4), "excess", round(float(np.nanmean(o["net"] - o["bench"])), 4))
