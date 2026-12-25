"""For SPY, QQQ and IWM separately: at 15:50 New York (ten minutes before the end of a short day) take the day's high and low so far and the last price from the one-minute bars that have closed. If the price lies in the lowest 30% of that range AND the VIX closed at 20 or more on the previous day, buy a third of the capital of that fund with a market-on-close order; the fill is the official closing price. At the next close sell with a market-on-close order, unless the condition holds again, in which case keep it (never add).
Costs 0.5 bp a side (IWM 1.0). Weights are thirds of one unit of capital; idle capital earns nothing. Benchmark: the same funds held all the time at the rule's own average exposure in the evaluated window, without cost."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leadlib
FAMILY = "close-reversal-high-vix"; KIND = "series"
SPEC = {"sig": "ibs", "thr": 0.3, "hold": 1, "fill": "close", "at": 10, "vix": 20}
def run(spec): return leadlib.series(spec)
if __name__ == "__main__": leadlib.show(FAMILY, SPEC)
