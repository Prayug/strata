"""Ten-year Treasury (IEF, or the ten-year future) bought at the close of the day of a nominal ten-year note auction (new issue or reopening, remaining term 9.0 to 10.2 years) and sold at the
close of the eighth session after it; no other condition. Dealers who had to absorb the issue take their hedges off. Return over bills, 1.5 bp a side; control = the same bond on the other
sessions of the same quarter. A registered variation (the primary holds five sessions and missed the matched-control gate, p 0.055). Auction dates as in lead_bf_duration_flow_calendar.py."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lead_bf_duration_flow_calendar import portfolio, show
FAMILY = "bf_auction_cycle_bond"
SPEC = {"rule": "after_auction_long", "auction": "10y", "instrument": "UST10", "hold": 8, "short_before": 0}
KIND = "series"
def run(spec): return portfolio(spec["instrument"], spec["auction"], 0, spec["short_before"], spec["hold"])
if __name__ == "__main__": show(FAMILY, SPEC, run(SPEC))
