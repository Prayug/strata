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
from datetime import date

import polars as pl

from strata.data.store import DatasetKey, MarketStore, _atomic_parquet
from strata.futures import sessions, specs
from strata.futures import types as T

PROVIDER_ORDER = ("import", "cnbc", "coinbase", "bitstamp", "yahoo", "synthetic")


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
    never across a trade date or a segment. A bucket without a bar is absent: nothing is filled."""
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
    out = out.select([pl.col(c).cast(t) for c, t in T.FRAME_SCHEMA.items()]).sort("ts")
    name = next((k for k, v in T.BAR_SIZES.items() if v == bar_seconds), f"{bar_seconds}s")
    lim = info.limitations + (f"resampled from {info.res} bars",)
    return out, T.SeriesInfo(**{**asdict(info), "res": name, "bar_seconds": bar_seconds, "limitations": lim})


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

    def write_rolls(self, key: DatasetKey, rolls: pl.DataFrame) -> None:
        r = MarketStore._conform(rolls, T.ROLL_SCHEMA, ["ts"]).with_columns(pl.lit("declared").alias("how")).sort("ts")
        f = self.m.dataset_dir(key) / "data" / "rolls.parquet"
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

    def series(self, root: str | None = None) -> list[dict]:
        out = []
        for k in self.keys(root):
            d = self.m.descriptor(k)
            df = self._read_stored(k)
            if k.res == "1d":
                tds = df["date"] if df.height else pl.Series([], dtype=pl.Date)
                first, last = (df["date"].min(), df["date"].max()) if df.height else (None, None)
            else:
                tds = df.select(sessions.trade_date_expr("ts"))["ts"] if df.height else pl.Series([], dtype=pl.Date)
                first, last = (df["ts"].min(), df["ts"].max()) if df.height else (None, None)
            # V13 integration: a dated contract is used from the day it became the front month; say from when, and on how many trade dates
            ff = None
            if d.get("series_kind") == "contract" and df.height:
                try:
                    spec = specs.get(specs.parse_series(k.symbol)["root"], self.m)
                    ff = specs.front_span(spec, k.symbol)[0] if spec.expiration != "none" else None
                except Exception:  # noqa: BLE001  (a contract whose calendar is unknown: no front date is claimed)
                    ff = None
            out.append({"front_from": str(ff) if ff else None, "front_trade_dates": int(tds.filter(tds >= ff).n_unique()) if ff else None,
                        "provider": k.provider, "series_id": k.symbol, "root": d.get("root"), "kind": d.get("series_kind"), "res": k.res,
                        "first": first.isoformat() if first else None, "last": last.isoformat() if last else None, "bars": df.height,
                        "trade_dates": tds.n_unique(), "first_trade_date": str(tds.min()) if df.height else None,
                        "last_trade_date": str(tds.max()) if df.height else None, "contract": d.get("contract"),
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
        rolls = d.get("rolls") or ("none" if kind in ("contract", "spot") else "detected")
        lim = list(d.get("limitations") or [])
        if kind == "provider_continuous":
            lim.append("a continuous series as its provider rolled it: the contract of each bar is not known")
        if d.get("synthetic"):
            lim.append("synthetic data, not market prices")
        return T.SeriesInfo(provider=key.provider, series_id=key.symbol, root=p["root"], kind=kind, res=key.res, bar_seconds=T.BAR_SIZES[key.res],
                            contract=key.symbol if kind == "contract" else None, expiration=exp, front_from=ff, front_to=ft,
                            adjustment=d.get("adjustment") or "unknown", rolls=rolls, daily_basis=d.get("daily_basis") if key.res == "1d" else None,
                            fingerprint=self.fingerprint([key], spec), synthetic=bool(d.get("synthetic")), limitations=tuple(lim))

    def load(self, ref: T.SeriesRef, res: str, start: date | None = None, end: date | None = None) -> tuple[pl.DataFrame, T.SeriesInfo]:
        """One stored series at one bar size; start/end are TRADE dates, both included. A provider-rolled series comes back with its
        rolls located (or declared) and `segment` set, over its whole history before the period is cut."""
        key = self._key(ref, res)
        info = self.info_of(key)
        frame = to_frame(self._read_stored(key), info)
        if info.kind == "provider_continuous":
            from strata.futures import continuous
            rf = self.m.dataset_dir(key) / "data" / "rolls.parquet"
            declared = pl.read_parquet(rf) if rf.exists() else None
            frame, _ = continuous.locate_rolls(frame, info, specs.get(info.root, self.m), declared)
        if start is not None:
            frame = frame.filter(pl.col("trade_date") >= start)
        if end is not None:
            frame = frame.filter(pl.col("trade_date") <= end)
        return frame, info

    def rolls(self, ref: T.SeriesRef, res: str) -> pl.DataFrame:
        from strata.futures import continuous
        key = self._key(ref, res)
        info = self.info_of(key)
        rf = self.m.dataset_dir(key) / "data" / "rolls.parquet"
        frame = to_frame(self._read_stored(key), info)
        return continuous.locate_rolls(frame, info, specs.get(info.root, self.m), pl.read_parquet(rf) if rf.exists() else None)[1]

    def finer(self, info: T.SeriesInfo, start: date, end: date) -> tuple[pl.DataFrame, T.SeriesInfo] | None:
        """The finest stored bars of the same series (same provider) below info.bar_seconds that divide it."""
        cands = [k for k in self.keys() if k.symbol == info.series_id and k.provider == info.provider
                 and T.BAR_SIZES[k.res] < info.bar_seconds and info.bar_seconds % T.BAR_SIZES[k.res] == 0]
        if not cands:
            return None
        k = min(cands, key=lambda k: T.BAR_SIZES[k.res])
        return self.load(T.SeriesRef(k.provider, k.symbol), k.res, start, end)

    def fingerprint(self, keys: list[DatasetKey], spec, series: T.Series | None = None) -> str:
        parts = sorted(f"{k.id}:{self.m.head(k).get('version', '')}" for k in keys)
        spec_json = json.dumps(asdict(spec), default=str, sort_keys=True) if spec is not None else ""
        roll = json.dumps({"roll": series.roll.model_dump() if series is not None and series.roll else None,
                           "adjust": series.adjust if series is not None else "none"}, sort_keys=True)
        return hashlib.sha256("|".join(parts + [spec_json, roll]).encode()).hexdigest()[:16]

    # ------------------------------------------------------------------ what a plan reads
    def _candidates(self, root: str, bar_seconds: int) -> list[dict]:
        out = []
        for s in self.series(root):
            bs = T.BAR_SIZES[s["res"]]
            if bs == 86400 and bar_seconds != 86400:
                continue
            if bs > bar_seconds or bar_seconds % bs:
                continue
            out.append({**s, "stored_size": bs == bar_seconds})
        return out

    def choose(self, symbol: str, series: T.Series, bar_minutes: int) -> dict:
        """The series a plan with this symbol and bar size would read, and why (design section 2.2)."""
        root = symbol.upper()
        secs = bar_minutes * 60 if bar_minutes < 1440 else 86400
        spec = specs.get(root, self.m)
        if series is not None and series.id:
            p = specs.parse_series(series.id)
            # F4: a series of another root is read only for a micro from its own mini, and then it is said to be priced from it
            if p["root"] != root and p["root"] != spec.mini:
                raise LookupError(f"{series.id} holds {p['root']} prices, not {root}'s: a plan reads its own root's bars (a micro may read its mini's)")
            cands = [c for c in self._candidates(p["root"], secs) if c["series_id"] == series.id and (not series.provider or c["provider"] == series.provider)]
            if not cands:
                raise LookupError(f"{series.id} is not stored at {bar_minutes}-minute bars or finer")
            c = max(cands, key=lambda c: (c["stored_size"], T.BAR_SIZES[c["res"]]))
            return {"provider": c["provider"], "id": c["series_id"], "res": c["res"], "kind": c["kind"], "priced_from": p["root"] if p["root"] != root else None,
                    "first": c["first_trade_date"], "last": c["last_trade_date"], "why": "the plan names this series"}
        # A8 / item 36: a plan that names a provider without a series id reads only that provider's series; before, the provider was
        # honoured only beside an id, and a plan asking for the user's imported file quietly read the CNBC sample instead
        want = series.provider if series is not None and series.provider else None
        for r, priced_from in ((root, None), (spec.mini, spec.mini)):
            if not r:
                continue
            cands = [c for c in self._candidates(r, secs) if want is None or c["provider"] == want]
            dated = {}
            for c in cands:
                if c["kind"] == "contract":
                    dated.setdefault(c["series_id"], c)
            if len(dated) >= 2:
                c = min(dated.values(), key=lambda c: c["first_trade_date"])
                return {"provider": c["provider"], "id": f"{r}.b", "res": c["res"], "kind": "built_continuous", "priced_from": priced_from,
                        "first": min(x["first_trade_date"] for x in dated.values()), "last": max(x["last_trade_date"] for x in dated.values()),
                        "why": f"built from {len(dated)} stored dated contracts by the plan's roll rule"}
            if cands:
                c = max(cands, key=lambda c: (c["trade_dates"], c["stored_size"], c["provider"] == "import", -PROVIDER_ORDER.index(c["provider"]) if c["provider"] in PROVIDER_ORDER else -99))
                why = "the stored series with the most trade dates at this bar size"
                if priced_from:
                    why += f"; {root} has no bars of its own, so it is priced from {r} bars with {root}'s multiplier"
                return {"provider": c["provider"], "id": c["series_id"], "res": c["res"], "kind": c["kind"], "priced_from": priced_from,
                        "first": c["first_trade_date"], "last": c["last_trade_date"], "why": why}
        if want is not None:
            have = sorted({f"{c['series_id']} ({c['res']})" for r in (root, spec.mini) if r for c in self._candidates(r, secs)})
            raise LookupError(f"no {bar_minutes}-minute bars (or finer) of {root} from provider {want!r} are stored"
                              + (f"; stored from other providers: {', '.join(have)}" if have else "")
                              + ("; daily bars are refused by futures plans" if any(s_["res"] == "1d" and s_["provider"] == want for s_ in self.series(root)) else ""))
        raise LookupError(f"no {bar_minutes}-minute bars (or finer) of {root}{' or ' + spec.mini if spec.mini else ''} are stored")

    def load_plan(self, symbol: str, series: T.Series, bar_minutes: int, period) -> tuple[pl.DataFrame, T.SeriesInfo, T.InstrumentSpec]:
        from strata.futures import continuous
        series = series or T.Series()
        ch = self.choose(symbol, series, bar_minutes)
        spec = specs.get(symbol.upper(), self.m)
        secs = bar_minutes * 60 if bar_minutes < 1440 else 86400
        start = getattr(period, "start", None) if period is not None else None
        end = getattr(period, "end", None) if period is not None else None
        if ch["kind"] == "built_continuous":
            r = ch["id"][:-2]
            parts = []
            for s in self.series(r):
                if s["kind"] == "contract" and s["res"] == ch["res"] and s["provider"] == ch["provider"]:
                    parts.append(self.load(T.SeriesRef(s["provider"], s["series_id"]), s["res"]))
            frame, info, _ = continuous.build(parts, specs.get(r, self.m), series.roll or T.RollRule(), series.adjust)
            keys = [DatasetKey(ch["provider"], i.series_id, T.DTYPE, T.OBS, ch["res"]) for _, i in parts]
            info = T.SeriesInfo(**{**asdict(info), "fingerprint": self.fingerprint(keys, spec, series)})
        else:
            frame, info = self.load(T.SeriesRef(ch["provider"], ch["id"]), ch["res"])
            if series.adjust != "none" and info.rolls not in ("known", "declared"):
                raise LookupError(f"back-adjusted signals need known or declared rolls; {info.series_id} has {info.rolls} rolls")
            if info.kind == "contract" and start is None and info.front_from:
                start = info.front_from
        if T.BAR_SIZES[info.res] != secs:
            frame, info = resample(frame, info, secs)
        if ch["priced_from"]:
            info = T.SeriesInfo(**{**asdict(info), "priced_from": ch["priced_from"],
                                   "limitations": info.limitations + (f"{symbol.upper()}, priced from {ch['priced_from']} bars: the micro's own prices and liquidity are not stored",)})
        if start is not None:
            frame = frame.filter(pl.col("trade_date") >= start)
        if end is not None:
            frame = frame.filter(pl.col("trade_date") <= end)
        if frame.height == 0:
            raise LookupError(f"no bars of {info.series_id} in the period asked")
        return frame, info, spec
