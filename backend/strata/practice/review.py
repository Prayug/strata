"""Two of the three answers of a set: did the chosen directions do better than a coin, and did skipping help.

A coin that picks long or short on a date makes (long + short) / 2 on average, exactly, so the coin's average over the traded dates needs no simulation. It is worked
out that way and again by drawing 10,000 sets, and for up to 16 trades every possible set is counted as well; if two of these ever disagree by more than drawing can
explain, the answer is a fault and not a figure. All sums are whole cents, and everything is after costs, with the stop taken when the order inside a bar is unknown:
the days on which it is unknown for either side are counted beside the answer, with what the figures would be at most with the target first.

A skipped day makes $0. What skipping did is told without the directions in it: what a coin would have made on the days left out. A day without a result is in nothing.
"""
from __future__ import annotations

import math

import numpy as np

from strata.practice import sets
from strata.practice.sets import Refusal
from strata.practice.words import FEW, capital, few, many, money

ALL_WAYS, DRAWN, ENOUGH, USUAL = 16, 10_000, 20, 95  # trades up to which every set is counted; sets drawn; trades below which nothing is shown; sets in 100 that make a range


def review(id_: str) -> dict:
    k = sets.get(id_)
    rows = sets.facts(k)
    if not rows:
        raise Refusal(409, "nothing_yet", "There is nothing to review before the first decision.")
    good = [{**r, "l": _cents(r["long"]), "s": _cents(r["short"])} for r in rows if r["status"] != "no_result"]
    for r in good:
        r["most"] = _most(r, k.meta["settings"])
    traded, skipped = [r for r in good if r["choice"] != "skip"], [r for r in good if r["choice"] == "skip"]
    missed = max(skipped, key=lambda r: max(r["l"], r["s"]), default=None)
    apart_by = len({r["net"] for r in traded}) > 1  # five decisions that lost the same: none of them is the best one
    none, repeats = len(rows) - len(good), sum(r["repeat"] for r in rows)
    apart = [f"{capital(few(none))} {'day has' if none == 1 else 'days have'} no result and {'is' if none == 1 else 'are'} left out of every figure here."] if none else []
    again = [f"{capital(few(repeats))} of these days {'was' if repeats == 1 else 'were'} not new to you, so {'it says' if repeats == 1 else 'they say'} less."] if repeats else []
    return {"complete": k.state == "finished", "decided": len(rows), "traded": len(traded), "skipped": len(skipped), "no_result": none, "repeats": repeats,
            "direction": _direction(traded, k.meta["coin_seed"], [*again, *apart]), "skipping": _skipping(good, traded, skipped, apart),
            "best": max(traded, key=lambda r: r["net"])["n"] if apart_by else None, "worst": min(traded, key=lambda r: r["net"])["n"] if apart_by else None,
            "biggest_missed": missed["n"] if missed and max(missed["l"], missed["s"]) > 0 else None}


def _cents(v: float) -> int:
    return round(v * 100)


def _most(r: dict, s: dict) -> int:
    """The most long and short together can have made on this day, where the order inside a bar is unknown. Of a target at least as far away as the stop only one
    side can have reached its own first: on the way there the price passes the other side's stop."""
    long, short = _cents(r["long_other"]), _cents(r["short_other"])
    return long + short if len(r["unknown"]) < 2 or s["target_points"] < s["stop_points"] else max(long + r["s"], r["l"] + short)


def _usd(cents: float) -> float:
    return round(cents / 100, 2) + 0.0


def _net(cents: float) -> str:
    """made $310, lost $42.50, came out even."""
    return f"made {money(cents / 100)}" if cents > 0 else f"lost {money(-cents / 100)}" if cents < 0 else "came out even"


# ----------------------------------------------------------------------------- direction
def _coin(traded: list[dict], seed: int) -> tuple[np.ndarray | None, np.ndarray]:
    """The totals of every possible set of coin flips on these dates (None for more than 16 of them), and of 10,000 drawn ones. Each round has its own stream of
    flips, so a round decided later leaves the flips of the earlier ones as they were."""
    every, drawn = np.zeros(1, np.int64) if len(traded) <= ALL_WAYS else None, np.zeros(DRAWN, np.int64)
    for r in traded:
        if every is not None:
            every = np.concatenate([every + r["l"], every + r["s"]])
        drawn += np.where(np.random.default_rng([seed, r["n"]]).random(DRAWN) < 0.5, r["l"], r["s"])
    twice = sum(r["l"] + r["s"] for r in traded)
    spread = math.sqrt(sum((r["l"] - r["s"]) ** 2 for r in traded)) / 2
    if every is not None and 2 * int(every.sum()) != twice * len(every) or abs(drawn.mean() - twice / 2) > 5 * spread / math.sqrt(DRAWN) + 1e-6:
        raise Refusal(500, "fault", "The coin flip was worked out in more than one way and the results do not agree, so nothing is shown. "
                                    "This is a fault in Strata, not in your decisions.")
    return every, drawn


def _direction(traded: list[dict], seed: int, notes: list[str]) -> dict:
    n = len(traded)
    if not n:
        return {"n": 0, "lead": "You have not traded on any of these days, so there is no direction to judge.", "second": None, "limits": " ".join(notes) or None,
                "totals": None, "per_trade": None, "right": 0, "even": 0, "won": 0, "coin": None, "pairs": [], "difference": None}
    yours = sum(_own(r) for r in traded)
    long, short = sum(r["l"] for r in traded), sum(r["s"] for r in traded)
    coin = (long + short) / 2
    every, drawn = _coin(traded, seed)
    ways = every if every is not None else drawn
    as_good = int((ways >= yours).sum())
    totals = {"yours": yours, "long": long, "short": short, "coin": coin}
    right, even = sum(_own(r) > _other(r) for r in traded), sum(r["l"] == r["s"] for r in traded)
    away = np.sort(np.abs(2 * ways - (long + short)))[math.ceil(len(ways) * USUAL / 100) - 1] / 2  # the smallest distance from the average that holds 95 of 100 sets
    worse = len(ways) - as_good
    dates = "date" if n == 1 else f"{few(n)} dates"
    if even == n:
        second = f"Long and short came out the same on {'this date' if n == 1 else f'all {dates}'}, so every coin flip ends where you did."
    else:
        second = f"{f'{worse:,}' if worse else 'None'} of the {len(ways):,} possible coin-flip sets did worse than you." if every is not None else \
            f"About {round(100 * worse / DRAWN)} of 100 coin-flip sets did worse than you."
        second += f" Your side did {'better' if right else 'worse'} than the other one." if n == 1 else \
            f" Your side did better than the other one on {few(right) if right else 'none'} of the {dates}" + (f", and on {few(even)} both came out the same." if even else ".")
    unknown = sum(bool(r["unknown"]) for r in traded)
    if unknown:  # for the side taken or for the other one: the coin flip is made of both
        best = sum(_cents(r[f"{r['choice']}_other"]) for r in traded)
        mine = "" if best == yours else f"your direction{'' if n == 1 else 's'} would have {'lost as little as ' + money(-best / 100) if best < 0 else 'made up to ' + money(best / 100)}, and "
        notes = [f"On {many(unknown, 'day')} stop and target lie inside one bar, for your side or for the other one, and which came first is not known. The stop is counted. "
                 f"With the target first {mine}a coin flip would average up to {money(sum(r['most'] for r in traded) / 200)}.", *notes]
    how = f"{DRAWN:,} sets of coin flips were drawn (seed {seed})." if every is None else "Both ways to flip a coin on this date were worked out." if n == 1 else \
        f"All {len(ways):,} ways to flip a coin on these dates were worked out."
    where = "exactly at" if yours == coin else f"{money(abs(yours - coin) / 100)} {'above' if yours > coin else 'below'}"
    luck = "They all end at the same result." if even == n else \
        f"At least {USUAL} of 100 end within {money(away / 100)} of their average. Yours is {where} it, which luck alone does {'often' if abs(yours - coin) <= away else 'rarely'}."
    return {"n": n, "lead": f"Your direction{'' if n == 1 else 's'} {_net(yours)} over {many(n, 'trade')} after costs. A coin flip on the same {dates} averages {money(coin / 100)}.",
            "second": second, "limits": " ".join([_luck(n), *notes]), "totals": {a: _usd(b) for a, b in totals.items()}, "per_trade": {a: _usd(b / n) for a, b in totals.items()},
            "right": right, "even": even, "won": sum(_own(r) > 0 for r in traded),
            "coin": {"exact_mean": _usd(coin), "drawn": {"sets": DRAWN, "seed": seed, "mean": _usd(drawn.mean()), "low": _usd(np.quantile(drawn, 0.025, method="lower")),
                                                         "high": _usd(np.quantile(drawn, 0.975, method="higher")), "bins": _bins(drawn)},
                     "all_sets": {"of": len(ways), "at_least_yours": as_good, "share": round(as_good / len(ways), 6)} if every is not None else None,
                     "share_at_least_yours": round(as_good / len(ways), 6)},
            "pairs": [{"n": r["n"], "date": r["date"], "choice": r["choice"], "yours": _usd(_own(r)), "other": _usd(_other(r)), "long": r["long"], "short": r["short"],
                       "average": _usd((r["l"] + r["s"]) / 2), "difference": _usd(_own(r) - (r["l"] + r["s"]) / 2)} for r in traded],
            "difference": {"total": _usd(yours - coin), "per_trade": _usd((yours - coin) / n), "low": _usd(-away), "high": _usd(away),
                           "method": f"{how} {luck}"}}


def _own(r: dict) -> int:
    return r["l"] if r["choice"] == "long" else r["s"]


def _other(r: dict) -> int:
    return r["s"] if r["choice"] == "long" else r["l"]


def _luck(n: int) -> str:
    """What a coin does with this many trades. Under 20 it says plainly that they cannot show skill."""
    if n <= 6:
        return f"{many(n, 'trade')} cannot show skill: {few(n)} right out of {few(n)} happens by coin flip once in {2 ** n} sets."
    k = math.ceil(2 * n / 3)
    once = round(2 ** n / sum(math.comb(n, j) for j in range(k, n + 1)))
    often = f"{few(k) if n < len(FEW) else k} or more right out of {few(n)} happens by coin flip about once in {once} sets"
    return f"{n} trades cannot show skill: {often}." if n < ENOUGH else f"{n} trades are still few: {often}. They say nothing certain about the next days."


def _bins(drawn: np.ndarray) -> list[list]:
    """At most 15 bars of one round width in dollars, each from its lower edge up to, not including, its upper one."""
    lo, hi = int(drawn.min()), int(drawn.max())
    width = next(w for p in range(2, 12) for w in (10 ** p, 2 * 10 ** p, 5 * 10 ** p) if (hi // w - lo // w) < 15)
    counts = np.bincount(drawn // width - lo // width)
    return [[_usd((lo // width + i) * width), _usd((lo // width + i + 1) * width), int(x)] for i, x in enumerate(counts)]


# ----------------------------------------------------------------------------- skipping
def _skipping(good: list[dict], traded: list[dict], skipped: list[dict], notes: list[str]) -> dict:
    def twice(rows: list[dict], how: str) -> int:
        """Two times what a fixed way to trade makes on these days, so that the coin's half cents stay whole."""
        return sum({"coin": r["l"] + r["s"], "long": 2 * r["l"], "short": 2 * r["s"]}[how] for r in rows)
    policies = [{"id": how, "every_date": _usd(twice(good, how) / 2), "chosen_dates": _usd(twice(traded, how) / 2), "effect": _usd((twice(traded, how) - twice(good, how)) / 2)}
                for how in ("coin", "long", "short")]
    direction, selection = 2 * sum(_own(r) for r in traded) - twice(traded, "coin"), -twice(skipped, "coin")
    n = len(skipped)
    lead, second, limits = "You have not skipped a day, so there is nothing to compare.", None, " ".join(notes) or None
    if n:
        days = "the day" if n == 1 else f"the {few(n)} days"
        what = "changed nothing" if not selection else f"{'cost' if selection < 0 else 'saved'} you {money(abs(selection) / 200)}"
        passed = f"made {money(-selection / 200, plus=True)} on average" if n == 1 else f"averaged {money(-selection / 200 / n, plus=True)} each"
        lead = f"Skipping {what}: {days} you passed on would have {passed} by coin flip."

        def did(p: dict) -> str:
            return "changed nothing" if not p["effect"] else f"{'cost' if p['effect'] < 0 else 'saved'} {money(abs(p['effect']))}"
        second = f"Had you always gone long, leaving {'it' if n == 1 else 'them'} out would have {did(policies[1])}. Always short, it would have {did(policies[2])}."
        unknown = sum(bool(r["unknown"]) for r in skipped)
        if unknown:
            other = -sum(r["most"] for r in skipped)
            then = "changed nothing" if not other else f"cost you up to {money(-other / 200)}" if other < 0 else f"saved you as little as {money(other / 200)}"
            on = "that day" if n == 1 else f"{'all' if unknown == n else few(unknown)} of them"
            notes = [f"On {on} stop and target lie inside one bar, for one side or for both, and which came first is not known. The stop is counted. "
                     f"With the target first, skipping would have {then}.", *notes]
        limits = " ".join([f"{capital(few(n))} skipped {'day' if n == 1 else 'days'} cannot show whether you know when to stay out.", *notes])
    return {"offered": len(good), "chosen": len(traded), "skipped": n, "lead": lead, "second": second, "limits": limits, "policies": policies,
            "effects": {"direction": _usd(direction / 2), "selection": _usd(selection / 2), "together": _usd((direction + selection) / 2)},
            "skipped_dates": [{"n": r["n"], "date": r["date"], "long": r["long"], "short": r["short"], "average": _usd((r["l"] + r["s"]) / 2)} for r in skipped]}
