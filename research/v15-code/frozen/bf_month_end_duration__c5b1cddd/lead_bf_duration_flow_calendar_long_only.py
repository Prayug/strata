"""Own the ten-year Treasury (IEF, or the ten-year future) only on the sessions on which somebody must buy it or has just absorbed it: from the close of the day of a nominal ten-year note
auction to the close of the eighth session after it, and from the close of the third session before the month's last session to the close of the last session. Bills otherwise; never short; no price
input. About eleven sessions a month since 2009. A registered variation of the learned family bf_duration_flow_calendar: its parts were seen on the development data, only unseen years can judge it."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lead_bf_duration_flow_calendar import portfolio, show
FAMILY = "bf_duration_flow_calendar"
SPEC = {"rule": "duration_flow_calendar", "instrument": "UST10", "auction": "10y", "month_end": 3, "short_before": 0, "hold_after": 8}
KIND = "series"
def run(spec): return portfolio(spec["instrument"], spec["auction"], spec["month_end"], spec["short_before"], spec["hold_after"])
if __name__ == "__main__": show(FAMILY, SPEC, run(SPEC))
