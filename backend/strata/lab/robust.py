"""Robustness of a configuration: the protocol's neighbourhood rule, cost stress, transfer to the other symbols, and the
data of a parameter heat map. Everything reads recorded evaluations; what has to be evaluated first (a missing neighbour,
another symbol) is evaluated through `strategy.evaluate_grid`, so it is recorded like any other trial.
"""
from __future__ import annotations

import copy

import numpy as np

from strata.lab import protocol as P
from strata.lab.registry import normal_spec, same_trades, spec_hash
from strata.lab.strategy import _set, normalise


def _with(spec: dict, path: str, value) -> dict:
    """The spec with one parameter changed; of a pair, on both legs at once."""
    if spec.get("kind") == "pair":
        from strata.lab.evidence15 import pair_with
        return pair_with(spec, path, value)
    s = copy.deepcopy(spec)
    _set(s, path, value)
    return s


def _normal(spec: dict) -> dict:
    """Reads recorded rows only: a team's custom signal need not be registered here."""
    return normal_spec(spec) if spec.get("kind") == "pair" else normalise(spec, require_registered=False)


def _get(d: dict, path: str):
    cur = d
    for k in path.split("."):
        cur = cur[int(k)] if isinstance(cur, list) else cur[k]
    return cur


def _grids_of(registry, family: str, shash: str) -> list[dict]:
    """Every recorded grid of the family that contains this configuration, the last first."""
    mine = {r["id"] for r in registry.rows(family=family, spec=shash)}
    return [g for g in reversed(registry.grids(family)) if mine & set(g["ids"])]


def _grid_of(registry, family: str, shash: str) -> dict | None:
    """The last recorded grid of the family that contains this configuration."""
    return next(iter(_grids_of(registry, family, shash)), None)


def _normal_values(spec: dict, path: str, values: list) -> list:
    """Axis values as they read in a normalised spec ("15:00" is stored as minute 330)."""
    out = []
    spec = spec["legs"][0] if spec.get("kind") == "pair" else spec
    for v in values:
        s = copy.deepcopy(spec)
        _set(s, path, v)
        try:
            out.append(_get(normalise(s, require_registered=False), path))
        except (ValueError, KeyError):
            out.append(v)
    return out


def neighbours(spec: dict, axes: dict[str, list]) -> list[dict]:
    """The immediate neighbours of a spec in a grid: one step along one axis, every other parameter unchanged."""
    out = []
    for path, values in axes.items():
        cur = _get(spec["legs"][0] if spec.get("kind") == "pair" else spec, path)
        try:
            i = _normal_values(spec, path, values).index(cur)
        except ValueError:
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(values):
                out.append(_with(spec, path, values[j]))
    return out


def stability(registry, family: str, spec: dict, axes: dict[str, list] | None = None) -> dict:
    """The protocol's rule, on development: at least 60% of the immediate neighbours positive after costs, and the
    configuration's own mean at most twice the neighbours' median. Neighbours are looked up among recorded evaluations
    (axes from every grid of the family that holds the configuration, unless given: a last grid over something that changes nothing does not take the place
    of the ones before it). A neighbour that made the same trades is the configuration itself, spelled with a parameter that never binds, and is not counted."""
    if spec.get("kind") == "options_plan":
        return {"stable": None, "reason": "an options plan is run one at a time: no grid of its neighbours is recorded, so the neighbourhood rule says nothing about it"}
    s = _normal(spec)
    h = spec_hash(s)
    if axes is None:
        sets = [g["axes"] for g in _grids_of(registry, family, h)]
        if not sets:
            return {"stable": None, "reason": "this configuration is not part of a recorded grid; give the axes"}
    else:
        sets = [axes]
    own = [r for r in registry.rows(family=family, split="development", spec=h) if r.get("status") == "ok"]
    if not own:
        return {"stable": None, "reason": "no development evaluation of this configuration is recorded"}
    own_mean = own[-1]["metrics"].get("mean_bp")
    found, missing, idle, asked = [], [], 0, {h}
    mine = _trades(registry, own[-1])
    for nb in (n for a in sets for n in neighbours(s, a)):
        try:
            nh = spec_hash(_normal(nb))
        except ValueError:
            continue  # a neighbour that is not a valid spec (an exit before the entry) is not a neighbour
        if nh in asked:
            continue
        asked.add(nh)
        rows = [r for r in registry.rows(family=family, split="development", spec=nh) if r.get("status") == "ok"]
        if rows and mine is not None and (theirs := _trades(registry, rows[-1])) is not None and same_trades(mine, theirs):
            idle += 1
        elif rows:
            found.append({"spec_hash": nh, "mean_bp": rows[-1]["metrics"].get("mean_bp"), "trades": rows[-1]["metrics"].get("trades")})
        else:
            missing.append(nb)
    vals = np.array([f["mean_bp"] if f["mean_bp"] is not None else np.nan for f in found], float)
    if vals.size == 0:
        return {"stable": None, "reason": "no neighbour with trades of its own is recorded" if idle else "no neighbour is recorded", "missing": len(missing), **({"same_trades": idle} if idle else {})}
    share = float(np.mean(np.nan_to_num(vals, nan=-1.0) > 0))
    med = float(np.nanmedian(vals)) if np.isfinite(vals).any() else float("nan")
    ratio_ok = own_mean is not None and np.isfinite(med) and med > 0 and own_mean <= P.STABILITY_MAX_RATIO * med
    # a losing configuration is not "stable" because its neighbours win, and one neighbour is not a neighbourhood
    enough = len(found) >= P.STABILITY_MIN_NEIGHBOURS
    stable = bool(share >= P.STABILITY_MIN_POSITIVE and ratio_ok and own_mean is not None and own_mean > 0 and enough)
    return {"stable": stable, "share_positive": share, "neighbours": len(found), "missing": len(missing), **({"same_trades": idle} if idle else {}), "own_mean_bp": own_mean,
            **({} if enough else {"reason": f"{len(found)} recorded neighbour(s); the rule needs at least {P.STABILITY_MIN_NEIGHBOURS}"}),
            "neighbour_median_bp": med, "own_over_median": (own_mean / med) if med and np.isfinite(med) and own_mean is not None else None, "detail": found}


def _trades(registry, row: dict) -> np.ndarray | None:
    try:
        return registry.trade_vector(row)
    except (KeyError, OSError):
        return None


def cost_stress(row: dict, registry=None) -> dict:
    """Mean per trade at 1x, 2x and 4x the protocol's costs (recorded with every evaluation), and whether it stays positive
    at 2x (needed to be more than exploratory). An options plan has none in basis points; its average trade in dollars, and that of its
    recorded run at twice the slippage (`registry` finds it; None when it was not run), stand under a name of their own."""
    m = row.get("metrics") or {}
    if (row.get("spec") or {}).get("kind") == "options_plan" and "mean_bp" not in m:
        avg = lambda r: ((r.get("metrics") or {}).get("figures") or {}).get("average_pnl")
        x2 = registry.stress_of(row) if registry else None  # at 2x and no other multiple
        return {"1x": None, "2x": None, "4x": None, "optimistic_same_bar": None, "positive_at_2x": bool(x2 and (avg(x2) or 0) > 0),
                "usd_per_trade": {"1x": avg(row), "2x_slippage": avg(x2) if x2 else None}}
    out = {"1x": m.get("mean_bp"), "2x": m.get("mean_bp_2x"), "4x": m.get("mean_bp_4x"), "optimistic_same_bar": m.get("mean_bp_optimistic")}
    out["positive_at_2x"] = bool(out["2x"] is not None and out["2x"] > 0)
    return out


def transfer(spec: dict, data, registry, team: str, family: str, symbols=("SPY", "QQQ", "IWM")) -> dict:
    """The same rules on the other symbols, on development, recorded as trials of the family."""
    from strata.lab.strategy import evaluate_grid
    base = normalise(spec)
    res = evaluate_grid(base, {"symbol": list(symbols)}, data, registry=registry, team=team, family=family, note="cross-symbol transfer")
    return {r["spec"]["symbol"]: {k: (r.get("metrics") or {}).get(k) for k in ("trades", "mean_bp", "mean_bp_2x", "excess_mean_bp")} | {"id": r["id"]} for r in res["rows"]}


def heatmap(registry, family: str, grid: dict, x: str, y: str, fix: dict | None = None, metric: str = "mean_bp") -> dict:
    """A 2-D table of a metric over two axes of a recorded grid; the other axes held at `fix` (default: their first value)."""
    base = normalise(grid["base"], require_registered=False)
    axes = {k: _normal_values(base, k, v) for k, v in grid["axes"].items()}
    fix = {k: (fix or {}).get(k, v[0]) for k, v in axes.items() if k not in (x, y)}
    rows = {r["id"]: r for r in registry.rows(family=family) if r["id"] in set(grid["ids"])}
    Z = np.full((len(axes[y]), len(axes[x])), np.nan)
    for r in rows.values():
        if r.get("status") != "ok":
            continue
        s = r["spec"]
        try:
            if any(_get(s, k) != v for k, v in fix.items()):
                continue
            i, j = axes[y].index(_get(s, y)), axes[x].index(_get(s, x))
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        val = r["metrics"].get(metric)
        Z[i, j] = np.nan if val is None else val
    return {"x": x, "y": y, "x_values": grid["axes"][x], "y_values": grid["axes"][y], "fixed": fix, "metric": metric, "z": [[None if not np.isfinite(v) else round(float(v), 3) for v in row] for row in Z]}
