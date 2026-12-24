"""The numbers and phrases of the practice pages, printed there as they are: short, and plain for a trader."""
from __future__ import annotations

from datetime import date

MINUS = "\u2212"
FEW = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def money(v: float, plus: bool = False) -> str:
    """$1,234.50, \u2212$1,234.50, $310; with `plus` a gain is written +$60."""
    v = round(float(v), 2)
    return f"{MINUS if v < 0 else '+' if plus and v > 0 else ''}${abs(v):,.2f}".removesuffix(".00")


def would(v: float) -> str:
    """What follows "would have": made $310, lost $42.50, come out even."""
    return f"made {money(v)}" if v > 0 else f"lost {money(-v)}" if v < 0 else "come out even"


def plain(v: float) -> str:
    """A number without needless zeros: 20, 20.25, 24,812.5."""
    s = f"{float(v):,.6f}".rstrip("0").rstrip(".")
    return s.replace("-", MINUS)


def few(n: int) -> str:
    """A small count as a word."""
    return FEW[n] if 0 <= n < len(FEW) else f"{n:,}"


def many(n: int, one: str, more: str | None = None) -> str:
    """1 trade, 4 trades."""
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def capital(s: str) -> str:
    return s[:1].upper() + s[1:]


def month(d: date) -> str:
    return f"{MONTHS[d.month - 1]} {d.year}"


def day(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"

