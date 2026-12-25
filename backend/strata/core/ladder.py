"""Is the nearest STORED strike the nearest LISTED one? The one place that answers it, from the stored strikes and how they came into the store.

The engine chooses a contract with it and the independent check judges the choice with it. Everything else of the two calculations is written
twice; this rule was too, until the two copies disagreed over one ladder (QQQ 2024-01-26: 424, 424.78, 425 with the share at 424.63) and a whole
answer was withheld, while both refused strikes that were the nearest listed ones (V15, engine 7.4.0: 570 of 573 refusals at the money). What a
store can show of its own strikes is a fact about the data, like the calendar, so both read it here. Each still brings its own knowledge of the
exchange (`step`), its own price and its own list of strikes.

What shows that no strike is missing between two neighbouring stored strikes, in this order:

  1. One request to the provider's list of contracts named both of them. Such a request returns every strike listed between its two ends, so
     nothing is listed between them, however far apart they are and whatever other strikes the expiration has (`complete`, `evidence`).
  2. Near the money of SPY, QQQ and IWM, in the expirations of the coming week (`step`): every whole dollar is listed, so a missing one is a
     hole. Where the expiration has other strikes than whole dollars, a half dollar may be listed too, unless the stored strikes themselves
     show that it is not (`_unlisted`).
  3. Anywhere else: the ladder's usual spacing, the median distance between neighbours.

A strike the store knows of (stored for the other right, or defined and asked for on this session or an earlier one) and does not hold here is
missing whatever these say."""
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
    `request`, `other_request`  for each of them which request to the provider's list named it (see `evidence`; 0: not known)
    `made_up`  for each strike whether the application put its contract's name together itself, dollar by dollar: such strikes show nothing
    `known`    every strike of the expiration that the store knows to have been listed by this session"""

    def __init__(self, lk, spot: float = 0.0, step: float | None = None, other=None, request=None, other_request=None, made_up=None, known=None,
                 usual: float | None = None):
        self.lk, self.other = np.asarray(lk, float), NONE if other is None else np.asarray(other, float)
        self.usual, self.spot, self.step = usual or spacing(self.lk), spot, step
        self.request, self.other_request, self.made_up, self.known = request, other_request, made_up, NONE if known is None else known
        both = np.concatenate([self.lk, self.other]) if self.other.size else self.lk
        self.both = both
        self.halves = step is not None and bool((np.abs(both / step - np.round(both / step)) > 1e-9).any())

    @classmethod
    def of(cls, x) -> "Ladder | None":
        return x if isinstance(x, cls) else None if x is None or x.size == 0 else cls(x)

    # ---- what is known of the exchange
    def near(self, *prices: float) -> bool:
        return self.step is not None and any(abs(p - self.spot) <= self.spot * NEAR_PCT / 100 for p in prices)

    def knows(self, k: float) -> bool:
        """Whether the store knows a strike to be listed: it is stored for the other right, or was asked for on this session or an earlier one."""
        return any(ks.size and np.min(np.abs(ks - k)) <= EPS for ks in (self.other, self.known))

    def _between(self, ks: np.ndarray, low: float, high: float) -> list[float]:
        return ks[(ks > low + EPS) & (ks < high - EPS)].tolist() if ks.size else []

    def _seen(self, low: float, high: float) -> list[float]:
        """The strikes strictly between two neighbours that the store knows to be listed and does not hold here."""
        return sorted(set(self._between(self.other, low, high)) | set(self._between(self.known, low, high)))

    @staticmethod
    def _named_together(ks: np.ndarray, request, a: float, b: float) -> int:
        """The request that named both strikes, 0 when none is known to have."""
        if request is None or not ks.size:
            return 0
        i, j = int(np.searchsorted(ks, a - EPS)), int(np.searchsorted(ks, b - EPS))
        if j >= ks.size or abs(ks[i] - a) > EPS or abs(ks[j] - b) > EPS or request[i] != request[j]:
            return 0
        return int(request[i])

    def complete(self, a: float, b: float) -> bool:
        """Whether the store shows that nothing is listed between the neighbours a and b: one request to the provider's list named both, for the
        calls or for the puts. A question keeps only some of the strikes it was told of, a run around each leg, and two runs of one download can
        have a hole between them. So a gap wider than one step is shown only by what was asked for by the session's open, for calls and puts."""
        if self._seen(a, b):
            return False
        mine, others = self._named_together(self.lk, self.request, a, b), self._named_together(self.other, self.other_request, a, b)
        if not mine and not others:
            return False
        if b - a <= (self.step if self.near(a, b) else self.usual) + EPS:
            return True
        on_other = all(self.other.size and np.min(np.abs(self.other - k)) <= EPS for k in (a, b))
        return on_other and max(mine, others) > 0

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
            guess = [a + n * self.usual for n in range(1, math.ceil((b - a) / self.usual - EPS))]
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
        if self.near(want):
            found = self.unstored(a, b, True) if inside else self._may_be(want - far, want + far)
        elif not inside:
            found = [] if far <= self.usual / 2 + EPS else [a + math.copysign(self.usual, want - a)]
            return found[0] if found else None
        elif far <= self.usual / 2 + EPS:
            found = self._seen(a, b)
        else:  # further than half the usual spacing from both: whatever is missing there may be nearer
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
        if not self.near(want):
            return self.usual
        i = int(np.searchsorted(self.lk, want))
        return self.step if 0 < i < self.lk.size else self.past(want)

    def past(self, k: float) -> float:
        """The spacing that holds beyond the end `k` of the ladder: nothing is stored there that could show a whole step to be complete."""
        return self.usual if not self.near(k) else self.step / 2 if self.halves else self.step


# ----------------------------------------------------------------------------- what the store holds of how its strikes came into it
def evidence(index, definitions):
    """The option-bar index with two more columns, one value for each (session, contract):

      request  a number that two contracts of one session share only when one request to the provider's list named both; negative when the
               request belonged to a question asked at a moment of that session, 0 when it is not known. It is read from `fetched_at` (contracts
               named by different requests never share it: OptionBarSource.acquire), the moment asked for, and the definition's `source`.
      made_up  the application put the contract's name together itself, because the provider no longer listed it."""
    import polars as pl
    n = index.height
    if "fetched_at" not in index.columns or definitions is None or definitions.is_empty() or "occ" not in index.columns or not n:
        return index.with_columns(pl.lit(0, dtype=pl.Int64).alias("request"), pl.lit(False).alias("made_up"))
    src = definitions.select("occ", pl.col("source").fill_null("").alias("_source")).unique(subset=["occ"], keep="last")
    asked = pl.col("asked_ts").fill_null(0) if "asked_ts" in index.columns else pl.lit(0, dtype=pl.Int64)
    x = index.join(src, on="occ", how="left", maintain_order="left").with_columns(asked.alias("_asked"), pl.col("_source").fill_null(""))
    named = pl.col("_source").str.contains("constructed")
    number = pl.struct("fetched_at", "_asked").rank("dense").cast(pl.Int64)
    shown = (pl.col("_source") != "") & ~named & pl.col("fetched_at").is_not_null()
    return x.with_columns(pl.when(~shown).then(0).when(pl.col("_asked") > 0).then(-number).otherwise(number).alias("request"), named.alias("made_up")).drop("_source", "_asked")


def known_strikes(index, definitions) -> dict[date, list[tuple[float, date]]]:
    """{expiration: [(strike, the first session it was asked for on)]} of every contract the store knows, whatever its right. A strike first asked
    for on a later session may have been listed later, and is not held against an earlier one; one that is defined and was never asked for has
    the earliest date there is."""
    import polars as pl
    if definitions is None or definitions.is_empty():
        return {}
    first = index.group_by("expiration", "strike").agg(pl.col("date").min().alias("first"))
    x = definitions.filter(~pl.col("source").fill_null("").str.contains("constructed")).select("expiration", "strike").unique().join(first, on=["expiration", "strike"], how="left")
    out: dict[date, list[tuple[float, date]]] = {}
    for e, k, d in x.sort("expiration", "strike").iter_rows():
        out.setdefault(e, []).append((float(k), d or date.min))
    return out


def known_by(known: dict, expiration: date, session: date) -> np.ndarray:
    return np.array([k for k, first in known.get(expiration, ()) if first <= session], float)
