"""Is a stored result still what the current engine would calculate on the data as it is now? (V13, the staleness contract)

Every library entry, result view, comparison and answer to the assistant carries `stale`:
  - None when the stored record was calculated by the current engine (ENGINE_VERSION) on the data as it is now;
  - otherwise {"engine": <version that calculated it, or None when none was recorded>, "current": ENGINE_VERSION,
    "reasons": [one plain sentence each], "can_rerun": bool, "level": the strongest of LEVELS that a reason has}.
It is worked out when a record is read. A stored record is never rewritten to carry it; running again stores a NEW record.

LEVELS, the strongest first:
  affected  a correction made since touches a figure of this record, or its data changed while it was calculated
  data      the stored data of its period is not what it was: sessions were added to it, or prices inside it changed
  recheck   it was withheld, and a correction made since may let it be confirmed
  report    no trade or result changes; the record says less about them than one made now
  older     an earlier engine made it; no correction in the table touches it
A result built on another one's days takes over that one's level when it is affected or its data changed; "older" otherwise. Its plan holds
those days themselves, so where this is all that is out of date `can_rerun` is False: run again it would say the same.

FIXES is the table of the corrections that can touch a stored record, built from the "effect on stored results" parts of the
V13 fix reports (and the ENGINE_VERSION history in config.py). Each entry names the version it was made in, a test of the stored
record (True: this record is affected; False: it is not; None: it cannot be decided from the record, so it "may be affected"),
the sentence said, and what it changes (`changes`: "figures", "report" or "recheck"). An entry is applied only to a record whose
engine is older than the entry's version (or unrecorded), and only once the current engine has reached that version.

`notices` and `run_stale` do the same for the older runs (results/<run id>/result.json), decided from what each one stored: its
equity curve, its settings and the engine that made it.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import re
import statistics
import threading
import time
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

NOT_RECORDED = ("No engine version was recorded with this result: it was calculated before the engine stamped its version on "
                "results (engine 7.0.3 or earlier).")
LEVELS = ("affected", "data", "recheck", "report", "older")  # the strongest first; the module text says what each one means
LEVEL_OF = {"figures": "affected", "recheck": "recheck", "report": "report"}  # what a correction changes -> its level
DATA_CHANGED_MEANWHILE = "The stored data changed while this was calculated; run it again."


LEVEL_WORDS = {"affected": "Out of date: figures of this result can change when it is run again.",
               "data": "Out of date: the stored data of its period is not what it was.",
               "recheck": "It was withheld, and running it again may confirm it.",
               "report": "An earlier engine calculated it: no figure changes, and one made now says more about them.",
               "older": "An earlier engine calculated it, or a result its days come from."}


def strongest(levels) -> str:
    return min(levels, key=LEVELS.index, default="older")


def in_words(stale: dict | None) -> str:
    """One line for a place that shows no mark of its own (a terminal, an exported file); "" for a current result."""
    return " ".join([LEVEL_WORDS[stale["level"]], *stale["reasons"]]) if stale else ""


def _v(s: Any) -> tuple:
    """'7.2.0' -> (7, 2, 0); anything unreadable sorts first (an unknown version is treated as the oldest)."""
    try:
        return tuple(int(x) for x in str(s).split("-")[0].split("."))
    except (TypeError, ValueError):
        return ()


def current() -> str:
    from strata.config import ENGINE_VERSION
    return ENGINE_VERSION


# ----------------------------------------------------------------------------- tests of a stored record
def _plan(rec: dict) -> dict:
    return rec.get("plan") if isinstance(rec.get("plan"), dict) else {}


def _trades(rec: dict) -> list[dict]:
    return [t for t in rec.get("_trades") or [] if isinstance(t, dict)]


def _legs(rec: dict) -> list[dict]:
    p = _plan(rec)
    legs = [l for l in p.get("legs") or [] if isinstance(l, dict)]
    for pos in p.get("positions") or []:
        if isinstance(pos, dict):
            legs += [l for l in pos.get("legs") or [] if isinstance(l, dict)]
    return legs


def _nodes(rec: dict):
    """Every object of the record's plan, at any depth."""
    stack: list = [_plan(rec)]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def _names(rec: dict, *types: str) -> bool:
    return any(x.get("type") in types for x in _nodes(rec))


def _failures(rec: dict) -> str:
    """What the failed checks of a withheld record say, in one text."""
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    failed = [c for c in chk.get("checks") or [] if isinstance(c, dict) and not c.get("ok")] + [c for c in chk.get("failed") or [] if isinstance(c, dict)]
    return " | ".join(str(x) for c in failed for x in [c.get("detail") or "", *(c.get("examples") or [])])


def _failed(rec: dict) -> set[str]:
    """The names of the checks a withheld record failed."""
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    return {str(c.get("name")) for c in chk.get("checks") or [] if isinstance(c, dict) and not c.get("ok")}


def _in_the_closing_minute(rec: dict) -> bool:
    """Withheld for an entry in the last minute of a session that closes early, which the check alone called no minute of it, and for nothing else."""
    return rec.get("status") == "withheld" and _failed(rec) == {"entries"} and re.search(r"opened on \S+ at (\d\d:\d\d), at or after that session's close \(\1\)", _failures(rec)) is not None


def _several_positions(rec: dict) -> bool | None:
    """Only a moment skipped because a position was already open can change: none skipped, not affected."""
    if len([x for x in _plan(rec).get("positions") or [] if x]) < 2:
        return False
    import json
    skipped = (rec.get("entries") or {}).get("skipped") if isinstance(rec.get("entries"), dict) else None
    return None if "already open" in json.dumps(skipped or []) else False


def _withheld_end_of_day(rec: dict) -> bool | None:
    prices = str((_plan(rec).get("prices") or {}).get("type") if isinstance(_plan(rec).get("prices"), dict) else _plan(rec).get("prices") or "")
    if rec.get("status") != "withheld":
        return False
    return True if prices in ("end_of_day", "modeled", "quotes", "eod") else False


def _strike_types(rec: dict) -> set[str]:
    return {str((l.get("strike") or {}).get("type") or "") for l in _legs(rec) if isinstance(l.get("strike"), dict)}


def _percent_or_fixed(rec: dict) -> bool | None:
    return None if _strike_types(rec) & {"percent_otm", "percent", "fixed", "price"} else False


def _atm(rec: dict) -> bool | None:
    return None if "atm" in _strike_types(rec) else False


def _dependent_trades(rec: dict) -> bool | None:
    """Trades that share a session, or one entered before the one before it was closed."""
    ts = sorted(_trades(rec), key=lambda t: str(t.get("entry_time") or ""))
    if not ts:
        return False
    days = [str(t.get("entry_date") or t.get("entry_time") or "")[:10] for t in ts]
    if len(set(days)) < len(days):
        return True
    for a, b in zip(ts, ts[1:]):
        if a.get("exit_time") and b.get("entry_time") and str(b["entry_time"]) < str(a["exit_time"]):
            return True
    return False


def _no_exit_kinds(rec: dict) -> bool | None:
    ts = _trades(rec)
    return any("exit_kind" not in t for t in ts) if ts else False


def _end_of_data(rec: dict) -> bool | None:
    return any("end_of_data" in str(t.get("exit_reason") or "") for t in _trades(rec)) or bool(rec.get("_unresolved"))


def _no_option_data_skips(rec: dict) -> bool | None:
    text = str((rec.get("entries") or {}).get("skipped") or rec.get("entries") or "")
    return None if "no option data" in text else False


def _skips_without_recent_price(rec: dict) -> bool:
    """Its skipped entries include some for no recorded price within five minutes (strata.plan.backtest.plain_reason's words)."""
    e = rec.get("entries")
    return "no recorded price within five minutes" in str((e.get("skipped") if isinstance(e, dict) else None) or "")


def _not_evaluable(rec: dict) -> bool | None:
    ne = rec.get("not_evaluable")
    n = len(ne) if isinstance(ne, (list, dict)) else ne if isinstance(ne, int) else 0
    return None if n else False


def _spans_sessions(rec: dict) -> bool | None:
    try:
        from strata.plan import stats as ST
        m = _plan(rec).get("measure")
        return ST.horizon(m.get("outcome") if isinstance(m, dict) and m.get("outcome") is not None else m) >= 2 if m else False
    except Exception:  # noqa: BLE001  (a plan this code cannot read: undecided)
        return None


def _block_range(rec: dict) -> bool:
    """review2 E2-7 (engine 7.3.0): a study that gives a range from blocks of weeks as engines 7.2.1 to 7.2.4 worked it out."""
    import json
    return "cluster-robust" in json.dumps(rec.get("figures") or {})


def _small_counts(rec: dict) -> bool | None:
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return False
    k, n = m.get("k"), m.get("n")
    if not isinstance(k, int) or not isinstance(n, int):
        return None
    e = _min_expected(rec)  # the rule of 7.2.0 was a smallest expected count under 5 (of the test against the other sessions)
    return True if min(k, n - k) < 5 or (e is not None and e < 5) else False


def _settled(rec: dict) -> bool | None:
    return any(str(t.get("exit_kind") or "") == "settlement" or "expir" in str(t.get("exit_reason") or "") for t in _trades(rec))


def _vix(rec: dict) -> bool | None:
    import json
    return None if "vix" in json.dumps(_plan(rec)).lower() else False


def _any_or_not(rec: dict) -> bool | None:
    """A selection through `any` / `not` (in the shared where or a group's): only those can change under statistics-review S4."""
    import json
    p = _plan(rec)
    text = json.dumps([p.get("where") or [], [g.get("where") for g in p.get("groups") or [] if isinstance(g, dict)]])
    return None if ('"type": "any"' in text or '"type": "not"' in text) else False


def _min_expected(rec: dict) -> float | None:
    """The smallest expected count of the 2x2 table of the test against the other sessions (this result's sessions and the
    baseline's others, at the pooled share); None when the record made no such test or cannot be read."""
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return None
    k, n, b = m.get("k"), m.get("n"), m.get("baseline") if isinstance(m.get("baseline"), dict) else {}
    bk, bn = b.get("k"), b.get("n")
    if not all(isinstance(x, int) for x in (k, n, bk, bn)) or bn <= n or n <= 0:
        return None
    ok, on = bk - k, bn - n
    pool = (k + ok) / (n + on)
    return min(x * q for x in (n, on) for q in (pool, 1 - pool))


def _small_counts_10(rec: dict) -> bool | None:
    """The z-test against the other sessions had a smallest expected count under 10 (stats.EXACT_BELOW since 7.2.1): that test is
    now Fisher's exact test."""
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return False
    if not isinstance(m.get("k"), int) or not isinstance(m.get("n"), int):
        return None
    e = _min_expected(rec)
    return False if e is None else e < 10  # None: no comparison with the other sessions was made, so there was no test to change


def _futures_loss_limit_overnight(rec: dict) -> bool | None:
    p = _plan(rec)
    acct, ex = p.get("account") if isinstance(p.get("account"), dict) else {}, p.get("exits") if isinstance(p.get("exits"), dict) else {}
    return True if acct.get("daily_loss_limit") and ex.get("overnight") else False


def _futures_race(rec: dict) -> bool | None:
    import json
    text = json.dumps(_plan(rec))
    return None if ('"level_break"' in text or '"first_passage"' in text) else False


# ----------------------------------------------------------------------------- what the stored bars hold (kept per file)
_bars_lock = threading.Lock()
_bars: dict = {}  # what was worked out from stored files: subject -> (the version of the files, the answer); only the latest is kept
_states: dict = {}  # (store root, symbol) -> (time read, `_stored_state`)
MOST_KEPT = 20_000


def _once(subject: tuple, version, work: Callable):
    """The answer of `work` about a subject, worked out again only when the files it was read from have another version."""
    with _bars_lock:
        hit = _bars.get(subject)
    if hit is not None and hit[0] == version:
        return hit[1]
    got = work()
    with _bars_lock:
        if len(_bars) >= MOST_KEPT:
            _bars.clear()
        _bars[subject] = (version, got)
    return got


def _stored_state(store, symbol: str, fresh: bool = False) -> tuple:
    """What names the present state of an instrument's stored data, a row for each dataset and file: its bar files with their sizes and
    times, and the current manifest of its option and futures data. Looked at again after SESSIONS_KEPT_SECONDS, or when `fresh`."""
    key = (str(store.root), symbol)
    with _bars_lock:
        hit = _states.get(key)
    if hit is not None and not fresh and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
        return hit[1]
    out: list = []
    for k in store.datasets(symbol):
        if k.dtype == "underlying":
            for f in sorted((store.dataset_dir(k) / "data").glob("*.parquet")) if k.res in ("1d", "1m") else ():
                st = f.stat()
                out.append((k.id, k.res, f.name, st.st_size, st.st_mtime_ns))
        else:
            out.append((k.id, k.res, _manifest_now(store, k)))
    with _bars_lock:
        _states[key] = (time.monotonic(), tuple(out))
    return tuple(out)


def _bar_files(store, symbol: str, res: str, name: str) -> tuple:
    """The files called `name` that an instrument's bars of this size are read from, each with its size and time."""
    return tuple(x for x in _stored_state(store, symbol) if x[1] == res and x[2] == name)


def _daily_rows(store, symbol: str):
    """(sessions, an array with a row each: open, high, low, close, volume) of the daily bars stored now; None without any."""
    files = _bar_files(store, symbol, "1d", "daily.parquet")
    if not files:
        return None

    def work():
        import numpy as np
        import polars as pl
        df = store.read_daily(symbol).filter(pl.col("date").is_not_null())
        return [str(d)[:10] for d in df["date"].to_list()], np.column_stack(
            [df[c].cast(pl.Float64).fill_null(float("nan")).to_numpy() for c in ("open", "high", "low", "close", "volume")])
    return _once(("daily", str(store.root), symbol), files, work)


def _minute_days(store, symbol: str, year: int) -> dict[str, tuple[int, float]]:
    """{session: (the most minutes in a row without a bar between two of its bars, the sum of its bars' volumes)} of a year's
    one-minute bars, for the sessions a study reads them on: those whose bars reach from the open to the close, within 15 minutes at
    each end. One with a bar in under three quarters of its minutes gets no gap (there, a minute without a bar is a minute without a
    trade), and the minutes of a market-wide halt are not a gap."""
    files = _bar_files(store, symbol, "1m", f"{year}.parquet")
    if not files:
        return {}

    def work():
        import polars as pl
        from strata.audit.bars import MARKET_WIDE_HALTS
        from strata.core import calendar as cal
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        df = (store.read_minutes(symbol, date(year, 1, 1), date(year, 12, 31)).drop_nulls(["open", "high", "low", "close"])
              .select(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"),
                      pl.col("volume").cast(pl.Float64).fill_null(0.0))
              .filter(pl.col("m").is_between(570, 959)).sort("d", "m"))
        df = df.filter((pl.col("m") < 780) | ~pl.col("d").is_in(sorted(cal.early_closes(year))))
        ends, out = {d: 780 for d in cal.early_closes(year)}, {}
        for d, first, last, step, n, vol in df.group_by("d", maintain_order=True).agg(
                pl.col("m").min().alias("first"), pl.col("m").max().alias("last"), pl.col("m").diff().max().alias("step"), pl.col("m").n_unique().alias("n"),
                pl.col("volume").sum()).iter_rows():
            end = ends.get(d, 960)
            if first > 585 or last + 1 < end - 15:
                continue
            if d in MARKET_WIDE_HALTS:
                a, b = (int(x[:2]) * 60 + int(x[3:]) for x in MARKET_WIDE_HALTS[d].split("-"))
                have = sorted(set(df.filter(pl.col("d") == d)["m"].to_list()) | set(range(a, b + 1)))
                step = max((y - x for x, y in zip(have, have[1:])), default=0)
            out[str(d)] = ((step or 1) - 1 if n >= 0.75 * (end - 570) else 0, float(vol or 0.0))
        return out
    return _once(("minutes", str(store.root), symbol, year), files, work)


def _periods(rec: dict) -> list[tuple[str, str, str | None, str | None]]:
    """(first session, last session, the end the plan asks for, the start it asks for) of each period a record covers: the plan's own and,
    in a study, those of the groups that have one of their own (when every group has, only theirs are measured)."""
    def one(a, b, asked) -> list[tuple[str, str, str | None, str | None]]:
        end, start = ((str(asked[k])[:10] if isinstance(asked, dict) and asked.get(k) else None) for k in ("end", "start"))
        return [(str(a or b)[:10], str(b)[:10], end, start if a else str(b)[:10])] if b else []  # a record that names no first session: nothing is said of earlier ones
    per, asked = rec.get("period") if isinstance(rec.get("period"), dict) else {}, _plan(rec).get("period")
    if rec.get("asset_class") == "future":
        return one(per.get("first"), per.get("last"), asked)
    if rec.get("kind") == "backtest":
        tested = per.get("tested") if isinstance(per.get("tested"), dict) else {}
        return one(tested.get("start"), tested.get("end"), asked)
    held = rec.get("sessions") if isinstance(rec.get("sessions"), dict) else {}
    whole = one(held.get("first"), held.get("last"), asked)
    groups = [g for g in _plan(rec).get("groups") or [] if isinstance(g, dict)]
    raw = rec.get("_raw") if isinstance(rec.get("_raw"), dict) else {}
    held = [(g or {}).get("sessions") or {} for g in ((raw.get("first") or {}).get("groups") or [])]
    own = [x for g, s in zip(groups, held) if g.get("period") for x in one(s.get("first"), s.get("last"), g["period"])]
    return own if own and all(g.get("period") for g in groups) else whole + own


def _covered(rec: dict) -> tuple[str, str] | None:
    """The first and the last session a record covers."""
    held = _periods(rec)
    return (min(x[0] for x in held), max(x[1] for x in held)) if held else None


def _minutes_covered(rec: dict, store) -> dict[str, tuple[int, float]] | None:
    """`_minute_days` of the sessions the record covers; None when the store cannot say (no store, no period, no one-minute bars)."""
    span_ = _covered(rec)
    if store is None or span_ is None or not rec.get("symbol"):
        return None
    out: dict = {}
    for y in range(int(span_[0][:4]), int(span_[1][:4]) + 1):
        out.update({d: v for d, v in _minute_days(store, str(rec["symbol"]), y).items() if span_[0] <= d <= span_[1]})
    return out or None


def _of_its_period(days: list[str], what: str) -> str:
    """"1 session of its period has `what` (2024-03-05)", "3 sessions of its period have `what` (the first on 2024-03-05)"."""
    n = len(days)
    return f"{n:,} session{'s' if n != 1 else ''} of its period {'has' if n == 1 else 'have'} {what} ({'' if n == 1 else 'the first on '}{min(days)})"


def _minute_gaps(rec: dict, store=None) -> bool | None | str:
    """recompute-studies-1 (engine 7.2.1): three or more minutes in a row without a bar inside a session. With the store, the sessions
    of its period that have such a stretch as stored now; whether its outcome needed those minutes is not known, so it "may be"."""
    try:
        from strata.plan import schema as S
        from strata.plan import validate as V
        if not V.uses_minutes(S.Study.model_validate(_plan(rec))):
            return False
    except Exception:  # noqa: BLE001  (a plan this code cannot read: undecided)
        return None
    held = _minutes_covered(rec, store)
    if held is None:
        return None
    gone = [d for d, (gap, _) in held.items() if gap >= 3]
    return ("May be affected: " + _of_its_period(gone, "three or more minutes in a row without a price") + ". What the price did there now counts as "
            "unknown; before, it counted as did not happen, or an earlier price was used.") if gone else False


def _odd_volume_days(store, symbol: str) -> list[str] | None:
    """The sessions whose stored daily volume is under a twentieth of the median of the 21 sessions around it."""
    held = _daily_rows(store, symbol)
    if held is None:
        return None

    def work() -> list[str]:
        vol = [float(v) for v in held[1][:, 4]]
        return [held[0][i] for i, v in enumerate(vol) if v == v and 20 * v < statistics.median(x for x in vol[max(0, i - 10):i + 11] if x == x)]
    return _once(("odd volumes", str(store.root), symbol), _bar_files(store, symbol, "1d", "daily.parquet"), work)


def _odd_volume(rec: dict, store=None) -> bool | None | str:
    """study-engine-2 (engine 7.2.0): a condition or a value on the day's volume, and a stored volume under a twentieth of the median of
    the 21 sessions around it. With the store, the sessions up to its last one (and three years before its first: averages look back)."""
    if not _names(rec, "volume"):
        return False
    span_ = _covered(rec)
    days = _odd_volume_days(store, str(rec["symbol"])) if store is not None and span_ is not None and rec.get("symbol") else None
    if days is None:
        return None
    odd = [d for d in days if f"{int(span_[0][:4]) - 3}{span_[0][4:]}" <= d <= span_[1]]
    return ("May be affected: " + _of_its_period(odd, "a daily volume that cannot be right, under a twentieth of the days around it") + ". It has no "
            "value now; before, it was used.") if odd else False


def _bar_volumes(rec: dict, store=None) -> bool | None | str:
    """study-engine-6 (engine 7.2.0): the volume-weighted price or the volume between two times, on a session whose one-minute volumes add
    up to more than 1.5 times the day's (seen on Yahoo's bars). With the store, the sessions of its period that are so as stored now."""
    if not _names(rec, "vwap", "volume_between"):
        return False
    held = _minutes_covered(rec, store)
    day = _daily_rows(store, str(rec["symbol"])) if held else None
    if not held or day is None:
        return None
    whole = dict(zip(day[0], (float(v) for v in day[1][:, 4])))
    for d in _odd_volume_days(store, str(rec["symbol"])) or []:
        whole.pop(d, None)  # a daily volume that cannot be right is not compared with
    odd = [d for d, (_, vol) in held.items() if vol > 1.5 * whole.get(d, float("nan"))]
    return ("May be affected: " + _of_its_period(odd, "one-minute volumes that add up to more than one and a half times the day's volume") + ". The "
            "volume-weighted price and the volume between two times have no value there now; before, they were used.") if odd else False


def _said_in_gmt(rec: dict) -> bool | None:
    """study-engine-5 (engine 7.2.0): until then a time said in GMT was stored as London's clock, so the plan alone does not say which
    was meant: the question does, when it names one of them."""
    zones = {str(x.get("zone") or "") for x in _nodes(rec)}
    if "GMT" in {z.upper() for z in zones}:
        return True
    if "Europe/London" not in zones:
        return False
    said = str(rec.get("question") or "")
    if re.search(r"\bgmt\b", said, re.I):
        return True
    return False if re.search(r"\b(london|uk|bst|british)\b", said, re.I) else None


# V14: the corrections of the futures studies and backtests; `_futures_*` read a stored futures record
def _futures_refused(rec: dict, store=None) -> bool | str:
    from strata.futures.plan import refused_now
    why = refused_now(rec, store)
    return f"Strata now refuses this plan before it runs, because it cannot happen as written. {why[0].upper()}{why[1:]}{'' if why.endswith('.') else '.'}" if why else False


def _futures_after_flat(rec: dict) -> bool:
    """A trade whose first bar could not end by the plan's flat time on its trade date."""
    from datetime import datetime, timedelta

    from strata.futures import sessions
    from strata.futures import types as T
    ex = _plan(rec).get("exits") or {}
    if not ex.get("flat_at") or ex.get("overnight"):
        return False
    flat, bar = T.Exits.model_validate(ex).flat_at, timedelta(minutes=_plan(rec)["bar_minutes"])
    return any(datetime.fromisoformat(t["entry_time"].replace("Z", "+00:00")) + bar > sessions.resolve(flat, date.fromisoformat(t["trade_date"])) for t in _trades(rec))


def _futures_off_clock(rec: dict, store=None) -> bool | None:
    """Bars of 10 minutes or more that do not begin on the clock (hourly from 09:30): told from the times the result itself names, which are starts of
    its bars, else from the bars stored now under the name it read. Bars made from smaller ones do begin on the clock, but an entry can have been made
    in one whose first price came five minutes into it or later: told from the smaller bars stored now."""
    from strata.futures import types as T
    p, s = _plan(rec), rec.get("series") or {}
    bar = p.get("bar_minutes") or 0
    if bar <= T.ENTRY_GRACE_MINUTES or (p.get("measure") or {}).get("type") == "relationship":  # two instruments bar by bar: no time of day is asked
        return False
    from strata.futures import feasible
    from strata.futures.store import FuturesStore
    node = (T.FuturesStudy if p.get("measure") else T.FuturesBacktest).model_validate(p)
    spans = feasible.spans(node)
    if spans:  # a window longer than the stored day, or a day without its first or last bar
        if store is None:
            return None
        fs = FuturesStore(store)
        ch = fs.choose(node.symbol, node.series, node.bar_minutes, node.period)
        if feasible.beyond_bars(node, fs.begins_of(ch), ch["dates"]) or fs.lacks_an_end(ch, spans, bar):
            return None
    names, made = s.get("contracts") or [s.get("id")], [m[1] for x in s.get("limitations") or [] if (m := re.fullmatch(r"resampled from (\w+) bars", str(x)))]
    if made:
        asks = "entries" in (p.get("measure") or {})
        due = [x["time"] for x in rec.get("_rows") or [] if asks and x.get("time")] + [t for x in _trades(rec) for t in (x.get("entry_time"), *(f.get("time") for f in x.get("fills") or [] if f.get("reason") == "add")) if t]
        if not due or store is None:
            return None if due else False
        fs = FuturesStore(store)
        held = [k for k in fs.keys() if k.provider == s.get("provider") and k.symbol in names and k.res in made]
        late = set().union(*(fs.late(k, bar) for k in held))
        return None if not held or any(datetime.fromisoformat(t) in late for t in due) else False
    named = [t for x in (_trades(rec) or rec.get("_rows") or []) for t in (x.get("entry_time"), x.get("time"), x.get("break_time"), x.get("up_break_time"), x.get("down_break_time")) if t]
    if named:
        return None if any((int(t[11:13]) * 60 + int(t[14:16])) % bar for t in named) else False
    if store is None:
        return None
    fs = FuturesStore(store)
    held = [k for k in fs.keys() if k.provider == s.get("provider") and k.symbol in names and k.res == s.get("res")]
    return None if not held or any(m % bar for k in held for m in fs.facts(k)["begins"]) else False


def _futures_signal(rec: dict) -> bool | None:
    p = _plan(rec)
    return None if _trades(rec) and ((p.get("entry") or {}).get("type") in ("on_move", "on_break") or p.get("adds")) else False


def _futures_undecided_break(rec: dict) -> bool | None:
    p, f = _plan(rec), (rec.get("figures") or {}).get("all") or {}
    return None if (p.get("measure") or {}).get("type") == "level_break" and (p.get("bar_minutes") or 0) > 1 and (f.get("undecided_in_break_bar") or f.get("both_in_one_bar")) else False


def _futures_late_watch(rec: dict) -> bool | None:
    """A study of breaks whose watch began later than its range ended on a date of its period: whether the price had passed the level by then is not stored."""
    from datetime import timedelta

    from strata.futures import sessions
    from strata.futures import types as T
    m, held = _plan(rec).get("measure") or {}, rec.get("period") or {}
    if m.get("type") != "level_break" or not ((rec.get("figures") or {}).get("all") or {}).get("dates"):
        return False
    m = T.LevelBreak.model_validate(m)
    end, start = sessions.window_moments(m.of)[1], sessions.window_moments(m.watch)[0]
    first, last = date.fromisoformat(held["first"]), date.fromisoformat(held["last"])
    return None if any(sessions.resolve(start, d) > sessions.resolve(end, d) for d in (first + timedelta(days=k) for k in range((last - first).days + 1)) if d.weekday() < 5) else False


def _futures_cut_paths(rec: dict) -> bool | None:
    return None if (_plan(rec).get("measure") or {}).get("type") in ("excursion", "time_to_move") and (rec.get("quality") or {}).get("short_sessions") else False


def _futures_cut_undecided(rec: dict) -> bool | None:
    neither = ((rec.get("figures") or {}).get("all") or {}).get("neither")
    return None if (_plan(rec).get("measure") or {}).get("type") == "first_passage" and neither and (rec.get("quality") or {}).get("short_sessions") else False


# ----------------------------------------------------------------------------- review E1: a trade taken inside a hole of the ladder
_ladders_lock = threading.Lock()
_ladders: dict = {}  # (store root, symbol) -> (time read, {(session, expiration, right): sorted listed strikes})


def _listed_ladders(store, symbol: str) -> dict:
    """The strikes LISTED in the store's option-bar index per (session iso, expiration iso, "C"/"P"), whatever their status: the
    ladder the engine counts over since 7.1.0 (selection._listed_choice). {} when the store has no index that names its contracts."""
    key = (str(getattr(store, "root", "")), symbol)
    with _ladders_lock:
        hit = _ladders.get(key)
        if hit is not None and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
            return hit[1]
    out: dict = {}
    try:
        ix = store.option_bar_index(symbol)
        if ix is not None and not ix.is_empty() and all(c in ix.columns for c in ("date", "expiration", "strike", "right")):
            for d, e, k, r in zip(ix["date"].to_list(), ix["expiration"].to_list(), ix["strike"].to_list(), ix["right"].to_list()):
                out.setdefault((str(d)[:10], str(e)[:10], str(r)[:1].upper()), set()).add(round(float(k), 3))
            out = {k: sorted(v) for k, v in out.items()}
    except Exception:  # noqa: BLE001  (no index: nothing can be decided from it)
        out = {}
    with _ladders_lock:
        _ladders[key] = (time.monotonic(), out)
    return out


_proofs: dict = {}  # (store root, symbol) -> (time read, {(session, expiration): its rows with how they came into the store}, the strikes known)


def _shown(store, symbol: str, day: str, exp: str, right: str, spot: float):
    """The strikes stored for one session, expiration and right, with what the store shows of them (strata.core.ladder, which the engine asks): a
    correction does not call a strike wrong that the engine takes today. None when the store cannot say."""
    from strata.core import ladder as LD
    from strata.data.providers.sources import STRIKE_STEP
    key = (str(getattr(store, "root", "")), symbol)
    with _ladders_lock:
        hit = _proofs.get(key)
    if hit is None or time.monotonic() - hit[0] >= SESSIONS_KEPT_SECONDS:
        try:
            ds = store.option_dataset(symbol, "trade")
            ix, defs = store.option_bar_index(symbol), store.read_contracts(ds)
            rows = LD.evidence(ix, defs, store.read_listed(ds)).select("date", "expiration", "right", "strike", "above", "below", "made_up").sort("strike").partition_by("date", "expiration", as_dict=True)
            hit = (time.monotonic(), {(str(d), str(e)): part for (d, e), part in rows.items()}, LD.known_strikes(ix, defs))
        except Exception:  # noqa: BLE001  (no index, or one that does not name its contracts: nothing is shown)
            hit = (time.monotonic(), {}, {})
        with _ladders_lock:
            _proofs[key] = hit
    part = hit[1].get((day, exp))
    if part is None:
        return None
    mine, other = part.filter(part["right"] == right), part.filter(part["right"] != right)
    if mine.is_empty():
        return None
    near = (date.fromisoformat(exp) - date.fromisoformat(day)).days <= LD.SHORT_DAYS
    return LD.Ladder(mine["strike"].to_numpy(), spot, STRIKE_STEP.get(symbol) if near else None, other["strike"].to_numpy(), mine["above"].to_numpy(),
                     other["above"].to_numpy(), mine["made_up"].to_numpy(), [*LD.known_by(hit[2], date.fromisoformat(exp), date.fromisoformat(day)), *part["below"]])


def _taken_today(now, want: float, n: int = 0, points: float = 0.0, from_leg: bool = False) -> float | None:
    """The strike the engine takes today, over the strikes stored by now, for a leg named by a price, or by a number of listed strikes (or dollars)
    from it or from another leg's strike. None where it takes none, and where the store cannot say. The strike a saved trade took is held
    against it: strikes stored since then may show that a nearer one was listed all along (V15, review: such a trade was called right)."""
    if now is None:
        return None
    ks = now.lk.tolist()
    first = min(ks, key=lambda k: (abs(k - want), k))
    if (abs(first - want) > 1e-6 if from_leg else now.nearer(want) is not None):
        return None
    i = ks.index(first) + n
    if not 0 <= i < len(ks) or (n and now.crossing(first, ks[i]) is not None):
        return None
    return next((k for k in ks if abs(k - ks[i] - points) <= 1e-6), None)


_halves: dict = {}  # (symbol, step) -> (the ladders read, those of them that hold a strike between the whole steps)


def _between_steps(ladders: dict, symbol: str, step: float) -> set:
    """The ladders of `_listed_ladders` that hold a strike between the whole steps, looked for once in each reading of the index."""
    with _ladders_lock:
        hit = _halves.get((symbol, step))
    if hit is not None and hit[0] is ladders:
        return hit[1]
    got = {key for key, ks in ladders.items() if any(abs(k / step - round(k / step)) > 1e-9 for k in ks)}
    with _ladders_lock:
        _halves[(symbol, step)] = (ladders, got)
    return got


def _leg_rules(rec: dict) -> tuple[dict, dict]:
    """The plan's strike rule of each leg id: (by position label -> {leg id: rule}, {leg id: rule} over every position)."""
    p, by_label, flat = _plan(rec), {}, {}
    groups = [(p.get("label"), p.get("legs") or [])] + [(x.get("label"), x.get("legs") or []) for x in p.get("positions") or [] if isinstance(x, dict)]
    for label, legs in groups:
        for l in legs:
            if isinstance(l, dict) and isinstance(l.get("strike"), dict) and l.get("id") is not None:
                by_label.setdefault(label, {})[str(l["id"])] = l["strike"]
                flat.setdefault(str(l["id"]), l["strike"])
    return by_label, flat


def _hole_target(rule: dict, spot: float | None, right: str) -> tuple[float, str] | None:
    """The price the rule needs a listed strike near (the money, a percent target, a fixed strike) and its words; None otherwise."""
    kind = str(rule.get("type") or "")
    if kind == "atm" and spot is not None:
        return float(spot), f"the money ({float(spot):.2f})"
    if kind == "fixed" and isinstance(rule.get("strike"), (int, float)):
        return float(rule["strike"]), f"the fixed strike {float(rule['strike']):g}"
    if kind == "percent_otm" and spot is not None and isinstance(rule.get("percent"), (int, float)):
        pct = float(rule["percent"])
        want = float(spot) * (1 + pct / 100) if right == "C" else float(spot) * (1 - pct / 100)
        return want, f"{pct:g}% out of the money ({want:.2f})"
    return None


def _ladder_holes(rec: dict, store=None) -> bool | None | str:
    """Review E1 (engine 7.2.2), decided from the record's own trades (their session, expiration, right, traded strike, and the
    underlying at the entry) against the ladder listed in the store's index: a trade whose rule needed a listed strike within half
    the ladder's usual (median) spacing of the money, a percent target or a fixed strike, and none was, would not be taken now.
    A sentence naming the trades, False when there is none, None when it cannot be decided (no store, no index for a session).
    A count of strikes across a gap (strikes / from_leg) is not judged here: such a record is only "may be affected"."""
    kinds = _strike_types(rec)
    if not kinds & {"atm", "percent_otm", "fixed", "from_leg"}:
        return False
    if store is None or not rec.get("symbol"):
        return None
    ladders = _listed_ladders(store, str(rec["symbol"]))
    if not ladders:
        return None
    by_label, flat = _leg_rules(rec)
    found, unsure = [], bool(kinds & {"from_leg"}) or any(isinstance(r, dict) and r.get("type") == "atm" and r.get("strikes")
                                                           for m in by_label.values() for r in m.values())
    for t in _trades(rec):
        rules = by_label.get(t.get("strategy")) or flat
        spot = t.get("entry_spot") if isinstance(t.get("entry_spot"), (int, float)) else None
        for l in t.get("legs") or []:
            if not isinstance(l, dict) or l.get("kind", "option") != "option" or not isinstance(l.get("strike"), (int, float)):
                continue
            rule, right = rules.get(str(l.get("id"))), str(l.get("right") or "")[:1].upper()
            tg = _hole_target(rule, spot, right) if isinstance(rule, dict) else None
            if tg is None:
                continue
            day = str(t.get("entry_date") or t.get("entry_time") or "")[:10]
            ks = ladders.get((day, str(l.get("expiration") or "")[:10], right))
            if not ks:
                unsure = True  # this session's ladder is not in the index: nothing can be said about it
                continue
            step = statistics.median(b - a for a, b in zip(ks, ks[1:])) if len(ks) > 1 else 1.0  # the engine's _ladder_step
            want, words = tg
            if not ks[0] - step / 2 - 1e-9 <= want <= ks[-1] + step / 2 + 1e-9:
                continue  # beyond the stored range: a different rule (the band), not a hole
            if min(abs(k - want) for k in ks) <= step / 2 + 1e-9:
                continue
            if _taken_today(_shown(store, str(rec["symbol"]), day, str(l.get("expiration") or "")[:10], right, spot or want), want) == float(l["strike"]):
                continue  # V15: the store shows that no nearer strike was listed; the engine takes this one
            below, above = max((k for k in ks if k < want), default=None), min((k for k in ks if k > want), default=None)
            found.append(f"trade {t.get('id')} ({rec['symbol']} {day} {str(t.get('entry_time') or '')[11:16]}, leg {l.get('id')}: {words} lies "
                         f"between the stored strikes {below:g} and {above:g}, each more than half their usual spacing ({step:g}) away; it "
                         f"traded {float(l['strike']):g})")
    if found:
        more = f", and {len(found) - 3:,} more" if len(found) > 3 else ""
        return (f"It holds {len(found):,} trade{'s' if len(found) != 1 else ''} taken inside a gap of the stored strikes, where the current engine "
                f"takes no trade (a nearer strike may exist that is not stored, so it does not trade a different one): "
                + "; ".join(found[:3]) + more + ". Its trades and every figure would change.")
    return None if unsure else False


def _futures_change_by_size(rec: dict, store=None) -> bool | None:
    """A joined history whose changes of contract were found by the size of a gap: what its plan holds, or measures, over a night can differ. One
    that came with a table of them can have been joined from two files, of which the second table replaced the first: when the store finds a
    change in its period now that no table names, or cannot be asked."""
    s, p = rec.get("series") or {}, _plan(rec)
    if s.get("kind") != "provider_continuous" or s.get("rolls") not in ("detected", "declared") or not ((p.get("exits") or {}).get("overnight") or '"atr"' in json.dumps(p)):
        return False
    if s["rolls"] == "detected" or store is None:
        return None
    from strata.futures.store import FuturesStore
    from strata.futures.types import SeriesRef
    fs, first, last = FuturesStore(store), str(rec["period"]["first"]), str(rec["period"]["last"])
    held = [k for k in fs.keys() if (k.provider, k.symbol) == (s.get("provider"), s.get("id"))]
    looked_for = any(r["how"] != "declared" and first <= str(r["trade_date"]) <= last for k in held for r in fs.rolls(SeriesRef(k.provider, k.symbol), k.res).iter_rows(named=True))
    return None if looked_for or not held else False


def _futures_range(rec: dict) -> bool:
    """A likely range is stored with it: what a result without a trade was given is none."""
    return rec.get("status") != "empty" and any(isinstance(x, list) for x in (rec.get("intervals") or {}).values())


def _futures_few_trades(rec: dict) -> bool:
    """A range worked out from fewer trade dates with a trade than now give one."""
    from strata.futures.intervals import LEAST_TRADED
    from strata.futures.run import trade_days
    return rec.get("kind") == "backtest" and _futures_range(rec) and trade_days(rec) < LEAST_TRADED


# ----------------------------------------------------------------------------- 7.3.0, options backtests (V14; tests/test_v14_options.py)
def _options(t: dict) -> list[dict]:
    return [l for l in t.get("legs") or [] if isinstance(l, dict) and l.get("kind", "option") == "option" and isinstance(l.get("strike"), (int, float))]


def _opened(rec: dict) -> list[dict]:
    """The positions a backtest opened at recorded option trades: its trades, and those that have no exit price."""
    return [t for t in [*_trades(rec), *(rec.get("_unresolved") or [])] if isinstance(t, dict) and _options(t)] if _source(rec) == "options" else []


def _who(found: list, of: list) -> str:
    return "Its only entry was" if len(of) == 1 else f"{len(found):,} of its {len(of):,} entries {'was' if len(found) == 1 else 'were'}"


def _first(found: list[dict]) -> str:
    return f"({'the first ' if len(found) > 1 else ''}on {str(found[0].get('entry_time') or found[0].get('entry_date'))[:16].replace('T', ' at ')})"


def _skipped(rec: dict) -> dict[str, int]:
    """{reason: how many entries were skipped for it}."""
    e = rec.get("entries") if isinstance(rec.get("entries"), dict) else {}
    return {str(s.get("reason")): int(s.get("count") or 0) for s in e.get("skipped") or [] if isinstance(s, dict)}


def _asked_later(rec: dict, store=None) -> bool | None | str:
    """A1: an entry on an option of which the store says that it was first asked for later in that session."""
    of = _opened(rec)
    if not of or store is None:
        return None if of else False
    ix = store.option_bar_index(str(rec.get("symbol")))
    rows = ix.filter(ix["asked_ts"] > 0).select("date", "expiration", "right", "strike", "asked_ts").iter_rows() if "asked_ts" in ix.columns else ()
    asked = {(str(d), str(e), r, round(k, 3)): t for d, e, r, k, t in rows}
    found = [t for t in of if any(asked.get((str(t.get("entry_date"))[:10], str(l.get("expiration"))[:10], str(l.get("right"))[:1], round(float(l["strike"]), 3)), 0)
                                  > (t.get("entry_ts") or float("inf")) for l in _options(t))]
    return (f"{_who(found, of)} on an option that was first downloaded for a later moment of the same day {_first(found)}: the price went there after the entry, and nobody "
            "could have known it then. An entry is now offered only what had been asked for by its own minute, so its trades and every figure can change.") if found else False


def _not_dated(rec: dict, store=None) -> bool | None | str:
    """A1, where the store does not say when an option was asked for: the entries on one that a usual download would not have asked for."""
    of = _opened(rec)
    if not of or store is None or (rec.get("coverage") or {}).get("entries_moment_not_recorded"):
        return None if of and store is None else False
    from strata.plan.backtest import entries_not_recorded
    n = entries_not_recorded(SimpleNamespace(symbol=str(rec.get("symbol"))), of, store)
    return (f"{_who(of[:n], of)} on an option outside what is usually downloaded for a session, and the store does not say when it was asked for. It may be stored "
            "only because the price went there later in the day. A result made now says so; no figure changes.") if n else False


def _no_such_entry(rec: dict) -> bool | str:
    """A3: entries at prices that cannot have existed together, and sizes worked out from less than a cent a share at risk (or paid)."""
    from strata.plan.audit import _priced_impossibly
    of, kind = _opened(rec), str((_plan(rec).get("size") or {}).get("type"))

    def thin(t: dict) -> bool:
        one = (t.get("max_risk") if kind.startswith("risk") else -(t.get("entry_cash") or 0) if kind.startswith("premium") else None)
        return one is not None and one / (t.get("units") or 1) < 0.01 * sum(abs(l.get("ratio") or 0) * (l.get("multiplier") or 100) for l in _options(t)) - 1e-6
    never = [t for t in of if _priced_impossibly(t)]
    sized = [t for t in of if t not in never and thin(t)]
    said = ([f"{_who(never, of)} made at prices no order could have had {_first(never)}: each option at its own last trade, and together the position could not lose, "
             "or could not earn back what it cost."] if never else []) + (
            [f"{_who(sized, of)} sized from almost nothing at risk {_first(sized)}, so that the budget bought any number of units."] if sized else [])
    return " ".join([*said, "Such an entry is now skipped: its trades and every figure can change."]) if said else False


def _nearer_listed(rec: dict, store=None) -> bool | None | str:
    """A4: the trades whose strike lies more than half a dollar from the price their rule names (N strikes away: more than N dollars, and the
    half), where the exchange is known to list every whole dollar: a nearer strike was listed. None where half dollars are stored as well (an
    entry skipped for a gap may be taken there now): the stored strikes themselves now say whether a whole dollar is the nearest one."""
    from strata.data.providers.sources import STRIKE_STEP
    from strata.engine.selection import NEAR_PCT, SHORT_DAYS
    sym, of, (by_label, flat) = str(rec.get("symbol")), _opened(rec), _leg_rules(rec)
    step = STRIKE_STEP.get(sym) if _source(rec) == "options" else None
    if step is None:
        return False
    ladders, found, named = _listed_ladders(store, sym) if store is not None else {}, [], []
    halves = _between_steps(ladders, sym, step)
    unsure = any("falls in a gap" in why for why in _skipped(rec)) and (not ladders or bool(halves))
    for t in of:
        rules, spot, day = by_label.get(t.get("strategy")) or flat, t.get("entry_spot"), str(t.get("entry_date"))[:10]
        at = {str(l.get("id")): float(l["strike"]) for l in _options(t)}
        for l in _options(t) if isinstance(spot, (int, float)) else ():
            rule, right, exp = rules.get(str(l.get("id"))) or {}, str(l.get("right"))[:1], str(l.get("expiration"))[:10]
            n, points, from_leg = int(rule.get("strikes") or 0), float(rule.get("points") or 0), rule.get("type") == "from_leg"
            tg = (at.get(str(rule.get("leg"))), f"leg {rule.get('leg')}") if from_leg and n else None if from_leg else _hole_target(rule, float(spot), right)
            if tg is None or tg[0] is None or abs(tg[0] - spot) > spot * NEAR_PCT / 100 or (date.fromisoformat(exp) - date.fromisoformat(day)).days > SHORT_DAYS:
                continue
            off, room = abs(at[str(l.get("id"))] - tg[0] - points), abs(n) * step + (0 if from_leg else step / 2)
            now = _shown(store, sym, day, exp, right, float(spot)) if off > room + 1e-9 and store is not None else None
            if _taken_today(now, tg[0], n, points, from_leg) == at[str(l.get("id"))]:
                continue  # V15: the store shows that no nearer strike was listed; the engine takes this one
            if off > room + 1e-9:
                found.append(t)
                named.append(f"{day} at {str(t.get('entry_time'))[11:16]}, leg {l.get('id')}: {tg[1]}{f' {n:+d} strikes' if n else f' {points:+g} dollars' if points else ''}, "
                             f"traded {at[str(l.get('id'))]:g}")
            elif (n or off > step / 4 + 1e-9) and any((day, exp, r) in halves for r in "CP"):
                unsure = True
    if not found:
        return None if unsure else False
    who, more = _who(list({id(t): t for t in found}), of), f"; and {len(named) - 3:,} more" if len(named) > 3 else ""
    return (f"{who} on a strike although a nearer one was listed ({'; '.join(named[:3])}{more}). Near its price {sym} lists every whole dollar in the expirations of the "
            "coming week. A neighbour is no longer taken for the strike asked for, so its trades and every figure can change.")


def _absent_or_not_stored(rec: dict) -> bool | str:
    """A6: skipped entries put down to a strike, or an expiration, that does not exist, in words that were also used where the store lacks it."""
    skipped, rules = _skipped(rec), [l.get("strike") or {} for l in _legs(rec)]
    n = skipped.get("no strike near enough", 0)
    if any(r.get("type") == "from_leg" and r.get("strikes") for r in rules):
        n += skipped.get("no contract with that expiration", 0)
    return (f"May be affected: for {n:,} of its skipped entries it says that no such strike or expiration was listed. It may be listed and not stored; such entries are now "
            "counted as not stored. No figure changes.") if n else False


def _open_unsaid(rec: dict) -> bool | str:
    """A7: positions that were opened and have no exit price, and a headline that does not say so."""
    n = len(rec.get("_unresolved") or [])
    return (f"{n:,} position{' was' if n == 1 else 's were'} opened and {'has' if n == 1 else 'have'} no exit price, and its headline does not say so. One made now does. "
            "No figure changes.") if n and "no exit price" not in str(rec.get("headline")) else False


def _sold_after_the_first_end(rec: dict) -> bool:
    """A8: withheld by the check of its exits, with a later option that was sold after the day an earlier one ended."""
    checks = (rec.get("check") or {}).get("checks") or [] if rec.get("status") == "withheld" else []
    ends = lambda t: {str(l.get("expiration"))[:10] for l in _options(t)}  # noqa: E731
    return any(c.get("name") == "exits" and not c.get("ok") for c in checks) and any(len(ends(t)) > 1 and str(t.get("exit_time"))[:10] > min(ends(t)) for t in _trades(rec))


def _dividends_unsaid(rec: dict, store=None) -> bool | None:
    """A11: shares held overnight, a record that counts no dividend left out, and a store that does not hold the dividends of those days."""
    said = rec.get("dividends_left_out") or {}
    over = [t for t in _trades(rec) if str(t.get("exit_time"))[:10] > str(t.get("entry_date"))[:10] and any(l.get("kind") == "stock" and l.get("contracts") for l in t.get("legs") or [])]
    if not over or said.get("trades") or said.get("unknown"):
        return False
    if store is None:
        return None
    from strata.plan.backtest import dividends_left_out
    return "unknown" in dividends_left_out(SimpleNamespace(symbol=str(rec.get("symbol"))), over, store)


def _in_all(rec: dict) -> list[dict]:
    """Every position with an option in it that a backtest opened, whatever its prices came from: its trades and those without an exit price."""
    return [t for t in [*_trades(rec), *(rec.get("_unresolved") or [])] if isinstance(t, dict) and _options(t)]


def _prices_mode(rec: dict) -> str:
    used = (rec.get("prices") or {}).get("used") if isinstance(rec.get("prices"), dict) else None
    return str(used or _plan(rec).get("prices") or "")


def _off_its_place(rec: dict, room: Callable[[float, dict], float]) -> list[dict]:
    """The positions with a leg whose strike lies further than `room` (the share's price, the rule) from the place the plan names."""
    (by_label, flat), found = _leg_rules(rec), []
    for t in _in_all(rec):
        rules, spot = by_label.get(t.get("strategy")) or flat, t.get("entry_spot")
        for l in _options(t) if isinstance(spot, (int, float)) and spot > 0 else ():
            rule = rules.get(str(l.get("id"))) or {}
            place = _hole_target(rule, float(spot), str(l.get("right"))[:1])
            if place is None:
                continue
            steps = int(rule.get("strikes") or 0) * _made_step(float(spot))
            if abs(float(l["strike"]) - place[0] - float(rule.get("points") or 0) - steps) > room(float(spot), rule):
                found.append(t)
                break
    return found


def _made_step(spot: float) -> float:
    """How far apart the strikes of modeled prices are."""
    return 0.5 if spot < 50 else 1.0 if spot < 1000 else 5.0


def _last_modeled_strike(rec: dict) -> bool | str:
    """V14, round 2: on modeled prices the last strike they were made for was taken for one further out, and the check did not look."""
    if rec.get("kind") != "backtest" or _prices_mode(rec) != "modeled":
        return False
    of, (by_label, flat) = _in_all(rec), _leg_rules(rec)
    found = _off_its_place(rec, lambda spot, rule: max(_made_step(spot * 0.97), _made_step(spot * 1.03)) + (max(0.5, abs(rule["points"]) / 10) if rule.get("points") else 0.0) + 1e-6)
    for t in of:
        rules, spot = by_label.get(t.get("strategy")) or flat, t.get("entry_spot")
        cost = lambda l: (rules.get(str(l.get("id"))) or {})  # noqa: E731
        if t not in found and isinstance(spot, (int, float)) and any(cost(l).get("type") == "premium" and isinstance(l.get("entry_mid"), (int, float))
                                                                    and abs(l["entry_mid"] - float(cost(l).get("dollars") or 0)) > 0.6 * _made_step(spot * 1.03) + 0.02 for l in _options(t)):
            found.append(t)
    return (f"{_who(found, of)} on another strike than the plan asks for {_first(found)}: modeled prices are made for the strikes near the share's price, and the last of them was "
            "taken for one further out. Such an entry is now skipped, so its trades and every figure can change.") if found else False


def _last_quoted_strike(rec: dict) -> bool | None:
    """The same on end-of-day quotes, where the record does not hold the strikes that were quoted: undecided where one lies far from its place."""
    return None if rec.get("kind") == "backtest" and _prices_mode(rec) == "end_of_day" and _off_its_place(
        rec, lambda spot, rule: 0.025 * spot + 5 * abs(int(rule.get("strikes") or 0))) else False


def _crossed_quote(rec: dict) -> bool | None:
    """V14, round 3: withheld on end-of-day quotes because another strike was nearer the price or the delta asked for: the nearest one had a quote that is no price (the
    bid above the ask), and its neighbour was taken. Such an entry is skipped now."""
    checks = (rec.get("check") or {}).get("checks") or [] if rec.get("status") == "withheld" and _prices_mode(rec) == "end_of_day" else []
    return None if any(c.get("name") == "strikes" and not c.get("ok") and "another listed strike was nearer" in str(c.get("examples")) for c in checks) else False


def _spot_of_other_shares(rec: dict, store=None) -> bool | None | str:
    """V14, round 2: modeled prices worked out from a share price that was not divided for a split yet (or already was)."""
    of = _in_all(rec) if rec.get("kind") == "backtest" and _prices_mode(rec) == "modeled" else []
    if not of or store is None:
        return None if of else False
    sym = str(rec.get("symbol"))
    splits = [(str(r["ex_date"])[:10], float(r["ratio"])) for r in store.read_corporate_actions(sym).to_dicts() if r.get("action") == "split" and r.get("ratio")]
    last = max(str(t.get("exit_time") or t.get("entry_date"))[:10] for t in of)
    first = str(((rec.get("period") or {}).get("tested") or {}).get("start") or min(str(t.get("entry_date")) for t in of))[:10]
    if store.price_adjustment(sym) != "split" or not any(first <= d <= last for d, _ in splits):
        return False
    days, rows = _daily_rows(store, sym)
    close = {d: float(rows[i][3]) for i, d in enumerate(days)}
    then = lambda d: close.get(d, float("nan")) * math.prod(r for x, r in splits if x > d)  # noqa: E731  (in the shares of that day)
    found = [t for t in of if isinstance(t.get("entry_spot"), (int, float)) and abs(t["entry_spot"] / (then(str(t.get("entry_date"))[:10]) or float("nan")) - 1) > 0.10]
    return (f"{_who(found, of)} worked out from a share price in the shares of another day {_first(found)}: {sym} was split in this period. Its trades and every figure can "
            "change.") if found else False


def _holes(store, symbol: str, year: int) -> dict[str, frozenset]:
    """{session: the minutes of its regular hours without a share bar} of a year; a session without any bar is not among them."""
    files = _bar_files(store, symbol, "1m", f"{year}.parquet")
    if not files:
        return {}

    def work():
        import polars as pl
        from strata.core import calendar as cal
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        df = store.read_minutes(symbol, date(year, 1, 1), date(year, 12, 31)).select(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        early = set(cal.early_closes(year))
        return {str(d): frozenset(range(570, 780 if d in early else 960)) - frozenset(ms) for d, ms in df.group_by("d").agg("m").iter_rows()}
    return _once(("holes", str(store.root), symbol, year), files, work)


def _exit_in_a_silent_minute(rec: dict, store=None) -> bool | None:
    """V14, round 2: in a minute without a share bar no target, stop or waiting exit was carried out, though the options may have traded; and a
    move of the share that met its level exactly was not met. Undecided where a position was open through such a minute, or could have met one."""
    if rec.get("kind") != "backtest" or _prices_mode(rec) not in ("intraday", "modeled") or not _in_all(rec):
        return False
    x = _plan(rec).get("exits") if isinstance(_plan(rec).get("exits"), dict) else {}
    for t in _in_all(rec):
        for key, way in (("underlying_up", 1), ("underlying_down", -1)):
            level = float(t.get("entry_spot") or 0) * (1 + way * float(x.get(key) or 0) / 100) * 100
            if x.get(key) and level and abs(level - round(level)) < 1e-6:  # a price in whole cents can be exactly there
                return None
    waits = any(x.get(k) for k in ("profit_target", "stop_loss", "underlying_up", "underlying_down", "after_minutes"))
    of = [t for t in _in_all(rec) if waits or t.get("exit_kind") == "delayed"]
    if not of or store is None:
        return None if of else False
    for t in of:
        a, b = str(t.get("entry_date"))[:10], str(t.get("exit_time") or t.get("entry_date"))[:10]
        last = _minute_of(t.get("exit_time"))
        for year in range(int(a[:4]), int(b[:4]) + 1):
            for d, missing in _holes(store, str(rec.get("symbol")), year).items():
                if a <= d <= b and any((d > a or m >= int(t.get("entry_minute") or 0)) and (d < b or last is None or m < last) for m in missing):
                    return None
    return False


def _minute_of(when: Any) -> int | None:
    x = str(when or "")
    return int(x[11:13]) * 60 + int(x[14:16]) if len(x) >= 16 and x[11:13].isdigit() and x[14:16].isdigit() else None


def _one_unit_short(rec: dict) -> bool | None | str:
    """V14, round 2: sized by a budget that pays for a whole number of units exactly; the computer's 110.00000000000001 for 1.10 a share left one out."""
    p = _plan(rec)
    z, acc = p.get("size") if isinstance(p.get("size"), dict) else {}, p.get("account") if isinstance(p.get("account"), dict) else {}
    kind, value, capital = str(z.get("type") or ""), float(z.get("value") or 0), float(acc.get("capital") or 100_000)
    of = _in_all(rec) if rec.get("kind") == "backtest" and kind.startswith(("risk", "premium")) else []
    if not of:
        return False
    if z.get("basis") == "stop_loss" and kind.startswith("risk"):  # its record does not hold the loss at the stop that sized it
        return None if kind.endswith("dollars") or acc.get("reinvest") is False else False
    ends = sorted((float(t["exit_ts"]), float(t.get("pnl") or 0)) for t in _trades(rec) if t.get("exit_ts"))
    found = []
    for t in of:
        base = capital + (sum(x for at, x in ends if at <= float(t.get("entry_ts") or 0)) if acc.get("reinvest", True) else 0.0)
        units = int(t.get("units") or 0)
        one = (t.get("max_risk") if kind.startswith("risk") else -(t.get("entry_cash") or 0)) or 0
        if units and one > 0 and abs((value if kind.endswith("dollars") else value / 100 * base) / (one / units) - (units + 1)) <= 2e-9:
            found.append(t)
    return (f"{_who(found, of)} one unit smaller than its budget pays for {_first(found)}: the budget came out at a whole number of units exactly. It buys them all now, so every "
            "dollar figure can change.") if found else False


def _ends_inside(rec: dict) -> bool | None:
    """V14, round 2: entries near the end of the stored option prices, left out although their option can end inside them."""
    if rec.get("kind") != "backtest":
        return False
    picked = any(isinstance(l.get("expiration"), dict) and (l["expiration"].get("pick") or ("nearest" if float(l["expiration"].get("days") or 0) > 7 else "exact")) != "exact" for l in _legs(rec))
    left = any("still be open when the stored option prices end" in why for why in _skipped(rec)) or (_prices_mode(rec) == "end_of_day" and bool(rec.get("_unresolved")))
    return None if picked and left else False


def _even_trades(rec: dict) -> bool | str:
    """V14, round 2: a trade that came out exactly even, kept as 0.00000000000006 and counted as a winner (or a loser)."""
    of = _trades(rec) if rec.get("kind") == "backtest" else []
    n = sum(1 for t in of if isinstance(t.get("pnl"), (int, float)) and 0 < abs(t["pnl"]) < 1e-9)
    return (f"{n:,} of its {len(of):,} trades came out exactly even and {'was' if n == 1 else 'were'} counted as a gain or a loss. {'It is' if n == 1 else 'They are'} neither now, so its "
            "winners, losers and share of winning trades change; its result in dollars does not.") if n else False


def _beyond_its_worth(rec: dict) -> bool | str:
    """V14, round 3: a worst or a best while open, or an account at a close, that options which expire together (and shares held with them) cannot be
    worth together: each stood at its own last trade."""
    from strata.engine.margin import stood_between
    if rec.get("kind") != "backtest" or rec.get("status") == "withheld":
        return False
    p, of = _plan(rec), _trades(rec)
    costs, acc, size = ((p.get(k) if isinstance(p.get(k), dict) else {}) for k in ("costs", "account", "size"))
    held = [(t, stood_between(t, float(costs.get("commission_per_contract") or 0))) for t in of]
    held = [(t, b) for t, b in held if b is not None]
    out = [t for t, (lo, hi) in held if (t.get("mae") is not None and t["mae"] < lo - 0.01) or (t.get("mfe") is not None and t["mfe"] > hi + 0.01)]
    day = lambda t, k: str(t.get(f"{k}_time") or t.get(f"{k}_date"))[:10]  # noqa: E731
    ends = sorted((day(t, "exit"), float(t.get("pnl") or 0)) for t in of)
    made, dates, total = [0.0], [d for d, _ in ends], 0.0
    for _, x in ends:
        total += x
        made.append(total)
    over, closes = [(day(t, "entry"), day(t, "exit"), b) for t, b in held if day(t, "entry") < day(t, "exit")], []
    bounded = {(day(t, "entry"), day(t, "exit"), id(t)) for t, _ in held}
    others = [(day(t, "entry"), day(t, "exit")) for t in of if day(t, "entry") < day(t, "exit") and (day(t, "entry"), day(t, "exit"), id(t)) not in bounded]
    for d, v in ((rec.get("_raw") or {}).get("equity") or []) if over else []:
        now = [b for a, z, b in over if a <= d < z]
        if now and not any(a <= d < z for a, z in others):
            base = float(acc.get("capital") or 100_000) + made[bisect_right(dates, d)]
            if v < base + sum(lo for lo, _ in now) - 0.01 or v > base + sum(hi for _, hi in now) + 0.01:
                closes.append(d)
    if not out and not closes:
        return False
    n, m = len(out), len(closes)
    said = [f"In {f'{n:,} of its {len(of):,} trades' if len(of) > 1 else 'its only trade'} {_first(out)} the worst or best while open is more than the position could lose or make"] if out else []
    said += [f"{'on' if out else 'On'} {m:,} close{'s' if m != 1 else ''} ({'the first ' if m > 1 else ''}on {closes[0]}) the account stood where its open positions could not have brought it"] if closes else []
    resized = str(size.get("type") or "").endswith("percent") and acc.get("reinvest", True) and any(
        a is not b and str(a.get("entry_time")) < str(b.get("entry_time")) < str(a.get("exit_time")) for a in out for b in of)
    return (f"{', and '.join(said)}: each option stood at its own last trade, and one of them had not traded for a while. A position is now held to what its options can be worth "
            f"together, so worst and best while open can change{', and with them the largest fall of the account' if closes else ''}. "
            + ("The size of a trade entered while such a one was open can change too." if resized else "What each trade made stays as it is."))


def _last_prices(store, symbol: str, year: int) -> dict[str, tuple[float, float]]:
    """{session: (the last price of its regular hours, its official close)} of a year, as the prices are stored."""
    files = _bar_files(store, symbol, "1m", f"{year}.parquet")
    days = _daily_rows(store, symbol)
    if not files or days is None:
        return {}

    def work():
        import polars as pl
        from strata.core import calendar as cal
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        df = store.read_minutes(symbol, date(year, 1, 1), date(year, 12, 31)).select(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"),
                                                                                    pl.col("close").cast(pl.Float64)).drop_nulls()
        early = sorted(cal.early_closes(year))
        df = df.filter(pl.col("m").is_between(570, 959) & ((pl.col("m") < 780) | ~pl.col("d").is_in(early))).sort("d", "m")
        close = {d: float(days[1][i][3]) for i, d in enumerate(days[0])}
        return {str(d): (float(p), close[str(d)]) for d, p in df.group_by("d", maintain_order=True).agg(pl.col("close").last()).iter_rows() if str(d) in close}
    return _once(("last", str(store.root), symbol, year), (files, _bar_files(store, symbol, "1d", "daily.parquet")), work)


def _with_shares_settled(rec: dict, store) -> list[tuple[dict, bool, float | None]]:
    """The trades whose options were all settled beside shares: (trade, whether a rule sold the shares apart, the last minute's price over the official
    close; None when the store cannot say)."""
    from strata.plan.insight import SETTLED
    out = []
    for t in _trades(rec) if rec.get("kind") == "backtest" and rec.get("status") != "withheld" else []:
        stock = [l for l in t.get("legs") or [] if isinstance(l, dict) and l.get("kind") == "stock"]
        if not stock or not _options(t) or any(str(l.get("exit_reason")) not in SETTLED for l in _options(t)):
            continue
        d = str(t.get("exit_time") or t.get("exit_date"))[:10]
        last, close = _last_prices(store, str(rec.get("symbol")), int(d[:4])).get(d, (None, None)) if store is not None else (None, None)
        out.append((t, any(str(l.get("exit_reason")) not in (*SETTLED, "expiration") for l in stock), last / close if last and close else None))
    return out


def _shares_beside_a_settlement(rec: dict, store=None) -> bool | None | str:
    """V14, round 3: shares that a rule sold at the last minute's price while the options they were held with were settled at the official close; and a
    worst or best while open that was taken in that minute, the shares at the one price and the options at the other."""
    of, all_, maybe = _with_shares_settled(rec, store), _trades(rec), False
    sold = [t for t, apart, r in of if apart and r is not None and abs(r - 1) * float(t.get("exit_spot") or 100) > 0.005]
    marked = []
    fee = float(((_plan(rec).get("costs") or {}).get("commission_per_contract")) or 0)
    for t, apart, r in of:
        maybe = maybe or r is None
        if apart or r is None or t in sold or t.get("mae") is None or t.get("mfe") is None or abs(r - 1) * float(t.get("exit_spot") or 100) <= 0.005:
            continue
        def worth(shares_at: float, t=t) -> float:  # noqa: E306
            return float(t.get("entry_cash") or 0) - fee * sum(float(l.get("contracts") or 0) for l in _options(t)) + sum(
                (1 if l.get("side") == "buy" else -1) * float(l.get("contracts") or 0) * float(l.get("multiplier") or 1) * float(l.get("exit_mid") or 0)
                * (shares_at if l.get("kind") == "stock" else 1) for l in t["legs"])
        then, now = worth(r), worth(1.0)   # that last minute as it was valued, and as it is
        if abs(t["mae"] - then) < 0.011 or abs(t["mfe"] - then) < 0.011 or not t["mae"] - 0.011 < now < t["mfe"] + 0.011:
            marked.append(t)
    if sold:
        return (f"In {f'{len(sold):,} of its {len(all_):,} trades' if len(all_) > 1 else 'its only trade'} {_first(sold)} the shares were sold at the last minute's price while the options held with them "
                "were settled at the official close. They end at that close together now, so what such a trade made, and every figure, can change.")
    if marked:
        return (f"In {f'{len(marked):,} of its {len(all_):,} trades' if len(all_) > 1 else 'its only trade'} {_first(marked)} the last minute counted the shares at their last trade and the options at "
                "the official close. Both stand at the official close now, so worst and best while open can change; what each trade made does not.")
    return None if maybe else False


def _ended_with_its_options(rec: dict, store=None) -> bool | None | str:
    """The same where the two prices are equal: only what the end of the trade is called changes."""
    of = _with_shares_settled(rec, store)
    n = sum(1 for _, apart, r in of if apart and r is not None and abs(r - 1) < 5e-5)
    return (f"{n:,} of its trades {'is' if n == 1 else 'are'} said to have been closed by a rule in the minute in which its options were settled. A position whose options are settled ends with them, "
            "and is now called held to expiration. No figure changes.") if n else False


def _never_split(rec: dict, store) -> bool:
    """Whether the store knows of no split of these shares at all: then no correction about splits can touch a result, whatever else cannot be read of it."""
    return store is not None and not any(r.get("action") == "split" and r.get("ratio") for r in store.read_corporate_actions(str(rec.get("symbol") or _plan(rec).get("symbol"))).to_dicts())


def _raw_across_a_split(rec: dict, store=None) -> bool | None | str:
    """V14, round 3: share prices stored as they were traded on both sides of a split, and conditions that look back over it. (Without one nothing was read across that day.)"""
    if not any(_plan(rec).get(k) for k in ("entry", "positions")):
        return False
    from strata.plan import backtest as B
    from strata.plan import schema as S
    tested = (rec.get("period") or {}).get("tested") or {}
    try:
        plan = S.Backtest.model_validate(_plan(rec))
        if not B._conditions_reach(plan):
            return False
        if store is None:
            return None
        raw = B.raw_across_a_split(plan, store, date.fromisoformat(str(tested["start"])[:10]), date.fromisoformat(str(tested["end"])[:10]))
    except Exception:  # noqa: BLE001  (a plan of an older form, or no period recorded)
        return False if _never_split(rec, store) else None
    return (f"The stored prices of {plan.symbol} were not adjusted for {raw[0]}, so to its conditions that day looked like {raw[1]}. Import them again, adjusted for splits, before "
            "running it again; its trades and every figure can change.") if raw else False


def _groups_on_other_days(rec: dict) -> bool | None:
    """A group that could not be judged on days another group counts."""
    from strata.plan import insight as I
    if len((rec.get("figures") or {}).get("groups") or []) < 2:
        return False
    first = I._first(rec)
    return I.same_ground(first) is not None if first.get("groups") else None


def _groups_with_days_in_common(rec: dict) -> bool | None:
    """Two groups that count a day both, and a chance figure for their difference."""
    from strata.plan import insight as I
    if (((rec.get("figures") or {}).get("difference")) or {}).get("p_value") is None:
        return False
    own = [I._outcomes(g) for g in I._first(rec).get("groups") or []]
    return bool(own[0].keys() & own[1].keys()) if len(own) == 2 and all(own) else None


def _study_across_a_raw_split(rec: dict, store=None) -> bool | None | str:
    """V14, round 3: the same for a question that looks from one day to another."""
    reach, span = _reach(_plan(rec)), _covered(rec)
    if not any(reach):
        return False
    if store is None or span is None:
        return False if _never_split(rec, store) else None
    from types import SimpleNamespace

    from strata.plan.backtest import raw_across_a_split
    try:
        raw = raw_across_a_split(SimpleNamespace(symbol=str(rec["symbol"])), store, *(date.fromisoformat(str(d)[:10]) for d in span[:2]), reach)
    except Exception:  # noqa: BLE001  (prices that are no longer stored)
        return None
    return (f"The stored prices of {rec['symbol']} were not adjusted for {raw[0]}, so in this answer that day looked like {raw[1]}. Import them again, adjusted for splits, before running it "
            "again; its figures can change.") if raw else False


def _dollars_before_a_split(rec: dict, store=None) -> bool | None | str:
    """V14, round 3: a dollar amount in an entry condition was one of today's shares on the days before a split. The entry moments of its period are worked out again."""
    entry = _plan(rec).get("entry") if isinstance(_plan(rec).get("entry"), dict) else {}
    if not (entry.get("where") or entry.get("trigger") or any(p.get("when") for p in _plan(rec).get("positions") or [] if isinstance(p, dict))):
        return False
    from strata.plan import backtest as B
    from strata.plan import schema as S
    tested = (rec.get("period") or {}).get("tested") or {}
    first, last, was = str(tested.get("start") or "")[:10], str(tested.get("end") or "")[:10], (rec.get("_raw") or {}).get("moments")
    try:
        plan = S.Backtest.model_validate(_plan(rec))
        if not B.dollars_in_conditions(plan):
            return False
        if store is None:
            return None
        if store.price_adjustment(plan.symbol) != "split" or store.split_factor(plan.symbol, date.fromisoformat(first or "1900-01-01")) == 1:
            return False   # its shares are still those of today
        if not first or not last or not isinstance(was, list):
            return None
        now = B.moments(plan, store)["moments"]
    except Exception:  # noqa: BLE001  (a plan of an older form, or a store that no longer holds its prices: it may be affected)
        return False if _never_split(rec, store) else None
    asked = lambda ms: {(m.get("position"), str(m.get("date")), int(m.get("minute") or 0)) for m in ms if first <= str(m.get("date")) <= last}  # noqa: E731
    n = len(asked(was) ^ asked(now))
    return (f"A dollar amount in its conditions was read in today's shares, and {plan.symbol} was split since: {n:,} of its entry moments {'is' if n == 1 else 'are'} different in the shares of "
            "each day. Its trades and every figure can change.") if n else False


def _price_exit_slipped(rec: dict) -> bool | None | str:
    """users r1 A1 (engine 7.2.3): a backtest with a profit target or a stop and slippage other than zero. Until 7.2.3 those were checked
    on the position's value after slippage against its entry after slippage, so every one of its trades could have closed at another
    minute. None when the record does not say its costs."""
    x = _plan(rec).get("exits") if isinstance(_plan(rec).get("exits"), dict) else {}
    has = [w for k, w in (("profit_target", "a profit target"), ("stop_loss", "a stop")) if x.get(k)]
    if not has:
        return False
    c = _plan(rec).get("costs")
    if not isinstance(c, dict):
        return None
    pct, dol = float(c.get("slippage_percent") or 0), float(c.get("slippage_dollars") or 0)
    if not (pct or dol):
        return False
    slip = " and ".join(w for w in ((f"{pct:g}%" if pct else ""), (f"${dol:g} a share" if dol else "")) if w)
    return (f"It has {' and '.join(has)} and slippage of {slip} on every fill. Before engine 7.2.3 targets and stops were checked on the "
            "prices after slippage, measured from the entry after slippage, so stops fired early and targets late (one cent a leg made a "
            "spread sold for 0.08 that moved to 0.10 count as down 100% instead of 25%). They are now checked on the recorded prices, "
            "with slippage charged on the fills only. Running it again gives the corrected result; its trades and every figure can change.")


def _sized_at_stop_slipped(rec: dict) -> bool | None:
    """review2 E2-1 (engine 7.2.4): a backtest sized by the loss at the stop with slippage above zero. From 7.2.3 the stop fired at its
    level on recorded prices while the sizing still took value% of the premium after slippage, which left out the slippage of the entry
    and of the closing fills: the position was larger than the budget allows. None when the record does not say its costs."""
    z = _plan(rec).get("size") if isinstance(_plan(rec).get("size"), dict) else {}
    if z.get("basis") != "stop_loss" or not str(z.get("type") or "").startswith("risk"):
        return False
    c = _plan(rec).get("costs")
    if not isinstance(c, dict):
        return None
    return bool(float(c.get("slippage_percent") or 0) or float(c.get("slippage_dollars") or 0))


def _price_exit_unrecorded(rec: dict) -> bool:
    """users r1 A2 (engine 7.2.3): a backtest with at least one trade closed by a price rule (target, stop, trailing stop) whose record
    has no price_exit. Before 7.2.3 such a rule was held while a leg had no fresh trade, and nothing says when its level was reached."""
    return any(t.get("exit_reason") in ("profit_target", "stop_loss", "trailing_stop") and not t.get("price_exit") for t in _trades(rec))


def _price_rules(rec: dict) -> set[str]:
    x = _plan(rec).get("exits") if isinstance(_plan(rec).get("exits"), dict) else {}
    return {k for k in ("profit_target", "stop_loss") if x.get(k)}


def _most_legs(rec: dict) -> int:
    p = _plan(rec)
    return max(len(x.get("legs") or []) for x in [p, *(q for q in p.get("positions") or [] if isinstance(q, dict))])


def _shares(rec: dict) -> bool:
    p = _plan(rec)
    return any(x.get("shares") for x in [p, *(q for q in p.get("positions") or [] if isinstance(q, dict))])


def _late_exit(rec: dict) -> bool:
    """review2 E2-2 and E2-6 (engine 7.2.4): a target or stop carried out later than it was reached. Its record names the first minute
    ANY of them was reached and only the legs waited for at first, so it can be wrong when the plan has two such rules or two legs."""
    return (len(_price_rules(rec)) > 1 or _most_legs(rec) > 1) and any(isinstance(t.get("price_exit"), dict) and bool(t["price_exit"].get("late")) for t in _trades(rec))


def _never_carried_out(rec: dict) -> bool | None:
    """review2 E2-4 (engine 7.2.4): a target or stop reached at the last known prices of a trade that something else closed. An older
    record holds nothing of it, so it "may be" whenever a trade was closed by anything but the plan's only such rule."""
    ts, rules = _trades(rec), _price_rules(rec)
    if not rules or any("price_exit_unfilled" in t for t in ts):
        return False
    return None if any(rules - {t.get("exit_reason")} for t in ts) else False


# ----------------------------------------------------------------------------- 7.4.0 (V15)
def _gap_that_was_none(rec: dict, store=None) -> bool | None | str:
    """Entries left out for a gap in the stored strikes where the store shows that there is none: on a day the record names, every two neighbours that
    the price passed stood next to each other on the provider's list. Undecided for the days it does not name, and without a store."""
    n = sum(k for why, k in _skipped(rec).items() if "falls in a gap" in why)
    if not n or _source(rec) != "options":
        return False
    days = [str(d)[:10] for s in (rec.get("entries") or {}).get("skipped") or [] if "falls in a gap" in str(s.get("reason")) for d in s.get("examples") or []]
    of = {(int((l.get("expiration") or {}).get("days") or 0), str(l.get("right") or "")[:1].upper()) for l in _legs(rec)}
    if store is None or not days or not of:
        return None
    sym, none = str(rec.get("symbol")), []
    for day in dict.fromkeys(days):
        d = date.fromisoformat(day)
        bars = store.read_minutes(sym, d, d)
        if bars is None or bars.is_empty():
            continue
        low, high = float(bars["low"].min()), float(bars["high"].max())
        ladders = [_shown(store, sym, day, (d + timedelta(days=ahead)).isoformat(), r, (low + high) / 2) for ahead, r in of]
        if all(x is not None and (in_reach := x.lk[(x.lk >= x.lk[x.lk <= low].max(initial=x.lk[0])) & (x.lk <= x.lk[x.lk >= high].min(initial=x.lk[-1]))]).size
               and x.crossing(in_reach[0], in_reach[-1]) is None for x in ladders):
            none.append(day)
    if not none:
        return None
    from strata.plan.insight import day_words
    *more, last = [day_words(d) for d in none]
    return (f"{n:,} of its entry moments {'was' if n == 1 else 'were'} left out because a strike nearer the price might have been missing from the stored prices. On "
            f"{', '.join(more)}{' and ' if more else ''}{last} none was missing: the provider's own list of contracts goes from one stored strike to the next. "
            "A new run takes such an entry, so its trades and every figure can change.")


def _beside_finer_steps(rec: dict, store=None) -> bool | None | str:
    """Entries on the nearest stored strike, within half the usual spacing of the ladder, where a nearer strike may be missing all the same: the strikes
    beside it are stored closer together ($1 strikes inside $5 wings), or the provider's list names one. Near the price of SPY, QQQ and IWM, in the
    expirations of the coming week, the exchange's own step holds (`_nearer_listed`). Undecided without a store, unless each strike is within a
    quarter of a dollar of what its rule names."""
    from strata.data.providers.sources import STRIKE_STEP
    from strata.engine.selection import NEAR_PCT, SHORT_DAYS
    of, (by_label, flat), sym = _opened(rec), _leg_rules(rec), str(rec.get("symbol"))
    found, named, unsure = [], [], False
    for t in of:
        rules, spot, day = by_label.get(t.get("strategy")) or flat, t.get("entry_spot"), str(t.get("entry_date"))[:10]
        for l in _options(t) if isinstance(spot, (int, float)) else ():
            right, exp, k = str(l.get("right"))[:1], str(l.get("expiration"))[:10], float(l["strike"])
            tg = _hole_target(rules.get(str(l.get("id"))) or {}, float(spot), right)
            soon = sym in STRIKE_STEP and (date.fromisoformat(exp) - date.fromisoformat(day)).days <= SHORT_DAYS
            if tg is None or abs(k - tg[0]) <= 0.25 + 1e-9 or (soon and abs(tg[0] - spot) <= spot * NEAR_PCT / 100):
                continue
            now, unsure = _shown(store, sym, day, exp, right, float(spot)) if store is not None else None, unsure or store is None
            if now is None or abs(k - tg[0]) > now.usual / 2 + 1e-9 or (missing := now.nearer(tg[0])) is None:
                continue
            found.append(t)
            named.append(f"{day} at {str(t.get('entry_time'))[11:16]}, leg {l.get('id')}: {tg[1]}, traded {k:g}, and {missing:g} may be listed")
    if not found:
        return None if unsure else False
    who, more = _who(list({id(t): t for t in found}), of), f"; and {len(named) - 3:,} more" if len(named) > 3 else ""
    return (f"{who} on a strike although a nearer one may be missing from the stored prices ({'; '.join(named[:3])}{more}). Such an entry is now left out, so its trades and "
            "every figure can change.")


def _more_than_it_is_worth(rec: dict) -> bool | str:
    """Trades closed at prices that add up to more than their position can ever be worth, counted as gains in full."""
    from strata.plan import insight as I
    of = [(t, b) for t in _trades(rec) if (b := I.beyond_max_gain(t)) and b["counted"]]
    if not of:
        return False
    return (f"{_who([t for t, _b in of], _trades(rec))} closed at prices that add up to more than the position can ever be worth {_first([t for t, _b in of])}: each option at its own last "
            f"trade, not made at the same moment. That was counted in full, {I.money(sum(b['beyond_dollars'] for _t, b in of))} more than any order for the whole position could have had. "
            "A new run leaves it out, so its figures change by that much.")


def _fills_under_a_cent(rec: dict) -> bool | str:
    """Fills made less than a cent worse than the recorded price. The arithmetic of the plan stays; the report now says how many and what they weigh."""
    from strata.plan import backtest as B
    c = _plan(rec).get("costs")
    if _source(rec) != "options" or not isinstance(c, dict) or not (c.get("slippage_percent") or c.get("slippage_dollars")):
        return False
    of = _trades(rec)
    f = B.thin_fills(SimpleNamespace(slippage_percent=c.get("slippage_percent"), slippage_dollars=c.get("slippage_dollars")), of)
    said = B.thin_words({**f, "net_pnl": sum(float(t.get("pnl") or 0) for t in of)}, c)
    return f"{said} No figure changes; a new run says it on its page." if said else False


@dataclass(frozen=True)
class Fix:
    key: str                      # the audit finding it corrects
    fixed_in: str                 # the ENGINE_VERSION that carries it
    kinds: tuple                  # "study" / "backtest" / "future"
    test: Callable[..., bool | None | str]  # (rec) or, with uses_store, (rec, store); a str is said as it is (it names what it found)
    sentence: str
    uses_store: bool = False      # the test reads the market store (listed strikes, stored bars); without one it is undecided
    changes: str = "figures"      # "figures": a trade or a result can change; "report": only what the record says of them;
    #                               "recheck": it was withheld, and running it again may confirm it


FIXES: tuple[Fix, ...] = (
    # 7.1.0 (V12): what a backtest records and how it executes
    Fix("v12-exit-kinds", "7.1.0", ("backtest",), _no_exit_kinds,
        "Its trades do not record how each one was closed (on time, at an older price, at settlement), when the exit was decided, "
        "or how old each price was: engine 7.1.0 records them.", changes="report"),
    Fix("v12-end-of-data", "7.1.0", ("backtest",), _end_of_data,
        "A position left without an exit price when the stored data ends is now reported apart and is in no figure."),
    Fix("v12-atm-listed", "7.1.0", ("backtest",), _atm,
        "\"At the money\" is now counted over the listed strikes."),
    Fix("v12-part-stored", "7.1.0", ("backtest",), _no_option_data_skips,
        "A session whose option prices are stored only in part is now priced from what is stored instead of being skipped as "
        "having no option data."),
    # 7.2.0 (V13 audit)
    Fix("backtest-engine-1", "7.2.0", ("backtest",), _several_positions,
        "At one minute every position's exits now come before any position's entries; a plan with several positions could "
        "have had an entry skipped as \"a position was already open\"."),
    Fix("verification-claims-2", "7.2.0", ("backtest",), _withheld_end_of_day,
        "An end-of-day or modeled backtest is now audited against its own kind of price; before, it was always withheld, so "
        "running it again can confirm it.", changes="recheck"),
    Fix("backtest-engine-3", "7.2.0", ("backtest",), _percent_or_fixed,
        "A percent-out-of-the-money or fixed strike is now the listed strike nearest it, or no trade; before, a traded "
        "neighbouring strike could be used."),
    Fix("statistics-2", "7.2.0", ("backtest",), _dependent_trades,
        "Its trades overlap or share a session, and its chance figures (p-value, t-statistic, range of the average) treat them as "
        "independent; they are now worked out on per-session sums, which gives a wider range."),
    Fix("study-engine-1", "7.2.0", ("study",), _not_evaluable,
        "A session on which a condition could not be checked is now in neither the count nor the baseline; this result has such "
        "sessions, so its baseline and comparison can differ."),
    Fix("statistics-3", "7.2.0", ("study",), _spans_sessions,
        "Its outcome spans several sessions, so neighbouring sessions share part of it; its range now comes from whole calendar "
        "blocks taken as independent draws (or is not given) and it gets no z-test (the stored range is too narrow)."),
    Fix("statistics-4", "7.2.0", ("study",), _small_counts,
        "Its counts are small, and a small expected count now gets the exact test instead of the normal approximation."),
    # 7.2.0, how a study reads a day (fixes of V13_AUDIT.md section 2.15; entries added in V14)
    Fix("study-engine-2", "7.2.0", ("study", "backtest"), _odd_volume,
        "A daily volume that cannot be right (under a twentieth of the days around it) now has no value; before, it was used.", uses_store=True),
    Fix("study-engine-4", "7.2.0", ("study", "backtest"), lambda rec: None if any(
        x.get("type") == "calendar" and x.get("field") in ("trading_day_of_month", "trading_days_left_in_month") for x in _nodes(rec)) else False,
        "A session's place in its month (its first or last trading day) is now counted on the exchange calendar; before, it was counted on "
        "the stored days, so the latest stored day of an unfinished month counted as its last."),
    Fix("study-engine-5", "7.2.0", ("study", "backtest"), _said_in_gmt,
        "A time said in GMT is now read as GMT all year; before, it was read as London's clock, which is an hour ahead of it in summer."),
    Fix("study-engine-6", "7.2.0", ("study", "backtest"), _bar_volumes,
        "On a session whose one-minute volumes add up to more than one and a half times the day's volume, the volume-weighted price and the "
        "volume between two times now have no value; before, they were used.", uses_store=True),
    # after 7.2.0 (V13 second wave): applied only once ENGINE_VERSION is moved past 7.2.0
    Fix("recompute-backtests-1", "7.2.1", ("backtest",), _settled,
        "A position settled at expiration is now settled against the official close in cents (before, a rounded stored close "
        "moved the result by fractions of a cent per settled trade)."),
    Fix("recompute-backtests-2", "7.2.1", ("backtest",), lambda rec: None if _trades(rec) else False,
        "The age of a recorded price is now measured from the start of its bar, which can change which prices count as recent."),
    Fix("data-time-2", "7.2.1", ("study", "backtest"), _vix,
        "A VIX value is no longer taken from a VIX record of any age: a session after the last stored VIX day now has no value."),
    Fix("recompute-studies-1", "7.2.1", ("study",), _minute_gaps,
        "A stretch of three or more minutes in a row without a price inside a session now counts as unknown; before, it counted as did not "
        "happen, or an earlier price was used.", uses_store=True),
    # 7.2.1, the statistics review (fixes/w3-FX-stats.md S1-S8; S2 and S5 are worked out when comparisons are read, nothing stored)
    Fix("statistics-review-S1-S3", "7.2.1", ("study",), _spans_sessions,
        "Its outcome reads several sessions (a rolling window, a calendar period's final close, a streak, or an open to a later close "
        "count now), so neighbouring sessions share it; its range now comes from blocks three times the outcome's window (or is not "
        "given) and it gets no z-test."),
    Fix("statistics-review-S4", "7.2.1", ("study",), _any_or_not,
        "A session chosen through one part of an any (or not) while another part could not be checked is now not evaluable, so its "
        "count, baseline and comparison can differ."),
    Fix("statistics-review-S8", "7.2.1", ("study",), _small_counts_10,
        "A smallest expected count under 10 now gets the exact test instead of the normal approximation."),
    # 7.2.2, the engine review of the third fix wave (fixes/w3-FX-engine.md E1, E2; E4 and E5 concern stages, dollar trailing stops
    # and rolls, which no plan has)
    Fix("engine-review-E1", "7.2.2", ("backtest",), _ladder_holes,
        "A strike that lies in a gap of the stored strikes (at the money, a percent out of the money or a fixed strike with no stored "
        "strike within half their usual spacing, or a count of strikes across a wider gap) now gives no trade; before, the nearest "
        "stored strike was taken however far away it was.", uses_store=True),
    Fix("engine-review-E2", "7.2.2", ("backtest",), lambda rec: None if rec.get("status") == "withheld" else False,
        "A waiting exit that reached the close of a leg's last session is now a settlement for the audit too; such a run was withheld "
        "although its trades were right, so running it again can confirm it.", changes="recheck"),
    Fix("users-r1-A15", "7.2.2", ("backtest",), lambda rec: None if _withheld_end_of_day(rec) else False,
        "An end-of-day or modeled backtest is no longer audited against sessions whose intraday trade record is stored only in part "
        "(it does not read those prices); such a run could be withheld for a flag its prices never need, so running it again can "
        "confirm it.", changes="recheck"),
    # 7.2.3 (fixes/w5-ENG-exits.md, users r1 A1): targets and stops on recorded prices. A2 (when a late price exit's condition was met)
    # changes no trade and has no entry: an older record simply lacks the fields
    Fix("users-r1-A1", "7.2.3", ("backtest",), _price_exit_slipped,
        "Its targets and stops were checked on prices after slippage, so they fired at other minutes than the recorded prices say; "
        "running it again gives the corrected result."),
    # 7.2.3, V13 fix 6 (fixes/w6-ENG-regress.md): a skipped entry whose contract lies beyond the stored strikes while every stored
    # contract's print was too old is counted as not stored. Decided only as "may be": the record keeps the plain reason, not the strike
    Fix("v13-fix6-not-stored-kind", "7.2.3", ("backtest",), lambda rec: None if _skips_without_recent_price(rec) else False,
        "An entry skipped because no stored contract had a recent price, while the contract asked for lies beyond the strikes stored "
        "for the session, is now counted as a strike not stored instead of as no recorded price within five minutes; no trade or "
        "figure changes, only how its skipped entries are counted.", changes="report"),
    # 7.2.3, users r1 A2 (decided by review2 LEAD item 7): a price exit with no record of when its level was reached. "May be" only:
    # whether the rule waited for a leg is not in an older record
    Fix("users-r1-A2", "7.2.3", ("backtest",), lambda rec: None if _price_exit_unrecorded(rec) else False,
        "Before engine 7.2.3 a target or stop was held while a leg had no fresh trade, and the record does not say when its level was "
        "reached.", changes="report"),
    # 7.2.4, the second adversarial review (fixes/w7-eng.md E2-1)
    Fix("review2-E2-1", "7.2.4", ("backtest",), _sized_at_stop_slipped,
        "It is sized by the loss at the stop and has slippage: its position sizes were too large (the loss at the stop left the "
        "slippage out); every dollar figure changes."),
    Fix("review2-E2-2-E2-6", "7.2.4", ("backtest",), _late_exit,
        "A target or stop of it was carried out late. Its record can name the minute another rule was reached, and can leave out a contract it "
        "waited for; both are named rightly now. No trade changes, only what is said of its late exits.", changes="report"),
    Fix("review2-E2-4", "7.2.4", ("backtest",), _never_carried_out,
        "A target or stop that was reached at the last known prices but never carried out, because something else closed the trade first, is now "
        "recorded and counted; this record does not say whether it had one. No trade changes.", changes="report"),
    Fix("review2-E2-5", "7.2.4", ("backtest",), lambda rec: rec.get("status") == "withheld"
        and "recorded as settlement, but the stored bars make it on_time" in _failures(rec),
        "It was withheld because the check said an exit was on time where the calculation said it was settled at expiration. One rule decides "
        "that for both now, so running it again can confirm it.", changes="recheck"),
    Fix("review2-E2-3", "7.2.4", ("backtest",), lambda rec: rec.get("status") == "withheld" and _shares(rec) and "was already met at" in _failures(rec),
        "It was withheld because the check of a late target or stop left the position's shares out. They are counted now, so running it again "
        "can confirm it.", changes="recheck"),
    # 7.3.0 (V14)
    Fix("review2-E2-7", "7.3.0", ("study",), _block_range,
        "Its 95% range is 3 to 6% too narrow: an outcome that spans several sessions is shared by the weeks next to each other, and that part was "
        "left out. Its counts and averages do not change."),
    # 7.3.0 (V14, tests/test_v14_futures.py): futures studies, backtests and their intervals; a futures record is tested against these and the 7.2.1 ones below, no others
    Fix("v14-futures-refused", "7.3.0", ("future",), _futures_refused,
        "Strata now refuses a plan that cannot happen as written before it runs, and this one may be such a plan.", uses_store=True),
    Fix("v14-futures-after-flat", "7.3.0", ("future",), _futures_after_flat,
        "Some of its trades were entered at or after its own flat time and could run to 17:00 New York time; such entries are left out now, so its trades and figures differ."),
    Fix("v14-futures-finer-holes", "7.3.0", ("future",), lambda rec: None if (rec.get("ambiguous") or {}).get("resolved_with_finer_bars") else False,
        "Finer bars now settle which of two levels came first only when none of them is missing up to that moment and together they show the bar's own high and low; before, a hole in "
        "them, or a file of other prices, could name the wrong one or a price that was never there, so a trade can have ended the other way or for another amount."),
    Fix("v14-futures-joined-finer", "7.3.0", ("future",),
        lambda rec: None if (rec.get("series") or {}).get("kind") == "built_continuous" and (rec.get("ambiguous") or {}).get("bars") else False,
        "Bars of a series joined from contracts that reached both levels are now settled with the finer bars stored for each contract; before, they were left undecided."),
    Fix("v14-futures-late-signal", "7.3.0", ("future",), _futures_signal,
        "A signal is now filled only when the next bar begins within five minutes of it; before, a gap in the stored bars could put the fill hours later at another price."),
    Fix("v14-futures-off-clock", "7.3.0", ("future",), _futures_off_clock,
        "Where no bar began at the time asked (hourly bars from 09:30, 10:30 …, or an hour whose own smaller bars begin later), an entry was made up to a bar late, and a window from or "
        "to a time inside a bar, or without its first or last bar, was measured shorter than asked. Such a time is refused now, or its day is left out by name.", uses_store=True),
    Fix("v14-futures-level-break", "7.3.0", ("future",), _futures_undecided_break,
        "A bar that broke a level and also reached what decides the break is now ordered with the finer bars stored for it; before, it was left undecided, so the shares that "
        "reversed and continued can differ."),
    Fix("v14-futures-late-watch", "7.3.0", ("future",), _futures_late_watch,
        "The watch began later than its range had ended, and a level the price had already passed by then was counted as broken there. Such a day is no break now, nor a chance of "
        "one: how often the level was broken, and how often it then went on, can change."),
    Fix("v14-futures-cut-paths", "7.3.0", ("future",), _futures_cut_paths,
        "A path on a trade date whose bars end before the path does is now left out by name; before, only those of the last date were, so its shares and averages can differ."),
    Fix("v14-futures-cut-undecided", "7.3.0", ("future",), _futures_cut_undecided,
        "An entry that had reached neither level when its trade date's bars ended early is now left out by name; before, it was counted as neither. The share that reached the "
        "target first is of the decided entries only and stays the same."),
    Fix("v14-futures-interval", "7.3.0", ("future",), lambda rec: _futures_range(rec) and not _futures_few_trades(rec),
        "Its likely range came from a rule that was too narrow, the more so the fewer the trade dates, and for a share near 0 or 100%; it is wider now, and is not given under 15 "
        "trade dates. No other figure changes by that."),
    Fix("v14-futures-change-by-size", "7.3.0", ("future",), _futures_change_by_size,
        "Its history joins contract months without saying when one follows the other. An ordinary weekend could be taken for that change, one in days without bars was not noticed, "
        "and the table of changes of a second file replaced that of the first. The change was then paid as a night's profit or loss. Now nothing is held over a night on which it "
        "cannot be told from another gap, so its trades and figures can differ.", uses_store=True),
    Fix("v14-futures-few-trades", "7.3.0", ("future",), _futures_few_trades,
        "Its trades came on fewer than ten trading days, and a likely range from so few was far too narrow; it is no longer given. No other figure changes by that.", changes="report"),
    # 7.2.1, the futures engine's review (fixes/w3-FX-futures.md)
    Fix("futures-F1", "7.2.1", ("future",), _futures_loss_limit_overnight,
        "Its daily loss limit now counts a trade carried overnight against the trade date it is in, so trades and figures can differ."),
    Fix("futures-F2-F3", "7.2.1", ("future",), _futures_race,
        "A level break whose break bar cannot say which level came first is now undecided (with a range), and a driftless baseline "
        "is given only when nearly every path reached a level; its headline counts the decided entries."),
    Fix("futures-F4-F12", "7.2.1", ("future",), lambda rec: None,
        "Trades and paths cut by the end of the stored bars, the favourable excursion after a stop, sessions grouped by the exchange's "
        "clock, risk per contract (slippage counted once) and short-history notes were corrected."),
    # 7.3.0, options backtests (V14, tests/test_v14_options.py)
    Fix("options-A1", "7.3.0", ("backtest",), _asked_later,
        "An entry is now offered only the options that had been asked for by its own minute, never one that was downloaded for a later moment of the "
        "same day; its trades and every figure can change.", uses_store=True),
    Fix("options-A1-not-dated", "7.3.0", ("backtest",), _not_dated,
        "An entry on an option outside what is usually downloaded for a session, of which the store does not say when it was asked for, is now "
        "counted and said; no figure changes.", uses_store=True, changes="report"),
    Fix("options-A2-A5", "7.3.0", ("backtest",), lambda rec: None if _strike_types(rec) & {"delta", "premium"} and _opened(rec) else False,
        "A leg set by its delta or its price took the nearest strike that had a recent price, also when a nearer one had not traded for five minutes "
        "or was not stored. Such an entry is now skipped: its trades and every figure can change."),
    Fix("options-A3", "7.3.0", ("backtest",), _no_such_entry,
        "An entry at prices no order could have had, or sized from almost nothing at risk, is now skipped; its trades and every figure can change."),
    Fix("options-A4", "7.3.0", ("backtest",), _nearer_listed,
        "Near the price of SPY, QQQ and IWM every whole dollar now counts as listed in the expirations of the coming week. Beside half dollar strikes "
        "one is taken only where the stored strikes show that it is the nearest, so an entry can be taken or skipped that was not before.", uses_store=True),
    Fix("options-A6", "7.3.0", ("backtest",), _absent_or_not_stored,
        "A strike or an expiration that the store does not hold is now counted as not stored, however the plan asks for it. No figure changes.", changes="report"),
    Fix("options-A7", "7.3.0", ("backtest",), _open_unsaid,
        "A position that was opened and has no exit price is now said in the headline. No figure changes.", changes="report"),
    Fix("options-A8", "7.3.0", ("backtest",), _sold_after_the_first_end,
        "It was withheld because the later option of a position was sold after the day its earlier one ended, which the check did not allow. That is right "
        "when the later option did not trade that day, so running it again can confirm it.", changes="recheck"),
    Fix("options-A11", "7.3.0", ("backtest",), _dividends_unsaid,
        "It held shares overnight, and the store does not hold the dividends of those days. It does not say that a dividend may be missing from its "
        "profit; a result made now does. No figure changes.", uses_store=True, changes="report"),
    # 7.3.0, the second review of V14 (tests/test_v14_round2_affected.py)
    Fix("options-last-modeled-strike", "7.3.0", ("backtest",), _last_modeled_strike,
        "On modeled prices the last strike they were made for was taken for one further out; such an entry is now skipped."),
    Fix("options-last-quoted-strike", "7.3.0", ("backtest",), _last_quoted_strike,
        "On end-of-day quotes the last strike quoted, or the neighbour of one nobody bid for, was taken for the strike the plan asks for. Such an entry is now skipped, so its "
        "trades and every figure can change."),
    Fix("options-modeled-split", "7.3.0", ("backtest",), _spot_of_other_shares,
        "Modeled prices around a split now use the share's price in the shares of each day.", uses_store=True),
    Fix("options-silent-minute", "7.3.0", ("backtest",), _exit_in_a_silent_minute,
        "A target, a stop or a waiting exit is now carried out also in a minute in which the share itself did not trade, and a move of the share that meets its level exactly counts "
        "as met; so a trade can close at another minute.", uses_store=True),
    Fix("options-budget-exact", "7.3.0", ("backtest",), _one_unit_short,
        "A budget that pays for a whole number of units exactly now buys them all; before, it bought one less."),
    Fix("options-ends-inside", "7.3.0", ("backtest",), _ends_inside,
        "An entry near the end of the stored option prices is now a trade when its option ends inside them; before, it was left out."),
    Fix("options-even-trades", "7.3.0", ("backtest",), _even_trades,
        "A trade that comes out exactly even is neither a winner nor a loser."),
    # 7.3.0, the third review of V14 (tests/test_v14_round3_numbers.py)
    Fix("options-held-to-worth", "7.3.0", ("backtest",), _beyond_its_worth,
        "An open position is now held between the least and the most its options can be worth together, so worst and best while open and the account's largest fall can change."),
    Fix("options-shares-at-settlement", "7.3.0", ("backtest",), _shares_beside_a_settlement,
        "Shares held with options that are settled at a close now end at that official close too, not at the last minute's price; what such a trade made, or its worst and best while "
        "open, can change by the cents between the two.", uses_store=True),
    Fix("options-shares-end-with-options", "7.3.0", ("backtest",), _ended_with_its_options,
        "A position whose options are settled at a close ends with them, and is called held to expiration. No figure changes.", uses_store=True, changes="report"),
    Fix("options-half-day-close", "7.3.0", ("backtest",), _in_the_closing_minute,
        "It was withheld because the check held the last minute of a day that closes at 13:00 for a time that does not exist. It is that day's close, as 16:00 is of the others, so "
        "running it again can confirm it.", changes="recheck"),
    Fix("options-crossed-quote", "7.3.0", ("backtest",), _crossed_quote,
        "It was withheld because the strike nearest the price or delta asked for was passed over. Where that strike's bid stood above its ask, which is no price, such an entry is now skipped, "
        "and a new run can be confirmed.", changes="recheck"),
    Fix("options-prices-never-adjusted", "7.3.0", ("backtest",), _raw_across_a_split,
        "A test is now refused where its share prices were never adjusted for a split inside its period; to its conditions that day looked like a large fall or rise.", uses_store=True),
    Fix("study-prices-never-adjusted", "7.3.0", ("study",), _study_across_a_raw_split,
        "A question that looks from one day to another is now refused where its share prices were never adjusted for a split in between; that day looked like a large fall or rise.", uses_store=True),
    # 7.3.0, the fifth review of V14 (tests/test_v14_groups.py)
    Fix("study-groups-on-other-days", "7.3.0", ("study",), _groups_on_other_days,
        "One of its groups could not be judged on every day another one counts, and its headline gives the difference between them all the same. They are set against each other on "
        "the days both could be judged on now. Each group's own figure stays.", changes="report"),
    Fix("study-groups-in-common", "7.3.0", ("study",), _groups_with_days_in_common,
        "Its two groups have days in common, and how often chance would part them that far was worked out as if they had none. The figures themselves stay.", changes="report"),
    Fix("options-dollars-before-a-split", "7.3.0", ("backtest",), _dollars_before_a_split,
        "A dollar amount in an entry condition is now meant in the shares of the day it is looked at; before a split it was read in today's, so other days were entered.", uses_store=True),
    # 7.4.0 (V15): stored answers replayed against the raw prices (tests/test_v15_ladder.py, tests/test_v15_fills.py)
    Fix("strike-gap-that-was-none", "7.4.0", ("backtest",), _gap_that_was_none,
        "An entry left out because a nearer strike might be missing from the stored prices is now taken where the provider's own list of contracts shows that none is. Its trades and "
        "every figure can change.", uses_store=True),
    Fix("strike-beside-finer-steps", "7.4.0", ("backtest",), _beside_finer_steps,
        "An entry is now left out where the strikes stored beside its own are closer together than the rest, so that a nearer one may be missing.", uses_store=True),
    Fix("gain-past-the-most", "7.4.0", ("backtest",), _more_than_it_is_worth, "A gain past the most a position can be worth is no longer counted."),
    Fix("fills-under-a-cent", "7.4.0", ("backtest",), _fills_under_a_cent, "How many fills had a slippage of less than a cent is now said.", changes="report"),
)


def _applies(fix: Fix, engine: str | None, now: str) -> bool:
    return _v(fix.fixed_in) <= _v(now) and (engine is None or _v(engine) < _v(fix.fixed_in))


def _made_by(engine: str, now: str) -> str:
    return f"It was calculated by engine {engine}; the current engine is {now}."


def corrections(rec: dict, store=None) -> list[tuple[str, str]]:
    """(level, sentence) of what changed since the engine that calculated `rec`: its version first ("older"), then every correction
    that touches it; empty when it is the current engine. `store` (the market store) lets the entries that read stored strikes or
    bars decide; without it they say "may be affected"."""
    engine, now = rec.get("engine_version") or None, current()
    if engine is not None and _v(engine) >= _v(now):
        return []
    out = [("older", NOT_RECORDED if engine is None else _made_by(engine, now))]
    kind = "study" if rec.get("kind") in ("study", "futures_study") else "backtest"
    if rec.get("asset_class") == "future":
        kind = "future"  # the futures engine is new in V13: only its own corrections apply to it, none of the option and study ones
    withheld = rec.get("status") == "withheld"
    for fix in FIXES:
        if kind not in fix.kinds or not _applies(fix, engine, now) or withheld and fix.changes == "report":  # it shows no figure that could stand
            continue
        try:
            got = fix.test(rec, store) if fix.uses_store else fix.test(rec)
        except Exception:  # noqa: BLE001  (a record this test cannot read: undecided)
            got = None
        if got is False:
            continue
        sentence = got if isinstance(got, str) else fix.sentence if got is True else "May be affected: " + fix.sentence[0].lower() + fix.sentence[1:]
        out.append((LEVEL_OF[fix.changes], sentence))
    if withheld and strongest([level for level, _ in out]) == "older" and "coverage" not in _failed(rec):  # prices that were never downloaded are missing in a new run too
        out.append(("recheck", CHECK_CORRECTED))
    return out


CHECK_CORRECTED = "It was withheld. The calculation and its check have both been corrected in places since, so a new run may confirm it."


def engine_reasons(rec: dict, store=None) -> list[str]:
    """The sentences of `corrections`."""
    return [sentence for _, sentence in corrections(rec, store)]


# ----------------------------------------------------------------------------- data stored since
def span(rec: dict) -> dict | None:
    """{"last": the last session the result covers, "open": the plan's period has no end, "end": the end it asks for, which may not
    have come when it was calculated, "first": the first session it covers, "start": the start its plan asks for, which may lie before
    what was stored} or None when it cannot be read; of the periods that reach furthest, when it has several."""
    held = _periods(rec)
    if not held:
        return None
    late, early = max(held, key=lambda x: (x[1], x[2] is None, x[2] or "")), min(held, key=lambda x: (x[0], x[3] is not None, x[3] or ""))
    return {"last": late[1], "open": late[2] is None, "end": late[2], "first": early[0], "start": early[3]}


_sessions_lock = threading.Lock()
_sessions: dict = {}  # (store root, symbol, which) -> (time read, [iso dates])
SESSIONS_KEPT_SECONDS = 30.0


def _stored_sessions(store, symbol: str, which: str) -> list[str]:
    key = (str(getattr(store, "root", "")), symbol, which)
    with _sessions_lock:
        hit = _sessions.get(key)
        if hit is not None and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
            return hit[1]
    days: list[str] = []
    try:
        if which == "options":
            days = sorted({d.isoformat() for d in store.option_days(symbol, obs="trade")})
        elif which == "eod_options":  # the end-of-day option quotes a backtest on them reads (the one dataset backtest.option_sessions names)
            from strata.plan.backtest import option_sessions
            days = sorted({d.isoformat() if isinstance(d, date) else str(d)[:10] for d in option_sessions(store, symbol, "end_of_day")[1]})
            if not days:
                return []  # no end-of-day quotes stored now: nothing is known of data added since, never another source's sessions
        elif which == "minutes":
            years = {str(x[2])[:4] for x in _stored_state(store, symbol) if x[1] == "1m" and re.fullmatch(r"\d{4}\.parquet", str(x[2]))}
            return sorted(d for y in years for d in (_day_marks(store, {"what": "minutes", "symbol": symbol}, int(y)) or ({}, ""))[0])
        if not days:
            df = store.read_daily(symbol)
            days = [d.isoformat() if isinstance(d, date) else str(d)[:10] for d in df.filter(df["close"].is_not_null())["date"].to_list()]  # as a study takes them
    except Exception:  # noqa: BLE001  (a symbol no longer stored: nothing can be said about data added since)
        days = []
    with _sessions_lock:
        _sessions[key] = (time.monotonic(), days)
    return days


def _source(rec: dict) -> str:
    """Which stored sessions a record's period was cut to (review2 R2-4): a backtest's own price source (`prices.used`: the recorded
    intraday option trades, the end-of-day option quotes, or, for prices modeled from the underlying, its one-minute bars, or its daily
    ones when everything happens at the close), a study's daily bars. Before, every backtest was measured against the intraday trades, so
    an end-of-day backtest tested to the last stored end-of-day quote was told hundreds of sessions had been stored after it."""
    if rec.get("source"):
        return str(rec["source"])  # worked out already (facts_of)
    if rec.get("kind") != "backtest":
        return "daily"
    used = (rec.get("prices") or {}).get("used") if isinstance(rec.get("prices"), dict) else None
    mode = str(used or _plan(rec).get("prices"))
    return ("daily" if _all_at_close(_plan(rec)) else "minutes") if mode == "modeled" else "eod_options" if mode == "end_of_day" else "options"


def _all_at_close(plan: dict) -> bool:
    from strata.plan import prices as P
    from strata.plan import schema as S
    try:
        return P.all_at_close(S.Backtest.model_validate(plan))
    except ValueError:  # a stored plan this version does not read
        return False


# ----------------------------------------------------------------------------- the stored data inside a result's period
# A new record keeps `period_data` (V14): a mark of every month of the stored data its calculation could read, over the sessions it
# covers together with those its conditions look back to and its outcomes look ahead to. Read again, the same marks are worked out from the
# store as it is now: a price corrected or filled inside the period changes the mark of its month, a session added after it changes none.
# {"from", "to": the first and last session marked, "ahead": sessions after `to` it needs that were not stored yet (its outcomes look
#  ahead to them, or its open positions were waiting for them), "behind": sessions before `from` it looks back to that were not stored,
#  "parts": [{"what", "symbol", "dataset" (option and futures data), "from" and "to" (a contract of a joined series: the trade dates read
#  from it), "marks": {year: twelve six-character marks, "000000" without data}}]}
# The part of the recorded option trades also has "entry" and "contracts", see `_contract_marks`.
# A record without it (stored before) is judged only by what the store's own history of its files can decide: option prices by session,
# and one-minute prices by whole years. Of its daily prices nothing can be decided, unless nothing at all was stored since: then it is
# said that this cannot be told (`_untold`), and its `stale` carries "untold".
NO_DATA = "000000"
READS_MINUTES = {"open", "high", "low", "highest", "lowest", "touches", "time_of", "first_time", "before", "race", "path", "vwap", "volume_between"}
PERIOD_SESSIONS = {"week": 5, "month": 23, "quarter": 66, "year": 253}  # the most sessions a calendar period has
MARKED = {"daily": "daily prices", "daily volume": "daily volumes", "minutes": "one-minute prices", "minute volume": "one-minute volumes",
          "options": "option prices", "futures": "bars"}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _reach(x: Any) -> tuple[int, int]:
    """(sessions before, sessions after) the one looked at that a part of a plan reads; a streak is taken to look back 60 sessions."""
    if not isinstance(x, (dict, list)):
        return 0, 0
    got = [_reach(v) for v in (x.values() if isinstance(x, dict) else x)]
    back, ahead = max((b for b, _ in got), default=0), max((a for _, a in got), default=0)
    if isinstance(x, dict):
        kind, day = x.get("type"), x.get("ending_day", x.get("day"))
        day = day if isinstance(day, int) else 0
        if kind == "period_close":
            n, k = PERIOD_SESSIONS.get(str(x.get("unit")), 253), int(x.get("offset", -1))
            back, ahead = max(back, -k * n), max(ahead, (k + 1) * n)
        back, ahead = back - day + (int(x.get("sessions") or 1) - 1 if kind == "rolling" else 60 if kind == "streak" else 0), ahead + day
    return max(0, back), max(0, ahead)


def _reads_minutes(rec: dict) -> bool:
    def at_close(at) -> bool:
        return at == "close" or (isinstance(at, dict) and at.get("anchor") == "close" and not at.get("minutes"))
    return rec.get("kind") == "backtest" or any(x.get("type") in READS_MINUTES or (x.get("type") == "price" and not at_close(x.get("at"))) for x in _nodes(rec))


def _option_dataset(rec: dict, store):
    """The dataset of option prices a backtest reads (backtest.option_sessions says which); None when it prices from the underlying."""
    used = (rec.get("prices") or {}).get("used") if isinstance(rec.get("prices"), dict) else None
    if rec.get("kind") != "backtest" or used not in ("intraday", "end_of_day"):
        return None
    from strata.plan.backtest import option_sessions
    return _once(("option dataset", str(store.root), rec["symbol"], used), _stored_state(store, str(rec["symbol"])),
                 lambda: option_sessions(store, str(rec["symbol"]), used)[0])


@functools.lru_cache(maxsize=32)
def _manifest_files(path: str) -> dict[str, str]:
    """{file: the start of its hash} of one manifest of the store; a manifest is never written over."""
    files = json.loads(Path(path).read_text()).get("files") or {}
    return {rel: str(v.get("sha256"))[:16] for rel, v in files.items() if rel.startswith("data/")}


def _manifest_now(store, key) -> str | None:
    base = store.dataset_dir(key)
    try:
        return str(base / "manifests" / (base / "HEAD").read_text().strip())
    except OSError:
        return None


def _row_marks(days, table) -> dict[str, str]:
    """{day: a mark of its rows, the prices as the calculations round them}; `days` in order, `table` with a row for each of them."""
    import numpy as np
    d, x = np.asarray(days), np.round(np.asarray(table, dtype=np.float64), 4) + 0.0  # + 0.0: no negative zero
    if not len(d):
        return {}
    cut = [0, *(np.flatnonzero(d[1:] != d[:-1]) + 1).tolist(), len(d)]
    return {str(d[i])[:10]: hashlib.sha256(np.ascontiguousarray(x[i:j]).tobytes()).hexdigest()[:16] for i, j in zip(cut, cut[1:])}


def _months_of(days: dict[str, str]) -> str:
    """The twelve marks of one year, from the marks of its days."""
    months: dict[str, list[str]] = {}
    for d in sorted(days):
        months.setdefault(d[5:7], []).append(d + days[d])
    return "".join(hashlib.sha256("".join(months[m]).encode()).hexdigest()[:6] if m in months else NO_DATA for m in (f"{k:02d}" for k in range(1, 13)))


def _by_year(days: dict[str, str]) -> dict[str, tuple[dict[str, str], str]]:
    """{year: ({day: mark}, the marks of the year's months)}."""
    out: dict[str, dict[str, str]] = {}
    for d, m in days.items():
        out.setdefault(d[:4], {})[d] = m
    return {y: (held, _months_of(held)) for y, held in out.items()}


def _day_marks(store, part: dict, year: int, manifest: str | None = None) -> tuple[dict[str, str], str] | None:
    """({day: a mark of what is stored for it}, the marks of the year's months) of one part of the data, worked out once for each version
    of its files; None for a year without any."""
    what, symbol, root = part["what"], part["symbol"], str(store.root)
    if what in ("daily", "daily volume"):
        def daily():
            held = _daily_rows(store, symbol)
            return _by_year(_row_marks(held[0], held[1][:, :4] if what == "daily" else held[1][:, 4:])) if held else {}
        return _once(("marks", what, root, symbol), _bar_files(store, symbol, "1d", "daily.parquet"), daily).get(str(year))
    if what in ("minutes", "minute volume"):
        files = _bar_files(store, symbol, "1m", f"{year}.parquet")

        def minutes():
            import numpy as np
            import polars as pl
            df = store.read_minutes(symbol, date(year, 1, 1), date(year, 12, 31)).sort("ts")
            cols = [df[c].cast(pl.Float64).fill_null(float("nan")).to_numpy() for c in (("open", "high", "low", "close") if what == "minutes" else ("volume",))]
            return _by_year(_row_marks(df["ts"].dt.convert_time_zone("America/New_York").dt.date().to_numpy(), np.column_stack([df["ts"].dt.epoch("s").to_numpy(), *cols])))
        return _once(("marks", what, root, symbol, year), files, minutes).get(str(year)) if files else None
    from strata.data.store import DatasetKey
    key = DatasetKey.parse(part["dataset"])
    if what == "options":  # one file a session: its hash stands in the manifest
        def options(path: str) -> dict:
            return _by_year({rel[-18:-8]: sha for rel, sha in _manifest_files(path).items() if manifest is None or rel[-18:-14] == str(year)})
        now = manifest or _manifest_now(store, key)
        if now is None:
            return None
        return (options(now) if manifest else _once(("marks", what, root, key.id), now, lambda: options(now))).get(str(year))

    def futures():
        import numpy as np
        import polars as pl
        from strata.futures.sessions import trade_date_expr
        files = sorted(x for x in (store.dataset_dir(key) / "data").glob("*.parquet") if x.stem.isdigit())
        df = pl.concat([pl.read_parquet(x) for x in files], how="diagonal").sort("ts")
        cols = [df[c].cast(pl.Float64).fill_null(float("nan")).to_numpy() for c in ("open", "high", "low", "close", "volume")]
        return _by_year(_row_marks(df.select(trade_date_expr("ts"))["ts"].to_numpy(), np.column_stack([df["ts"].dt.epoch("s").to_numpy(), *cols])))
    return _once(("marks", what, root, key.id), store.head(key).get("version"), futures).get(str(year))


def _entry_moments(plan: dict) -> dict:
    """When a backtest's entries can be made, in the plan's own words: {"at": its times} or {"from", "to"} of a trigger."""
    from strata.plan import schema as S
    entry = S.Entry.model_validate(plan["entry"])
    said = lambda at: at.model_dump(exclude_none=True, exclude_defaults=True)  # noqa: E731
    return {"at": [said(x) for x in entry.at]} if entry.trigger is None else {"from": said(entry.trigger.from_), "to": said(entry.trigger.to)}


def _mixed(x):
    """Every number of an array turned into another one, so that the sum of a set of them tells it from any other set. Written out here
    (splitmix64) because the marks are kept for years, and what a library calls a hash changes with its versions."""
    import numpy as np
    for shift, by in ((30, 0xBF58476D1CE4E5B9), (27, 0x94D049BB133111EB)):
        x = (x ^ (x >> np.uint64(shift))) * np.uint64(by)
    return x ^ (x >> np.uint64(31))


def _asked_for(store, key) -> list[tuple[str, int, int, int]]:
    """The list of contracts of a dataset of option trades, a row for each session and moment at which contracts were first asked for
    (the store's `asked_ts`; 0: by the open, or not recorded): (session, moment, a number for which contracts, a number for that and
    for when each was fetched). Which strikes the provider's list had beside a contract on that session is part of which contract it is, where a
    list was kept: the engine takes or refuses a strike by it, and it can become known without any price being stored (V15). Worked out once for each
    version of the list."""
    def work() -> list[tuple[str, int, int, int]]:
        import numpy as np
        import polars as pl

        from strata.core import ladder as LD
        ix = store.option_bar_index(key.symbol, dataset=key)
        if ix.is_empty():
            return []
        whole = lambda name, x: (x.fill_null(0) if name in ix.columns else pl.lit(0)).cast(pl.Int64)  # noqa: E731  (a list written before the column existed)
        x = ix.select(pl.col("date").cast(pl.Date).alias("day"), whole("asked_ts", pl.col("asked_ts")).alias("asked"),
                      whole("fetched_at", pl.col("fetched_at").dt.epoch("us")).alias("fetched"),
                      (pl.col("expiration").cast(pl.Int32).cast(pl.Int64) * 2**34 + (pl.col("strike") * 1000).round().cast(pl.Int64) * 2
                       + (pl.col("right") == "C").cast(pl.Int64)).alias("contract"), pl.lit(0).alias("beside"))
        listed = store.read_listed(key)
        if not listed.is_empty() and {"occ", "fetched_at"} <= set(ix.columns):
            mills = lambda c: (pl.col(c).fill_null(0) * 1000).round().cast(pl.Int64)  # noqa: E731
            x = x.with_columns(LD.list_says(ix.with_row_index("_i"), listed).sort("_i").select((mills("_below") * 2**31 + mills("_above")).alias("beside")).to_series())
        x = x.sort("day", "asked")
        d, a = x["day"].cast(pl.Int32).to_numpy(), x["asked"].to_numpy()
        beside = x["beside"].to_numpy().astype(np.uint64)
        which = _mixed(x["contract"].to_numpy().astype(np.uint64) ^ np.where(beside > 0, _mixed(beside), np.uint64(0)))
        fetched = _mixed(which ^ _mixed(x["fetched"].to_numpy().astype(np.uint64)))
        first = np.flatnonzero(np.r_[True, (d[1:] != d[:-1]) | (a[1:] != a[:-1])])
        return list(zip(map(str, x["day"].gather(first).to_list()), a[first].tolist(), np.add.reduceat(which, first).tolist(), np.add.reduceat(fetched, first).tolist()))
    now = _manifest_now(store, key)
    return _once(("asked for", str(store.root), key.id), now, work) if now else []


def _contract_marks(store, part: dict, first: str, last: str) -> dict[str, dict[str, str]]:
    """Marks by year and month, as in "marks", of the list of contracts beside the option prices. An entry is offered the contracts that had
    been asked for by its own minute: "offered" says which ones each entry is, "fetched" when those were downloaded, and "later" is all of
    it for the contracts asked for after the last entry of their day, which no entry of this result is offered."""
    from datetime import datetime
    from strata.data.store import DatasetKey
    from strata.plan import schema as S
    from strata.plan.audit import NY, _at_minute
    when, any_minute = part["entry"], "at" not in part["entry"]
    moments = [S.At.model_validate(x) for x in (when.get("at") or (when["from"], when["to"]))]
    held: dict[str, dict[str, dict]] = {}  # session -> {"offered": {from which entry on: which contracts}, "fetched", "later": {0: number}}
    for d, asked, which, fetched in _asked_for(store, DatasetKey.parse(part["dataset"])):
        if not first <= d <= last:
            continue
        if d not in held:  # a session with nothing for its entries is still one with option prices
            x, held[d] = date.fromisoformat(d), {"offered": {}, "fetched": {}, "later": {}}
            times = [int(datetime(x.year, x.month, x.day, tzinfo=NY).timestamp()) + 60 * _at_minute(m, x) for m in moments]
        late = asked > max(times)
        since = 0 if late else max(0, asked - times[0]) if any_minute else sum(t < asked for t in times)
        for kind, k, n in (("later", 0, fetched),) if late else (("offered", since, which), ("fetched", 0, fetched)):
            held[d][kind][k] = (held[d][kind].get(k, 0) + n) % 2**64
    out: dict[str, dict[str, dict[str, str]]] = {"offered": {}, "fetched": {}, "later": {}}
    for d, kinds in held.items():
        for kind, sums in kinds.items():
            if sums or kind == "offered":
                out[kind].setdefault(d[:4], {})[d] = " ".join(f"{k}:{n:x}" for k, n in sorted(sums.items()))
    return {kind: {y: _months_of(days) for y, days in years.items()} for kind, years in out.items()}


def _marks(store, part: dict, first: str, last: str, manifest: str | None = None) -> dict[str, str]:
    """{year: a mark for each month, one after the other} of one part of the stored data from `first` to `last`; of the whole file for
    a year of "minute files". `manifest`: as the store was then, for the parts its own history can tell."""
    years = range(int(first[:4]), int(last[:4]) + 1)
    if part["what"] == "minute files":
        from strata.data.store import DatasetKey
        manifest = manifest or _manifest_now(store, DatasetKey.parse(part["dataset"]))
        files = _manifest_files(manifest) if manifest else {}
        return {str(y): files[f"data/{y}.parquet"] for y in years if f"data/{y}.parquet" in files}
    out = {}
    for y in years:
        days, months = _day_marks(store, part, y, manifest) or ({}, "")
        if days and (first > min(days) or last < max(days)):
            days = {d: m for d, m in days.items() if first <= d <= last}
            months = _months_of(days)
        if days:
            out[str(y)] = months
    return out


def period_data(rec: dict, store) -> dict | None:
    """The marks of the stored data a calculation could read, for the record it is about to be stored in; None when it covers no session."""
    held = _covered(rec)
    if store is None or held is None or not rec.get("symbol"):
        return None
    (first, last), symbol, ahead, behind = held, str(rec["symbol"]), 0, 0
    volatility = store.symbol_meta(symbol).vol_index or "VIX" if rec.get("asset_class") != "future" else symbol
    for x in {symbol, volatility}:
        _stored_state(store, x, fresh=True)  # what was stored a moment ago counts: these marks are kept for good
    with _sessions_lock:
        _sessions.clear()
    if rec.get("asset_class") == "future":
        _futures_state(store, fresh=True)
        parts = _futures_parts(rec, store)
    else:
        plan, daily = _plan(rec), _daily_rows(store, symbol)
        days = daily[0] if daily else []
        back, on = _reach([v for k, v in plan.items() if k != "period"])
        exits = [str(t.get("exit_date") or t.get("exit_time") or "")[:10] for t in _trades(rec)]
        last = max([last, *exits])  # a position opened inside the period can be closed after it
        i, j = sum(1 for d in days if d < first), sum(1 for d in days if d <= last)
        first, behind = days[max(0, i - back)] if i < len(days) else first, max(0, back - i) if days else 0
        if on and j:
            last, ahead = days[min(len(days), j + on) - 1], max(0, j + on - len(days))
        waiting = [str(l["expiration"])[:10] for t in rec.get("_unresolved") or [] for l in t.get("legs") or [] if l.get("expiration")]
        if rec.get("_unresolved") and days:  # positions without an exit price: followed to the last stored session, and to their expiration later
            from strata.core import calendar as cal
            end = date.fromisoformat(max([days[-1], *waiting]))
            last, ahead = days[-1], max(1, len(cal.trading_days(date.fromisoformat(days[-1]), end)) - 1)
        names = {x.get("type") for x in _nodes(rec)}
        parts = [{"what": "daily", "symbol": symbol}]
        if names & {"volume", "vwap", "volume_between"}:
            parts.append({"what": "daily volume", "symbol": symbol})
        if _reads_minutes(rec) or not days:  # without daily bars the day's figures come from the minutes
            parts.append({"what": "minutes", "symbol": symbol})
        if names & {"vwap", "volume_between"}:
            parts.append({"what": "minute volume", "symbol": symbol})
        if "vix" in names or (rec.get("prices") or {}).get("used") == "modeled":
            parts.append({"what": "daily", "symbol": volatility})
        options = _option_dataset(rec, store)
        if options is not None:
            parts.append({"what": "options", "symbol": symbol, "dataset": options.id, **({"entry": _entry_moments(plan)} if options.obs == "trade" else {})})
    parts = [{**p, "marks": _marks(store, p, p.get("from", first), p.get("to", last)), **({"contracts": _contract_marks(store, p, first, last)} if "entry" in p else {})}
             for p in parts]
    return {"from": first, "to": last, **({"ahead": ahead} if ahead else {}), **({"behind": behind} if behind else {}), "parts": parts}


def _period_data_then(rec: dict, store) -> dict | None:
    """`period_data` of a record stored without one, for what the store's history of its files can tell of the time it was made."""
    held = _covered(rec)
    if store is None or held is None or not rec.get("symbol") or not rec.get("created") or rec.get("asset_class") == "future":
        return None
    first, last = held
    parts = []
    options = _option_dataset(rec, store)
    if options is not None:
        parts.append(({"what": "options", "symbol": str(rec["symbol"]), "dataset": options.id}, options, first, last))
    if _reads_minutes(rec):  # one file a year: only a year that lies in the period from its first session to its last
        a, b = int(first[:4]) + (first[5:] > "01-05"), int(last[:4]) - (last[5:] < "12-28")
        parts += [({"what": "minute files", "symbol": str(rec["symbol"]), "dataset": k.id}, k, str(a), str(b))
                  for k in store.datasets(str(rec["symbol"]), "underlying", res="1m") if a <= b]
    out = []
    for part, key, x, y in parts:
        then = store.manifest_at(key, str(rec["created"]))
        if then is not None:
            out.append({**part, "marks": _marks(store, part, x, y, str(then))})
    return {"from": first, "to": last, "parts": out} if out else None


def _months_words(months: list[str]) -> str:
    """"March 2024", "March and May 2024", "5 months from March 2024 to April 2025", "2019" (a whole year)."""
    def words(m: str) -> str:
        return f"{MONTHS[int(m[5:]) - 1]} {m[:4]}" if len(m) > 4 else m
    if len(months) == 1:
        return words(months[0])
    if len(months) == 2:
        same = len(months[0]) > 4 and months[0][:4] == months[1][:4]
        return f"{MONTHS[int(months[0][5:]) - 1] if same else words(months[0])} and {words(months[1])}"
    return f"{len(months)} {'months' if len(months[0]) > 4 else 'years'} from {words(months[0])} to {words(months[-1])}"


def _months_that_differ(then: dict[str, str], now: dict[str, str]) -> list[str]:
    """["2024-03", ...]: the months whose marks are not the same."""
    pairs = ((y, then.get(y, NO_DATA * 12), now.get(y, NO_DATA * 12)) for y in sorted({*then, *now}))
    return [f"{y}-{k + 1:02d}" for y, a, b in pairs for k in range(12) if a[6 * k:6 * k + 6] != b[6 * k:6 * k + 6]]


def _period_reasons(store, pd: dict, name: str) -> list[str]:
    """What of the data a result was calculated on is not what it was, a sentence for each part; worked out once for each state of the
    stored data. `name` names the marks (`facts_of`)."""
    from strata.data.store import DatasetKey

    def work() -> list[str]:
        out = []
        for part in pd.get("parts") or []:
            then = part.get("marks") or {}
            span_ = (min(then), max(then)) if part["what"] == "minute files" and then else (part.get("from", pd["from"]), part.get("to", pd["to"]))
            now = _marks(store, part, *span_)
            changed = sorted(y for y in {*then, *now} if then.get(y) != now.get(y)) if part["what"] == "minute files" else _months_that_differ(then, now)
            if part.get("contracts"):  # a session's file also holds what later questions asked for, which this result's entries are not offered
                lists = _contract_marks(store, part, *span_)
                offered, fetched, later = (_months_that_differ(part["contracts"][k], lists[k]) for k in ("offered", "fetched", "later"))
                changed = sorted({*offered, *(m for m in changed if m in fetched or m not in later)})
            if changed and part["what"] == "minute files":  # its volumes and the hours around the session are in the file too
                out.append(f"The one-minute prices of {part['symbol']} for {_months_words(changed)} were stored again after this was calculated, and may not be the same.")
            elif changed:
                bars = f"{DatasetKey.parse(part['dataset']).res[:-1]}-minute bars" if part["what"] == "finer bars" else MARKED[part["what"]]
                out.append(f"The stored {bars} of {part['symbol']} in {_months_words(changed)} are not what they were when this was calculated.")
        return out
    state = tuple(_stored_state(store, s) for s in dict.fromkeys(p["symbol"] for p in pd.get("parts") or []))
    return _once(("period", str(store.root), name), state, work)


def _waited_for(store, pd: dict, kind: str | None, earlier: bool = True, later: bool = True) -> list[str]:
    """The sessions stored since that a result needs before the first one marked (`earlier`) and after the last one (`later`)."""
    ahead, behind = int(pd.get("ahead") or 0) if later else 0, int(pd.get("behind") or 0) if earlier else 0
    held = _daily_rows(store, pd["parts"][0]["symbol"]) if ahead or behind else None
    if not held:
        return []
    found = ((min(behind, sum(1 for d in held[0] if d < pd["from"])), "it looks back to"),
             (min(ahead, sum(1 for d in held[0] if d > pd["to"])), "its open positions were waiting for" if kind == "backtest" else "its last days look ahead to"))
    return [f"{n:,} session{'s' if n != 1 else ''} that {who} {'were' if n != 1 else 'was'} stored since." for n, who in found if n]


def same_data(rec: dict, store) -> bool | None:
    """Is all the stored data a result was calculated on what it was, with nothing stored since that it was waiting for? Looked at now,
    not SESSIONS_KEPT_SECONDS ago. None when the record keeps no marks of it (one stored before V14)."""
    marks = rec.get("period_data")
    if store is None or not isinstance(marks, dict) or rec.get("data_changed_during_run"):
        return None
    for symbol in {p["symbol"] for p in marks.get("parts") or []}:
        _stored_state(store, symbol, fresh=True)
    return not (_period_reasons(store, marks, _name_of(marks)) or _waited_for(store, marks, rec.get("kind")))


def _untold(store, f: dict) -> str | None:
    """What is said of a result that did not keep which prices it was calculated on (one stored before V14), when anything of its instrument
    was stored since: a corrected price cannot be told from an added session then. None when it can be told, or nothing was stored since."""
    if store is None or not f.get("unmarked"):
        return None
    try:
        index = store.symbol_meta(f["symbol"]).vol_index or "VIX"

        def now() -> str:  # as the toolkit marks a result it stores (`Toolkit._fingerprint`)
            return hashlib.sha256("".join(f"{s}:{store.dataset_version(s)};" for s in (f["symbol"], index)).encode()).hexdigest()[:16]
        if f["unmarked"] == _once(("all", str(store.root), f["symbol"], index), (_stored_state(store, f["symbol"]), _stored_state(store, index)), now):
            return None
    except Exception:  # noqa: BLE001  (an instrument that is no longer stored: nothing can be told of its prices either)
        pass
    made = _v(f["engine"])
    return f"{'Strata 13' if made[:2] == (7, 2) else 'The version that made it'} did not keep which prices it used, so whether they were corrected since cannot be told."


def _name_of(marks: dict | None) -> str:
    return hashlib.sha256(json.dumps(marks, sort_keys=True).encode()).hexdigest()[:16] if marks else ""


# ----------------------------------------------------------------------------- futures: the series a record was calculated on
def _futures_facts(rec: dict) -> list[dict] | None:
    """What a futures record says of each series it read, its own first: the symbol and the plan's words for the series (they are part
    of its fingerprint when Strata built it from dated contracts), and its name, provider, kind and fingerprint."""
    if rec.get("asset_class") != "future" or not isinstance(rec.get("series"), dict):
        return None
    plan, own = _plan(rec), rec["series"]
    measure = plan.get("measure") if isinstance(plan.get("measure"), dict) else {}
    out = [{"symbol": plan.get("symbol") or rec.get("symbol"), "series": plan.get("series") or {}, "read": own}]
    if isinstance(own.get("other"), dict):
        other = str(measure.get("other") or "").strip()
        named = {"id": other} if "." in other or any(c.isdigit() for c in other) else {}  # as the run reads it (futures/run.py)
        out.append({"symbol": other, "series": {**named, "provider": measure.get("other_provider")}, "read": own["other"]})
    return [{"symbol": str(x["symbol"] or ""), "series": x["series"], "minutes": plan.get("bar_minutes"),
             "period": {k: v for k, v in (plan.get("period") or {}).items() if v}, **{k: x["read"].get(k) for k in ("id", "provider", "kind", "fingerprint")}} for x in out]


def _reads_finer(rec: dict) -> bool:
    """Does the plan of a futures result look into finer bars, where they are stored, for what came first inside one of its own?"""
    return isinstance(rec.get("finer"), dict) and _plan(rec).get("finer_bars") is not False


def _undecided_bars(rec: dict) -> int | None:
    """How many bars of a futures result reached two levels and nothing said which came first: finer bars, where they are stored, can. 0 when its
    plan does not look into them; None when the record does not say."""
    if not _reads_finer(rec):
        return 0
    figures = rec.get("figures") if isinstance(rec.get("figures"), dict) else {}
    if rec.get("kind") == "backtest":
        met = rec.get("ambiguous") or {}
        return (met.get("bars") or 0) - (met.get("resolved_with_finer_bars") or 0) if figures else None
    every = figures.get("all")
    return (every.get("both_in_one_bar") or 0) + (every.get("undecided_in_break_bar") or 0) if isinstance(every, dict) else None


def _days_read(rec: dict, x: dict) -> list[str]:
    """The trade dates of one dataset of a futures record's `bars_read` that its figures can rest on: beside another instrument only bars
    that both have count, so of that one's only the dates the record covers."""
    held = _covered(rec)
    return sorted(d for d in x.get("days") or () if x["for"] != "other" or held is None or held[0] <= d <= held[1])


def _futures_bars(rec: dict) -> dict | None:
    """What a futures record says of the stored bars it was calculated from: "first" and "last", the trade dates it covers; "read", [what for ("plan",
    "other" or "finer"), dataset, the first and the last trade date read from it] (None: made before results kept it); "finer", were there any;
    "undecided" (`_undecided_bars`)."""
    held = _covered(rec)
    if rec.get("asset_class") != "future" or held is None:
        return None
    read = [(x, _days_read(rec, x)) for x in rec["bars_read"]] if isinstance(rec.get("bars_read"), list) else None
    return {"first": held[0], "last": held[1], "undecided": _undecided_bars(rec), "finer": bool((rec.get("finer") or {}).get("used")),
            "read": [[x["for"], x["dataset"], *((days[0], days[-1]) if days else held)] for x, days in read if days or not x.get("days")] if read is not None else None}


def _futures_state(store, fresh: bool = False) -> tuple:
    """What names the present state of all stored futures bars and of what is set for the contracts; looked at again after SESSIONS_KEPT_SECONDS,
    or when `fresh`."""
    from strata.futures import specs
    from strata.futures.store import FuturesStore
    key = (str(store.root), "all stored futures")
    with _bars_lock:
        hit = _states.get(key)
    if hit is not None and not fresh and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
        return hit[1]
    mine = specs._user_file(store)
    out = (mine.stat().st_mtime_ns if mine.exists() else 0, *((k.id, _manifest_now(store, k)) for k in FuturesStore(store).keys()))
    with _bars_lock:
        _states[key] = (time.monotonic(), out)
    return out


def _trade_dates(store, k) -> list[str]:
    """The trade dates of one stored futures dataset, read once for each version of its files."""
    def work() -> list[str]:
        import polars as pl
        from strata.futures.sessions import trade_date_expr
        files = [x for x in (store.dataset_dir(k) / "data").glob("*.parquet") if x.stem.isdigit()]
        return sorted({str(d) for x in files for d in pl.read_parquet(x, columns=["ts"]).select(trade_date_expr("ts"))["ts"].unique().to_list()})
    return _once(("trade dates", str(store.root), k.id), store.head(k).get("version"), work)


def _root(store, symbol: str) -> str:
    """The contract's root of what a plan calls an instrument, which can be the name of one of its series ("ES.c")."""
    from strata.futures import specs
    named = "." in symbol or any(c.isdigit() for c in symbol)
    return specs.parse_series(symbol)["root"] if named and symbol.upper() not in specs.all_specs(store) else symbol


def _plan_series(f: dict, **more):
    from strata.futures import types as FT
    return FT.Series.model_validate({k: v for k, v in {**f["series"], **more}.items() if v is not None})


def _chosen(store, f: dict, series) -> dict:
    """What `FuturesStore.choose` gives now for one series of `_futures_facts`: the stored bars a plan that asks for `series` in the plan's own
    period reads, chosen as the run chooses them; worked out once for each state of the stored bars. LookupError when there are none."""
    from strata.futures import types as FT
    from strata.futures.store import FuturesStore

    def work() -> dict | None:
        try:
            return FuturesStore(store).choose(_root(store, f["symbol"]), series, int(f["minutes"]), FT.Period.model_validate(f["period"]))
        except LookupError:
            return None
    got = _once(("chosen", str(store.root), f["symbol"], int(f["minutes"]), series.model_dump_json(), json.dumps(f["period"], sort_keys=True)), _futures_state(store), work)
    if got is None:
        raise LookupError(f"no stored bars of {f['symbol']}")
    return got


def _futures_parts(rec: dict, store) -> list[dict]:
    """The stored datasets a futures result read, as its engine recorded them (`bars_read`), each with the trade dates it is read on: also one it had no
    bars for then comes into the figures once they are stored. The finer bars inside its own: the dates they were read on (`_other_bars` tells the
    rest). A change of contract that goes by the volumes, and prices shifted at it, rest on bars of every contract over the whole period."""
    from strata.data.store import DatasetKey
    first, last = _covered(rec)
    on: dict = {}
    for what, f in zip(("plan", "other"), _futures_facts(rec) or []):
        asked = _plan_series(f)
        whole = asked.adjust != "none" or (asked.roll is not None and asked.roll.type == "volume")
        for k, lo, hi in _fronts(store, f)[1]:
            on[(what, k.id)] = (first, last) if whole else (max(lo, first), min(str(date.fromisoformat(hi) - timedelta(days=1)), last))
    out = []
    for x in rec.get("bars_read") or []:
        if days := _days_read(rec, x):
            a, b = on.get((x["for"], x["dataset"]), (days[0], days[-1]))
            out.append({"what": "finer bars" if x["for"] == "finer" else "futures", "symbol": DatasetKey.parse(x["dataset"]).symbol, "dataset": x["dataset"],
                        "from": min(a, days[0]), "to": max(b, days[-1])})
    return out


def _futures_series(store, f: dict) -> tuple[list[str], set[str]] | None:
    """(the trade dates its plan would read were its period all of time, the fingerprints it can have) of one series of `_futures_facts` as
    stored now; None when it is no longer stored. A dated contract is read from the day it becomes the front one, unless the plan asks for a start; a
    joined series can end before the last stored date, at a contract that is missing."""
    from strata.futures import specs
    from strata.futures.store import FuturesStore
    fs, sid, series = FuturesStore(store), str(f["id"]), _plan_series(f)
    try:
        got = _chosen(store, f, _plan_series(f, id=sid, provider=f["provider"]))
    except LookupError:
        return None
    dates = [str(d) for d in got["stored_dates"]]
    if f["kind"] != "built_continuous":
        return dates, {fs.info_of(k).fingerprint for k in fs.keys(specs.parse_series(sid)["root"]) if (k.provider, k.symbol) == (f["provider"], sid)}  # at each size it is stored at
    spec = specs.get(_root(store, f["symbol"]), store)
    contracts = [k for k in fs.keys(sid[:-2]) if k.provider == f["provider"] and specs.parse_series(k.symbol)["kind"] == "contract"]
    before = [[k for k in contracts if k.res == res] for res in {k.res for k in contracts}]  # before V14 it was named by all contracts at one bar size
    return dates, {fs.fingerprint(keys, spec, series) for keys in (got["parts"], *before)}


def _fronts(store, f: dict) -> tuple[dict, list[tuple]]:
    """(how the plan of one series of `_futures_facts` chooses its bars now, [(stored dataset, the first trade date it is read for, the first one after
    them)]): one dataset, or the contracts of a joined series, each from the date the series changes to it (`continuous.read_from`)."""
    from strata.futures import continuous
    from strata.futures import types as FT
    from strata.futures.store import FuturesStore
    fs, asked, froms = FuturesStore(store), _plan_series(f), ["0001-01-01"]
    got = _chosen(store, f, asked)
    if got["kind"] == "built_continuous":
        held = [{**fs.facts(k), "expiration": i.expiration, "front_from": i.front_from} for k in got["parts"] for i in [fs.info_of(k)]]
        froms = [str(d) for d in continuous.read_from(held, asked.roll or FT.RollRule())]
    return got, list(zip(got["parts"], froms, [*froms[1:], "9999-12-31"]))


def _reads_now(store, series: list[dict], first: str, last: str) -> dict[tuple[str, str], tuple[str, str]]:
    """{(what for, dataset): (first, last trade date)} of the stored bars a futures plan would read now on the trade dates from `first` to `last`, chosen
    as its run chooses them: its series and the dates each contract of a joined one is read on (`_fronts`), and the finer bars inside its own
    (`FuturesStore.finer`)."""
    from strata.futures import types as FT
    from strata.futures.store import FuturesStore
    fs, out = FuturesStore(store), {}
    keys = fs.keys()
    for what, f in zip(("plan", "other"), series):
        asked, secs = _plan_series(f), int(f["minutes"]) * 60
        got, fronts = _fronts(store, f)
        dates = [str(d) for d in got["stored_dates"] if first <= str(d) <= last]
        spans = {k: [d for d in dates if lo <= d < hi] for k, lo, hi in fronts}
        for k, mine in spans.items():
            own = set(_trade_dates(store, k))
            if read := [d for d in (dates if asked.adjust != "none" else mine) if d in own]:  # prices shifted at a change of contract rest on all of every contract
                out[(what, k.id)] = (read[0], read[-1])
        if what == "plan":
            finer = {k.symbol: {FT.BAR_SIZES[x.res]: x for x in keys if (x.provider, x.symbol) == (k.provider, k.symbol) and FT.BAR_SIZES[x.res] < secs and secs % FT.BAR_SIZES[x.res] == 0}
                     for k, mine in spans.items() if mine}
            sizes = [x for h in finer.values() for x in h]
            size = min(set(sizes), key=lambda x: (-sizes.count(x), x)) if sizes else None  # the one size most of the contracts have, the finest of those
            for k, mine in spans.items():
                x = finer.get(k.symbol, {}).get(size)
                inside = [d for d in _trade_dates(store, x) if mine[0] <= d <= mine[-1]] if x is not None else []
                if inside:
                    out[("finer", x.id)] = (inside[0], inside[-1])
    return out


def _bars_named(ids: list[str]) -> str:
    """"NQZ2026 (1-minute bars from your import) and NQH2027 (...)"."""
    from strata.data.store import DatasetKey
    from strata.futures import types as FT
    source = {"import": "your import", "cnbc": "CNBC"}
    each = [f"{k.symbol} ({FT.BAR_SIZES[k.res] // 60}-minute bars from {source.get(k.provider, k.provider)})" for k in map(DatasetKey.parse, ids)]
    return " and ".join(x for x in (", ".join(each[:-1]), each[-1]) if x)


def _other_bars(store, f: dict) -> list[str]:
    """What the plan of a futures result would read now, on the trade dates the result covers, that it did not read when it was calculated: finer bars
    stored since that can say what came first inside a bar that was left undecided, or other bars than those chosen then. A sentence each."""
    bars, series = f["bars"], f["futures"]

    def work() -> list[str]:
        now, out = _reads_now(store, series, bars["first"], bars["last"]), []
        then = {(what, i): (lo, hi) for what, i, lo, hi in bars["read"] or []}
        for what in ("plan", "other") if bars["read"] is not None else ():
            was, is_ = ({i: lo for (w, i), (lo, _) in x.items() if w == what} for x in (then, now))
            new, gone = [i for i in is_ if i not in was], [i for i in was if i not in is_]
            if new or gone:
                out.append("Calculated again, it would " + " and ".join(x for x in (f"read {_bars_named(new)}" if new else "", f"no longer read {_bars_named(gone)}" if gone else "") if x) + ".")
            else:
                out += [f"Calculated again, its series would change to {_bars_named([i]).split(' (')[0]} on {is_[i]}, not on {was[i]}."
                        for i in is_ if is_[i] != was[i] and is_[i] != min(is_.values()) and was[i] != min(was.values())]
        n = bars["undecided"]
        new = [i for (what, i), (lo, hi) in now.items() if what == "finer" and ((what, i) not in then or lo < then[(what, i)][0] or hi > then[(what, i)][1])]
        if n != 0 and new and (bars["read"] is not None or not bars["finer"] and series[0]["kind"] != "built_continuous"):  # an older one on joined contracts never looked: FIXES says it
            left = "some of its bars" if n is None else "one of its bars" if n == 1 else f"{n:,} of its bars"
            out.append(f"The bars stored then could not say what came first inside {left}. Finer ones were stored since, {_bars_named(new)}: calculated again with them, its figures can differ.")
        return out
    return _once(("other bars", str(store.root), json.dumps([series, bars], sort_keys=True, default=str)), _futures_state(store), work)


def _terms_used(rec: dict) -> dict | None:
    """What was set for a futures result's contract that its figures were worked out with (`contract_set`, V14): no study counts in dollars, and a plan
    that names its commission does not use the one that is set."""
    terms = rec.get("contract_set")
    if not isinstance(terms, dict):
        return None
    costs = _plan(rec).get("costs") if isinstance(_plan(rec).get("costs"), dict) else {}
    unused = [*(["multiplier"] if rec.get("kind") == "study" else []), *(["commission_per_side"] if rec.get("kind") == "study" or costs.get("commission_per_side") is not None else [])]
    return {k: v for k, v in terms.items() if k not in unused}


def _set_otherwise(store, then: dict) -> list[str]:
    """What is set for the contract now that was set otherwise when a result was calculated, in one sentence. Its bars can be the same."""
    from strata.futures.tools import terms
    from strata.plan.words import money
    now = terms(then["root"], store)
    differ = {k: (now[k], v) for k, v in then.items() if k in now and now[k] != v}
    said = [f"{words} {how(differ[k][0])}, not {how(differ[k][1])}" for k, words, how in (
        ("multiplier", "a point is worth", lambda x: money(x, True)), ("tick_size", "the price moves in steps of", lambda x: f"{x:g}"),
        ("commission_per_side", "the commission a side is", lambda x: money(x, True))) if k in differ]
    if set(differ) - {"multiplier", "tick_size", "commission_per_side"}:
        said.append("its trading hours or its dates of expiry are others")
    return [f"The {then['root']} contract is set otherwise now than when this was calculated: {', and '.join([', '.join(said[:-1]), said[-1]] if len(said) > 1 else said)}."] if said else []


INSTRUMENT = (("multiplier", "a contract is worth its price", lambda x: f"times {x:g}"), ("settlement", "its options settle", lambda x: "in cash" if x == "cash" else "in shares"),
              ("exercise", "its options can be exercised", lambda x: "only when they expire" if x == "european" else "on any day"),
              ("settlement_time", "its options settle", lambda x: {"AM": "at the open", "AM_MONTHLY": "at the open in the monthly series"}.get(x, "at the close")),
              ("vol_index", "its volatility index is", str))


def instrument_used(rec: dict) -> dict | None:
    """What was set for a share or option result's instrument that its figures were worked out with (`instrument_set`, V14): only a backtest counts
    contracts, and only a plan that names the volatility index reads it."""
    own = (rec.get("instrument_set") or {}).get(rec.get("symbol")) if isinstance(rec.get("instrument_set"), dict) else None
    if not isinstance(own, dict):
        return None
    test = rec.get("kind") == "backtest"
    reads = any(x.get("type") == "vix" for x in _nodes(rec)) or (rec.get("prices") or {}).get("used") == "modeled"
    return {**{k: own.get(k) for k, *_ in INSTRUMENT if (reads if k == "vol_index" else test)}, "datasets": own.get("datasets") or {} if test else {}}


def instrument_differs(then: dict | None, now: dict | None) -> list[str]:
    """What is set otherwise now, a part of a sentence each. A dataset that only one of the two knows is a matter of the stored data."""
    if not then or not now:
        return []
    said = [f"{words} {how(now[k])}, not {how(then[k])}" for k, words, how in INSTRUMENT if k in then and k in now and now[k] != then[k]]
    a, b = then.get("datasets") or {}, now.get("datasets") or {}
    return said + (["its stored prices are described otherwise"] if any(a[k] != b[k] for k in a.keys() & b.keys()) else [])


def _instrument_otherwise(store, symbol: str, then: dict) -> list[str]:
    from strata.plan.toolkit import instrument_set
    key = (str(store.root), symbol, "what is set")
    with _bars_lock:
        hit = _states.get(key)
    if hit is None or time.monotonic() - hit[0] >= SESSIONS_KEPT_SECONDS:  # a list asks about every result at once
        hit = (time.monotonic(), instrument_set(store, symbol)[symbol])
        with _bars_lock:
            _states[key] = hit
    said = instrument_differs(then, hit[1])
    return [f"{symbol} is set otherwise now than when this was calculated: {'; '.join(said)}."] if said else []


def same_series(rec: dict, store) -> bool:
    """Would the plan of a futures result read now exactly what was read then, stored as it was: every dataset in the version read, the contract and
    the roll rule? Looked at now."""
    from strata.data.store import DatasetKey
    facts, bars = _futures_facts(rec), _futures_bars(rec)
    try:
        _futures_state(store, fresh=True)
        now = [_futures_series(store, f) for f in facts or []]
        if not now or not all(x is not None and f["fingerprint"] in x[1] for x, f in zip(now, facts)):
            return False
        read = {(what, dataset) for what, dataset, *_ in bars["read"]}
        return (all(x["days"] is not None and store.head(DatasetKey.parse(x["dataset"])).get("version", "") == x["version"] for x in rec["bars_read"] if (x["for"], x["dataset"]) in read)
                and read == {x for x in _reads_now(store, facts, bars["first"], bars["last"]) if x[0] != "finer" or _reads_finer(rec)})
    except Exception:  # noqa: BLE001  (a series this code cannot read, or a record that does not say what it read)
        return False


def _futures_now(store, series: list[dict] | None) -> dict | None:
    """{"dates": the trade dates stored now of the series a futures record is about, "same": every series it read is stored as it was},
    looked at again after SESSIONS_KEPT_SECONDS; None when it cannot be said."""
    if store is None or not series or not series[0].get("id"):
        return None
    key = ("futures", str(store.root), *((f["id"], f["provider"], f["minutes"], f["fingerprint"], str(f["period"])) for f in series))
    with _sessions_lock:
        hit = _sessions.get(key)
        if hit is not None and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
            return hit[1]
    try:
        now = [_futures_series(store, f) for f in series]
        got = None if now[0] is None else {"dates": now[0][0], "same": all(x is None or not f["fingerprint"] or f["fingerprint"] in x[1] for x, f in zip(now, series))}
    except Exception:  # noqa: BLE001  (a series this code cannot read: nothing can be said about bars stored since)
        got = None
    with _sessions_lock:
        _sessions[key] = (time.monotonic(), got)
    return got


def _sessions_now(store, rec: dict) -> list[str]:
    """The sessions stored now that a result's period is cut to, in order."""
    if rec.get("asset_class") == "future":
        now = _futures_now(store, rec.get("futures") or _futures_facts(rec))
        return now["dates"] if now else []
    return _stored_sessions(store, str(rec["symbol"]), _source(rec))


def sessions_after(store, rec: dict, sp: dict | None) -> int:
    """How many sessions are stored now after the last one a result covers and not after the end its plan asks for."""
    if store is None or sp is None or not rec.get("symbol") or not (sp.get("open") or (sp.get("end") or "") > sp["last"]):
        return 0
    days = _sessions_now(store, rec)
    return (len(days) if sp.get("open") else bisect_right(days, sp["end"])) - bisect_right(days, sp["last"])


def sessions_before(store, rec: dict, sp: dict | None) -> int:
    """How many sessions are stored now before the first one a result covers and not before the start its plan asks for."""
    if store is None or sp is None or not rec.get("symbol") or (sp.get("start") or "") >= sp["first"]:
        return 0
    days = _sessions_now(store, rec)
    return bisect_left(days, sp["first"]) - bisect_left(days, sp.get("start") or "")


def data_reasons(store, f: dict) -> list[str]:
    """What the stored data of a result's period has that it had not when the result was calculated, one sentence each."""
    sp, out = f["span"], []
    n = sessions_after(store, f, sp)
    if n:
        period = "Its period has no end date" if sp.get("open") else f"Its period runs to {sp['end']}"
        out.append(f"{period}, and {n:,} session{'s were' if n != 1 else ' was'} stored after its last one ({sp['last']}).")
    early = sessions_before(store, f, sp)
    if early:
        period = f"Its period begins on {sp['start']}" if sp.get("start") else "Its period has no first date"
        out.append(f"{period}, and {early:,} session{'s were' if early != 1 else ' was'} stored before its first one ({sp['first']}).")
    if f.get("period_data"):
        try:
            out += (_period_reasons(store, f["period_data"], f["period_name"]) + _waited_for(store, f["period_data"], f.get("kind"), not early, not n)) if store is not None else []
        except Exception:  # noqa: BLE001  (data no longer stored, or a mark this code cannot read: nothing is said of it)
            pass
    elif f.get("asset_class") == "future" and sp and store is not None:
        now = _futures_now(store, f.get("futures"))
        # a trade date stored outside its period changes the fingerprint too: only without one can it be the bars it was calculated on
        if now and not now["same"] and not any(d < sp["first"] or d > sp["last"] for d in now["dates"]):
            out.append("The bars of its series, or what is set for the contract, were stored again since it was calculated, and may not be the same.")
    if f.get("contract") and store is not None:
        try:
            out += _set_otherwise(store, f["contract"])
        except Exception:  # noqa: BLE001  (a contract nothing is set for any more)
            pass
    if f.get("instrument") and store is not None:
        try:
            out += _instrument_otherwise(store, str(f["symbol"]), f["instrument"])
        except (OSError, ValueError):  # a description that cannot be read stops no list: nothing is said of it
            pass
    if f.get("bars") and f.get("futures") and store is not None:
        try:
            out += _other_bars(store, f)
        except Exception:  # noqa: BLE001  (bars no longer stored, or a series this code cannot read: nothing is said of it)
            pass
    return out


# ----------------------------------------------------------------------------- the results its days come from
_DAYS_OF = re.compile(r"\bof result ([0-9a-f]{12})$")  # the label the toolkit gives to days taken from another result (`_dates_of`)


def days_from(plan: Any, uses: Any = ()) -> list[str]:
    """The ids of the results a plan's days come from: those its origin names (`uses`) and, in a plan sent again from a page with the
    days themselves in it, the one each list of days is labelled with."""
    out = [u for u in uses or [] if isinstance(u, str)] if isinstance(uses, (list, tuple)) else []
    for x in _nodes({"plan": plan if isinstance(plan, dict) else {}}):
        m = _DAYS_OF.search(str(x.get("label") or "")) if x.get("type") == "dates" else None
        if m:
            out.append(m.group(1))
    return list(dict.fromkeys(out))


def _lists(rec: dict) -> dict:
    """Every list of days that another question can take from a result (`Toolkit._dates_of`), by its name."""
    if rec.get("kind") == "backtest":
        days = [(str(t.get("entry_date") or t.get("entry_time") or "")[:10], (t.get("pnl") or 0) > 0) for t in rec.get("_trades") or []]
        return {won: {d for d, w in days if w == won} for won in (True, False)}
    first = (rec.get("_raw") or {}).get("first") or {}
    parts = [("", first), *((str(g.get("label") or g.get("group")), g) for g in [*(first.get("groups") or []), *(first.get("split") or [])])]
    out = {}
    for name, part in parts:
        m = part.get("measure") or {}
        kinds = m["dates"] if isinstance(m.get("dates"), dict) else {k: m.get(k) for k in ("hits", "misses", "unknown")}
        out |= {(name, k): set(v or []) for k, v in {"all": part.get("selected") or part.get("dates"), "not_evaluable": part.get("not_evaluable"), **kinds}.items()}
    return out


def _run_since(folder: Path, rid: str, store) -> tuple[str | None, bool]:
    """(the result that calculated this one's plan again since and is not out of date itself, whether every list of days in it is the same)."""
    from strata.plan import library as L
    if folder != L.results_dir():  # only the library knows which results are of one plan
        return None, False
    again = (L._beside_others()[1].get(rid) or {}).get("id")
    f = facts_of(folder / f"{again}.json", None, store) if again else None
    if f is None or f["status"] == "withheld" or f["changed_meanwhile"] or f["corrections"] or data_reasons(store, f):
        return None, False
    return again, _once(("again", str(folder), rid, again), (), lambda: _lists(L.record(rid)) == _lists(L.record(again)))  # records never change


def parent_reasons(folder: Path | None, ids: list[str], store, seen: frozenset = frozenset()) -> list[tuple[str, str]]:
    """(level, sentence) for each result the days come from that is not what it was: out of date in a way that can change its days,
    withheld, gone, or only of an earlier engine."""
    out = []
    for rid in ids:
        if folder is None or rid in seen or not re.fullmatch(r"[0-9a-f]{12}", rid):
            continue
        f = facts_of(folder / f"{rid}.json", None, store)
        if f is None:
            out.append(("data", f"Its days come from result {rid}, which is no longer stored."))
        elif f["status"] == "withheld":
            out.append(("affected", f"Its days come from result {rid}, which is withheld: its two calculations do not agree."))
        else:
            old = stale_of_facts(f, store, seen | {rid})
            again, same = _run_since(folder, rid, store) if old and old["level"] in ("affected", "data") else (None, False)
            if same:
                continue
            if again:
                out.append((old["level"], f"Its days come from result {rid}, which has other days since it was calculated again (result {again}). Ask this question on the days "
                                           "of that one: this one, run again, would keep the old days."))
            elif old and old["level"] in ("affected", "data"):
                out.append((old["level"], f"Its days come from result {rid}, which is out of date. Run that one again, then ask this question on the days of the new result: "
                                           "this one, run again, would keep the old days."))
            elif old:
                out.append(("older", f"Its days come from result {rid}, which an earlier engine calculated."))
    return out


def can_rerun(rec: dict) -> bool:
    return bool(_plan(rec)) and _plan(rec).get("kind") in ("study", "backtest", "futures_study", "futures_backtest")


def stale(rec: dict, store=None) -> dict | None:
    """The staleness of one plan result that is not in a folder (see the module text); `store` is the market store, for data added
    since. The results its days come from are looked up only for a stored one (`stale_at`)."""
    return stale_of_facts(_facts(rec, store, None), store)


# ----------------------------------------------------------------------------- kept per file (records never change)
_kept_lock = threading.Lock()
_kept: dict = {}  # path -> (size, mtime_ns, {"corrections", "span", "symbol", "kind", ...})


def _unmarked(rec: dict) -> str | None:
    """The mark of the whole store a result was calculated on ("none" without one), where it keeps none of the prices of its period; None for
    one that keeps them, and for futures, whose bars have a mark of their own in every record."""
    if isinstance(rec.get("period_data"), dict) or rec.get("asset_class") == "future" or rec.get("kind") not in ("study", "backtest") or not rec.get("symbol"):
        return None
    return str(rec.get("data_fingerprint") or "none") if _v(rec.get("engine_version")) < (7, 3, 0) else None


def _facts(rec: dict, store, folder: Path | None) -> dict:
    said = corrections(rec, store)
    marks = rec.get("period_data") if isinstance(rec.get("period_data"), dict) else None
    if marks is None and not rec.get("data_changed_during_run"):
        try:
            marks = _period_data_then(rec, store)
        except Exception:  # noqa: BLE001  (a history that cannot be read decides nothing)
            marks = None
    return {"engine": rec.get("engine_version") or None, "current": current(), "corrections": said, "engine_reasons": [x for _, x in said], "span": span(rec),
            "symbol": rec.get("symbol"), "kind": rec.get("kind"), "asset_class": rec.get("asset_class"), "can_rerun": can_rerun(rec),
            "source": _source(rec), "status": rec.get("status"), "changed_meanwhile": bool(rec.get("data_changed_during_run")),
            "futures": _futures_facts(rec), "bars": _futures_bars(rec), "contract": _terms_used(rec), "instrument": instrument_used(rec), "folder": folder, "period_data": marks,
            "period_name": _name_of(marks), "unmarked": _unmarked(rec),
            "days_from": days_from(_plan(rec), (rec.get("origin") or {}).get("uses") if isinstance(rec.get("origin"), dict) else [])}


def facts_of(path: Path, rec: dict | None = None, store=None) -> dict | None:
    """What staleness needs of a stored record, worked out once per file (keyed by size, modification time and the market store
    it was judged against: some corrections are decided by what the store holds)."""
    try:
        st = path.stat()
    except OSError:
        return None
    sig = (st.st_size, st.st_mtime_ns, str(getattr(store, "root", "")) if store is not None else None)
    with _kept_lock:
        hit = _kept.get(str(path))
        if hit is not None and hit[:3] == sig and hit[3]["current"] == current():
            return hit[3]
    if rec is None:
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
    if not isinstance(rec, dict):
        return None
    f = _facts(rec, store, path.parent)
    with _kept_lock:
        _kept[str(path)] = (*sig, f)
    return f


def stale_of_facts(f: dict | None, store=None, seen: frozenset = frozenset()) -> dict | None:
    if f is None:
        return None
    said = list(f["corrections"])
    if f["changed_meanwhile"]:
        said.append(("affected", DATA_CHANGED_MEANWHILE))
    said += [("data", x) for x in data_reasons(store, f)]
    own = bool(said)  # a plan holds the days it was given by another result: where nothing else is out of date, run again it says the same
    said += parent_reasons(f["folder"], f["days_from"], store, seen)
    if not said:
        return None
    level = strongest([x for x, _ in said])
    # said only where nothing stronger is: what can change already is calculated again anyway
    untold = _untold(store, f) if level in ("report", "older") else None
    return {"engine": f["engine"], "current": f["current"], "reasons": [x for _, x in said] + [untold] * bool(untold), "can_rerun": f["can_rerun"] and own,
            "level": level, **({"untold": True} if untold else {})}


def stale_at(path: Path, store=None, rec: dict | None = None) -> dict | None:
    """`stale` of the record stored at `path` (parsed only the first time it is asked about)."""
    return stale_of_facts(facts_of(path, rec, store), store)


def clear() -> None:
    with _kept_lock:
        _kept.clear()
    with _sessions_lock:
        _sessions.clear()
    with _ladders_lock:
        _ladders.clear()
        _halves.clear()
        _proofs.clear()
    with _bars_lock:
        _bars.clear()
        _states.clear()


# ----------------------------------------------------------------------------- older runs (results/<run id>/result.json)
def _usd(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


SLIPPAGE = ("slippage_per_contract", "extra_slippage_pct", "auction_extra_pct", "expiry_day_extra_pct")  # of an older run's `execution`


def _run_stops(result: dict, engine: str | None) -> list[str]:
    """What the corrections of 7.2.3 (users r1 A1: targets and stops on recorded prices) and 7.2.4 (review2 E2-1: sizing by the loss at
    the stop) change in an older run, from its settings: only a run with slippage is touched by either."""
    cfg = result.get("config") if isinstance(result.get("config"), dict) else {}
    ex = cfg.get("execution") if isinstance(cfg.get("execution"), dict) else {}
    trades = isinstance(cfg.get("pricing"), dict) and cfg["pricing"].get("mode") == "trades"
    said: dict[str, None] = {}
    for one in cfg.get("strategies") or []:
        if not isinstance(one, dict):
            continue
        slips = [k for k in SLIPPAGE if ex.get(k)] + (["trade_bar_slippage_pct"] if trades and ex.get("trade_bar_slippage_pct") else [])
        if sum(1 for l in one.get("legs") or [] if isinstance(l, dict) and l.get("kind", "option") == "option") > 1 and ex.get("multi_leg_extra_pct"):
            slips.append("multi_leg_extra_pct")
        x = one.get("exits") if isinstance(one.get("exits"), dict) else {}
        has = [w for k, w in (("profit_target", "a profit target"), ("stop_loss", "a stop"), ("trailing_stop", "a trailing stop"))
               if isinstance(x.get(k), dict) and x[k].get("enabled")]
        has += [w for k, w in (("stages", "a partial exit"), ("leg_rules", "a target or stop on one leg")) if x.get(k)]
        if not slips or not has:
            continue
        if engine is None or _v(engine) < (7, 2, 3):
            said[f"It has {' and '.join(has)} and slippage. Before engine 7.2.3 those were checked on the prices after slippage, so stops fired early "
                 "and targets late; they are now checked on the recorded prices. Its trades and every figure can change when it is run again."] = None
        z = one.get("sizing") if isinstance(one.get("sizing"), dict) else {}
        if z.get("method") in ("risk_pct", "risk_dollars") and z.get("risk_basis") == "stop" and "a stop" in has and (engine is None or _v(engine) < (7, 2, 4)):
            said["It is sized by the loss at the stop and has slippage: its positions were too large, because that loss left the slippage out. Every "
                 "dollar figure changes when it is run again."] = None
    return list(said)


def _run_strikes(result: dict, engine: str | None) -> list[str]:
    """What the corrections of 7.3.0 (V14) can change in an older run on recorded option trades, from its settings: its trades are kept in another
    file, and which options were stored at the time is not recorded there either."""
    cfg = result.get("config") if isinstance(result.get("config"), dict) else {}
    legs = [l for x in cfg.get("strategies") or [] if isinstance(x, dict) for l in x.get("legs") or [] if isinstance(l, dict) and l.get("kind", "option") == "option"]
    if (engine is not None and _v(engine) >= (7, 3, 0)) or not legs or not isinstance(cfg.get("pricing"), dict) or cfg["pricing"].get("mode") != "trades":
        return []
    return ["May be affected: it was priced from recorded option trades. An entry could be given a strike that was downloaded only for a later moment of the same day, or the "
            "neighbour of a strike that was not stored. Neither happens now, so its trades and every figure can change when it is run again."]


def notices(result: dict, engine: str | None = None) -> list[str]:
    """Plain sentences about what the corrections made since change in an older run's stored figures, decided from what it stored; for a
    run of an earlier engine that none of them touches, one line naming its engine. `engine`: the version kept beside the run, for
    a file that names none itself."""
    return [x for _, x in _run_reasons(result, engine)]


def run_stale(result: dict, engine: str | None = None) -> dict | None:
    """`stale` of an older run, with the sentences its own page shows (`notices`)."""
    said = _run_reasons(result, engine)
    meta = result.get("meta") if isinstance(result, dict) and isinstance(result.get("meta"), dict) else {}
    return {"engine": meta.get("engine_version") or engine, "current": current(), "reasons": [x for _, x in said], "can_rerun": False,
            "level": strongest([x for x, _ in said])} if said else None


def _run_reasons(result: dict, engine: str | None = None) -> list[tuple[str, str]]:
    if not isinstance(result, dict):
        return []
    made = (result.get("meta") or {}).get("engine_version") if isinstance(result.get("meta"), dict) else None
    made = made or engine
    said = [("affected", x) for x in _run_figures(result) + _run_stops(result, made) + _run_strikes(result, made)]
    if not said and made and _v(made) < _v(current()):
        said = [("older", _made_by(made, current()))]
    return said


def _run_figures(result: dict) -> list[str]:
    """What the V13 corrections of the drawdown and of buy and hold change in an older run's figures, from its equity curve."""
    out: list[str] = []
    m = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
    s = result.get("series") if isinstance(result.get("series"), dict) else {}
    cap = ((result.get("config") or {}).get("capital") or {}).get("initial_capital") if isinstance(result.get("config"), dict) else None
    eq = s.get("equity")
    stored = m.get("max_drawdown")
    if isinstance(cap, (int, float)) and cap > 0 and isinstance(eq, list) and eq and isinstance(stored, (int, float)):
        try:
            vals = [float(x) for x in eq]
        except (TypeError, ValueError):
            vals = []
        if vals:
            peak, worst, worst_dollars = float(cap), 0.0, 0.0
            for x in vals:
                peak = max(peak, x)
                worst = min(worst, x / peak - 1)
                worst_dollars = min(worst_dollars, x - peak)
            if worst < float(stored) - 1e-9:
                places = 2
                while places < 6 and f"{worst * 100:.{places}f}" == f"{float(stored) * 100:.{places}f}":
                    places += 1
                dollars = m.get("max_drawdown_dollars")
                was = f"{float(stored) * 100:.{places}f}%" + (f", {_usd(dollars)}" if isinstance(dollars, (int, float)) else "")
                out.append(f"Its maximum drawdown ({was}) leaves out the fall from the starting capital ({_usd(cap)}); counted "
                           f"from the starting capital, as engine 7.2.0 does, its stored equity curve gives {worst * 100:.{places}f}% "
                           f"(largest fall {_usd(worst_dollars)}). The stored figures are not changed.")
    # statistics-12 consumer (fixes/w2-ED patch 2, engine 7.2.1): buy-and-hold now starts from the close before the first session
    engine = (result.get("meta") or {}).get("engine_version") if isinstance(result.get("meta"), dict) else None
    bench = m.get("benchmark_return")
    if isinstance(bench, (int, float)) and (engine is None or _v(engine) < (7, 2, 1)):
        out.append(f"Its buy-and-hold figure ({bench * 100:.2f}%) starts from the first session's close, so it leaves out that "
                   "session's move; engine 7.2.1 starts it from the close before the first session. The stored figures are not changed.")
    return out
