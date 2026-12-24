"""Continuous series built from dated contracts, and roll location in a provider's own continuous series (design section 4).

Rule 1 of the design holds for everything here: prices are comparable only inside one `segment`. A roll-day jump is never
smoothed: a built series keeps each contract's own prices and gives the jump as a roll; a provider-rolled series has its jumps
located by size, or, when none stands out, every day of the roll window made its own segment.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl

from strata.futures import sessions, specs
from strata.futures import types as T


def _empty_rolls() -> pl.DataFrame:
    return pl.DataFrame(schema=T.ROLL_SCHEMA)


def roll_windows(spec: T.InstrumentSpec, first: date, last: date) -> list[tuple[date, date, date]]:
    """(window start, window end, expiration): the T.ROLL_WINDOW_DAYS calendar days before each quarterly expiration through it."""
    if spec.expiration == "none":
        return []
    out = []
    for _, exp in specs.contracts_between(spec, first, last):
        ws = exp - timedelta(days=T.ROLL_WINDOW_DAYS)
        if exp >= first and ws <= last:
            out.append((ws, exp, exp))
    return out


def _break_gaps(frame: pl.DataFrame) -> pl.DataFrame:
    """One row per trade date: its first bar, its first open, the last close of the trade date before, and the gap between them."""
    d = (frame.with_row_index("_i").group_by("trade_date", maintain_order=True)
         .agg(pl.col("_i").first().alias("i0"), pl.col("ts").first().alias("ts"), pl.col("open").first().alias("first_open"),
              pl.col("close").last().alias("last_close")))
    return d.with_columns(pl.col("last_close").shift(1).alias("prev_close")).with_columns((pl.col("first_open") - pl.col("prev_close")).alias("gap"))


def _declared_for(declared: pl.DataFrame, windows: list[tuple[date, date, date]]) -> set[date]:
    """The expirations a table of changes already speaks of: each change in it belongs to the expiration nearest to it."""
    return {min(windows, key=lambda w: abs((w[2] - sessions.trade_date_of(t)).days))[2] for t in declared["ts"].to_list()} if windows else set()


def locate_rolls(frame: pl.DataFrame, info: T.SeriesInfo, spec: T.InstrumentSpec, declared: pl.DataFrame | None = None) -> tuple[pl.DataFrame, pl.DataFrame]:
    """`segment` set on a provider-rolled frame and its roll table. A change that a stored table names is taken from it (`declared`), and between
    two dates of the file that table came with (`covers_from`, `covers_to`) no other is looked for. Everywhere else, in each roll window whose
    expiration no table speaks of: on
    intraday bars a daily-break gap is the roll (`detected`) when it alone stands out: T.ROLL_CONFIDENCE times the usual gap of its
    kind before the window, and T.ROLL_ALONE times as far as the next one. A night is measured against nights and a weekend against
    weekends: an ordinary weekend is often larger than the change of contract, and taking it for the change booked the difference
    between two contracts as profit. Else (or on daily bars, where a roll gap cannot be told from a day's move) `unlocated`: a new
    segment starts at every trade date of the window and at the first trade date after it, so nothing is carried from one day to
    the next across the days the roll may have fallen on. That holds for a window without any bar too: a new segment starts after it."""
    if frame.height == 0 or info.kind != "provider_continuous":
        return frame, _empty_rolls()
    ts_us = frame["ts"].dt.epoch("us").to_numpy()
    starts: list[int] = []  # row indices where a new segment starts
    rows: list[dict] = []
    spans: list[tuple[date, date]] = []
    known: set[date] = set()
    g = _break_gaps(frame)
    tds = g["trade_date"].to_list()
    windows = roll_windows(spec, tds[0], tds[-1])
    if declared is not None and declared.height:
        for r in declared.sort("ts").iter_rows(named=True):
            i = int(np.searchsorted(ts_us, int(r["ts"].timestamp() * 1_000_000), "left"))
            if 0 < i < frame.height:
                starts.append(i)
                rows.append({**{c: r.get(c) for c in T.ROLL_SCHEMA}, "ts": frame["ts"][i], "trade_date": frame["trade_date"][i], "how": "declared"})
            if r.get("covers_from") is not None and r.get("covers_to") is not None:
                spans.append((r["covers_from"], r["covers_to"]))
        known = _declared_for(declared, roll_windows(spec, tds[0] - timedelta(days=200), tds[-1] + timedelta(days=200)))
    gaps = g["gap"].to_numpy()
    closed = [False] + [(b - a).days > 1 for a, b in zip(tds, tds[1:])]  # the break before this trade date holds a weekend or a holiday
    daily = info.bar_seconds >= 86400

    def usual(over: bool, first: int) -> float:
        """The middle size of the gaps of one kind before the window: 20 nights, or 8 weekends. At least one tick, so that a flat
        stretch (every gap 0) does not make any gap "infinitely" large; not known from fewer than 5."""
        got = [abs(gaps[j]) for j in range(1, first) if closed[j] == over and not np.isnan(gaps[j])][-8 if over else -20:]
        return max(float(np.median(got)), spec.tick_size) if len(got) >= 5 else float("nan")
    for ws, we, exp in windows:
        after = next((j for j, d in enumerate(tds) if d > we), None)
        # the breaks the change can have fallen on, each named by the trade date after it, but for those between two dates of one table's file
        js = [j for j in [j for j, d in enumerate(tds) if ws <= d <= we] + ([after] if after is not None else [])
              if j > 0 and not any(a <= tds[j - 1] and tds[j] <= z for a, z in spans)]
        if exp in known or not js:
            continue
        cand = [j for j in js if not np.isnan(gaps[j])]
        nights, weekends = usual(False, js[0]), usual(True, js[0])
        # a weekend whose like is not known yet is measured against nights: it can keep another gap from standing alone, but is never the roll itself
        far = sorted(((abs(gaps[j]) / (weekends if closed[j] and weekends == weekends else nights), j) for j in cand), reverse=True) if nights == nights else []
        conf, best = far[0] if far else (float("nan"), None)
        alone = best is not None and (len(far) < 2 or (far[1][0] < T.ROLL_CONFIDENCE and T.ROLL_ALONE * far[1][0] <= conf)) and not (closed[best] and weekends != weekends)
        empty = tds[js[0]] > we  # no bar in the whole window: how far the price moved in those days says nothing about a change
        if not daily and not empty and alone and conf >= T.ROLL_CONFIDENCE:
            j = best
            starts.append(int(g["i0"][j]))
            fp, tp = float(g["prev_close"][j]), float(g["first_open"][j])
            rows.append({"ts": g["ts"][j], "trade_date": tds[j], "from_contract": None, "to_contract": None, "from_price": fp, "to_price": tp,
                         "gap": tp - fp, "ratio": tp / fp if fp else None, "how": "detected", "confidence": conf})
        else:
            starts += [int(g["i0"][j]) for j in js]
            rows.append({"ts": g["ts"][js[0]], "trade_date": tds[js[0]], "from_contract": None, "to_contract": None, "from_price": None,
                         "to_price": None, "gap": None, "ratio": None, "how": "unlocated", "confidence": None if np.isnan(conf) else conf})
    seg = np.zeros(frame.height, dtype=np.int32)
    for i in sorted(set(starts)):
        seg[i:] += 1
    out = frame.with_columns(pl.Series("segment", seg, dtype=pl.Int32))
    return out, (pl.DataFrame(rows, schema=T.ROLL_SCHEMA).sort("ts", maintain_order=True) if rows else _empty_rolls())


def how_found(rolls: pl.DataFrame, first: date, last: date) -> str:
    """What is known of the changes of contract between two trade dates of a joined history, or a part of one, that came without a roll table, in words."""
    near = rolls.filter((pl.col("trade_date") <= last) & (pl.col("trade_date") + pl.duration(days=pl.when(pl.col("how") == "unlocated").then(T.ROLL_WINDOW_DAYS).otherwise(0)) >= first))
    by_size, none = (near.filter(pl.col("how") == how).height for how in ("detected", "unlocated"))
    found = [f"{by_size} change{' was' if by_size == 1 else 's were'} found only by the size of a price jump"] if by_size else []
    if none:
        found.append(f"{'around' if by_size else 'Around'} {none} expiration{'' if none == 1 else 's'} no single jump stood out, or no bars are stored, "
                     "so nothing is carried from one trading day to the next there")
    part = "for a part of it no table says" if (rolls["how"] == "declared").any() else "its file does not say"
    return (f"This history joins contract months, and {part} when it changes from one to the next. " + ("; ".join(found) + ". " if found else "")
            + "A change on another date or at another hour is not noticed: the price difference between the two contracts would then count as a move of the price.")


def _consecutive(spec: T.InstrumentSpec, a: str, b: str) -> bool:
    pa, pb = specs.parse_series(a), specs.parse_series(b)
    ms = sorted(T.MONTH_CODES[c] for c in spec.months)
    i = ms.index(pa["month"])
    nxt = (pa["year"], ms[i + 1]) if i + 1 < len(ms) else (pa["year"] + 1, ms[0])
    return nxt == (pb["year"], pb["month"])


def runs_of(ids, spec: T.InstrumentSpec) -> list[list[str]]:
    """Dated contracts in order of expiration, cut wherever a contract between two of them is missing: only the contracts of one run are
    ever joined into one series."""
    def when(c: str) -> tuple[int, int]:
        p = specs.parse_series(c)
        return p["year"], p["month"]
    out: list[list[str]] = []
    for c in sorted(ids, key=when):
        if out and _consecutive(spec, out[-1][-1], c):
            out[-1].append(c)
        else:
            out.append([c])
    return out


def missing_between(ids, spec: T.InstrumentSpec) -> list[str]:
    """The contracts that are listed between the first and the last of `ids` and are not among them, in order."""
    got = [c for run in runs_of(ids, spec) for c in run]
    months, out, at = sorted(T.MONTH_CODES[c] for c in spec.months), [], got[0]
    while at != got[-1]:
        p = specs.parse_series(at)
        i = months.index(p["month"])
        at = specs.contract_id(spec.root, p["year"] + (i + 1 == len(months)), months[(i + 1) % len(months)])
        if at not in got:
            out.append(at)
    return out


def read_from(held: list[dict], rule: T.RollRule) -> list[date]:
    """The first trade date each contract of one run is read from. `held`, in order of expiration: {"expiration", "front_from", "dates"
    (its trade dates with bars, in order), "volume" (contracts traded on each)}. Shorter than `held` when a contract has no bars from the
    day the series would change to it: the series ends before it. The check of a plan and the builder both ask here."""
    froms: list[date] = []
    for k, h in enumerate(held):
        tds, ff = h["dates"], h["front_from"]
        if k == 0:
            froms.append(max(tds[0], ff) if ff and ff <= tds[-1] else tds[0])
            continue
        prev = held[k - 1]
        if rule.type == "calendar":
            due = prev["expiration"] - timedelta(days=rule.days)
            d = next((x for x in tds if x >= due), None)
        else:
            cross = next((x for x in tds if x >= froms[-1] and x in prev["volume"] and (h["volume"].get(x) or 0) > (prev["volume"][x] or 0)), None)
            latest = max((x for x in tds if x < prev["expiration"]), default=None)
            d = next((x for x in tds if x > cross), None) if cross else None
            if d is None or (latest is not None and d > latest):
                d = latest
        if d is None:
            break
        froms.append(d)
    return froms


def _held(f: pl.DataFrame, i: T.SeriesInfo) -> dict:
    g = f.group_by("trade_date").agg(pl.col("volume").sum().alias("v")).sort("trade_date")
    return {"expiration": i.expiration, "front_from": i.front_from, "dates": g["trade_date"].to_list(), "volume": dict(zip(g["trade_date"].to_list(), g["v"].to_list()))}


def build(contracts: list[tuple[pl.DataFrame, T.SeriesInfo]], spec: T.InstrumentSpec, rule: T.RollRule = T.RollRule(),
          adjust: str = "none") -> tuple[pl.DataFrame, T.SeriesInfo, pl.DataFrame]:
    """A continuous series (`<ROOT>.b`) from stored dated contracts at one bar size: each row keeps its own contract's price, a
    roll falls at the first bar of a trade date and starts a new segment, and `adj` carries the back-adjustment for signals only.
    A contract missing between two stored ones ends the series at the hole (the later part is not joined)."""
    if adjust not in ("none", "difference", "ratio"):
        raise ValueError("adjust is none, difference or ratio")
    if not contracts:
        raise ValueError("no dated contracts to build from")
    items = sorted(((f, i) for f, i in contracts if i.kind == "contract"), key=lambda x: x[1].expiration)
    sizes = {i.bar_seconds for _, i in items}
    if len(sizes) != 1:
        raise ValueError("every contract must have the same bar size")
    kept = [items[0]]
    for it in items[1:]:
        if not _consecutive(spec, kept[-1][1].series_id, it[1].series_id):
            break  # a hole: two series are not joined across it
        kept.append(it)
    froms = read_from([_held(f, i) for f, i in kept], rule)
    parts, rolls = [], []
    for k in range(len(froms)):
        f, i = kept[k]
        lo = froms[k]
        hi = froms[k + 1] if k + 1 < len(froms) else None
        part = f.filter(pl.col("trade_date") >= lo)
        if hi is not None:
            part = part.filter(pl.col("trade_date") < hi)
        parts.append(part.with_columns(pl.lit(i.series_id).alias("contract"), pl.lit(k).cast(pl.Int32).alias("segment")))
        if k > 0:
            pf, pi = kept[k - 1]
            first_ts = part["ts"][0] if part.height else None
            if first_ts is None:
                continue
            common = pf.select("ts", pl.col("close").alias("a")).join(f.select("ts", pl.col("close").alias("b")), on="ts").filter(pl.col("ts") < first_ts).sort("ts")
            fp, tp = (float(common["a"][-1]), float(common["b"][-1])) if common.height else (None, None)
            rolls.append({"ts": first_ts, "trade_date": lo, "from_contract": pi.series_id, "to_contract": i.series_id, "from_price": fp, "to_price": tp,
                          "gap": (tp - fp) if fp is not None else None, "ratio": (tp / fp) if fp else None, "how": "known", "confidence": None})
    frame = pl.concat(parts, how="diagonal").sort("ts")
    n = len(froms)
    gaps = [r["gap"] or 0.0 for r in rolls]
    ratios = [r["ratio"] or 1.0 for r in rolls]
    if adjust == "difference":
        per_seg = [float(sum(gaps[k:])) for k in range(n)]  # roll k (0-based) is between segment k and k+1
    elif adjust == "ratio":
        per_seg = [float(np.prod(ratios[k:])) if ratios[k:] else 1.0 for k in range(n)]
    else:
        per_seg = [0.0] * n
    frame = frame.with_columns(pl.col("segment").replace_strict(list(range(n)), per_seg, return_dtype=pl.Float64).alias("adj"),
                               pl.lit(f"{spec.root}.b").alias("series"))
    opens = [pl.col("opens").fill_null(pl.col("ts"))] if "opens" in frame.columns else []  # when the first price of a bar made here came (store.resample)
    frame = frame.select([pl.col(c).cast(t) for c, t in T.FRAME_SCHEMA.items()] + opens)
    i0 = kept[0][1]
    info = T.SeriesInfo(provider=i0.provider, series_id=f"{spec.root}.b", root=spec.root, kind="built_continuous", res=i0.res, bar_seconds=i0.bar_seconds,
                        adjustment="none", signal_adjust=adjust, rolls="known", roll_rule={**rule.model_dump(), "adjust": adjust},
                        synthetic=any(i.synthetic for _, i in kept), contracts=tuple(i.series_id for _, i in kept[:len(froms)]),
                        limitations=tuple(dict.fromkeys(x for _, i in kept for x in i.limitations)) + (
                            (f"the series ends at {kept[-1][1].series_id}: the next contract is not stored",) if len(kept) < len(items) else ()))
    return frame, info, (pl.DataFrame(rolls, schema=T.ROLL_SCHEMA) if rolls else _empty_rolls())


def signal_prices(frame: pl.DataFrame, info: T.SeriesInfo) -> pl.DataFrame:
    """sopen, shigh, slow, sclose: the prices signals read (price + adj, or price * adj); equal to the prices when signal_adjust is none."""
    cols = []
    for c in T.PRICE_COLUMNS:
        if info.signal_adjust == "difference":
            e = pl.col(c) + pl.col("adj")
        elif info.signal_adjust == "ratio":
            e = pl.col(c) * pl.col("adj")
        else:
            e = pl.col(c)
        cols.append(e.alias("s" + c))
    return frame.with_columns(cols)
