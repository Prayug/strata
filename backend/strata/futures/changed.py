"""Are the stored bars a futures result was calculated from still the ones stored? (FU10)

An import can replace or extend a stored series, and a result made before then answers from bars that are gone. A record keeps the datasets it
read, their versions and a short hash of the bars of each trade date (`bars_read`), so a later look can say on which trade dates they are
others now. An older record has one fingerprint of its series: it tells that something changed, not where. Nothing is calculated again and no
record is written.

    kept(fs, plan=info, finer=info, other=info) -> list[dict]     what a new record keeps
    since(rec, fs) -> {"same": True | False | None, "dates": [...], "words": [...]}
    with_bars(stale, path, store, rec) -> stale                   the notice of plan/affected.py with the bars' reasons added
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from strata.data.store import DatasetKey
from strata.futures import specs
from strata.futures import types as T

LOOKED_SECONDS = 1.0  # how long one look at the versions of all stored series is used: a list asks about every result at once
_marks: dict[str, tuple[float, str]] = {}  # store root -> (when, tools.mark)
_answers: dict[str, tuple] = {}  # record file -> (its size and time, the store's mark, what `since` said)
_records: dict[str, tuple] = {}  # record file -> (its size and time, the few parts of it that say what it read)


def kept(fs, **read: T.SeriesInfo | None) -> list[dict]:
    """The bars a result read: for each stored series its dataset, the version read and the hash of each trade date's bars. No hashes when the
    series was written to while the result was calculated: nobody can say then which of the two it read."""
    out = []
    for what, info in read.items():
        for dataset, version, first, last in info.read if info is not None else ():
            key = DatasetKey.parse(dataset)
            days = {d: h for d, h in fs.days(key).items() if first <= d <= last}
            out.append({"for": what, "dataset": dataset, "version": version, "days": days if fs.m.head(key).get("version", "") == version else None})
    return out


def _named(dataset: str) -> str:
    key = DatasetKey.parse(dataset)
    source = {"import": "your import", "cnbc": "CNBC"}.get(key.provider, key.provider)
    return f"{key.symbol} ({T.BAR_SIZES[key.res] // 60}-minute bars from {source})" if key.res != "1d" else f"{key.symbol} (daily bars from {source})"


def _fingerprints(rec: dict, fs) -> set[str]:
    """Every fingerprint the record's series can have now if nothing was changed: of the bars its plan reads, of the same series at each size it
    is stored at, and, for a series joined from contracts, of all its source's contracts at one size (the rule before V14)."""
    s, plan = rec.get("series") or {}, rec.get("plan") or {}
    root, provider, sid = str(plan.get("symbol") or ""), s.get("provider"), str(s.get("id") or "")
    if s.get("kind") != "built_continuous":
        return {fs.info_of(k).fingerprint for k in fs.keys() if (k.provider, k.symbol) == (provider, sid)}
    asked, spec = T.Series.model_validate(plan.get("series") or {}), specs.get(root, fs.m)
    contracts = [k for k in fs.keys(sid[:-2]) if k.provider == provider and specs.parse_series(k.symbol)["kind"] == "contract"]
    out = {fs.fingerprint([k for k in contracts if k.res == res], spec, asked) for res in {k.res for k in contracts}}
    try:
        out.add(fs.fingerprint(fs.choose(root, asked, plan["bar_minutes"], T.Period.model_validate(plan.get("period") or {}))["parts"], spec, asked))
    except LookupError:
        pass
    return out


def _some(dates: list[str], n: int = 5) -> str:
    return ", ".join(dates[:n]) + (f" and {len(dates) - n} more" if len(dates) > n else "")


def _outside(rec: dict, fs) -> str | None:
    """Trade dates its plan would read now and did not then, because the plan gives no first or no last date."""
    plan, p = rec.get("plan") or {}, rec.get("period") or {}
    per = T.Period.model_validate(plan.get("period") or {})
    if not (p.get("first") and p.get("last")) or (per.start and per.end):
        return None
    dates = [str(d) for d in fs.choose(plan["symbol"], T.Series.model_validate(plan.get("series") or {}), plan["bar_minutes"], per)["dates"]]
    late, early = [d for d in dates if d > p["last"] and not per.end], [d for d in dates if d < p["first"] and not per.start]
    out = []
    if late:
        out.append(f"has no last date, and {len(late):,} trade date{'s were' if len(late) != 1 else ' was'} stored after {p['last']}")
    if early:
        out.append(f"has no first date, and {len(early):,} trade date{'s are' if len(early) != 1 else ' is'} stored before {p['first']}")
    return f"Its period {', and '.join(out)}: calculated again, it would cover {'them' if len(late) + len(early) > 1 else 'it'} too." if out else None


def _version(fs, dataset: str) -> str | None:
    key = DatasetKey.parse(dataset)
    return fs.m.head(key).get("version", "") if (fs.m.dataset_dir(key) / "dataset.json").exists() else None


def since(rec: dict, fs) -> dict:
    """What has changed in the bars the record was calculated from: `same` (None: an older record, which cannot say more than that its series
    changed), the trade dates whose bars are others now, and the sentences that say it, none when nothing did."""
    words, dates, whole, same = [], set(), 0, True
    entries = rec.get("bars_read")
    if entries:
        for e in entries:
            now = _version(fs, e["dataset"])
            if now == e["version"]:
                continue
            if now is None:
                same = False
                words.append(f"The bars it read of {_named(e['dataset'])} are no longer stored.")
            elif e.get("days") is None:
                same = None
                words.append(f"The stored bars of {_named(e['dataset'])} were changed while it was calculated or since.")
            else:
                then, days = e["days"], fs.days(DatasetKey.parse(e["dataset"]))
                first, last = min(then), max(then)
                got = {d for d in {*then, *(d for d in days if first <= d <= last)} if days.get(d) != then.get(d)}
                dates |= got
                whole = max(whole, len(then))
        if dates:
            same, d = False, sorted(dates)
            how_many = f"on every one of its {whole:,} trade dates" if len(d) >= whole > 1 else f"on {len(d):,} of its {whole:,} trade date{'s' if whole != 1 else ''} ({_some(d)})"
            words.append(f"The stored bars it was calculated from have changed since, {how_many}: calculated again, its figures can differ.")
    else:
        s = rec.get("series") or {}
        other = s.get("other") or {}
        changed = bool(s.get("fingerprint")) and s["fingerprint"] not in _fingerprints(rec, fs)
        if other.get("fingerprint") and other.get("kind") != "built_continuous":
            changed = changed or other["fingerprint"] not in {fs.info_of(k).fingerprint for k in fs.keys() if (k.provider, k.symbol) == (other.get("provider"), other.get("id"))}
        if changed:
            same = None
            words.append("The stored bars of this series have changed since. It was made before Strata kept the bars of each date apart, so it cannot say "
                         "whether they changed on the trade dates it covers: calculated again, its figures can differ.")
    try:
        if more := _outside(rec, fs):
            words.append(more)
    except (LookupError, ValueError, KeyError):  # nothing the plan could read now: said above when bars it read are gone
        pass
    return {"same": same, "dates": sorted(dates), "words": words}


def _mark(store) -> str:
    from strata.futures.tools import mark
    root, now = str(store.root), time.monotonic()
    hit = _marks.get(root)
    if hit is None or now - hit[0] > LOOKED_SECONDS:
        hit = _marks[root] = (now, mark(store))
    return hit[1]


def of_file(path: Path, store, rec: dict | None = None) -> dict | None:
    """`since` for the record stored at `path`, worked out once for each state of the stored series. A record is read again, with the hashes it
    keeps, only when a series it read has another version now."""
    from strata.futures.store import FuturesStore
    try:
        st, name = path.stat(), str(path)
        sig, mark = (st.st_size, st.st_mtime_ns, str(store.root)), _mark(store)
        hit = _answers.get(name)
        if hit is not None and hit[:2] == (sig, mark):
            return hit[2]
        small, fs = _records.get(name), FuturesStore(store)
        if small is None or small[0] != sig:
            rec = rec if rec is not None else json.loads(path.read_text())
            plan = rec.get("plan") or {}
            small = _records[name] = (sig, {"series": rec.get("series"), "period": rec.get("period"), "plan": {k: plan.get(k) for k in ("symbol", "series", "bar_minutes", "period")},
                                            "bars_read": [{k: e[k] for k in ("for", "dataset", "version")} for e in rec.get("bars_read") or []]})
        if rec is None and any(_version(fs, e["dataset"]) != e["version"] for e in small[1]["bars_read"]):
            rec = json.loads(path.read_text())
        _answers[name] = (sig, mark, since(rec if rec is not None else small[1], fs))
        return _answers[name][2]
    except (OSError, ValueError, LookupError, TypeError, AttributeError):  # a record that cannot be judged is shown without the notice, never hidden
        import logging
        logging.getLogger("strata.futures").exception("the bars of %s", path)
        return None


def with_bars(stale: dict | None, path: Path, store, rec: dict | None = None) -> dict | None:
    """A stored result's notice (`stale`, with its level) with what changed in the bars it read. Level "bars": the bars it read are others now, or
    may be; "data": only trade dates outside its period were stored since. A named correction ("affected") stays the first thing said."""
    got = of_file(path, store, rec) if store is not None else None
    if not got or not got["words"]:
        return stale
    if stale is None:
        from strata.config import ENGINE_VERSION
        stale = {"engine": ENGINE_VERSION, "current": ENGINE_VERSION, "reasons": [], "can_rerun": True}
    level = "affected" if stale.get("level") == "affected" else "data" if got["same"] else "bars"
    return {**stale, "reasons": [*stale["reasons"], *got["words"]], "level": level}
