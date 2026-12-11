"""The V13 research protocol as code. The text it implements is LAB_PROTOCOL.md (fixed before any search was run); every
constant here is a sentence of that text, and the evaluator reads them from here and nowhere else.

Three places where the text leaves a number or a case open are settled here, on the cautious side, and listed in docs/LAB.md:
`FAMILY_LEVEL` (the level of the family-wise test), the class of a candidate whose validation or holdout points the other
way, and which of the two validation thresholds decides a class.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date

import numpy as np

SPLITS: dict[str, dict[str, tuple[date, date]]] = {
    "underlying": {"development": (date(2016, 1, 4), date(2021, 12, 31)), "validation": (date(2022, 1, 3), date(2024, 12, 31)), "holdout": (date(2025, 1, 2), date(2026, 12, 10))},
    "options": {"development": (date(2024, 1, 18), date(2024, 12, 31)), "validation": (date(2025, 1, 2), date(2025, 12, 31)), "holdout": (date(2026, 1, 2), date(2026, 12, 10))},
}
EMBARGO_SESSIONS = 5  # the first sessions of validation and of holdout, dropped for every strategy
EMBARGOED = ("validation", "holdout")
ROLES = ("research", "evaluation_officer")
MAX_CANDIDATES_PER_FAMILY = 3

COST_BP = {"SPY": 0.5, "QQQ": 0.5, "IWM": 1.0}  # per side, of notional
STOP_EXTRA_BP = 0.5  # added on a stop fill
COST_STRESS = (1.0, 2.0, 4.0)

BOOT_MEAN_BLOCK = 5  # sessions
BOOT_DRAWS = 10_000
PLACEBO_DRAWS = 1_000
TOP_DAYS_REMOVED = 5
CVAR_LEVEL = 0.05

MIN_TRADES = 100
# The minimum evidence for a class above Exploratory (the protocol names 100 trades for development only; the numbers below
# are this lab's, written in docs/LAB.md). Below them the bootstrap p of a handful of winning trades is 1/(draws+1) and a
# two-trade holdout interval contains almost anything, so the class stops at "Promising but unvalidated" with that reason.
MIN_TRADES_VALIDATION = 50  # trades in the validation split (2022-2024 less the embargo)
MIN_TRADES_HOLDOUT = 30  # trades in the holdout split (2025-2026 less the embargo)
MIN_TRADES_YEAR = 10  # a validation year counts as positive only with at least this many trades
MIN_TRADES_FOR_P = 20  # below this many trades the session bootstrap gives no p-value (None)
STABILITY_MIN_NEIGHBOURS = 2  # the neighbourhood rule needs at least this many recorded neighbours
STABILITY_MIN_POSITIVE = 0.60  # share of immediate neighbours positive after costs on development
STABILITY_MAX_RATIO = 2.0  # own result at most this multiple of the neighbours' median
BH_LEVEL = 0.10  # across families, over the validation p-values of all candidates put forward
VALIDATION_P = 0.05  # one-sided, after Benjamini-Hochberg: the threshold the class "survived" names
VALIDATION_YEARS_POSITIVE = 2  # of the three validation years
FAMILY_LEVEL = 0.05  # the protocol names the test (reality check / SPA) and not its level: 5% is used
PLACEBO_LEVEL = 0.05  # a result no better than this share of matched random entries fails the placebo check
PROSPECTIVE_AFTER = date(2026, 12, 10)

CLASSES = ("Rejected", "Inconclusive", "Exploratory", "Promising but unvalidated", "Survived historical validation", "Awaiting prospective validation")


class ProtocolError(PermissionError):
    """The protocol does not allow what was asked. Nothing was evaluated."""


def fingerprint() -> str:
    body = {"splits": {a: {k: [str(x) for x in v] for k, v in s.items()} for a, s in SPLITS.items()}, "embargo": EMBARGO_SESSIONS, "cost_bp": COST_BP, "stop_extra_bp": STOP_EXTRA_BP,
            "stress": COST_STRESS, "boot": [BOOT_MEAN_BLOCK, BOOT_DRAWS, PLACEBO_DRAWS], "min_trades": MIN_TRADES, "stability": [STABILITY_MIN_POSITIVE, STABILITY_MAX_RATIO],
            "levels": [BH_LEVEL, VALIDATION_P, FAMILY_LEVEL, PLACEBO_LEVEL], "max_candidates": MAX_CANDIDATES_PER_FAMILY,
            "min_evidence": [MIN_TRADES_VALIDATION, MIN_TRADES_HOLDOUT, MIN_TRADES_YEAR, MIN_TRADES_FOR_P, STABILITY_MIN_NEIGHBOURS]}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]


PROSPECTIVE = (date(2026, 12, 11), date(2100, 12, 31))  # paper tracking: sessions after the protocol's last stored session


def bounds(split: str, asset: str = "underlying") -> tuple[date, date]:
    if split == "prospective" and asset in SPLITS:
        return PROSPECTIVE
    if asset not in SPLITS or split not in SPLITS[asset]:
        raise ValueError(f"unknown split {split!r} for {asset!r}: one of {', '.join(SPLITS['underlying'])}")
    return SPLITS[asset][split]


def split_mask(dates: np.ndarray, split: str, asset: str = "underlying") -> np.ndarray:
    """The sessions of `dates` a strategy may TRADE in this split: inside the split's dates, less the embargo (the first 5
    sessions of validation and of holdout that the calendar holds)."""
    a, b = bounds(split, asset)
    d = np.asarray(dates, dtype="datetime64[D]")
    m = (d >= np.datetime64(a, "D")) & (d <= np.datetime64(b, "D"))
    if split in EMBARGOED:
        m[np.flatnonzero(m)[:EMBARGO_SESSIONS]] = False
    return m


def check_role(split: str, role: str) -> None:
    """A research role never evaluates holdout. (Once per frozen candidate, and the record of every access, are the
    registry's part of the lock: registry.Registry.authorize.)"""
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}: one of {', '.join(ROLES)}")
    if split == "holdout" and role != "evaluation_officer":
        raise ProtocolError("Holdout is not evaluated by a research role. It is evaluated once per frozen candidate by the evaluation officer, after the skeptics' review.")


def view(data, split: str, role: str = "research", asset: str = "underlying"):
    """What a caller with this role may hold for this split: the history with every session after the split removed, and
    the mask of the sessions it may trade. Earlier sessions stay, for trailing windows only: they are outside the mask."""
    check_role(split, role)
    a, b = bounds(split, asset)
    v = data.upto(b)
    return v, split_mask(v.dates, split, asset)


def dates_of(split: str, asset: str, sessions: list[date]) -> list[date]:
    """The sessions of a split after the embargo, from a list of session dates (used for option plans, whose calendar is
    the list of complete option sessions)."""
    arr = np.array(sorted(sessions), dtype="datetime64[D]")
    return [date.fromisoformat(str(x)) for x in arr[split_mask(arr, split, asset)]]
