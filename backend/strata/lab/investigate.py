"""A bounded investigation: the lab driven by a language model (or a person) inside the application.

An investigation is one question ("find intraday strategies for SPY that ...") answered by a fixed amount of research: at
most so many hypothesis families, configurations and seconds of calculation, fixed when it starts. Each family is
pre-registered (hypothesis, mechanism, what would refute it) before its grid runs; the grid runs on development only; a
family puts forward at most 3 candidates, each evaluated once on validation; the conclusion classifies every family with
`leaderboard.classify` and writes one finding per family, rejected ones included. The holdout is not part of an
investigation: the user spends it from the findings page (`spend_holdout`), once per frozen candidate.

Where it is stored. Every evaluation goes to the SHARED registry (`<data>/lab`, the same one research teams use), with the
family named `<investigation id>:<family name>` and the team `investigation <id>`: the program-wide trial count
(`registry.count()`), the cross-family candidate limit, Benjamini-Hochberg across candidates and the deflated Sharpe ratio
then count every configuration any investigation ever ran. The investigation's own folder,
`<data>/lab/investigations/<id>/`, holds `events.jsonl` (append-only, hash-chained like the registry: start, each family,
each candidate, the conclusion, a holdout) and `state.json`, a summary rebuilt from the events for listings (a cache, never
the record).

Limits are enforced before anything runs: a grid larger than the configurations left, or whose estimated time exceeds the
seconds left, is refused; time is measured and charged after each call (a call already running is not stopped, so the
seconds used can end slightly above the limit, and then every further call is refused).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab.registry import GENESIS, Registry, canonical, spec_hash, trades_sha

DEFAULTS = {"families": 8, "configurations": 4_000, "seconds": 300.0, "candidates_per_family": 3}
HARD_CAPS = {"families": 12, "configurations": 10_000, "seconds": 900.0, "candidates_per_family": P.MAX_CANDIDATES_PER_FAMILY}
MAX_GRID = 2_500  # configurations in one family's grid, whatever the budget
SECONDS_PER_CONFIG = 0.006  # a cautious estimate before anything was measured in this process (measured: 2-4 ms on the real history)
FULL_EVAL_SECONDS = 3.0  # one evaluation with its bootstrap and placebo (measured 0.7-0.9 s), plus the family-wise test
TEXT = {"question": 2000, "title": 120, "name": 40, "hypothesis": 1500, "mechanism": 1500, "refutation": 1500}
INV_ID = re.compile(r"^i[0-9]{8}-[0-9a-f]{6}$")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
CONFIRM = "evaluate the holdout once"  # what the findings page sends when the user spends a holdout
HOLDOUT_CLASSES = ("Promising but unvalidated",)  # the only class whose next step is the holdout

_rate = {"seconds": 0.0, "configs": 0}  # measured speed of grids in this process, for the estimate


class LabError(Exception):
    """A request the investigation refuses. Nothing was evaluated."""

    def __init__(self, kind: str, message: str, hint: str = ""):
        super().__init__(message)
        self.kind, self.message, self.hint = kind, message, hint


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _r(x: Any, n: int = 3) -> Any:
    if x is None or isinstance(x, (bool, str)):
        return x
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (list, tuple)):
        return [_r(v, n) for v in x]
    try:
        f = float(x)
    except (TypeError, ValueError):
        return x
    return round(f, n) if np.isfinite(f) else None


def default_root() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir / "lab"


class Lab:
    """The registry folder and the data an investigation runs on. `data` is a LabData or a function returning one (default:
    the stored history of SPY, QQQ and IWM through `lab.data.load`, cached on disk). Nothing is created until it is needed:
    reading an empty lab creates no folder."""

    def __init__(self, root: Path | str | None = None, data: Any = None):
        self.root = Path(root) if root is not None else default_root()
        self._data = data
        self._registry: Registry | None = None

    @property
    def registry(self) -> Registry:
        if self._registry is None:
            self._registry = Registry(self.root)
            self._registry.dates = self.calendar  # the session dates its rows are lined up by (stats.align), where a calendar is stored
        return self._registry

    def exists(self) -> bool:
        return (self.root / "registry.jsonl").exists() or (self.root / "investigations").exists()

    def data(self):
        if self._data is None:
            from strata.lab import data as D
            self._data = D.load()
        if callable(self._data):
            self._data = self._data()
        return self._data

    # ------------------------------------------------------------------ investigation files
    def folder(self, inv: str) -> Path:
        if not isinstance(inv, str) or not INV_ID.match(inv):
            raise LabError("not_found", f"{inv!r} is not an investigation id (they look like i20261211-1a2b3c).")
        return self.root / "investigations" / inv

    @contextmanager
    def _locked(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        fh = open(folder / ".lock", "a+")
        try:
            try:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            except (ImportError, OSError):
                pass
            yield
        finally:
            fh.close()

    def read_only(self) -> str | None:
        """Why this lab's record cannot be added to, or None when it can. A merged program record (`program.json`, written by
        `python -m strata.lab merge`) is read, never written: every evaluation is refused there (users r2 A16: an investigation
        started on such a copy showed "not concluded yet" and nothing said it could never run)."""
        if (self.root / "program.json").exists():
            return ("this copy's lab record is a merged program record: it can be read but not added to, so no evaluation can be "
                    "recorded here (research is evaluated in a team's registry and merged again)")
        return None

    def read_only_help(self) -> str | None:
        """What the owner can do about a read-only record, in plain words (V13 fix9, contract C-B), or None when it can be added to.
        The page said only "a merged program record" under 177 rows; the report told the owner to move the folder aside."""
        if not self.read_only():
            return None
        return (f"This research record was put together from several research teams' own records, so it can be read here but nothing new can "
                f"be added to it. To ask questions of your own, quit Strata, then move the folder {self.root} aside (for example rename it "
                f"to {self.root.name}-night) and start Strata again: it then starts an empty record of your own, and the findings listed "
                f"here are no longer shown.")

    def events(self, inv: str) -> list[dict]:
        f = self.folder(inv) / "events.jsonl"
        if not f.exists():
            raise LabError("not_found", f"There is no investigation {inv}.")
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()]

    def append(self, inv: str, row: dict) -> dict:
        """One chained line, as the registry writes them (call with the investigation's lock held)."""
        f = self.folder(inv) / "events.jsonl"
        seq, prev = 0, GENESIS
        if f.exists() and f.stat().st_size:
            last = f.read_bytes().rstrip(b"\n").split(b"\n")[-1]
            seq, prev = int(json.loads(last)["seq"]), hashlib.sha256(last).hexdigest()[:16]
        out = {"seq": seq + 1, "prev": prev, "time": _now(), **row}
        with open(f, "a") as fh:
            fh.write(canonical(out) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        return out

    def verify(self, inv: str) -> dict:
        prev, n, bad = GENESIS, 0, None
        for raw in (self.folder(inv) / "events.jsonl").read_bytes().splitlines():
            if not raw.strip():
                continue
            n += 1
            row = json.loads(raw)
            if bad is None and (row.get("prev") != prev or row.get("seq") != n):
                bad = n
            prev = hashlib.sha256(raw).hexdigest()[:16]
        return {"lines": n, "intact": bad is None}

    def investigations(self) -> list[str]:
        d = self.root / "investigations"
        return sorted((p.name for p in d.iterdir() if INV_ID.match(p.name) and (p / "events.jsonl").exists()), reverse=True) if d.exists() else []

    def save_calendar(self, data, split: str) -> None:
        """The session dates a split's vectors are indexed by, for charts (the registry stores vectors, not dates)."""
        f = self.root / "calendars" / f"{data.fingerprint.replace(':', '_')}-{split}.json"
        if f.exists():
            return
        v, mask = P.view(data, split, "evaluation_officer" if split == "holdout" else "research")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps([str(x) for x in v.dates[mask]]))
        os.replace(tmp, f)

    def calendar(self, fingerprint: str, split: str) -> list[str] | None:
        """The session dates a split's vectors are indexed by. A record merged from a team's registry stores no calendar of its
        own (users r2 A15: its validation curve was plotted against session numbers read as Unix seconds, "31 Dec 1969"); the
        lab's data cache of the same fingerprint (`<data>/cache/lab/<fingerprint>`, written by `data.load`) holds the session
        dates, and the split's mask (`protocol.split_mask`, the embargo included) gives the same sessions `save_calendar` writes.
        The caller uses the dates only when their count equals the vector's length."""
        fp = str(fingerprint).replace(':', '_')
        f = self.root / "calendars" / f"{fp}-{split}.json"
        if f.exists():
            return json.loads(f.read_text())
        npz = self.root.parent / "cache" / "lab" / fp / "calendar.npz"
        if not fp or "/" in fp or not npz.exists() or split not in P.SPLITS["underlying"]:
            return None
        try:
            dates = np.load(npz)["dates"].astype("datetime64[D]")
        except (OSError, KeyError, ValueError):
            return None
        return [str(x) for x in dates[P.split_mask(dates, split)]]


# ----------------------------------------------------------------------------- state
def state(lab: Lab, inv: str) -> dict:
    """The investigation as its events say, with its usage counted from the registry (rows of its team)."""
    ev = lab.events(inv)
    start = ev[0]
    st = {"id": inv, "question": start["question"], "title": start["title"], "symbols": start["symbols"], "limits": start["limits"], "started": start["time"],
          "data_fingerprint": start.get("data_fingerprint"), "synthetic": start.get("synthetic", False), "families": {}, "candidates": [], "conclusion": None, "holdouts": [],
          "refused": [], "seconds_used": 0.0}
    for e in ev[1:]:
        if e["event"] == "family":
            st["families"][e["name"]] = e
        elif e["event"] == "candidate":
            st["candidates"].append(e)
        elif e["event"] == "conclusion":
            st["conclusion"] = e
        elif e["event"] == "holdout":
            st["holdouts"].append(e)
        elif e["event"] == "refused":
            st["refused"].append(e)
        st["seconds_used"] += float(e.get("seconds") or 0.0) if e["event"] in ("family", "candidate") else 0.0
    st["configurations_used"] = len(lab.registry.rows(team=team_of(inv)))
    return st


def team_of(inv: str) -> str:
    return f"investigation {inv}"


def family_of(inv: str, name: str) -> str:
    return f"{inv}:{name}"


def budget(st: dict) -> dict:
    L = st["limits"]
    return {"families_left": L["families"] - len(st["families"]), "configurations_left": L["configurations"] - st["configurations_used"],
            "seconds_left": round(L["seconds"] - st["seconds_used"], 1), "configurations_used": st["configurations_used"], "seconds_used": round(st["seconds_used"], 1)}


def _write_state(lab: Lab, inv: str) -> dict:
    st = state(lab, inv)
    small = {k: st[k] for k in ("id", "question", "title", "symbols", "limits", "started", "data_fingerprint", "synthetic", "configurations_used")}
    small.update(seconds_used=round(st["seconds_used"], 1), families=[{"name": n, "family": f["family"], "configurations": f["configurations"], "family_p": f.get("family_p"),
                                                                       "centre": (f.get("centre") or {}).get("id")} for n, f in st["families"].items()],
                 candidates=[{"family": c["name"], "candidate": c["candidate"], "validation": c.get("validation_id")} for c in st["candidates"]],
                 concluded=st["conclusion"] is not None, findings=(st["conclusion"] or {}).get("findings", []), classes=(st["conclusion"] or {}).get("classes", {}),
                 holdouts=len(st["holdouts"]), refused=[{"family": r.get("name"), "reason": r.get("reason"), "time": r.get("time")} for r in st["refused"]])
    f = lab.folder(inv) / "state.json"
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(small, indent=1, default=str))
    os.replace(tmp, f)
    return st


def _open(lab: Lab, inv: str) -> dict:
    st = state(lab, inv)
    if st["conclusion"] is not None:
        raise LabError("concluded", f"The investigation {inv} is concluded; its record is closed. Start a new investigation for new research.")
    return st


def _text(v: Any, name: str, need: bool = True) -> str:
    s = "" if v is None else str(v).strip()
    if need and not s:
        raise LabError("invalid_arguments", f"`{name}` is empty. A family is pre-registered: say it before its grid runs.")
    if len(s) > TEXT[name]:
        raise LabError("invalid_arguments", f"`{name}` is longer than {TEXT[name]} characters.")
    return s


# ----------------------------------------------------------------------------- start
def start(lab: Lab, question: Any, title: Any, symbols: Any = None, limits: Any = None) -> dict:
    q = _text(question, "question")
    t = _text(title, "title")
    syms = symbols if isinstance(symbols, list) else ([symbols] if symbols else ["SPY"])
    syms = sorted({str(s).upper() for s in syms})
    bad = [s for s in syms if s not in P.COST_BP]
    if bad or not syms:
        raise LabError("invalid_arguments", f"The lab has SPY, QQQ and IWM; not {', '.join(bad) or 'nothing'}.")
    lim = dict(DEFAULTS)
    if limits is not None:
        if not isinstance(limits, dict):
            raise LabError("invalid_arguments", "`limits` is an object with any of families, configurations, seconds, candidates_per_family.")
        for k, v in limits.items():
            if k not in DEFAULTS:
                raise LabError("invalid_arguments", f"`limits` has no {k!r}; its keys are {', '.join(DEFAULTS)}.")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
                raise LabError("invalid_arguments", f"`limits.{k}` is a number above zero.")
            if v > HARD_CAPS[k]:
                raise LabError("invalid_arguments", f"`limits.{k}` = {v} is above the hard cap {HARD_CAPS[k]}. A caller may lower a limit, never raise it past the cap.")
            lim[k] = float(v) if k == "seconds" else int(v)
    data = lab.data()
    inv = f"i{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(3)}"
    folder = lab.folder(inv)
    with lab._locked(folder):
        lab.append(inv, {"event": "start", "id": inv, "question": q, "title": t, "symbols": syms, "limits": lim, "data_fingerprint": data.fingerprint,
                         "synthetic": str(data.fingerprint).startswith("synthetic:"), "protocol": P.fingerprint()})
    lab.registry  # the shared registry exists from here on
    _write_state(lab, inv)
    return {"investigation": inv, "limits": lim, "hard_caps": HARD_CAPS, "symbols": syms, "data_fingerprint": data.fingerprint,
            "synthetic_data": str(data.fingerprint).startswith("synthetic:"), "next": "Call lab_run_family for each hypothesis family (pre-registered), lab_validate for at most "
            f"{lim['candidates_per_family']} candidates per family, then lab_conclude."}


# ----------------------------------------------------------------------------- the grid: regions by the protocol's rule
def regions(means: np.ndarray, ok: np.ndarray, trades: list | None = None) -> dict:
    """The protocol's neighbourhood rule over a whole grid, by index arithmetic. `means` and `ok` have the grid's shape
    (one axis per parameter, in expand order). A configuration is STABLE when it is positive after costs, at least 60% of
    its valid immediate neighbours (one step along one axis) are positive, and its mean is at most twice their median (the
    median being positive). Stable configurations that are neighbours form a region. `trades`: what tells one configuration's trades from another's (a hash
    each, in the grid's flat order): a neighbour with the same trades is the configuration itself, spelled with a parameter that never binds, and does not count
    towards its stability (robust.stability); `different_trades` says how many of a region's configurations are different rules. Returns per-configuration flags and the regions, largest first."""
    shape = means.shape
    flat_m, flat_ok = means.ravel(), ok.ravel()
    n = flat_m.size
    stable = np.zeros(n, bool)
    nbrs: list[list[int]] = [[] for _ in range(n)]
    for k in range(n):
        if not flat_ok[k]:
            continue
        idx = np.unravel_index(k, shape)
        for ax in range(len(shape)):
            for step in (-1, 1):
                j = idx[ax] + step
                if 0 <= j < shape[ax]:
                    t = list(idx)
                    t[ax] = j
                    kk = int(np.ravel_multi_index(tuple(t), shape))
                    if flat_ok[kk]:
                        nbrs[k].append(kk)
        others = [b for b in nbrs[k] if trades is None or trades[k] is None or trades[b] != trades[k]]
        if flat_m[k] <= 0 or not others:
            continue
        v = flat_m[others]
        med = float(np.median(v))
        stable[k] = bool(np.mean(v > 0) >= P.STABILITY_MIN_POSITIVE and med > 0 and flat_m[k] <= P.STABILITY_MAX_RATIO * med)
    seen = np.zeros(n, bool)
    out = []
    for k in np.flatnonzero(stable):
        if seen[k]:
            continue
        comp, todo = [], [int(k)]
        seen[k] = True
        while todo:
            a = todo.pop()
            comp.append(a)
            for b in nbrs[a]:
                if stable[b] and not seen[b]:
                    seen[b] = True
                    todo.append(b)
        inside = set(comp)
        # the centre: the member with most stable neighbours inside the region; ties go to the one nearest the region's median
        med = float(np.median(flat_m[comp]))
        centre = max(comp, key=lambda a: (sum(1 for b in nbrs[a] if b in inside), -abs(flat_m[a] - med)))
        out.append({"members": sorted(comp), "size": len(comp), "different_trades": len({trades[a] for a in comp}) if trades is not None else len(comp), "centre": int(centre), "median_bp": med, "min_bp": float(flat_m[comp].min()), "max_bp": float(flat_m[comp].max())})
    out.sort(key=lambda r: (-r["size"], -r["median_bp"]))
    return {"stable": stable.reshape(shape), "regions": out}


def _axes_of(base: dict, axes: Any) -> dict[str, list]:
    if not isinstance(axes, dict) or not axes:
        raise LabError("invalid_arguments", "`grid` is an object {\"dotted.path\": [values], ...} with at least one axis (lab_guide shows how).")
    out = {}
    for k, v in axes.items():
        if not isinstance(k, str) or not isinstance(v, list) or not v:
            raise LabError("invalid_arguments", f"The axis {k!r} needs a non-empty list of values.")
        if len(v) != len({canonical(x) for x in v}):
            raise LabError("invalid_arguments", f"The axis {k!r} repeats a value.")
        out[k] = v
    return out


def _params(spec: dict, axes: dict) -> dict:
    """The grid values of one configuration, times written as clock times (a stored spec holds minute indices: 30 = 10:00)."""
    from strata.lab.robust import _get
    out = {}
    for k in axes:
        try:
            v = _get(spec, k)
        except (KeyError, IndexError, TypeError, ValueError):
            v = None
        if k.rsplit(".", 1)[-1] in ("at", "from", "until") and isinstance(v, int) and not isinstance(v, bool):
            v = f"{(570 + v) // 60:02d}:{(570 + v) % 60:02d}"
        out[k] = v
    return out


def _brief_eval(row: dict) -> dict:
    """The figures of one full evaluation the model needs, small."""
    m = row.get("metrics") or {}
    rep = m.get("report") or {}
    net, exc, pl, trail = rep.get("net") or {}, rep.get("excess") or {}, rep.get("placebo") or {}, rep.get("excess_trailing") or {}
    n_open, worst = LB.unresolved_of(row)
    return {"id": row["id"], "split": row["split"], "trades": m.get("trades"), "mean_bp": _r(m.get("mean_bp")), "ci_95_bp": _r(net.get("ci")), "p_one_sided": _r(net.get("p_one_sided"), 4),
            "excess_over_drift_bp": _r(exc.get("mean")), "excess_p": _r(exc.get("p_one_sided"), 4),
            **({"excess_over_earlier_sessions_bp": _r(trail.get("mean")), "excess_over_earlier_sessions_p": _r(trail.get("p_one_sided"), 4)} if trail else {}),
            **({"trades_without_an_exit_price": n_open, "mean_bp_with_them_at_worst": _r(worst)} if n_open else {}),
            "placebo": {"p": _r(pl.get("p"), 4), "placebo_mean_bp": _r(pl.get("placebo_mean_bp"))} if pl else None,
            "cost_stress_bp": {"1x": _r(m.get("mean_bp")), "2x": _r(m.get("mean_bp_2x")), "4x": _r(m.get("mean_bp_4x")), "optimistic_same_bar": _r(m.get("mean_bp_optimistic"))},
            "win_rate": _r(m.get("win_rate")), "sharpe_annual": _r(m.get("sharpe_annual")), "max_drawdown_bp": _r(m.get("max_drawdown_bp"), 1),
            "top_5_days_removed_bp": _r(rep.get("top_days_removed_bp")), "by_year": {y: [v["trades"], _r(v["mean_bp"], 2)] for y, v in (m.get("by_year") or {}).items()}}


def run_family(lab: Lab, investigation: Any, name: Any, hypothesis: Any, mechanism: Any, refutation: Any, base: Any, grid: Any) -> dict:
    from strata.lab import stats as LS
    from strata.lab import strategy as St
    inv = str(investigation or "")
    nm = str(name or "").strip().lower()
    if not NAME.match(nm):
        raise LabError("invalid_arguments", "`name` is a short name of lower-case letters, digits and dashes (at most 40), e.g. \"gap-fade\".")
    hyp, mech, ref = _text(hypothesis, "hypothesis"), _text(mechanism, "mechanism"), _text(refutation, "refutation")
    if not isinstance(base, dict):
        raise LabError("invalid_arguments", "`base` is a strategy spec (an object); lab_guide shows the language.")
    axes = _axes_of(base, grid.get("axes") if isinstance(grid, dict) and "axes" in grid else grid)
    folder = lab.folder(inv)
    with lab._locked(folder):
        st = _open(lab, inv)
        ro = lab.read_only()
        if ro:
            # the registry would refuse the first evaluation (registry._append); refused here, before any calculation, and recorded
            # with its pre-registration in the investigation's own record (which is writable), so the page can say what was asked,
            # when, and why it was not run
            lab.append(inv, {"event": "refused", "name": nm, "hypothesis": hyp, "mechanism": mech, "refutation": ref, "base": base,
                             "grid": grid if isinstance(grid, (dict, list)) else None, "reason": ro})
            _write_state(lab, inv)
            raise LabError("refused", f"Not run: {ro}. The hypothesis and what would refute it are recorded in the investigation {inv} as refused.")
        b = budget(st)
        if nm in st["families"]:
            raise LabError("refused", f"The family {nm!r} already ran in this investigation. A family runs once; a different hypothesis is a new family.")
        if b["families_left"] <= 0:
            raise LabError("limit", f"This investigation has run its {st['limits']['families']} families. Conclude it (lab_conclude).")
        if st["candidates"]:
            # validation figures have been returned: a family chosen after reading them is chosen on validation data, which the
            # Benjamini-Hochberg step counts but does not correct. Families are pre-registered before any validation.
            raise LabError("refused", "A validation of this investigation has already been evaluated: no new family is opened after validation figures were seen. "
                                      "Run every family first, then validate; or conclude and start a new investigation.")
        try:
            nb = St.normalise(base)
        except (ValueError, KeyError, TypeError) as e:
            raise LabError("invalid_spec", f"The base spec cannot be evaluated: {e}") from None
        if nb["symbol"] not in st["symbols"]:
            raise LabError("invalid_arguments", f"This investigation is about {', '.join(st['symbols'])}; the spec trades {nb['symbol']}.")
        # an axis must name a place that exists in the base (a stop's value needs a stop): otherwise the grid's expansion failed
        # inside Strata with a bare KeyError (found by U2 on 2026-12-11) after the family was half set up
        for path in axes:
            try:
                St._set(copy.deepcopy(nb), path, (list(axes[path]) or [None])[0])
            except (KeyError, IndexError, TypeError, ValueError):
                raise LabError("invalid_spec", f"The grid's axis {path!r} names nothing in the base spec.",
                               "Put the part it varies in the base first, e.g. a stop {\"kind\": \"pct\", \"value\": 0.5} before an axis exit.stop.value.") from None
        key = hashlib.sha256(canonical({"base": nb, "axes": axes}).encode()).hexdigest()[:16]
        twin = next((f for f in st["families"].values() if f.get("grid_key") == key), None)
        if twin:
            raise LabError("refused", f"This exact grid already ran in this investigation as the family {twin['name']!r}. Running it again proves nothing new.")
        n = 1
        for v in axes.values():
            n *= len(v)
        if n > MAX_GRID:
            raise LabError("limit", f"The grid has {n} configurations; one family's grid holds at most {MAX_GRID}.")
        if n + 1 > b["configurations_left"]:
            raise LabError("limit", f"The grid has {n} configurations (+1 full evaluation of its centre); {b['configurations_left']} are left in this investigation's budget.",
                           "Use fewer values per axis, or fewer axes.")
        rate = (_rate["seconds"] / _rate["configs"]) if _rate["configs"] >= 50 else SECONDS_PER_CONFIG
        est = n * rate + FULL_EVAL_SECONDS + n * 0.002  # the family-wise bootstrap grows with the number of configurations
        if est > b["seconds_left"]:
            raise LabError("limit", f"This grid is estimated at {est:.0f} s of calculation; {b['seconds_left']} s are left in this investigation's budget.")
        data = lab.data()
        lab.save_calendar(data, "development")
        fam, team = family_of(inv, nm), team_of(inv)
        t0 = time.perf_counter()
        res = St.evaluate_grid(nb, axes, data, registry=lab.registry, team=team, family=fam, note=f"investigation {inv}: {hyp[:200]}")
        tg = time.perf_counter() - t0
        _rate["seconds"] += tg
        _rate["configs"] += n
        rows = res["rows"]
        shape = tuple(len(v) for v in axes.values())
        ok = np.array([r.get("status") == "ok" and (r.get("metrics") or {}).get("trades", 0) > 0 for r in rows])
        means = np.array([(r.get("metrics") or {}).get("mean_bp", np.nan) if o else np.nan for r, o in zip(rows, ok)], float)
        made = [trades_sha(lab.registry.trade_vector(r)) if o else None for r, o in zip(rows, ok)]
        reg = regions(means.reshape(shape), ok.reshape(shape), made)
        if reg["regions"]:
            ci = reg["regions"][0]["centre"]
            which = "the centre of the largest stable region"
        elif ok.any():
            ci = int(np.nanargmax(np.where(ok, means, -np.inf)))
            which = "the best configuration (no stable region: it sits on a peak or among losses, reported for the record)"
        else:
            ci = None
            which = "none: no configuration traded"
        centre = None
        if ci is not None:
            full = St.evaluate(rows[ci]["spec"], data, "development", registry=lab.registry, team=team, family=fam, full=True, note=f"investigation {inv}: centre of {nm}")
            centre = full
        ft = LS.family_test(lab.registry, fam)
        seconds = time.perf_counter() - t0
        reg_out = [{"size": r["size"], "different_trades": r["different_trades"], "median_bp": _r(r["median_bp"]), "range_bp": [_r(r["min_bp"]), _r(r["max_bp"])], "centre_evaluation": rows[r["centre"]]["id"],
                    "centre_parameters": _params(rows[r["centre"]]["spec"], axes)} for r in reg["regions"][:3]]
        positive = int(np.sum(ok & (np.nan_to_num(means, nan=-1) > 0)))
        ev = {"event": "family", "name": nm, "family": fam, "hypothesis": hyp, "mechanism": mech, "refutation": ref, "base": nb, "axes": axes, "grid_key": key,
              "configurations": n, "valid": int(ok.sum()), "invalid": int(sum(1 for r in rows if r.get("status") == "invalid")), "positive_after_costs": positive,
              "first_id": rows[0]["id"] if rows else None, "last_id": rows[-1]["id"] if rows else None, "grid_seq": res["grid"]["seq"],
              "family_p": {"spa_p": _r(ft.get("spa_p"), 4), "rc_p": _r(ft.get("rc_p"), 4), "best_evaluation": ft.get("best_evaluation"), "trials": ft.get("trials"),
                           "p_rule": ft.get("p_rule"), "p_version": ft.get("p_version"), **({"error": ft["error"]} if ft.get("error") else {})},
              "regions": reg_out, "stable_configurations": int(reg["stable"].sum()), "regions_total": len(reg["regions"]),
              "centre": {"id": centre["id"], "which": which, "parameters": _params(centre["spec"], axes), "spec_hash": centre["spec_hash"]} if centre else None,
              "seconds": round(seconds, 2)}
        lab.append(inv, ev)
    st = _write_state(lab, inv)
    return {"investigation": inv, "family": nm, "configurations": n, "valid": ev["valid"], "invalid": ev["invalid"], "positive_after_costs": positive,
            "family_wise": {**ev["family_p"], "level": P.FAMILY_LEVEL, "reading": "p of 'the best configuration of this grid beats zero only by the luck of the search' (Hansen's SPA; White's RC beside it)"},
            "stable_regions": reg_out, "stable_configurations": ev["stable_configurations"], "regions_total": ev["regions_total"],
            "centre": {"which": which, "parameters": ev["centre"]["parameters"] if centre else None, "spec": centre["spec"] if centre else None,
                       **(_brief_eval(centre) if centre else {})},
            "trials": {"family": lab.registry.count(fam), "program": lab.registry.program_count(), "different_configurations": {"family": lab.registry.trials(fam), "program": lab.registry.program_trials()}}, "seconds": round(seconds, 2), "budget": budget(st),
            "note": "Development only (2016-2021). Classes are decided by lab_conclude, not here."}


# ----------------------------------------------------------------------------- validation of a candidate
def validate(lab: Lab, investigation: Any, family: Any, spec: Any) -> dict:
    from strata.lab import strategy as St
    from strata.lab.robust import stability
    inv = str(investigation or "")
    nm = str(family or "").strip().lower()
    if not isinstance(spec, dict):
        raise LabError("invalid_arguments", "`spec` is the exact configuration to put forward (an object), one of the family's grid.")
    folder = lab.folder(inv)
    with lab._locked(folder):
        st = _open(lab, inv)
        f = st["families"].get(nm)
        if f is None:
            raise LabError("not_found", f"This investigation has no family {nm!r}; its families: {', '.join(st['families']) or 'none yet'}.")
        try:
            s = St.normalise(spec)
        except (ValueError, KeyError, TypeError) as e:
            raise LabError("invalid_spec", f"The spec cannot be evaluated: {e}") from None
        h = spec_hash(s)
        fam, team = f["family"], team_of(inv)
        mine = [c for c in st["candidates"] if c["name"] == nm]
        if any(c["spec_hash"] == h for c in mine):
            raise LabError("refused", "This candidate's validation was already evaluated once. Validation is evaluated once per candidate.")
        lim = min(st["limits"]["candidates_per_family"], P.MAX_CANDIDATES_PER_FAMILY)
        if len(mine) >= lim:
            raise LabError("limit", f"The family {nm!r} already has {len(mine)} candidates; this investigation allows {lim}.")
        b = budget(st)
        if b["configurations_left"] < 2 or b["seconds_left"] < 2 * FULL_EVAL_SECONDS:
            raise LabError("limit", f"Not enough budget left for a validation ({b['configurations_left']} configurations, {b['seconds_left']} s).")
        if not [r for r in lab.registry.rows(family=fam, split="development", spec=h) if r.get("status") == "ok"]:
            raise LabError("refused", "A candidate is put forward on development evidence: this exact configuration is not in the family's grid. Give one of its configurations "
                                      "(the centre's `spec` from lab_run_family, or the base with grid values set).")
        t0 = time.perf_counter()
        data = lab.data()
        try:
            cand = lab.registry.register_candidate(fam, s, team, note=f"investigation {inv}")
        except P.ProtocolError as e:
            raise LabError("refused", str(e)) from None
        full = [r for r in lab.registry.rows(family=fam, split="development", spec=h) if r.get("status") == "ok" and (r.get("metrics") or {}).get("report")]
        dev = full[-1] if full else St.evaluate(s, data, "development", registry=lab.registry, team=team, family=fam, full=True, note=f"investigation {inv}: candidate's development report")
        lab.save_calendar(data, "validation")
        try:
            val = St.evaluate(s, data, "validation", registry=lab.registry, team=team, family=fam, full=True, note=f"investigation {inv}: validation of {cand['candidate']}")
        except P.ProtocolError as e:
            raise LabError("refused", str(e)) from None
        stab = stability(lab.registry, fam, s)
        seconds = time.perf_counter() - t0
        lab.append(inv, {"event": "candidate", "name": nm, "family": fam, "candidate": cand["candidate"], "spec_hash": h, "development_id": dev["id"], "validation_id": val["id"],
                         "stable": stab.get("stable"), "seconds": round(seconds, 2)})
    st = _write_state(lab, inv)
    return {"investigation": inv, "family": nm, "candidate": cand["candidate"], "holdout_spent_at_registration": cand.get("holdout_spent"),
            "development": _brief_eval(dev), "validation": _brief_eval(val),
            "stability": {k: _r(stab.get(k)) for k in ("stable", "share_positive", "neighbours", "own_over_median")},
            "candidates_in_family": len(mine) + 1, "seconds": round(seconds, 2), "budget": budget(st),
            "note": "Validation is 2022-2024 less its first 5 sessions; it was evaluated once and recorded. lab_conclude classifies."}


# ----------------------------------------------------------------------------- conclusion
def _class_rank(c: str) -> int:
    return P.CLASSES.index(c) if c in P.CLASSES else -1


def _assessment(cls: str, why: list[str], ev: LB.Evidence, stab: dict, n_family: int) -> str:
    """The lab's own check of the figures, in words. It is mechanical, written by the program from the recorded figures: it
    is not an independent reviewer's judgement, and says so."""
    parts = [f"Automatic check by the lab from the recorded figures (not an independent human review). Class {cls}: {'; '.join(why)}."]
    parts.append(f"{n_family} evaluations of this family are recorded; this configuration's own family-wise adjusted p-value is {_r(ev.family_p, 4)} (level {P.FAMILY_LEVEL}).")
    if ev.dev_trades:
        parts.append(f"Development: {ev.dev_trades} trades, {_r(ev.dev_mean_bp, 2)} bp per trade after costs, one-sided p {_r(ev.dev_p, 4)}; in excess of drift p {_r(ev.dev_excess_p, 4)}; "
                     f"placebo p {_r(ev.placebo_p, 4)}; {_r(ev.dev_mean_bp_2x, 2)} bp at 2x costs.")
    if stab.get("stable") is not None:
        parts.append(f"Neighbourhood rule: {'met' if stab['stable'] else 'not met'} ({_r(stab.get('share_positive'))} of {stab.get('neighbours')} neighbours positive, own/median {_r(stab.get('own_over_median'))}).")
    if ev.val_mean_bp is not None:
        parts.append(f"Validation: {_r(ev.val_mean_bp, 2)} bp per trade, Benjamini-Hochberg-adjusted p {_r(ev.val_p_bh, 4)}, positive in {ev.val_years_positive} of 3 years.")
    parts.append("Holdout: not evaluated." if ev.holdout_mean_bp is None else f"Holdout (evaluated once): {_r(ev.holdout_mean_bp, 2)} bp, interval {_r(ev.holdout_ci, 2)}.")
    return " ".join(parts)


def _fifteen(v: dict) -> str:
    """Evidence version 15 in one sentence: whether there is evidence of positive net value, said apart from the class. The sentence stands in the reviewer's
    assessment, which the assistant reads, and holdout figures do not reach the assistant: a verdict that rests on the holdout is named and not quoted."""
    if (v.get("splits") or {}).get("holdout") or v.get("basis") == "holdout":
        return f"Evidence version {v.get('evidence_version')}: its verdict takes in the holdout and is shown on the finding's own page."
    basis = f" on {v['basis']}" if v.get("basis") else ""
    return f"Evidence version {v.get('evidence_version')}{basis}: {v.get('verdict')} ({'; '.join(v.get('reasons') or [])})."


def _failure_modes(refutation: str, ev: LB.Evidence, stab: dict) -> list[str]:
    out = [f"Pre-registered refutation: {refutation}"]
    if ev.dev_mean_bp_2x is not None and ev.dev_mean_bp is not None and ev.dev_mean_bp > 0 and ev.dev_mean_bp_2x <= 0:
        out.append("The result does not survive doubled costs.")
    if stab.get("stable") is False:
        out.append("The configuration sits on a peak of its grid, not in a region: a small change of parameters changes the result.")
    out.append("Regime change: 2016-2021 may not describe later markets; the validation years test this once.")
    out.append("Execution: fills at the next bar's open with the protocol's costs; real spreads at the open and in fast markets can be wider.")
    return out


def conclude(lab: Lab, investigation: Any) -> dict:
    from strata.lab.robust import cost_stress, stability
    inv = str(investigation or "")
    folder = lab.folder(inv)
    with lab._locked(folder):
        st = _open(lab, inv)
        reg = lab.registry
        findings, lines, classes, per_family = [], [], {}, []
        for nm, f in st["families"].items():
            fam = f["family"]
            reps = [(c["candidate"], c["development_id"], c["validation_id"]) for c in st["candidates"] if c["name"] == nm]
            if not reps and f.get("centre"):
                reps = [(None, f["centre"]["id"], None)]
            judged = []
            for cand, dev_id, val_id in reps:
                spec = reg.get(dev_id)["spec"]
                stab = stability(reg, fam, spec)
                ev = LB.evidence_from(reg, fam, dev_id, stab)
                cls, why = LB.classify(ev)
                judged.append({"candidate": cand, "development_id": dev_id, "validation_id": val_id, "stability": stab, "evidence": ev, "class": cls, "reasons": why})
            if not judged:
                classes[nm] = "Rejected"
                lines.append(f"- {nm}: no configuration of the grid traded; nothing to classify (Rejected). {f['configurations']} configurations recorded.")
                per_family.append({"family": nm, "class": "Rejected", "reasons": ["no configuration traded"], "finding": None})
                continue
            best = max(judged, key=lambda j: (_class_rank(j["class"]), j["evidence"].dev_mean_bp or -1e9))
            ev, stab = best["evidence"], best["stability"]
            fid = f"{inv}-{nm}"
            fnd = LB.build(reg, hypothesis=f["hypothesis"], mechanism=f["mechanism"], family=fam, team=team_of(inv), evidence=ev, development_id=best["development_id"],
                           validation_id=best["validation_id"], sensitivity={"stability": {k: _r(v) for k, v in stab.items() if k != "detail"},
                                                                             "cost_stress": cost_stress(reg.get(best["development_id"])),
                                                                             "stable_regions": f.get("regions"), "stable_configurations": f.get("stable_configurations"),
                                                                             "positive_after_costs": f"{f.get('positive_after_costs')} of {f['configurations']}",
                                                                             "family_wise": f.get("family_p")},
                           failure_modes=_failure_modes(f["refutation"], ev, stab), reviewer_assessment=_assessment(best["class"], best["reasons"], ev, stab, reg.count(fam)), fid=fid)
            extra = {"investigation": inv, "investigation_title": st["title"], "question": st["question"], "refutation": f["refutation"], "candidate": best["candidate"],
                     "holdout_status": "not evaluated: the user may spend it once from the findings page, for a validated candidate" if best["candidate"] else "no validated candidate",
                     "grid": {"base": f["base"], "axes": f["axes"], "configurations": f["configurations"]}, "data_fingerprint": st["data_fingerprint"], "synthetic_data": st["synthetic"],
                     "evidence_version": fnd.evidence_15.get("evidence_version"),
                     "judged": [{"candidate": j["candidate"], "development_id": j["development_id"], "validation_id": j["validation_id"], "class": j["class"], "reasons": j["reasons"]} for j in judged]}
            fnd.reviewer_assessment = f"{fnd.reviewer_assessment} {_fifteen(fnd.evidence_15)}"
            save_finding(reg, fnd, extra)
            findings.append(fid)
            classes[nm] = fnd.classification
            dm, dci = ev.dev_mean_bp, (fnd.uncertainty or {}).get("development_ci_bp")
            words = (f"- {nm} ({f['configurations']} configurations; its own family-wise p {_r(ev.family_p, 4)}): {fnd.classification}, because {'; '.join(fnd.classification_reasons)}. "
                     f"{'Candidate' if best['candidate'] else 'Its reported configuration'} made {_r(dm, 2)} bp per trade after costs on development over {ev.dev_trades} trades "
                     f"(95% interval {_r(dci, 2)})")
            if ev.val_mean_bp is not None:
                words += f"; on validation {_r(ev.val_mean_bp, 2)} bp (adjusted p {_r(ev.val_p_bh, 4)}, positive in {ev.val_years_positive} of 3 years)"
            lines.append(f"{words}. {_fifteen(fnd.evidence_15)}")
            per_family.append({"family": nm, "class": fnd.classification, "reasons": fnd.classification_reasons, "finding": fid,
                               "evidence_15": {k: fnd.evidence_15.get(k) for k in ("evidence_version", "basis", "verdict", "reasons")},
                               "candidates": [{"candidate": j["candidate"], "class": j["class"]} for j in judged if j["candidate"]]})
        remain = [p for p in per_family if _class_rank(p["class"]) >= _class_rank("Exploratory")]
        b = budget(st)
        head = (f"Investigation {inv}: {st['title']}. {len(st['families'])} hypothesis families, {st['configurations_used']} configurations evaluated by this investigation "
                f"({reg.program_count()} in the whole program), {len(st['candidates'])} candidates taken to validation, {b['seconds_used']} s of calculation."
                + (" The data was SYNTHETIC: none of these figures describe a market." if st["synthetic"] else ""))
        if remain:
            tail = ("What remains: " + "; ".join(f"{p['family']} ({p['class']})" for p in remain) + ". This is what the recorded history did under the protocol's costs and rules; "
                    "it is not a forecast. The holdout (2025-2026) was not evaluated; the user can spend it once per validated candidate from the findings page.")
        else:
            tail = ("Nothing remains above Inconclusive: no family produced evidence the protocol accepts. Every family's record is kept, the rejected ones included.")
        summary = "\n".join([head, "Tried and judged:", *lines, tail, "No class promises profit; every figure is a simulation on recorded history."])
        lab.append(inv, {"event": "conclusion", "findings": findings, "classes": classes, "summary": summary})
    _write_state(lab, inv)
    return {"investigation": inv, "summary": summary, "families": per_family, "findings": findings,
            "trials": {"investigation": st["configurations_used"], "program": reg.program_count(), "different_configurations": {"program": reg.program_trials()}}, "holdout": "not offered to the assistant; the user spends it from the findings page"}


def save_finding(reg: Registry, f: LB.Finding, extra: dict) -> str:
    from dataclasses import asdict
    folder = reg.path / "findings"
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{f.id}.json"
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({**asdict(f), **extra}, indent=1, default=str))
    os.replace(tmp, p)
    reg.note_finding(p)
    return str(p)


# ----------------------------------------------------------------------------- the user's holdout, and reruns
def candidate_id(reg: Registry, d: dict) -> str | None:
    """The candidate of a finding: an investigation's finding names it; a research team's finding (written with
    `python -m strata.lab write-finding`) does not, so it is the registered candidate of the finding's family with exactly its rules."""
    if d.get("candidate"):
        return d["candidate"]
    if not d.get("family") or not isinstance(d.get("rules"), dict):
        return None
    try:
        c = reg.candidate_of(d["family"], spec_hash(d["rules"]))
    except (OSError, ValueError, KeyError):
        return None
    return c["candidate"] if c else None


def spend_holdout(lab: Lab, finding_id: str, confirm: Any, review: Any = None, token: str | None = None) -> dict:
    """The user spends the holdout of a finding's validated candidate: frozen (the review reference is the user's own words,
    or the record of their confirmation on the findings page), evaluated ONCE through the evaluation-officer role, the access
    recorded by the registry, the finding classified again with the holdout and saved."""
    from strata.lab import strategy as St
    from strata.lab.robust import cost_stress, stability
    if confirm != CONFIRM:
        raise LabError("confirmation", f"The holdout is evaluated once and never again. To spend it, send confirm = \"{CONFIRM}\".")
    reg = lab.registry
    try:
        d = LB.load(reg, finding_id)
    except (OSError, ValueError):
        raise LabError("not_found", f"There is no finding {finding_id!r}.") from None
    cid = candidate_id(reg, d)
    if not cid:
        raise LabError("refused", "This finding has no validated candidate: there is nothing frozen whose holdout could be evaluated.")
    if d.get("holdout"):
        raise LabError("refused", f"The holdout of this finding's candidate has already been evaluated once ({d['holdout'].get('id')}). It is not evaluated again.")
    if d.get("classification") not in HOLDOUT_CLASSES:
        # the holdout can change only the class of a candidate that passed validation; spent on any other it is lost (and it spends
        # the holdout of every later candidate differing from this one only in parameter values)
        raise LabError("refused", f"This finding is {d.get('classification')}: the holdout decides nothing for it, so it is not spent. It is offered for a finding "
                                  f"that is {' or '.join(HOLDOUT_CLASSES)}.")
    c = next((x for x in reg.candidates() if x["candidate"] == cid), None)
    if c is None:
        raise LabError("not_found", f"The candidate {cid} is not in the registry.")
    # The class name is not the gate: "Promising but unvalidated" is also the class of a validation that was NOT significant.
    # The evidence is read again now (Benjamini-Hochberg over every candidate recorded so far) and validation must have passed.
    ev_now = LB.evidence_from(reg, c["family"], d["development"]["id"], None)
    passed, why_not = LB.validation_passed(ev_now)
    if not passed:
        raise LabError("refused", "The holdout is spent only on a candidate whose validation passed, and this one's did not (read now, across every candidate "
                                  f"recorded so far): {'; '.join(why_not)}. It is not spent.")
    if ev_now.holdout_spent:
        raise LabError("refused", "This candidate was registered after a holdout of its family, or of a configuration differing from it only in parameter values, "
                                  "had been seen: its holdout is spent.")
    rv = str(review or "").strip() or f"Confirmed by the user on the findings page after reading finding {finding_id} (class {d.get('classification')} at the time)."
    try:
        reg.freeze(cid, by="user", review=rv)
    except P.ProtocolError as e:
        raise LabError("refused", str(e)) from None
    data = lab.data()
    lab.save_calendar(data, "holdout")
    try:
        ho = St.evaluate(c["spec"], data, "holdout", registry=reg, team="user", family=c["family"], role="evaluation_officer", token=token, full=True,
                         note=f"holdout of {cid}, spent by the user for finding {finding_id}")
    except P.ProtocolError as e:
        raise LabError("refused", str(e)) from None
    dev_id = d["development"]["id"]
    stab = stability(reg, c["family"], c["spec"])
    ev = LB.evidence_from(reg, c["family"], dev_id, stab)
    f = LB.build(reg, hypothesis=d["hypothesis"], mechanism=d["mechanism"], family=d["family"], team=d["team"], evidence=ev, development_id=dev_id,
                 validation_id=(d.get("validation") or {}).get("id"), holdout_id=ho["id"], sensitivity={**(d.get("sensitivity") or {}), "cost_stress": cost_stress(reg.get(dev_id))},
                 failure_modes=d.get("failure_modes") or [], reviewer_assessment=_assessment(*LB.classify(ev), ev, stab, reg.count(d["family"])), fid=finding_id)
    f.reviewer_assessment = f"{f.reviewer_assessment} {_fifteen(f.evidence_15)}"
    keep = {k: v for k, v in d.items() if k not in f.__dataclass_fields__}
    keep.update(holdout_status=f"evaluated once on {ho['time']} (evaluation {ho['id']}); it is not evaluated again", holdout_review=rv)
    save_finding(reg, f, keep)
    inv = d.get("investigation")
    if inv and INV_ID.match(str(inv)) and (lab.folder(inv) / "events.jsonl").exists():
        with lab._locked(lab.folder(inv)):
            lab.append(inv, {"event": "holdout", "finding": finding_id, "candidate": cid, "evaluation": ho["id"], "class": f.classification})
        _write_state(lab, inv)
    return {"finding": finding_id, "candidate": cid, "holdout": _brief_eval(ho), "class_before": d.get("classification"), "class": f.classification,
            "reasons": f.classification_reasons, "evidence_15": {k: f.evidence_15.get(k) for k in ("evidence_version", "basis", "verdict", "reasons")}}


def rerun(lab: Lab, eval_id: str) -> dict:
    """Evaluate a recorded configuration again (recorded too) and say whether every figure and the per-session vector came
    out the same. Holdout is never run again."""
    from strata.lab import strategy as St
    ro = lab.read_only()
    if ro:
        # V13 fix9: a rerun records a new evaluation, which a read-only record never takes; refused before anything is evaluated
        raise LabError("refused", f"Not run again: {ro}.")
    reg = lab.registry
    try:
        old = reg.get(eval_id)
    except KeyError:
        raise LabError("not_found", f"There is no evaluation {eval_id!r}.") from None
    if old.get("asset") != "underlying":
        raise LabError("refused", "Rerun covers intraday evaluations; an options plan is rerun with the plan engine.")
    if old["split"] == "holdout":
        raise LabError("refused", "A holdout evaluation is not run again: the protocol allows one per frozen candidate.")
    if old.get("status") != "ok":
        raise LabError("refused", f"This evaluation has status {old.get('status')!r}; there are no figures to reproduce.")
    t0 = time.perf_counter()
    try:
        new = St.evaluate(old["spec"], lab.data(), old["split"], registry=reg, team=old.get("team") or "rerun", family=old["family"], role=old.get("role", "research"), full=False,
                          note=f"rerun of {old['id']}")
    except P.ProtocolError as e:
        raise LabError("refused", str(e)) from None
    keys = ("trades", "mean_bp", "mean_bp_2x", "mean_bp_4x", "mean_bp_optimistic", "excess_mean_bp", "win_rate")
    same = {k: [old["metrics"].get(k), new["metrics"].get(k)] for k in keys}
    vo, vn = np.asarray(reg.vector(old)), np.asarray(reg.vector(new["id"]))
    vec_same = bool(vo.shape == vn.shape and np.array_equal(np.nan_to_num(vo, nan=-9e9), np.nan_to_num(vn, nan=-9e9)))
    fig_same = all(a == b for a, b in same.values())
    return {"rerun_of": old["id"], "new_id": new["id"], "seconds": round(time.perf_counter() - t0, 3), "same_data": old["data_fingerprint"] == new["data_fingerprint"],
            "same_code": old["code"] == new["code"], "figures": same, "vectors_identical": vec_same, "figures_identical": fig_same, "reproduced": vec_same and fig_same}
