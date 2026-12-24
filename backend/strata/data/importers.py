"""CSV / Parquet import for user-supplied datasets.

kinds:
  underlying_minutes  ts, open, high, low, close[, volume]       (bar START time; or a date and a time column)
  underlying_daily    date, open, high, low, close[, volume]
  option_quotes       ts, expiration, strike, right, bid, ask[, bid_size, ask_size, volume,
                      open_interest, iv, delta, gamma, theta, vega, underlying_price, quote_ts]
  events              date, event_type[, time, description]
  corporate_actions   ex_date, action (split|dividend)[, ratio, amount]
Timestamps without a timezone are interpreted in `tz` (default America/New_York).

`read_file` reads and checks a file and stores nothing (strata.data.rows: which way round its dates are, how its numbers are written, which rows
cannot be right and why); `import_file` does the same and stores what is left. Rows are left out and counted by reason, never fixed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from strata.core import calendar as cal
from strata.data import rows as R
from strata.data.store import DAILY_SCHEMA, DatasetKey, MarketStore, SymbolMeta, minutes_to_daily
from strata.futures import table

KINDS = {
    "underlying_minutes": ["ts", "open", "high", "low", "close"],
    "underlying_daily": ["date", "open", "high", "low", "close"],
    "option_quotes": ["ts", "expiration", "strike", "right", "bid", "ask"],
    "events": ["date", "event_type"],
    "corporate_actions": ["ex_date", "action"],
}
_STAMP = {"timestamp": "ts", "datetime": "ts", "date_time": "ts", "date/time": "ts", "ts_event": "ts"}
_BAR = {"o": "open", "h": "high", "l": "low", "c": "close", "last": "close", "close/last": "close", "price": "close", "vol": "volume", "vol.": "volume", "v": "volume"}
# the usual other names of a column, by what the file holds: "time" is a stamp beside prices and the hour of an event
ALIASES = {
    "underlying_minutes": {**_STAMP, **_BAR, "day": "date"},
    "underlying_daily": {**_STAMP, **_BAR, "day": "date", "trade_date": "date"},
    "option_quotes": {**_STAMP, "quote_datetime": "ts", "quote_time": "time", "quote_date": "date", "quotedate": "date", "expiry": "expiration", "expiration_date": "expiration", "exp": "expiration",
                      "option_type": "right", "type": "right", "cp": "right", "call_put": "right", "strike_price": "strike", "bid_price": "bid", "ask_price": "ask", "offer": "ask",
                      "implied_volatility": "iv", "impl_vol": "iv", "underlying": "underlying_price", "underlying_last": "underlying_price", "active_underlying_price": "underlying_price",
                      "oi": "open_interest", "vol": "volume", "v": "volume"},
    "events": {"event": "event_type", "type": "event_type", "name": "event_type", "day": "date"},
    "corporate_actions": {"date": "ex_date", "exdate": "ex_date", "ex-date": "ex_date", "type": "action", "dividend": "amount", "cash": "amount"},
}
_OPTION_NUMBERS = ("bid_size", "ask_size", "last", "volume", "open_interest", "iv", "delta", "gamma", "theta", "vega", "underlying_price")


@dataclass
class Read:
    """A file as it was read: nothing of it is stored yet."""
    kind: str
    symbol: str | None
    input_rows: int
    df: pl.DataFrame                                       # the rows that can be right, in the store's columns
    left: dict[str, int]                                   # why a row was left out (a key of rows.WORDS) -> how many
    order: R.Order
    notes: list[str] = field(default_factory=list)
    res: str | None = None                                 # the length of its bars

    def days(self) -> pl.Series:
        c = {"underlying_daily": "date", "events": "date", "corporate_actions": "ex_date"}.get(self.kind)
        return (self.df[c] if c else self.df["ts"].dt.convert_time_zone(R.NY).dt.date()).drop_nulls()

    def report(self) -> dict:
        d, left = self.days(), R.in_words(self.left)
        return {"kind": self.kind, "symbol": self.symbol, "input_rows": self.input_rows, "rows": self.df.height, "rejected": sum(self.left.values()) - self.left.get("outside", 0),
                "left_out": left, "first": d.min().isoformat() if d.len() else None, "last": d.max().isoformat() if d.len() else None, "sessions": d.n_unique(),
                "dates": self.order.as_dict(), "notes": self.notes, "resolution": self.res}


def _clock_text(s: pl.Series) -> pl.Series:
    """Times of day as text: 930, as a spreadsheet writes 0930, is 09:30."""
    t = s.cast(pl.String).str.strip_chars()
    short = t.drop_nulls()
    return t.str.zfill(4 if int(short.str.len_chars().max()) <= 4 else 6) if short.len() and short.str.contains(r"^\d{1,6}$").all() else t  # type: ignore[arg-type]


def _columns(df: pl.DataFrame, kind: str, column_map: dict | None) -> pl.DataFrame:
    """The file's columns under Strata's names. `column_map`: the file's name -> ours."""
    plain = {c: re.sub(r"\s+", "_", c.strip().strip("<>[]").strip().lower()) for c in df.columns}
    said = {k.strip().lower(): v for k, v in (column_map or {}).items()}
    out: dict[str, str] = {}
    for c, k in plain.items():
        name = said.get(c.strip().lower()) or said.get(k) or (k if k in KINDS[kind] or k in ("date", "time") else ALIASES[kind].get(k, k))
        if name not in out.values():
            out[c] = name
    df = df.select(list(out)).rename(out)
    have = set(df.columns)
    if kind in ("underlying_minutes", "option_quotes") and "ts" not in have and have & {"date", "time"}:
        one = df["date"].cast(pl.String) + " " + _clock_text(df["time"]) if {"date", "time"} <= have else df["date" if "date" in have else "time"]
        df = df.with_columns(one.alias("ts"))
    if kind == "underlying_daily" and "date" not in have and have & {"ts", "time"}:
        df = df.rename({"ts" if "ts" in have else "time": "date"})
    missing = [c for c in KINDS[kind] if c not in df.columns]
    if missing:
        raise ValueError(f"the file has no column for {', '.join(missing)}. Its first line names {', '.join(str(c) for c in plain)}"[:400])
    return df


def _numbers(df: pl.DataFrame, prices: list[str], others: list[str]) -> pl.DataFrame:
    """Prices and amounts as numbers: 1,100.50 is a number, and so is $1,100.50."""
    text = [c for c in (*prices, *others) if df[c].dtype == pl.String]
    return table.numbers(df.with_columns([pl.col(c).str.replace(r"^([-+]?)\$\s*", "${1}").alias(c) for c in text]), prices, others)


def _stamps(df: pl.DataFrame, col: str, tz: str) -> pl.Series:
    """The moments a column gives, in UTC."""
    ts = table.times(df.select(pl.col(col).alias("ts")), tz).ts
    odd = ts.drop_nulls().filter((ts.drop_nulls().dt.year() < 1980) | (ts.drop_nulls().dt.year() >= 2100))
    if odd.len():
        raise ValueError(f"{odd.len()} of {df.height} values of `{col}` fall outside the years 1980 to 2099 (first: {odd[0]}); the file's time "
                         "stamps could not be read, so nothing was imported. Epoch numbers are read as seconds, milliseconds, microseconds or "
                         "nanoseconds by their size; text needs a date and a time.")
    return ts.alias(col)


def read_file(path: str, kind: str, symbol: str | None, tz: str = R.NY, column_map: dict | None = None, order: str | None = None) -> Read:
    """What a file says and which of its rows cannot be right. Nothing is stored. Raises rows.TwoReadings when its dates can be read two ways and
    nothing in it tells which (`order`: "mdy" or "dmy", the way somebody chose), and ValueError, in words, for a file that cannot be read."""
    if kind not in KINDS:
        raise ValueError(f"unknown import kind {kind}; expected one of {list(KINDS)}")
    if kind != "events" and not symbol:
        raise ValueError("write the symbol whose prices these are, for example SPY" if kind != "corporate_actions" else "write the symbol these splits and dividends are of, for example SPY")
    raw = _columns(R.read(path), kind, column_map)
    n = raw.height
    dated = {"underlying_minutes": ["ts"], "underlying_daily": ["date"], "option_quotes": ["ts", "expiration"], "events": ["date"], "corporate_actions": ["ex_date"]}[kind]
    if raw[dated[0]].null_count() == n:
        raise ValueError("none of its rows gives a date" if kind != "underlying_minutes" else "none of its rows gives a time")
    way = R.order_of([raw[c] for c in dated], trades=kind not in ("events", "corporate_actions"), way=order)
    if way.open:
        raise R.TwoReadings(way)
    df = raw.with_columns([R.iso(c, way.way) for c in dated if raw[c].dtype == pl.String])
    notes, left, res = [way.words] if way.words else [], {}, None
    if kind in ("underlying_minutes", "underlying_daily"):
        df = _numbers(df, ["open", "high", "low", "close"], ["volume"] if "volume" in df.columns else [])
        if kind == "underlying_daily":
            df = df.with_columns(R.days_of(df["date"]))
            most = df["date"].drop_nulls().value_counts()["count"].median() if df["date"].drop_nulls().len() else 0
            if most and most >= 3:  # type: ignore[operator]
                raise ValueError(f"it holds about {most:.0f} rows a day. Choose “Prices by the minute” for it")
            df = df.with_columns(pl.col("date").alias("_d"))
        else:
            df = df.with_columns(_stamps(df, "ts", tz))
            local = df["ts"].drop_nulls().dt.convert_time_zone(tz).dt.time()
            if local.len() > 1 and local.n_unique() == 1:
                raise ValueError("it gives one row a day and no times. Choose “Daily prices” for it")
            df = df.with_columns(pl.col("ts").dt.convert_time_zone(R.NY).dt.date().alias("_d"))
        df, left = R.sift(df, R.why_no_bar(R.shut_days(df["_d"]), kind == "underlying_daily"))
        if kind == "underlying_minutes":
            df, outside = _regular_session(df)
            res = R.bar_length(df["ts"])
            if outside:
                left["outside"] = outside
        df = R.once(df, ["date" if kind == "underlying_daily" else "ts"], "twice_day" if kind == "underlying_daily" else "twice_time", left)
    elif kind == "option_quotes":
        df = _numbers(df, ["strike", "bid", "ask"], [c for c in _OPTION_NUMBERS if c in df.columns])
        df = df.with_columns(_stamps(df, "ts", tz), R.days_of(df["expiration"]), pl.col("right").cast(pl.String).str.strip_chars().str.to_uppercase().str.slice(0, 1))
        if (at := df["ts"].drop_nulls().dt.convert_time_zone(tz).dt.time()).len() and (at == at.dtype.to_python().min).all():  # type: ignore[attr-defined]
            from strata.data.bulk import _eod_ts
            df = df.with_columns(_eod_ts(pl.col("ts").dt.convert_time_zone(tz).dt.date()).cast(pl.Datetime("us", "UTC")).alias("ts"))
            notes.append("The file gives days and no times: its bids and offers are taken as those of the close, 16:00 New York time.")
        if "quote_ts" in df.columns:
            df = df.with_columns(_stamps(df, "quote_ts", tz) if df["quote_ts"].null_count() < n else pl.lit(None, dtype=pl.Datetime("us", "UTC")).alias("quote_ts"))
        df = df.with_columns(pl.col("ts").dt.convert_time_zone(R.NY).dt.date().alias("_d"))
        df, left = R.sift(df, R.why_no_quote(R.shut_days(df["_d"])))
        df = R.once(df, ["ts", "expiration", "strike", "right"], "twice_contract", left)
        if "iv" in df.columns and (df["iv"].drop_nulls().max() or 0) > 5:  # percent -> decimal
            df = df.with_columns(pl.col("iv") / 100)
    elif kind == "events":
        df = df.with_columns(R.days_of(df["date"]), *[pl.col(c).cast(pl.String).str.strip_chars() for c in ("event_type", "description") if c in df.columns])
        if "time" in df.columns:
            df = df.with_columns(pl.col("time").cast(pl.String).str.strip_chars().str.replace(r"^(\d{1,2}:\d{2}):00(\.0+)?$", "${1}").str.replace(r"^(\d:\d{2})$", "0${1}"))
        df, left = R.sift(df.with_columns(pl.col("date").alias("_d")), R.why_no_event())
        df = R.once(df, [c for c in ("date", "event_type", "time") if c in df.columns], "twice_event", left)
    else:
        for c in ("ratio", "amount"):
            if c not in df.columns:
                df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias(c))
        df = _numbers(df, ["ratio", "amount"], []).with_columns(R.days_of(df["ex_date"]), pl.col("action").cast(pl.String).str.strip_chars().str.to_lowercase())
        df = df.with_columns(pl.col("ex_date").alias("_d"))
        df, left = R.sift(df, R.why_no_action(R.shut_days(df["_d"])))
        df = R.once(df, ["ex_date", "action"], "twice_event", left)
    return Read(kind, symbol, n, df.drop([c for c in ("_d", "time" if kind != "events" else "_d", "date" if kind in ("underlying_minutes", "option_quotes") else "_d") if c in df.columns]), left, way, notes, res)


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


def _of_minutes(store: MarketStore, symbol: str, prov: str) -> pl.DataFrame:
    """The daily prices that the stored one-minute bars of an import make."""
    whole = _whole_sessions(_regular_session(store.read_minutes(symbol, provider=prov))[0])
    return minutes_to_daily(whole) if not whole.is_empty() else pl.DataFrame(schema=DAILY_SCHEMA)


def _made_daily(store: MarketStore, symbol: str, prov: str) -> pl.DataFrame:
    """The daily prices of an import that its one-minute bars made: a stored day with exactly the prices of its stored minutes. The others came from a file of
    daily prices, and what is taken out with the one leaves the other alone."""
    if not any(k.provider == prov for k in store.datasets(symbol, "underlying", res="1d")):
        return pl.DataFrame(schema=DAILY_SCHEMA)
    daily, made = store.read_daily(symbol, provider=prov), _of_minutes(store, symbol, prov)
    return daily.join(made, on=["date", "open", "high", "low", "close"], how="semi") if not made.is_empty() else daily.clear()


def _take_out(store: MarketStore, r: Read, prov: str) -> bool:
    """Removes what earlier imports of this kind stored for the symbol, and the daily prices that were made from it."""
    gone, stays = _held(store, r, prov), None
    if r.kind == "underlying_daily":
        stays = _of_minutes(store, r.symbol, prov)  # also of days whose prices the daily file had replaced: a day with minutes keeps a daily price
    elif r.kind == "underlying_minutes" and r.res == "1m" and gone:
        made = _made_daily(store, r.symbol, prov)
        if not made.is_empty():
            stays = store.read_daily(r.symbol, provider=prov).join(made, on="date", how="anti")
            gone += [k for k in store.datasets(r.symbol, "underlying", res="1d") if k.provider == prov]
    for k in gone:
        if k.res == "1d" and stays is not None and not stays.is_empty():
            store.write_daily(r.symbol, stays, provider=prov, instead=True)
        else:
            store.remove_dataset(k)
    return bool(gone)


def _held(store: MarketStore, r: Read, prov: str) -> list[DatasetKey]:
    """The stored datasets this file would be merged into: those an earlier import of the same kind made for the symbol."""
    if r.kind == "option_quotes":
        k = store.option_dataset(r.symbol, "quote", prov)
        return [k] if k is not None and k.provider == prov else []
    if r.kind not in ("underlying_daily", "underlying_minutes"):
        return []
    want = "1d" if r.kind == "underlying_daily" else r.res or "1m"
    return [k for k in store.datasets(r.symbol, "underlying") if k.provider == prov and k.res == want]


def _held_days(store: MarketStore, r: Read, prov: str) -> set[date]:
    if r.kind == "option_quotes":
        return set(store.option_days(r.symbol, "quote", prov)) if _held(store, r, prov) else set()
    if r.kind == "underlying_daily":
        return set(store.read_daily(r.symbol, provider=prov)["date"].to_list()) - set(_made_daily(store, r.symbol, prov)["date"].to_list()) if _held(store, r, prov) else set()
    if r.kind == "underlying_minutes" and _held(store, r, prov):
        b = store.read_bars(r.symbol, r.res or "1m", provider=prov)
        return set(b["ts"].dt.convert_time_zone(R.NY).dt.date().unique().to_list()) if not b.is_empty() else set()
    return set()


def look(path: str, kind: str, symbol: str | None, tz: str = R.NY, order: str | None = None, store: MarketStore | None = None, column_map: dict | None = None, provider: str = "import") -> dict:
    """What a file says, and what storing it would do. Nothing is stored. `ask`: its dates can be read two ways and the file does not tell which."""
    try:
        r = read_file(path, kind, symbol, tz, column_map, order)
    except R.TwoReadings as e:
        return {"ask": e.order.as_dict(), "kind": kind, "symbol": symbol}
    store, out = store or MarketStore(), r.report()
    was = _held_days(store, r, provider)
    here = set(r.days().unique().to_list())
    return {"ask": None, **out, "stored_before": {"days": len(was), "same_days": len(was & here), "first": min(was).isoformat(), "last": max(was).isoformat(), "closed": sum(R.closed(d) for d in was)} if was else None}


def import_file(path: str, kind: str, symbol: str | None, tz: str = R.NY, column_map: dict | None = None,
                meta: dict | None = None, store: MarketStore | None = None, progress=None, order: str | None = None) -> dict:
    """Read, check and store a file. `order`: "mdy" or "dmy" when somebody said which way round its dates are. `meta["fresh"]`: what earlier imports
    of this kind stored for the symbol is removed first, so that only this file's rows are left of them."""
    meta = dict(meta or {})
    order, fresh = order or meta.pop("order", None), bool(meta.pop("fresh", False))
    store = store or MarketStore()
    prov = str(meta.get("provider") or "import")  # imported files form their own dataset; they never overwrite a provider's
    r = read_file(path, kind, symbol, tz, column_map, order)
    df, symbol = r.df, r.symbol
    report: dict = {**r.report(), "provider": prov}
    if df.is_empty():
        why = "; ".join(f"{w} ({n})" for w, n in report["left_out"].items())
        raise ValueError(f"no row of the file could be stored: {why or 'it holds none'}. Nothing was changed")
    if fresh:
        report["replaced"] = _take_out(store, r, prov)
    note = [*r.notes]
    if kind == "underlying_minutes":
        res = r.res or "1m"
        outside = r.left.get("outside", 0)
        if res == "1m":
            store.write_minutes(symbol, df, provider=prov, source=str(path))
            # the daily record is made only from regular-session bars of sessions the bars span; a partly covered session gets none
            stored, _ = _regular_session(store.read_minutes(symbol, provider=prov))
            whole = _whole_sessions(stored)
            if not whole.is_empty():
                store.write_daily(symbol, minutes_to_daily(whole), provider=prov, source=str(path))
            imported = set(df["ts"].dt.convert_time_zone(R.NY).dt.date().unique().to_list())
            have = set(whole["ts"].dt.convert_time_zone(R.NY).dt.date().unique().to_list()) if not whole.is_empty() else set()
            report["sessions_without_daily_bar"] = sorted(d.isoformat() for d in imported - have)[:40]
        else:
            store.write_bars(symbol, res, df, provider=prov, source=str(path))
        report["outside_session"] = outside
        if outside:
            note.append(f"{outside} row{'s were' if outside != 1 else ' was'} outside the regular session (before 09:30, or at or after the close) and left out.")
    elif kind == "underlying_daily":
        store.write_daily(symbol, df, provider=prov, source=str(path))
        note.append("Daily prices only: a time of day and same-day options need prices by the minute.")
    elif kind == "option_quotes":
        parts = df.with_columns(pl.col("ts").dt.convert_time_zone(R.NY).dt.date().alias("_d")).partition_by("_d", as_dict=True)
        from strata.data.bulk import session_window
        for i, ((d,), part) in enumerate(sorted(parts.items(), key=lambda kv: kv[0])):
            part = part.drop("_d")
            # a session may come in several files (calls and puts, one expiration per file): merge with what is stored,
            # and judge from the merged snapshots whether the session is whole, as the archive importer does
            old = store.read_option_day(symbol, d, "quote", prov) if _held(store, r, prov) else None
            if old is not None and not old.is_empty():
                part = pl.concat([old, part], how="diagonal_relaxed").unique(subset=["ts", "expiration", "strike", "right"], keep="last")
            status, info = session_window(part, d)
            store.write_option_day(symbol, d, part, provider=prov, source=str(path), status=status, session_info=info)
            if progress:
                progress((i + 1) / len(parts), f"wrote {d}")
        from strata.data.derived import derive_iv_history
        derive_iv_history(store, symbol)
    elif kind == "events":
        store.write_events(df.with_columns(pl.lit("import").alias("source") if "source" not in df.columns else pl.col("source")))
    elif kind == "corporate_actions":
        # the store writes the whole list of a symbol: what a source gave stays, and a row of the file takes the place of one of the same day
        old = store.read_corporate_actions(symbol)
        both = pl.concat([old, df.select([pl.col(c).cast(t, strict=False) for c, t in old.schema.items() if c in df.columns])], how="diagonal_relaxed") if not old.is_empty() else df
        store.write_corporate_actions(symbol, both.unique(subset=["ex_date", "action"], keep="last", maintain_order=True))
    if note:
        report["note"] = " ".join(note)
    if symbol and kind != "events":
        cur = store.symbols().get(symbol)
        if cur is None:
            from strata.data.store import KNOWN_SPECS
            m = SymbolMeta(symbol=symbol, **KNOWN_SPECS.get(symbol, {}))
            for k, v in meta.items():
                if hasattr(m, k) and k != "provider":
                    setattr(m, k, v)
            store.upsert_symbol(m)
        store.rebuild_manifest(symbol)
    return report
