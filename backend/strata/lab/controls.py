"""Controls: everything of a rule but its reason for trading.

The net result of a rule mixes the market's drift over the hours it holds, the shape its stop, target and trail give to ANY position, and what its signal
knows. A control keeps the first two and drops the third. It replays the rule's OWN exit policy (stop, target, trail, clock exit, early closes, fills
after a hole, costs) bar by bar from another entry, in the same execution kernel. Moving the exit minutes that were OBSERVED onto other days does
not do that: a stop that was hit at 10:12 on a falling day says nothing about where the same stop would have been hit on another day, and the comparison then
credits the stop to the signal.

  matched_entries   the rule's entry minutes and directions, on sessions drawn at random from those where that trade could have been made
  random_direction  the rule's own entries (session and minute), long or short by the toss of a coin
  always_long/short the same clock and exits in every eligible session, whatever the signal said, always in one direction

Draws are block-aware: sessions are resampled in blocks (mean length BOOT_MEAN_BLOCK, the protocol's), so trades of neighbouring days move together, and one
coin is tossed per block. A p-value is (1 + draws at least as good) / (1 + draws): never 0, and with 1,000 draws never below 0.001.

An outcome with no usable exit price (strategy.UNRESOLVED) is no outcome here either, for the control as for the rule.
"""
from __future__ import annotations

import numpy as np

from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.data import HOLE_TOLERANCE, LabData, tape
from strata.research.robust import stationary_indices

CHUNK = 200_000  # trades walked at once
TIE = 1e-9  # bp: a draw this close to the rule's mean is at least as good as it (the same trades summed in another order differ by rounding)


def outcomes(spec: dict, data: LabData, minutes: np.ndarray, rows: np.ndarray, _via=None) -> np.ndarray:
    """[K, 2, R] net bp (1x costs, stop first) of entering at the open of minute minutes[k], long (0) or short (1), in each session of `rows`, held under
    the spec's exits. NaN where that trade cannot be made (the session is over, a range or an ATR is not known by then, no price to fill at) or has no usable
    exit price. For the rule's own minute, direction and session it is the rule's own net figure."""
    minutes, rows = np.asarray(minutes, np.int64), np.asarray(rows, np.int64)
    enter = np.full(len(data), -1)
    enter[rows] = 0
    St._guard(data, enter, _via)
    sym, x, S = spec["symbol"], spec["exit"], len(data)
    b, q, nm = data.symbols[sym], tape(data, sym), data.n_minutes.astype(np.int64)
    O, H, L, C = (np.ascontiguousarray(b.bars[i]) if not b.bars[i].flags.c_contiguous else b.bars[i] for i in range(4))
    parts = [a for k in ("stop", "target", "trail") for a in St._distance(x.get(k), data, sym)]
    out = np.full((minutes.size, 2, rows.size), np.nan)
    c, R = P.COST_BP[sym], max(1, rows.size)
    for j, d in enumerate((1, -1)):
        side = np.full(S, d, np.int64)
        level = St._stop_level(x.get("stop"), data, sym, side)
        ready = St._ready(spec, data, np.full(S, St.NEVER), side)  # the distances and levels exist; whether the range is complete by the minute is asked below
        known = St._range_known(spec, data)
        for a in range(0, minutes.size, max(1, CHUNK // R)):
            part = minutes[a:a + max(1, CHUNK // R)]
            row, ent = np.tile(rows, part.size), np.repeat(part, rows.size)
            ent = np.where(ready[row] & (known[row] <= ent) & (ent < nm[row]), ent, -1)
            xmin = np.full(row.size, -1, np.int64) if x["at"] == "eod" else np.where(x["at"] < nm[row], x["at"], -1).astype(np.int64)
            epx, xpx, _, why, *_ = St._walk_fast(O, H, L, C, q["valid"], q["last"], nm, row, ent, side[row], xmin, *(p[row] for p in parts), level[row], HOLE_TOLERANCE, 1)
            with np.errstate(all="ignore"):
                rel = xpx[0] / epx
                net = d * (rel - 1) * 1e4 - c - c * rel - np.where(why[0] == 1, P.STOP_EXTRA_BP * rel, 0.0)
            out[a:a + part.size, j] = net.reshape(part.size, rows.size)
    return out


def table(spec: dict, data: LabData, r: dict, mask: np.ndarray, _via=None) -> dict:
    """The outcome table of a run: `net` [K, 2, N] over the N sessions of the split, and for each of the rule's n finished trades its row k (entry minute),
    column j (0 long, 1 short) and session i. `net[k, j, i]` is then the rule's own result, trade by trade."""
    ex, rows = r["ex"], np.flatnonzero(mask)
    t = np.flatnonzero(np.isfinite(r["net"][1.0]) & mask)
    minutes, k = np.unique(ex["signal_min"][t], return_inverse=True)
    return {"net": outcomes(spec, data, minutes, rows, _via), "minutes": minutes, "k": k, "j": np.where(ex["direction"][t] > 0, 0, 1), "i": np.searchsorted(rows, t),
            "actual": r["net"][1.0][t]}


def p_at_least(draws: np.ndarray, actual: float) -> float | None:
    """(1 + draws at least as good as the actual figure) / (1 + draws)."""
    d = draws[np.isfinite(draws)]
    return float((1 + np.sum(d >= actual - TIE)) / (1 + d.size)) if d.size else None


def _drawn(means: np.ndarray, actual: float) -> dict:
    d = means[np.isfinite(means)]
    return {"p": p_at_least(means, actual), "mean_bp": float(d.mean()) if d.size else None, "range_95": [float(v) for v in np.quantile(d, [0.025, 0.975])] if d.size else None, "draws": int(d.size)}


def policy_controls(tb: dict, draws: int = P.PLACEBO_DRAWS, block: float = P.BOOT_MEAN_BLOCK, seed: int = 23) -> dict:
    """The three comparisons, from the outcome table of a run (`table`). Each p is one-sided: how often the control does at least as well as the rule."""
    net, k, j, actual = tb["net"], tb["k"], tb["j"], tb["actual"]
    n = actual.size
    if n < 2:
        return {"trades": int(n), "matched_entries": None, "random_direction": None, "always_long": None, "always_short": None}
    pool = np.flatnonzero(np.isfinite(net).any(axis=(0, 1)))  # sessions where at least one of these trades could have been made and closed
    T, i, N, mean = net[:, :, pool], np.searchsorted(pool, tb["i"]), pool.size, float(actual.mean())
    rng = np.random.default_rng(seed)
    per = max(1, 2_000_000 // max(N, n))
    moved, tossed, versus = [], [], {0: [], 1: []}
    weight = np.bincount(k, minlength=T.shape[0]).astype(float)
    # one session's result of "always long (short) at the rule's clock": the average over the rule's own entry minutes, as often as it used each
    always = []
    for side in (0, 1):
        ok = np.isfinite(T[:, side])
        w = weight @ ok
        with np.errstate(all="ignore"):
            always.append(np.where(w > 0, weight @ np.where(ok, T[:, side], 0.0) / w, np.nan))
    vec = np.full(N, np.nan)
    vec[i] = actual
    here, there = T[k, j, i], T[k, 1 - j, i]
    traded = np.isfinite(vec)
    with np.errstate(all="ignore"):
        for a in range(0, draws, per):
            m = min(per, draws - a)
            idx = stationary_indices(N, block, m, rng)  # the calendar resampled in blocks: the trade planned for day i is made on day idx[i]
            v = T[k[None, :], j[None, :], idx[:, i]]
            cnt = np.isfinite(v).sum(axis=1)
            moved.append(np.where(cnt > 0, np.nansum(v, axis=1) / cnt, np.nan))
            new = rng.random((m, N)) < 1.0 / max(1.0, block)
            new[:, 0] = True
            start = np.maximum.accumulate(np.where(new, np.arange(N)[None, :], 0), axis=1)
            keep = np.take_along_axis(rng.random((m, N)) < 0.5, start, axis=1)[:, i]  # one coin per block
            v = np.where(keep, here[None, :], there[None, :])
            cnt = np.isfinite(v).sum(axis=1)
            tossed.append(np.where(cnt > 0, np.nansum(v, axis=1) / cnt, np.nan))
            nt = traded[idx].sum(axis=1)
            rule = np.where(nt > 0, np.nansum(vec[idx], axis=1) / nt, np.nan)
            for side in (0, 1):
                z = always[side][idx]
                versus[side].append(rule - np.nansum(z, axis=1) / np.isfinite(z).sum(axis=1))
        flat = {}
        for side, name in ((0, "always_long"), (1, "always_short")):
            m_all, same = float(np.nanmean(always[side])) if np.isfinite(always[side]).any() else float("nan"), T[k, side, i]
            diff, b = mean - m_all, np.concatenate(versus[side])
            flat[name] = {"mean_bp": m_all, "sessions": int(np.isfinite(always[side]).sum()), "same_entries_mean_bp": float(np.nanmean(same)) if np.isfinite(same).any() else None,
                          "rule_minus_mean_bp": diff, "p": p_at_least(b - diff, diff)}
    return {"trades": int(n), "rule_mean_bp": mean, "eligible_sessions": int(N), "split_sessions": int(net.shape[2]), "block_sessions": float(block),
            "matched_entries": _drawn(np.concatenate(moved), mean), "random_direction": _drawn(np.concatenate(tossed), mean), **flat,
            "method": "the rule's own stop, target, trail and clock exit replayed bar by bar; sessions and coins drawn in blocks; p = (1 + draws at least as good) / (1 + draws)"}


def random_entries(tb: dict, draws: int = P.PLACEBO_DRAWS, seed: int = 13) -> dict:
    """The protocol's matched random-entry placebo with the exits replayed: each draw makes the rule's trades on sessions drawn at random, one by one, from
    the whole split. `p_blocks` is the same question with the sessions drawn in blocks (`policy_controls`)."""
    net, k, j, n = tb["net"], tb["k"], tb["j"], tb["actual"].size
    if n < 2:
        return {"p": None, "draws": 0}
    rng, N, mean = np.random.default_rng(seed), net.shape[2], float(tb["actual"].mean())
    means = np.full(draws, np.nan)
    for a in range(draws):
        v = net[k, j, rng.choice(N, size=n, replace=n > N)]
        if np.isfinite(v).any():
            means[a] = np.nanmean(v)
    d = _drawn(means, mean)
    return {"p": d["p"], "placebo_mean_bp": d["mean_bp"], "placebo_95": d["range_95"], "draws": d["draws"], "exits": "replayed"}
