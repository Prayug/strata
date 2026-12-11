# SYNTHETIC: review E1's ladder-hole test on an "at the money + 5 points" leg. Listed strikes 495..505 and 515..520 (a gap 505-515),
# spot 500.10 at the entry: the rule asks for the strike nearest 505.10 (listed, 505) -> no hole. And spot 509.90: the rule asks for
# 514.90 (listed 515 within half a step) -> no hole; while the money itself (509.90) lies in the gap.
import polars as pl
from datetime import date
from strata.plan import affected as A
strikes = [495, 496, 497, 498, 499, 500, 501, 502, 503, 504, 505, 515, 516, 517, 518, 519, 520]
class Store:
    root = "synthetic-ladder"
    def option_bar_index(self, sym):
        return pl.DataFrame({"date": [date(2025, 3, 3)] * len(strikes), "expiration": [date(2025, 3, 3)] * len(strikes),
                             "strike": [float(k) for k in strikes], "right": ["C"] * len(strikes)})
def rec(spot, traded):
    return {"kind": "backtest", "symbol": "SPY", "engine_version": "7.2.1", "status": "confirmed",
            "plan": {"kind": "backtest", "legs": [{"id": "c", "right": "call", "side": "buy", "strike": {"type": "atm", "points": 5.0}}]},
            "_trades": [{"id": 1, "entry_date": "2025-03-03", "entry_time": "2025-03-03T10:00:00", "entry_spot": spot,
                         "legs": [{"id": "c", "kind": "option", "right": "C", "strike": traded, "expiration": "2025-03-03"}]}]}
A.clear()
print("spot 509.90, rule wants 514.90, traded 515 (listed, 0.10 away):", A._ladder_holes(rec(509.90, 515.0), Store()))
A.clear()
print("spot 505.00, rule wants 510.00 (inside the 505-515 gap), traded 505:", A._ladder_holes(rec(505.0, 505.0), Store()))
