"""SPY: buy at the 16:00 close of the session before a scheduled US jobs report, ISM manufacturing report or GDP release, sell at the next 09:30 open. About 34 nights a year, one unit of capital, no leverage, flat otherwise.
The night therefore holds the 08:30 releases (jobs, GDP) and ends half an hour before the 10:00 one (ISM). Two events on one day are one trade. Costs 0.5 bp a side; the dividend goes to the holder when the next day is ex.
Self-contained second implementation: it shares no code with fams.py. Its release dates (1994 to 2024: BLS, BEA, Federal Reserve, ISM by rule) are written in evn_dates.py beside it. A release on a day the stock market is closed (Good Friday, for example 2023-04-07) is not traded.
Benchmark: the same window on nights before days without any of these releases, CPI, PPI (dates known from 2010) or a Fed statement, matched on weekday and on the tercile of the VIX close of the evening before among all
closes since 1990 up to then; same number of nights, same costs.
Run: v15run lead_evn_release_night.py"""
import datetime as DT, os, sys
import numpy as np, polars as pl, v15kit as K
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evn_dates import DATES      # frozen together with this file
FAMILY = 'evn_release_night'; KIND = 'series'
SPEC = {'rule': 'night', 'sym': 'SPY', 'data': 'daily', 'ev': ['nfp', 'ism', 'gdp'], 'enter': 'close', 'exit': 'open', 'vix': 'all'}


def run(spec=SPEC) -> dict:
    d = K.load_daily((spec['sym'],)); s = spec['sym']; by = {t: {DT.date.fromisoformat(x) for x in v} for t, v in DATES.items()}
    k = d['dates'] >= np.datetime64(str(min(min(v) for v in by.values()))); day = d['dates'][k]; night = d[f'{s}.on'][k] * 1e4; op, div = d[f'{s}.o'][k], d[f'{s}.div'][k]; pc = np.concatenate([[np.nan], d[f'{s}.c'][:-1]])[k]; pday = np.concatenate([d['dates'][:1] - np.timedelta64(1, 'D'), d['dates'][:-1]])[k]
    has = lambda types: np.array([any(x in by.get(t, ()) for t in types) for x in day.tolist()]); ev = has(spec['ev']); quiet = ~has(list(by))
    v = K.ext('part1/cboe_VIX').sort('date').select('date', 'close').drop_nulls(); vd, vc = v['date'].to_numpy().astype('datetime64[D]'), v['close'].to_numpy().astype(float); ter = np.zeros(day.size, int)
    for i, x in enumerate(pday): n = np.searchsorted(vd, x, side='right'); a, b = np.quantile(vc[:n], [1 / 3, 2 / 3]); ter[i] = int(vc[n - 1] > a) + int(vc[n - 1] > b)
    wd = (day.astype(int) + 3) % 7; cost = 2 * K.COST[s]; ok = np.isfinite(night); bench = np.zeros(day.size)
    for w in range(5):
        for q in range(3):
            e, r = ev & ok & (wd == w) & (ter == q), quiet & ok & (wd == w) & (ter == q)
            if e.any(): r = r if r.sum() >= 8 else quiet & ok & (wd == w); bench[r] += e.sum() / r.sum() * (night[r] - cost)
    leg = lambda m: np.where(ev, night - cost * m, 0.0)
    tr = [{'open': f'{pday[i]} 16:00', 'close': f'{day[i]} 09:30', 'instrument': s, 'side': 1, 'size': 1.0, 'entry': float(pc[i]), 'exit': float(op[i]), 'dividend': float(div[i]), 'cost': cost, 'net': float(night[i] - cost)} for i in np.flatnonzero(ev & ok)]
    return {'dates': day, 'net': leg(1), 'net2x': leg(2), 'net4x': leg(4), 'gross': np.where(ev, night, 0.0), 'bench': bench, 'traded': ev & ok, 'bets': len(tr), 'ann': 252, 'trades': tr, 'audit': {'passed': True, 'note': 'calendar only'}}


if __name__ == '__main__':
    r = run(SPEC); x = np.nan_to_num(r['net']); n = np.array([t['net'] for t in r['trades']]); print({'nights': r['bets'], 'net bp a night': round(float(n.mean()), 3), 'net per day': round(float(x.mean()), 5), 'excess per day': round(float((x - r['bench']).mean()), 5), 'x2 per day': round(float(np.nan_to_num(r['net2x']).mean()), 5), 'first': r['trades'][0], 'last': r['trades'][-1]})
