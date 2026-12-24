"""Bulk imports of historical files: CSV, compressed CSV, ZIP archives and Parquet, of any size.

`inspect(path)` looks at a file, an archive or a directory and says, per member, which
known layout it is (by its column names, never by guessing from values) and what it would
become in the store. `import_path` then streams it:

  * CSV is read in batches and Parquet row group by row group; an archive is processed one
    member at a time through a temporary file - nothing is ever loaded whole, so several
    years of option data import in bounded memory
  * rows are written per session; a session that straddles two batches is carried over, and
    a session that reappears later in the input is merged with what was already written
  * rows that cannot be right (strata.data.rows) are left out, counted by reason and
    reported, never repaired
  * which way round the dates are written is told by all the files together before the
    first row is stored; where nothing tells, the import asks and stores nothing
  * trade bars are stored as TRADES and quotes as QUOTES; the two are never mixed

Recognised layouts
  option quotes   OptionsDX (wide, [C_BID] / [P_BID] ...), Cboe DataShop (end-of-day and
                  interval), historicaloptiondata.com, DoltHub option_chain, ThetaData
                  exports, and any file with expiration + strike + type + bid + ask
  option trades   Polygon / Massive flat-file aggregates (O:SPY...), Databento OHLCV with
                  OCC symbols, Alpaca bar exports, any OCC symbol + OHLCV file
  underlying      Stooq, Yahoo, Kibot / FirstRate (headerless), Polygon stock aggregates,
                  any timestamp + OHLC file
"""
from __future__ import annotations

import gzip
import re
import shutil
import tempfile
import os
import zipfile
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from strata.core import calendar as cal
from strata.data import rows as R
from strata.data.store import MarketStore
from strata.futures import table

BATCH = 400_000
ET = ZoneInfo("America/New_York")
SUFFIXES = (".csv", ".txt", ".csv.gz", ".txt.gz", ".parquet", ".pq")
# An imported archive is untrusted input. Members are extracted one at a time under their base name only (a member called
# "../../x" cannot leave the work directory), and decompression is bounded: a few megabytes that expand to a full disk are refused.
MAX_MEMBER_BYTES = int(float(os.environ.get("STRATA_IMPORT_MAX_GB", "32")) * 2 ** 30)  # one decompressed file
MAX_RATIO = 500  # market-data text compresses 5 to 40 times; a ratio in the hundreds on a large member is a decompression bomb
MAX_MEMBERS = 20000


class UnsafeArchive(ValueError):
    """An archive (or compressed file) that will not be opened: it expands beyond the limits above."""


def _check_member(name: str, size: int, packed: int) -> None:
    if size > MAX_MEMBER_BYTES:
        raise UnsafeArchive(f"{name} would decompress to {size / 2 ** 30:.1f} GB, above the {MAX_MEMBER_BYTES / 2 ** 30:.0f} GB limit for one file (STRATA_IMPORT_MAX_GB)")
    if packed > 0 and size > 64 * 2 ** 20 and size / packed > MAX_RATIO:
        raise UnsafeArchive(f"{name} claims a compression ratio of {size / packed:,.0f} to 1: refused as a decompression bomb")


def _bounded_copy(src, dst, limit: int, name: str) -> int:
    """Copy at most `limit` bytes. A member that turns out larger than its own header says is an attack, not a file."""
    n = 0
    while True:
        chunk = src.read(4 << 20)
        if not chunk:
            return n
        n += len(chunk)
        if n > limit:
            raise UnsafeArchive(f"{name} is larger than its header declares ({limit:,} bytes): refused")
        dst.write(chunk)


def _gunzip_to(path: Path, out: Path) -> None:
    packed = path.stat().st_size
    with gzip.open(path, "rb") as f, open(out, "wb") as o:
        try:
            _bounded_copy(f, o, min(MAX_MEMBER_BYTES, max(64 * 2 ** 20, packed * MAX_RATIO)), path.name)
        except UnsafeArchive:
            o.close()
            out.unlink(missing_ok=True)
            raise

# id -> (kind, label, required lower-case columns, a description of the vendor layout)
FORMATS: dict[str, dict] = {
    "optionsdx": {"kind": "option_quotes", "label": "OptionsDX (wide: one row per strike, calls and puts side by side)", "need": {"quote_unixtime", "expire_date", "strike", "c_bid", "p_bid"}},
    "cboe_eod": {"kind": "option_quotes", "label": "Cboe DataShop end-of-day option quotes", "need": {"underlying_symbol", "quote_date", "expiration", "strike", "option_type", "bid_eod", "ask_eod"}},
    "cboe_interval": {"kind": "option_quotes", "label": "Cboe DataShop interval option quotes", "need": {"underlying_symbol", "quote_datetime", "expiration", "strike", "option_type", "bid", "ask"}},
    "historicaloptiondata": {"kind": "option_quotes", "label": "historicaloptiondata.com option quotes", "need": {"underlying", "optionroot", "type", "expiration", "quotedate", "strike", "bid", "ask"}},
    "wrds_optionmetrics": {"kind": "option_quotes", "label": "OptionMetrics IvyDB option prices (WRDS export)", "need": {"date", "exdate", "cp_flag", "strike_price", "best_bid", "best_offer"}},
    "dolthub": {"kind": "option_quotes", "label": "DoltHub option_chain export", "need": {"act_symbol", "expiration", "strike", "call_put", "bid", "ask", "date"}},
    "thetadata_eod": {"kind": "option_quotes", "label": "ThetaData end-of-day option export", "need": {"root", "expiration", "strike", "right", "bid", "ask", "date"}},
    "polygon_options": {"kind": "option_trades", "label": "Polygon / Massive option aggregates (flat files)", "need": {"ticker", "open", "high", "low", "close", "volume", "window_start"}, "ticker_prefix": "O:"},
    "polygon_stocks": {"kind": "underlying_bars", "label": "Polygon / Massive stock aggregates (flat files)", "need": {"ticker", "open", "high", "low", "close", "volume", "window_start"}},
    "databento_ohlcv": {"kind": "option_trades", "label": "Databento OHLCV bars with OCC symbols", "need": {"ts_event", "open", "high", "low", "close", "volume", "symbol"}},
    "stooq": {"kind": "underlying_bars", "label": "Stooq bars", "need": {"<ticker>", "<date>", "<open>", "<high>", "<low>", "<close>"}},
    "yahoo": {"kind": "underlying_bars", "label": "Yahoo Finance daily CSV", "need": {"date", "open", "high", "low", "close", "adj close"}},
    "generic_option_quotes": {"kind": "option_quotes", "label": "Option quotes (generic columns)", "need": {"strike", "bid", "ask"}},
    "generic_option_trades": {"kind": "option_trades", "label": "Option trade bars (generic columns)", "need": {"open", "high", "low", "close"}},
    "generic_bars": {"kind": "underlying_bars", "label": "Price bars (generic columns)", "need": {"open", "high", "low", "close"}},
    "headerless_bars": {"kind": "underlying_bars", "label": "Headerless bars (Kibot / FirstRate: date[,time],open,high,low,close,volume)", "need": set()},
}
EXP_COLS = ("expiration", "expiry", "expiration_date", "exp", "expire_date", "expirdate")
RIGHT_COLS = ("right", "type", "option_type", "call_put", "cp", "cp_flag", "put_call")
TS_COLS = ("ts", "timestamp", "datetime", "quote_datetime", "quote_time", "time", "date", "quote_date", "quotedate", "t")
# layouts any program can write: their dates and numbers may be written in any way, so they are read as text first. A vendor's own layout is typed already.
OPEN = ("generic_option_quotes", "generic_option_trades", "generic_bars", "headerless_bars", "yahoo")
DAY_COLS = ("date", "quote_date", "quotedate", "day")
_PRICES = ("open", "high", "low", "close", "strike", "bid", "ask")
_NUMBERS = ("volume", "vol", "adj close", "open_interest", "openinterest", "oi", "iv", "implied_volatility", "impliedvol", "delta", "gamma", "theta", "vega", "underlying_price", "underlying_last", "spot", "transactions")
OCC_COLS = ("occ", "symbol", "contract", "option_symbol", "ticker", "contract_symbol", "contractid")
OCC_RE = r"^(?:O:)?\s*([A-Z][A-Z0-9.]{0,5})\s*(\d{6})([CP])(\d{8})$"


def detect(columns: list[str], sample: pl.DataFrame | None = None) -> str | None:
    """Layout id for a header (and, to tell option tickers from stock tickers, a few rows)."""
    cols = {c.strip().lower() for c in columns}
    # OptionsDX writes its column names both ways: "[QUOTE_UNIXTIME]" in the store's downloads, "QUOTE_UNIXTIME" in its public sample
    if FORMATS["optionsdx"]["need"] <= {c.strip(" []") for c in cols}:
        return "optionsdx"
    for fid in ("cboe_eod", "cboe_interval", "historicaloptiondata", "wrds_optionmetrics", "dolthub", "thetadata_eod", "stooq", "yahoo"):
        if FORMATS[fid]["need"] <= cols:
            return fid
    if FORMATS["polygon_options"]["need"] <= cols:
        first = str(sample[_col(sample, "ticker")][0]) if sample is not None and sample.height else ""
        return "polygon_options" if first.startswith("O:") else "polygon_stocks"
    if FORMATS["databento_ohlcv"]["need"] <= cols:
        return "databento_ohlcv"
    has_right, has_exp = bool(cols & set(RIGHT_COLS)), bool(cols & set(EXP_COLS))
    if {"strike", "bid", "ask"} <= cols and has_right and has_exp:
        return "generic_option_quotes"
    if {"open", "high", "low", "close"} <= cols:
        occ = next((c for c in OCC_COLS if c in cols), None)
        if occ and sample is not None and sample.height and re.match(OCC_RE, str(sample[_col(sample, occ)][0]).upper().replace(" ", "")):
            return "generic_option_trades"
        if cols & set(TS_COLS):
            return "generic_bars"
    return None


def _col(df: pl.DataFrame, lower: str) -> str:
    return next(c for c in df.columns if c.strip().lower() == lower)


def _looks_headerless(path: Path) -> bool:
    with _open_text(path) as f:
        first = f.readline().strip()
    parts = re.split(r"[,;\t]", first)
    return len(parts) >= 5 and bool(re.match(r"^\d{1,4}[-/.]?\d{1,2}[-/.]?\d{1,4}", parts[0])) and all(re.fullmatch(r"-?\d+(\.\d+)?", p.strip()) for p in parts[-4:])


def _separator(path: Path) -> str:
    """The mark between the columns of a text file: the one of comma, semicolon, tab and bar its first line has most of."""
    with _open_text(path) as f:
        line = f.readline()
    return max(",;\t|", key=line.count) if any(line.count(x) for x in ",;\t|") else ","


def _open_text(path: Path):
    return gzip.open(path, "rt", errors="replace") if path.suffix == ".gz" else open(path, "rt", errors="replace")


def _members(path: Path) -> list[tuple[str, int]]:
    """(name, bytes) of every importable member of a file, archive or directory."""
    if path.is_dir():
        return sorted((str(p), p.stat().st_size) for p in path.rglob("*") if p.is_file() and (p.name.lower().endswith(SUFFIXES) or p.suffix.lower() == ".zip"))
    return [(str(path), path.stat().st_size)]


def _peek(path: Path) -> dict:
    """Header, a few rows and the detected layout of one plain file."""
    name = path.name.lower()
    if name.endswith((".parquet", ".pq")):
        lf = pl.scan_parquet(path)
        cols = lf.collect_schema().names()
        head = lf.head(5).collect()
        fmt = detect(cols, head)
        return {"columns": cols, "format": fmt, "rows": int(pl.scan_parquet(path).select(pl.len()).collect().item()), "sample": head.head(3).to_dicts()}
    if _looks_headerless(path):
        return {"columns": [], "format": "headerless_bars", "rows": None, "sample": []}
    if path.stat().st_size == 0:
        raise ValueError("the file is empty")
    src = path
    tmp = None
    if name.endswith(".gz"):
        tmp = Path(tempfile.mkstemp(suffix=".csv")[1])
        with gzip.open(path, "rb") as f, open(tmp, "wb") as o:
            o.write(b"".join(f.readline() for _ in range(40)))
        src = tmp
    try:
        head = pl.read_csv(src, n_rows=30, infer_schema_length=30, truncate_ragged_lines=True, ignore_errors=True, separator=_separator(src))
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    return {"columns": head.columns, "format": detect(head.columns, head), "rows": None, "sample": head.head(3).to_dicts()}


def inspect(path: str) -> dict:
    """What is at `path` and how it would be imported. Reads headers only."""
    p = Path(path).expanduser()
    if not p.exists():
        raise ValueError(f"nothing exists at {p}")
    files, total = [], 0
    for name, size in _members(p)[:2000]:
        fp = Path(name)
        total += size
        if fp.suffix.lower() == ".zip":
            with zipfile.ZipFile(fp) as z:
                infos = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(SUFFIXES)]
                if len(infos) > MAX_MEMBERS:
                    raise UnsafeArchive(f"{fp.name} holds {len(infos):,} files, above the limit of {MAX_MEMBERS:,}")
                for i in infos:  # refused here, before the import is even offered
                    _check_member(f"{fp.name}:{i.filename}", i.file_size, i.compress_size)
                shown = None
                for i in infos[:1]:
                    with tempfile.TemporaryDirectory() as td:
                        out = Path(td) / Path(i.filename).name
                        with z.open(i) as src, open(out, "wb") as dst:
                            dst.write(src.read(1_000_000))  # the header and first rows are enough to recognise the layout
                        shown = _peek(out) if not out.name.lower().endswith((".parquet", ".pq")) else None
                files.append({"path": name, "archive": True, "members": len(infos), "bytes": size, "uncompressed_bytes": sum(i.file_size for i in infos), "format": (shown or {}).get("format"),
                              "columns": (shown or {}).get("columns", [])[:40], "first_member": infos[0].filename if infos else None})
        else:
            try:
                pk = _peek(fp)
            except Exception as e:  # noqa: BLE001 - one unreadable file of a folder is listed with the reason, the others are shown
                files.append({"path": name, "archive": False, "bytes": size, "format": None, "columns": [], "rows": None, "sample": [], "why": R.why_not(e)})
                continue
            files.append({"path": name, "archive": False, "bytes": size, "format": pk["format"], "columns": pk["columns"][:40], "rows": pk["rows"], "sample": pk["sample"]})
    for f in files:
        fm = FORMATS.get(f["format"] or "")
        f["label"] = fm["label"] if fm else "Not recognised"
        f["kind"] = fm["kind"] if fm else None
    known = [f for f in files if f["kind"]]
    kinds = sorted({f["kind"] for f in known})
    return {"path": str(p), "files": known, "unrecognised": [{"path": f["path"], "columns": f["columns"], "why": f.get("why")} for f in files if not f["kind"]][:20], "bytes": total, "kinds": kinds,
            "formats": {k: FORMATS[k]["label"] for k in FORMATS},
            "note": ("Trade bars are stored as trade prints and are never read as bid/ask quotes." if "option_trades" in kinds else "") or ("Quotes with a single timestamp per session are stored as end-of-day: they cannot price intraday entries." if "option_quotes" in kinds else "")}


# ----------------------------------------------------------------------------- normalisation
def _to_ts(expr: pl.Expr, dtype, tz: str) -> pl.Expr:
    if dtype == pl.String:
        e = expr.str.strip_chars().str.to_datetime(strict=False, time_unit="us")
        return e.dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null").dt.convert_time_zone("UTC")
    if dtype in (pl.Int64, pl.Int32, pl.UInt64, pl.Float64):
        return pl.when(expr > 10**17).then(pl.from_epoch(expr.cast(pl.Int64), time_unit="ns")).when(expr > 10**14).then(pl.from_epoch(expr.cast(pl.Int64), time_unit="us")) \
            .when(expr > 10**11).then(pl.from_epoch(expr.cast(pl.Int64), time_unit="ms")).otherwise(pl.from_epoch(expr.cast(pl.Int64), time_unit="s")).dt.replace_time_zone("UTC")
    if dtype == pl.Date:
        return expr.cast(pl.Datetime("us")).dt.replace_time_zone(tz).dt.convert_time_zone("UTC")
    if isinstance(dtype, pl.Datetime):
        return (expr.dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null") if dtype.time_zone is None else expr).dt.convert_time_zone("UTC")
    raise ValueError(f"cannot read a timestamp from a column of type {dtype}")


def _eod_ts(d: pl.Expr) -> pl.Expr:
    """16:00 New York on the given date, in UTC (early closes are handled by the engine's calendar, not here)."""
    return (d.cast(pl.Datetime("us")) + pl.duration(hours=16)).dt.replace_time_zone("America/New_York", ambiguous="earliest").dt.convert_time_zone("UTC")


def _date(expr: pl.Expr, dtype) -> pl.Expr:
    if dtype == pl.String:
        e = expr.str.strip_chars()
        return pl.coalesce(e.str.to_date("%Y-%m-%d", strict=False), e.str.to_date("%m/%d/%Y", strict=False), e.str.to_date("%Y%m%d", strict=False), e.str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False))
    if dtype in (pl.Int64, pl.Int32):
        return expr.cast(pl.String).str.to_date("%Y%m%d", strict=False)
    return expr.cast(pl.Date, strict=False)


def _dated(columns: list[str]) -> list[str]:
    """The columns of a layout that hold dates, the one that says when the prices are of first."""
    at = {c.strip().strip("[]").strip().lower(): c for c in columns}
    first = next((at[c] for c in ("quote_date", "quotedate", *TS_COLS) if c in at and c not in ("time", "t")), None)
    return [c for c in (first, *(at[c] for c in (*EXP_COLS, "exdate") if c in at)) if c]


def _date_texts(path: Path, fmt: str, peek: dict) -> list[pl.Series]:
    """Every different date with two numbers before its year that a text file gives, column by column. Nothing for dates written year first, which its
    first rows show, and for a Parquet file, whose dates are dates."""
    if path.name.lower().endswith((".parquet", ".pq")) or fmt in ("polygon_options", "polygon_stocks", "databento_ohlcv", "stooq"):
        return []
    two = r"^\s*(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
    cols = ["date", "ts"] if fmt == "headerless_bars" else [c for c in _dated(peek["columns"]) if any(re.match(two, str(r.get(c) or "")) for r in peek["sample"])]
    out: dict[str, pl.Series] = {}
    for b in _batches(path, fmt, cols) if cols else ():
        for c in cols:
            if c in b.columns and b[c].dtype == pl.String:
                u = b[c].str.extract(two).drop_nulls().unique()
                out[c] = pl.concat([out[c], u]).unique() if c in out else u
    return list(out.values())


def _order(files: list[tuple[str, list[pl.Series]]], vendor: bool, way: str | None) -> R.Order:
    """How the dates of all files of one layout are written: a vendor, and a program, writes them all the same way. Every file says it with its own dates;
    one that cannot is read as the others are, and a vendor's layout nothing decides is read month first, as these American vendors write it."""
    found = [(name, R.order_of(cols, True, way)) for name, cols in files if cols]
    ways = {o.way for _, o in found if o.way and any(v for v in o.readings.values())}
    if len(ways) > 1:
        a, b = next(n for n, o in found if o.way == "mdy"), next(n for n, o in found if o.way == "dmy")
        raise ValueError(f"{a} writes its dates month first and {b} writes them day first. Import them one by one")
    asked = next((o for _, o in found if o.open), None)
    if ways:
        k = next(iter(ways))
        said = next((o for _, o in found if o.way and o.words), None)
        return R.Order(k, False, (said or R.Order()).example, (said or R.Order()).readings, (said or R.Order()).words)
    if asked is not None and vendor:
        return R.Order("mdy", False, asked.example, asked.readings, f"Its dates could be read two ways. They were read month first, {asked.example} as {asked.readings['mdy']['example']}, as this vendor writes them.")
    return asked or R.Order()


def _typed(df: pl.DataFrame, fmt: str, tz: str, way: str | None) -> pl.DataFrame:
    """A batch with its dates put year first and, in an open layout, its times and numbers read from the text."""
    df = df.with_columns([R.iso(c, way) for c in (("date", "ts") if fmt == "headerless_bars" else _dated(df.columns)) if c in df.columns and df[c].dtype == pl.String])
    if fmt not in OPEN:
        return df
    df = df.rename({c: c.strip().lower() for c in df.columns})
    clock = next((c for c in ("time", "quote_time") if c in df.columns and df[c].dtype in (pl.String, pl.Time) and not df[c].cast(pl.String).str.contains(r"\d[-/.]\d").any()), None)
    if clock and (d := next((c for c in DAY_COLS if c in df.columns), None)):  # a day in one column and its time in another
        from strata.data.importers import _clock_text
        df = df.with_columns((df[d].cast(pl.String).str.strip_chars() + " " + _clock_text(df[clock])).alias("ts")).drop(clock, d)
    for c in [c for c in (*TS_COLS, *EXP_COLS) if c in df.columns and df[c].dtype == pl.String]:
        s = df[c].str.strip_chars()
        some = s.drop_nulls()
        if some.len() == 0:
            typed = pl.Series(c, [None] * df.height, dtype=pl.Date)
        elif some.str.len_chars().max() <= 10 and not some.str.contains(r"^\d{9,10}$").all():
            typed = R.days_of(s)
        else:
            t = table.times(pl.DataFrame({"ts": s}), tz)
            at = t.ts.drop_nulls().dt.convert_time_zone(tz).dt.time()
            typed = (t.day if at.len() and at.n_unique() == 1 and at[0].hour == at[0].minute == 0 else t.ts).alias(c)      # "Jan 5, 2026" is a day
        df = df.with_columns(typed.alias(c))
    prices, others = [c for c in _PRICES if c in df.columns], [c for c in _NUMBERS if c in df.columns]
    text = [c for c in (*prices, *others) if df[c].dtype == pl.String]
    df = df.with_columns([pl.col(c).str.strip_chars().str.replace(r"^([-+]?)\$\s*", "${1}").alias(c) for c in text])
    return table.numbers(df, prices, others)


def normalise(df: pl.DataFrame, fmt: str, tz: str = "America/New_York", symbol: str | None = None) -> tuple[pl.DataFrame, str | None]:
    """One batch in a vendor layout -> the store's columns. Returns (frame, symbol found in the data)."""
    df = df.rename({c: c.strip().lower() for c in df.columns})
    t = df.schema
    found = None
    f = pl.Float64

    def num(c):
        return pl.col(c).cast(f, strict=False)

    def first(names):
        return next((c for c in names if c in df.columns), None)

    if fmt == "optionsdx":
        df = df.rename({c: c.strip(" []") for c in df.columns})
        t = df.schema
        ts = pl.from_epoch(pl.col("quote_unixtime").cast(pl.Int64, strict=False), time_unit="s").dt.replace_time_zone("UTC")
        exp = _date(pl.col("expire_date"), t["expire_date"])
        und = num("underlying_last") if "underlying_last" in df.columns else pl.lit(None, dtype=f)
        parts = []
        for r, p in (("C", "c"), ("P", "p")):
            opt = lambda n: num(f"{p}_{n}") if f"{p}_{n}" in df.columns else pl.lit(None, dtype=f)  # noqa: E731
            if f"{p}_size" in df.columns:  # "10 x 250": contracts bid x contracts offered
                sz = pl.col(f"{p}_size").cast(pl.String, strict=False).str.extract_groups(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")
                bsz, asz = sz.struct.field("1").cast(pl.Int32, strict=False), sz.struct.field("2").cast(pl.Int32, strict=False)
            else:
                bsz = asz = pl.lit(None, dtype=pl.Int32)
            parts.append(df.select(ts.alias("ts"), exp.alias("expiration"), num("strike").alias("strike"), pl.lit(r).alias("right"), opt("bid").alias("bid"), opt("ask").alias("ask"),
                                   bsz.alias("bid_size"), asz.alias("ask_size"), opt("last").alias("last"), opt("volume").alias("volume"),
                                   opt("iv").alias("iv"), opt("delta").alias("delta"), opt("gamma").alias("gamma"), opt("theta").alias("theta"), opt("vega").alias("vega"), und.alias("underlying_price")))
        out = pl.concat(parts)
    elif fmt in ("cboe_eod", "cboe_interval"):
        found = str(df["underlying_symbol"][0]).lstrip("^") if df.height else None
        if fmt == "cboe_eod":
            ts, bid, ask = _eod_ts(_date(pl.col("quote_date"), t["quote_date"])), num("bid_eod"), num("ask_eod")
            und = ((num("underlying_bid_eod") + num("underlying_ask_eod")) / 2) if "underlying_bid_eod" in df.columns else pl.lit(None, dtype=f)
        else:
            ts, bid, ask = _to_ts(pl.col("quote_datetime"), t["quote_datetime"], tz), num("bid"), num("ask")
            und = ((num("underlying_bid") + num("underlying_ask")) / 2) if "underlying_bid" in df.columns else pl.lit(None, dtype=f)
        opt = lambda n, alt=None: num(n) if n in df.columns else (num(alt) if alt and alt in df.columns else pl.lit(None, dtype=f))  # noqa: E731
        out = df.select(ts.alias("ts"), _date(pl.col("expiration"), t["expiration"]).alias("expiration"), num("strike").alias("strike"), pl.col("option_type").cast(pl.String).alias("right"), bid.alias("bid"), ask.alias("ask"),
                        opt("trade_volume").alias("volume"), opt("open_interest").alias("open_interest"), opt("implied_volatility_1545", "implied_volatility").alias("iv"), opt("delta_1545", "delta").alias("delta"),
                        opt("gamma_1545", "gamma").alias("gamma"), opt("theta_1545", "theta").alias("theta"), opt("vega_1545", "vega").alias("vega"), und.alias("underlying_price"))
    elif fmt == "historicaloptiondata":
        found = str(df["underlying"][0]) if df.height else None
        opt = lambda n: num(n) if n in df.columns else pl.lit(None, dtype=f)  # noqa: E731
        out = df.select(_eod_ts(_date(pl.col("quotedate"), t["quotedate"])).alias("ts"), _date(pl.col("expiration"), t["expiration"]).alias("expiration"), num("strike").alias("strike"), pl.col("type").cast(pl.String).alias("right"),
                        num("bid").alias("bid"), num("ask").alias("ask"), opt("volume").alias("volume"), opt("openinterest").alias("open_interest"), opt("impliedvol").alias("iv"), opt("delta").alias("delta"),
                        opt("gamma").alias("gamma"), opt("theta").alias("theta"), opt("vega").alias("vega"), opt("underlying_last").alias("underlying_price"))
    elif fmt == "wrds_optionmetrics":
        # the academic export: strikes are in thousandths of a dollar, and `symbol` is the OPTION's symbol, so the underlying comes from ticker / root
        sym_col = first(("ticker", "root"))
        found = str(df[sym_col][0]).strip() if sym_col and df.height else None
        opt = lambda n: num(n) if n in df.columns else pl.lit(None, dtype=f)  # noqa: E731
        out = df.select(_eod_ts(_date(pl.col("date"), t["date"])).alias("ts"), _date(pl.col("exdate"), t["exdate"]).alias("expiration"), (num("strike_price") / 1000).alias("strike"), pl.col("cp_flag").cast(pl.String).alias("right"),
                        num("best_bid").alias("bid"), num("best_offer").alias("ask"), opt("volume").alias("volume"), opt("open_interest").alias("open_interest"), opt("impl_volatility").alias("iv"), opt("delta").alias("delta"),
                        opt("gamma").alias("gamma"), opt("theta").alias("theta"), opt("vega").alias("vega"), pl.lit(None, dtype=f).alias("underlying_price"))
    elif fmt in ("dolthub", "thetadata_eod", "generic_option_quotes"):
        sym_col = first(("act_symbol", "root", "underlying", "underlying_symbol"))
        found = str(df[sym_col][0]) if sym_col and df.height else None
        tc = first(TS_COLS)
        if tc is None:
            raise ValueError("no date or timestamp column")
        daily = t[tc] == pl.Date or (t[tc] == pl.String and df.height and len(str(df[tc][0]).strip()) <= 10) or (t[tc] in (pl.Int64, pl.Int32) and df.height and 19000101 <= int(df[tc][0] or 0) <= 21001231)
        ts = _eod_ts(_date(pl.col(tc), t[tc])) if daily else _to_ts(pl.col(tc), t[tc], tz)
        ec, rc = first(EXP_COLS), first(RIGHT_COLS)
        opt = lambda *ns: next((num(n) for n in ns if n in df.columns), pl.lit(None, dtype=f))  # noqa: E731
        out = df.select(ts.alias("ts"), _date(pl.col(ec), t[ec]).alias("expiration"), num("strike").alias("strike"), pl.col(rc).cast(pl.String).alias("right"), num("bid").alias("bid"), num("ask").alias("ask"),
                        opt("volume", "vol").alias("volume"), opt("open_interest", "oi", "openinterest").alias("open_interest"), opt("iv", "implied_volatility", "impliedvol").alias("iv"), opt("delta").alias("delta"),
                        opt("gamma").alias("gamma"), opt("theta").alias("theta"), opt("vega").alias("vega"), opt("underlying_price", "underlying_last", "spot").alias("underlying_price"))
        if fmt == "thetadata_eod" and df.height and (df["strike"].cast(f, strict=False).max() or 0) > 100_000:
            out = out.with_columns(pl.col("strike") / 1000)  # ThetaData quotes strikes in tenths of a cent
    elif fmt in ("polygon_options", "databento_ohlcv", "generic_option_trades"):
        oc = "ticker" if fmt == "polygon_options" else "symbol" if fmt == "databento_ohlcv" else first(OCC_COLS)
        tc = "window_start" if fmt == "polygon_options" else "ts_event" if fmt == "databento_ohlcv" else first(TS_COLS)
        occ = pl.col(oc).cast(pl.String).str.to_uppercase().str.replace("^O:", "").str.replace_all(" ", "")
        g = occ.str.extract_groups(r"^([A-Z][A-Z0-9.]{0,5}?)(\d{2})(\d{2})(\d{2})([CP])(\d{8})$")
        px = (lambda c: num(c) / 1e9) if (fmt == "databento_ohlcv" and df.height and t["close"] in (pl.Int64, pl.Int32)) else num  # Databento's raw prices are fixed-point 1e-9
        out = df.select(_to_ts(pl.col(tc), t[tc], tz).alias("ts"), occ.alias("occ"), g.struct.field("1").alias("_root"),
                        (pl.lit("20") + g.struct.field("2") + g.struct.field("3") + g.struct.field("4")).str.to_date("%Y%m%d", strict=False).alias("expiration"),
                        (g.struct.field("6").cast(f, strict=False) / 1000).alias("strike"), g.struct.field("5").alias("right"), px("open").alias("open"), px("high").alias("high"), px("low").alias("low"), px("close").alias("close"),
                        num("volume").cast(pl.Int64, strict=False).alias("volume"), (num("transactions").cast(pl.Int64, strict=False) if "transactions" in df.columns else pl.lit(None, dtype=pl.Int64)).alias("trades"))
        roots = out["_root"].drop_nulls().unique().to_list()
        found = (symbol or (roots[0] if len(roots) == 1 else None))
        if symbol:
            out = out.filter(pl.col("_root").str.replace(r"\d$", "") == symbol.upper())
        out = out.drop("_root")
    elif fmt in ("polygon_stocks", "generic_bars", "yahoo", "stooq", "headerless_bars"):
        if fmt == "stooq":
            df = df.rename({c: c.strip("<>") for c in df.columns})
            found = str(df["ticker"][0]).split(".")[0].upper() if df.height else None
            if "time" in df.columns and df.height and int(df["time"].cast(pl.Int64, strict=False).max() or 0) > 0:
                df = df.with_columns((pl.col("date").cast(pl.String) + pl.col("time").cast(pl.String).str.zfill(6)).str.to_datetime("%Y%m%d%H%M%S", strict=False).alias("_ts"))
                tz = "Europe/Warsaw" if tz == "America/New_York" else tz  # Stooq intraday files are stamped in Warsaw time
            else:
                df = df.with_columns(pl.col("date").cast(pl.String).str.to_date("%Y%m%d", strict=False).alias("_ts"))
            tc = "_ts"
            df = df.rename({"vol": "volume"}) if "vol" in df.columns else df
        elif fmt == "polygon_stocks":
            tc = "window_start"
            if symbol:
                df = df.filter(pl.col("ticker") == symbol.upper())
            found = symbol or (str(df["ticker"][0]) if df.height else None)
        else:
            tc = next(c for c in TS_COLS if c in df.columns)
            if tc == "date" and "time" in df.columns and t["date"] == pl.String:
                df = df.with_columns((pl.col("date").str.strip_chars() + pl.lit(" ") + pl.col("time").cast(pl.String).str.strip_chars()).alias("_ts"))
                tc = "_ts"
        t = df.schema
        daily = t[tc] == pl.Date or (t[tc] == pl.String and df.height and len(str(df[tc][0]).strip()) <= 10)
        if daily:
            out = df.select(_date(pl.col(tc), t[tc]).alias("date"), num("open").alias("open"), num("high").alias("high"), num("low").alias("low"), num("close").alias("close"),
                            (num("volume") if "volume" in df.columns else pl.lit(None, dtype=f)).alias("volume"))
        else:
            out = df.select(_to_ts(pl.col(tc), t[tc], tz).alias("ts"), num("open").alias("open"), num("high").alias("high"), num("low").alias("low"), num("close").alias("close"),
                            (num("volume") if "volume" in df.columns else pl.lit(None, dtype=f)).alias("volume"))
    else:
        raise ValueError(f"unknown layout {fmt}")
    return out, (found.upper() if isinstance(found, str) and found else None)


# ----------------------------------------------------------------------------- streaming
def _batches(path: Path, fmt: str, only: list[str] | None = None):
    name = path.name.lower()
    if name.endswith((".parquet", ".pq")):
        import pyarrow.parquet as pq
        pf = pq.ParquetFile(path)
        for b in pf.iter_batches(batch_size=BATCH):
            yield pl.from_arrow(b)
        return
    src, tmp = path, None
    if name.endswith(".gz"):
        tmp = Path(tempfile.mkstemp(suffix=".csv")[1])
        _gunzip_to(path, tmp)
        src = tmp
    try:
        kw = {"infer_schema_length": 5000, "truncate_ragged_lines": True, "ignore_errors": True, "separator": _separator(src)}
        if fmt in OPEN:  # as text: a price like 1,100.50 is a number, and a guess made from the first rows would lose it
            kw = {"infer_schema": False, "truncate_ragged_lines": True, "separator": kw["separator"]}
        if fmt == "headerless_bars":
            with open(src, "rt", errors="replace") as f:
                n = len(re.split(r"[,;\t]", f.readline().strip()))
            cols = ["date", "time", "open", "high", "low", "close", "volume"][:n] if n >= 7 else ["ts", "open", "high", "low", "close", "volume"][:n]
            kw.update(has_header=False, new_columns=cols)
        # the streaming engine reads the file in pieces; rows are handed on in order, BATCH at a time
        lf = pl.scan_csv(src, **kw)
        if only is not None:
            lf = lf.select([c for c in only if c in lf.collect_schema().names()])
        for b in lf.collect_batches(chunk_size=BATCH, maintain_order=True):
            if b.height:
                yield b
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def _plain_files(path: Path, workdir: Path):
    """Every plain file to import; archive members are extracted one at a time into `workdir`."""
    for name, _size in _members(path):
        fp = Path(name)
        if fp.suffix.lower() == ".zip":
            with zipfile.ZipFile(fp) as z:
                infos = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(SUFFIXES)]
                if len(infos) > MAX_MEMBERS:
                    raise UnsafeArchive(f"{fp.name} holds {len(infos):,} files, above the limit of {MAX_MEMBERS:,}")
                for i in infos:
                    _check_member(f"{fp.name}:{i.filename}", i.file_size, i.compress_size)
                    if shutil.disk_usage(workdir).free < i.file_size * 1.2 + 2 ** 28:
                        raise UnsafeArchive(f"not enough free disk space to extract {i.filename} ({i.file_size / 2 ** 20:,.0f} MB)")
                    out = workdir / Path(i.filename.replace("\\", "/")).name  # the base name only: no member path is honoured
                    try:
                        with z.open(i) as src, open(out, "wb") as dst:
                            _bounded_copy(src, dst, i.file_size + (1 << 20), i.filename)
                        yield out, f"{fp.name}:{i.filename}"
                    finally:
                        out.unlink(missing_ok=True)
        else:
            yield fp, fp.name


def session_window(part: pl.DataFrame, d: date) -> tuple[str, dict]:
    """Which part of the session a day of quote snapshots covers. A file of intraday snapshots that stops at noon is
    a PARTIAL session however many rows it has: an exit priced after its last snapshot has no observation behind it.
    One snapshot a day (end-of-day data) is complete by its own definition."""
    from strata.core import calendar as cal
    ts = part["ts"].unique().sort()
    if ts.len() <= 1:
        return "complete", {}
    et = ts.dt.convert_time_zone("America/New_York")
    mins = (et.dt.hour().cast(pl.Int32) * 60 + et.dt.minute().cast(pl.Int32)).to_list()
    step = max(1, int(ts.diff().drop_nulls().dt.total_seconds().median() // 60))
    try:
        o, c = cal.session_bounds(d)
        o_m, c_m = o.hour * 60 + o.minute, c.hour * 60 + c.minute
    except Exception:  # noqa: BLE001 - not a trading day in the calendar: reported by the coverage audit, not here
        o_m, c_m = 570, 960
    first, last = mins[0], mins[-1]
    expected = max(1, (c_m - o_m) // step + 1)
    info = {"first_snapshot": f"{first // 60:02d}:{first % 60:02d}", "last_snapshot": f"{last // 60:02d}:{last % 60:02d}", "interval_minutes": step, "expected_snapshots": expected}
    partial = first > o_m + 2 * step or last < c_m - 2 * step or len(mins) < expected * 0.8
    return ("partial" if partial else "complete"), info


class _DayWriter:
    """Writes option rows per session, carrying the trailing (possibly incomplete) session
    across batches and merging a session that shows up again later in the input."""

    def __init__(self, store: MarketStore, sym: str, provider: str, kind: str, source: str, describe: dict | None = None, dry: bool = False):
        self.dry, self.twice = dry, 0
        self.store, self.sym, self.provider, self.kind, self.source = store, sym, provider, kind, source
        self.describe = describe or {}
        self.underlying: list[pl.DataFrame] = []  # (ts, price) the quote file itself reports for the underlying at each snapshot
        self.carry: pl.DataFrame | None = None
        self.written: dict[date, int] = {}
        self.partial: dict[date, dict] = {}
        self.rows = 0
        self.peak_buffer = 0

    def add(self, df: pl.DataFrame, final: bool = False):
        if self.carry is not None and not self.carry.is_empty():
            df = pl.concat([self.carry, df], how="diagonal_relaxed") if df is not None and not df.is_empty() else self.carry
        self.carry = None
        if df is None or df.is_empty():
            return
        df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("_d"))
        self.peak_buffer = max(self.peak_buffer, df.height)
        last = df["_d"].max()
        if not final:
            self.carry = df.filter(pl.col("_d") == last).drop("_d")
            df = df.filter(pl.col("_d") != last)
        for (d,), part in sorted(df.partition_by("_d", as_dict=True).items(), key=lambda kv: kv[0]):
            self._write(d, part.drop("_d"))

    def _write(self, d: date, part: pl.DataFrame):
        if self.kind == "option_quotes":
            n = part.height
            part = part.unique(subset=["ts", "expiration", "strike", "right"], keep="last", maintain_order=True)
            self.twice += n - part.height
        if self.dry:
            self.written[d] = self.written.get(d, 0) + part.height
            self.rows += part.height
            return
        if self.kind == "option_quotes":
            if d in self.written:
                old = self.store.read_option_day(self.sym, d, "quote", self.provider)
                if old is not None:
                    part = pl.concat([old, part], how="diagonal_relaxed").unique(subset=["ts", "expiration", "strike", "right"], keep="last")
            status, info = session_window(part, d)
            self.store.write_option_day(self.sym, d, part, provider=self.provider, source=self.source, status=status, session_info=info, **self.describe)
            if info and "underlying_price" in part.columns:
                self.underlying.append(part.select("ts", "underlying_price").drop_nulls().unique(subset=["ts"], keep="first"))
            if status == "partial":
                self.partial[d] = info
        else:
            idx = part.group_by("occ").agg(pl.col("expiration").first(), pl.col("strike").first(), pl.col("right").first(), pl.len().alias("bars"), pl.col("volume").sum().alias("volume"))
            rows = [{"date": d, "occ": r["occ"], "expiration": r["expiration"], "strike": r["strike"], "right": r["right"], "status": "ok", "bars": r["bars"], "volume": r["volume"]} for r in idx.to_dicts()]
            con = idx.select("occ", "expiration", "strike", "right").with_columns(pl.lit(self.sym).alias("underlying"), pl.lit("imported file").alias("source"), pl.col("occ").str.extract(r"^([A-Z][A-Z0-9.]*?)\d{6}[CP]", 1).alias("root"),
                                                                                  pl.col("occ").str.contains(r"^[A-Z.]+\d\d{6}[CP]").alias("adjusted"))
            self.store.write_option_bars(self.sym, self.provider, part, rows, con, source=self.source, complete_chain=True)
        self.written[d] = self.written.get(d, 0) + part.height
        self.rows += part.height


def underlying_from_snapshots(snaps: pl.DataFrame) -> tuple[pl.DataFrame, str] | None:
    """Bars for the underlying from the last price an option-quote file reports at each snapshot.

    A snapshot at 09:35 is the price at 09:35, so it CLOSES the bar that started at 09:30 and the previous snapshot
    opens it. Nothing is known about the price between two snapshots: high and low are set to the larger and smaller
    of the two, which understates the true range. The dataset says so, and a target can only be seen at a snapshot."""
    from strata.core import calendar as cal
    s = snaps.unique(subset=["ts"], keep="first").sort("ts")
    if s.height < 3:
        return None
    step = int(s["ts"].diff().drop_nulls().dt.total_seconds().median() or 0)
    res = next((k for k, v in INTRADAY_SECONDS.items() if abs(v - step) <= max(15, v * 0.1)), None)
    if res is None:
        return None
    secs = INTRADAY_SECONDS[res]
    s = s.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("_d"), pl.col("ts").dt.truncate(f"{secs}s").alias("_t"))
    rows = []
    for (d,), part in s.partition_by("_d", as_dict=True, maintain_order=True).items():
        try:
            o = cal.session_bounds(d)[0]
        except Exception:  # noqa: BLE001
            continue
        t, px = part["_t"].to_list(), part["underlying_price"].to_list()
        for i in range(1, len(t)):
            if (t[i] - t[i - 1]).total_seconds() > secs * 1.5 or t[i - 1] < o:
                continue  # a gap in the snapshots is a gap in the bars, not a long bar
            rows.append((t[i - 1], px[i - 1], max(px[i - 1], px[i]), min(px[i - 1], px[i]), px[i], None))
    if not rows:
        return None
    return pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC")), pl.col("volume").cast(pl.Float64)), res


class _NoSymbol(ValueError):
    """The files name no symbol and none was given: nothing can be stored, whatever else they hold."""


INTRADAY_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "60m": 3600}


def import_path(path: str, symbol: str | None = None, fmt: str | dict | None = None, tz: str = "America/New_York", provider: str = "import", store: MarketStore | None = None, progress=None, should_cancel=None,
                describe: dict | None = None, source_label: str | None = None, order: str | None = None, dry: bool = False) -> dict:
    """Stream every recognised file at `path` into the store. Returns a report of what was written, what was left out and why, and the peak number of
    rows held in memory. `dry`: read and check everything and store nothing. `order`: "mdy" or "dmy", the way somebody said the dates are written; where
    nothing in the files tells, a dry run returns the question in `ask`, and an import is refused. A job hands `fmt` on as it got it, so the layout may
    come as {"layout", "order", "dry"}."""
    if isinstance(fmt, dict):
        order, dry, fmt = fmt.get("order") or order, bool(fmt.get("dry")) or dry, fmt.get("layout")
    store = store or MarketStore()
    p = Path(path).expanduser()
    if not p.exists():
        raise ValueError(f"nothing exists at {p}")
    total_bytes = max(1, sum(s for _, s in _members(p)))
    done_bytes = 0
    rep = {"path": str(p), "provider": provider, "dry": dry, "files": [], "rows_in": 0, "rows_written": 0, "rejected": {}, "sessions": 0, "symbols": [], "skipped": [], "peak_rows_in_memory": 0}
    writers: dict[tuple, _DayWriter] = {}
    bars: dict[tuple[str, str], list[pl.DataFrame]] = {}  # (symbol, length of the bars)
    by_file: list[tuple[dict, dict[str, pl.DataFrame]]] = []  # what is said of a file of price bars, and its bars by symbol
    daily: dict[str, list[pl.DataFrame]] = {}
    seen: set[date] = set()

    def reject(why, n):
        if n:
            rep["rejected"][why] = rep["rejected"].get(why, 0) + int(n)

    def sifted(df: pl.DataFrame, why: pl.Expr) -> pl.DataFrame:
        good, left = R.sift(df, why)
        for k, n in R.in_words(left).items():
            reject(k, n)
        return good

    def cancelled():
        if should_cancel and should_cancel():
            raise InterruptedError("import cancelled")

    with tempfile.TemporaryDirectory(prefix="strata-import-") as td:
        # first how the dates of all the files are written: read as they are met, one file could be read the other way round than the next
        texts: dict[str, list[tuple[str, list[pl.Series]]]] = {}
        layout: dict[int, str] = {}
        for i, (fp, label) in enumerate(_plain_files(p, Path(td))):
            cancelled()
            try:
                pk = _peek(fp)
                f_fmt = fmt or pk["format"]
                if not f_fmt:
                    rep["skipped"].append({"file": label, "reason": "its columns are none Strata knows"})
                    continue
                texts.setdefault(f_fmt, []).append((label, _date_texts(fp, f_fmt, pk)))
                layout[i] = f_fmt
            except (UnsafeArchive, InterruptedError):
                raise
            except Exception as e:  # noqa: BLE001 - a file that cannot be read is named, and the others are read
                rep["skipped"].append({"file": label, "reason": R.why_not(e)})
        ways = {f: _order(files, f not in OPEN, order) for f, files in texts.items()}
        ask = next((o for o in ways.values() if o.open), None)
        if ask is not None:
            if dry:
                return {**rep, "ask": ask.as_dict()}
            raise R.TwoReadings(ask)
        rep["notes"] = [o.words for o in ways.values() if o.words]
        for i, (fp, label) in enumerate(_plain_files(p, Path(td))):
            cancelled()
            if i not in layout:
                continue
            f_fmt = layout[i]
            kind = FORMATS[f_fmt]["kind"]
            n_in = n_out = 0
            mine: dict[str, list[pl.DataFrame]] = {}
            try:
                for b in _batches(fp, f_fmt):
                    cancelled()
                    n_in += b.height
                    out, found = normalise(_typed(b, f_fmt, tz, ways[f_fmt].way), f_fmt, tz, symbol)
                    sym = (symbol or found or "").upper()
                    if not sym:
                        raise _NoSymbol(f"{label} does not say whose prices it holds: write the symbol")
                    if kind == "option_quotes":
                        out = out.with_columns(pl.col("right").cast(pl.String).str.strip_chars().str.to_uppercase().str.slice(0, 1), pl.col("ts").dt.convert_time_zone(R.NY).dt.date().alias("_d"))
                        out = sifted(out, R.why_no_quote(R.shut_days(out["_d"]))).drop("_d")
                        if "iv" in out.columns and out.height and (out["iv"].drop_nulls().max() or 0) > 5:
                            out = out.with_columns(pl.col("iv") / 100)
                        writers.setdefault((sym, kind), _DayWriter(store, sym, provider, kind, source_label or str(p), describe, dry)).add(out)
                    elif kind == "option_trades":
                        from strata.data.providers.sources import validate_trade_bars
                        whole = out.drop_nulls(["ts", "occ", "close", "expiration"])
                        reject("the time, the contract or the price is missing", out.height - whole.height)
                        clean, st = validate_trade_bars(whole)
                        for k in ("outside_session", "invalid_price", "duplicates"):
                            reject({"outside_session": "bars outside the regular session", "invalid_price": "bars with inconsistent or non-positive prices", "duplicates": "duplicate bars"}[k], st[k])
                        writers.setdefault((sym, kind), _DayWriter(store, sym, provider, kind, source_label or str(p), describe, dry)).add(clean)
                        out = clean
                    else:
                        by_day = "date" in out.columns
                        out = out.with_columns((pl.col("date") if by_day else pl.col("ts").dt.convert_time_zone(R.NY).dt.date()).alias("_d"))
                        out = sifted(out, R.why_no_bar(R.shut_days(out["_d"]), by_day))
                        if not by_day:
                            from strata.data.importers import _regular_session
                            out, outside = _regular_session(out)
                            reject(R.WORDS["outside"], outside)
                        seen |= set(out["_d"].unique().to_list()) if by_day else set()
                        out = out.drop("_d", strict=False)
                        (daily if by_day else mine).setdefault(sym, []).append(out)
                    n_out += out.height
                    if sym not in rep["symbols"] and sym not in mine:
                        rep["symbols"].append(sym)
            except (_NoSymbol, UnsafeArchive, InterruptedError):
                raise
            except Exception as e:  # noqa: BLE001 - what is wrong with one file is said, and the others are read
                rep["skipped"].append({"file": label, "reason": R.why_not(e) + (f" (after {n_in:,} rows)" if n_out and not mine else "")})
                continue
            done_bytes += fp.stat().st_size if fp.exists() else 0
            entry = {"file": label, "format": f_fmt, "label": FORMATS[f_fmt]["label"], "rows_in": n_in, "rows_kept": n_out}
            if mine:
                by_file.append((entry, {sym: pl.concat(parts) for sym, parts in mine.items()}))
            else:
                rep["files"].append(entry)
                rep["rows_in"] += n_in
            if progress:
                progress(min(0.95, done_bytes / total_bytes), f"{label}: {n_in:,} rows")
    # The length of price bars is told file by file, since a folder can hold one-minute and five-minute bars of a symbol side by side; first by the files with enough
    # rows, which then vouch for those with a few, such as the four hourly bars of a shortened day
    told: dict[str, set[str]] = {}
    for _, held in by_file:
        for sym, m in held.items():
            if R.steps(m["ts"]).len() >= R.FEW:
                try:
                    told.setdefault(sym, set()).add(R.bar_length(m["ts"]))
                except ValueError:
                    pass  # said below, for the file it is true of
    for entry, held in by_file:
        try:
            lengths = {sym: R.bar_length(m["ts"], told.get(sym, ())) for sym, m in held.items()}
        except ValueError as e:
            rep["skipped"].append({"file": entry["file"], "reason": str(e)})
            continue
        rep["files"].append(entry)
        rep["rows_in"] += entry["rows_in"]
        for sym, m in held.items():
            bars.setdefault((sym, lengths[sym]), []).append(m)
            if sym not in rep["symbols"]:
                rep["symbols"].append(sym)
            seen |= set(m["ts"].dt.convert_time_zone(R.NY).dt.date().unique().to_list())
    for (sym, kind), w in writers.items():
        w.add(pl.DataFrame(), final=True)
        reject(R.WORDS["twice_contract"], w.twice)
        seen |= set(w.written)
        rep["rows_written"] += w.rows
        rep["sessions"] += len(w.written)
        if w.partial:  # intraday snapshot files that do not span the session are reported, never passed off as whole days
            rep.setdefault("partial_sessions", {}).update({d.isoformat(): {"symbol": sym, **info} for d, info in w.partial.items()})
        rep["peak_rows_in_memory"] = max(rep["peak_rows_in_memory"], w.peak_buffer)
        if kind == "option_quotes" and w.written and not dry:
            from strata.data.derived import derive_iv_history
            try:
                derive_iv_history(store, sym)
            except Exception as e:  # noqa: BLE001
                rep.setdefault("warnings", []).append(f"implied-volatility history could not be derived for {sym}: {str(e)[:100]}")
        rep.setdefault("ranges", {})[f"{sym} {kind}"] = [min(w.written).isoformat(), max(w.written).isoformat()] if w.written else None
        if kind == "option_quotes" and w.underlying:
            # the file reports the underlying's last price at each snapshot: keep it as its own, clearly described dataset
            der = underlying_from_snapshots(pl.concat(w.underlying))
            if der is not None:
                ub, res = der
                store.write_bars(sym, res, ub, provider=provider, source=source_label or str(p), label=f"{sym} price at each option snapshot ({provider})",
                                 limitations=["Not trade bars: the underlying's last price as reported in an option-quote file at each snapshot. Open and close are consecutive snapshots; "
                                              "the high and low between them were not observed and are understated, so a level can only be seen at a snapshot.",
                                              "Feed and exchange coverage are not stated by the file."])
                rep["rows_written"] += ub.height
                rep["underlying_from_snapshots"] = {"symbol": sym, "resolution": res, "bars": ub.height, "note": "high and low between snapshots are not observed"}
    for sym, parts in daily.items():
        d = pl.concat(parts)
        n, d = d.height, d.unique(subset=["date"], keep="last").sort("date")
        reject(R.WORDS["twice_day"], n - d.height)
        if d.is_empty():
            continue
        if not dry:
            store.write_daily(sym, d, provider=provider, source=str(p))
        rep["rows_written"] += d.height
        rep.setdefault("ranges", {})[f"{sym} daily bars"] = [str(d["date"][0]), str(d["date"][-1])]
    for (sym, res), parts in bars.items():
        m = pl.concat(parts)
        n, m = m.height, m.unique(subset=["ts"], keep="last").sort("ts")
        reject(R.WORDS["twice_time"], n - m.height)
        if m.is_empty():
            continue
        if not dry:
            store.write_bars(sym, res, m, provider=provider, source=str(p))
        rep["rows_written"] += m.height
        rep.setdefault("ranges", {})[f"{sym} {res} bars"] = [str(m["ts"][0])[:10], str(m["ts"][-1])[:10]]
    if seen:
        rep.update(first=min(seen).isoformat(), last=max(seen).isoformat(), days=len(seen))
    if dry:
        if progress:
            progress(1.0, "done")
        return {**rep, "ask": None}
    if not rep["rows_written"]:
        why = "; ".join([f"{x['file']}: {x['reason']}" for x in rep["skipped"][:3]] + [f"{w} ({n:,} rows)" for w, n in rep["rejected"].items()])
        raise ValueError(f"no row could be stored. {why or 'The files hold none'}")
    from strata.data.store import KNOWN_SPECS, SymbolMeta
    for sym in rep["symbols"]:
        if store.symbols().get(sym) is None:
            store.upsert_symbol(SymbolMeta(symbol=sym, **KNOWN_SPECS.get(sym, {})))
        store.rebuild_manifest(sym)
    if progress:
        progress(1.0, "done")
    rep["note"] = "Imported files form their own dataset (provider \"" + provider + "\"); they never overwrite data downloaded from a provider."
    return rep


_ = (datetime, time, timezone, cal, ET)
