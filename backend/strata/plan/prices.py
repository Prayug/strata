"""Which recorded option prices a backtest plan is tested on, decided from the plan alone.

Two sources exist (`describe_data` gives their dates): one-minute bars of option TRADES, for expirations up to 7 calendar
days out; and END-OF-DAY bid/ask quotes of the whole chain, one snapshot a session at the 16:00 close. They are never
mixed inside one result, and neither is ever swapped for the other after a plan has been accepted.
"""
from __future__ import annotations

from datetime import date

from strata.plan import schema as S

INTRADAY_MAX_DAYS = 7  # the stored option trades cover expirations 0 to 7 calendar days from the session


def max_days(e: S.Expiration, period_start: date | None = None) -> int | None:
    """The most calendar days there can be from an entry to this expiration, or None when the plan alone does not bound it
    (one exact date, in a period with no first day). Sessions are counted with the longest gap a weekend and a holiday can
    make; one exact date is counted from the first day of the plan's period, before which there is no entry."""
    if e.days is not None:
        return e.days
    if e.sessions is not None:
        return 0 if e.sessions == 0 else e.sessions + 2 * ((e.sessions + 4) // 5) + 1  # 1 -> 4 (Friday to Tuesday after a Monday holiday), 5 -> 8
    if e.weekday is not None:
        return 7 * e.weeks_ahead + 4  # a Monday entry and the Friday of that week
    if e.date is not None and period_start is not None:
        return max(0, (e.date - period_start).days)
    return None


def far(e: S.Expiration, period_start: date | None = None) -> bool:
    """Can this expiration be more than 7 days after an entry (or is that not bounded)?"""
    m = max_days(e, period_start)
    return m is None or m > INTRADAY_MAX_DAYS


def at_close(a: S.At) -> bool:
    return a.anchor == "close" and a.minutes == 0


def all_at_close(plan: S.Backtest) -> bool:
    """Every entry and the exit are at the session's close (or the position is held to expiration)."""
    x = plan.exits
    return (plan.entry.trigger is None and all(at_close(a) for a in plan.entry.at) and x.after_minutes is None
            and (x.hold_to_expiration or (x.time is not None and at_close(x.time))))


def price_mode(plan: S.Backtest) -> tuple[str, str]:
    """("intraday" | "end_of_day" | "modeled", why). `auto`: the recorded intraday trades when every leg can only expire within
    7 days of the entry, otherwise the end-of-day quotes."""
    if plan.prices != "auto":
        return plan.prices, {"intraday": "the plan asks for the recorded intraday option trades",
                             "end_of_day": "the plan asks for the end-of-day option quotes",
                             "modeled": "the plan asks for modeled (theoretical) option prices: an estimate, not recorded prices"}[plan.prices]
    start = plan.period.start
    legs = [leg for pos in plan.alternatives() for leg in pos.legs if far(leg.expiration, start)]
    if not legs:
        return "intraday", "every leg expires within 7 days of the entry, so the recorded intraday option trades are used"
    leg, days = legs[0], max_days(legs[0].expiration, start)
    if leg.expiration.date is not None and days is None:
        return "end_of_day", (f"leg {leg.id!r} expires on {leg.expiration.date} and the plan's period has no first day, so an entry can be any number of "
                              "days before it; the recorded intraday trades cover expirations up to 7 days out, so the end-of-day option quotes are used")
    what = (f"expires on {leg.expiration.date}, {days} days after the first day of the plan's period ({start})" if leg.expiration.date is not None
            else f"can expire {days} days after the entry")
    return "end_of_day", f"leg {leg.id!r} {what}, beyond the 7 days the recorded intraday trades cover, so the end-of-day option quotes are used"
