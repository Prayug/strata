"""Reading a user's CSV or Parquet file of futures bars into the store (design section 2.2)."""
from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl

from strata.data.store import DatasetKey, MarketStore
from strata.futures import quality, sessions, specs, table
from strata.futures import types as T

_NAMES = {"timestamp": "ts", "datetime": "ts", "date_time": "ts", "date/time": "ts", "ts_event": "ts", "ts": "ts", "time": "time", "date": "date",
          "open": "open", "o": "open", "high": "high", "h": "high", "low": "low", "l": "low", "close": "close", "c": "close", "last": "close",
          "settle": "settle", "volume": "volume", "vol": "volume", "v": "volume", "openinterest": "open_interest", "open_interest": "open_interest", "oi": "open_interest"}


def _rename(df: pl.DataFrame, columns: dict | None) -> pl.DataFrame:
    m = {}
    for c in df.columns:
        k = c.strip().lower().replace(" ", "").replace("<", "").replace(">", "")
        if k in _NAMES and _NAMES[k] not in m.values():
            m[c] = _NAMES[k]
    if columns:
        m.update({src: dst for dst, src in columns.items() if src in df.columns})  # columns = {our name: the file's name}
    return df.rename(m).select([v for v in dict.fromkeys(m.values())])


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
           "impossible": "the high and the low do not hold the other prices", "future": "the time is later than now", "too_old": "the time is before 1970"}


def _why_no_bar(df: pl.DataFrame, res: str, stamp: str, tz: str, above_zero: bool) -> pl.Expr:
    """The first reason a row cannot be a recorded bar, or null. A daily close may lie outside the day's range (a settlement does)."""
    o, h, l, c = (pl.col(x) for x in T.PRICE_COLUMNS)
    daily, now = res == "1d", datetime.now(timezone.utc)
    others_high, others_low = pl.max_horizontal(o, l) if daily else pl.max_horizontal(o, l, c), o if daily else pl.min_horizontal(o, c)
    begins = pl.col("ts") - pl.duration(seconds=T.BAR_SIZES[res] if stamp == "end" and not daily else 0)
    later = begins.dt.convert_time_zone(tz if tz != "UTC" else T.NY).dt.date() > sessions.trade_date_of(now) if daily else begins > now
    return (pl.when(~pl.col("_given")).then(pl.lit("no_time")).when(pl.col("ts").is_null()).then(pl.lit("no_such_time"))
            .when(~pl.all_horizontal([x.is_finite().fill_null(False) for x in (o, h, l, c)])).then(pl.lit("unreadable"))
            .when(pl.lit(above_zero) & (pl.min_horizontal(o, h, l, c) <= 0)).then(pl.lit("not_above_zero"))
            .when((h < others_high) | (l > others_low)).then(pl.lit("impossible"))
            .when(later).then(pl.lit("future")).when(pl.col("ts").dt.year() < 1970).then(pl.lit("too_old")).otherwise(pl.lit(None)))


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
    return df.unique("ts", keep="last", maintain_order=True).sort("ts").drop("_row", "_why", "_given"), found, counts


def _whose(columns: list[pl.Series], ts: pl.Series, root: str, kind: str, sid: str, file: str) -> list[tuple[str, int, str]]:
    """What the columns that name each row's instrument say against the choices made: refused when two of them trade at the same times, because one
    series can hold only one of them; said when the name is another instrument's or another contract month's, when it is that of a history joined
    from months and one month was chosen, or when there are several one after the other. Where no row says a month, the file's own name can."""
    out: dict[str, tuple[str, int, str]] = {}
    month = False  # a row says which contract month it is, or that it is of a joined history
    for who in columns:
        names = who.drop_nulls().unique().sort().to_list()
        listed = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        month = month or any(table.month_of(n, root) for n in names)
        if len(names) > 1:
            at = pl.DataFrame({"ts": ts, "who": who}).drop_nulls().group_by("ts").agg(pl.col("who").n_unique())
            if (at["who"] > 1).any():
                raise ValueError(f"it holds {len(names)} instruments at the same times ({listed}), and Strata stores one at a time. Keep the rows of one of them, or make a file of each")
        other = sorted({r for n in names if (r := table.root_of(n)) and r != root})
        if other:
            out.setdefault("other_name", ("other_name", len(names), f"the file names its rows {listed}, and you chose {root}: storing it here would mix the prices of {' and '.join(other)} into {root}"))
        elif len(names) > 1 and kind == "contract":
            out.setdefault("several_names", ("several_names", len(names), f"the file holds {len(names)} contracts one after the other ({listed}), and you chose one contract month: their prices would be stored as one contract's"))
        elif names and kind == "contract" and (said := _other_month(names[0], root, sid)):
            out.setdefault(said[0], (said[0], 1, f"the file names its rows {names[0]}, {said[1]}"))
    if kind == "contract" and not month and (name := table.month_in_name(file, root)) and (said := _other_month(name, root, sid)):
        out.setdefault(said[0], (said[0], 1, f"the file's name says {name}, {said[1]}"))
    return list(out.values())


def _other_month(name: str, root: str, sid: str) -> tuple[str, str] | None:
    """(kind of finding, words) when a name is not that of the contract month chosen."""
    said, chosen = table.month_of(name, root), specs.parse_series(sid)
    if said == "joined":
        return "joined_name", ("a name for contract months joined into one history, and you chose one contract month: where it goes from one month to the next, the difference between the "
                               "two would count as a move of the price")
    if said is None:
        return None
    month, year = said[0], int(said[1])
    if len(said[1]) < 4:  # one or two digits: the year nearest to the one chosen that ends in them
        step = 10 ** len(said[1])
        year = min((y for y in range(chosen["year"] - step, chosen["year"] + step + 1) if y % step == year), key=lambda y: abs(y - chosen["year"]))
    if (month, year) == (chosen["month"], chosen["year"]):
        return None
    words = lambda m, y: f"{date(2000, m, 1):%B} {y}"  # noqa: E731
    return "other_month", (f"which is {words(month, year)}, and you chose {sid}, {words(chosen['month'], chosen['year'])}: storing them there would put the prices of one contract month among "
                           "those of another, and the difference between the two would count as a move of the price")


def other_prices(store, dataset: str, incoming: pl.DataFrame) -> list[tuple[str, int, str]]:
    """The finding that a file's prices are far from those stored for the same instrument at the same times (its mini or its micro trades at the same
    prices): of the stored series the one farthest from it, when half of the common times are more than 5% away."""
    key, far = DatasetKey.parse(dataset), None
    same = lambda symbol: (lambda s: s.mini or s.root)(specs.get(specs.parse_series(symbol)["root"], store.m))  # noqa: E731
    col, mine = "date" if key.res == "1d" else "ts", same(key.symbol)
    for k in store.keys():
        if (k.res == "1d") != (key.res == "1d") or same(k.symbol) != mine or not (held := store.facts(k))["bars"] or held["last"] < incoming[col].min() or held["first"] > incoming[col].max():
            continue
        both = store._read_stored(k).select(col, "close").join(incoming.select(col, pl.col("close").alias("new")), on=col).filter((pl.col("close") > 0) & (pl.col("new") > 0))
        off = float((both["new"] / both["close"]).median()) - 1 if both.height >= 5 else 0.0  # type: ignore[arg-type]
        if abs(off) > .05 and (far is None or abs(off) > abs(far[0])):
            far = (off, both.height, k)
    if far is None:
        return []
    off, n, k = far
    joined = any(specs.parse_series(s)["kind"] != "contract" for s in (k.symbol, key.symbol))
    return [("other_prices", n, f"at the {n:,} times that {k.symbol} from {T.SOURCE_NAMES.get(k.provider, k.provider)} also has, this file's prices are {abs(off):.0%} {'below' if off < 0 else 'above'} it: "
                                f"one of the two holds prices of another instrument{', or prices adjusted by its provider' if joined else ''}")]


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
    # which bars get which other prices, in one short word: a storing that comes later tells by it whether they are still the same ones
    which = hashlib.sha256(prices.select(col, *(x for c in T.PRICE_COLUMNS for x in (c, f"{c}_new"))).write_csv().encode()).hexdigest()[:16] if prices.height else None
    out.update(replaced_bars=n, added_bars=incoming.height - n, kept_bars=old.height - n, other_prices=prices.height, same_prices=n - prices.height, other_prices_id=which,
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
    file = table.read(path)
    raw = _rename(file, columns)
    missing = [c for c in T.PRICE_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError(f"the file has no {', '.join(missing)} column. Its first line names {', '.join(file.columns[:12])}; columns are recognised by name: "
                         "Date, Time, Timestamp, Open, High, Low, Close or Last, Volume or Vol, OpenInterest")
    when = table.times(raw, tz)
    about = [*_whose(table.names_in(file), when.ts, root, kind, sid, Path(name or path).name), *when.found]
    df = raw.with_columns(when.ts, when.given.alias("_given"), when.day.alias("_day")).drop([c for c in ("date", "time") if c in raw.columns])
    df = table.numbers(df, list(T.PRICE_COLUMNS), [c for c in ("volume", "open_interest", "settle") if c in df.columns])
    most = df["close"].fill_nan(None).median()
    if root in T.BUILTIN_SPECS and most is not None and abs(most) > 1_000_000:  # type: ignore[arg-type, operator]
        raise ValueError(f"its prices are about {most:,.0f}, which {root} has never traded at: the file may count them in a smaller unit. Write them like 21000.25")
    if df["ts"].drop_nulls().len() == 0:
        raise ValueError("the file holds no row with a time")
    res = res or _infer_res(df["ts"].drop_nulls())
    if res not in T.BAR_SIZES:
        raise ValueError(f"unknown bar size {res!r}")
    df, found, counts = _bars_only(df, res, stamp, tz, above_zero=root in T.BUILTIN_SPECS)
    dups = counts["duplicates"]
    if kind == "contract" and contract.upper() != sid and not T.SERIES_ID.match(contract.upper()):
        sid = specs.from_two_digit(contract.upper(), df["ts"].max().date())  # a two-digit year: the one nearest the file's last bar
    df = df.with_columns(pl.col("_day").alias("date")).drop("ts", "_day") if res == "1d" else df.drop("_day")
    desc = {"series_kind": kind, "adjustment": "none" if kind in ("contract", "spot") and adjustment == "unknown" else adjustment,
            "source_file": Path(name or path).name, "source_tz": tz if when.clock is None else "the file's own", "source_stamp": stamp, "label": label or "", "duplicates_dropped": dups,
            "rows_not_stored": {k: v for k, v in counts.items() if k in _NO_BAR}}
    if kind == "provider_continuous":
        desc["rolls"] = "declared" if rolls_path else "detected"
    key = store.write_bars("import", sid, res, df, **desc)
    if rolls_path:
        rr = table.read(rolls_path, typed=True)
        tcol = next((c for c in rr.columns if c.lower() in ("ts", "timestamp", "datetime", "date", "trade_date")), None)
        if tcol is None:
            raise ValueError("the roll file needs a ts or trade_date column")
        rr = rr.with_columns(table.times(rr.select(pl.col(tcol).alias("ts")), tz).ts)
        if rr.schema.get("trade_date") == pl.String:  # a date written out as text: the trade date of the change itself
            rr = rr.with_columns(sessions.trade_date_expr("ts").alias("trade_date"))
        own = df["date"] if res == "1d" else df.select(sessions.trade_date_expr("ts").alias("d"))["d"] if stamp == "start" else \
            df.select((pl.col("ts") - pl.duration(seconds=T.BAR_SIZES[res])).alias("ts")).select(sessions.trade_date_expr("ts").alias("d"))["d"]
        store.write_rolls(key, rr, own.min(), own.max())
    frame, info = store.load(T.SeriesRef("import", sid), res)
    rolls = store.rolls(T.SeriesRef("import", sid), res) if info.kind == "provider_continuous" else None
    rep = quality.report(frame, info, sp, duplicates_dropped=dups, rolls=rolls, first=found, about=about)
    return {"dataset": key.id, "bars": frame.height, "first": rep.get("first"), "last": rep.get("last"), "quality": rep, "clock": when.clock}
