"""Is the nearest STORED strike the nearest LISTED one? The one place that answers it, from the stored strikes and how they came into the store.

The engine chooses a contract with it and the independent check judges the choice with it. Everything else of the two calculations is written
twice; this rule was too, until the two copies disagreed over one ladder (QQQ 2024-01-26: 424, 424.78, 425 with the share at 424.63) and a whole
answer was withheld, while both refused strikes that were the nearest listed ones (V15, engine 7.4.0: 570 of 573 refusals at the money). What a
store can show of its own strikes is a fact about the data, like the calendar, so both read it here. Each still brings its own knowledge of the
exchange (`step`), its own price and its own list of strikes.

What shows that no strike is missing between two neighbouring stored strikes, in this order:

  1. The provider's own list of contracts had the one next above the other. A download keeps the neighbours on the list of each contract it stores,
     so this holds however far apart the two are and whatever other strikes the expiration has; and a neighbour on the list that is not stored
     is missing, for any symbol, unless it may have been listed since (`list_says`). What was stored before V15 has no such record. There only the
     download of a whole band shows it, which kept every strike it was told of (`complete`, `evidence`), and never what a question kept: a run of
     strikes around each leg, and two runs of one download can have a hole between them.
  2. Near the money of SPY, QQQ and IWM, in the expirations of the coming week (`step`): every whole dollar is listed, so a missing one is a
     hole. Where the expiration has other strikes than whole dollars, a half dollar may be listed too, unless the stored strikes themselves
     show that it is not (`_unlisted`).
  3. Anywhere else: the ladder's usual spacing, the median distance between neighbours; beside two equal finer steps, that finer one ($1 strikes
     inside $5 wings: with 549 missing between 548 and 550 the median, 5, saw nothing wrong with trading 548 for a price of 548.71). The two
     half steps around 517.50 among whole dollars are not such steps (`_alone`).

A strike the store knows of (stored for the other right, on the provider's list beside a stored one, or defined and asked for by this moment) and does
not hold here is missing whatever these say."""
from __future__ import annotations

import math
from datetime import date

import numpy as np

EPS = 1e-6
NEAR_PCT, SHORT_DAYS = 3.0, 7  # how near the price, and how many days out, the exchange's own step is known
NONE = np.zeros(0)


def spacing(lk: np.ndarray) -> float:
    """The usual spacing of a ladder: the median distance between neighbouring strikes (1.0 for a single strike)."""
    return float(np.median(np.diff(lk))) if lk.size > 1 else 1.0


def _multiples(low: float, high: float, step: float, first: float = 0.0) -> list[float]:
    """first + n x step, strictly between two prices."""
    n, out = math.floor((low - first) / step - 1), []
    while first + n * step < high - EPS:
        if first + n * step > low + EPS:
            out.append(round(first + n * step, 6))
        n += 1
    return out


class Ladder:
    """The strikes stored for one session, expiration and right as they were known at the moment of a decision (`lk`, sorted).

    `step`     how far apart the exchange is known to list them near `spot`, else None
    `other`    the strikes stored for the other right: a strike is listed for calls and puts alike
    `above`, `other_above`  for each of them the strike that the provider's list had next above it (see `evidence`): 0 where that is not known,
               and negative where the list was not kept and only the extent of the download shows it
    `made_up`  for each strike whether the application put its contract's name together itself, dollar by dollar: such strikes show nothing
    `known`    every strike of the expiration that the store knows to have been listed by this moment"""

    def __init__(self, lk, spot: float = 0.0, step: float | None = None, other=None, above=None, other_above=None, made_up=None, known=None,
                 usual: float | None = None):
        self.lk, self.other = np.asarray(lk, float), NONE if other is None else np.asarray(other, float)
        self.usual, self.spot, self.step = usual or spacing(self.lk), spot, step
        self.above, self.other_above, self.made_up = above, other_above, made_up
        told = [x[x > 0] for x in (np.asarray(x, float) for x in (above, other_above) if x is not None) if x.size]
        self.known = np.concatenate([NONE if known is None else np.asarray(known, float), *told])  # the provider's list had these as well
        both = np.concatenate([self.lk, self.other]) if self.other.size else self.lk
        self.both = both
        self.halves = step is not None and bool((np.abs(both / step - np.round(both / step)) > 1e-9).any())

    @classmethod
    def of(cls, x) -> "Ladder | None":
        return x if isinstance(x, cls) else None if x is None or x.size == 0 else cls(x)

    def _step_at(self, i: int) -> float:
        """The spacing that holds between the stored strikes i - 1 and i, or beyond an end (0, or their number)."""
        g = np.diff(self.lk)
        beside = [(g[n], g[m], self.lk[max(n, m)]) for n, m in ((i - 2, i - 3), (i, i + 1)) if min(n, m) >= 0 and max(n, m) < g.size]
        wide = 0 < i <= g.size and g[i - 1] > self.usual + EPS  # a hole, in which the next multiple of 2.50 may be missing too
        return min([self.usual, *(float(x) for x, y, k in beside if abs(x - y) <= EPS and (wide or not self._alone(float(k), x)))])

    def _alone(self, k: float, step: float) -> bool:
        """A multiple of 2.50 that is listed on its own among whole dollars: 516, 517, 517.50, 518 do not say that 516.50 may be missing."""
        near = self.both[(np.abs(self.both - k) < 2.5 - EPS) & (np.abs(self.both - k) > EPS)]
        return abs(step - 0.5) <= EPS and abs(k / 2.5 - round(k / 2.5)) <= 1e-9 and bool((np.abs(near - np.round(near)) <= 1e-9).all())

    def _place(self, price: float) -> int:
        return int(np.searchsorted(self.lk, price - EPS))

    # ---- what is known of the exchange
    def near(self, *prices: float) -> bool:
        return self.step is not None and any(abs(p - self.spot) <= self.spot * NEAR_PCT / 100 for p in prices)

    def knows(self, k: float) -> bool:
        """Whether the store knows a strike to be listed: it is stored for the other right, was on the provider's list, or was asked for by this moment."""
        return any(ks.size and np.min(np.abs(ks - k)) <= EPS for ks in (self.other, self.known))

    def _between(self, ks: np.ndarray, low: float, high: float) -> list[float]:
        return ks[(ks > low + EPS) & (ks < high - EPS)].tolist() if ks.size else []

    def _seen(self, low: float, high: float) -> list[float]:
        """The strikes strictly between two neighbours that the store knows to be listed and does not hold here."""
        return sorted(set(self._between(self.other, low, high)) | set(self._between(self.known, low, high)))

    @staticmethod
    def _next(ks: np.ndarray, above, a: float) -> float:
        """What is known of the strike listed next above the stored strike a: `above`, 0 when nothing is."""
        i = int(np.searchsorted(ks, a - EPS)) if above is not None else ks.size
        return float(above[i]) if i < ks.size and abs(ks[i] - a) <= EPS else 0.0

    def complete(self, a: float, b: float) -> bool:
        """Whether the store shows that nothing is listed between the neighbours a and b, for the calls or for the puts: the provider's list had b
        next above a. Where only the extent of a download says so (a negative `above`), no more is believed than that a half dollar is not
        listed, or that neighbours at the usual distance are neighbours: never that a whole step near the money is missing from the list."""
        if self._seen(a, b):
            return False
        nexts = self._next(self.lk, self.above, a), self._next(self.other, self.other_above, a)
        if any(abs(n - b) <= EPS for n in nexts):
            return True
        return any(abs(n + b) <= EPS for n in nexts) and not (_multiples(a, b, self.step) if self.near(a, b) else b - a > self._step_at(self._place(b)) + EPS)

    def _unlisted(self, half: float) -> bool:
        """Do the stored strikes show that this half step is not listed: the two whole steps on each side are stored, from a provider's list, and
        nothing else is there for calls or for puts. Never of a multiple of 2.50, which is listed on its own."""
        w = self.step
        around = [half - 1.5 * w, half - 0.5 * w, half + 0.5 * w, half + 1.5 * w]
        if abs(half / 2.5 - round(half / 2.5)) <= 1e-9:
            return False
        at = [int(np.searchsorted(self.lk, k - EPS)) for k in around]
        if any(i >= self.lk.size or abs(self.lk[i] - k) > EPS or (self.made_up is not None and self.made_up[i]) for i, k in zip(at, around)):
            return False
        return len({round(k, 6) for k in self.both.tolist() if around[0] - EPS <= k <= around[3] + EPS}) == 4

    def _may_be(self, low: float, high: float) -> list[float]:
        """Near the money: the strikes strictly between two prices that are listed, or may be, and are not stored."""
        out = _multiples(low, high, self.step) + ([h for h in _multiples(low, high, self.step, self.step / 2) if not self._unlisted(h)] if self.halves else [])
        return [k for k in out if not (self.lk.size and np.min(np.abs(self.lk - k)) <= EPS)]

    # ---- what the two calculations ask
    def unstored(self, a: float, b: float, near: bool | None = None) -> list[float]:
        """The strikes strictly between two neighbouring stored strikes that are listed, or may be, and are not stored."""
        if self.complete(a, b):
            return []
        if self.near(a, b) if near is None else near:
            guess = self._may_be(a, b)
        else:
            step = self._step_at(self._place(b))
            guess = [a + n * step for n in range(1, math.ceil((b - a) / step - EPS))]
        return sorted(set(guess) | set(self._seen(a, b)))

    def nearer(self, want: float) -> float | None:
        """A strike that is listed, or may be, nearer to a price than every stored one, and is not stored: of several the nearest. None when the
        nearest stored strike is shown to be the nearest listed one. (Also for a price beyond the ends of the ladder.)"""
        if not self.lk.size:
            return None
        i = int(np.searchsorted(self.lk, want))
        a, b = float(self.lk[max(i - 1, 0)]), float(self.lk[min(i, self.lk.size - 1)])
        far, inside = min(abs(want - a), abs(b - want)), 0 < i < self.lk.size
        if far <= EPS:
            return None
        step = self._step_at(i)
        if self.near(want):
            found = self.unstored(a, b, True) if inside else self._may_be(want - far, want + far) + self._seen(want - far, want + far)
        elif not inside:
            found = self._seen(want - far, want + far) or ([] if far <= step / 2 + EPS else [a + math.copysign(step, want - a)])
            return min(found, key=lambda k: abs(k - want)) if found else None
        elif far <= step / 2 + EPS:
            found = self._seen(a, b)
        else:  # further than half the spacing from both: whatever is missing there may be nearer
            found = self.unstored(a, b, False)
            return min(found, key=lambda k: abs(k - want)) if found else None
        found = [k for k in found if abs(k - want) < far - EPS]
        return min(found, key=lambda k: abs(k - want)) if found else None

    def hole(self, want: float) -> tuple[float, float] | None:
        """(stored strike below, stored strike above) when a price inside the ladder has a strike `nearer` than both that may be missing."""
        if not self.lk.size or not float(self.lk[0]) <= want <= float(self.lk[-1]) or self.nearer(want) is None:
            return None
        i = int(np.searchsorted(self.lk, want))
        return float(self.lk[max(i - 1, 0)]), float(self.lk[min(i, self.lk.size - 1)])

    def crossing(self, a: float, b: float) -> tuple[float, float] | None:
        """The first two neighbours between the stored strikes a and b with a strike that may be missing between them: counting "N strikes" across
        it would count only the strikes that happen to be stored. None when there is none."""
        run = self.lk[(self.lk >= min(a, b) - EPS) & (self.lk <= max(a, b) + EPS)].tolist()
        for x, y in zip(run, run[1:]):
            if self.unstored(x, y):
                return x, y
        return None

    def around(self, want: float) -> float:
        """The spacing asked for around a price: how far a stored strike may be is half of it. Used at the ends of the ladder and in words."""
        i = int(np.searchsorted(self.lk, want))
        if not self.near(want):
            return self._step_at(i)
        return self.step if 0 < i < self.lk.size else self.past(want)

    def past(self, k: float) -> float:
        """The spacing that holds beyond the end `k` of the ladder: nothing is stored there that could show a whole step to be complete."""
        return self._step_at(0 if k <= self.lk[0] + EPS else self.lk.size) if not self.near(k) else self.step / 2 if self.halves else self.step


# ----------------------------------------------------------------------------- what the store holds of how its strikes came into it
BATCH = 100  # contracts in one price request of a download (OptionBarSource.batch_size): a longer one is cut into full batches and a rest
WHOLE_BAND = 80  # contracts of one session that a download must have stored at once before it is looked at as a whole band
BAND_EXPIRATIONS = 3  # expirations of it that must end at the same two strikes, for calls and puts
BAND_WIDTH = 0.035  # and how far apart those are, as a share of the price: the band is 2% either side of the previous close


def _bands(x):
    """For what was stored before V15, which has no record of the provider's list: the next strike above each contract in the download of a whole
    band (the Data page: every contract of a week's expirations between two strikes), with the sign `Ladder.complete` reads. {row `_i`: `_band`}.

    The time of a batch (`fetched_at`) names no request to the list: the contracts of every leg and every entry of a question are fetched
    together. A band is told from a question by its shape. It comes as full batches and a rest, in the order of the contracts' names, within
    minutes; three expirations or more, for calls and puts alike, end at the same two strikes, as far apart as the band is wide; and nothing of
    it was asked for at a moment of the session. That is no proof as the list itself is: one question of six legs in three expirations, entered
    at several prices, could look like it. So of such a band the sign is positive only where another expiration of it has a strike between the
    two (the request covered that place, and this expiration has none there), and negative where nothing else of it says so."""
    import polars as pl
    batch = x.group_by("date", "fetched_at").agg(pl.len().alias("n"), pl.col("occ").min().alias("first"), pl.col("occ").max().alias("last")).sort("date", "fetched_at")
    goes_on = ((pl.col("n").shift(1).over("date") == BATCH) & (pl.col("first") > pl.col("last").shift(1).over("date"))
               & (pl.col("fetched_at") - pl.col("fetched_at").shift(1).over("date") <= pl.duration(minutes=5)))
    batch = batch.with_columns((~goes_on.fill_null(False)).cum_sum().alias("load")).select("date", "fetched_at", "load")
    y = x.filter(~pl.col("made_up") & (pl.col("_source") != "") & (pl.col("_asked") == 0)).join(batch, on=["date", "fetched_at"])
    call, k = pl.col("right") == "C", pl.col("strike")
    ends = (y.group_by("load", "expiration").agg(k.filter(call).min().alias("low"), k.filter(call).max().alias("high"), k.filter(~call).min().alias("low_p"),
                                                 k.filter(~call).max().alias("high_p"), pl.len().alias("n"))
            .with_columns(pl.col("n").sum().over("load")).filter((pl.col("low") == pl.col("low_p")) & (pl.col("high") == pl.col("high_p"))))
    whole = (ends.group_by("load", "low", "high").agg(pl.len().alias("alike"), pl.col("n").first())
             .filter((pl.col("alike") >= BAND_EXPIRATIONS) & (pl.col("n") >= WHOLE_BAND)
                     & (pl.col("high") - pl.col("low") >= BAND_WIDTH * (pl.col("high") + pl.col("low")) / 2)).select("load").unique())
    y = y.join(whole, on="load", how="semi").sort("load", "expiration", "right", "strike")
    every = y.select("load", "strike").unique().sort("load", "strike").with_columns(k.shift(-1).over("load").alias("any"))
    after = k.shift(-1).over("load", "expiration", "right")
    y = y.with_columns(after.alias("after")).join(every, on=["load", "strike"], how="left")
    return y.select("_i", pl.when(pl.col("any") < pl.col("after") - EPS).then("after").otherwise(-pl.col("after")).fill_null(0.0).alias("_band"))


def list_says(index, listed):
    """What the provider's list says of each row of the index (`_i`): the strikes it had next above and next below the contract (`_above`, `_below`),
    null where no list speaks for that session.

    The first list made after a session had closed names every strike that was listed on it, and what was listed since. So it always shows that
    nothing lies between two strikes; a strike it names and the session does not hold is missing only when nothing can have been listed in
    between: the list is no later than the download of the contract, or the contract had expired by then, or expired on the session."""
    import polars as pl

    from strata.core import calendar as cal
    rows = index.select("_i", "date", "occ", "expiration", "strike", "fetched_at")
    if listed is None or listed.is_empty():
        return rows.select("_i", pl.lit(None, dtype=pl.Float64).alias("_above"), pl.lit(None, dtype=pl.Float64).alias("_below"))
    days = rows["date"].unique().to_list()
    ends = pl.DataFrame({"date": days, "_end": [cal.session_bounds(d)[1] if cal.is_trading_day(d) else None for d in days]},
                        schema={"date": pl.Date, "_end": pl.Datetime("us", "UTC")})
    closed = rows.join(ends, on="date", how="left").drop_nulls("_end").sort("_end")
    held = rows.select("date", "expiration", "strike", pl.lit(True).alias("_held")).unique()
    out = rows.select("_i")
    for side in ("above", "below"):  # a list that ended at this strike says nothing of that side; the next one may
        told = listed.filter(pl.col(side).is_not_null()).select("occ", pl.col(side).alias(f"_{side}"), "listed_at", pl.col("listed_at").alias("_at")).sort("listed_at")
        x = (closed.join_asof(told, left_on="_end", right_on="listed_at", by="occ", strategy="forward", check_sortedness=False)
             .join(held, left_on=["date", "expiration", f"_{side}"], right_on=["date", "expiration", "strike"], how="left"))
        whole = (pl.col("_at") <= pl.col("fetched_at")) | (pl.col("fetched_at").dt.date() > pl.col("expiration")) | (pl.col("date") == pl.col("expiration"))
        out = out.join(x.filter(whole.fill_null(False) | pl.col("_held").fill_null(False)).select("_i", f"_{side}"), on="_i", how="left", maintain_order="left")
    return out


def evidence(index, definitions, listed=None):
    """The option-bar index with three more columns, one value for each (session, contract):

      above    what is known of the strike that the provider's list of contracts had next above this one, for the same expiration and right (see
               `Ladder`): from the list itself, kept at the download (`listed`: store.LISTED_SCHEMA; `list_says`). Else from the download of a whole
               band (`_bands`). Else 0.
      below    the strike the list had next below this one, 0 where no list was kept: a strike that is listed (`Ladder`: `known`)
      made_up  the application put the contract's name together itself, because the provider no longer listed it."""
    import polars as pl
    if "fetched_at" not in index.columns or definitions is None or definitions.is_empty() or "occ" not in index.columns or index.is_empty():
        return index.with_columns(pl.lit(0.0).alias("above"), pl.lit(0.0).alias("below"), pl.lit(False).alias("made_up"))
    source = pl.col("source") if "source" in definitions.columns else pl.lit("")
    src = definitions.select("occ", source.fill_null("").alias("_source")).unique(subset=["occ"], keep="last")
    asked = pl.col("asked_ts").fill_null(0) if "asked_ts" in index.columns else pl.lit(0, dtype=pl.Int64)
    x = (index.with_row_index("_i").join(src, on="occ", how="left", maintain_order="left").with_columns(asked.alias("_asked"), pl.col("_source").fill_null(""))
         .with_columns(pl.col("_source").str.contains("constructed").alias("made_up")))
    x = x.join(_bands(x.filter(pl.col("fetched_at").is_not_null())), on="_i", how="left", maintain_order="left")
    x = x.join(list_says(x, listed), on="_i", how="left", maintain_order="left")
    of = lambda *known: pl.when(pl.col("made_up")).then(0.0).otherwise(pl.coalesce(*known, pl.lit(0.0)))  # noqa: E731
    return x.with_columns(of("_above", "_band").alias("above"), of("_below").alias("below")).drop("_i", "_source", "_asked", "_band", "_above", "_below")


def known_strikes(index, definitions) -> dict[date, list[tuple[float, date, int]]]:
    """{expiration: [(strike, the first session it was asked for on, the first moment of that session)]} of every contract the store knows,
    whatever its right. A strike first asked for on a later session, or at a later moment of the same one, may have been listed later, and is not
    held against an earlier entry; one that is defined and was never asked for has the earliest date there is."""
    import polars as pl
    if definitions is None or definitions.is_empty():
        return {}
    asked = pl.col("asked_ts").fill_null(0) if "asked_ts" in index.columns else pl.lit(0, dtype=pl.Int64)
    first = index.select("expiration", "strike", "date", asked.alias("at")).group_by("expiration", "strike").agg(
        pl.col("date").min().alias("first"), pl.col("at").filter(pl.col("date") == pl.col("date").min()).min())
    named = definitions.filter(~pl.col("source").fill_null("").str.contains("constructed")) if "source" in definitions.columns else definitions
    x = named.select("expiration", "strike").unique().join(first, on=["expiration", "strike"], how="left")
    out: dict[date, list[tuple[float, date, int]]] = {}
    for e, k, d, t in x.sort("expiration", "strike").iter_rows():
        out.setdefault(e, []).append((float(k), d or date.min, int(t or 0)))
    return out


def known_by(known: dict, expiration: date, session: date, at: int | None = None) -> np.ndarray:
    """The strikes of `known_strikes` that were known by the second `at` of a session (None: by its end)."""
    return np.array([k for k, first, t in known.get(expiration, ()) if first < session or (first == session and (at is None or t <= at))], float)
