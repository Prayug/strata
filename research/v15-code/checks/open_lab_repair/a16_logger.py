"""A signal that writes a line to its module's log; and the session before a holiday, asked of Strata's own exchange calendar. SYNTHETIC."""
from lib import *
import logging, datetime as dt
S = 1540; g = np.random.default_rng(5)
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(g.normal(0, 4e-4, (S, M)), g.normal(0, .004, S), 5)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 5")
LOG = logging.getLogger("my.signals")
def logged(d, sym, p):
    b = d.symbols[sym]; LOG.debug("asked for %s", sym)
    return np.full(len(d), 30), np.where(b.close[:, 29] > b.open[:, 0], 1, -1)
from strata.lab.data import cal
def holiday_eve(d, sym, p):
    out = []
    for x in d.dates.astype(str):
        t = dt.date.fromisoformat(x) + dt.timedelta(days=1)
        while t.weekday() > 4: t += dt.timedelta(days=1)
        out.append(not cal.is_trading_day(t))
    return np.where(np.array(out), 30, -1), np.ones(len(d), int)
for name, f, k in (("logged", logged, {}), ("holiday_eve", holiday_eve, {"calendar": "the session before an exchange holiday"})):
    try:
        St.register_signal(name, **k)(f); a = St.audit_signal(name, {}, "SPY", m)
        print(f"{name}: passed {a.get('passed')} values {a['signal']['values']} calendar {a.get('calendar')} fixed {a.get('fixed_pattern')} {str(a.get('reason') or '')[:160]}", flush=True)
    except Exception as err: print(f"{name}: {type(err).__name__}: {str(err)[:200]}")
