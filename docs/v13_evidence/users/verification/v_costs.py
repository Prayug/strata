"""Net at other costs for fixed-exit backtests (costs cannot change the trades), re-priced from the stored prints."""
import sys
from vlib import result
def net(rid, sp, sd, cm):
    tot = 0.0
    for t in result(rid)["_trades"]:
        for L in t["legs"]:
            buy = L["side"] == "buy"; s = 1 if buy else -1; q = L["contracts"] * L["multiplier"] * t["units"] / max(t["units"], 1)
            q = L["contracts"] * L["multiplier"]
            ein = max(L["entry_print"] * (1 + s * sp / 100) + s * sd, 0)
            settled = L.get("exit_basis") == "expiration_value"
            if settled: ex = L["exit_price"]; ncomm = 1
            else: ex = max(L["exit_print"] * (1 - s * sp / 100) - s * sd, 0); ncomm = 2
            tot += (-ein + ex) * q if buy else (ein - ex) * q
            tot -= cm * L["contracts"] * ncomm
    return tot
for rid, sp, sd, cm, claim in [("6e758773d266", 0, 0, 0.70, 278.90), ("6e758773d266", 1, 0, 0, -319.83), ("6e758773d266", 1, 0, 0.70, -727.93), ("6e758773d266", 0, 0, 0, 687.00),
                               ("54923080e316", 1, 0, 0, 648.39), ("54923080e316", 0, 0, 0, 1665.00), ("36b2ca04ad3f", 1, 0, 0.70, -35.10), ("36b2ca04ad3f", 1, 0, 0, 373.70),
                               ("d32f8f0418df", 3, 0, 0.70, -66.04), ("d32f8f0418df", 0, 0, 0.70, 507.20), ("9fe273db163f", 0, 0.01, 0, 95.00), ("9fe273db163f", 0, 0.01, 0.07, 0.0),
                               ("e8e6526364c3", 0, 0, 0, -724.00), ("e8e6526364c3", 5, 0, 1.00, -5318.20), ("4b59520da8cb", 5, 0, 1.00, -5815.25)]:
    print(f"{rid} slip {sp}% ${sd} comm ${cm}: mine {net(rid, sp, sd, cm):10.2f}  answer {claim:10.2f}")
