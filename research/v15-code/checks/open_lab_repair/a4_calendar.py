"""Ordinary calendar rules that say they are one, written the ways an assistant writes them; and what ordinary helpers cost in the count. SYNTHETIC."""
from lib import *
import calendar, logging, datetime as dt, dataclasses, enum, functools, re
from zoneinfo import ZoneInfo
import polars as pl
S = 1540
g = np.random.default_rng(5)
ret = g.normal(0, 4e-4, (S, M))
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, S), 5)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 5")
LOG = logging.getLogger("my.signals"); LOG.addHandler(logging.StreamHandler())
long = lambda d, on: (np.where(on, 30, -1), np.ones(len(d), int))
def weekday(d, sym, p):
    """long on Mondays"""
    return long(d, np.array([dt.date.fromisoformat(str(x)).weekday() == 0 for x in d.dates]))
def third_friday(d, sym, p):
    out = []
    for x in d.dates.astype(str):
        y, mo, da = map(int, x.split("-")); c = calendar.monthcalendar(y, mo)
        fr = [w[calendar.FRIDAY] for w in c if w[calendar.FRIDAY]]
        out.append(da == fr[2])
    return long(d, np.array(out))
def polars_month_end(d, sym, p):
    s = pl.Series("d", d.dates).to_frame().with_columns(pl.col("d").dt.month_end().alias("e"), pl.col("d").dt.strftime("%Y-%m").alias("k"))
    s = s.with_columns(pl.col("d").rank("ordinal", descending=True).over("k").alias("r"))
    return long(d, (s["r"] <= 3).to_numpy())
def turn(d, sym, p):  # last two and first three sessions of a month
    mo = d.dates.astype("datetime64[M]").astype(int); n = len(mo)
    first = np.array([i < 3 or mo[i - 3] != mo[i] for i in range(n)]); last = np.array([(mo[i + 1:i + 3] != mo[i]).any() for i in range(n)])
    return long(d, first | last)
def holiday_eve(d, sym, p):  # the session before a holiday, from Strata's own exchange calendar
    from strata.data import calendar as cal
    out = []
    for x in d.dates.astype(str):
        t = dt.date.fromisoformat(x) + dt.timedelta(days=1)
        while t.weekday() > 4: t += dt.timedelta(days=1)
        out.append(not cal.is_trading_day(t))
    return long(d, np.array(out))
def fri_oex(d, sym, p):
    x = d.dates.astype("datetime64[D]"); wd = (x.astype(int) + 3) % 7; day = (x - x.astype("datetime64[M]")).astype(int) + 1
    return long(d, (wd == 4) & (day >= 15) & (day <= 21))
def sell_in_may(d, sym, p):
    mo = d.dates.astype("datetime64[M]").astype(int) % 12 + 1
    return long(d, ~np.isin(mo, [5, 6, 7, 8, 9, 10]))
def tuesday_down(d, sym, p):  # Tuesdays after a down first half hour (a calendar rule with a look at the price)
    b = d.symbols[sym]; wd = (d.dates.astype("datetime64[D]").astype(int) + 3) % 7
    return np.where((wd == 1) & (b.close[:, 29] < b.open[:, 0]), 30, -1), np.ones(len(d), int)
def logged(d, sym, p):
    b = d.symbols[sym]; LOG.debug("asked for %s", sym)
    return np.full(len(d), 30), np.where(b.close[:, 29] > b.open[:, 0], 1, -1)
@dataclasses.dataclass(frozen=True)
class Config:
    at: int = 30
    until: int = 29
CFG = Config()
class Side(enum.IntEnum):
    LONG = 1
    SHORT = -1
def configured(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), CFG.at), np.where(b.close[:, CFG.until] > b.open[:, 0], int(Side.LONG), int(Side.SHORT))
NY = ZoneInfo("America/New_York"); PAT = re.compile(r"\d+")
def zoned(d, sym, p):
    b = d.symbols[sym]; dt.datetime(2020, 1, 2, tzinfo=NY); PAT.match("1")
    return np.full(len(d), 30), np.where(b.close[:, 29] > b.open[:, 0], 1, -1)
from scipy import stats as sps, signal as sig
def with_scipy(d, sym, p):
    b = d.symbols[sym]; z = sps.zscore(np.nan_to_num(b.close[:, :30]), axis=1); f = sig.lfilter([0.5, 0.5], [1.0], np.nan_to_num(b.close[:, :30]), axis=1)
    return np.full(len(d), 30), np.where(f[:, -1] > b.open[:, 0], 1, -1)
def dyn(d, sym, p):
    b = d.symbols[sym]; o = getattr(b, "open"); c = getattr(b, "close")
    return np.full(len(d), 30), np.where(c[:, 29] > o[:, 0], 1, -1)
class Ma:
    def __init__(self, n): self.n = n
    def __call__(self, d, sym, p):
        b = d.symbols[sym]; self.last = float(np.nan_to_num(b.close[0, self.n]))
        return np.full(len(d), 30), np.where(b.close[:, self.n] > b.open[:, 0], 1, -1)
for name, f, cal in (("weekday", weekday, "Mondays"), ("third_friday", third_friday, "third Fridays"), ("polars_month_end", polars_month_end, "last three sessions of the month"), ("turn", turn, "turn of the month"),
                     ("holiday_eve", holiday_eve, "the session before a holiday"), ("fri_oex", fri_oex, "expiry Fridays"), ("sell_in_may", sell_in_may, "November to April"), ("tuesday_down", tuesday_down, "Tuesdays"),
                     ("tuesday_down_unsaid", tuesday_down, None), ("logged", logged, None), ("configured", configured, None), ("zoned", zoned, None), ("with_scipy", with_scipy, None), ("dyn", dyn, None), ("Ma", Ma(20), None)):
    St.register_signal(name, calendar=cal)(f)
    try:
        a = St.audit_signal(name, {}, "SPY", m)
        print(f"{name}: passed {a.get('passed')} values {a['signal']['values']} calendar {a.get('calendar')} agreement {a.get('agreement_on_other_prices')} fixed {a.get('fixed_pattern')} reads {a.get('reads_its_data')} {str(a.get('reason') or '')[:220]}", flush=True)
    except Exception as err:
        import traceback; print(f"{name}: CRASH {type(err).__name__}: {str(err)[:200]}"); traceback.print_exc(limit=-3)
