"""Made-up markets and a short way through the lab. SYNTHETIC."""
import shutil, sys, os, warnings
import numpy as np
from strata.lab import data as D, strategy as St, evidence15 as E15, leaderboard as LB, protocol as P
from strata.lab.registry import Registry
HERE = "@V15_WORK@/work/review_last_lab"
M = D.MINUTES
def days(n, start="2018-01-02"):
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(n), roll="forward")]
def bars_from(ret, gap=None, seed=0, first=100.0):
    """ret [S, 390] log returns per minute; gap [S] overnight"""
    g = np.random.default_rng(seed); S = ret.shape[0]
    gap = np.zeros(S) if gap is None else gap
    day = np.cumsum(ret, axis=1); end = day[:, -1]
    start = np.concatenate([[0.0], np.cumsum(end + np.r_[gap[1:], 0.0])[:-1]]) + gap[0]
    c = first * np.exp(start[:, None] + day)
    o = np.concatenate([(first * np.exp(start))[:, None], c[:, :-1]], axis=1)
    return np.stack([o, np.maximum(o, c) * 1.0001, np.minimum(o, c) * 0.9999, c, np.round(np.exp(g.normal(8, .4, c.shape)))])
def reg(name):
    p = f"{HERE}/reg/{name}"; shutil.rmtree(p, ignore_errors=True)
    return Registry(p)
def one(rule, data, name, full=True):
    """development evaluation, class and verdict"""
    r = reg(name)
    row = St.evaluate(rule, data, registry=r, team="T", family="f", full=full)
    ev = LB.evidence_from(r, "f", row["id"], {"stable": True})
    c = LB.classify(ev); v = ev.verdict_15
    k = row["lookahead_check"]
    print(f"{name}: trades {row['metrics']['trades']}, mean {row['metrics']['mean_bp']:.2f} bp, excess {row['metrics']['excess_mean_bp']:.2f}; passed={k.get('passed')} agreement={k.get('agreement_on_other_prices')} fixed_pattern={k.get('fixed_pattern')} knows_the_days={k.get('knows_the_days')} reads={k.get('reads_its_data')} values={(k.get('signal') or {}).get('values')}")
    print(f"   CLASS {c[0]} | {'; '.join(c[1])[:260]}\n   VERDICT {v['verdict']} | {'; '.join(v['reasons'])[:330]}", flush=True)
    return r, row, c, v
