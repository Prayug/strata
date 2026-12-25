"""The same through the real Alpaca source: its list of Monday evening is kept in the cache and read again after the expiration. SYNTHETIC."""
import sys, os; sys.path.insert(0, "@V15_WORK@/work/review_last_options")
from h import *
MON, TUE, WED, THU, FRI = cal.trading_days(date(2025, 6, 2), date(2025, 6, 6))
strikes = sorted({*rng(500, 640, 5), *rng(545, 556)}); prices = {MON: 555.2, TUE: 553.1, WED: 553.3, THU: 552.9, FRI: 555.0}
st = massive("f3al", lambda d, e: strikes, prices, [FRI], symbol="XYZ")
class Al(SRC.Alpaca):
    rate = 1e6
    def __init__(self, store=None): super().__init__(store); self.cache = HERE / "tmp" / "f3al" / "cache_al"
    def available(self): return True, "made up"
    def contract_pages(self, client, p):
        yield [{"symbol": SRC.occ_symbol("XYZ", FRI, "C", k), "root_symbol": "XYZ", "expiration_date": FRI.isoformat(), "strike_price": str(k), "type": "call", "multiplier": "100", "status": "inactive", "id": str(k)}
               for k in strikes if p["strike_price_gte"] <= k <= p["strike_price_lte"]]
    def pages(self, client, url, params, key, max_pages=5000):
        d = date.fromisoformat(params["start"][:10])
        yield {o: [{"t": datetime.fromtimestamp(fx.et_epoch(d, fx.hm(m - 1)), tz=timezone.utc).isoformat().replace("+00:00", "Z"), "v": 10, "n": 1, "vw": 1.0, **dict.fromkeys("ohlc", round(max(prices[d] - SRC.parse_occ(o)[3], 0) + 1, 2))} for m in range(575, 961, 5)] for o in params["symbols"].split(",")}
SRC.option_bar_sources = lambda store=None: [Al(store)]
def ask(): 
    ls = [{"id": "c", "side": "buy", "right": "C", "quantity": 1, "dte": 4, "dte_mode": "exact", "strike": {"method": "atm_offset", "value": 10, "unit": "points"}}]
    return planner.acquire_trades(st, {"symbol": "XYZ", "options": {"legs": ls, "hold_sessions": 4}}, [{"date": MON, "t": fx.et_epoch(MON, "10:00"), "price": 555.2}], "alpaca", None, None, True)
with SRC._client() as c:   # Monday evening: the list is read and kept in the cache
    Al(st).list_contracts(c, "XYZ", MON, FRI, FRI, 565 - max(3, .02 * 555.2) - 1e-6, 565 + max(3, .02 * 555.2) + 1e-6, ("C",))
for f in (HERE / "tmp" / "f3al" / "cache_al" / "contracts").glob("*.json"):
    t = (cal.session_bounds(MON)[1] + timedelta(hours=2)).timestamp(); os.utime(f, (t, t))
print(ask()["result"]["errors"], len(list((HERE / "tmp" / "f3al" / "cache_al" / "contracts").glob("*.json"))), "list in the cache")
if list_says: print(lists(st)["listed_at"].unique().to_list())
print([(d.isoformat(), answer(of(st, d, days=(FRI - d).days))) for d in (TUE, WED, THU)])
