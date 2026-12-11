"""CSV / Parquet import for user-supplied datasets.

kinds:
  underlying_minutes  ts, open, high, low, close[, volume]       (bar START time)
  underlying_daily    date, open, high, low, close[, volume]
  option_quotes       ts, expiration, strike, right, bid, ask[, bid_size, ask_size, volume,
                      open_interest, iv, delta, gamma, theta, vega, underlying_price, quote_ts]
  events              date, event_type[, time, description]
  corporate_actions   ex_date, action (split|dividend)[, ratio, amount]
Timestamps without a timezone are interpreted in `tz` (default America/New_York).
Rows are validated (bid <= ask, non-negative prices, known rights) and invalid rows are
reported, never silently fixed.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import polars as pl

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta, minutes_to_daily

KINDS = {
    "underlying_minutes": ["ts", "open", "high", "low", "close"],
    "underlying_daily": ["date", "open", "high", "low", "close"],
    "option_quotes": ["ts", "expiration", "strike", "right", "bid", "ask"],
    "events": ["date", "event_type"],
    "corporate_actions": ["ex_date", "action"],
}
ALIASES = {
    "timestamp": "ts", "time": "ts", "datetime": "ts", "quote_datetime": "ts", "expiry": "expiration", "expiration_date": "expiration", "exp": "expiration",
    "option_type": "right", "type": "right", "cp": "right", "call_put": "right", "strike_price": "strike", "bid_price": "bid", "ask_price": "ask",
    "implied_volatility": "iv", "impl_vol": "iv", "underlying": "underlying_price", "underlying_last": "underlying_price", "active_underlying_price": "underlying_price",
    "oi": "open_interest", "vol": "volume", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume",
}


def _read(path: str) -> pl.DataFrame:
    p = Path(path)
    if p.suffix.lower() in (".parquet", ".pq"):
        return pl.read_parquet(p)
    return pl.read_csv(p, infer_schema_length=20000, try_parse_dates=True)


def _ts(df: pl.DataFrame, col: str, tz: str) -> pl.DataFrame:
    s = df[col]
    if s.dtype == pl.String:
        df = df.with_columns(pl.col(col).str.to_datetime(strict=False, time_unit="us"))
        s = df[col]
    if s.dtype in (pl.Int64, pl.Int32, pl.UInt64, pl.Float64):
        # the same four-unit rule as the archive importer: pandas and polars write micro- or nanoseconds, which read as
        # milliseconds land tens of thousands of years away
        from strata.data.bulk import _to_ts
        df = df.with_columns(_to_ts(pl.col(col), s.dtype, tz).alias(col))
    elif isinstance(s.dtype, pl.Datetime) and s.dtype.time_zone is None:
        df = df.with_columns(pl.col(col).dt.replace_time_zone(tz, ambiguous="earliest"))
    df = df.with_columns(pl.col(col).dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    lo, hi = pl.datetime(1980, 1, 1, time_zone="UTC"), pl.datetime(2100, 1, 1, time_zone="UTC")
    odd = df.filter(pl.col(col).is_not_null() & ((pl.col(col) < lo) | (pl.col(col) >= hi)))
    if odd.height:
        raise ValueError(f"{odd.height} of {df.height} values of `{col}` fall outside the years 1980 to 2099 (first: {odd[col][0]}); the file's time "
                         "stamps could not be read, so nothing was imported. Epoch numbers are read as seconds, milliseconds, microseconds or "
                         "nanoseconds by their size; text needs a date and a time.")
    return df


def _regular_session(df: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """Keep the bars that start inside the regular session of a trading day (09:30 to the close, 13:00 on shortened days).
    Every built-in source stores only these; pre-market and after-hours prints would otherwise become a session's open,
    high, low and official close."""
    d = df.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("_d"))
    days = [x for x in d["_d"].unique().to_list() if x is not None and cal.is_trading_day(x)]
    if not days:
        return df.clear(), df.height
    b = [cal.session_bounds(x) for x in days]
    cmap = pl.DataFrame({"_d": days, "_open": [o for o, _ in b], "_close": [c for _, c in b]}).with_columns(
        pl.col("_open").dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")), pl.col("_close").dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    keep = d.join(cmap, on="_d", how="inner").filter((pl.col("ts") >= pl.col("_open")) & (pl.col("ts") < pl.col("_close"))).drop("_d", "_open", "_close")
    return keep, df.height - keep.height


def _whole_sessions(m: pl.DataFrame) -> pl.DataFrame:
    """The 1-minute bars of the sessions they span (first bar within 15 minutes of the open, last bar's end within 15 minutes
    of the close: the test read_best_bars applies). A daily bar made from a fragment would carry a wrong high, low and close."""
    if m.is_empty():
        return m
    d = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("_d"))
    span = d.group_by("_d").agg(pl.col("ts").min().alias("_f"), pl.col("ts").max().alias("_l"))
    whole = []
    for r in span.iter_rows(named=True):
        o, c = cal.session_bounds(r["_d"])
        if r["_f"] <= o + timedelta(minutes=15) and r["_l"] + timedelta(minutes=1) >= c - timedelta(minutes=15):
            whole.append(r["_d"])
    return d.filter(pl.col("_d").is_in(whole)).drop("_d")


def import_file(path: str, kind: str, symbol: str | None, tz: str = "America/New_York", column_map: dict | None = None,
                meta: dict | None = None, store: MarketStore | None = None, progress=None) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown import kind {kind}; expected one of {list(KINDS)}")
    store = store or MarketStore()
    df = _read(path)
    df = df.rename({c: c.strip().lower() for c in df.columns})
    ren = {c: ALIASES[c] for c in df.columns if c in ALIASES and ALIASES[c] not in df.columns}
    ren.update({k.lower(): v for k, v in (column_map or {}).items() if k.lower() in df.columns})
    df = df.rename(ren)
    missing = [c for c in KINDS[kind] if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns {missing}; found {df.columns}")
    prov = str((meta or {}).get("provider") or "import")  # imported files form their own dataset; they never overwrite a provider's
    report: dict = {"kind": kind, "symbol": symbol, "input_rows": df.height, "provider": prov}
    if kind in ("underlying_minutes", "underlying_daily", "option_quotes", "corporate_actions") and not symbol:
        raise ValueError("symbol is required for this import kind")
    if kind == "underlying_minutes":
        df = _ts(df, "ts", tz)
        bad = df.filter((pl.col("high") < pl.col("low")) | (pl.col("close") <= 0))
        df = df.filter(~((pl.col("high") < pl.col("low")) | (pl.col("close") <= 0)))
        df, outside = _regular_session(df)
        if not df.is_empty():
            store.write_minutes(symbol, df, provider=prov, source=str(path))
        # the daily record is made only from regular-session bars of sessions the bars span; a partly covered session gets none
        stored, _ = _regular_session(store.read_minutes(symbol, provider=prov))
        whole = _whole_sessions(stored)
        if not whole.is_empty():
            store.write_daily(symbol, minutes_to_daily(whole), provider=prov, source=str(path))
        imported = set(df["ts"].dt.convert_time_zone("America/New_York").dt.date().unique().to_list())
        have = set(whole["ts"].dt.convert_time_zone("America/New_York").dt.date().unique().to_list()) if not whole.is_empty() else set()
        short = sorted(d.isoformat() for d in imported - have)
        report.update(rows=df.height, rejected=bad.height, outside_session=outside, sessions=len(imported), sessions_without_daily_bar=short[:40])
        if outside:
            report["note"] = (f"{outside} row{'s were' if outside != 1 else ' was'} outside the regular session (before 09:30, at or after the close, "
                              "or on a day the market was closed) and left out.")
    elif kind == "underlying_daily":
        df = df.with_columns(pl.col("date").cast(pl.Date, strict=False))
        store.write_daily(symbol, df, provider=prov, source=str(path))
        report.update(rows=df.height, rejected=0, note="daily bars only: intraday conditions and 0DTE logic need minute bars")
    elif kind == "option_quotes":
        df = _ts(df, "ts", tz)
        if "quote_ts" in df.columns:
            df = _ts(df, "quote_ts", tz)
        df = df.with_columns(pl.col("expiration").cast(pl.Date, strict=False), pl.col("right").cast(pl.String).str.to_uppercase().str.slice(0, 1))
        valid = (pl.col("bid") >= 0) & (pl.col("ask") >= pl.col("bid")) & pl.col("right").is_in(["C", "P"]) & (pl.col("strike") > 0) & pl.col("expiration").is_not_null()
        bad = df.filter(~valid)
        df = df.filter(valid)
        if "iv" in df.columns:
            mx = df["iv"].drop_nulls().max()
            if mx is not None and mx > 5:  # percent -> decimal
                df = df.with_columns(pl.col("iv") / 100)
        df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("_d"))
        parts = df.partition_by("_d", as_dict=True)
        from strata.data.bulk import session_window
        for i, ((d,), part) in enumerate(sorted(parts.items(), key=lambda kv: kv[0])):
            part = part.drop("_d")
            # a session may come in several files (calls and puts, one expiration per file): merge with what is stored,
            # and judge from the merged snapshots whether the session is whole, as the archive importer does
            old = store.read_option_day(symbol, d, "quote", prov)
            if old is not None and not old.is_empty():
                part = pl.concat([old, part], how="diagonal_relaxed").unique(subset=["ts", "expiration", "strike", "right"], keep="last")
            status, info = session_window(part, d)
            store.write_option_day(symbol, d, part, provider=prov, source=str(path), status=status, session_info=info)
            if progress:
                progress((i + 1) / len(parts), f"wrote {d}")
        from strata.data.derived import derive_iv_history
        derive_iv_history(store, symbol)
        report.update(rows=df.height, rejected=bad.height, sessions=len(parts), rejected_examples=bad.head(5).to_dicts() if bad.height else [])
    elif kind == "events":
        df = df.with_columns(pl.col("date").cast(pl.Date, strict=False), pl.lit("import").alias("source") if "source" not in df.columns else pl.col("source"))
        store.write_events(df)
        report.update(rows=df.height)
    elif kind == "corporate_actions":
        df = df.with_columns(pl.col("ex_date").cast(pl.Date, strict=False), pl.col("action").str.to_lowercase())
        store.write_corporate_actions(symbol, df)
        report.update(rows=df.height)
    if symbol and kind != "events":
        cur = store.symbols().get(symbol)
        if cur is None:
            from strata.data.store import KNOWN_SPECS
            m = SymbolMeta(symbol=symbol, **KNOWN_SPECS.get(symbol, {}))
            for k, v in (meta or {}).items():
                if hasattr(m, k) and k != "provider":
                    setattr(m, k, v)
            store.upsert_symbol(m)
        store.rebuild_manifest(symbol)
    return report
