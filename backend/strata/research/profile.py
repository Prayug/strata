"""Two questions the study engine was not built for, computed directly from the stored bars.

  timing      when during the session something happens: the half hour in which the day's high (or low) was made, or how
              much the price moves in each part of the session
  breakdown   the same daily measurement grouped by weekday or by month, with a test of whether the groups differ by more
              than chance would make them

Both are descriptive. Every figure is counted from stored sessions, the sessions behind every figure are kept so they can be
listed, and nothing is projected forward.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import polars as pl

from strata.data.store import MarketStore

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _whole_sessions(m: pl.DataFrame) -> pl.Series:
    """Dates whose one-minute bars cover the session: the first bar within 15 minutes of the open and the last ending within
    15 minutes of the close (13:00 on an early-close day). The study engine's bar store applies the same rule; a session
    that starts late or ends early would put its high in the wrong bucket and give a wrong open."""
    from strata.core import calendar as cal
    g = m.group_by("d").agg(first=pl.col("mod").min(), last=pl.col("mod").max())
    if g.is_empty():
        return pl.Series("d", [], dtype=pl.Date)
    close = [cal.session_close_time(x) for x in g["d"].to_list()]
    g = g.with_columns(cm=pl.Series([c.hour * 60 + c.minute for c in close], dtype=pl.Int32))
    return g.filter((pl.col("first") <= 585) & (pl.col("last") + 1 >= pl.col("cm") - 15))["d"]


def _round4(df: pl.DataFrame) -> pl.DataFrame:
    """Prices rounded to 4 decimals as they are loaded (V11), as numpy.round does in every calculation. The daily record is
    stored in single precision (280.68 is held as 280.679993) and the minute bars are decimal: unrounded, a float32 artefact
    decided whether a minute low was "below" a daily low it equals."""
    return df.with_columns([pl.Series(c, np.round(df[c].to_numpy().astype(float), 4)) for c in ("open", "high", "low", "close") if c in df.columns])


OPS = ("<", "<=", ">", ">=", "=", "abs>=")


def _cmp(x: pl.Expr, op, v) -> pl.Expr:
    """`x op v` for the comparison named. An operator this does not know is refused: until V11 any other operator was read
    as ">" (or "<="), silently answering a different question."""
    if op == "abs>=":
        return x.abs() >= v
    if op not in OPS:
        raise ValueError(f"unknown comparison {op!r} (known: {', '.join(OPS)})")
    return (x < v) if op == "<" else (x <= v) if op == "<=" else (x > v) if op == ">" else (x >= v) if op == ">=" else (x == v)


def _minutes(store: MarketStore, sym: str) -> pl.DataFrame:
    m = store.read_minutes(sym, provider="alpaca")
    if m.is_empty():
        m = store.read_minutes(sym)
    if m.is_empty():
        return m
    m = _round4(m).with_columns(et=pl.col("ts").dt.convert_time_zone("America/New_York"))
    return m.with_columns(d=pl.col("et").dt.date(), mod=pl.col("et").dt.hour().cast(pl.Int32) * 60 + pl.col("et").dt.minute().cast(pl.Int32)).filter((pl.col("mod") >= 570) & (pl.col("mod") < 960))


def _daily(store: MarketStore, sym: str) -> pl.DataFrame:
    d = store.read_daily(sym).sort("date")
    if d.is_empty():
        raise LookupError(f"No daily history is stored for {sym}.")
    d = _round4(d)
    # The session's open is the engine's: the first one-minute bar's open where whole sessions of minute bars are stored, the
    # daily record's open before that. (Until V9 these profiles used the daily open throughout while studies used the
    # minute open, so "how often does SPY gap up 1%" gave 352 here and 353 in a study; the reference check found it.)
    m = _minutes(store, sym)
    if not m.is_empty():
        whole = _whole_sessions(m)
        # V11: so are its high and low, the highest bar high (lowest bar low) together with the official close; the previous
        # session's are its own by the same rule. Until V11 the high and low were the daily record's throughout, while the
        # study engine took both sides from the minute bars: "below the previous session's low" was 3,824 here, 3,881 there.
        fo = m.filter(pl.col("d").is_in(whole.implode())).sort(["d", "mod"]).group_by("d", maintain_order=True).agg(
            pl.col("open").first().alias("_mo"), pl.col("high").max().alias("_mh"), pl.col("low").min().alias("_ml")).rename({"d": "date"})
        d = d.join(fo, on="date", how="left").with_columns(
            open=pl.coalesce(pl.col("_mo"), pl.col("open")),
            high=pl.when(pl.col("_mh").is_not_null()).then(pl.max_horizontal(pl.col("_mh"), pl.col("close"))).otherwise(pl.col("high")),
            low=pl.when(pl.col("_ml").is_not_null()).then(pl.min_horizontal(pl.col("_ml"), pl.col("close"))).otherwise(pl.col("low"))).drop("_mo", "_mh", "_ml")
    d = d.with_columns(prev_close=pl.col("close").shift(1), prev2_close=pl.col("close").shift(2), prev_high=pl.col("high").shift(1), prev_low=pl.col("low").shift(1),
                       prev_date=pl.col("date").shift(1))
    d = d.with_columns(gap=(pl.col("open") / pl.col("prev_close") - 1) * 100, prev_return=(pl.col("prev_close") / pl.col("prev2_close") - 1) * 100,
                       oc=(pl.col("close") / pl.col("open") - 1) * 100, cc=(pl.col("close") / pl.col("prev_close") - 1) * 100, wd=pl.col("date").dt.weekday() - 1, mo=pl.col("date").dt.month())
    # streaks ending the previous session, counted here over every stored session: until V11 they were counted on the rows
    # left by earlier filters and the period cut ([weekday Mon, up_streak >= 2] gave 277 sessions, the reverse order 232)
    up, dn, ups, dns = 0, 0, [], []
    for r in d["cc"].to_list():
        ups.append(up)
        dns.append(dn)
        up, dn = (up + 1, 0) if r is not None and r > 0 else (0, dn + 1) if r is not None and r < 0 else (0, 0)
    return d.with_columns(up_streak=pl.Series(ups, dtype=pl.Int64), down_streak=pl.Series(dns, dtype=pl.Int64))


def _vix(store: MarketStore, sessions: pl.DataFrame) -> pl.DataFrame | None:
    """(date, vix_prev). Given the instrument's sessions (with `prev_date`, from _daily): the VIX close dated the instrument's
    previous session, null when the VIX has no row that day (V11, as the reference does; the VIX file's previous row was a
    holiday row on 38 to 41 SPY sessions). The sessions are required: the VIX file's own previous row is another day."""
    v = store.read_daily("VIX")
    if v.is_empty():
        return None
    v = _round4(v.sort("date"))
    return sessions.select("date", "prev_date").join(v.select(pl.col("date").alias("prev_date"), pl.col("close").alias("vix_prev")), on="prev_date", how="left").select("date", "vix_prev")


def _filter_days(store: MarketStore, d: pl.DataFrame, conditions: list[dict]) -> tuple[pl.DataFrame, list[str]]:
    """Sessions that meet conditions known by the open (previous session's move, the gap, the weekday, the VIX, a streak).
    Returns the filtered sessions and the conditions that cannot be evaluated here (reported, never dropped)."""
    out, cannot = d, []
    for c in conditions or []:
        k, op, v = c.get("key"), c.get("op"), c.get("value")
        if k in ("prev_return", "gap"):
            out = out.filter(_cmp(pl.col(k), op, v))
        elif k == "weekday":
            out = out.filter(pl.col("wd") == ["Mon", "Tue", "Wed", "Thu", "Fri"].index(v))
        elif k == "vix":
            vx = _vix(store, out)
            if vx is None:
                cannot.append("the VIX (no VIX history is stored)")
                continue
            # the operator as given (until V11 ">=" was applied as ">" and anything else as "<")
            out = out.join(vx, on="date", how="left").filter(_cmp(pl.col("vix_prev"), op, v)).drop("vix_prev")
        elif k in ("up_streak", "down_streak"):
            # counted in _daily over every session; the operator as given (until V11 always ">=": "= 3" counted 3 or more)
            out = out.filter(_cmp(pl.col(k), op, int(v)))
        else:
            cannot.append(c.get("text") or k)
    return out, cannot


def _period(d: pl.DataFrame, period) -> pl.DataFrame:
    if period and period[0]:
        d = d.filter(pl.col("date") >= date.fromisoformat(period[0]))
    if period and len(period) > 1 and period[1]:
        d = d.filter(pl.col("date") <= date.fromisoformat(period[1]))
    return d


TIMING_MEASURES = ("abs_move", "range", "high_time", "low_time")


def timing(store: MarketStore, symbol: str, measure: str = "abs_move", bucket: int = 30, period=None, conditions: list[dict] | None = None) -> dict:
    """When during the session: the bucket of the day's high or low, or the average absolute move per bucket."""
    if measure not in TIMING_MEASURES:  # until V11 any other measure was answered as abs_move, silently
        raise ValueError(f"unknown measure {measure!r} for when something happens during the session (known: {', '.join(TIMING_MEASURES)})")
    m = _minutes(store, symbol)
    source = "alpaca 1-minute bars (consolidated tape)"
    if m.is_empty():
        raise LookupError(f"No intraday history is stored for {symbol}: when something happens during the day cannot be measured.")
    days = _period(_daily(store, symbol), period)
    days, cannot = _filter_days(store, days, conditions or [])
    m = m.filter(pl.col("d").is_in(days["date"].implode()))
    # whole sessions only (early closes kept: their buckets end sooner). Until V9 any session reaching 13:00 counted as an
    # early close, so SPY 2019-08-12, whose bars stop at 15:31, was counted with its high possibly missing.
    keep = _whole_sessions(m)
    m = m.filter(pl.col("d").is_in(keep.implode())).sort(["d", "mod"])
    m = m.with_columns(b=((pl.col("mod") - 570) // bucket).cast(pl.Int32))
    nb = (390 + bucket - 1) // bucket
    labels = [f"{(570 + i * bucket) // 60:02d}:{(570 + i * bucket) % 60:02d}" for i in range(nb)]
    ends = [f"{min(570 + (i + 1) * bucket, 960) // 60:02d}:{min(570 + (i + 1) * bucket, 960) % 60:02d}" for i in range(nb)]
    n_days = int(keep.len())
    if n_days == 0:
        raise LookupError(f"No whole session of intraday bars is stored for {symbol} in that period.")
    per_session = []
    if measure in ("high_time", "low_time"):
        col = "high" if measure == "high_time" else "low"
        ext = m.group_by("d", maintain_order=True).agg(pl.col("b").sort_by(col, descending=(measure == "high_time"), maintain_order=True).first().alias("bucket"),
                                                     pl.col("mod").sort_by(col, descending=(measure == "high_time"), maintain_order=True).first().alias("minute"))
        cnt = ext.group_by("bucket").agg(n=pl.len())
        counts = {int(r["bucket"]): int(r["n"]) for r in cnt.iter_rows(named=True)}
        rows = [{"start": labels[i], "end": ends[i], "sessions": counts.get(i, 0), "share": counts.get(i, 0) / n_days * 100} for i in range(nb)]
        per_session = [{"date": r["d"].isoformat(), "bucket": labels[int(r["bucket"])], "time": f"{int(r['minute']) // 60:02d}:{int(r['minute']) % 60:02d}"} for r in ext.sort("d").iter_rows(named=True)]
        top = max(rows, key=lambda r: r["sessions"])
        even = 100 / nb
        value_name = "share of sessions"
    else:
        # the absolute move of each bucket: |last close / first open - 1|, averaged over sessions; or (V10, measure "range")
        # its range: (highest high - lowest low) / first open
        bb = m.group_by(["d", "b"], maintain_order=True).agg(o=pl.col("open").first(), c=pl.col("close").last(), hi=pl.col("high").max(), lo=pl.col("low").min())
        bb = bb.with_columns(mv=(((pl.col("hi") - pl.col("lo")) / pl.col("o") * 100) if measure == "range" else ((pl.col("c") / pl.col("o") - 1).abs() * 100)))
        agg = bb.group_by("b").agg(mean=pl.col("mv").mean(), median=pl.col("mv").median(), n=pl.len())
        a = {int(r["b"]): r for r in agg.iter_rows(named=True)}
        # the bucket with the largest move of each session
        big = bb.sort(["d", "mv"], descending=[False, True]).group_by("d", maintain_order=True).first()
        bigc = {int(r["b"]): int(r["n"]) for r in big.group_by("b").agg(n=pl.len()).iter_rows(named=True)}
        rows = [{"start": labels[i], "end": ends[i], "mean_abs_move_pct": float(a[i]["mean"]) if i in a else None, "median_abs_move_pct": float(a[i]["median"]) if i in a else None,
                 "sessions": int(a[i]["n"]) if i in a else 0, "largest_move_share": bigc.get(i, 0) / n_days * 100} for i in range(nb)]
        top = max([r for r in rows if r["mean_abs_move_pct"] is not None], key=lambda r: r["mean_abs_move_pct"])
        even = None
        value_name = "average high-to-low range" if measure == "range" else "average size of the move"
        per_session = [{"date": r["d"].isoformat(), "bucket": labels[int(r["b"])], "move_pct": round(float(r["mv"]), 4)} for r in big.sort("d").iter_rows(named=True)]
    first, last = keep.min(), keep.max()
    return {"kind": "timing", "symbol": symbol, "measure": measure, "bucket_minutes": bucket, "buckets": rows, "sessions": n_days, "first": first.isoformat(), "last": last.isoformat(),
            "top": top, "even_share": even, "value_name": value_name, "per_session": per_session, "conditions_not_evaluated": cannot, "source": source,
            "notes": ["Only whole sessions of one-minute bars are used; a session the provider holds in part is left out."] + ([f"Not applied (cannot be evaluated here): {', '.join(cannot)}."] if cannot else [])}


SHARE_MEASURES = {"close>open": ("oc", 1, "closing above the open"), "close<open": ("oc", -1, "closing below the open"),
                  "close>prev_close": ("cc", 1, "closing above the previous close"), "close<prev_close": ("cc", -1, "closing below the previous close")}


AVERAGE_MEASURES = {"open_to_close": "oc", "return": "oc", "close_to_close": "cc"}


def _wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    z, ph = 1.96, k / n
    den = 1 + z * z / n
    mid, half = (ph + z * z / (2 * n)) / den, z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return [float((mid - half) * 100), float((mid + half) * 100)]


def breakdown(store: MarketStore, symbol: str, by: str = "weekday", measure: str = "open_to_close", period=None, conditions: list[dict] | None = None) -> dict:
    """A daily measurement grouped by weekday or month, each group against all the others.

    `measure` is an average (open_to_close, close_to_close) or, V10, a share of days (SHARE_MEASURES: "close<prev_close" is
    the share of days that closed below the previous close). Every group also carries both averages and both up-shares, so
    that a word with two readings ("red") can be answered with both."""
    # an unknown grouping or measure is refused: until V11 any other grouping was read as month and any other measure as the
    # open-to-close move ("best overnight return" answered with the open-to-close average)
    if by not in ("weekday", "month"):
        raise ValueError(f"unknown grouping {by!r} (known: weekday, month)")
    if measure not in SHARE_MEASURES and measure not in AVERAGE_MEASURES:
        raise ValueError(f"unknown measure {measure!r} (known: {', '.join(list(AVERAGE_MEASURES) + list(SHARE_MEASURES))})")
    d = _period(_daily(store, symbol), period).drop_nulls(["prev_close"])
    d, cannot = _filter_days(store, d, conditions or [])
    share = SHARE_MEASURES.get(measure)
    col = share[0] if share else AVERAGE_MEASURES[measure]
    sign = share[1] if share else 0
    key = "wd" if by == "weekday" else "mo"
    names = WEEKDAYS if by == "weekday" else MONTHS
    x = d.select("date", key, "oc", "cc").drop_nulls()
    vals = x[col].to_numpy()
    hit = (vals * sign > 0) if sign else None
    groups = []
    for gk in sorted(set(x[key].to_list())):
        if by == "weekday" and gk > 4:
            continue
        sub = x.filter(pl.col(key) == gk)
        v = sub[col].to_numpy()
        rest = x.filter(pl.col(key) != gk)[col].to_numpy()
        se = v.std(ddof=1) / math.sqrt(len(v)) if len(v) > 1 else float("nan")
        oc, cc = sub["oc"].to_numpy(), sub["cc"].to_numpy()
        g = {"group": names[gk if by == "weekday" else gk - 1], "sessions": int(len(v)), "mean_pct": float(v.mean()), "median_pct": float(np.median(v)), "ci95": [float(v.mean() - 1.96 * se), float(v.mean() + 1.96 * se)],
             "positive_share": float((v > 0).mean() * 100), "others_mean_pct": float(rest.mean()) if len(rest) else None,
             "oc_mean_pct": float(oc.mean()), "cc_mean_pct": float(cc.mean()), "oc_up_share": float((oc > 0).mean() * 100), "oc_down_share": float((oc < 0).mean() * 100),
             "cc_up_share": float((cc > 0).mean() * 100), "cc_down_share": float((cc < 0).mean() * 100),
             "dates": [z.isoformat() for z in sub["date"].to_list()]}
        if sign:
            k_ = int((v * sign > 0).sum())
            g.update(share=float(k_ / len(v) * 100) if len(v) else None, hits=k_, share_ci95=_wilson(k_, len(v)), others_share=float((rest * sign > 0).mean() * 100) if len(rest) else None)
        groups.append(g)
    # do the groups differ by more than chance? A permutation test on the spread of the group figures (no normality assumed)
    rng = np.random.default_rng(7)
    labs = x[key].to_numpy()
    uniq = np.unique(labs)
    stat = hit.astype(float) if sign else vals

    def spread(lb):
        return float(np.var([stat[lb == u].mean() for u in uniq]))
    obs = spread(labs)
    perm = [spread(rng.permutation(labs)) for _ in range(400)]
    p = (1 + sum(1 for s in perm if s >= obs)) / (1 + len(perm))
    rank = (lambda g: g["share"]) if sign else (lambda g: g["mean_pct"])
    best = max(groups, key=rank)
    worst = min(groups, key=rank)
    return {"kind": "breakdown", "symbol": symbol, "by": by, "measure": measure, "groups": groups, "sessions": int(len(vals)), "overall_mean_pct": float(vals.mean()) if len(vals) else None,
            "overall_positive_share": float((vals > 0).mean() * 100) if len(vals) else None, "p_value_groups_differ": p, "best": best["group"], "worst": worst["group"],
            "share_measure": bool(sign), "overall_share": float(hit.mean() * 100) if sign and len(vals) else None,
            "first": x["date"].min().isoformat() if x.height else None, "last": x["date"].max().isoformat() if x.height else None, "conditions_not_evaluated": cannot,
            "measure_label": share[2] if share else {"oc": "the move from the open to the close", "cc": "the close-to-close move"}[col],
            "notes": ["Differences between groups are tested by shuffling the group labels 400 times: if the real spread of the group " + ("shares" if sign else "averages") + " is ordinary among the shuffled ones, the groups do not differ by more than chance."]
            + ([f"Not applied (cannot be evaluated here): {', '.join(cannot)}."] if cannot else [])}


def event_frequency(store: MarketStore, symbol: str, event: dict, period=None, conditions: list[dict] | None = None) -> dict:
    """How often an event known from daily bars happens at all: "how often does IWM gap up more than 1%"."""
    d = _period(_daily(store, symbol), period).drop_nulls(["prev_close"])
    d, cannot = _filter_days(store, d, conditions or [])
    k_, op, v = event.get("key"), event.get("op"), event.get("value")
    col = {"gap": "gap", "day_return": "cc", "prev_return": "cc"}.get(k_)
    if col is None:
        raise ValueError(f"how often {k_} happens is not available")
    cond = _cmp(pl.col(col), op, v)
    hit = d.filter(cond)
    what = {"gap": f"opened {abs(v):g}% or more {'above' if v > 0 else 'below'} the previous close", "cc": f"closed {abs(v):g}% or more {'above' if v > 0 else 'below'} the previous close"}[col]
    if not v:
        what = {"gap": f"opened {'above' if op in ('>', '>=') else 'below'} the previous close", "cc": f"closed {'up' if op in ('>', '>=') else 'down'} on the day"}[col]
    years = []
    for y in sorted(set(d["date"].dt.year().to_list())):
        dy = d.filter(pl.col("date").dt.year() == y)
        ky = dy.filter(cond).height
        years.append({"year": str(y), "n": dy.height, "target": ky, "probability": ky / dy.height if dy.height else None})
    return {"kind": "event", "symbol": symbol, "what": what, "k": hit.height, "n": d.height, "pct": hit.height / d.height * 100 if d.height else None,
            "first": d["date"].min().isoformat() if d.height else None, "last": d["date"].max().isoformat() if d.height else None,
            "dates": [x.isoformat() for x in hit["date"].to_list()], "by_year": years, "conditions_not_evaluated": cannot,
            "notes": ["Counted from daily bars: the open against the previous session's close."] + ([f"Not applied (cannot be evaluated here): {', '.join(cannot)}."] if cannot else [])}


# ------------------------------------------------------------------------------------------- relations between levels
# V10. "How often does SPY take out yesterday's high?", "does it close back under it?", "it opens below the previous close
# but is above it by 10:00: how often does it finish above it?" are all one kind of statement: one price of the session
# against another level. A price is the session's open, high, low or close, the previous session's high, low or close, or,
# from one-minute bars, the price at a time of day and the high or low up to or from that time.
DAILY_FEATURES = ("open", "high", "low", "close", "prev_close", "prev_high", "prev_low")


def _hhmm_min(t: str) -> int:
    return int(t[:2]) * 60 + int(t[3:5])


def _with_features(store: MarketStore, sym: str, d: pl.DataFrame, feats: set[str]) -> tuple[pl.DataFrame, bool]:
    """`d` with a column for every feature named ("at:10:00", "high_by:10:30", "low_from:14:00", ...). Returns the table and
    whether one-minute bars were needed (the sessions are then those with whole sessions of minute bars)."""
    timed = sorted(f for f in feats if ":" in f)
    if not timed:
        return d, False
    m = _minutes(store, sym)
    if m.is_empty():
        raise LookupError(f"No one-minute history is stored for {sym}, so a price at a time of day cannot be measured.")
    whole = _whole_sessions(m)
    m = m.filter(pl.col("d").is_in(whole.implode())).sort(["d", "mod"])
    cols = None
    for f in timed:
        kind, t = f.split(":", 1)
        mm = _hhmm_min(t)
        if kind == "at":
            # the price at a time is the close of the last minute bar that ended by then (the 09:59 bar for 10:00); at 09:30 it is the open
            x = (m.filter(pl.col("mod") < mm).group_by("d", maintain_order=True).agg(pl.col("close").last().alias(f)) if mm > 570 else m.group_by("d", maintain_order=True).agg(pl.col("open").first().alias(f)))
        elif kind == "high_by":
            x = m.filter(pl.col("mod") < mm).group_by("d", maintain_order=True).agg(pl.col("high").max().alias(f))
        elif kind == "low_by":
            x = m.filter(pl.col("mod") < mm).group_by("d", maintain_order=True).agg(pl.col("low").min().alias(f))
        elif kind == "high_from":
            x = m.filter(pl.col("mod") >= mm).group_by("d", maintain_order=True).agg(pl.col("high").max().alias(f))
        elif kind == "low_from":
            x = m.filter(pl.col("mod") >= mm).group_by("d", maintain_order=True).agg(pl.col("low").min().alias(f))
        else:
            raise ValueError(f"unknown price {f!r}")
        cols = x if cols is None else cols.join(x, on="d", how="inner")
    return d.join(cols.rename({"d": "date"}), on="date", how="inner"), True


def _rel_expr(rel: dict) -> pl.Expr:
    a, b = pl.col(rel["a"]), pl.col(rel["b"])
    if rel.get("pct"):
        b = b * (1 + float(rel["pct"]) / 100)
    if rel.get("op") not in (">", "<", ">=", "<="):  # until V11 any other operator was read as "<=" ("close = open": 4,052 of 8,515)
        raise ValueError(f"unknown comparison {rel.get('op')!r} between {rel['a']} and {rel['b']} (known: >, <, >=, <=)")
    return (a > b) if rel["op"] == ">" else (a < b) if rel["op"] == "<" else (a >= b) if rel["op"] == ">=" else (a <= b)


def relation_frequency(store: MarketStore, symbol: str, outcome: dict, period=None, conditions: list[dict] | None = None, then: dict | None = None) -> dict:
    """How often one price of the session stood above or below another level, on the sessions that meet the conditions.

    `outcome` and `then` are relations {a, op, b, pct?}; a condition is a relation ({"key": "rel", "rel": {...}}) or one of
    the conditions known by the open (_filter_days). `then` is counted on the sessions where `outcome` held ("... and when
    it does, how often does it close back under it?")."""
    conditions = list(conditions or [])
    rels = [c["rel"] for c in conditions if c.get("key") == "rel"] + [outcome] + ([then] if then else [])
    feats = {r[x] for r in rels for x in ("a", "b")}
    d = _period(_daily(store, symbol), period).drop_nulls(["prev_close", "prev_high", "prev_low"])
    unknown = sorted(str(f) for f in feats if ":" not in str(f) and f not in d.columns)
    if unknown:  # a clear refusal, not a polars ColumnNotFoundError the agent does not catch
        raise ValueError(f"unknown price {', '.join(unknown)} (known: {', '.join(DAILY_FEATURES)}, at:/high_by:/low_by:/high_from:/low_from: HH:MM)")
    d, minute = _with_features(store, symbol, d, feats)
    d, cannot = _filter_days(store, d, [c for c in conditions if c.get("key") != "rel"])
    for c in conditions:
        if c.get("key") == "rel":
            d = d.filter(_rel_expr(c["rel"]))
    d = d.drop_nulls([f for f in feats])
    cond = _rel_expr(outcome)
    hit = d.filter(cond)
    years = []
    for y in sorted(set(d["date"].dt.year().to_list())):
        dy = d.filter(pl.col("date").dt.year() == y)
        ky = dy.filter(cond).height
        years.append({"year": str(y), "n": dy.height, "target": ky, "probability": ky / dy.height if dy.height else None})
    out = {"kind": "relation", "symbol": symbol, "k": hit.height, "n": d.height, "pct": hit.height / d.height * 100 if d.height else None,
           "first": d["date"].min().isoformat() if d.height else None, "last": d["date"].max().isoformat() if d.height else None,
           "dates": [x.isoformat() for x in hit["date"].to_list()], "miss_dates": [x.isoformat() for x in d.filter(~cond)["date"].to_list()], "by_year": years, "conditions_not_evaluated": cannot,
           "bars": "one-minute bars (whole sessions only)" if minute else "daily bars",
           "notes": [("Measured on one-minute bars, on sessions whose minute bars cover the whole session; a price at a time of day is the close of the last minute that ended by then." if minute
                      else "Measured session by session: each session's open, high, low and close against the previous session's; a high and a low are the one-minute bars' with the official close where they cover the session, else the daily record's.")]
           + ([f"Not applied (cannot be evaluated here): {', '.join(cannot)}."] if cannot else [])}
    if then:
        h2 = hit.filter(_rel_expr(then))
        out["then"] = {"k": h2.height, "n": hit.height, "pct": h2.height / hit.height * 100 if hit.height else None, "dates": [x.isoformat() for x in h2["date"].to_list()]}
    return out
