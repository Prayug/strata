"""New York Stock Exchange sessions and flow dates computed from rules alone, as anyone could have written them down in advance.
Unscheduled closures (11 September 2001, state funerals, Hurricane Sandy) are NOT in the schedule: they were not known when a position was taken."""
import numpy as np
from datetime import date, timedelta

def _nth(y, m, wd, n):
    d = date(y, m, 1); d += timedelta((wd - d.weekday()) % 7); return d + timedelta(7 * (n - 1))
def _last(y, m, wd):
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(1); return d - timedelta((d.weekday() - wd) % 7)
def _easter(y):
    a, b, c = y % 19, y // 100, y % 100; d, e = b // 4, b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3; h = (19 * a + b - d - g + 15) % 30; i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451; return date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)
def _obs(d, sat=True):
    if d.weekday() == 5: return d - timedelta(1) if sat else None
    return d + timedelta(1) if d.weekday() == 6 else d
def holidays(y):
    h = [_obs(date(y, 1, 1), sat=False), _nth(y, 2, 0, 3), _easter(y) - timedelta(2), _last(y, 5, 0), _obs(date(y, 7, 4)), _nth(y, 9, 0, 1), _nth(y, 11, 3, 4), _obs(date(y, 12, 25))]
    if y >= 1998: h.append(_nth(y, 1, 0, 3))
    if y >= 2022: h.append(_obs(date(y, 6, 19)))
    return sorted(x for x in h if x)

Y0, Y1 = 1992, 2027
HOL = np.array([x for y in range(Y0, Y1 + 1) for x in holidays(y)], "datetime64[D]")
_all = np.arange(np.datetime64(f"{Y0}-01-01"), np.datetime64(f"{Y1 + 1}-01-01")); _wd = (_all.astype(int) + 3) % 7
SCHED = _all[(_wd < 5) & ~np.isin(_all, HOL)]                                   # every scheduled session
_mon = SCHED.astype("datetime64[M]").astype(int); LAST = np.flatnonzero(np.r_[_mon[1:] != _mon[:-1], True])      # row of the last session of each month
MONTH = _mon[LAST] % 12 + 1; YEAR = _mon[LAST] // 12 + 1970

def third_friday_rows():
    """Row of the monthly expiry session: the third Friday, or the session before it when that Friday is a holiday (April 2000, 2003, 2014, 2019, March 2008)."""
    out = [np.searchsorted(SCHED, np.datetime64(_nth(y, m, 4, 3)), "right") - 1 for y in range(Y0, Y1 + 1) for m in range(1, 13)]; return np.array(out), np.array([m for _ in range(Y0, Y1 + 1) for m in range(1, 13)])
def before_holiday_rows(): return np.searchsorted(SCHED, HOL) - 1                # last session before each scheduled weekday closure
def russell_rows(): 
    """Russell reconstitution: last Friday of June, or the one before when that is the 29th or 30th."""
    out = []
    for y in range(Y0, Y1 + 1):
        d = _last(y, 6, 4); d = d - timedelta(7) if d.day >= 29 else d; out.append(np.searchsorted(SCHED, np.datetime64(d), "right") - 1)
    return np.array(out)
def settle_lag(dates):
    """Trade-to-cash days for US equities: 5 until 6 June 1995, 3 until 4 September 2017, 2 until 27 May 2024, then 1."""
    d = np.asarray(dates, "datetime64[D]"); return np.where(d < np.datetime64("1995-06-07"), 5, np.where(d < np.datetime64("2017-09-05"), 3, np.where(d < np.datetime64("2024-05-28"), 2, 1)))
def next_row(prev_dates): return np.searchsorted(SCHED, np.asarray(prev_dates, "datetime64[D]"), "right")      # the scheduled session after a date
def row_of(dates): return np.searchsorted(SCHED, np.asarray(dates, "datetime64[D]"))
