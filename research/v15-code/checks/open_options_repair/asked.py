"""asked.parquet damaged: a strike that only the price of 14:00 chose is offered to an entry at 10:00, and the next question makes that permanent. SYNTHETIC."""
import sys; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
from strata.config import ENGINE_VERSION
MON, TUE = cal.trading_days(date(2025, 6, 2), date(2025, 6, 3))
class P(dict):
    days = [MON, TUE]
    def __call__(self, d, i): return 550.2 if i < 120 else 560.2
st = massive("asked", lambda d, e: rng(500, 640), P(), [TUE])
asks(st, [(TUE, "14:00")], [("C", 0, 0, "exact")])
strike = {"type": "atm", "strikes": 8}
def saved(r):
    r = {**r, "symbol": "SPY", "engine_version": ENGINE_VERSION, "created": datetime.now(timezone.utc).isoformat()}; return {**r, "period_data": AF.period_data(r, MarketStore(st.root))}
fixed = {"type": "fixed", "strike": 558}
old = saved(of(st, TUE, strike=fixed)); print("whole:", answer(old))
f = st.dataset_dir(st.option_dataset("SPY", "trade")) / "asked.parquet"; f.write_bytes(f.read_bytes()[:300]); AF.clear()
new = of(st, TUE, strike=fixed); print("damaged:", answer(new), "warnings:", [w for w in new.get("warnings", []) if "ask" in str(w)][:2], "old answer told:", AF.stale(old, MarketStore(st.root)))
asks(st, [(TUE, "10:00")], [("C", 0, 0, "exact")]); AF.clear()
print("after the next question:", answer(of(st, TUE, strike=fixed)), pl.read_parquet(f).height, "moments kept of", st.option_bar_index("SPY").height, "| told:", (AF.stale(old, MarketStore(st.root)) or {}).get("reasons"))
