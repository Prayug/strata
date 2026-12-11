"""V13: what the futures pages need, worked out from the futures store and from stored futures results.

The page routes (strata/api/futures_api.py) call these. Nothing here calculates a result: a study or a backtest is run by the
toolkit (strata.futures.tools). This module reads what is stored, says it in words, and regroups stored trades (by the session and
the weekday they were entered in) so a page does not have to.
"""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from strata.futures import specs
from strata.futures import types as T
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


def overview() -> dict:
    fs = _fs()
    # intraday dated contracts first (what a plan uses), then the daily series, then spot; by root and bar size inside each
    order = {"contract": 0, "provider_continuous": 1, "spot": 3}
    rows = sorted(series_with_quality(fs), key=lambda r: (r["res"] == "1d" and r["kind"] != "spot", order.get(r["kind"], 2), r["root"] or "",
                                                         T.BAR_SIZES.get(r["res"], 0), r["series_id"], r["provider"]))
    intraday = [r for r in rows if r["res"] != "1d" and r["kind"] == "contract"]
    for r in rows:
        r["usable"] = _usable_words(r)
    can, cannot = [], []
    longest = max((r.get("front_trade_dates") or r["trade_dates"] or 0 for r in intraday), default=0)
    if intraday:
        # trade dates from the front-month date on are what a plan uses by default (strata.futures.tools.describe_plan)
        best = max(intraday, key=lambda r: (r.get("front_trade_dates") or 0, r["trade_dates"]))
        span = (f"{best['front_trade_dates']} trade dates from {best['front_from']} to {best['last_trade_date']}" if best.get("front_trade_dates")
                else f"{best['trade_dates']} trade dates, {best['first_trade_date']} to {best['last_trade_date']}")
        can.append(f"intraday studies and bar-based backtests of {', '.join(sorted({r['root'] for r in intraday}))} over the front-month trade "
                   f"dates of their stored contracts (the longest: {best['series_id']}, {span})")
        if longest < SHORT_HISTORY:
            can.append(f"a first look only: the longest stored front-month history is {longest} trade dates, and a result over fewer than "
                       f"{SHORT_HISTORY} trade dates (about a year) is marked short history")
    if not intraday:
        cannot.append("multi-year intraday history, or any intraday question yet: no intraday bars of a dated contract are stored "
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
            "can": can, "cannot": cannot, "short_history_dates": SHORT_HISTORY, "longest_front_trade_dates": longest,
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
        return "Yes, intraday bars."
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
    keys = providers.ingest_scout_files(fs, folder)
    ids = sorted({k.id for k in keys})
    # F-157: say what was loaded, from the datasets written (the roots of their series ids), not from the promise
    roots = sorted({specs.parse_series(k.symbol)["root"] for k in keys if _parses(k.symbol)})
    return {"datasets_written": len(ids), "roots": roots, "new": len([i for i in ids if i not in before]), "updated": len([i for i in ids if i in before]),
            "datasets": ids}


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
    """Read the file into a throwaway store and return its quality report; the user's store is not touched. The file is kept under
    imports/pending with a token so that `commit_import` stores exactly what was previewed."""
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
    tmp = Path(tempfile.mkdtemp(prefix="strata-import-preview-"))
    try:
        from strata.data.store import MarketStore
        from strata.futures import importers
        from strata.futures.store import FuturesStore
        try:
            got = importers.import_file(FuturesStore(MarketStore(tmp / "market")), str(path), **a)
        except Exception as e:  # noqa: BLE001 - every refusal of the reader is said in its own words
            path.unlink(missing_ok=True)
            (path.parent / f"{token}.json").unlink(missing_ok=True)
            raise WebError(422, f"The file could not be read: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"token": token, "filename": filename, "args": a, "bars": got["bars"], "first": got["first"], "last": got["last"],
            "quality": got["quality"], "committed": False}


def commit_import(token: str) -> dict:
    if not isinstance(token, str) or not TOKEN.match(token):
        raise WebError(422, "That is not a preview token: preview the file first.")
    pend = _pending()
    meta_p = pend / f"{token}.json"
    files = [p for p in pend.glob(f"{token}.*") if p.suffix != ".json"]
    if not meta_p.exists() or not files:
        raise WebError(404, "That preview is no longer waiting: preview the file again.")
    meta = json.loads(meta_p.read_text())
    from strata.futures import importers
    try:
        got = importers.import_file(_fs(), str(files[0]), **meta["args"])
    except Exception as e:  # noqa: BLE001
        raise WebError(422, f"The file could not be stored: {e}")
    files[0].unlink(missing_ok=True)
    meta_p.unlink(missing_ok=True)
    return {"dataset": got["dataset"], "bars": got["bars"], "first": got["first"], "last": got["last"], "quality": got["quality"], "committed": True}


# ------------------------------------------------------------------ one stored futures result, for its page
def _record(rid: str) -> dict:
    from strata.plan.library import results_dir
    if not re.fullmatch(r"[0-9a-f]{12}", rid or ""):
        raise WebError(404, f"{rid!r} is not a result id.")
    p = results_dir() / f"{rid}.json"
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
    return {"id": t["id"], "trade_date": t["trade_date"], "before_costs": before, "contract": t.get("contract") or t.get("series"), "side": t.get("side"),
            "contracts": t.get("contracts"), "entry_exchange": _clock(t.get("entry_time"), ex), "exit_exchange": _clock(t.get("exit_time"), ex),
            "entry_ny": _clock(t.get("entry_time"), NYZ), "exit_ny": _clock(t.get("exit_time"), NYZ),
            "entry_pacific": _clock(t.get("entry_time"), PTZ), "exit_pacific": _clock(t.get("exit_time"), PTZ), "entry_time": t.get("entry_time"),
            "exit_time": t.get("exit_time"), "entry_price": t.get("entry_price"), "exit_price": t.get("exit_price"),
            "stop_price": t.get("stop_price"), "target_prices": t.get("target_prices") or [], "points": pts,
            "ticks": round(pts / tick, 4) if pts is not None and tick else None, "pnl": t["pnl"], "gross": t.get("gross"), "costs": t.get("costs"),
            "commission": t.get("commission"), "slippage": t.get("slippage"), "mfe": t.get("mfe"), "mae": t.get("mae"),
            "exit_reason": t.get("exit_reason"), "entry_reason": t.get("entry_reason"), "ambiguous": bool(t.get("ambiguous")),
            "linked_to": t.get("linked_to"), "minutes": t.get("minutes"), "session": session_of(t.get("entry_time")),
            "weekday": WEEKDAYS[datetime.fromisoformat(t["trade_date"]).weekday()]}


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
            z = ZoneInfo(ex["flat_at"].get("zone") or "America/New_York")
            hh, mm = (int(x) for x in str(ex["flat_at"]["clock"]).split(":")[:2])
            due = end.astimezone(z).replace(hour=hh, minute=mm, second=0, microsecond=0)
        elif t["exit_reason"] == "max_minutes" and ex.get("max_minutes") is not None and t.get("entry_time"):
            from datetime import timedelta
            due = _parse(t["entry_time"]) + timedelta(minutes=float(ex["max_minutes"]))
        if due is not None and (due - end).total_seconds() > bar_s:
            out.add(t.get("id"))
    return out


def result_page(rid: str) -> dict:
    rec = _record(rid)
    head = {k: rec.get(k) for k in ("result_id", "kind", "status", "symbol", "question", "created", "headline", "reading", "parts", "assumptions",
                                    "conventions", "series", "period", "check", "notes", "plan", "engine_version", "quality", "finer", "sizing")}
    head["check"] = {k: (rec.get("check") or {}).get(k) for k in ("agree", "method", "differences_total", "trades_compared", "error")}
    try:
        spec = specs.get(rec.get("symbol") or "")
    except KeyError:
        spec = None
    ex_name = EXCHANGE_ZONE.get(spec.exchange, "America/Chicago") if spec and spec.asset_class == "future" else "UTC"
    head["exchange_zone"] = ex_name
    # a record stored before the random-direction prefix existed gets it here (words only, from its own plan; triage A13)
    from strata.futures.run import random_prefix
    pre = random_prefix(rec.get("plan"))
    if pre and rec.get("status") != "withheld" and head.get("headline") and not str(head["headline"]).startswith("Random direction"):
        head["headline"] = pre + head["headline"][0].lower() + head["headline"][1:]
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
    if rec.get("status") == "withheld":
        head["unconfirmed_note"] = "its two calculations did not agree, so it has no figures."
        head["notes"] = [n for n in head.get("notes") or [] if not any(c.isdigit() for c in n) or n.startswith("Data:")]
        return head
    if rec.get("kind") == "backtest":
        ex = ZoneInfo(ex_name)
        trades = [_trade_row(t, spec, ex) for t in rec.get("_trades") or []]
        cut = _cut_by_data_end(rec.get("_trades") or [], rec.get("plan") or {})
        for t in trades:
            if t["id"] in cut:
                t["exit_reason_stored"], t["exit_reason"] = t["exit_reason"], "end_of_data"
        if cut:
            head["notes"] = list(head.get("notes") or []) + [
                "The last trade was still open when the stored data ended and was closed at the last bar; this record, made by an earlier "
                "version, named it closed at its planned time. The page names it end of the data; the figures are unchanged."]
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
                     "measure": ((rec.get("plan") or {}).get("measure") or {}).get("type")})
    return head


def bars(rid: str, date: str, minutes: int | None = None) -> dict:
    """The bars of one trade date of the series a result used (its own bar size unless `minutes` is given), for a candle chart."""
    from strata.futures import tools
    rec = _record(rid)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
        raise WebError(422, "date is a trade date written YYYY-MM-DD.")
    s = rec.get("series") or {}
    sid = s.get("id") or rec.get("symbol")
    step = int(minutes or (rec.get("plan") or {}).get("bar_minutes") or 5)
    got = tools.bars(_fs(), sid, date, step_minutes=step)
    if "error" in got:
        raise WebError(404, got["error"]["message"])
    got["bars"] = [[int(_parse(b["ts"]).timestamp()), b["open"], b["high"], b["low"], b["close"], b["volume"]] for b in got["bars"]]
    return got
