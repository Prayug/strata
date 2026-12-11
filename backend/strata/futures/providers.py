"""Fetching futures and spot bars from free sources, in the style of strata/data/providers (design section 2.2).

CNBC's chart back-end is the only free source of CME intraday bars that answered on 2026-12-11 (docs/v13_evidence/
futures_data_sources.md). It is undocumented, its terms forbid scraping and commercial use, and whether it is delayed is not
known: research use only, fragile. STRATA_OFFLINE=1 stops every request. Not wired into the application's shared files.
"""
from __future__ import annotations

import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from strata.futures import specs
from strata.futures import types as T

CNBC_URL = "https://ts-api.cnbc.com/harmony/app/bars/{sym}/{iv}/{start}/{end}/adjusted/EST5EDT.json"
CNBC_ALIAS = {"NQ": "@ND.1", "ES": "@SP.1", "RTY": "@TFS.1", "YM": "@DJ.1"}
CNBC_IV = {"1m": ("1M", 5), "5m": ("5M", 20), "10m": ("10M", 40), "30m": ("30M", 90), "60m": ("1H", 120), "1d": ("1D", 3650)}  # res -> (interval, days a request)
CNBC_LIMITS = ("research use only: CNBC's terms forbid scraping and commercial use", "delay unknown", "an undocumented source that can change without notice")
COINBASE_URL = "https://api.exchange.coinbase.com/products/BTC-USD/candles"
COINBASE_G = {"1m": 60, "5m": 300, "15m": 900, "60m": 3600, "1d": 86400}


class ProviderError(Exception):
    pass


def offline() -> bool:
    return os.environ.get("STRATA_OFFLINE", "") in ("1", "true", "yes")


def _outside_globex(df: pl.DataFrame) -> pl.Expr:
    loc = pl.col("ts").dt.convert_time_zone(T.NY)
    m = loc.dt.hour().cast(pl.Int32) * 60 + loc.dt.minute().cast(pl.Int32)  # Int8 hours would overflow at 18 * 60
    wd = loc.dt.weekday()
    return ((m >= 17 * 60) & (m < 18 * 60)) | ((wd == 5) & (m >= 17 * 60)) | (wd == 6) | ((wd == 7) & (m < 18 * 60))


def normalise_cme(df: pl.DataFrame, res: str) -> tuple[pl.DataFrame, dict]:
    """Prices at or below 0 (CNBC's -9999401 placeholder) become null and their rows are dropped; intraday bars starting in the
    17:00-18:00 break or outside Sunday 18:00 - Friday 17:00 New York are stray prints and are dropped. Both counted."""
    n0 = df.height
    df = df.filter(pl.all_horizontal([pl.col(c) > 0 for c in T.PRICE_COLUMNS]))
    bad = n0 - df.height
    out = 0
    if res != "1d":
        n1 = df.height
        df = df.filter(~_outside_globex(df))
        out = n1 - df.height
    return df, {"dropped_bad_prices": bad, "dropped_outside_hours": out}


class _Http:
    min_interval = 0.5  # at most two requests a second

    def __init__(self):
        self._last = 0.0
        self._client = None

    def get(self, url: str, params: dict | None = None):
        if offline():
            raise ProviderError("STRATA_OFFLINE is set: no request is made")
        import httpx
        if self._client is None:
            self._client = httpx.Client(timeout=30, headers={"User-Agent": "strata-research/1.0"})
        wait = 2.0
        for attempt in range(5):
            dt = time.monotonic() - self._last
            if dt < self.min_interval:
                time.sleep(self.min_interval - dt)
            self._last = time.monotonic()
            r = self._client.get(url, params=params)
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(wait)
                wait *= 2.5
                continue
            r.raise_for_status()
            return r.json()
        raise ProviderError(f"{url}: no answer after 5 tries")


class CnbcFutures:
    name = "cnbc"
    label = "CNBC chart data (research use, delay unknown)"

    def __init__(self):
        self.http = _Http()

    @staticmethod
    def contract_named(bd: dict, root: str) -> str | None:
        """The dated contract an answer is about, two-digit year ("NQZ26"): barData.symbol when it is a contract name, else the
        month in companyName ("NASDAQ 100 Fut (Dec'26)"); the front alias's answers carry a numeric symbol (seen 2026-12-11)."""
        sym = str(bd.get("symbol") or "")
        if re.fullmatch(rf"{root}[FGHJKMNQUVXZ]\d{{2}}", sym):
            return sym
        m = re.search(r"\(([A-Z][a-z]{2})'(\d{2})\)", str(bd.get("companyName") or ""))
        if not m:
            return None
        months = {"Jan": "F", "Feb": "G", "Mar": "H", "Apr": "J", "May": "K", "Jun": "M", "Jul": "N", "Aug": "Q", "Sep": "U", "Oct": "V", "Nov": "X", "Dec": "Z"}
        return f"{root}{months[m.group(1)]}{m.group(2)}" if m.group(1) in months else None

    @staticmethod
    def parse(js: dict) -> pl.DataFrame:
        """priceBars -> ts (tradeTimeinMills: the bar START, UTC), open, high, low, close, volume."""
        bars = ((js or {}).get("barData") or {}).get("priceBars") or []
        if not bars:
            return pl.DataFrame(schema={"ts": pl.Datetime("us", "UTC"), **{c: pl.Float64 for c in ("open", "high", "low", "close", "volume")}})
        df = pl.DataFrame({"ts": [int(x["tradeTimeinMills"]) for x in bars], **{c: [float(x[c]) if x.get(c) not in (None, "") else None for x in bars] for c in ("open", "high", "low", "close")},
                           "volume": [float(x["volume"]) if x.get("volume") is not None else None for x in bars]})
        return df.with_columns(pl.from_epoch("ts", "ms").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))

    def _bars(self, sym: str, iv: str, a: datetime, b: datetime, root: str = "") -> tuple[pl.DataFrame, str | None]:
        url = CNBC_URL.format(sym=sym, iv=iv, start=a.strftime("%Y%m%d%H%M%S"), end=b.strftime("%Y%m%d%H%M%S"))
        js = self.http.get(url)
        df = self.parse(js)
        return df, (self.contract_named((js or {}).get("barData") or {}, root) if df.height else None)

    def fetch(self, root: str, res: str, start: date, end: date) -> list[tuple[str, pl.DataFrame, dict]]:
        """(series_id, bars, descriptor): intraday -> the dated contract CNBC names for its front alias; 1d -> "<ROOT>.c"."""
        root = root.upper()
        if root not in CNBC_ALIAS:
            raise ProviderError(f"CNBC has no front alias for {root}: it has {', '.join(CNBC_ALIAS)}")
        if res not in CNBC_IV:
            raise ProviderError(f"CNBC gives {', '.join(CNBC_IV)} bars, not {res}")
        from zoneinfo import ZoneInfo
        ny = ZoneInfo(T.NY)
        iv, days = CNBC_IV[res]
        frames, names = [], set()
        hi = end + timedelta(days=1)
        while hi > start:
            lo = max(start, hi - timedelta(days=days))
            df, name = self._bars(CNBC_ALIAS[root], iv, datetime(lo.year, lo.month, lo.day, tzinfo=ny), datetime(hi.year, hi.month, hi.day, tzinfo=ny), root)
            if name:
                names.add(name)
            frames.append(df)
            hi = lo
        df = pl.concat(frames).unique("ts", keep="last").sort("ts") if frames else pl.DataFrame()
        df, dropped = normalise_cme(df, res)
        if res == "1d":
            sid = f"{root}.c"
            desc = {"series_kind": "provider_continuous", "daily_basis": "unknown", "rolls": "detected", "adjustment": "unknown"}
        else:
            if len(names) != 1:
                raise ProviderError(f"CNBC named {sorted(names) or 'no'} contracts for {root} {res}: one dated contract was expected")
            sid = specs.from_two_digit(names.pop(), end)
            desc = {"series_kind": "contract", "adjustment": "none"}
        desc.update(dropped, source_symbol=CNBC_ALIAS[root], source_tz="UTC (tradeTimeinMills)", source_stamp="start", delayed="unknown",
                    license="CNBC terms: personal, non-commercial; scraping forbidden", url="https://www.cnbc.com", limitations=list(CNBC_LIMITS))
        return [(sid, df, desc)]

    def ingest(self, store, root: str, res: str, start: date, end: date) -> list:
        return [store.write_bars(self.name, sid, res, df, **desc) for sid, df, desc in self.fetch(root, res, start, end) if df.height]


class CoinbaseSpot:
    name = "coinbase"
    label = "Coinbase Exchange public candles (BTC-USD)"

    def __init__(self):
        self.http = _Http()

    def fetch(self, root: str, res: str, start: date, end: date) -> list[tuple[str, pl.DataFrame, dict]]:
        if root.upper() != "BTC":
            raise ProviderError("only BTC-USD is fetched from Coinbase")
        g = COINBASE_G.get(res)
        if g is None:
            raise ProviderError(f"Coinbase gives {', '.join(COINBASE_G)} bars, not {res}")
        rows = []
        a = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
        z = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
        while a < z:
            b = min(z, a + timedelta(seconds=290 * g))
            rows += self.http.get(COINBASE_URL, {"granularity": g, "start": a.isoformat(), "end": b.isoformat()}) or []
            a = b
        df = pl.DataFrame(rows, schema=["t", "low", "high", "open", "close", "volume"], orient="row") if rows else pl.DataFrame(schema={"t": pl.Int64})
        if df.height:
            df = df.with_columns(pl.from_epoch("t", "s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")).alias("ts")).drop("t").unique("ts").sort("ts")
            if res == "1d":
                df = df.with_columns(pl.col("ts").dt.date().alias("date"))
        desc = {"series_kind": "spot", "source_symbol": "BTC-USD", "source_tz": "UTC", "source_stamp": "start", "adjustment": "none", "url": "https://api.exchange.coinbase.com"}
        return [("BTC.spot", df, desc)]

    def ingest(self, store, root: str, res: str, start: date, end: date) -> list:
        return [store.write_bars(self.name, sid, res, df, **desc) for sid, df, desc in self.fetch(root, res, start, end) if df.height]


_SCOUT = re.compile(r"^(?P<sym>[A-Z0-9]+?)(?P<front>_cnbc_front)?_(?P<iv>1m|5m|10m|30m|1h|1d)_(?P<prov>cnbc|coinbase|bitstamp)$")
_SCOUT_BTC = re.compile(r"^BTC-USD_(?P<iv>1m|5m|1h|1d)_(?P<prov>coinbase|bitstamp)$")


def ingest_scout_files(store, folder: Path) -> list:
    """The scout's Parquet files (ts UTC bar start, open, high, low, close, volume, symbol, interval, provider) into the store.
    `<ROOT>_cnbc_front_<iv>`: intraday is the current dated contract's own history (named from the last bar's date: the contract
    with the first expiration on or after it); daily is CNBC's stitched series `<ROOT>.c`. `<ROOT><M><YY>_1d`: that dated contract.
    `BTC-USD_*`: BTC.spot from that venue. Returns the dataset keys written, in file order."""
    keys = []
    for f in sorted(Path(folder).glob("*.parquet")):
        stem = f.stem
        raw = pl.read_parquet(f)
        mb = _SCOUT_BTC.match(stem)
        if mb:
            res = "60m" if mb.group("iv") == "1h" else mb.group("iv")
            df = raw.select("ts", "open", "high", "low", "close", "volume")
            if res == "1d":  # a venue's daily candle covers one UTC day: its date is the UTC date, not a futures trade date
                df = df.with_columns(pl.col("ts").dt.date().alias("date"))
            n0 = df.height
            df = df.filter(pl.all_horizontal([pl.col(c) > 0 for c in T.PRICE_COLUMNS]))
            keys.append(store.write_bars(mb.group("prov"), "BTC.spot", res, df, series_kind="spot", source_symbol="BTC-USD", source_tz="UTC",
                                         source_stamp="start", adjustment="none", dropped_bad_prices=n0 - df.height, source_file=f.name,
                                         daily_basis="unknown" if res == "1d" else None,
                                         limitations=["a daily BTC bar covers one UTC day (00:00-24:00 UTC), not a futures trade date"] if res == "1d" else None))
            continue
        m = _SCOUT.match(stem)
        if not m:
            continue
        res = "60m" if m.group("iv") == "1h" else m.group("iv")
        df = raw.select("ts", "open", "high", "low", "close", "volume")
        df, dropped = normalise_cme(df, res)
        common = dict(source_tz="UTC (tradeTimeinMills)", source_stamp="start", delayed="unknown", source_file=f.name,
                      license="CNBC terms: personal, non-commercial; scraping forbidden", url="https://www.cnbc.com", limitations=list(CNBC_LIMITS), **dropped)
        if m.group("front"):
            root = m.group("sym")
            if res == "1d":
                keys.append(store.write_bars("cnbc", f"{root}.c", res, df, series_kind="provider_continuous", daily_basis="unknown", rolls="detected",
                                             adjustment="unknown", source_symbol=CNBC_ALIAS.get(root), **common))
            else:
                spec = specs.get(root)
                last = df["ts"].max().date()
                sid = next(c for c, exp in specs.contracts_between(spec, last, last + timedelta(days=100)) if exp >= last)
                keys.append(store.write_bars("cnbc", sid, res, df, series_kind="contract", adjustment="none", source_symbol=CNBC_ALIAS.get(root),
                                             contract_named_by="the scout's finding that the alias's intraday history is the current contract's own", **common))
        else:
            near = raw["ts"].max().date()
            sid = specs.from_two_digit(m.group("sym"), near)
            keys.append(store.write_bars("cnbc", sid, res, df, series_kind="contract", adjustment="none", source_symbol=m.group("sym"), **common))
    return keys


def cli(argv: list[str]) -> int:
    """`strata futures fetch|import|import-scout|quality|list` (the orchestrator wires it into strata/cli.py). Fetching extends the
    stored history (a later fetch merges; the last copy of a bar wins) and makes no request under STRATA_OFFLINE."""
    import argparse
    import json

    from strata.futures import importers, quality
    from strata.futures.store import FuturesStore
    ap = argparse.ArgumentParser(prog="strata futures")
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("fetch", help="NQ, ES, RTY, YM from CNBC (research use, delay unknown); BTC from Coinbase")
    p.add_argument("root")
    p.add_argument("--res", default="5m", choices=sorted(set(CNBC_IV) | set(COINBASE_G)))
    p.add_argument("--days", type=int, default=7, help="how far back from today (ignored with --start)")
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    p = sub.add_parser("import", help="a CSV or Parquet file of bars")
    p.add_argument("path")
    p.add_argument("root")
    p.add_argument("--kind", default="contract", choices=["contract", "provider_continuous", "spot"])
    p.add_argument("--contract")
    p.add_argument("--res")
    p.add_argument("--tz", default="UTC")
    p.add_argument("--stamp", default="start", choices=["start", "end"])
    p.add_argument("--label")
    p.add_argument("--rolls")
    p = sub.add_parser("import-scout", help="a folder of Parquet files in the V13 scout's layout")
    p.add_argument("folder")
    p = sub.add_parser("quality", help="the data-quality report of every stored futures and spot dataset (JSON)")
    p.add_argument("--root")
    sub.add_parser("list", help="the stored futures and spot series")
    a = ap.parse_args(argv)
    fs = FuturesStore()
    if a.what == "fetch":
        end = a.end or date.today()
        start = a.start or end - timedelta(days=a.days)
        src = CoinbaseSpot() if a.root.upper() == "BTC" else CnbcFutures()
        try:
            keys = src.ingest(fs, a.root, a.res, start, end)
        except ProviderError as e:
            print(f"not fetched: {e}")
            return 2
        print(json.dumps([k.id for k in keys]))
    elif a.what == "import":
        out = importers.import_file(fs, a.path, a.root, a.kind, res=a.res, contract=a.contract, tz=a.tz, stamp=a.stamp, label=a.label, rolls_path=a.rolls)
        print(json.dumps({k: v for k, v in out.items() if k != "quality"} | {"warnings": out["quality"]["warnings"]}, default=str))
    elif a.what == "import-scout":
        print(json.dumps(sorted({k.id for k in ingest_scout_files(fs, Path(a.folder))})))
    elif a.what == "quality":
        print(json.dumps({k.id: quality.report_dataset(fs, k) for k in fs.keys(a.root)}, indent=1, default=str))
    else:
        for s in fs.series():
            print(f"{s['dataset']:45s} {s['bars']:>8d} bars  {s['first_trade_date']} to {s['last_trade_date']}")
    return 0
