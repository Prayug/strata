"""One account in SPY, two known clocks. Month end: g = SPY total return less ten-year Treasury return from the previous month's last close to the close of session -6 (the last session of the month is -1); w = clip(g / 4%, -1, 1); hold -w from the close of session -5 to the close of session -1, then +w to the close of session +4. Quarterly expiry (third Friday of March, June, September, December, or the session before it when that Friday is a holiday): long 1 from the previous close to the opening auction, short 1 from the opening auction to the close. Idle otherwise. 0.5 bp a side."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
FAMILY = "cf_known_clock_book"; KIND = "series"
SPEC = {"rule": "book", "sym": "SPY", "parts": [{"rule": "rebal", "mode": "prop", "scale": 0.04, "legs": [[-3, 0, -1], [1, 4, 1]], "months": "all"}, {"rule": "soq", "on": 1, "id": -1, "months": "q"}]}

def run(spec):
    import cfdaily as E; return E.lead(spec)
