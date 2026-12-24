"""Futures and spot bars from files, and the one live fetch Strata makes for them (BTC-USD from Coinbase's public market data).

CNBC's chart back-end was the only free source of CME intraday bars found on 2026-12-11 (docs/v13_evidence/
futures_data_sources.md). Its terms forbid automated collection, so Strata never requests it: no command, route or tool of the
product fetches from CNBC (V13 integration). What is stored from it is one sample, collected once on 2026-12-11 and imported
from files (`ingest_scout_files`); parsing such files stays. Whether CNBC's bars were delayed is not known. Any other futures
history comes in as a file (`strata futures import`). STRATA_OFFLINE=1 stops the Coinbase request too.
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

CNBC_ALIAS = {"NQ": "@ND.1", "ES": "@SP.1", "RTY": "@TFS.1", "YM": "@DJ.1"}
CNBC_SAMPLE = "sample collected once on 2026-12-11"
CNBC_LIMITS = (f"CNBC chart data, a {CNBC_SAMPLE}: Strata does not fetch CNBC (its terms forbid automated collection), so this history is not extended",
               "delay unknown", "intraday bars are the front contract's own, from the date it became the front month; micro contracts are priced from the minis' bars")
CNBC_NOT_FETCHED = ("Strata does not fetch from CNBC: its terms forbid automated collection. The stored CNBC data is a sample collected once on "
                    "2026-12-11. More futures history comes in as a file of intraday bars, imported with the import form on the Futures page.")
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
    """Reads CNBC chart answers already saved to files. It fetches nothing: `fetch` and `ingest` refuse (see the module text)."""
    name = "cnbc"
    label = "CNBC chart data (a sample collected once on 2026-12-11, delay unknown; never fetched by Strata)"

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

    def fetch(self, root: str, res: str, start: date, end: date) -> list[tuple[str, pl.DataFrame, dict]]:
        """Disabled (V13 integration): CNBC's terms forbid automated collection, so no request is ever made to it."""
        raise ProviderError(CNBC_NOT_FETCHED)

    def ingest(self, store, root: str, res: str, start: date, end: date) -> list:
        raise ProviderError(CNBC_NOT_FETCHED)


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


def _would_change(fs, incoming) -> list[str]:
    """What an import would do to stored bars it changes, in words, one sentence a series; empty when every bar it brings is new or the same as
    the stored one. `incoming`: (dataset id, its bars), as an empty store took them."""
    from strata.futures import importers
    out = []
    for dataset, bars in incoming:
        ex = importers.merge(fs, dataset, bars)
        if ex is not None and ex["changed_bars"]:
            out.append(importers.merge_words(ex, ex["series_id"], ex["res"], bars.height))
    return out


def cli(argv: list[str]) -> int:
    """`strata futures import|import-scout|quality|list|fetch`. An import that would change stored bars stores nothing and answers 3, unless it is
    given --replace. `fetch` is BTC-USD from Coinbase's public market data only (a later fetch merges; the last copy of a bar wins) and makes
    no request under STRATA_OFFLINE. CNBC is never fetched."""
    import argparse
    import json

    from strata.futures import importers, quality
    from strata.futures.store import FuturesStore
    ap = argparse.ArgumentParser(prog="strata futures")
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("fetch", help="BTC-USD bars from Coinbase's public market data (futures are never fetched: import a file)")
    p.add_argument("root", help="BTC")
    p.add_argument("--res", default="5m", choices=sorted(COINBASE_G))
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
    p.add_argument("--replace", action="store_true", help="let the file's bars take the place of stored bars at the same times")
    p = sub.add_parser("import-scout", help="a folder of Parquet files in the V13 scout's layout")
    p.add_argument("folder")
    p.add_argument("--replace", action="store_true", help="let the files' bars take the place of stored bars at the same times")
    p = sub.add_parser("quality", help="the data-quality report of every stored futures and spot dataset (JSON)")
    p.add_argument("--root")
    sub.add_parser("list", help="the stored futures and spot series")
    a = ap.parse_args(argv)
    fs = FuturesStore()
    if a.what == "fetch":
        end = a.end or date.today()
        start = a.start or end - timedelta(days=a.days)
        if a.root.upper() != "BTC":
            print(f"not fetched: only BTC is fetched (from Coinbase). {CNBC_NOT_FETCHED}")
            return 2
        try:
            keys = CoinbaseSpot().ingest(fs, a.root, a.res, start, end)
        except ProviderError as e:
            print(f"not fetched: {e}")
            return 2
        print(json.dumps([k.id for k in keys]))
    elif a.what == "import":
        args = dict(res=a.res, contract=a.contract, tz=a.tz, stamp=a.stamp, label=a.label, rolls_path=a.rolls)
        try:
            own = specs.get(a.root, fs.m)
            got, bars = importers.tried(a.path, a.root, a.kind, spec=own if own.source == "user" else None, **args)
        except (ValueError, KeyError, OSError, pl.exceptions.PolarsError) as e:
            print(f"Nothing was stored. The file could not be read: {e.args[0] if isinstance(e, KeyError) else e}")
            return 2
        if not a.replace and (said := _would_change(fs, [(got["dataset"], bars)])):
            print(f"Nothing was stored. {said[0]} To do that, run the same command with --replace.")
            return 3
        out = importers.import_file(fs, a.path, a.root, a.kind, **args)
        print(json.dumps({k: v for k, v in out.items() if k != "quality"} | {"warnings": out["quality"]["warnings"]}, default=str))
    elif a.what == "import-scout":
        if not a.replace:
            import tempfile

            from strata.data.store import MarketStore
            with tempfile.TemporaryDirectory(prefix="strata-import-preview-") as tmp:
                scratch = FuturesStore(MarketStore(Path(tmp) / "market"))
                ingest_scout_files(scratch, Path(a.folder))
                said = _would_change(fs, [(k.id, scratch._read_stored(k)) for k in scratch.keys()])
            if said:
                print("Nothing was stored. " + " ".join(said) + " To do that, run the same command with --replace.")
                return 3
        print(json.dumps(sorted({k.id for k in ingest_scout_files(fs, Path(a.folder))})))
    elif a.what == "quality":
        print(json.dumps({k.id: quality.report_dataset(fs, k) for k in fs.keys(a.root)}, indent=1, default=str))
    else:
        for s in fs.series():
            print(f"{s['dataset']:45s} {s['bars']:>8d} bars  {s['first_trade_date']} to {s['last_trade_date']}")
    return 0
