"""Reading a user's CSV or Parquet file of futures bars into the store (design section 2.2)."""
from __future__ import annotations

import re
import shutil
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl

from strata.data.store import DatasetKey, MarketStore
from strata.futures import quality, sessions, specs
from strata.futures import types as T

_NAMES = {"timestamp": "ts", "datetime": "ts", "date_time": "ts", "ts": "ts", "time": "time", "date": "date",
          "open": "open", "o": "open", "high": "high", "h": "high", "low": "low", "l": "low", "close": "close", "c": "close", "last": "close",
          "settle": "settle", "volume": "volume", "vol": "volume", "v": "volume", "openinterest": "open_interest", "open_interest": "open_interest", "oi": "open_interest"}
_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y%m%d %H:%M:%S",
            "%Y%m%d %H%M%S", "%Y-%m-%d", "%m/%d/%Y", "%Y%m%d")


def _rename(df: pl.DataFrame, columns: dict | None) -> pl.DataFrame:
    m = {}
    for c in df.columns:
        k = c.strip().lower().replace(" ", "").replace("<", "").replace(">", "")
        if k in _NAMES and _NAMES[k] not in m.values():
            m[c] = _NAMES[k]
    if columns:
        m.update({src: dst for dst, src in columns.items() if src in df.columns})  # columns = {our name: the file's name}
    return df.rename(m).select([v for v in dict.fromkeys(m.values())])


def _parse_dt(s: pl.Series) -> pl.Series:
    if s.dtype.is_temporal():
        return s.cast(pl.Datetime("us")) if s.dtype != pl.Date else s.cast(pl.Datetime("us"))
    if s.dtype.is_integer():
        v = int(s.drop_nulls()[0])
        unit = "ms" if v > 10**11 else "s"
        return pl.from_epoch(s, unit).cast(pl.Datetime("us"))
    s = s.cast(pl.String).str.strip_chars()
    for fmt in _FORMATS:
        out = s.str.to_datetime(fmt, strict=False, time_unit="us")
        if out.null_count() == s.null_count():
            return out
    out = s.str.to_datetime(strict=False, time_unit="us")
    if out.null_count() > s.null_count():
        # F-159: name the first value that could not be read and its row, not the first value of the file
        bad = (out.is_null() & s.is_not_null()).arg_true()
        row = int(bad[0]) if bad.len() else 0
        raise ValueError(f"cannot read the time on data row {row + 1} of the file ({s[row]!r}); a time is written like 2026-12-01 09:30")
    return out


def _read(path: str) -> pl.DataFrame:
    p = Path(path)
    if p.suffix.lower() in (".parquet", ".pq"):
        return pl.read_parquet(p)
    return pl.read_csv(p, infer_schema_length=10000, try_parse_dates=False)


def _infer_res(ts: pl.Series) -> str:
    d = ts.sort().diff().drop_nulls().dt.total_seconds()
    d = d.filter(d > 0)
    if d.len() == 0:
        raise ValueError("the file holds one time only, so the length of its bars cannot be told")
    common = int(d.mode().min())
    if common >= 86400:
        return "1d"
    name = next((k for k, v in T.BAR_SIZES.items() if v == common), None)
    if name is None:
        raise ValueError(f"the commonest gap between bars is {common} seconds, which is not a bar size Strata stores ({', '.join(T.BAR_SIZES)})")
    return name


# why a row of a file is not stored: it cannot be a recorded bar
_NO_BAR = {"no_time": "no time is given", "no_such_time": "the time does not exist in {tz}, where the clocks went forward over it",
           "unreadable": "a price is missing or is not a number", "not_above_zero": "a price is at or below 0",
           "impossible": "the high and the low do not hold the other prices", "future": "the time is later than now"}


def _why_no_bar(df: pl.DataFrame, res: str, stamp: str, tz: str, above_zero: bool) -> pl.Expr:
    """The first reason a row cannot be a recorded bar, or null. A daily close may lie outside the day's range (a settlement does)."""
    o, h, l, c = (pl.col(x) for x in T.PRICE_COLUMNS)
    daily, now = res == "1d", datetime.now(timezone.utc)
    others_high, others_low = pl.max_horizontal(o, l) if daily else pl.max_horizontal(o, l, c), o if daily else pl.min_horizontal(o, c)
    begins = pl.col("ts") - pl.duration(seconds=T.BAR_SIZES[res] if stamp == "end" and not daily else 0)
    later = begins.dt.convert_time_zone(tz if tz != "UTC" else T.NY).dt.date() > sessions.trade_date_of(now) if daily else begins > now
    return (pl.when(pl.col("_written").is_null()).then(pl.lit("no_time")).when(pl.col("ts").is_null()).then(pl.lit("no_such_time"))
            .when(~pl.all_horizontal([x.is_finite().fill_null(False) for x in (o, h, l, c)])).then(pl.lit("unreadable"))
            .when(pl.lit(above_zero) & (pl.min_horizontal(o, h, l, c) <= 0)).then(pl.lit("not_above_zero"))
            .when((h < others_high) | (l > others_low)).then(pl.lit("impossible"))
            .when(later).then(pl.lit("future")).otherwise(pl.lit(None)))


def _bars_only(df: pl.DataFrame, res: str, stamp: str, tz: str, above_zero: bool) -> tuple[pl.DataFrame, list[tuple[str, int, str]], dict]:
    """The rows that are bars, one a time, and what was left out: as findings in words and as counts. Rows that are no bar go before the last copy
    of a repeated time is kept, so that an unreadable copy never takes the place of a good bar."""
    df = df.with_row_index("_row", offset=1).with_columns(_why_no_bar(df, res, stamp, tz, above_zero).alias("_why"))
    found, counts = [], {}
    for why, words in _NO_BAR.items():
        bad = df.filter(pl.col("_why") == why)
        if bad.height:
            counts[why] = bad.height
            at = bad["ts"][0]
            found.append((why, bad.height, f"{bad.height} {'row is' if bad.height == 1 else 'rows are'} left out: {words.format(tz=tz)} (the first is data row {bad['_row'][0]} of the file"
                                           + (f", {at:%Y-%m-%d %H:%M} UTC)" if at is not None else ")")))
    if counts and sum(counts.values()) == df.height:
        raise ValueError(f"none of the {df.height} rows is a bar: " + "; ".join(w.split(": ", 1)[1] for _, _, w in found))
    df = df.filter(pl.col("_why").is_null())
    times = df.group_by("ts").agg(pl.len().alias("n"), pl.struct(T.PRICE_COLUMNS).n_unique().alias("k"))
    again, differ = df.height - times.height, times.filter(pl.col("k") > 1).height
    if again:
        found.append(("duplicates", again, f"{again} {'row repeats' if again == 1 else 'rows repeat'} a time the file already has, and the last copy was kept"
                      + (f"; at {differ} of those times the copies have other prices" if differ else " (every copy has the same prices)")))
    if "volume" in df.columns and (n := df.filter(pl.col("volume") < 0).height):
        found.append(("negative_volume", n, f"{n} {'bar has' if n == 1 else 'bars have'} a volume below 0: the prices were kept, the volume was not"))
        df = df.with_columns(pl.when(pl.col("volume") < 0).then(None).otherwise(pl.col("volume")).alias("volume"))
    counts.update(duplicates=again, duplicates_with_other_prices=differ)
    return df.unique("ts", keep="last", maintain_order=True).sort("ts").drop("_row", "_why", "_written"), found, counts


def tried(path: str, root: str, kind: str, spec: T.InstrumentSpec | None = None, **args) -> tuple[dict, pl.DataFrame]:
    """The same import into an empty store that is thrown away: (what import_file would answer, the bars it would write)."""
    from strata.futures.store import FuturesStore
    tmp = Path(tempfile.mkdtemp(prefix="strata-import-preview-"))
    try:
        fs = FuturesStore(MarketStore(tmp / "market"))
        got = import_file(fs, path, root, kind, spec=spec, **args)
        return got, fs._read_stored(DatasetKey.parse(got["dataset"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def merge(store, dataset: str, incoming: pl.DataFrame | None = None) -> dict | None:
    """What storing `incoming` under a dataset id does to the bars already stored there; None when none are. The file's bar takes the place of
    the stored one at every time both have (FuturesStore.write_bars); the other stored bars stay as they are."""
    key = DatasetKey.parse(dataset)
    if not (store.m.dataset_dir(key) / "dataset.json").exists():
        return None
    old = store._read_stored(key)
    if old.height == 0:
        return None
    col, d = "date" if key.res == "1d" else "ts", store.m.descriptor(key)
    out = {"dataset": dataset, "series_id": key.symbol, "res": key.res, "stored_bars": old.height, "replaced_bars": None, "added_bars": None,
           "first": old[col].min().isoformat(), "last": old[col].max().isoformat(), "source_file": d.get("source_file")}
    if incoming is None:
        return out
    both = old.join(incoming, on=col, how="inner", suffix="_new").sort(col)
    other = lambda cols: pl.any_horizontal([~pl.col(c).eq_missing(pl.col(f"{c}_new")) for c in cols if f"{c}_new" in both.columns])  # noqa: E731
    prices = both.filter(other(T.PRICE_COLUMNS))
    n = both.height
    out.update(replaced_bars=n, added_bars=incoming.height - n, kept_bars=old.height - n, other_prices=prices.height, same_prices=n - prices.height,
               changed_bars=both.filter(other([c for c in old.columns if c != col])).height,
               overlap_first=both[col].min().isoformat() if n else None, overlap_last=both[col].max().isoformat() if n else None,
               other_prices_examples=[{"time": r[col].isoformat(), "stored": [r[c] for c in T.PRICE_COLUMNS], "file": [r[f"{c}_new"] for c in T.PRICE_COLUMNS]}
                                      for r in prices.head(5).iter_rows(named=True)])
    return out


def merge_words(ex: dict | None, series_id: str, res: str, bars: int) -> str:
    """Exactly what storing a file does, in one or two sentences (`ex`: what `merge` found, None when nothing is stored under its id)."""
    size = "daily bars" if res == "1d" else f"{T.BAR_SIZES[res] // 60}-minute bars"
    if ex is None:
        return f"Nothing is stored for {series_id} ({size}) from an earlier import: storing this file makes a new series of {bars:,} bars."
    head = f"{ex['series_id']} ({ex['res']}) is already stored from an earlier import: {ex['stored_bars']:,} bars" + (f", last from the file {ex['source_file']}" if ex.get("source_file") else "")
    rep = ex.get("replaced_bars")
    if rep is None:
        return head + "; storing this file would replace the stored bars at every time the file also has, and the series would then be described as coming from this file."
    if rep == 0:
        body = f"; storing this file adds {ex['added_bars']:,} bars and replaces none, because no time is in both"
    else:
        same, other = ex["same_prices"], ex["other_prices"]
        how = "every one at other prices" if not same else "all with the same prices" if not other else f"{same:,} with the same prices and {other:,} at other prices"
        body = (f"; storing this file would replace {rep:,} of them with the file's bars at the same times ({how}), from {ex['overlap_first'][:16].replace('T', ' ')} to "
                f"{ex['overlap_last'][:16].replace('T', ' ')}{'' if res == '1d' else ' UTC'}, and add {ex['added_bars']:,}; {ex['kept_bars']:,} stored bars stay as they are")
    return head + body + ". The series would then be described as coming from this file."


def import_file(store, path: str, root: str, kind: str, res: str | None = None, contract: str | None = None, tz: str = "UTC", stamp: str = "start",
                columns: dict | None = None, adjustment: str = "unknown", rolls_path: str | None = None, label: str | None = None,
                spec: T.InstrumentSpec | None = None, name: str | None = None) -> dict:
    """`name`: the file's own name, when `path` is a copy of it. Read one CSV (with a header: one timestamp column, or separate date and time columns in `tz`) or Parquet file and store it.
    Returns {"dataset", "bars", "first", "last", "quality"}; the quality's first findings say which rows were not stored and why, and which times
    were given twice. Refuses, in words, a file whose kind it cannot honour or that holds no bar at all."""
    from zoneinfo import ZoneInfo
    root = root.upper()
    if kind not in ("contract", "provider_continuous", "spot"):
        raise ValueError(f"kind {kind!r} cannot be imported: contract, provider_continuous or spot (a built series is made by Strata, never imported)")
    if stamp not in ("start", "end"):
        raise ValueError("stamp is start or end: what the file's time of a bar means")
    if adjustment not in T.ADJUSTMENTS:
        raise ValueError(f"adjustment is one of {T.ADJUSTMENTS}")
    if spec is not None:
        specs.save_user_spec(store.m, spec)
    sp = specs.get(root, store.m)
    ZoneInfo(tz)
    if kind == "contract":
        if not contract:
            # F-148: say which box to fill, in words, with the chosen instrument's own example
            raise ValueError(f"the file was described as one dated contract, so the Contract box must name it (for example {root}Z2026 or {root}Z26); "
                             "if the file is a continuous price history instead, choose that under 'What the file holds'")
        sid = contract.upper()
        if not T.SERIES_ID.match(sid) and re.fullmatch(r"[A-Z0-9]+[FGHJKMNQUVXZ]\d{1,2}", sid):
            sid = specs.from_two_digit(sid, date.today())  # NQZ26: the year nearest to today; the file's own dates refine it below
        if not T.SERIES_ID.match(sid):
            raise ValueError(f"{contract!r} is not a contract name such as NQZ2026")
        if specs.parse_series(sid)["kind"] != "contract":
            raise ValueError(f"{contract!r} is not a dated contract")
        if specs.parse_series(sid)["root"] != root:
            raise ValueError(f"{contract} is not a contract of {root}")
    elif kind == "spot":
        sid = f"{root}.spot"
    else:
        sid = f"{root}.c" + (f".{label.lower()}" if label else "")
        if not T.SERIES_ID.match(sid):
            raise ValueError(f"label {label!r}: lower-case letters and digits, at most 16")
    raw = _rename(_read(path), columns)
    missing = [c for c in ("open", "high", "low", "close") if c not in raw.columns]
    if missing:
        raise ValueError(f"the file has no {', '.join(missing)} column (columns are recognised by name: Date, Time, Timestamp, Open, High, Low, Close/Last, Volume/Vol, OpenInterest)")
    if "ts" in raw.columns:
        ts = _parse_dt(raw["ts"])
    elif "date" in raw.columns and "time" in raw.columns:
        ts = _parse_dt(raw["date"].cast(pl.String).str.strip_chars() + " " + raw["time"].cast(pl.String).str.strip_chars())
    elif "date" in raw.columns:
        ts = _parse_dt(raw["date"])
    elif "time" in raw.columns:
        ts = _parse_dt(raw["time"])
    else:
        raise ValueError("the file has no time column (Timestamp, Datetime, or Date with or without Time)")
    written = ts
    if ts.dtype.time_zone is None:  # type: ignore[union-attr]
        ts = ts.dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null")
    ts = ts.dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC"))
    df = raw.with_columns(ts.alias("ts"), written.alias("_written")).drop([c for c in ("date", "time") if c in raw.columns])
    for c in ("open", "high", "low", "close", "volume", "open_interest", "settle"):
        if c in df.columns:
            df = df.with_columns(pl.col(c).cast(pl.Float64, strict=False))
    if df["ts"].drop_nulls().len() == 0:
        raise ValueError("the file holds no row with a time")
    res = res or _infer_res(df["ts"].drop_nulls())
    if res not in T.BAR_SIZES:
        raise ValueError(f"unknown bar size {res!r}")
    df, found, counts = _bars_only(df, res, stamp, tz, above_zero=root in T.BUILTIN_SPECS)
    dups = counts["duplicates"]
    if kind == "contract" and contract.upper() != sid and not T.SERIES_ID.match(contract.upper()):
        sid = specs.from_two_digit(contract.upper(), df["ts"].max().date())  # a two-digit year: the one nearest the file's last bar
    if res == "1d":
        # a daily bar's date is the trade date as the file wrote it (in `tz`; New York when the file gives UTC times)
        df = df.with_columns(pl.col("ts").dt.convert_time_zone(tz if tz != "UTC" else T.NY).dt.date().alias("date")).drop("ts")
    desc = {"series_kind": kind, "adjustment": "none" if kind in ("contract", "spot") and adjustment == "unknown" else adjustment,
            "source_file": Path(name or path).name, "source_tz": tz, "source_stamp": stamp, "label": label or "", "duplicates_dropped": dups,
            "rows_not_stored": {k: v for k, v in counts.items() if k in _NO_BAR}}
    if kind == "provider_continuous":
        desc["rolls"] = "declared" if rolls_path else "detected"
    key = store.write_bars("import", sid, res, df, **desc)
    if rolls_path:
        rr = _read(rolls_path)
        tcol = next((c for c in rr.columns if c.lower() in ("ts", "timestamp", "datetime", "date", "trade_date")), None)
        if tcol is None:
            raise ValueError("the roll file needs a ts or trade_date column")
        t = _parse_dt(rr[tcol])
        if t.dtype.time_zone is None:  # type: ignore[union-attr]
            t = t.dt.replace_time_zone(tz)
        rr = rr.with_columns(t.dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")).alias("ts"))
        store.write_rolls(key, rr)
    frame, info = store.load(T.SeriesRef("import", sid), res)
    rolls = store.rolls(T.SeriesRef("import", sid), res) if info.kind == "provider_continuous" else None
    rep = quality.report(frame, info, sp, duplicates_dropped=dups, rolls=rolls, first=found)
    return {"dataset": key.id, "bars": frame.height, "first": rep.get("first"), "last": rep.get("last"), "quality": rep}
