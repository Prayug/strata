"""Reading a user's CSV or Parquet file of futures bars into the store (design section 2.2)."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import polars as pl

from strata.futures import quality, specs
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
        raise ValueError("one bar only: give `res`")
    common = int(d.mode().min())
    if common >= 86400:
        return "1d"
    name = next((k for k, v in T.BAR_SIZES.items() if v == common), None)
    if name is None:
        raise ValueError(f"the commonest gap between bars is {common} seconds, which is not a bar size Strata stores ({', '.join(T.BAR_SIZES)})")
    return name


def import_file(store, path: str, root: str, kind: str, res: str | None = None, contract: str | None = None, tz: str = "UTC", stamp: str = "start",
                columns: dict | None = None, adjustment: str = "unknown", rolls_path: str | None = None, label: str | None = None,
                spec: T.InstrumentSpec | None = None) -> dict:
    """Read one CSV (with a header: one timestamp column, or separate date and time columns in `tz`) or Parquet file and store it.
    Returns {"dataset", "bars", "first", "last", "quality"}. Refuses, in words, a file whose kind it cannot honour."""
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
    if ts.dtype.time_zone is None:  # type: ignore[union-attr]
        ts = ts.dt.replace_time_zone(tz, ambiguous="earliest", non_existent="null")
    ts = ts.dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC"))
    df = raw.with_columns(ts.alias("ts")).drop([c for c in ("date", "time") if c in raw.columns])
    for c in ("open", "high", "low", "close", "volume", "open_interest", "settle"):
        if c in df.columns:
            df = df.with_columns(pl.col(c).cast(pl.Float64, strict=False))
    if kind == "contract" and contract.upper() != sid and not T.SERIES_ID.match(contract.upper()):
        sid = specs.from_two_digit(contract.upper(), df["ts"].drop_nulls().max().date())  # a two-digit year: the one nearest the file's last bar
    res = res or _infer_res(df["ts"].drop_nulls())
    if res not in T.BAR_SIZES:
        raise ValueError(f"unknown bar size {res!r}")
    n0 = df.height
    df = df.filter(pl.col("ts").is_not_null())
    dups = df.height - df.unique("ts").height
    df = df.unique("ts", keep="last", maintain_order=True).sort("ts")
    if res == "1d":
        # a daily bar's date is the trade date as the file wrote it (in `tz`; New York when the file gives UTC times)
        df = df.with_columns(pl.col("ts").dt.convert_time_zone(tz if tz != "UTC" else T.NY).dt.date().alias("date")).drop("ts")
    desc = {"series_kind": kind, "adjustment": "none" if kind in ("contract", "spot") and adjustment == "unknown" else adjustment,
            "source_file": Path(path).name, "source_tz": tz, "source_stamp": stamp, "label": label or "", "duplicates_dropped": dups, "rows_unreadable": n0 - df.height - dups}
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
    rep = quality.report(frame, info, sp, duplicates_dropped=dups, rolls=rolls)
    return {"dataset": key.id, "bars": frame.height, "first": rep.get("first"), "last": rep.get("last"), "quality": rep}
