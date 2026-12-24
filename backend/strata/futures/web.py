"""V13: what the futures pages need, worked out from the futures store and from stored futures results.

The page routes (strata/api/futures_api.py) call these. Nothing here calculates a result: a study or a backtest is run by the
toolkit (strata.futures.tools). This module reads what is stored, says it in words, and regroups stored trades (by the session and
the weekday they were entered in) so a page does not have to.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from strata.data.store import DatasetKey
from strata.futures import changed, sides, specs
from strata.futures import types as T
from strata.futures import words as FW
from strata.futures.run import SHORT_HISTORY_DATES

NYZ = ZoneInfo("America/New_York")
PTZ = ZoneInfo("America/Los_Angeles")  # F-156: a west-coast trader's own clock beside the exchange's and New York's
EXCHANGE_ZONE = {"CME": "America/Chicago", "CBOT": "America/Chicago", "NYMEX": "America/Chicago", "COMEX": "America/Chicago"}
SAMPLE_DIR = ("imports", "futures_sample")
PENDING_DIR = ("imports", "pending")
# trade dates under which a result is a short sample: the same threshold as the notes of strata.futures.run (about a year; F7)
SHORT_HISTORY = SHORT_HISTORY_DATES
IMPORT_SUFFIXES = (".csv", ".parquet", ".txt")
TOKEN = re.compile(r"^[0-9a-f]{32}$")

# what the sample is; which instruments it holds is read from its files (sample_state), never written here
SAMPLE_WORDS = ("A sample collected once, on 2026-12-11, from CNBC's chart data (delay unknown). Strata never fetches CNBC bars: its terms "
                "restrict automated collection, so these files are all there is. It holds {roots}{btc}. Deeper history is bars you buy or export yourself and import below.")
_SAMPLE_FILE = re.compile(r"^(?P<root>[A-Z0-9]+?)(?:[FGHJKMNQUVXZ]\d{2})?_(?:cnbc_front_)?(?P<res>\d+[mhd])_")


class WebError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _data_dir() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir


def _fs():
    from strata.data.store import MarketStore
    from strata.futures.store import FuturesStore
    return FuturesStore(MarketStore())


# ------------------------------------------------------------------ the /futures page
def instruments() -> list[dict]:
    out = []
    for root, s in specs.all_specs().items():
        if s.asset_class != "future":
            continue
        out.append({"root": root, "name": s.name, "exchange": s.exchange, "exchange_zone": EXCHANGE_ZONE.get(s.exchange, "America/Chicago"),
                    "index": s.index, "point_value": s.multiplier, "tick_size": s.tick_size, "tick_value": s.tick_value, "months": s.months,
                    "mini": s.mini, "commission_assumed_per_side": s.commission_per_side, "last_trade_ny": s.last_trade_ny, "source": s.source})
    return out


def session_defs() -> list[dict]:
    return [{"key": k, "start": v[0], "start_zone": v[1], "end": v[2], "end_zone": v[3], "words": v[4]} for k, v in T.SESSION_DEFS.items()]


def sample_state() -> dict:
    folder = _data_dir().joinpath(*SAMPLE_DIR)
    files = sorted(p.name for p in folder.glob("*.parquet")) if folder.is_dir() else []
    # F-157: the roots are read from every file name (MYMZ26_1m_cnbc.parquet included), not only from the "_front_" files
    intraday, daily = set(), set()
    for f in files:
        if f.startswith("BTC-"):
            continue
        m = _SAMPLE_FILE.match(f)
        if m:
            (daily if m.group("res").endswith("d") else intraday).add(m.group("root"))
    btc_src = sorted({f.rsplit("_", 1)[-1].split(".")[0].capitalize() for f in files if f.startswith("BTC-")})
    btc = bool(btc_src)
    roots = sorted(intraday | daily) + (["BTC-USD"] if btc else [])
    held = (f"intraday bars of {', '.join(sorted(intraday))}" if intraday else "no intraday futures bars") + (
        f", daily bars of {', '.join(sorted(daily))}" if daily else "")
    return {"folder": str(folder), "present": bool(files), "files": len(files), "words": SAMPLE_WORDS.format(roots=held, btc=f", and BTC-USD bars from {' and '.join(btc_src)}'s public API" if btc else ""),
            "roots": roots, "intraday_roots": sorted(intraday),
            "how": "Loading writes these bars into the futures part of the market store, as their own datasets. It adds; it changes no other data."}


_quality_cache: dict = {}


def series_with_quality(fs) -> list[dict]:
    """Every stored futures or spot series, with its quality report in words (cached on the store's mark: a report reads the bars)."""
    from strata.futures import quality, tools
    mark = tools.mark(fs)
    if _quality_cache.get("mark") == mark and _quality_cache.get("root") == str(fs.m.root):
        return _quality_cache["rows"]
    rows = fs.series()
    keys = {k.id: k for k in fs.keys()}
    for r in rows:
        d = fs.m.descriptor(keys[r["dataset"]]) if r["dataset"] in keys else {}
        r["delayed"], r["license"] = d.get("delayed"), d.get("license")
        r["front_from"] = None
        if r["kind"] == "contract":
            try:
                ff, _ = specs.front_span(specs.get(r["root"]), r["series_id"])
                r["front_from"] = str(ff) if ff else None
            except Exception:  # noqa: BLE001 - a contract whose front span cannot be worked out is shown without it
                pass
        r["front_trade_dates"] = None
        try:
            k = keys[r["dataset"]]
            ref = T.SeriesRef(k.provider, k.symbol)
            frame, info = fs.load(ref, k.res)
            rolls = fs.rolls(ref, k.res) if info.kind == "provider_continuous" else None
            rep = quality.report(frame, info, specs.get(info.root, fs.m), rolls=rolls)
            if r["front_from"] and frame.height:
                from datetime import date as _date
                ff = _date.fromisoformat(r["front_from"])
                r["front_trade_dates"] = int(frame.filter(frame["trade_date"] >= ff)["trade_date"].n_unique())
            r["warnings"] = rep.get("warnings") or []
            r["usable_for"] = rep.get("usable_for") or []
            r["short_sessions"] = len(rep.get("short_sessions") or [])
        except Exception as e:  # noqa: BLE001 - a report that fails is said, not hidden
            r["warnings"], r["usable_for"], r["short_sessions"] = [f"the quality report could not be made: {e}"], [], None
    _quality_cache.update({"mark": mark, "root": str(fs.m.root), "rows": rows})
    return rows


_reads: dict[str, tuple] = {}  # store -> (its mark, the instruments known, what plans read): choosing for every contract and bar size takes a tenth of a second


def plans_read(fs) -> list[dict]:
    """For every futures contract that a study or backtest can be asked about, the series it reads when the plan names none, with the bar sizes
    it reads it for and its trade dates: what the page offers is then what a plan gets. More than one row where another bar size reads another series.
    `start_needed`: every bar is from before its contract became the front month, so a plan reads them only when it names its first trade date."""
    from strata.futures.plan import BAR_MINUTES
    from strata.futures.tools import mark
    now, hit = (mark(fs), specs.all_specs(fs.m)), _reads.get(str(fs.m.root))
    if hit is not None and hit[:2] == now:
        return hit[2]
    held: dict[str, set[int]] = {}
    for k in fs.keys():
        p = specs.parse_series(k.symbol)
        if k.res != "1d" and p["kind"] in ("contract", "provider_continuous"):
            held.setdefault(p["root"], set()).add(T.BAR_SIZES[k.res] // 60)
    out = []
    for root, s in sorted(now[1].items()):
        sizes = held.get(root) or held.get(s.mini) if s.asset_class == "future" else None
        found: dict[tuple, dict] = {}
        for n in BAR_MINUTES if sizes else ():
            if any(n % size == 0 for size in sizes):
                got = fs.choose(root, None, n)
                dates = got["dates"] or got["stored_dates"]
                row = found.setdefault((got["provider"], got["id"], got["res"]), {
                    "root": root, "series_id": got["id"], "provider": got["provider"], "res": got["res"], "kind": got["kind"], "priced_from": got["priced_from"], "contracts": got["contracts"],
                    "bar_minutes": [], "trade_dates": len(dates), "first": str(dates[0]), "last": str(dates[-1]), "start_needed": not got["dates"], "why": got["why"], "left_out": got["left_out"]})
                row["bar_minutes"].append(n)
        out += found.values()
    _reads[str(fs.m.root)] = (*now, out)
    return out


def overview() -> dict:
    fs = _fs()
    # intraday dated contracts first (what a plan uses), then the daily series, then spot; by root and bar size inside each
    order = {"contract": 0, "provider_continuous": 1, "spot": 3}
    rows = sorted(series_with_quality(fs), key=lambda r: (r["res"] == "1d" and r["kind"] != "spot", order.get(r["kind"], 2), r["root"] or "",
                                                         T.BAR_SIZES.get(r["res"], 0), r["series_id"], r["provider"]))
    intraday = [r for r in rows if r["res"] != "1d" and r["kind"] in ("contract", "provider_continuous")]
    for r in rows:
        r["usable"] = _usable_words(r)
    can, cannot, reads = [], [], plans_read(fs)
    front = [r for r in reads if not r["start_needed"]]
    longest = max((r["trade_dates"] for r in front), default=0)
    if reads:
        best = max(front or reads, key=lambda r: (r["trade_dates"], r["priced_from"] is None))
        joined = f" joined from {' and '.join(best['contracts'])}," if best["kind"] == "built_continuous" else ""
        over = ("over the trade dates of their stored intraday bars, a dated contract from the date it becomes the front month" if front else
                "when the question names its first trade date, because every stored bar is from before its contract became the front month")
        can.append(f"intraday studies and bar-based backtests of {', '.join(sorted({r['root'] for r in intraday}))} {over} "
                   f"(the longest: {best['series_id']},{joined} {best['trade_dates']} trade dates from {best['first']} to {best['last']})")
        if front and longest < SHORT_HISTORY:
            can.append(f"a first look only: the longest stored front-month history is {longest} trade dates, and a result over fewer than "
                       f"{SHORT_HISTORY} trade dates (about a year) is marked short history")
    if not intraday:
        cannot.append("multi-year intraday history, or any intraday question yet: no intraday bars of a futures contract are stored "
                      "(load the sample or import bars below)")
    elif longest < SHORT_HISTORY:
        # computed from the store: an import of years of bars removes this line by itself
        cannot.append(f"multi-year intraday history across market regimes: the longest stored intraday front-month history is {longest} trade dates; "
                      "deeper history is bars you buy or export yourself and import here")
    if micro := _micro_words(intraday):
        cannot.append(micro)
    if any(r["res"] == "1d" for r in rows):
        # F-146: futures studies and backtests look inside a trade date and refuse daily bars (strata.futures.studies, plan.py)
        cannot.append("studies or backtests on the daily series: they are stored and listed, but futures studies and backtests look inside "
                      "a trade date and refuse daily bars")
    cannot.append("tick data, order books, queue position or market impact: fills are bar-based")
    if rows and all(r["provider"] in ("cnbc", "coinbase", "import") for r in rows):
        cannot.append("a check of these bars against the exchange's own: Strata stores the provider and its stated delay (CNBC's is unknown) "
                      "and holds no exchange data to compare them with")
    own = {r["root"] for r in intraday}
    insts = [{**i, "priced_from": i["mini"] if i["mini"] and i["root"] not in own else None, "own_bars_stored": i["root"] in own}
             for i in instruments()]
    return {"instruments": insts, "sessions": session_defs(), "series": rows, "sample": sample_state(), "loaded": bool(rows),
            "can": can, "cannot": cannot, "plans_read": reads, "short_history_dates": SHORT_HISTORY, "longest_front_trade_dates": longest,
            "now_utc": datetime.now(timezone.utc).strftime(T.ISO_FORMAT)}


def _usable_words(r: dict) -> str:
    """Whether a question can use this stored series, in one line (F-163)."""
    if r["res"] == "1d":
        return "No: futures studies and backtests refuse daily bars."
    if r["kind"] == "contract":
        if r.get("front_from") and r.get("front_trade_dates") == 0:
            return "Not yet as the front month: none of its bars fall on or after the date it becomes the front contract."
        return (f"Yes: {r['front_trade_dates']} front-month trade dates." if r.get("front_trade_dates") is not None
                else "Yes, as a dated contract.")
    if r["kind"] == "spot":
        return "Only beside a futures contract, in a study of how the two move together."
    # store.choose: two or more stored dated contracts of the root are read (rolled by the plan's rule) before any other series
    return "Yes, intraday bars; a plan reads two or more stored dated contracts of the same root first, when they exist."


def _micro_words(intraday: list[dict]) -> str | None:
    """Which micro contracts have intraday bars of their own in the store and which are priced from their mini's (F-147: the page
    said every micro is priced from its mini while MYM's own bars were stored, and a plan for MYM reads them)."""
    own = {r["root"] for r in intraday}
    micros = sorted((root, s.mini) for root, s in specs.all_specs().items() if s.asset_class == "future" and s.mini)
    priced = [f"{m} (from {mini})" for m, mini in micros if m not in own]
    mine = [m for m, _ in micros if m in own]
    if not priced:
        return None
    out = (f"the own bars of {', '.join(m for m, mini in micros if m not in own)}: none are stored, so a plan prices "
           f"{'it' if len(priced) == 1 else 'them'} from the larger contract's bars ({', '.join(priced)}), scaled by the point value")
    if mine:
        out += f"; {', '.join(mine)} {'has' if len(mine) == 1 else 'have'} bars of {'its' if len(mine) == 1 else 'their'} own stored, and a plan uses those"
    return out


def load_sample(confirm: bool) -> dict:
    if confirm is not True:
        raise WebError(400, "Nothing was loaded: loading the sample needs an explicit confirmation ({\"confirm\": true}).")
    folder = _data_dir().joinpath(*SAMPLE_DIR)
    if not folder.is_dir() or not any(folder.glob("*.parquet")):
        raise WebError(404, f"There is no sample to load: {folder} holds no Parquet files.")
    from strata.futures import providers
    fs = _fs()
    before = {k.id for k in fs.keys()}
    files = len(list(folder.glob("*.parquet")))
    keys = providers.ingest_scout_files(fs, folder)
    ids = sorted({k.id for k in keys})
    # F-157: say what was loaded, from the datasets written (the roots of their series ids), not from the promise
    roots = sorted({specs.parse_series(k.symbol)["root"] for k in keys if _parses(k.symbol)})
    out = {"datasets_written": len(ids), "roots": roots, "new": len([i for i in ids if i not in before]), "updated": len([i for i in ids if i in before]),
           "datasets": ids}
    out.update(_files_words(files, keys))
    return out


def _files_words(files: int, keys: list) -> dict:
    """How the files of the sample became datasets (V13 final walk: "Load 50 files" was answered by "47 datasets written" and no word
    on the other three). A dataset written from more than one file is named with its bar size; a file that was not read is counted.
    The later file's bars are merged into the dataset (the last copy of a bar wins), so nothing is stored twice."""
    from collections import Counter
    n = Counter(k.id for k in keys)
    by_id = {k.id: k for k in keys}
    repeated = [{"dataset": i, "symbol": by_id[i].symbol, "res": by_id[i].res, "files": c} for i, c in sorted(n.items()) if c > 1]
    skipped = max(0, files - len(keys))
    parts = []
    if repeated:
        extra = sum(r["files"] - 1 for r in repeated)
        named = ", ".join(f"{r['symbol']} at {r['res']}" for r in repeated)
        parts.append(f"{files} files were read into {len(n)} datasets: {extra} of the files {'holds' if extra == 1 else 'hold'} bars of a dataset another file also holds "
                     f"({named}), and their bars were merged into that one dataset.")
    if skipped:
        parts.append(f"{skipped} file{'s' if skipped != 1 else ''} of the folder {'were' if skipped != 1 else 'was'} not recognised as part of the sample and not loaded.")
    return {"files": files, "files_loaded": len(keys), "files_skipped": skipped, "repeated": repeated, "files_note": " ".join(parts) or None}


def _parses(series_id: str) -> bool:
    try:
        specs.parse_series(series_id)
        return True
    except Exception:  # noqa: BLE001 - a dataset whose symbol is not a series id is counted, not named
        return False


# ------------------------------------------------------------------ importing a file: preview, then commit
def _pending() -> Path:
    p = _data_dir().joinpath(*PENDING_DIR)
    p.mkdir(parents=True, exist_ok=True)
    # a preview the user never stored is kept a day (so "Store these bars" still works after a pause), then removed
    import time
    for f in p.iterdir():
        try:
            if f.is_file() and time.time() - f.stat().st_mtime > 86400:
                f.unlink()
        except OSError:
            pass
    return p


def _import_args(a: dict) -> dict:
    kind = a.get("kind") or "contract"
    out = {"root": str(a.get("root") or "").strip().upper(), "kind": kind, "contract": (a.get("contract") or None),
           "tz": a.get("tz") or "UTC", "stamp": a.get("stamp") or "start", "res": a.get("res") or None, "label": a.get("label") or None}
    if out["kind"] == "provider_continuous" and not out["label"]:
        # F-154/F-162: an imported continuous file gets an id of its own (ES.c.import), never the same id as a provider's ES.c
        out["label"] = "import"
    if not out["root"]:
        raise WebError(422, "Say which instrument the file holds (its root, such as NQ or ES).")
    try:
        specs.get(out["root"])
    except KeyError as e:
        raise WebError(422, str(e).strip("'\""))
    try:
        ZoneInfo(out["tz"])
    except Exception:  # noqa: BLE001
        raise WebError(422, f"{out['tz']!r} is not a time zone name such as America/Chicago or UTC.")
    return out


def preview_import(filename: str, data: bytes, args: dict) -> dict:
    """Read the file into a throwaway store and return what was found in it and exactly what storing it would do; the user's store is not
    touched. The file is kept under imports/pending with a token so that `commit_import` stores exactly what was previewed."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in IMPORT_SUFFIXES:
        raise WebError(422, f"Strata reads CSV or Parquet files; {filename!r} is neither.")
    if not data:
        raise WebError(422, "The file is empty.")
    a = _import_args(args)
    token = uuid.uuid4().hex
    path = _pending() / f"{token}{suffix}"
    path.write_bytes(data)
    (path.parent / f"{token}.json").write_text(json.dumps({"filename": filename, "args": a}))
    from strata.futures import importers
    try:
        got, incoming = importers.tried(str(path), **a, name=filename)
    except Exception as e:  # noqa: BLE001 - every refusal of the reader is said in its own words
        path.unlink(missing_ok=True)
        (path.parent / f"{token}.json").unlink(missing_ok=True)
        raise WebError(422, f"The file could not be read: {e}")
    fs, key = _fs(), DatasetKey.parse(got["dataset"])
    state = fs.state(key)
    existing = importers.merge(fs, got["dataset"], incoming)
    for kind, n, words in importers.other_prices(fs, got["dataset"], incoming):
        got["quality"]["findings"].insert(0, {"kind": kind, "count": n, "words": words})
        got["quality"]["warnings"].insert(0, words)
    # S2-3: what this preview says storing would do goes with the token, with the state of the stored bars it was said of, so that the commit never
    # replaces more than was said, nor other prices than was said
    (path.parent / f"{token}.json").write_text(json.dumps({"filename": filename, "args": a, "dataset": got["dataset"], "file_bars": incoming.height,
                                                           "replaced_bars": existing["replaced_bars"] if existing else 0, "state": state,
                                                           **{k: existing[k] if existing else None for k in ("other_prices", "other_prices_id")}}))
    return {"token": token, "filename": filename, "args": a, "bars": got["bars"], "first": got["first"], "last": got["last"], "clock": got["clock"],
            "quality": got["quality"], "dataset": got["dataset"], "existing": existing, "will_store": importers.merge_words(existing, key.symbol, key.res, got["bars"]),
            "committed": False}


_storing = threading.Lock()  # two files stored at the same moment are stored one after the other, each against what the one before left


def commit_import(token: str, replace: bool = False) -> dict:
    """Store a previewed file. Where a series of that name is stored the import merges into it, and the file's bars take the place of the stored ones
    at the same times. That cannot be undone, so it needs `replace` (the page asks in words first) and is refused with 409 otherwise; and it is
    refused with 409 whatever `replace` says when it would now replace more bars than the preview said, or other prices than it said (S2-3)."""
    if not isinstance(token, str) or not TOKEN.match(token):
        raise WebError(422, "That is not a preview token: preview the file first.")
    pend = _pending()
    meta_p = pend / f"{token}.json"
    with _storing:
        files = [p for p in pend.glob(f"{token}.*") if p.suffix != ".json"]
        if not meta_p.exists() or not files:
            raise WebError(404, "That preview is no longer waiting: preview the file again.")
        meta = json.loads(meta_p.read_text())
        if not meta.get("dataset") or meta.get("replaced_bars") is None:
            # a preview of an earlier version of Strata did not keep what it said it would replace
            raise WebError(409, "Nothing was stored. That preview was made before Strata kept what an import replaces. Read the file again.")
        from strata.futures import importers
        fs, said = _fs(), int(meta["replaced_bars"])
        ex, n = importers.merge(fs, meta["dataset"]), said
        if ex is not None and fs.state(DatasetKey.parse(meta["dataset"])) != meta["state"]:
            ex = importers.merge(fs, meta["dataset"], importers.tried(str(files[0]), **meta["args"])[1])
            n = ex["replaced_bars"]
        if ex is not None and n > said:
            raise WebError(409, f"Nothing was stored. {ex['series_id']} ({ex['res']}) is already stored, and it changed after this file was read: storing the file would now replace {n:,} "
                                f"of its bars, and you were told of {said or 'none'}. Read the file again to see what it would replace.")
        others, told = (ex or {}).get("other_prices") or 0, meta.get("other_prices") or 0
        if others and ex["other_prices_id"] != meta.get("other_prices_id"):
            which = f"they are not the {told:,} you were told of" if told == others else f"you were told of {told or 'none'}"
            raise WebError(409, f"Nothing was stored. {ex['series_id']} ({ex['res']}) is already stored, and it changed after this file was read: storing the file would now replace "
                                f"{others:,} of its bars with others at other prices, and {which}. Read the file again to see what it would replace.")
        if ex is not None and n and not replace:
            raise WebError(409, "Nothing was stored. " + importers.merge_words(ex, ex["series_id"], ex["res"], 0) + " Confirm that the stored bars may be replaced.")
        try:
            got = importers.import_file(fs, str(files[0]), **meta["args"], name=meta.get("filename"))
        except Exception as e:  # noqa: BLE001
            raise WebError(422, f"The file could not be stored: {e}")
        files[0].unlink(missing_ok=True)
        meta_p.unlink(missing_ok=True)
    merged = None
    if ex is not None:
        now = _fs()._read_stored(DatasetKey.parse(got["dataset"])).height
        n_file = int(meta.get("file_bars") or 0)
        # write_bars keeps one bar per time, the file's where both have one: what was replaced is what the file brought but did not add
        merged = {"stored_before": ex["stored_bars"], "bars_now": now, "added_bars": now - ex["stored_bars"],
                  "replaced_bars": n_file - (now - ex["stored_bars"]), "previous_source_file": ex.get("source_file")}
    return {"dataset": got["dataset"], "bars": got["bars"], "first": got["first"], "last": got["last"], "quality": got["quality"], "committed": True,
            "merged": merged}


# ------------------------------------------------------------------ one stored futures result, for its page
def _file(rid: str) -> Path:
    from strata.plan.library import results_dir
    return results_dir() / f"{rid}.json"


def _record(rid: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{12}", rid or ""):
        raise WebError(404, f"{rid!r} is not a result id.")
    p = _file(rid)
    if not p.exists():
        raise WebError(404, f"There is no stored result {rid}.")
    rec = json.loads(p.read_text())
    if rec.get("asset_class") != "future":
        raise WebError(404, f"Result {rid} is not a futures result.")
    return rec


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _clock(ts: str | None, zone: ZoneInfo) -> str | None:
    d = _parse(ts)
    return d.astimezone(zone).strftime("%Y-%m-%d %H:%M") if d else None


def session_of(ts: str | None) -> str:
    """The named session a moment falls in, first match in the order Asia, London, New York morning, New York afternoon; else other.
    (London and Asia do not overlap New York's; the order only matters at a shared edge.)"""
    d = _parse(ts)
    if d is None:
        return "other"
    for key in ("asia", "london", "ny_morning", "ny_afternoon"):
        s, sz, e, ez, _ = T.SESSION_DEFS[key]
        loc = d.astimezone(ZoneInfo(sz))
        hm = loc.strftime("%H:%M")
        if sz == ez and s <= hm < e:
            return key
    return "other"


def _group(trades: list[dict], key) -> list[dict]:
    out: dict = {}
    for t in trades:
        g = out.setdefault(key(t), {"trades": 0, "winners": 0, "net_pnl": 0.0, "costs": 0.0})
        g["trades"] += 1
        g["winners"] += 1 if t["pnl"] > 0 else 0
        g["net_pnl"] += t["pnl"]
        g["costs"] += t.get("costs") or 0.0
    return [{"group": k, **v, "net_pnl": round(v["net_pnl"], 2), "costs": round(v["costs"], 2),
             "win_rate_percent": 100.0 * v["winners"] / v["trades"] if v["trades"] else None} for k, v in out.items()]


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
SESSION_ORDER = ["asia", "london", "ny_morning", "ny_afternoon", "other"]


def _trade_row(t: dict, spec, ex: ZoneInfo) -> dict:
    tick = spec.tick_size if spec else None
    pts = t.get("points")
    if pts is None and t.get("entry_price") is not None and t.get("exit_price") is not None:
        pts = (t["exit_price"] - t["entry_price"]) * (1 if t.get("side") == "long" else -1)
    # A7: the engine's gross is at the fill prices, which already hold the slippage (engine.py fill(): price - side * slip * tick), and
    # its pnl is gross less commission. "Before costs" on the page is at the market's prices, so slippage is added back once here and the
    # rows before costs - commission - slippage = after costs add up (the page subtracted the slippage a second time).
    gross, slip = t.get("gross"), t.get("slippage") or 0.0
    before = round(gross + slip, 2) if gross is not None else None
    entered = t.get("entry_trade_date") or t["trade_date"]  # trade_date is the exit's: a trade held overnight was entered on another weekday (FU21)
    return {"id": t["id"], "trade_date": t["trade_date"], "before_costs": before, "contract": t.get("contract") or t.get("series"), "side": t.get("side"),
            "contracts": t.get("contracts"), "entry_exchange": _clock(t.get("entry_time"), ex), "exit_exchange": _clock(t.get("exit_time"), ex),
            "entry_ny": _clock(t.get("entry_time"), NYZ), "exit_ny": _clock(t.get("exit_time"), NYZ),
            "entry_pacific": _clock(t.get("entry_time"), PTZ), "exit_pacific": _clock(t.get("exit_time"), PTZ), "entry_time": t.get("entry_time"),
            "exit_time": t.get("exit_time"), "entry_price": t.get("entry_price"), "exit_price": t.get("exit_price"),
            "stop_price": t.get("stop_price"), "target_prices": t.get("target_prices") or [], "points": pts,
            "ticks": round(pts / tick, 4) if pts is not None and tick else None, "pnl": t["pnl"], "gross": t.get("gross"), "costs": t.get("costs"),
            "commission": t.get("commission"), "slippage": t.get("slippage"), "mfe": t.get("mfe"), "mae": t.get("mae"),
            "exit_reason": t.get("exit_reason"), "entry_reason": t.get("entry_reason"), "ambiguous": bool(t.get("ambiguous")),
            "linked_to": t.get("linked_to"), "minutes": t.get("minutes"), "session": session_of(t.get("entry_time")), "entry_trade_date": entered,
            "weekday": WEEKDAYS[datetime.fromisoformat(entered).weekday()],
            **({"parts": parts} if len(parts := _parts(t)) > 1 else {})}


def _parts(t: dict) -> list[dict]:
    """The parts a trade was closed in, those at one price in one bar as one: the exit price of a trade closed at two targets is an average nobody was paid."""
    out: list[dict] = []
    for f in (t.get("fills") or [])[1:]:
        if f.get("reason") == "add":
            continue
        if out and (out[-1]["reason"], out[-1]["price"], out[-1]["time"]) == (f["reason"], f["price"], f["time"]):
            out[-1]["contracts"] += f["contracts"]
        else:
            out.append({"reason": f["reason"], "price": f["price"], "contracts": f["contracts"], "time": f["time"], "ny": _clock(f["time"], NYZ)})
    return out


def _flat_due(t: dict, flat_at: dict, end: datetime, bar_s: int) -> datetime:
    """The moment a trade's flat_at was for: the first flat_at time after its entry, as the engine takes it (time_exit: the first trade
    date, from the entry's, whose last bar ending at or before the flat moment is the entry bar or later). The record's trade_date is
    the trade date of the exit bar, which for an exit named flat_at is the date whose flat moment closed it, so it is used when present
    (it also knows weekends and holidays). Without it, the first weekday trade date from the entry's whose flat moment leaves room for
    the entry bar. Not the calendar day of the exit (R2-5: entered 18:05 New York, flat 09:30, bars ending 23:30 the same evening
    gave a due time in that evening's morning, before the end, and the cut trade kept "flat_at")."""
    from datetime import date, timedelta
    from strata.futures import sessions
    mom = T.Moment(clock=":".join(str(flat_at["clock"]).split(":")[:2]), zone=flat_at.get("zone") or "America/New_York")
    if t.get("trade_date"):
        return sessions.resolve(mom, date.fromisoformat(str(t["trade_date"])[:10]))
    if t.get("entry_time"):
        entry = _parse(t["entry_time"])
        d = sessions.trade_date_of(entry)
        for _ in range(14):
            if d.weekday() < 5:  # trade dates run Monday to Friday (Sunday evening's bars belong to Monday)
                due = sessions.resolve(mom, d)
                if due >= entry + timedelta(seconds=bar_s):
                    return due
            d += timedelta(days=1)
    # neither time is in the record: the flat time on the exit's own calendar day in the plan's zone, as before
    z = ZoneInfo(mom.zone)
    hh, mm = (int(x) for x in mom.clock.split(":"))
    return end.astimezone(z).replace(hour=hh, minute=mm, second=0, microsecond=0)


def _cut_by_data_end(raw: list[dict], plan: dict) -> set:
    """The ids of trades a record names flat_at or max_minutes that were in fact cut by the end of the stored data: the run's last exit,
    more than one bar before the moment the plan set. Records made before engine rule 9 (V13 fix 3) carry the planned reason there
    (users r1: "closed at 09:30" on a trade that ended at 07:05 New York, when the bars stopped). Read from the record's own times and
    plan, never recalculated; the engine names such exits end_of_data since fix 3."""
    if not raw:
        return set()
    last = max((t.get("exit_time") or "") for t in raw)
    bar_s = 60 * max(1, int(plan.get("bar_minutes") or 1))
    ex = plan.get("exits") or {}
    out = set()
    for t in raw:
        if t.get("exit_time") != last or t.get("exit_reason") not in ("flat_at", "max_minutes"):
            continue
        end = _parse(last)
        due = None
        if t["exit_reason"] == "flat_at" and isinstance(ex.get("flat_at"), dict) and ex["flat_at"].get("clock"):
            due = _flat_due(t, ex["flat_at"], end, bar_s)
        elif t["exit_reason"] == "max_minutes" and ex.get("max_minutes") is not None and t.get("entry_time"):
            from datetime import timedelta
            due = _parse(t["entry_time"]) + timedelta(minutes=float(ex["max_minutes"]))
        if due is not None and (due - end).total_seconds() > bar_s:
            out.add(t.get("id"))
    return out


_DISTANCE_PATHS = {"futures_backtest": (("exits", "stop"), ("exits", "trail", "distance")),
                   "futures_study": (("measure", "target"), ("measure", "stop"), ("measure", "continuation"), ("measure", "reversal"))}


def distance_dollars(plan: dict | None) -> list[dict]:
    """Users r2 B5: the dollar value of each distance of a stored plan, a contract, for the plan's contract and its mini or micro
    partner ("10 points (40 ticks) = $500 a contract on ES, $50 on MES"). Read from the plan and the contract specifications; nothing
    is calculated from prices. A distance in percent or ATR has no fixed dollar value (it depends on each entry) and is said so."""
    if not isinstance(plan, dict):
        return []
    try:
        spec = specs.get(str(plan.get("symbol") or ""))
    except KeyError:
        return []
    roots = [spec.root] + ([spec.mini] if spec.mini else [r for r, x in specs.all_specs().items() if x.asset_class == "future" and x.mini == spec.root])
    named = [specs.get(r) for r in roots]
    found: list[tuple[str, dict]] = []
    for path in _DISTANCE_PATHS.get(str(plan.get("kind")), ()):
        node = plan
        for k in path:
            node = node.get(k) if isinstance(node, dict) else None
        if isinstance(node, dict):
            found.append((".".join(path), node))
    targets = (plan.get("exits") or {}).get("targets") if plan.get("kind") == "futures_backtest" else None
    for i, t in enumerate(targets or []):
        if isinstance(t, dict) and isinstance(t.get("distance"), dict):
            found.append((f"exits.targets[{i}].distance", t["distance"]))
    label = {"exits.stop": "the stop", "exits.trail.distance": "the trailing stop", "measure.target": "the target", "measure.stop": "the stop",
             "measure.continuation": "the continuation distance", "measure.reversal": "the reversal distance"}
    out = []
    for where, d in found:
        name = label.get(where) or (f"target {int(where.split('[')[1].split(']')[0]) + 1}" if len(targets or []) > 1 else "the target")
        pts = d.get("points") if isinstance(d.get("points"), (int, float)) else (d["ticks"] * spec.tick_size if isinstance(d.get("ticks"), int) else None)
        if pts is None:
            kind = "percent of the entry price" if d.get("percent") is not None else "multiple of the average true range"
            out.append({"part": where, "label": name, "points": None, "per_contract": [],
                        "words": f"{name.capitalize()} is a {kind}, so its dollar value differs from entry to entry"})
            continue
        per = [{"root": x.root, "dollars": round(pts * x.multiplier, 2)} for x in named]
        ticks = pts / spec.tick_size
        tick_words = f" ({ticks:,.0f} ticks)" if abs(ticks - round(ticks)) < 1e-9 else ""
        money = ", ".join(f"${p['dollars']:,.2f}".replace(".00", "") + (" a contract" if i == 0 else "") + f" on {p['root']}" for i, p in enumerate(per))
        out.append({"part": where, "label": name, "points": pts, "per_contract": per, "words": f"{name.capitalize()}: {pts:g} points{tick_words} = {money}"})
    return out


def result_page(rid: str) -> dict:
    rec = _record(rid)
    head = {k: rec.get(k) for k in ("result_id", "kind", "status", "symbol", "question", "created", "headline", "reading", "parts", "assumptions",
                                    "conventions", "series", "period", "check", "notes", "plan", "engine_version", "quality", "finer", "sizing")}
    head["intervals"] = (rec.get("intervals") or {}) if rec.get("status") != "withheld" else {}
    if rec.get("kind") == "backtest" and rec.get("status") == "confirmed":
        from strata.futures.run import no_range
        head["no_range"] = no_range(rec)
        if head["no_range"]:  # also a range stored before the rule that a few trades give none
            head["intervals"] = {}
    head["check"] = {k: (rec.get("check") or {}).get(k) for k in ("agree", "method", "differences_total", "trades_compared", "error")}
    head.update(bars_since=changed.of_file(_file(rid), _fs().m, rec), cautions=rec.get("cautions") or [], skipped_dates=rec.get("skipped_dates") or {})
    try:
        spec = specs.get(rec.get("symbol") or "")
    except KeyError:
        spec = None
    ex_name = EXCHANGE_ZONE.get(spec.exchange, "America/Chicago") if spec and spec.asset_class == "future" else "UTC"
    head["exchange_zone"] = ex_name
    # users r2 A14: a level_break record stored before its headline counted side-days ("of 128 trade dates" for 64 dates x 2 levels) and
    # led with continuation is said again from its own stored figures and rows (words only; no figure changes, the record is not written)
    if (rec.get("kind") == "study" and rec.get("status") == "confirmed" and ((rec.get("plan") or {}).get("measure") or {}).get("type") == "level_break"
            and rec.get("figures")):
        from strata.futures.run import headline as _said
        try:
            head["headline"] = _said(rec)
        except (KeyError, TypeError, ValueError):  # a record too old to say again keeps its own words
            pass
    # a record stored before the random-direction prefix existed gets it here (words only, from its own plan; triage A13)
    from strata.futures.run import random_prefix
    pre = random_prefix(rec.get("plan"))
    if pre and rec.get("status") != "withheld" and head.get("headline") and not str(head["headline"]).startswith("Random direction"):
        head["headline"] = pre + head["headline"][0].lower() + head["headline"][1:]
    head["distance_dollars"] = distance_dollars(rec.get("plan"))  # users r2 B5
    head["spec"] = {"root": spec.root, "name": spec.name, "point_value": spec.multiplier, "tick_size": spec.tick_size, "tick_value": spec.tick_value} if spec else None
    stored = (rec.get("series") or {}).get("stored_trade_dates")
    used = (rec.get("trade_dates") or {}).get("used") if rec.get("kind") == "study" else len({t.get("trade_date") for t in rec.get("_trades") or [] if t.get("trade_date")})
    in_period = (rec.get("trade_dates") or {}).get("in_period") if rec.get("kind") == "study" else len(rec.get("equity") or [])
    head["sample"] = {"in_period": in_period, "used": used, "stored": stored, "short_history": bool(in_period is not None and in_period < SHORT_HISTORY),
                      "short_history_dates": SHORT_HISTORY}
    from strata.futures import tools  # before its first use below: a later import in this function makes the name local to it
    from strata.plan.insight import no_result
    if no_result(rec):
        # nothing qualified and every check passed: a confirmed "none", not a withheld result (users r1 #211, #212). The page leads
        # with `empty_lead` when `empty` is set; `status` stays the record's own
        head["empty"], head["empty_lead"] = True, tools.empty_lead(rec)
    if rec.get("kind") == "backtest":
        why = sides.cannot(rec)
        head["same_entries"] = {"can": why is None, "why": why}
    if rec.get("status") == "withheld":
        head["unconfirmed_note"] = "its two calculations did not agree, so it has no figures."
        head["notes"] = [n for n in head.get("notes") or [] if not any(c.isdigit() for c in n) or n.startswith("Data:")]
        return head
    if rec.get("kind") == "backtest":
        ex = ZoneInfo(ex_name)
        trades = [_trade_row(t, spec, ex) for t in rec.get("_trades") or []]
        cut = tools.cut_by_data_end(rec)
        for t in trades:
            if t["id"] in cut:
                t["exit_reason_stored"], t["exit_reason"] = t["exit_reason"], "end_of_data"
        if cut:
            head["notes"] = list(head.get("notes") or []) + [
                "The last trade was still open when the stored data ended and was closed at the last bar; this record, made by an earlier "
                "version, named it closed at its planned time. The page names it end of the data; the figures are unchanged."]
        # C-5 (users r2 A2): the account, worked out from the record as it is read (stored figures unchanged). A wipe-out leads the
        # headline; the trades entered after it are marked; margin and the starting balance are said on every backtest
        from strata.futures.run import account_state
        acct = account_state(rec)
        # users r2 A14: "132 trades compared" on a 66-trade page: each trade is compared under both conventions, so it is said that way
        tc, n_tr = head["check"].get("trades_compared"), (rec.get("figures") or {}).get("trades")
        if isinstance(tc, int) and isinstance(n_tr, int) and n_tr:
            head["check"]["trades_compared_words"] = (
                f"{n_tr:,} trades × 2 conventions, {tc:,} compared" if tc == 2 * n_tr
                else f"{n_tr:,} trades under the conservative convention and {tc - n_tr:,} under the optimistic, {tc:,} compared")
        if acct is not None:
            head["account"] = acct
            later = set(acct["after_wiped_out"])
            for t in trades:
                t["after_wiped_out"] = t["id"] in later
            if acct["wiped_words"] and head.get("headline"):
                head["headline"] = f"{acct['wiped_words']} {head['headline']}"
            head["notes"] = list(head.get("notes") or []) + [f"Starting balance: {acct['start_words']}.", acct["margin_note"]]
        opt = {t["id"]: t for t in rec.get("_trades_optimistic") or []}
        figs = dict(rec.get("figures") or {})
        if figs.get("gross_pnl") is not None:
            figs["before_costs"] = round(figs["gross_pnl"] + (figs.get("slippage") or 0.0), 2)  # A7: at the market's prices, as for a trade
        head.update({"figures": figs, "bounds": rec.get("bounds"), "ambiguous": rec.get("ambiguous"), "entries": rec.get("entries"),
                     "equity": rec.get("equity") or [], "trades": trades,
                     "optimistic_trades": [_trade_row(t, spec, ex) for t in opt.values()],
                     "by_session": sorted(_group(trades, lambda t: t["session"]), key=lambda g: SESSION_ORDER.index(g["group"])),
                     "by_weekday": sorted(_group(trades, lambda t: t["weekday"]), key=lambda g: WEEKDAYS.index(g["group"])),
                     "rolls": [t for t in trades if t["linked_to"] or (t["exit_reason"] or "").startswith("roll")],
                     "engine_notes": rec.get("engine_notes")})
    else:
        head.update({"figures": rec.get("figures"), "intervals": rec.get("intervals"), "baseline": rec.get("baseline"), "trade_dates": rec.get("trade_dates"),
                     "left_out": rec.get("left_out") or {}, "left_out_examples": rec.get("left_out_examples") or {}, "difference": rec.get("difference"),
                     "rows_total": len(rec.get("_rows") or []), "rows": (rec.get("_rows") or [])[:5000], "study_notes": rec.get("study_notes"),
                     "measure": ((rec.get("plan") or {}).get("measure") or {}).get("type"), "turns": FW.turns(rec)})
    return head


_compared: dict[str, tuple] = {}  # result id -> (the state of its file, the store's mark, the comparison): some seconds of work for a long one


def same_entries(rid: str) -> dict:
    """The result's own entries held always long, always short, by their average and by seeded coin flips; or why that cannot be given. Asked for
    apart from the page, because every trade is made again."""
    from strata.futures.tools import mark
    rec, st, fs = _record(rid), _file(rid).stat(), _fs()
    now = (str(_file(rid)), st.st_size, st.st_mtime_ns, mark(fs))
    hit = _compared.get(rid)
    if hit is None or hit[0] != now:
        if len(_compared) > 32:
            _compared.clear()
        hit = _compared[rid] = (now, sides.of(rec, fs))
    return hit[1]


def bars(rid: str, date: str, minutes: int | None = None) -> dict:
    """The bars of one trade date of the series a result used (its own bar size unless `minutes` is given), for a candle chart."""
    from strata.futures import tools
    rec = _record(rid)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        raise WebError(422, "date is a trade date written YYYY-MM-DD.")
    s, plan = rec.get("series") or {}, rec.get("plan") or {}
    sid = s.get("id") or rec.get("symbol")
    step = int(minutes or plan.get("bar_minutes") or 5)
    # the result's own series: of its source, and for a joined one by its roll rule, or the chart could show another contract (FU20)
    joined = s.get("kind") == "built_continuous"
    own = T.Series(id=sid, provider=s.get("provider"), roll=T.RollRule.model_validate((plan.get("series") or {}).get("roll") or {}) if joined else None) if s.get("id") else None
    got = tools.bars(_fs(), sid, date, step_minutes=step, series=own)
    if "error" in got:
        raise WebError(404, got["error"]["message"])
    got["bars"] = [[int(_parse(b["ts"]).timestamp()), b["open"], b["high"], b["low"], b["close"], b["volume"]] for b in got["bars"]]
    return got
