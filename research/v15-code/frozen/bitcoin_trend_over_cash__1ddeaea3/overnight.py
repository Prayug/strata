"""What money costs or earns overnight, in bp of the money held (PROTOCOL.md, addendum of 18:00).
cash(d): interest of one calendar night that begins on date d, at the US policy rate of the day before. The rate is the official one (BIS table of central bank policy rates)."""
import numpy as np, polars as pl, v15kit as K

def policy(country):
    q = K.ext("part5/policy_rates").filter((pl.col("country") == country) & pl.col("rate").is_not_null()).unique("date").sort("date"); return q["date"].to_numpy().astype("datetime64[D]"), q["rate"].to_numpy().astype(float)

def last(table, d):
    D, R = table; i = np.searchsorted(D, np.asarray(d, "datetime64[D]"), side="left") - 1                          # strictly before d
    return np.where(i >= 0, R[np.maximum(i, 0)], 0.0)

def cash(d): return last(policy("US"), d) * 100 / 360

def span(first, last_):
    """Interest of all nights from date `first` (evening) to date `last_` (morning), one value per pair."""
    a, b = np.asarray(first, "datetime64[D]"), np.asarray(last_, "datetime64[D]"); lo, hi = a.min(), b.max(); day = np.arange(lo, hi + np.timedelta64(1, "D")); s = np.concatenate([[0.0], np.cumsum(cash(day))]); return s[(b - lo).astype(int)] - s[(a - lo).astype(int)]

def add(o, rule, bench=None):
    """The record with interest: the same daily amounts (bp) go to net, gross and the cost variants; the yardstick gets its own amounts, or the rule's when it holds the same money on average."""
    r, b = np.asarray(rule, float), np.asarray(rule if bench is None else bench, float); return {**o, **{k: np.asarray(o[k], float) + r for k in ("net", "net2x", "net4x", "gross")}, "bench": np.asarray(o["bench"], float) + b, "interest": r}
