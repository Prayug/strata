"""SYNTHETIC hand cases: marks, intraday trailing order inside a bar, forced close by the daily limit, position limit, futures day boundary, min days."""
from datetime import date, datetime, timezone, timedelta
from strata.account.simulate import simulate
from strata.account.passrate import pass_rate
S = 50000
def T(day, pnl, h0=14, h1=15, **k):
    d = date.fromisoformat(day)
    return {"entry_time": datetime(d.year, d.month, d.day, h0, tzinfo=timezone.utc).isoformat(), "exit_time": datetime(d.year, d.month, d.day, h1, tzinfo=timezone.utc).isoformat(), "trade_date": day, "pnl": pnl, "costs": 0, "contracts": k.pop("contracts", 1), **k}
def mk(day, h, lo, hi, c):
    d = date.fromisoformat(day); return {"time": datetime(d.year, d.month, d.day, h, 30, tzinfo=timezone.utc).isoformat(), "low": lo, "high": hi, "close": c}
def show(n, o):
    print(n, {k: o.get(k) for k in ("decided", "status", "rule", "day", "balance", "threshold")}, "" if o.get("decided") else {k: (o[k]["status"], o[k]["rule"], o[k]["balance"]) if o.get(k) else None for k in ("conservative", "optimistic")})
R = {"starting_balance": S, "drawdown": {"kind": "trailing_intraday", "amount": 1000}}
# bars: (lo -200, hi +900, close +800) then (lo -150, hi +850, close +500). Hand: bar1 high-first: peak 50900 thr 49900; low 49800 <= 49900 FAIL. low-first: low 49800 > 49000 ok; high -> thr 49900; close 50800 ok. bar2: low 49850 <= 49900 FAIL either order. So decided failed.
show("1 intraday trailing with marks:", simulate(R, [T("2025-03-03", 500, marks=[mk("2025-03-03", 14, -200, 900, 800), mk("2025-03-03", 15, -150, 850, 500)])]))
# one bar only (lo -200, hi 900, close 800), exit +800: conservative fails, optimistic survives -> not decided
show("2 one ambiguous bar:", simulate(R, [T("2025-03-03", 800, marks=[mk("2025-03-03", 14, -200, 900, 800)])]))
# cap: stops_rising_at 0 with intraday trailing 1000: peak 52000 -> thr min(51000, 50000) = 50000
o = simulate({"starting_balance": S, "drawdown": {"kind": "trailing_intraday", "amount": 1000, "stops_rising_at": 0}}, [T("2025-03-03", 2000, mae=0, mfe=2000), T("2025-03-04", -1900, mae=-1900, mfe=0)]); show("3 intraday cap (hand: threshold 50000, balance 50100, alive):", o)
# daily limit stop_for_day: day1 trade A mae -1300 pnl +400 (limit 1000): forced close: conservative at -1300, optimistic at -1000; trade B same day not taken
Rd = {"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "stop_for_day"}, "drawdown": {"kind": "static", "amount": 3000}}
o = simulate(Rd, [T("2025-03-03", 400, 14, 15, mae=-1300, mfe=500), T("2025-03-03", 900, 16, 17, mae=0, mfe=900)]); show("4 stop_for_day (hand: balance 48700 conservative, 49000 at the limit; second trade skipped):", o)
print("   ", {k: o.get(k) for k in ("daily_limit_stops", "trades_not_taken_after_a_stop", "balance_if_forced_closes_filled_at_the_limit")})
# position limit 2: a 3-lot is rejected; two overlapping 1-lots + one more 1-lot while both open -> third rejected
Rp = {"starting_balance": S, "position_limit": {"contracts": 2}}
o = simulate(Rp, [T("2025-03-03", 100, 14, 18), T("2025-03-03", 100, 15, 18), T("2025-03-03", 100, 16, 17), T("2025-03-03", 100, 19, 20, contracts=3), T("2025-03-03", 100, 21, 22, contracts=2)])
print("5 position limit (hand: 2 rejected, balance 50300):", o["trades_over_position_limit"], o["balance"], o["decided"])
# futures: a trade entered Sunday 18:30 New York (23:30 UTC, 2025-03-02) belongs to trade date Monday 03-03; the simulator follows trade_date, not the UTC date
fut = [{"entry_time": "2025-03-02T23:30:00+00:00", "exit_time": "2025-03-03T01:00:00+00:00", "trade_date": "2025-03-03", "pnl": -600, "mae": -600, "mfe": 0, "costs": 0, "contracts": 1},
       {"entry_time": "2025-03-03T15:00:00+00:00", "exit_time": "2025-03-03T16:00:00+00:00", "trade_date": "2025-03-03", "pnl": -500, "mae": -500, "mfe": 0, "costs": 0, "contracts": 1},
       {"entry_time": "2025-03-03T23:30:00+00:00", "exit_time": "2025-03-04T00:30:00+00:00", "trade_date": "2025-03-04", "pnl": -900, "mae": -900, "mfe": 0, "costs": 0, "contracts": 1}]
o = simulate({"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}, fut); show("6 futures day (hand: -600 and -500 are one day: fails 03-03 at the limit 49000):", o)
o = simulate({"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}, [fut[0], fut[2]]); show("   (hand: -600 on 03-03 and -900 on 03-04, different days: alive at 48500):", o)
# min trading days 3, target hit on day 1: passes at the first exit on day 3 whatever that trade did, as long as the balance is still up the target
o = simulate({"starting_balance": S, "profit_target": 1000, "min_trading_days": 3}, [T("2025-03-03", 1500), T("2025-03-04", -100), T("2025-03-05", -100), T("2025-03-06", 500)]); show("7 min days (hand: passes 03-05 with 51300):", o)
# pass-rate interval at the boundary: every start that resolved passed, 6 effective blocks
pr = pass_rate({"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "static", "amount": 2500}}, [T(str(date(2025, 3, 3) + timedelta(days=i)), 800, mae=0, mfe=800) for i in range(30)])
print("8 all 27 resolved starts passed:", pr["interval_95"])
