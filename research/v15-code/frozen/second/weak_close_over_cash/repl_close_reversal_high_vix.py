"""Independent replication, written from the rule in words and the raw tables only (numpy and polars, no research kit).

Rule: SPY, QQQ, IWM separately. Ten minutes before the end of the session (15:50 New York, 12:50 on a short day) take the high and the low
of the day so far and the last price from the one-minute bars that are over. Last price in the lowest 30% of that range (and, in the VIX
variation, VIX closing at 20 or more in the session before): be long one third of the capital from this close to the next one. Condition
true again: keep, never add. Condition false: sell at that close. Fill = official close of us_daily.parquet.
Cost per side on the third that is traded: 0.5 bp (IWM 1.0). Idle money earns nothing.

run(root, ext_splits, accounting, window) -> dates (days since 1970), net and bench (bp of capital per day), traded, trades and more.
  accounting "thirds": every night held earns one third of that day's total return (the sentence "weights are thirds of one unit").
  accounting "shares": the shares bought at the entry are kept, so the weight drifts with the price (what an account would really show).
  window: None (every session of the table) or ("YYYY-MM-DD", "YYYY-MM-DD"); the benchmark uses the average exposure inside it.
  traded: a position was carried into that day. The cost of an order given on a day without a position is in net all the same.
  trades: every trade that touches the window (exit_day None: still open at the end of the table, no exit cost); counts: inside the window.
  A day without minute bars gives no signal, so a position is sold at that close; a day without an official close allows no order at all.
  To judge later years, give a root that also holds the sessions before them and cut with `window`: a position open at the turn of the year is
  then carried over, and the VIX and the close before the first day are known.
"""
import os
import numpy as np, polars as pl

FUNDS = ("SPY", "QQQ", "IWM")
COST_BP = (0.5, 0.5, 1.0)
WEIGHT = 1.0 / 3.0
LOWEST = 0.30         # part of the range counted from the low; the border itself belongs to it
BEFORE_END = 10       # minutes between the decision and the end of the session
VIX_MIN = 20.0        # VIX close of the session before must be at least this


def _daily(root, symbol, columns):
    t = pl.read_parquet(os.path.join(root, "us_daily.parquet"), columns=["symbol", "date"] + columns)
    t = t.filter(pl.col("symbol") == symbol).sort("date")
    day = t["date"].cast(pl.Int32).to_numpy().astype(np.int64)
    if len(np.unique(day)) != len(day): raise ValueError(f"{symbol}: a date appears twice in us_daily")
    return day, [t[c].to_numpy().astype(float) for c in columns]


def _on(sessions, day, values, empty=np.nan):
    """values of a daily table put on the session list; a session without a row gets `empty`."""
    out = np.full(len(sessions), empty)
    k = np.searchsorted(day, sessions); k = np.minimum(k, len(day) - 1)
    hit = day[k] == sessions
    out[hit] = values[k[hit]]
    return out


def decision_state(root, symbol, minutes):
    """High and low of the day so far, last price, and its age in minutes, from the bars that are over at the decision."""
    bars = np.load(os.path.join(root, "us_1m", f"{symbol}.npy"), mmap_mode="r")
    n, m = bars.shape[1], bars.shape[2]
    over = np.arange(m)[None, :] < (minutes - BEFORE_END)[:, None]
    high = np.fmax.reduce(np.where(over, bars[1], np.nan), axis=1)
    low = np.fmin.reduce(np.where(over, bars[2], np.nan), axis=1)
    close = np.where(over, bars[3], np.nan)
    there = np.isfinite(close)
    k = m - 1 - np.argmax(there[:, ::-1], axis=1)
    last = np.where(there.any(axis=1), close[np.arange(n), k], np.nan)
    age = np.where(there.any(axis=1), (minutes - BEFORE_END) - 1 - k, -1)
    return high, low, last, age


def vix_of_session_before(root, sessions):
    """VIX close of the exchange session before each session (for the first one: the last SPY day before the table starts)."""
    vday, (vclose,) = _daily(root, "VIX", ["close"])
    sday, _ = _daily(root, "SPY", ["close"])
    before = np.empty(len(sessions), np.int64); before[1:] = sessions[:-1]
    earlier = sday[sday < sessions[0]]
    before[0] = earlier[-1] if len(earlier) else sessions[0] - 1
    return _on(before, vday, vclose)


def run(root, ext_splits=("dev",), accounting="thirds", window=None):
    root = str(root)
    cal = np.load(os.path.join(root, "us_1m", "cal.npz"))
    sessions = cal["dates"].astype(np.int64); minutes = cal["nm"].astype(np.int64); n = len(sessions)
    if (np.diff(sessions) <= 0).any(): raise ValueError("sessions are not in order")
    vix = vix_of_session_before(root, sessions) if VIX_MIN is not None else np.full(n, np.nan)
    keep = np.ones(n, bool)
    if window is not None:
        a, b = (np.datetime64(x, "D").astype(np.int64) for x in window); keep = (sessions >= a) & (sessions <= b)
    count = dict(decisions=0, no_decision=0, no_vix=0, no_fill=0, stale_last_price=0, border=0)
    held_into = np.zeros((n, 3)); pnl = np.zeros((n, 3)); cost = np.zeros((n, 3)); order = np.zeros((n, 3), bool)
    fund_return = np.full((n, 3), np.nan); signal = np.zeros((n, 3), bool); trades = []
    for j, symbol in enumerate(FUNDS):
        day, (px, dv) = _daily(root, symbol, ["close", "div"])
        close = _on(sessions, day, px); div = np.nan_to_num(_on(sessions, day, dv, 0.0))
        high, low, last, age = decision_state(root, symbol, minutes)
        prior = day < sessions[0]
        prev = px[prior][-1] if prior.any() else np.nan          # close before the first session, for the benchmark only
        cash = 0.0; holding = None
        for t in range(n):
            # 1. the day's result of what was carried into it
            cash += div[t]
            if np.isfinite(close[t]):
                if np.isfinite(prev): fund_return[t, j] = 1e4 * ((close[t] + cash) / prev - 1.0)
                if holding is not None:
                    held_into[t, j] = 1.0 if accounting == "thirds" else prev / holding["entry"]
                    pnl[t, j] = WEIGHT * held_into[t, j] * fund_return[t, j]
                    holding["bp"] += pnl[t, j]; holding["nights"] += 1; holding["div"] += cash
            elif holding is not None: held_into[t, j] = 1.0
            # 2. the decision ten minutes before the end
            width = high[t] - low[t]; known = np.isfinite(last[t]) and np.isfinite(width) and width > 0
            count["decisions"] += int(keep[t])
            if not known: count["no_decision"] += int(keep[t])
            else:
                if age[t] > 0: count["stale_last_price"] += int(keep[t])
                if abs((last[t] - low[t]) - LOWEST * width) < 1e-6: count["border"] += int(keep[t])
            want = bool(known and (last[t] - low[t]) <= LOWEST * width + 1e-9)
            if VIX_MIN is not None:
                if not np.isfinite(vix[t]): count["no_vix"] += int(keep[t]); want = False
                else: want = want and vix[t] >= VIX_MIN
            signal[t, j] = want
            # 3. the order in the closing auction
            if want != (holding is not None):
                if not np.isfinite(close[t]): count["no_fill"] += int(keep[t])      # no official close: nothing can be done today
                elif want:
                    fee = WEIGHT * COST_BP[j]; order[t, j] = True; cost[t, j] += fee
                    holding = dict(fund=symbol, entry_day=int(sessions[t]), entry=float(close[t]), exit_day=None, exit=None, nights=0, div=0.0, bp=-fee)
                else:
                    size = 1.0 if accounting == "thirds" else close[t] / holding["entry"]
                    fee = WEIGHT * COST_BP[j] * size; order[t, j] = True; cost[t, j] += fee
                    holding["bp"] -= fee; holding["exit_day"] = int(sessions[t]); holding["exit"] = float(close[t])
                    trades.append(holding); holding = None
            if np.isfinite(close[t]): prev = close[t]; cash = 0.0
        if holding is not None: trades.append(holding)               # still open at the end of the table: exit_day stays None
    exposure = WEIGHT * held_into
    possible = keep.copy(); possible[0] = False                      # nothing can be held into the first session of the table
    average = exposure[possible].mean(axis=0)
    bench = np.where(possible, np.nan_to_num(fund_return) @ average, 0.0)
    first, final = int(sessions[keep][0]), int(sessions[keep][-1])
    trades = [x for x in trades if x["entry_day"] <= final and (x["exit_day"] is None or x["exit_day"] >= first)]
    trades.sort(key=lambda x: (x["entry_day"], x["fund"]))
    return dict(dates=sessions[keep], net=(pnl - cost).sum(axis=1)[keep], bench=bench[keep],
                traded=(held_into > 0).any(axis=1)[keep], trades=trades,
                gross=pnl.sum(axis=1)[keep], cost=cost.sum(axis=1)[keep], by_fund=(pnl - cost)[keep], held_into=held_into[keep],
                orders=order[keep], signal=signal[keep], fund_return=fund_return[keep], average_exposure=average, counts=count)


if __name__ == "__main__":
    import sys
    out = run(sys.argv[1])
    print(len(out["dates"]), "sessions;", len(out["trades"]), "trades; mean net bp a day", round(float(out["net"].mean()), 4), out["counts"])
