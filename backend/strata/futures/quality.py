"""The data-quality report of one futures dataset (design section 2.3). It counts; it never repairs."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import polars as pl

from strata.futures import sessions
from strata.futures import types as T


TZ_CHECK_MIN_BARS = 300  # about one regular-hours day of 1-minute bars; fewer cannot show which hour is the busiest
JUMP = 1.10  # one intraday bar against its neighbours: an index future is halted before it moves 10% in that time, so such a price is doubted


def _ny_minutes(frame: pl.DataFrame) -> pl.DataFrame:
    loc = pl.col("ts").dt.convert_time_zone(T.NY)
    return frame.with_columns((loc.dt.hour().cast(pl.Int32) * 60 + loc.dt.minute().cast(pl.Int32)).alias("_m"), loc.dt.weekday().alias("_wd"), loc.dt.hour().alias("_h"))


def _bars(k: int) -> str:
    return "bar" if k == 1 else "bars"


def _g(x: float) -> str:
    return f"{x:,.10g}"


def _jumps(frame: pl.DataFrame) -> list[tuple[str, int, str]]:
    """Prices more than 10% away from the bars beside them, as findings: a bar (or its high or low) that stands alone, and a step the prices
    keep. Bars more than four days apart are not neighbours; a bar with a price at or below 0 has no percent and is not compared."""
    if frame.height < 2:
        return []
    ts = frame["ts"]
    prices = frame.select(T.PRICE_COLUMNS).to_numpy()
    o, h, l, c = np.where((prices > 0).all(axis=1), prices.T, np.nan)
    near = np.diff(ts.dt.epoch("s").to_numpy()) <= 4 * 86400
    before, after = np.r_[np.nan, np.where(near, c[:-1], np.nan)], np.r_[np.where(near, c[1:], np.nan), np.nan]
    up, down = np.fmax(before, after), np.fmin(before, after)
    with np.errstate(invalid="ignore"):  # a comparison with a missing neighbour is False
        alone = ~np.isnan(before + after) & ((c > up * JUMP) | (c * JUMP < down))
        reach = ~alone & ((h > np.fmax(np.fmax(o, c), up) * JUMP) | (l * JUMP < np.fmin(np.fmin(o, c), down)))
        step = (np.fmax(before, c) > np.fmin(before, c) * JUMP) & ~np.isnan(before) & ~alone & ~np.r_[False, alone[:-1]]
    out = []
    if (odd := alone | reach).any():
        k, m = int(np.argmax(odd)), int(odd.sum())
        what = (f"close {_g(c[k])}" if alone[k] else f"high {_g(h[k])}, low {_g(l[k])}") + f" beside {' and '.join(_g(x) for x in (before[k], after[k]) if x == x) or _g(c[k])}"
        out.append(("price_jumps", m, f"{m} {_bars(m)} with a price more than 10% away from the bars beside {'it' if m == 1 else 'them'} (the first at {ts[k]:%Y-%m-%d %H:%M} UTC: "
                                      f"{what}): a wrong price makes trades that never were, so look at {'it' if m == 1 else 'them'} before using these bars"))
    if step.any():
        k, m = int(np.argmax(step)), int(step.sum())
        out.append(("price_steps", m, f"{'one place' if m == 1 else f'{m} places'} where the price steps more than 10% from one bar to the next and stays there (the first at "
                                      f"{ts[k]:%Y-%m-%d %H:%M} UTC: from {_g(before[k])} to {_g(c[k])}): the bars may be of two instruments, or adjusted in part"))
    return out


def _hm(minute: int) -> str:
    return f"{minute // 60 % 24:02d}:{minute % 60:02d}"


def _clock(f: pl.DataFrame, bs: int, known: bool) -> tuple[bool | None, str]:
    """(whether the bars' clock is read rightly, what shows it). Futures trade from 18:00 to 17:00 New York, so bars of whole sessions leave one hour
    of the day empty, the daily halt, and bars of the day session alone begin at 09:30. The busiest hour shows neither: read an hour or six wrong it
    still falls on the open or the close. None: the bars cannot tell. `known`: an index future of Strata's own list, whose day session is known."""
    if bs > 3600:
        return None, ""
    f = f.with_columns(pl.col("ts").dt.convert_time_zone(T.NY).dt.date().alias("_d"))
    on = pl.concat([f.select(((pl.col("_m") // 30 + k) % 48).alias("slot"), "_d") for k in range(max(1, bs // 1800))]).unique().group_by("slot").len()
    seen = np.zeros(48)  # on how many days each half hour of the day has a bar, against the half hour seen most often
    seen[on["slot"].to_numpy()] = on["len"].to_numpy() / on["len"].max()
    rest, begins = 0, 0  # the longest stretch of half hours without bars, and the half hour that ends it
    for a in range(48):
        k = 0
        while k < 48 and seen[(a + k) % 48] < .1:
            k += 1
        if k > rest:
            rest, begins = k, (a + k) % 48
    if rest == 0:
        return (False, "bars start in the daily halt, from 17:00 to 18:00 New York, as often as at other times of the day: the file's clock is read wrongly, or it changes inside the file"
                ) if known and bs <= 1800 and min(seen[34], seen[35]) >= .5 else (None, "")
    if min(seen[begins], seen[(begins - rest - 1) % 48]) < .5:
        return None, ""  # no clear edge: too few trades in those hours
    start = int(f.filter(pl.col("_m") // 30 == begins).group_by("_d").agg(pl.col("_m").min())["_m"].mode().min())  # type: ignore[arg-type]
    far = lambda m: {30: "half an hour", 60: "an hour"}.get(abs(m)) or (f"{abs(m) // 60} hours" if m % 60 == 0 else f"{abs(m) // 60} and a half hours")  # noqa: E731
    beside = lambda m: "late" if m > 0 else "early"  # noqa: E731
    dated = lambda m: (f"{'a bar' if bs < 3600 else 'an hour'} {beside(m)}: the file dates a bar when it {'ends' if m > 0 else 'begins'}, and it was read the other way"  # noqa: E731
                       + (f", or its clock was read an hour {beside(m)}" if bs == 3600 else ""))
    if rest <= 3:
        off, halted = (start - 18 * 60 + 720) % 1440 - 720, f.filter(pl.col("_m") == 17 * 60)["_d"].n_unique() >= .5 * f["_d"].n_unique()
        if known and abs(off) == bs // 60 and (off < 0 or halted):
            return False, f"a day's first bar starts at {_hm(start)} New York and not at 18:00, {dated(off)}"
        if begins == 36:
            return True, "In these bars a day starts at 18:00 New York, after the daily halt, so the file's clock is read rightly."
        off = ((begins - 36) * 30 + 720) % 1440 - 720
        return (False, f"the daily halt of these futures, from 17:00 to 18:00 New York, lies from {_hm((begins - rest) % 48 * 30)} to {_hm(begins * 30)} in these bars: "
                       f"the file's clock is read {far(off)} {beside(off)}") if known else (None, "")
    if 32 <= rest <= 36 and known:
        off = start - (9 * 60 + 30)
        if off == 0:
            return True, "In these bars a day starts at 09:30 New York, when the day session opens, so the file's clock is read rightly."
        if abs(off) == bs // 60:
            return False, f"a day's first bar starts at {_hm(start)} New York and not at 09:30, when the day session opens, {dated(off)}"
        if off % 60 == 0:
            return False, (f"in these bars a day starts at {_hm(start)} New York, and the day session opens at 09:30: if they are of the day session, the file's clock is read "
                           f"{far(off)} {beside(off)}")
    return None, ""


def _wider(frame: pl.DataFrame, bs: int) -> tuple[int, int, datetime] | None:
    """Bars of a larger size among those of the file's own: through a whole hour they start every 5, 10 or 15 minutes and at no other minute, which bars
    left out for want of a trade do not. (minutes, how many, the first hour); None under one bar in a hundred."""
    best = None
    for m in (5, 10, 15):
        if m * 60 > bs and m * 60 % bs == 0:
            hours = frame.group_by(pl.col("ts").dt.truncate("1h").alias("hour")).agg(pl.len().alias("n"), (pl.col("ts").dt.minute() % m == 0).all().alias("on"))
            hours = hours.filter(pl.col("on") & (pl.col("n") == 60 // m))
            k = int(hours["n"].sum() or 0)
            if k >= max(20, frame.height / 100) and (best is None or k > best[1]):
                best = m, k, hours["hour"].min()
    return best


def report(frame: pl.DataFrame, info: T.SeriesInfo, spec: T.InstrumentSpec, duplicates_dropped: int | None = None,
           rolls: pl.DataFrame | None = None, first: list[tuple[str, int, str]] = (), about: list[tuple[str, int, str]] = ()) -> dict:
    """`findings`: what was found, each with its kind, count and words, the ones that can make a figure wrong before the others; `warnings` are
    the same words alone. `about`: findings of the reader of a file on the file as a whole, which are said before all others; `first`: those on
    single rows, which come right after the doubted prices."""
    n = frame.height
    out: dict = {"series": info.series_id, "provider": info.provider, "res": info.res, "kind": info.kind, "bars": n,
                 "first": None, "last": None, "trade_dates": 0, "warnings": [], "findings": [], "usable_for": []}

    def say(kind: str, count: int, words: str) -> None:
        out["findings"].append({"kind": kind, "count": count, "words": words})
        out["warnings"].append(words)
    bs = info.bar_seconds
    daily = bs >= 86400
    f, right, shown = None if daily or n == 0 else _ny_minutes(frame), None, ""
    if f is not None and spec.calendar != "always":
        right, shown = _clock(f, bs, spec.root in T.BUILTIN_SPECS)
    for finding in (*about, *([("time_zone", 1, shown)] if right is False else []), *(() if daily else _jumps(frame)), *first):
        say(*finding)
    if n == 0:
        say("no_bars", 0, "no bars")
        return out
    out["first"], out["last"] = frame["ts"].min().isoformat(), frame["ts"].max().isoformat()
    per = frame.group_by("trade_date").len()
    out["trade_dates"] = per.height
    out["first_trade_date"], out["last_trade_date"] = str(frame["trade_date"].min()), str(frame["trade_date"].max())
    out["bars_per_trade_date"] = {"median": float(per["len"].median()), "min": int(per["len"].min()), "max": int(per["len"].max())}
    out["duplicates_dropped"] = duplicates_dropped
    out["null_prices"] = int(frame.select(pl.any_horizontal([pl.col(c).is_null() for c in T.PRICE_COLUMNS]).sum()).item())
    above_zero = spec.root in T.BUILTIN_SPECS  # an instrument the user added may have traded below 0, as crude oil has
    bad = frame.filter((pl.col("high") < pl.col("low")) | (pl.col("open") > pl.col("high")) | (pl.col("open") < pl.col("low"))
                       | (pl.col("close") > pl.col("high")) | (pl.col("close") < pl.col("low"))
                       | (pl.lit(above_zero) & pl.any_horizontal([pl.col(c) <= 0 for c in T.PRICE_COLUMNS])))
    out["bad_bars"] = {"count": bad.height, "examples": [r.isoformat() for r in bad["ts"].head(5).to_list()]}
    if out["bad_bars"]["count"]:
        say("bad_bars", out["bad_bars"]["count"], f"{out['bad_bars']['count']} {_bars(out['bad_bars']['count'])} with high below low, open or close outside the range"
            + (", or a price at or below 0" if above_zero else ""))
    tick = spec.tick_size
    offs = frame.select(pl.any_horizontal([((pl.col(c) / tick) - (pl.col(c) / tick).round(0)).abs() > 1e-6 for c in T.PRICE_COLUMNS]).sum()).item()
    out["off_tick"] = {"count": int(offs), "share": round(offs / n, 6)}
    vol = frame["volume"]
    out["volume_null"] = int(vol.is_null().sum())
    out["negative_volume"] = int((vol < 0).sum()) if vol.null_count() < n else 0
    # F-150: a bar dated after today cannot be a recorded price. An intraday bar is asked by its own time (this evening's bars belong to
    # tomorrow's trade date and are no future ones), a daily bar by its trade date.
    today, now = date.today(), datetime.now(timezone.utc)
    out["future_dated"] = int(frame.filter(pl.col("trade_date") > sessions.trade_date_of(now) if daily else pl.col("ts") > now).height)
    if out["future_dated"]:
        say("future", out["future_dated"], f"{out['future_dated']} {_bars(out['future_dated'])} dated after today ({today}) or later than now: not a recorded price; check the file's dates")
    out["zero_volume_share"] = round(float((vol == 0).sum()) / n, 6) if vol.null_count() < n else None
    if f is not None:
        out["in_break"] = int(f.filter((pl.col("_m") >= 17 * 60) & (pl.col("_m") < 18 * 60)).height) if spec.calendar != "always" else None
        out["outside_week"] = int(f.filter(((pl.col("_wd") == 5) & (pl.col("_m") >= 17 * 60)) | (pl.col("_wd") == 6)
                                           | ((pl.col("_wd") == 7) & (pl.col("_m") < 18 * 60))).height) if spec.calendar != "always" else None
        byh = f.group_by("_h").agg(pl.col("volume").sum()).sort("volume", descending=True)
        top = int(byh["_h"][0]) if byh.height and vol.null_count() < n else None
        # F-150: the busiest hour of a handful of bars says nothing about the time zone: judged only with a day of bars or more. It can show a wrong
        # clock where the hours of trading do not, never a right one: an hour's shift at the open passes it.
        if right is None and top is not None and n >= TZ_CHECK_MIN_BARS and top not in (9, 10, 15) and spec.calendar != "always":
            right = False
            say("time_zone", 1, f"the busiest New York hour is {top}:00, not 09:00-10:00 or 15:00-16:00: the time zone may be read wrongly")
        out["timezone_check"] = {"busiest_ny_hour": top, "ok": right, "bars_needed": TZ_CHECK_MIN_BARS,
                                 "words": shown if right else None if right is False or spec.calendar == "always" else "Whether the file's clock is read rightly cannot be told from these bars."}
        # users r2 A14: a file of regular hours only made every trade date look cut short ("early closes") while the check said nothing
        outside = int(f.filter((pl.col("_m") < 9 * 60 + 30) | (pl.col("_m") >= 16 * 60)).height)
        out["bars_outside_regular_hours"] = outside if spec.calendar != "always" else None
        if spec.calendar != "always" and outside == 0 and n >= TZ_CHECK_MIN_BARS:
            say("regular_hours_only", n, "no bars outside 09:30-16:00 New York: the file holds regular hours only, no overnight session, so every trade "
                "date's bars stop at 16:00 (read as short sessions, not early closes) and the Asia and London sessions have no bars")
        off = frame.filter((pl.col("ts").dt.epoch("s") % bs).is_between(T.ENTRY_GRACE_MINUTES * 60, bs - 1)) if spec.calendar != "always" else frame.clear()
        if off.height:
            b = bs // 60
            some = f"the {b}-minute bars" if off.height == n else f"{off.height:,} of the {n:,} {b}-minute bars"
            say("off_clock", off.height, f"{some} start at {sessions.hours_of(sessions.begins(off['ts']))} New York time and not on "
                f"{'the hour' if b == 60 else 'a whole number of bars after the hour'}: a question can only name times at which one of them starts or ends"
                + (", and 10:00 or 16:00 falls inside a bar. Import bars of 30 minutes or less to ask about those" if b == 60 else ""))
    wider = None if daily else _wider(frame, bs)
    if wider:
        m, k, at = wider[0], wider[1], wider[2].astimezone(sessions.NYZ)
        say("two_sizes", k, f"{k:,} of the {n:,} bars start only every {m} minutes, such as those from {at:%H:%M} New York time on {at:%Y-%m-%d}: they look like {m}-minute bars among "
            f"{bs // 60}-minute ones, and are read as {bs // 60}-minute bars. Export the file in one bar size to be sure")
    st = sessions.session_table(frame)
    closed = st.filter(pl.col("status") == "closed")
    out["weekdays_without_bars"] = [{"date": str(d), "label": "nyse_holiday" if h else "unexplained"}
                                    for d, h in zip(closed["trade_date"].to_list(), closed["nyse_holiday"].to_list())]
    if not daily:
        short = st.filter(pl.col("status") == "short")
        out["short_sessions"] = [{"date": str(d), "last_bar_ends_ny": (t + timedelta(seconds=bs)).astimezone(sessions.NYZ).strftime("%H:%M")}
                                 for d, t in zip(short["trade_date"].to_list(), short["last_ts"].to_list())]
        ts = frame["ts"].dt.epoch("s").to_numpy()
        td = frame["trade_date"].to_numpy()
        same = td[1:] == td[:-1]
        dt = np.diff(ts)
        missing = (dt // bs - 1)
        # a gap inside one trade date that is not the 17:00-18:00 break (the break falls between trade dates)
        sel = same & (missing > 5)
        out["gaps_inside_sessions"] = {"count": int(sel.sum()), "largest_bars": int(missing[sel].max()) if sel.any() else 0,
                                       "largest_at": frame["ts"][int(np.argmax(np.where(sel, missing, -1)))].isoformat() if sel.any() else None}
        out["missing_bars_inside_sessions"] = int(np.where(same & (missing > 0), missing, 0).sum())
    c = frame["close"].to_numpy()
    runs, cur = 0, 1
    for k in range(1, len(c)):
        cur = cur + 1 if c[k] == c[k - 1] else 1
        if cur == 20:
            runs += 1
    out["flat_runs"] = runs
    if info.kind == "contract" and info.front_from:
        back = frame.filter(pl.col("trade_date") < info.front_from)
        out["back_month_share"] = round(back.height / n, 4)
        out["front_from"] = str(info.front_from)
        if back.height:
            say("back_month", back.height, f"{back.height} of {n} bars ({back.height / n:.0%}) are from before {info.front_from}, when {info.series_id} was not "
                "the front contract: thin back-month trading, not front-month history")
    if rolls is not None and rolls.height:
        out["rolls"] = [{k: (str(v) if isinstance(v, date) else v) for k, v in r.items()} for r in rolls.iter_rows(named=True)]
        un, given = (rolls.filter(pl.col("how") == how).height for how in ("unlocated", "declared"))
        n_w = rolls.height
        say("rolls", n_w, f"{n_w} {'change' if n_w == 1 else 'changes'} of contract, given by the table that came with the file" if given == n_w else
            f"{n_w} roll {'window' if n_w == 1 else 'windows'} (dates when the provider may have switched contract months): "
            + (f"{given} given by a table that came with a file, " if given else "") + f"{n_w - un - given} located by the size of the price jump, {un} not located (each day of "
            f"{'that window' if un == 1 else 'those windows'} is treated as its own piece, so no move is measured across it). A switch on another date or at another hour is not noticed")
    if out["negative_volume"]:
        say("negative_volume", out["negative_volume"], f"{out['negative_volume']} {_bars(out['negative_volume'])} with a negative volume")
    if out["off_tick"]["count"]:
        say("off_tick", out["off_tick"]["count"], f"{out['off_tick']['count']} bars ({out['off_tick']['share']:.2%}) have a price off the {tick} tick grid"
            + (f": {spec.root} trades in steps of {tick}, so the file may hold another instrument or prices adjusted by its provider"
               if out["off_tick"]["share"] > 0.5 else ""))
    if not daily and out.get("in_break"):
        say("in_break", out["in_break"], f"{out['in_break']} bars start in the 17:00-18:00 New York break")
    if not daily and out.get("outside_week"):
        say("outside_week", out["outside_week"], f"{out['outside_week']} bars fall outside the trading week (Friday 17:00 to Sunday 18:00 New York)")
    if not daily and out["missing_bars_inside_sessions"]:
        k, g = out["missing_bars_inside_sessions"], out["gaps_inside_sessions"]
        say("missing_bars", k, f"{k} {_bars(k)} missing inside trade dates"
            + (f", in {g['count']} {'gap' if g['count'] == 1 else 'gaps'} of more than five bars and shorter ones; the longest, {g['largest_bars']} bars, begins after "
               f"{g['largest_at'][:16].replace('T', ' ')} UTC" if g["count"] else ", never more than five in a row" + ("" if wider else ": minutes without a trade have no bar")))
    unexplained = sum(1 for w in out["weekdays_without_bars"] if w["label"] == "unexplained")
    if unexplained:
        say("weekdays_without_bars", unexplained, f"{unexplained} {'weekday' if unexplained == 1 else 'weekdays'} without bars that {'is not an NYSE holiday' if unexplained == 1 else 'are not NYSE holidays'}")
    if daily:
        # F-146/F-152: futures studies and backtests look inside a trade date and refuse daily bars; a daily series is stored and listed only
        out["usable_for"].append(f"nothing yet: futures studies and backtests refuse daily bars (they look inside a trade date); the "
                                 f"{out['first_trade_date']} to {out['last_trade_date']} daily bars are kept and listed"
                                 + ("; which hours a daily bar covers is not stated by its source" if info.daily_basis in (None, "unknown") else ""))
    else:
        sizes = [k for k, v in T.BAR_SIZES.items() if v >= bs and v % bs == 0 and v < 86400]
        span_from = str(info.front_from) if info.kind == "contract" and info.front_from and str(info.front_from) > out["first_trade_date"] else out["first_trade_date"]
        if span_from > out["last_trade_date"]:
            # F-150: a contract whose bars all precede its front-month date has no front-month part; never a range that ends before it starts
            out["usable_for"].append(f"no front-month trade dates: {info.series_id} becomes the front contract on {span_from}, after its last "
                                     f"bar ({out['last_trade_date']})")
        else:
            out["usable_for"].append(f"bar sizes {', '.join(sizes)}; trade dates {span_from} to {out['last_trade_date']}"
                                     + (" (front-month part)" if span_from != out["first_trade_date"] else ""))
    return out


def report_dataset(store, key) -> dict:
    """The report of one stored dataset (`store` a FuturesStore)."""
    from strata.futures import specs
    ref = T.SeriesRef(key.provider, key.symbol)
    frame, info = store.load(ref, key.res)
    rolls = store.rolls(ref, key.res) if info.kind == "provider_continuous" else None
    rep = report(frame, info, specs.get(info.root, store.m), rolls=rolls)
    rep["dataset"] = key.id
    d = store.m.descriptor(key)
    for k in ("dropped_outside_hours", "dropped_bad_prices", "source_symbol", "delayed", "daily_basis", "adjustment"):
        if k in d:
            rep[k] = d[k]
    return rep
