"""Fetch exactly the (session, contract) pairs a stored backtest is missing, and say what the option store holds.

A backtest record made by engine 7.1.0 is "withheld" when its trades were held through (session, contract) pairs that are not
in the store's option-bar index (EXEC_SPEC section 1): nothing is known about such a pair, so the exits cannot be judged.
This module lists those pairs, estimates what downloading them costs, downloads them through the source that already holds
the symbol's option trade bars, and runs the stored plan again through the application's own toolkit.

What it never does:
  - pass `force` to a source, or delete or rewrite a stored pair: a pair already in the index is never asked for again, and
    the source's own `acquire` adds a pair to the index only after its request was read to the end (resumable);
  - write any dataset other than the option trade bars of the record's symbol (the source also records the symbol in the
    symbol list and rebuilds that symbol's manifest, as every download does);
  - call the network in offline mode (STRATA_OFFLINE), or to make an estimate.
"""
from __future__ import annotations

import contextlib
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime
from typing import Any, Callable, Iterable

import polars as pl

from strata.core import calendar as cal

JOB_KIND = "result_fill"
# a leg's exit_basis when it was settled at expiration (engine/positions); its pairs run through its last session
SETTLED = ("expiration_value", "partly_expiration_value", "assignment_value", "partly_assignment_value")
OFFLINE_SENTENCE = "Strata is in offline mode (STRATA_OFFLINE is set), so nothing is downloaded: start it without offline mode to fetch them."

Pair = tuple[date, str]


class FillRefused(ValueError):
    """A plain sentence saying why nothing was (or can be) fetched. `kind`: not_backtest, nothing_missing, offline, unavailable,
    busy (another job is fetching for the same result), run_again (it was run again already: nothing is left to do here)."""

    def __init__(self, message: str, kind: str = "unavailable"):
        super().__init__(message)
        self.kind = kind


# ----------------------------------------------------------------------------- small helpers
def offline() -> bool:
    return os.environ.get("STRATA_OFFLINE", "") in ("1", "true", "yes")


def _day(x: Any) -> date | None:
    if x is None or x == "":
        return None
    if isinstance(x, datetime):
        return x.astimezone(cal.ET).date() if x.tzinfo else x.date()
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def _session_of(ts: Any) -> date | None:
    """The New York date of a unix time in seconds."""
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(float(ts), cal.ET).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def last_session_on_or_before(d: date) -> date:
    return d if cal.is_trading_day(d) else cal.prev_trading_day(d)


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


def index_pairs(index: Any) -> set[Pair]:
    """The (date, occ) pairs of an option-bar index (a frame as `MarketStore.option_bar_index` returns it, or any iterable of pairs)."""
    if index is None:
        return set()
    if isinstance(index, pl.DataFrame):
        return set() if index.is_empty() else set(zip(index["date"].to_list(), index["occ"].to_list()))
    return {(_day(d), str(o)) for d, o in index}


def _last_indexed(index: Any) -> date | None:
    if isinstance(index, pl.DataFrame):
        return None if index.is_empty() else index["date"].max()
    days = [d for d, _ in index_pairs(index)]
    return max(days) if days else None


def _occ(root: str, exp: date, right: str, strike: float) -> str:
    from strata.data.providers.sources import occ_symbol  # the function the sources use to name every stored contract
    return occ_symbol(root, exp, right, strike)


# ----------------------------------------------------------------------------- 1. the pairs a record needs
def trade_pairs(trade: dict, root: str, last_stored: date | None = None) -> list[Pair]:
    """The (session, occ) pairs one trade was held through (EXEC_SPEC section 1).

    For each option leg: every session from the entry session through the session on which the leg was closed (the New York
    date of the leg's exit_ts, else the trade's). A leg settled at expiration runs through the last session on or before its
    expiration. A trade without an exit (the record's `_unresolved` list) runs through the last session on or before the
    expiration, but not past the last session the index holds (`last_stored`; today when unknown): a session that is not
    stored for any contract cannot be asked of a single one. No leg needs a session after its own expiration."""
    entry = _day(trade.get("entry_date")) or _session_of(trade.get("entry_ts"))
    if entry is None:
        return []
    root = str(trade.get("symbol") or root)
    out: list[Pair] = []
    for leg in trade.get("legs") or []:
        if (leg.get("kind") or "option") != "option" or leg.get("price_source") == "stock":
            continue
        right = str(leg.get("right") or "").upper()[:1]
        exp = _day(leg.get("expiration"))
        if right not in ("C", "P") or exp is None or leg.get("strike") is None:
            continue
        last = last_session_on_or_before(exp)
        if leg.get("exit_basis") in SETTLED:
            end = last
        else:
            end = _session_of(leg.get("exit_ts")) or _session_of(trade.get("exit_ts"))
            if end is None:  # no exit price: held as far as the stored data goes
                end = min(last, last_stored or datetime.now(cal.ET).date())
        end = min(end, last)
        if end < entry:
            continue
        occ = _occ(root, exp, right, float(leg["strike"]))
        out += [(d, occ) for d in cal.trading_days(entry, end)]
    return out


def _trades(record: dict) -> list[dict]:
    return list(record.get("_trades") or []) + list(record.get("_unresolved") or [])


def needed_pairs(record: dict, index: Any = None) -> list[Pair]:
    """Every (session, occ) pair the record's trades (`_trades` and `_unresolved`) were held through, sorted, without repeats.
    `index` (the symbol's option-bar index) only bounds the trades that have no exit; it may be None."""
    root = str(record.get("symbol") or (record.get("plan") or {}).get("symbol") or "")
    last = _last_indexed(index)
    out: set[Pair] = set()
    for t in _trades(record):
        out.update(trade_pairs(t, root, last))
    return sorted(out)


def moments_asked(record: dict) -> dict[Pair, int | None]:
    """{pair: when the record's trades first needed it} (store.INDEX_SCHEMA `asked_ts`): the entry's second on the session the
    trade was opened, the open on the later sessions, where it was already held. A pair fetched for a trade opened at 13:15 is
    then never offered to an entry of 10:00 on the same day."""
    from strata.data.store import first_asked
    root = str(record.get("symbol") or (record.get("plan") or {}).get("symbol") or "")
    out: dict[Pair, int | None] = {}
    for t in _trades(record):
        entry = _day(t.get("entry_date")) or _session_of(t.get("entry_ts"))
        for p in trade_pairs(t, root):
            at = 0 if p[0] > entry else int(t["entry_ts"]) if t.get("entry_ts") is not None else None
            out[p] = first_asked(out[p], at) if p in out else at
    return out


def _symbol(record: dict) -> str:
    return str(record.get("symbol") or (record.get("plan") or {}).get("symbol") or "").upper()


def missing_pairs(record: dict, store, index: pl.DataFrame | None = None) -> list[Pair]:
    """The needed pairs that are not in the index now. The record's own `coverage.missing` is used when it is present and not
    truncated (it is the engine's list); otherwise the needed pairs are recomputed. Either way every pair is checked against
    the index as it is now, so pairs fetched since the record was made are no longer missing."""
    idx = index if index is not None else store.option_bar_index(_symbol(record))
    have = index_pairs(idx)
    cov = record.get("coverage")
    if isinstance(cov, dict) and isinstance(cov.get("missing"), list) and not cov.get("truncated"):
        cand = [(_day(d), str(o)) for d, o in cov["missing"]]
    else:
        cand = needed_pairs(record, idx)
    return sorted({p for p in cand if p[0] is not None and p not in have})


def summary(record: dict, store, index: pl.DataFrame | None = None) -> dict:
    """Counts for one record: pairs needed and missing, the trades that touch a missing pair, and the missing list."""
    idx = index if index is not None else store.option_bar_index(_symbol(record))
    root, last = _symbol(record), _last_indexed(idx)
    missing = missing_pairs(record, store, idx)
    gone = set(missing)
    needed: set[Pair] = set()
    affected = 0
    for t in _trades(record):
        ps = trade_pairs(t, root, last)
        needed.update(ps)
        affected += bool(gone.intersection(ps))
    cov = record.get("coverage") if isinstance(record.get("coverage"), dict) else {}
    if missing and not affected and cov.get("trades_affected"):
        affected = int(cov["trades_affected"])  # the engine listed pairs this module's reading of the trades does not reach
    return {"symbol": root, "pairs_needed": len(needed | gone), "pairs_missing": len(missing), "trades_affected": affected,
            "sessions": len({d for d, _ in missing}), "contracts": len({o for _, o in missing}),
            "first": missing[0][0].isoformat() if missing else None, "last": missing[-1][0].isoformat() if missing else None,
            "missing": [[d.isoformat(), o] for d, o in missing]}


# ----------------------------------------------------------------------------- 2. which source, and what it costs
def choose_source(store, symbol: str):
    """(source, None) or (None, why). The source is the one whose dataset the engine reads for this symbol (the store's
    default option trade dataset), so that a fetched pair lands in the index the engine and the audit read. With no
    stored dataset, the first option-bar source that has its credentials, deepest history first."""
    from strata.data.providers import sources as S
    key = store.option_dataset(symbol, "trade")
    names = ("alpaca", "massive", "yahoo_options")
    if key is not None:
        if key.provider not in names:
            return None, (f"The stored option trades of {symbol} come from '{key.provider}', which Strata cannot download from, so missing "
                          "contract-days cannot be added to them.")
        return S.get_source(key.provider, store), None
    srcs = S.option_bar_sources(store)
    if offline():
        return srcs[0], None  # not asked for its credentials: nothing will be downloaded
    for s in srcs:
        if s.available()[0]:
            return s, None
    return srcs[0], None


def _contracts(store, symbol: str, src, pairs: Iterable[Pair], asked: dict[Pair, int | None] | None = None) -> dict[date, list]:
    """{session: [Contract]} for the pairs, each with the moment it was asked for (`asked`; not recorded when it is not
    named there). A contract already defined in the dataset keeps its stored definition (so that the definition written
    again with the bars is the same one); otherwise it is built from its OCC symbol."""
    from strata.data.providers import sources as S
    pairs = list(pairs)
    key = store.option_dataset(symbol, "trade", src.name)
    defs: dict[str, dict] = {}
    if key is not None:
        want = {o for _, o in pairs}
        cd = store.read_contracts(key)
        if not cd.is_empty():
            defs = {r["occ"]: r for r in cd.filter(pl.col("occ").is_in(list(want))).iter_rows(named=True)}
    made: dict[str, Any] = {}
    out: dict[date, list] = {}
    for d, occ in pairs:
        c = made.get(occ)
        if c is None:
            r = defs.get(occ)
            if r is not None and r.get("expiration") is not None and r.get("strike") is not None and r.get("right"):
                c = S.Contract(occ, r.get("root") or S.parse_occ(occ)[0], r["expiration"], float(r["strike"]), str(r["right"]),
                               multiplier=float(r.get("multiplier") or 100.0), style=r.get("style") or "american", adjusted=bool(r.get("adjusted")),
                               provider_id=r.get("provider_id"), status=r.get("status_at_fetch"), source=r.get("source") or "", first_trade=r.get("first_trade"))
            else:
                c = S.contract_from_occ(occ, source="constructed from the OCC symbol (a stored backtest needed it)")
            made[occ] = c
        out.setdefault(d, []).append(replace(c, asked_ts=(asked or {}).get((d, occ))))
    return out


def estimate(store, symbol: str, pairs: list[Pair], source=None) -> dict:
    """What fetching `pairs` costs: {"pairs", "requests", "est_seconds", "source", "possible", "why_not", ...}. Made from the
    store alone (no request is sent); `possible` is false in offline mode, without credentials, for a paid source, or when
    no pair lies inside the source's window. Pairs outside the window are counted under `outside_window` and not fetched."""
    pairs = sorted(set(pairs))
    out: dict = {"pairs": len(pairs), "requests": 0, "est_seconds": 0, "source": None, "label": None, "possible": False, "why_not": None,
                 "sessions": len({d for d, _ in pairs}), "pairs_to_fetch": 0, "outside_window": 0}
    if not pairs:
        out["why_not"] = "Nothing is missing: every contract-day these trades were held through is stored."
        return out
    src, why = (source, None) if source is not None else choose_source(store, symbol)
    if src is None:
        out["why_not"] = why
        return out
    out["source"], out["label"] = src.name, src.label
    first, last = src.bars_window()
    inside = [p for p in pairs if first <= p[0] <= last]
    out["outside_window"] = len(pairs) - len(inside)
    est = src.estimate(_contracts(store, symbol, src, inside), symbol) if inside else {"requests": 0, "est_seconds": 0, "pairs_to_fetch": 0}
    out.update(requests=int(est["requests"]), est_seconds=int(est["est_seconds"]), pairs_to_fetch=int(est["pairs_to_fetch"]))
    if offline():
        out["why_not"] = OFFLINE_SENTENCE
    elif src.tier not in ("free", "free_key"):
        out["why_not"] = f"{src.label} is a paid provider and is never called by Strata on its own."
    elif not inside:
        out["why_not"] = (f"{src.label} serves option trades from {first} to {last}; none of the {_plural(len(pairs), 'missing contract-day')} "
                          "lies in that window.")
    else:
        ok, msg = src.available()
        if not ok:
            out["why_not"] = f"{src.label}: {msg}."
        else:
            out["possible"] = True
    return out


def what(s: dict, est: dict) -> str:
    """Two plain sentences for a person: what is missing, and what fetching it would take (or why it cannot be fetched now)."""
    n, k = s["pairs_missing"], s["trades_affected"]
    head = (f"Recorded prices are missing for {_plural(n, 'contract-day')} (one option contract on one trading day): "
            f"{_plural(s['contracts'], 'contract')} over {_plural(s['sessions'], 'session')}, which {_plural(k, 'trade')} of this backtest "
            f"{'was' if k == 1 else 'were'} held through.")
    if not est.get("possible"):
        return f"{head} {str(est.get('why_not') or 'No source can serve them now.')}"
    secs = int(est.get("est_seconds") or 0)
    took = f"about {max(1, round(secs / 60))} minute{'s' if round(secs / 60) > 1 else ''}" if secs >= 90 else f"about {max(secs, 1)} seconds"
    return f"{head} Fetching them from {est['label']} takes {_plural(est['requests'], 'request')}, {took}; the plan then runs again."


# ----------------------------------------------------------------------------- 3. the fetch itself
def _clean_report(rep: dict) -> dict:
    """The source's report as JSON-safe data, with anything that looks like a credential removed from its messages."""
    from strata.data.providers.sources import _redact
    out = {}
    for k, v in rep.items():
        if k == "errors":
            v = [_redact(str(e))[:300] for e in v or []]
        elif isinstance(v, dict):
            v = {(kk.isoformat() if isinstance(kk, date) else str(kk)): (vv if isinstance(vv, (int, float, str, bool, type(None))) else str(vv)) for kk, vv in v.items()}
        elif isinstance(v, (date, datetime)):
            v = v.isoformat()
        out[k] = v
    return out


def fill(store, symbol: str, pairs: list[Pair], progress: Callable | None = None, should_cancel: Callable | None = None, source=None,
         asked: dict[Pair, int | None] | None = None) -> dict:
    """Download the option trade bars of `pairs` through the source's own `acquire` and return its report. `asked` says when each
    pair was needed (`moments_asked`); without it that is not recorded.

    Additive only: pairs already in the index are left out before the source is called (and the source skips them again),
    `force` is never passed, and nothing stored is deleted. Refused, with a plain sentence, in offline mode, without
    credentials, and for a paid source."""
    if offline():
        raise FillRefused(OFFLINE_SENTENCE, "offline")
    symbol = symbol.upper()
    src, why = (source, None) if source is not None else choose_source(store, symbol)
    if src is None:
        raise FillRefused(why)
    if src.tier not in ("free", "free_key"):
        raise FillRefused(f"{src.label} is a paid provider and is never called by Strata on its own.")
    ok, msg = src.available()
    if not ok:
        raise FillRefused(f"{src.label}: {msg}.")
    pairs = sorted(set(pairs))
    have = index_pairs(store.option_bar_index(symbol, provider=src.name))
    todo = [p for p in pairs if p not in have]
    if not todo:
        rep = {"source": src.name, "symbol": symbol, "pairs_requested": 0, "pairs_cached": 0, "pairs_ok": 0, "pairs_empty": 0, "pairs_unavailable": 0,
               "pairs_failed": 0, "bars": 0, "requests": 0, "pages": 0, "rejected": {}, "errors": [], "out_of_window": []}
    else:
        rep = src.acquire(symbol, _contracts(store, symbol, src, todo, asked), progress, should_cancel)  # never force: additive only
    rep["pairs_already_stored"] = len(pairs) - len(todo)
    return _clean_report(rep)


# ----------------------------------------------------------------------------- 4. what the index holds
def stored_expirations(store, symbol: str) -> dict:
    """What the symbol's option-bar index holds, by calendar days from the session to the expiration: for each number of
    days, the sessions that hold at least one contract that far out, the distinct contracts and the (session, contract)
    pairs, and the first and last such session. One group-by over the index."""
    idx = store.option_bar_index(symbol.upper())
    if idx.is_empty():
        return {"symbol": symbol.upper(), "first_session": None, "last_session": None, "pairs": 0, "days_to_expiration": []}
    g = (idx.select("date", "occ", (pl.col("expiration") - pl.col("date")).dt.total_days().alias("days"))
         .group_by("days").agg(pl.col("date").n_unique().alias("sessions"), pl.col("occ").n_unique().alias("contracts"), pl.len().alias("pairs"),
                               pl.col("date").min().alias("first"), pl.col("date").max().alias("last")).sort("days"))
    return {"symbol": symbol.upper(), "first_session": idx["date"].min().isoformat(), "last_session": idx["date"].max().isoformat(), "pairs": idx.height,
            "days_to_expiration": [{"days": int(r["days"]), "sessions": int(r["sessions"]), "contracts": int(r["contracts"]), "pairs": int(r["pairs"]),
                                    "first": r["first"].isoformat(), "last": r["last"].isoformat()} for r in g.iter_rows(named=True)]}


# ----------------------------------------------------------------------------- 5. a stored result: check, fetch, run again
def load_record(result_id: str) -> dict:
    """A stored result from the application's folder of results (LookupError when there is none)."""
    from strata.config import get_settings
    from strata.plan.toolkit import ResultStore
    try:
        return ResultStore(get_settings().data_dir / "plan_results").load(result_id)
    except Exception as e:  # noqa: BLE001  (the toolkit's ToolError: not a result id, or no such result)
        if getattr(e, "kind", None) == "not_found":
            raise LookupError(str(getattr(e, "message", None) or e)) from None
        raise


def check_fillable(record: dict, store, index: pl.DataFrame | None = None) -> dict:
    """The record's summary, or FillRefused with a plain sentence when it is not a backtest or has nothing missing."""
    rid = record.get("result_id") or "this result"
    kind = record.get("kind") or (record.get("plan") or {}).get("kind")
    if kind != "backtest":
        raise FillRefused(f"Result {rid} is a {kind or 'record'} and not a backtest: only a backtest's trades need stored option trades, so there is nothing to fetch for it.", "not_backtest")
    s = summary(record, store, index)
    if not s["pairs_missing"]:
        raise FillRefused(f"Nothing is missing for result {rid}: every contract-day its trades were held through is stored.", "nothing_missing")
    return s


def was_missing(record: dict) -> bool:
    """Whether the record says some (session, contract) pairs were not stored when it was calculated (engine 7.1.0 on)."""
    cov = record.get("coverage") if isinstance(record.get("coverage"), dict) else {}
    try:
        return int(cov.get("pairs_missing") or 0) > 0
    except (TypeError, ValueError):
        return False


def run_again_as(result_id: str) -> list[dict]:
    """The stored results that were run again from this one, newest first: [{"result_id", "status", "created"}]. Read from
    the listing entries beside the results (their origin's `run_again_from`); a result is never its own re-run."""
    from strata.config import get_settings
    root = get_settings().data_dir / "plan_results"
    out = []
    for f in root.glob("*.head.json") if root.is_dir() else []:
        try:
            h = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        o = h.get("origin") if isinstance(h, dict) else None
        if isinstance(o, dict) and o.get("run_again_from") == result_id and h.get("result_id") != result_id:
            out.append({"result_id": h.get("result_id"), "status": h.get("status"), "created": str(h.get("created") or "")})
    return sorted(out, key=lambda x: (x["created"], str(x["result_id"])), reverse=True)


def standing(record: dict, store, index: pl.DataFrame | None = None) -> dict:
    """Where a stored backtest stands on the prices its trades need.

    While some are missing: `check_fillable`'s summary, with "stored_since": False. When none is missing any more but some
    were when it was calculated (they were fetched since): the summary with "stored_since": True and "run_again_as", the
    newest result that was run again from it, or None when the plan has not been run again (the re-run failed, or the prices
    arrived another way), in which case running it again is what is left to do. FillRefused when it is not a backtest, or
    never missed anything."""
    try:
        return {**check_fillable(record, store, index), "stored_since": False, "run_again_as": None}
    except FillRefused as e:
        if e.kind != "nothing_missing" or not was_missing(record):
            raise
    again = run_again_as(str(record.get("result_id") or ""))
    return {**summary(record, store, index), "stored_since": True, "run_again_as": again[0] if again else None}


def what_stored(s: dict, result_id: str = "") -> str:
    """One plain sentence for a result whose missing prices have been stored since it was calculated."""
    again = s.get("run_again_as")
    if again:
        how = "its result is withheld again" if again.get("status") != "confirmed" else "it has a result"
        return (f"The prices this result was missing are stored now, and the plan was run again: {how}, under the id "
                f"{again.get('result_id')}.")
    return "The prices this result was missing are stored now, but the plan has not been run again since."


@contextmanager
def one_at_a_time(result_id: str):
    """One fetch per result at a time across processes (the website's job and `strata fill-result`): an advisory lock on a
    small file under <data>/locks, which the operating system releases when the process ends, however it ends. FillRefused
    (kind "busy") when another process holds it."""
    from strata.config import get_settings
    try:
        import fcntl
    except ImportError:  # no advisory locks on this system: the website's own guard is what is left
        yield
        return
    d = get_settings().data_dir / "locks"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"fill-{result_id}.lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise FillRefused(f"The missing prices of result {result_id} are already being fetched by another job. Wait for it to finish.", "busy") from None
        yield  # closing the file releases the lock


def rerun(record: dict, store) -> dict:
    """Run the stored plan again with the stored question, the way the website runs a backtest (`/api/plan/run`). The new
    result names this one in its origin (`run_again_from`), so each one's page leads to the other."""
    from strata.ai.toolagent import toolkit
    kit = toolkit(store)
    by = getattr(kit, "made_by", None)  # a person's button on a page started this, not the website's assistant (users r2 A9)
    with (by("page") if by else contextlib.nullcontext()):
        return kit.run_again(record)


def run_job(payload: dict, progress: Callable | None = None, should_cancel: Callable | None = None, store=None) -> dict:
    """Fetch what a stored result is missing, then run its plan again. Returns {"fetched", "result_id", "status", ...}."""
    from strata.data.providers.sources import Cancelled
    from strata.data.store import MarketStore
    progress = progress or (lambda f, m="": None)
    store = store or MarketStore()
    rid = str(payload["result_id"])
    rec = load_record(rid)
    with one_at_a_time(rid):
        s = standing(rec, store)
        if s["stored_since"]:
            # nothing is left to fetch: the prices arrived earlier (a fetch whose re-run failed, or another download)
            if s["run_again_as"]:
                raise FillRefused(f"Result {rid} was already run again as {s['run_again_as']['result_id']} after its missing prices were stored.", "run_again")
            out = {"fetched": {}, "pairs_missing_before": 0, "pairs_missing_after": 0, "result_id": None}
        else:
            pairs = [(_day(d), o) for d, o in s["missing"]]
            progress(0.0, f"fetching the prices of {_plural(len(pairs), 'contract-day')}")
            rep = fill(store, s["symbol"], pairs, lambda f, m="": progress(0.8 * f, m), should_cancel, asked=moments_asked(rec))
            left = len(missing_pairs(rec, store))
            out = {"fetched": rep, "pairs_missing_before": s["pairs_missing"], "pairs_missing_after": left, "result_id": None}
            if should_cancel and should_cancel():
                raise Cancelled()
            if not (rep.get("pairs_ok", 0) + rep.get("pairs_empty", 0)):
                return {**out, "status": "not_run", "message": "No contract-day was added to the store, so the plan was not run again."}
        progress(0.85, "running the plan again")
        r = rerun(rec, store)
        err = r.get("error") if isinstance(r, dict) else None
        if isinstance(err, dict):
            return {**out, "status": "error", "message": "The plan could not be run again: " + str(err.get("message") or "the run failed")[:600]}
        progress(1.0, "done")
        return {**out, "result_id": r.get("result_id"), "status": r.get("status")}
