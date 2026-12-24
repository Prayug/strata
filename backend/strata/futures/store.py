"""Reading and writing futures bars in the market store (design section 2).

A futures dataset is an ordinary dataset of the market store with dtype `futures` (or `spot` for BTC):
datasets/<provider>/<series_id>/futures/trade/<res>/v1/data/<UTC year>.parquet (daily: data/daily.parquet). Writes go through the
store's cross-process lock, atomic files, `_note` and `commit`, so its manifests and caches see them like any other dataset.
Nothing is filled, resampled or smoothed on the way in; the quality report counts what is wrong and never repairs it.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import date, datetime, timedelta

import polars as pl

from strata.data.store import DatasetKey, MarketStore, _atomic_parquet
from strata.futures import continuous, sessions, specs
from strata.futures import types as T

PROVIDER_ORDER = ("import", "cnbc", "coinbase", "bitstamp", "yahoo", "synthetic")
_FACTS: dict[str, tuple] = {}  # FuturesStore.facts, by dataset folder: (the state of its files, what it holds)
_DAYS: dict[str, tuple] = {}   # FuturesStore.days, the same way
_ROLLS: dict[str, tuple] = {}  # FuturesStore.rolls, the same way
_LATE: dict[str, tuple] = {}   # FuturesStore.late, the same way, by dataset folder and bar size
_BEGINS: dict[tuple, tuple] = {}  # FuturesStore._begins, the same way, by dataset folder and period


def _dtype_of(series_id: str) -> str:
    return T.DTYPE_SPOT if series_id.endswith(".spot") else T.DTYPE


def _empty_frame() -> pl.DataFrame:
    return pl.DataFrame(schema=T.FRAME_SCHEMA)


def to_frame(stored: pl.DataFrame, info: T.SeriesInfo) -> pl.DataFrame:
    """The stored columns plus trade_date, series, contract, segment (0), adj (0.0 / 1.0) and bar_seconds, in T.FRAME_SCHEMA."""
    df = stored
    if "date" in df.columns and "ts" not in df.columns:  # a daily file: the bar starts at 18:00 New York the evening before its trade date
        starts = [sessions.day_span(d)[0] for d in df["date"].to_list()]
        df = df.with_columns(pl.Series("ts", starts, dtype=pl.Datetime("us", "UTC")), pl.col("date").alias("trade_date"))
    else:
        df = df.with_columns(sessions.trade_date_expr("ts").alias("trade_date"))
    for c in ("volume", "open_interest"):
        if c not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias(c))
    df = df.with_columns(pl.lit(info.series_id).alias("series"),
                         (pl.lit(info.contract) if "contract" not in df.columns else pl.col("contract")).cast(pl.String).alias("contract"),
                         (pl.lit(0) if "segment" not in df.columns else pl.col("segment")).cast(pl.Int32).alias("segment"),
                         pl.lit(1.0 if info.signal_adjust == "ratio" else 0.0).alias("adj"),
                         pl.lit(info.bar_seconds).cast(pl.Int32).alias("bar_seconds"))
    return df.select([pl.col(c).cast(t) for c, t in T.FRAME_SCHEMA.items()]).sort("ts")


def resample(frame: pl.DataFrame, info: T.SeriesInfo, bar_seconds: int) -> tuple[pl.DataFrame, T.SeriesInfo]:
    """Bars of `bar_seconds`, a whole multiple of the frame's, in buckets aligned to the UTC hour grid (a trade date for 86400),
    never across a trade date or a segment. A bucket without a bar is absent: nothing is filled. Where the first bar of a bucket starts
    five minutes after it or more, the frame has one more column, `opens`: when the first bar of each bucket starts, which is when its open was a price."""
    if bar_seconds == info.bar_seconds:
        return frame, info
    if bar_seconds % info.bar_seconds or bar_seconds < info.bar_seconds:
        raise ValueError(f"{info.bar_seconds}-second bars cannot be resampled to {bar_seconds} seconds: only to a whole multiple")
    if bar_seconds == 86400:
        bucket = pl.col("trade_date")
    else:
        bucket = pl.col("ts").dt.truncate(f"{bar_seconds}s")
    out = (frame.with_columns(bucket.alias("_b"))
           .group_by(["trade_date", "segment", "_b"], maintain_order=True)
           .agg(pl.col("ts").first().alias("_first"), pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(),
                pl.when(pl.col("volume").is_null().all()).then(None).otherwise(pl.col("volume").sum()).alias("volume"),
                pl.col("open_interest").last(), pl.col("series").first(), pl.col("contract").last(), pl.col("adj").last()))
    if bar_seconds == 86400:
        out = out.with_columns(pl.Series("ts", [sessions.day_span(d)[0] for d in out["trade_date"].to_list()], dtype=pl.Datetime("us", "UTC")))
    else:
        out = out.with_columns(pl.col("_b").alias("ts"))
    out = out.with_columns(pl.lit(bar_seconds).cast(pl.Int32).alias("bar_seconds"))
    late = bar_seconds != 86400 and (out["_first"] - out["ts"] >= timedelta(minutes=T.ENTRY_GRACE_MINUTES)).any()
    out = out.select([pl.col(c).cast(t) for c, t in T.FRAME_SCHEMA.items()] + ([pl.col("_first").alias("opens")] if late else [])).sort("ts")
    name = next((k for k, v in T.BAR_SIZES.items() if v == bar_seconds), f"{bar_seconds}s")
    lim = info.limitations + (f"resampled from {info.res} bars",)
    return out, T.SeriesInfo(**{**asdict(info), "res": name, "bar_seconds": bar_seconds, "limitations": lim})


def _read(dataset: str, version: str, frame: pl.DataFrame) -> tuple[tuple[str, str, str, str], ...]:
    return ((dataset, version, str(frame["trade_date"].min()), str(frame["trade_date"].max())),) if frame.height else ()


class FuturesStore:
    def __init__(self, market: MarketStore | None = None):
        self.m = market or MarketStore()

    # ------------------------------------------------------------------ writing
    def write_bars(self, provider: str, series_id: str, res: str, df: pl.DataFrame, **descriptor) -> DatasetKey:
        """Conform, drop rows with a null price, turn an end stamp into a start stamp, then under the store's lock merge into the
        year files (the last copy of a timestamp wins), write atomically, note provenance and commit."""
        p = specs.parse_series(series_id)
        if p["kind"] == "built_continuous":
            raise ValueError("NQ.b is built when it is read and is never stored")
        if res not in T.BAR_SIZES:
            raise ValueError(f"unknown bar size {res!r}: one of {', '.join(T.BAR_SIZES)}")
        secs = T.BAR_SIZES[res]
        stamp = descriptor.get("source_stamp", "start")
        daily = secs == 86400
        if daily:
            if "date" not in df.columns:
                df = df.with_columns(pl.col("ts").dt.convert_time_zone(T.NY).dt.date().alias("date"))
            schema, file_of = T.STORED_DAILY_SCHEMA, None
            key_col = "date"
        else:
            if stamp == "end":
                df = df.with_columns((pl.col("ts") - pl.duration(seconds=secs)).alias("ts"))
            schema, key_col = T.STORED_SCHEMA, "ts"
        df = MarketStore._conform(df, schema, [key_col, "open", "high", "low", "close"]).drop_nulls(["open", "high", "low", "close", key_col])
        try:
            spec = specs.get(p["root"], self.m)
        except KeyError:
            spec = None
        desc = {"root": p["root"], "asset_class": spec.asset_class if spec else ("crypto" if p["kind"] == "spot" else "future"),
                "series_kind": p["kind"], "bar_seconds": secs, "adjustment": "unknown", "rolls": "none" if p["kind"] in ("contract", "spot") else "detected",
                "source_stamp": stamp}
        if p["kind"] == "contract" and spec is not None and spec.expiration != "none":
            desc["contract"] = series_id
            desc["expiration"] = specs.expiration_date(spec, p["year"], p["month"]).isoformat()
        desc.update({k: v for k, v in descriptor.items() if v is not None})
        key = self.m.ensure_dataset(provider, series_id, _dtype_of(series_id), T.OBS, res, **desc)
        base = self.m.dataset_dir(key) / "data"
        base.mkdir(parents=True, exist_ok=True)
        source = descriptor.get("source_symbol")
        with self.m._lock:
            if daily:
                parts = {"daily": df}
            else:
                parts = {str(int(y)): g.drop("_y") for (y,), g in df.with_columns(pl.col("ts").dt.year().alias("_y")).partition_by("_y", as_dict=True).items()}
            for name, part in parts.items():
                f = base / f"{name}.parquet"
                if f.exists():
                    part = pl.concat([pl.read_parquet(f), part], how="vertical_relaxed").unique(subset=[key_col], keep="last")
                _atomic_parquet(part.sort(key_col), f, compression="zstd")
                self.m._note(key, f, source=source, rows=part.height)
        self.m.commit(key)
        try:
            from strata.data import catalog
            catalog.invalidate(self.m)
        except Exception:  # noqa: BLE001 - a catalogue that cannot be refreshed must not lose a written dataset
            pass
        return key

    def write_rolls(self, key: DatasetKey, rolls: pl.DataFrame, first: date | None = None, last: date | None = None) -> None:
        """Store the table of changes of contract that came with a file of the trade dates `first` to `last`. It speaks for those dates and for the
        dates of its own changes; the changes that a table stored earlier names outside them stay."""
        r = MarketStore._conform(rolls, T.ROLL_SCHEMA, ["ts"]).with_columns(pl.lit("declared").alias("how"))
        f, day = self.m.dataset_dir(key) / "data" / "rolls.parquet", sessions.trade_date_expr("ts")
        its = [d for d in (first, last, *r.select(day.alias("d"))["d"]) if d is not None]
        a, z = min(its, default=None), max(its, default=None)
        r = r.with_columns(pl.lit(a, pl.Date).alias("covers_from"), pl.lit(z, pl.Date).alias("covers_to"))
        if f.exists() and its:
            old = MarketStore._conform(pl.read_parquet(f), T.DECLARED_SCHEMA, ["ts"])
            r = pl.concat([old.filter(~day.is_between(a, z)), r.select(old.columns)])
        r = r.sort("ts")
        f.parent.mkdir(parents=True, exist_ok=True)
        with self.m._lock:
            _atomic_parquet(r, f, compression="zstd")
            self.m._note(key, f, rows=r.height)
        self.m.ensure_dataset(key.provider, key.symbol, key.dtype, key.obs, key.res, rolls="declared")
        self.m.commit(key)

    # ------------------------------------------------------------------ the catalogue
    def keys(self, root: str | None = None) -> list[DatasetKey]:
        out = list(self.m.datasets(dtype=T.DTYPE)) + list(self.m.datasets(dtype=T.DTYPE_SPOT))
        if root:
            out = [k for k in out if specs.parse_series(k.symbol)["root"] == root.upper()]
        return sorted(out, key=lambda k: (k.symbol, T.BAR_SIZES.get(k.res, 0), k.provider))

    def _read_stored(self, key: DatasetKey) -> pl.DataFrame:
        base = self.m.dataset_dir(key) / "data"
        if key.res == "1d":
            f = base / "daily.parquet"
            return pl.read_parquet(f) if f.exists() else pl.DataFrame(schema=T.STORED_DAILY_SCHEMA)
        files = sorted(p for p in base.glob("*.parquet") if p.stem.isdigit())
        return pl.concat([pl.read_parquet(f) for f in files]) if files else pl.DataFrame(schema=T.STORED_SCHEMA)

    def lowest(self, ch: dict) -> float | None:
        """The lowest price on the trade dates a choice of prices (`choose`) reads."""
        dates = set(ch["dates"])
        return min((x for k in ch["parts"] for d, x in self.facts(k)["low"].items() if d in dates and x is not None), default=None)

    def facts(self, key: DatasetKey) -> dict:
        """What a stored dataset holds: its bars, first and last time, its trade dates, the contracts traded and the lowest price on each. Read once for each
        state of its files: the list of what is stored, the choice of a series and the check of a plan all ask for it."""
        base = self.m.dataset_dir(key) / "data"
        files = [base / "daily.parquet"] if key.res == "1d" else sorted(p for p in base.glob("*.parquet") if p.stem.isdigit())
        state = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.exists())
        hit = _FACTS.get(str(base))
        if hit is not None and hit[0] == state:
            return hit[1]
        df = self._read_stored(key)
        col = "date" if key.res == "1d" else "ts"
        day = pl.col("date") if key.res == "1d" else sessions.trade_date_expr("ts")
        g = df.select(day.alias("d"), pl.col("volume").alias("v"), pl.col("low")).group_by("d").agg(pl.col("v").sum(), pl.col("low").min()).sort("d")
        dates = g["d"].to_list()
        out = {"bars": df.height, "first": df[col].min(), "last": df[col].max(), "dates": dates, "volume": dict(zip(dates, g["v"].to_list())), "low": dict(zip(dates, g["low"].to_list())),
               "begins": sessions.begins(df["ts"]) if key.res != "1d" else {}}
        if len(_FACTS) > 512:
            _FACTS.clear()
        _FACTS[str(base)] = (state, out)
        return out

    def begins(self, ch: dict, bar_minutes: int) -> dict[int, int] | None:
        """How many bars of the chosen series begin at each minute of the New York day, on the dates it is read for; None where its bars are made here from
        smaller ones, on the clock."""
        if any(T.BAR_SIZES[k.res] != bar_minutes * 60 for k in ch["parts"]):
            return None
        out: dict[int, int] = {}
        for _, begins in self.begins_of(ch):
            for m, n in begins.items():
                out[m] = out.get(m, 0) + n
        return out

    def begins_of(self, ch: dict) -> list[tuple[int, dict[int, int]]]:
        """For each dataset of the chosen series as it is stored: the minutes of its bars, and how many begin at each minute of the New York day on the
        dates it is read for (a file of the day session can be followed by one of the whole day)."""
        return [(T.BAR_SIZES[k.res] // 60, self._begins(k, ch["dates"][0], ch["dates"][-1]) if ch["dates"] else {}) for k in ch["parts"]]

    def lacks_an_end(self, ch: dict, spans: list[tuple], minutes: int) -> bool:
        """Whether on one of its dates the chosen series has no bar at the start, or at the end, of one of these spans (two moments each) but has the one
        next to it. Until V14 such a day was measured one bar shorter and called whole."""
        bar, grace = timedelta(minutes=minutes), timedelta(minutes=T.WINDOW_EDGE_MINUTES)
        for k in ch["parts"] if ch["dates"] else []:
            ts = pl.col("ts") if T.BAR_SIZES[k.res] == minutes * 60 else pl.col("ts").dt.truncate(f"{minutes}m")
            df = self._read_stored(k).select(ts, sessions.trade_date_expr("ts").alias("d")).filter(pl.col("d").is_between(ch["dates"][0], ch["dates"][-1])).unique()
            days = df["d"].unique().to_list()
            for a, b in spans:
                at = pl.DataFrame({"d": days, "s": [sessions.resolve(a, d) for d in days], "e": [sessions.resolve(b, d) for d in days]},
                                  schema={"d": pl.Date, "s": pl.Datetime("us", "UTC"), "e": pl.Datetime("us", "UTC")})
                g = df.join(at, on="d").filter((pl.col("ts") >= pl.col("s")) & (pl.col("ts") + bar <= pl.col("e"))).group_by("d").agg(
                    (pl.col("ts").min() - pl.col("s").first()).alias("late"), (pl.col("e").first() - pl.col("ts").max() - bar).alias("early"),
                    (pl.len() * bar >= (pl.col("e").first() - pl.col("s").first()) * T.WINDOW_MIN_COVERAGE).alias("held"))
                if g.filter(pl.col("held") & (pl.max_horizontal("late", "early") <= bar) & (pl.max_horizontal("late", "early") > grace)).height:
                    return True
        return False

    def _begins(self, key: DatasetKey, first: date, last: date) -> dict[int, int]:
        facts = self.facts(key)
        if not facts["dates"] or (first <= facts["dates"][0] and facts["dates"][-1] <= last):
            return facts["begins"]
        base = self.m.dataset_dir(key) / "data"
        state = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(base.glob("*.parquet")))
        hit = _BEGINS.get((str(base), first, last))
        if hit is None or hit[0] != state:
            hit = state, sessions.begins(self._read_stored(key).filter(sessions.trade_date_expr("ts").is_between(first, last))["ts"])
            if len(_BEGINS) > 256:
                _BEGINS.clear()
            _BEGINS[(str(base), first, last)] = hit
        return hit[1]

    def late(self, key: DatasetKey, minutes: int) -> set[datetime]:
        """The starts of the bars of `minutes` that, made here from this dataset's smaller ones, have no price in their first five minutes. Worked out
        once for each state of its files."""
        base = self.m.dataset_dir(key) / "data"
        state = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(base.glob("*.parquet")))
        hit = _LATE.get(f"{base}|{minutes}")
        if hit is not None and hit[0] == state:
            return hit[1]
        ts = self._read_stored(key).select("ts").sort("ts")
        first = ts.group_by(pl.col("ts").dt.truncate(f"{minutes}m").alias("start")).agg(pl.col("ts").min().alias("first"))
        out = set(first.filter(pl.col("first") - pl.col("start") >= timedelta(minutes=T.ENTRY_GRACE_MINUTES))["start"].to_list())
        _LATE[f"{base}|{minutes}"] = (state, out)
        return out

    def days(self, key: DatasetKey) -> dict[str, str]:
        """A short hash of the bars of each trade date of a stored dataset, a located roll included: equal hashes, equal bars. Worked out once for
        each state of its files. A result keeps those of the dates it read, so that a later look can say which have changed."""
        base = self.m.dataset_dir(key) / "data"
        state = tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in sorted(base.glob("*.parquet")))
        hit = _DAYS.get(str(base))
        if hit is not None and hit[0] == state:
            return hit[1]
        f = self.load(T.SeriesRef(key.provider, key.symbol), key.res)[0]
        roll = (pl.col("segment") != pl.col("segment").shift(1)).fill_null(False)
        bars = f.select(pl.col("ts").dt.epoch("us").cast(pl.Float64), *[pl.col(c).cast(pl.Float64).fill_null(float("nan")) for c in (*T.PRICE_COLUMNS, "volume")], roll.cast(pl.Float64)).to_numpy(order="c")
        out, i = {}, 0
        for d, n in f.group_by("trade_date", maintain_order=True).len().iter_rows():
            out[str(d)] = hashlib.sha256(bars[i:i + n].tobytes()).hexdigest()[:8]
            i += n
        if len(_DAYS) > 64:
            _DAYS.clear()
        _DAYS[str(base)] = (state, out)
        return out

    def series(self, root: str | None = None) -> list[dict]:
        out = []
        for k in self.keys(root):
            d = self.m.descriptor(k)
            f = self.facts(k)
            tds = f["dates"]
            # V13 integration: a dated contract is used from the day it became the front month; say from when, and on how many trade dates
            ff = None
            if d.get("series_kind") == "contract" and tds:
                try:
                    spec = specs.get(specs.parse_series(k.symbol)["root"], self.m)
                    ff = specs.front_span(spec, k.symbol)[0] if spec.expiration != "none" else None
                except Exception:  # noqa: BLE001  (a contract whose calendar is unknown: no front date is claimed)
                    ff = None
            out.append({"front_from": str(ff) if ff else None, "front_trade_dates": sum(1 for x in tds if x >= ff) if ff else None,
                        "provider": k.provider, "series_id": k.symbol, "root": d.get("root"), "kind": d.get("series_kind"), "res": k.res,
                        "first": f["first"].isoformat() if tds else None, "last": f["last"].isoformat() if tds else None, "bars": f["bars"],
                        "trade_dates": len(tds), "first_trade_date": str(tds[0]) if tds else None,
                        "last_trade_date": str(tds[-1]) if tds else None, "contract": d.get("contract"),
                        "expiration": d.get("expiration"), "synthetic": bool(d.get("synthetic")), "dataset": k.id})
        return out

    def _key(self, ref: T.SeriesRef, res: str) -> DatasetKey:
        k = DatasetKey(ref.provider, ref.series_id, _dtype_of(ref.series_id), T.OBS, res)
        if not (self.m.dataset_dir(k) / "dataset.json").exists():
            raise LookupError(f"no {res} bars of {ref.series_id} from {ref.provider} are stored")
        return k

    def info_of(self, key: DatasetKey, spec: T.InstrumentSpec | None = None) -> T.SeriesInfo:
        d = self.m.descriptor(key)
        p = specs.parse_series(key.symbol)
        spec = spec or specs.get(p["root"], self.m)
        kind = d.get("series_kind") or p["kind"]
        exp = date.fromisoformat(d["expiration"]) if d.get("expiration") else None
        ff = ft = None
        if kind == "contract" and spec.expiration != "none":
            ff, ft = specs.front_span(spec, key.symbol)
        rolls = "none" if kind in ("contract", "spot") else d.get("rolls") or "detected"
        lim = list(d.get("limitations") or [])
        if kind == "provider_continuous":
            lim.append("a continuous series as its provider rolled it: the contract of each bar is not known")
        if d.get("synthetic"):
            lim.append("synthetic data, not market prices")
        info = T.SeriesInfo(provider=key.provider, series_id=key.symbol, root=p["root"], kind=kind, res=key.res, bar_seconds=T.BAR_SIZES[key.res],
                            contract=key.symbol if kind == "contract" else None, expiration=exp, front_from=ff, front_to=ft,
                            adjustment=d.get("adjustment") or "unknown", rolls=rolls, daily_basis=d.get("daily_basis") if key.res == "1d" else None,
                            fingerprint=self.fingerprint([key], spec), synthetic=bool(d.get("synthetic")), limitations=tuple(lim))
        if kind == "provider_continuous" and (self.m.dataset_dir(key) / "data" / "rolls.parquet").exists():
            # a table is stored: "declared" when it speaks of every change there is; one that had to be looked for by size makes the series "detected"
            info = T.SeriesInfo(**{**asdict(info), "rolls": "declared" if (self._changes(key, info)["how"] == "declared").all() else "detected"})
        return info

    def _placed(self, key: DatasetKey, info: T.SeriesInfo) -> pl.DataFrame:
        """All bars of a stored joined series with its changes of contract placed; the table of them is kept for `rolls`."""
        state, rf = self._state(key), self.m.dataset_dir(key) / "data" / "rolls.parquet"
        frame, table = continuous.locate_rolls(to_frame(self._read_stored(key), info), info, specs.get(info.root, self.m), pl.read_parquet(rf) if rf.exists() else None)
        _ROLLS[str(self.m.dataset_dir(key))] = (state, table)
        return frame

    def _changes(self, key: DatasetKey, info: T.SeriesInfo) -> pl.DataFrame:
        hit = _ROLLS.get(str(self.m.dataset_dir(key)))
        if hit is None or hit[0] != self._state(key):
            self._placed(key, info)
            hit = _ROLLS[str(self.m.dataset_dir(key))]
        return hit[1]

    def load(self, ref: T.SeriesRef, res: str, start: date | None = None, end: date | None = None) -> tuple[pl.DataFrame, T.SeriesInfo]:
        """One stored series at one bar size; start/end are TRADE dates, both included. A provider-rolled series comes back with its
        rolls located (or declared) and `segment` set, over its whole history before the period is cut."""
        key = self._key(ref, res)
        info, version = self.info_of(key), self.m.head(key).get("version", "")  # the version before the bars are read: a write meanwhile is seen
        frame = self._placed(key, info) if info.kind == "provider_continuous" else to_frame(self._read_stored(key), info)
        if start is not None:
            frame = frame.filter(pl.col("trade_date") >= start)
        if end is not None:
            frame = frame.filter(pl.col("trade_date") <= end)
        return frame, T.SeriesInfo(**{**asdict(info), "read": _read(key.id, version, frame)})

    def rolls(self, ref: T.SeriesRef, res: str) -> pl.DataFrame:
        """The roll table of one stored joined series (T.ROLL_SCHEMA), of all its dates."""
        key = self._key(ref, res)
        info = self.info_of(key)
        return self._changes(key, info) if info.kind == "provider_continuous" else pl.DataFrame(schema=T.ROLL_SCHEMA)

    def state(self, key: DatasetKey) -> list[list]:
        """The names, times and sizes of the files of a stored dataset: equal states, equal bars. Lists, so that it can be kept as JSON."""
        return [list(x) for x in self._state(key)]

    def _state(self, key: DatasetKey) -> tuple:
        return tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in sorted((self.m.dataset_dir(key) / "data").glob("*.parquet")))

    def finest(self, info: T.SeriesInfo) -> str | None:
        """The finest bar size below info.bar_seconds that is stored of the same source for the series, or for every contract it is joined from."""
        names = info.contracts if info.kind == "built_continuous" else (info.series_id,)
        have = [{k.res for k in self.keys() if k.symbol == n and k.provider == info.provider and T.BAR_SIZES[k.res] < info.bar_seconds
                 and info.bar_seconds % T.BAR_SIZES[k.res] == 0} for n in names]
        return min(set.intersection(*have), key=T.BAR_SIZES.get, default=None) if have else None

    def finer(self, info: T.SeriesInfo, start: date, end: date, frame: pl.DataFrame | None = None) -> tuple[pl.DataFrame, T.SeriesInfo] | None:
        """The finest stored bars below info.bar_seconds that divide it, of the same series and source. For a series joined from contracts
        (`frame`: the bars read) those of each contract on the trade dates it is read for, at the one size most of them are stored at;
        `contracts` of the info given back names the contracts that have them. Stored sizes only: made from finer ones, a bar hides a hole."""
        def held(sid: str) -> dict[int, DatasetKey]:
            return {T.BAR_SIZES[k.res]: k for k in self.keys() if k.symbol == sid and k.provider == info.provider
                    and T.BAR_SIZES[k.res] < info.bar_seconds and info.bar_seconds % T.BAR_SIZES[k.res] == 0}
        if info.kind != "built_continuous":
            got = held(info.series_id)
            return self.load(T.SeriesRef(info.provider, info.series_id), got[min(got)].res, start, end) if got else None
        spans = {r["contract"]: (r["lo"], r["hi"]) for r in frame.group_by("contract").agg(pl.col("trade_date").min().alias("lo"), pl.col("trade_date").max().alias("hi"))
                 .sort("lo").iter_rows(named=True)} if frame is not None else {}
        have = {c: held(c) for c in spans}
        sizes = [x for h in have.values() for x in h]
        if not sizes:
            return None
        size = min(set(sizes), key=lambda x: (-sizes.count(x), x))
        names = [c for c in spans if size in have[c]]
        parts = [self.load(T.SeriesRef(info.provider, c), have[c][size].res, *spans[c]) for c in names]
        return (pl.concat([f for f, _ in parts]).sort("ts"),
                T.SeriesInfo(**{**asdict(parts[0][1]), "series_id": info.series_id, "kind": info.kind, "contract": None, "contracts": tuple(names),
                                "read": tuple(r for _, i in parts for r in i.read)}))

    def fingerprint(self, keys: list[DatasetKey], spec, series: T.Series | None = None) -> str:
        parts = sorted(f"{k.id}:{self.m.head(k).get('version', '')}" for k in keys)
        spec_json = json.dumps(asdict(spec), default=str, sort_keys=True) if spec is not None else ""
        roll = json.dumps({"roll": series.roll.model_dump() if series is not None and series.roll else None,
                           "adjust": series.adjust if series is not None else "none"}, sort_keys=True)
        return hashlib.sha256("|".join(parts + [spec_json, roll]).encode()).hexdigest()[:16]

    # ------------------------------------------------------------------ what a plan reads
    def _candidates(self, root: str, bar_seconds: int) -> list[dict]:
        """The stored series of a root that can give bars of this size, each with its trade dates and the first one it is used from."""
        out = []
        for k in self.keys(root):
            bs = T.BAR_SIZES[k.res]
            if (bs == 86400 and bar_seconds != 86400) or bs > bar_seconds or bar_seconds % bs:
                continue
            f, info = self.facts(k), self.info_of(k)
            if f["dates"]:
                out.append({"key": k, "provider": k.provider, "series_id": k.symbol, "res": k.res, "kind": info.kind, "stored_size": bs == bar_seconds,
                            "dates": f["dates"], "volume": f["volume"], "expiration": info.expiration, "front_from": info.front_from})
        return out

    def _picked(self, root: str, spec: T.InstrumentSpec, bar_seconds: int, rule: T.RollRule | None, period, provider: str | None, name: str | None = None) -> dict | None:
        """The one rule by which a plan's prices are chosen (design section 2.2): dated contracts of ONE source that follow each other without
        a gap, joined by the roll rule, when two or more reach into the period; else the single series with the most trade dates in it; a
        micro without bars of its own reads its mini's. `rule` given: a joined series or nothing. `name`: that stored series or nothing."""
        start, end = getattr(period, "start", None), getattr(period, "end", None)

        def inside(dates: list[date]) -> list[date]:
            return [d for d in dates if (start is None or d >= start) and (end is None or d <= end)]

        def order(c: dict) -> tuple:
            return c["stored_size"], c["provider"] == "import", -PROVIDER_ORDER.index(c["provider"]) if c["provider"] in PROVIDER_ORDER else -99, T.BAR_SIZES[c["res"]]

        fallback = None
        for r, priced_from in ((root, None), (spec.mini, spec.mini)):
            cands = [c for c in self._candidates(r, bar_seconds) if (provider is None or c["provider"] == provider) and (name is None or c["series_id"] == name)] if r else []
            found: list[tuple[tuple, dict]] = []
            by_source: dict[str, dict[str, list[dict]]] = {}
            for c in cands:
                if c["kind"] == "contract":
                    by_source.setdefault(c["provider"], {}).setdefault(c["series_id"], []).append(c)
            for source, held in by_source.items() if name is None else ():
                for ids in continuous.runs_of(held, specs.get(r, self.m)):
                    parts = [max(held[i], key=lambda c: (len(c["dates"]), *order(c))) for i in ids]
                    froms = continuous.read_from(parts, rule or T.RollRule())
                    if len(froms) < 2:
                        continue
                    parts = parts[:len(froms)]
                    spans = [[d for d in p["dates"] if d >= lo and (hi is None or d < hi)] for p, lo, hi in zip(parts, froms, [*froms[1:], None])]
                    whole = [d for x in spans for d in x]
                    got = {"provider": source, "id": f"{r}.b", "res": max((p["res"] for p in parts), key=T.BAR_SIZES.get), "kind": "built_continuous", "stored_dates": whole, "dates": inside(whole),
                           "contracts": [p["series_id"] for p, x in zip(parts, spans) if inside(x)], "parts": [p["key"] for p in parts],
                           "why": f"built from {len(parts)} stored dated contracts by the plan's roll rule"}
                    found.append(((len(got["dates"]), *order(parts[0])), got))
            if rule is None and not any(g["dates"] for _, g in found):
                for c in cands:
                    # a dated contract is a thinly traded back month until it becomes the front one: it is read from there unless the plan gives a start
                    whole = [d for d in c["dates"] if d >= c["front_from"]] if c["kind"] == "contract" and c["front_from"] and start is None else c["dates"]
                    got = {"provider": c["provider"], "id": c["series_id"], "res": c["res"], "kind": c["kind"], "stored_dates": whole or c["dates"], "dates": inside(whole),
                           "contracts": [c["series_id"]] if c["kind"] == "contract" else [], "parts": [c["key"]], "front_from": c["front_from"],
                           "why": "the plan names this series" if name else "the stored series with the most trade dates at this bar size"}
                    found.append(((len(got["dates"]), *order(c)), got))
            if not found:
                continue
            got = max(found, key=lambda x: x[0])[1]
            if priced_from and not name:
                got["why"] += f"; {root} has no bars of its own, so it is priced from {r} bars with {root}'s multiplier"
            got = {**got, "root": r, "priced_from": priced_from, "first": str(got["stored_dates"][0]), "last": str(got["stored_dates"][-1])}
            if got["dates"]:
                return got
            fallback = fallback or got  # nothing in the period: the answer still says what is stored, so that the plan can be refused in words
        return fallback

    def _not_read(self, got: dict, bar_seconds: int, period, provider: str | None) -> list[str]:
        """What else is stored for the trade dates asked that the chosen series does not hold, and why it is not read, in sentences."""
        start, end = getattr(period, "start", None), getattr(period, "end", None)
        spec, have, out = specs.get(got["root"], self.m), set(got["dates"]), []
        read = [k.symbol for k in got["parts"]]
        rest: dict[str, tuple[int, dict, list[date]]] = {}
        for c in self._candidates(got["root"], bar_seconds):
            if c["series_id"] in read or (provider and c["provider"] != provider):
                continue
            more = [d for d in c["dates"] if d not in have and (start is None or d >= start) and (end is None or d <= end)
                    and (c["kind"] != "contract" or not c["front_from"] or d >= c["front_from"])]
            if more and (c["series_id"] not in rest or len(more) > rest[c["series_id"]][0]):
                rest[c["series_id"]] = (len(more), c, more)
        for sid, (n, c, more) in sorted(rest.items(), key=lambda x: x[1][2][0]):
            src = T.SOURCE_NAMES.get(c["provider"], c["provider"])
            head = f"{sid} from {src} is stored too ({n} more trade date{'s' if n != 1 else ''}, {more[0]} to {more[-1]}) and is not read"
            if c["kind"] != "contract":
                why = "name it as the series to read it instead."
            elif got["kind"] == "provider_continuous":
                why = "a ready-made continuous series and a dated contract are not joined. Name it to read it alone."
            elif c["provider"] != got["provider"]:
                why = "contracts from different sources are not joined into one series. Import both from one source, or name this one to read it alone."
            else:
                gone = continuous.missing_between([*read, sid], spec)
                why = (f"{' and '.join(gone)}, between the contracts stored, {'is' if len(gone) == 1 else 'are'} missing, and prices are not joined across a missing contract."
                       if gone else "the series ends before it.")
            out.append(f"{head}: {why}")
        return out

    def choose(self, symbol: str, series: T.Series, bar_minutes: int, period=None) -> dict:
        """The series a plan with this symbol, bar size and period reads, and why. The check and the run both ask here, so both name the same
        contracts and trade dates (`dates`), and `left_out` says what else is stored for those dates and is not read."""
        root = symbol.upper()
        secs = bar_minutes * 60 if bar_minutes < 1440 else 86400
        spec = specs.get(root, self.m)
        series = series or T.Series()
        ask = specs.parse_series(series.id) if series.id else None
        # F4: a series of another root is read only for a micro from its own mini, and then it is said to be priced from it
        if ask and ask["root"] != root and ask["root"] != spec.mini:
            raise LookupError(f"{series.id} holds {ask['root']} prices, not {root}'s: a plan reads its own root's bars (a micro may read its mini's)")
        built = bool(series.roll) or (ask is not None and ask["kind"] == "built_continuous")
        want = series.provider or None  # A8 / item 36: a plan that names a source reads only that source's series, with or without a series id
        name = series.id if ask and not built else None
        got = self._picked(root, spec, secs, (series.roll or T.RollRule()) if built else None, period, want, name)
        if got is None and name:
            raise LookupError(f"{series.id} is not stored at {bar_minutes}-minute bars or finer")
        have = sorted({f"{c['series_id']} ({c['res']})" for r in (root, spec.mini) if r for c in self._candidates(r, secs)})
        if got is None and built and have:
            raise T.NoneFollow(f"a series joined from dated contracts needs two or more of {root} that follow each other{f' from provider {want!r}' if want else ', from one source'}"
                               f", at {bar_minutes}-minute bars or finer; stored: {', '.join(have)}")
        if got is None and want is not None:
            raise LookupError(f"no {bar_minutes}-minute bars (or finer) of {root} from provider {want!r} are stored"
                              + (f"; stored from other providers: {', '.join(have)}" if have else "")
                              + ("; daily bars are refused by futures plans" if any(k.res == "1d" and k.provider == want for k in self.keys(root)) else ""))
        if got is None:
            raise LookupError(f"no {bar_minutes}-minute bars (or finer) of {root}{' or ' + spec.mini if spec.mini else ''} are stored")
        # What is left out is said when the choice was Strata's. A plan that was read back names the series Strata chose, so ask again
        # what Strata would choose without the name: the same series means the same sentences, in the check and in the run.
        got["left_out"] = []
        for source in dict.fromkeys((None, want)):
            free = got if not (series.id or series.provider or built) else self._picked(root, spec, secs, series.roll, period, source)
            if free is not None and all(free[k] == got[k] for k in ("provider", "id", "contracts")):
                got["left_out"] = self._not_read(got, secs, period, source)
                break
        return got

    def load_plan(self, symbol: str, series: T.Series, bar_minutes: int, period) -> tuple[pl.DataFrame, T.SeriesInfo, T.InstrumentSpec]:
        series = series or T.Series()
        ch = self.choose(symbol, series, bar_minutes, period)
        spec = specs.get(symbol.upper(), self.m)
        secs = bar_minutes * 60 if bar_minutes < 1440 else 86400
        if not ch["dates"]:
            raise LookupError(f"no bars of {ch['id']} in the period asked")
        if ch["kind"] == "built_continuous":
            parts = [resample(*self.load(T.SeriesRef(k.provider, k.symbol), k.res), secs) for k in ch["parts"]]
            frame, info, _ = continuous.build(parts, specs.get(ch["root"], self.m), series.roll or T.RollRule(), series.adjust)
            info = T.SeriesInfo(**{**asdict(info), "contracts": tuple(ch["contracts"]), "fingerprint": self.fingerprint(ch["parts"], spec, series)})
        else:
            frame, info = self.load(T.SeriesRef(ch["provider"], ch["id"]), ch["res"])
            if series.adjust != "none" and info.rolls not in ("known", "declared"):
                raise LookupError(f"back-adjusted signals need known or declared rolls; {info.series_id} has {info.rolls} rolls")
            if T.BAR_SIZES[info.res] != secs:
                frame, info = resample(frame, info, secs)
        info = T.SeriesInfo(**{**asdict(info), "left_out": tuple(ch["left_out"])})
        if ch["priced_from"]:
            info = T.SeriesInfo(**{**asdict(info), "priced_from": ch["priced_from"],
                                   "limitations": info.limitations + (f"{symbol.upper()}, priced from {ch['priced_from']} bars: the micro's own prices and liquidity are not stored",)})
        frame = frame.filter((pl.col("trade_date") >= ch["dates"][0]) & (pl.col("trade_date") <= ch["dates"][-1]))
        if frame.height == 0:
            raise LookupError(f"no bars of {info.series_id} in the period asked")
        if ch["kind"] == "built_continuous":  # each contract on the dates it is read for; back-adjusted signals read all of them on every date
            read = tuple(r for f, i in parts for r in _read(*i.read[0][:2], frame if series.adjust != "none" else frame.filter(pl.col("contract") == i.contract)))
        else:
            read = _read(*info.read[0][:2], frame)
        return frame, T.SeriesInfo(**{**asdict(info), "read": read}), spec
