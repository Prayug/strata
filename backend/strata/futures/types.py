"""Strata Futures (V13): the shared definitions. The design is docs/FUTURES_DESIGN.md.

Only definitions live here (column names, dataclasses, plan models, the fields of a trade): nothing reads a file and nothing
calculates, so that the data model (F1), the execution engine (F2), the studies (F3) and the plan language (F4) import one
meaning of each word. A change here is a change of the design: write it in the design first.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date as _Date
from typing import Annotated, Any, Literal, Optional, TypedDict, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import polars as pl
from pydantic import Field, field_validator, model_validator

from strata.plan.schema import NY, ZONES, Node, Period

# ----------------------------------------------------------------------------- the store
DTYPE = "futures"  # the market store's data type of every futures dataset: datasets/<provider>/<series>/futures/trade/<res>/v1
DTYPE_SPOT = "spot"  # the same bars of an instrument that is not a future and trades around the clock (BTC.spot): .../spot/trade/<res>/v1
OBS = "trade"
SPECS_FILE = ("reference", "futures", "specs.json")  # under the market folder: user-added or user-corrected specifications
MONTH_CODES = {"F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6, "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12}
BAR_SIZES = {"1m": 60, "2m": 120, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800, "60m": 3600, "1d": 86400}  # name -> seconds
SERIES_ID = re.compile(r"^(?P<root>[A-Z0-9]{1,6})(?:(?P<month>[FGHJKMNQUVXZ])(?P<year>\d{4})|\.c(?:\.(?P<label>[a-z0-9]{1,16}))?|\.spot)$")
# "NQH2026" a dated contract; "NQ.c" a continuous series as its provider rolled it; "NQ.c.firstrate" a second one kept apart;
# "NQ.b" is never stored: it names the series Strata builds from stored dated contracts when it is read; "BTC.spot" a spot series
ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"   # every time in a result: UTC, whole seconds
SOURCE_NAMES = {"import": "your import", "cnbc": "CNBC"}  # how a sentence names where stored bars came from
TRADE_DATE_ROLLOVER = "18:00"       # New York time: a bar that starts at or after it belongs to the next calendar day's trade date
BREAK_NY = ("17:00", "18:00")       # the daily maintenance break, New York time: no bar starts inside it
ENTRY_GRACE_MINUTES = 5             # an entry due at a moment takes the first bar that starts in [moment, moment + this); else no_bar
WINDOW_EDGE_MINUTES = 5             # a window is complete when its first bar starts and its last bar ends within this of its ends, whatever the bar size ...
WINDOW_MIN_COVERAGE = 0.8           # ... and it holds at least this share of the bars its length allows
ROLL_WINDOW_DAYS = 12               # a provider-rolled series is searched for its roll in the trade dates this many calendar days before each expiration
ROLL_CONFIDENCE = 5.0               # a gap stands out when it is at least this many times the usual one of its kind before the window (a night, or a weekend or holiday)
ROLL_ALONE = 3.0                    # it is a located roll only when it is the one gap of its window that stands out, this many times as far as the next
INTERVAL = ("the trade dates are redrawn 1,000 times in runs of five neighbouring dates, and the range is widened when they are few; that of a share is never "
            "narrower than the exact one for its number of cases; none is given under 15 trade dates, or when all came out alike")  # how the 95% intervals are made: strata.futures.intervals

# What is stored (one file a UTC year for intraday bars; daily.parquet for daily bars).
STORED_SCHEMA: dict[str, Any] = {"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                 "volume": pl.Float64, "open_interest": pl.Float64}
STORED_DAILY_SCHEMA: dict[str, Any] = {"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                       "volume": pl.Float64, "open_interest": pl.Float64, "settle": pl.Float64}
# THE BAR FRAME: what every futures function takes. Sorted by ts, ts unique, one series and one bar size in a frame.
FRAME_SCHEMA: dict[str, Any] = {
    "ts": pl.Datetime("us", "UTC"),  # the bar's START
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,  # the prices as traded (or as the provider gave them): never adjusted
    "volume": pl.Float64,         # contracts; null when the source gives none
    "open_interest": pl.Float64,  # null when the source gives none
    "trade_date": pl.Date,        # the exchange trade date: the New York date, plus one day from 18:00 New York time
    "series": pl.String,          # the series id (the same in every row)
    "contract": pl.String,        # the dated contract whose prices these are; null where that is not known (a provider-rolled series)
    "segment": pl.Int32,          # prices are comparable only inside one segment: it changes at every roll, known, declared or detected
    "adj": pl.Float64,            # back-adjustment for research signals only: 0.0 (difference) or 1.0 (ratio) when there is none
    "bar_seconds": pl.Int32,      # the bar size (the same in every row); 86400 for a daily bar
}  # and, only in bars made here from smaller ones of which the first comes five minutes late or more (store.resample): "opens", when each bar's first price came
PRICE_COLUMNS = ("open", "high", "low", "close")
ROLL_SCHEMA: dict[str, Any] = {
    "ts": pl.Datetime("us", "UTC"),  # the START of the first bar on the new contract
    "trade_date": pl.Date,           # the first trade date on the new contract
    "from_contract": pl.String, "to_contract": pl.String,  # null in a detected roll
    "from_price": pl.Float64, "to_price": pl.Float64,      # both contracts at the last bar both have before the roll (detected: the two sides of the gap)
    "gap": pl.Float64, "ratio": pl.Float64,                # to_price - from_price, to_price / from_price
    "how": pl.String,                # ROLL_HOW
    "confidence": pl.Float64,        # detected and unlocated: how many times the usual gap of its kind the furthest one of the window is
}
DECLARED_SCHEMA = {**ROLL_SCHEMA, "covers_from": pl.Date, "covers_to": pl.Date}  # a stored table: the trade dates of the file it came with (null in one of Strata 13)

ASSET_CLASSES = ("etf", "equity", "index", "volatility_index", "future", "crypto")  # the first four are SymbolMeta.kind of the option side
SERIES_KINDS = ("contract", "provider_continuous", "built_continuous", "spot")
ADJUSTMENTS = ("none", "difference", "ratio", "unknown")       # what the PRICES of a stored series are (declared at import)
ROLL_KNOWLEDGE = ("none", "known", "declared", "detected")     # of a SERIES. none: a dated contract or spot; known: Strata built it; declared: a roll table came with the file
ROLL_HOW = ("known", "declared", "detected", "unlocated")      # of ONE roll. unlocated: no single jump stood out in its roll window, so every daily break of the window ends a segment
DAILY_BASIS = ("globex_session", "regular_hours", "unknown")   # which hours a stored daily bar covers
SESSIONS = ("asia", "london", "ny_morning", "ny_afternoon", "rth", "eth")
# name -> (start clock, start zone, end clock, end zone, words). Half-open: a bar belongs when it starts at or after the start and ends at or before the end.
SESSION_DEFS: dict[str, tuple[str, str, str, str, str]] = {
    "asia": ("09:00", "Asia/Tokyo", "15:00", "Asia/Tokyo", "the Asia session (09:00 to 15:00 Tokyo time)"),
    "london": ("08:00", "Europe/London", "13:00", "Europe/London", "the London session (08:00 to 13:00 London time)"),
    "ny_morning": ("09:30", NY, "12:00", NY, "the New York morning (09:30 to 12:00 New York time)"),
    "ny_afternoon": ("12:00", NY, "16:00", NY, "the New York afternoon (12:00 to 16:00 New York time)"),
    "rth": ("09:30", NY, "16:00", NY, "regular trading hours (09:30 to 16:00 New York time)"),
    "eth": ("18:00", NY, "17:00", NY, "the full electronic session (18:00 the evening before to 17:00 New York time)"),
}


@dataclass(frozen=True)
class InstrumentSpec:
    root: str                 # "NQ"
    name: str
    exchange: str             # "CME", "CBOT"
    multiplier: float         # dollars for one whole point, one contract
    tick_size: float          # the smallest price step, in points
    months: str = "HMUZ"      # the contract months listed, as month codes
    currency: str = "USD"
    asset_class: str = "future"
    index: str = ""           # what it is a future on ("Nasdaq-100"): NQ and MNQ share it
    mini: Optional[str] = None      # for a micro contract: the root of its larger contract ("NQ" for MNQ)
    size_ratio: float = 1.0         # this contract's multiplier over its larger contract's (0.1 for a micro)
    expiration: str = "third_friday"  # the rule's name (specs.expiration_date)
    last_trade_ny: str = "09:30"      # trading in the expiring contract ends at this New York time on the expiration date
    calendar: str = "cme_equity_index"  # sessions.CALENDARS: the trading week and the daily break
    commission_per_side: float = 0.0    # an ASSUMPTION used when a plan names none (dollars a contract a side); always stated in the reading
    listed_from: Optional[_Date] = None
    source: str = "builtin"   # builtin | user
    notes: tuple[str, ...] = ()

    @property
    def tick_value(self) -> float:
        return round(self.multiplier * self.tick_size, 10)


def _spec(root: str, name: str, exchange: str, multiplier: float, tick: float, index: str, mini: Optional[str], listed: _Date, commission: float) -> InstrumentSpec:
    return InstrumentSpec(root=root, name=name, exchange=exchange, multiplier=multiplier, tick_size=tick, index=index, mini=mini,
                          size_ratio=0.1 if mini else 1.0, listed_from=listed, commission_per_side=commission)


# Contract terms as the exchange publishes them (CME Group contract specifications). All eight: quarterly months H M U Z, cash settled,
# trading ends 09:30 New York time on the third Friday of the contract month, CME Globex Sunday 18:00 to Friday 17:00 New York time with
# a break 17:00-18:00 every day. `commission_per_side` is an ASSUMPTION (exchange, clearing and a discount broker's fee together), not
# any broker's quote: a plan that names none has it stated in its reading.
BUILTIN_SPECS: dict[str, InstrumentSpec] = {s.root: s for s in (
    _spec("NQ", "E-mini Nasdaq-100", "CME", 20.0, 0.25, "Nasdaq-100", None, _Date(1999, 6, 21), 2.25),     # tick value $5.00
    _spec("MNQ", "Micro E-mini Nasdaq-100", "CME", 2.0, 0.25, "Nasdaq-100", "NQ", _Date(2019, 5, 6), 0.60),  # $0.50
    _spec("ES", "E-mini S&P 500", "CME", 50.0, 0.25, "S&P 500", None, _Date(1997, 9, 9), 2.25),             # $12.50
    _spec("MES", "Micro E-mini S&P 500", "CME", 5.0, 0.25, "S&P 500", "ES", _Date(2019, 5, 6), 0.60),        # $1.25
    _spec("RTY", "E-mini Russell 2000", "CME", 50.0, 0.10, "Russell 2000", None, _Date(2017, 7, 10), 2.25),  # $5.00
    _spec("M2K", "Micro E-mini Russell 2000", "CME", 5.0, 0.10, "Russell 2000", "RTY", _Date(2019, 5, 6), 0.60),  # $0.50
    _spec("YM", "E-mini Dow ($5)", "CBOT", 5.0, 1.0, "Dow Jones Industrial Average", None, _Date(2002, 4, 5), 2.25),  # $5.00
    _spec("MYM", "Micro E-mini Dow", "CBOT", 0.5, 1.0, "Dow Jones Industrial Average", "YM", _Date(2019, 5, 6), 0.60),  # $0.50
)}
# Not a future: here so that the relationship study has a second instrument. Its bars are a venue's own trades, around the clock.
SPOT_SPECS: dict[str, InstrumentSpec] = {"BTC": InstrumentSpec(root="BTC", name="Bitcoin in US dollars (spot)", exchange="", multiplier=1.0, tick_size=0.01, months="",
                                                              asset_class="crypto", index="", expiration="none", last_trade_ny="", calendar="always")}


class NoneFollow(LookupError):
    """No two stored contracts of one source follow each other, so there is no series to join."""


@dataclass(frozen=True)
class SeriesRef:
    provider: str
    series_id: str


@dataclass(frozen=True)
class SeriesInfo:
    """What a bar frame is, said honestly. Travels beside the frame; a function that needs it takes it as `info`."""
    provider: str
    series_id: str
    root: str
    kind: str                 # SERIES_KINDS
    res: str                  # BAR_SIZES name
    bar_seconds: int
    contract: Optional[str] = None       # a dated contract: its own id
    expiration: Optional[_Date] = None   # a dated contract: its expiration date
    front_from: Optional[_Date] = None   # a dated contract: the first and last trade date on which it was the front contract by the
    front_to: Optional[_Date] = None     #   calendar roll rule (RollRule()); before front_from its bars are a thinly traded back month
    priced_from: Optional[str] = None    # the root whose bars these are when it is not the plan's own (MNQ priced from NQ bars)
    adjustment: str = "none"             # ADJUSTMENTS, of the stored prices
    signal_adjust: str = "none"          # none | difference | ratio: how the frame's `adj` column turns a price into a signal price (p + adj, p * adj)
    rolls: str = "none"                  # ROLL_KNOWLEDGE
    roll_rule: Optional[dict] = None     # a built series: the rule it was built with (RollRule as JSON) and its `adjust`
    daily_basis: Optional[str] = None    # daily bars only: DAILY_BASIS
    fingerprint: str = ""                # of every dataset the frame was read from, the specification and the roll rule
    synthetic: bool = False
    limitations: tuple[str, ...] = ()    # sentences a result on this frame must carry in its notes
    contracts: tuple[str, ...] = ()      # a built series: the dated contracts joined, in order
    left_out: tuple[str, ...] = ()       # sentences: what else is stored for the dates asked and is not read, and why (V14)
    read: tuple[tuple[str, str, str, str], ...] = ()  # what the frame was read from: (dataset id, its version then, first and last trade date read)


# ----------------------------------------------------------------------------- plan: moments, windows, distances
class Moment(Node):
    """A clock time in a named zone: {"clock": "06:30", "zone": "America/Los_Angeles"}. A bare "09:30" is New York time."""
    clock: str
    zone: str = NY

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        return {"clock": v} if isinstance(v, str) else v

    @field_validator("clock")
    @classmethod
    def _clock(cls, v: str) -> str:
        m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::00)?\s*", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError(f'a clock time is written "HH:MM" in 24-hour form, not {v!r}')
        return f"{int(m.group(1)):02d}:{m.group(2)}"

    @field_validator("zone")
    @classmethod
    def _zone(cls, v: str) -> str:
        z = ZONES.get(str(v).strip().lower(), str(v).strip())
        try:
            ZoneInfo(z)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            raise ValueError(f"unknown time zone {v!r}: use an IANA name such as America/New_York, Europe/London or Asia/Tokyo") from None
        return z


class Window(Node):
    """A stretch of one trade date. A named session ("asia", "london", "ny_morning", "ny_afternoon", "rth", "eth"), a named
    session with one end replaced ({"session": "london", "end": {"clock": "09:30", "zone": "America/New_York"}}), or two
    moments ({"start": ..., "end": ...}), each in its own zone."""
    session: Optional[Literal["asia", "london", "ny_morning", "ny_afternoon", "rth", "eth"]] = None
    start: Optional[Moment] = None
    end: Optional[Moment] = None
    label: Optional[str] = Field(None, max_length=40)

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        return {"session": v.strip().lower()} if isinstance(v, str) else v

    @model_validator(mode="after")
    def _one(self) -> "Window":
        if self.session is None and (self.start is None or self.end is None):
            raise ValueError("a window is a named session, or a `start` and an `end` moment")
        return self


class Distance(Node):
    """A price distance, exactly one of: points, ticks, percent (of the entry price) or atr (a multiple of the average true
    range of the `atr_bars` bars before the entry, at the plan's bar size, or of daily bars with "atr_of": "day"). A bare
    number is points."""
    points: Optional[float] = Field(None, gt=0, le=1_000_000)  # a larger one (or infinity) is a slip of the pen, and no price can hold it
    ticks: Optional[int] = Field(None, gt=0, le=10_000_000)
    percent: Optional[float] = Field(None, gt=0, lt=50)
    atr: Optional[float] = Field(None, gt=0, le=20)
    atr_bars: int = Field(14, ge=2, le=200)
    atr_of: Literal["bar", "day"] = "bar"

    @model_validator(mode="before")
    @classmethod
    def _short(cls, v: Any) -> Any:
        return {"points": v} if isinstance(v, (int, float)) and not isinstance(v, bool) else v

    @model_validator(mode="after")
    def _one(self) -> "Distance":
        if sum(x is not None for x in (self.points, self.ticks, self.percent, self.atr)) != 1:
            raise ValueError("a distance is exactly one of `points`, `ticks`, `percent` or `atr`")
        return self


# ----------------------------------------------------------------------------- plan: entries
class AtTime(Node):
    """One entry each trade date, at the open of the bar that starts at this moment."""
    type: Literal["at_time"] = "at_time"
    at: Moment


class Every(Node):
    """An entry at the window's start and every `minutes` after it while the window lasts ("one trade every hour")."""
    type: Literal["every"] = "every"
    minutes: int = Field(ge=1, le=1380)
    window: Window


class OnMove(Node):
    """An entry at the open of the bar after the price has moved `move` or more (close against the close `within_minutes`
    earlier, both inside `window` and inside one segment). With direction "fade" the entry is against the move."""
    type: Literal["on_move"] = "on_move"
    move: Distance
    within_minutes: int = Field(ge=1, le=1380)
    window: Window


class OnBreak(Node):
    """An entry at the open of the bar after a bar of `watch` first trades beyond the high or low of the finished window
    `of` ("the Asia high is taken"). At most one entry a side a trade date."""
    type: Literal["on_break"] = "on_break"
    of: Window
    side: Literal["high", "low", "either"] = "either"
    watch: Window


EntryRule = Annotated[Union[AtTime, Every, OnMove, OnBreak], Field(discriminator="type")]
EntryMoments = Annotated[Union[AtTime, Every], Field(discriminator="type")]  # what a path study starts from


# ----------------------------------------------------------------------------- plan: exits, size, account, costs
class Target(Node):
    distance: Distance
    fraction: float = Field(1.0, gt=0, le=1, description="The share of the entry's contracts closed here. Fractions add up to at most 1; what is left is closed by the other exits.")


class Trail(Node):
    """A stop that follows the best price since entry at `distance`, from the bar after `after` was first reached (at once without it)."""
    distance: Distance
    after: Optional[Distance] = None


class BreakEven(Node):
    """Once the price has gone `after` in the trade's favour, the stop is moved to the entry price plus `offset_ticks` in its favour."""
    after: Distance
    offset_ticks: int = Field(0, ge=0, le=400)


class Add(Node):
    """Scaling in: `contracts` more at the open of the bar after the price has gone `after` from the entry, in the trade's favour or against it."""
    after: Distance
    when: Literal["favourable", "adverse"] = "favourable"
    contracts: int = Field(1, ge=1, le=1000)


class Exits(Node):
    stop: Optional[Distance] = None
    targets: list[Target] = Field(default_factory=list, max_length=4)
    trail: Optional[Trail] = None
    break_even: Optional[BreakEven] = None
    max_minutes: Optional[int] = Field(None, ge=1, le=100_000, description="Maximum holding time: closed at the close of the last bar that ends within this many minutes of the entry.")
    flat_at: Optional[Moment] = Field(None, description="Closed at the close of the last bar that ends at or before this moment, every trade date.")
    overnight: bool = Field(False, description="False: every position is closed at the last bar of its trade date. True: it may be held through the daily break and the weekend.")


class Size(Node):
    """Exactly one of: a number of contracts; dollars risked a trade (needs a stop: the largest whole number of contracts whose
    loss at the stop, costs included, is within it); a percentage of the account's equity at the entry risked the same way."""
    contracts: Optional[int] = Field(None, ge=1, le=1000)
    risk_dollars: Optional[float] = Field(None, gt=0, le=1_000_000_000)
    risk_percent: Optional[float] = Field(None, gt=0, le=100)

    @model_validator(mode="after")
    def _one(self) -> "Size":
        if sum(x is not None for x in (self.contracts, self.risk_dollars, self.risk_percent)) != 1:
            raise ValueError("a size is exactly one of `contracts`, `risk_dollars` or `risk_percent`")
        return self


class Account(Node):
    equity: float = Field(50_000.0, gt=0, le=1_000_000_000_000)
    daily_loss_limit: Optional[float] = Field(None, gt=0, le=1_000_000_000_000, description="Dollars. Checked at the end of every bar on the trade date's realised and open result; when reached, everything is closed at that bar's close and nothing is entered until the next trade date.")
    max_contracts: Optional[int] = Field(None, ge=1, le=10_000, description="The largest position, all open trades together.")
    max_open_trades: int = Field(1, ge=1, le=50)
    max_trades_per_day: Optional[int] = Field(None, ge=1, le=1000)


class Costs(Node):
    commission_per_side: Optional[float] = Field(None, ge=0, le=100, description="Dollars a contract a side. Left out: the specification's assumption, stated in the reading.")
    slippage_ticks: int = Field(1, ge=0, le=50, description="Ticks against the trade on every market and stop fill, each side.")
    slippage_ticks_target: int = Field(0, ge=0, le=50, description="Ticks against the trade on a target (limit) fill.")


class RollRule(Node):
    """How a continuous series is built from dated contracts. "calendar": the new contract from the trade date `days`
    calendar days before the old one's expiration date (the next trade date when that is none). "volume": from the trade
    date after the first one on which the next contract traded more than the front one; never back, and at the latest on the
    trade date before the expiration."""
    type: Literal["calendar", "volume"] = "calendar"
    days: int = Field(8, ge=1, le=60)


class Series(Node):
    """Which prices a plan reads. All left out: the tools choose (design, section 4) and write the choice into the plan."""
    id: Optional[str] = Field(None, description='A stored series: "NQ.c", "NQH2026". Left out with `roll`: built from the stored dated contracts.')
    provider: Optional[str] = None
    roll: Optional[RollRule] = None
    adjust: Literal["none", "difference", "ratio"] = Field("none", description="Back-adjustment of the prices that SIGNALS read (entries, levels, moves). Profit and loss never read adjusted prices.")


# ----------------------------------------------------------------------------- plan: a backtest
class FuturesBacktest(Node):
    kind: Literal["futures_backtest"] = "futures_backtest"
    symbol: str = Field(min_length=1, max_length=8, pattern=r"^[A-Z0-9]+$", description="The contract's root: NQ, MNQ, ES, MES, RTY, M2K, YM, MYM.")
    series: Series = Field(default_factory=Series)
    bar_minutes: int = Field(description="The bar size the test runs on: 1, 2, 3, 5, 10, 15, 30 or 60. It must be stored.")
    period: Period = Field(default_factory=Period)  # first and last TRADE date, both included
    weekdays: list[Literal["mon", "tue", "wed", "thu", "fri"]] = Field(default_factory=list, description="Trade dates of these weekdays only; empty for all.")
    entry: EntryRule
    direction: Literal["long", "short", "random", "alternate", "follow", "fade"] = Field(description='"random": long or short by a seeded draw for each entry (a control). "follow" and "fade": with or against the move or break, for on_move and on_break only.')
    seed: int = Field(0, ge=0, le=2**31 - 1)
    exits: Exits = Field(default_factory=Exits)
    adds: list[Add] = Field(default_factory=list, max_length=3)
    size: Size
    account: Account = Field(default_factory=Account)
    costs: Costs = Field(default_factory=Costs)
    roll: Literal["flat", "reopen"] = Field("flat", description='At a roll: "flat" closes the position at the old contract\'s last bar; "reopen" also opens it again at the new contract\'s first bar, both with costs. No trade is ever priced across a roll.')
    finer_bars: bool = Field(True, description="Where a bar reaches both a stop and a target, look at stored finer bars of the same series to see which came first.")
    assumptions: list[str] = Field(default_factory=list, max_length=8)


# ----------------------------------------------------------------------------- plan: a study
class Horizon(Node):
    """How long a path is followed: `minutes`, or until a moment of the same trade date; neither: to the trade date's last bar."""
    minutes: Optional[int] = Field(None, ge=1, le=10_000)
    until: Optional[Moment] = None


class FirstPassage(Node):
    """From each entry moment (the open of its bar): which is reached first, `target` in the side's favour or `stop` against it.
    "long": the target is above and the stop below; "short": the reverse; "both": each moment is counted once long and once short,
    reported apart; "random": long or short by the plan's seeded draw (a control). No costs: this is a path, not a trade."""
    type: Literal["first_passage"] = "first_passage"
    entries: EntryMoments
    target: Distance
    stop: Distance
    side: Literal["long", "short", "both", "random"] = "long"
    horizon: Horizon = Field(default_factory=Horizon)


class Excursion(Node):
    """From each entry moment over the horizon: the most the price rose above the entry and fell below it, in points (the favourable
    and adverse excursion of a long; a short's are the same two exchanged), and where it ended."""
    type: Literal["excursion"] = "excursion"
    entries: EntryMoments
    horizon: Horizon = Field(default_factory=Horizon)


class TimeToMove(Node):
    """From each entry moment: how long until the price is first `moves[i]` points away (up, down or either way)."""
    type: Literal["time_to_move"] = "time_to_move"
    entries: EntryMoments
    moves: list[float] = Field(min_length=1, max_length=6)
    direction: Literal["either", "up", "down"] = "either"
    horizon: Horizon = Field(default_factory=Horizon)


class SessionStats(Node):
    """For each window and trade date, from the open of the window's first bar: the change to its last close, its range, the most
    it rose above and fell below that open (the favourable and adverse excursion of a long from the open), and its volume."""
    type: Literal["sessions"] = "sessions"
    windows: list[Window] = Field(min_length=1, max_length=8)


class WindowMove(Node):
    """How much a window moved, first open to last close: exactly one of points, percent, or sigma (multiples of the standard
    deviation of that window's own change over the 60 trade dates before, so "strongly" is measured against its own past)."""
    op: Literal[">=", "<="]
    points: Optional[float] = None
    percent: Optional[float] = None
    sigma: Optional[float] = None

    @model_validator(mode="after")
    def _one(self) -> "WindowMove":
        if sum(x is not None for x in (self.points, self.percent, self.sigma)) != 1:
            raise ValueError("a window move is exactly one of `points`, `percent` or `sigma`")
        return self


class SessionConditional(Node):
    """What the window `then` did on the trade dates on which the earlier window `given` moved as `move` says, beside the others."""
    type: Literal["session_conditional"] = "session_conditional"
    given: Window
    move: WindowMove
    then: Window


class LevelBreak(Node):
    """The high (or low) of the finished window `of` is first traded beyond inside `watch`: how often, and from the break on which
    comes first: `continuation` further beyond the level, or the reversal (back to the window's other extreme, to its
    midpoint, or `reversal` back through the level). `start`: count from the break itself, inside the bar that makes it (break_bar, as
    when it is not given), or only from the bar after that one (after_break_bar). When `watch` starts later than `of` ends, a level the
    price is at or beyond at that moment is no break of that date: it is left out and counted."""
    type: Literal["level_break"] = "level_break"
    of: Window
    side: Literal["high", "low", "either"] = "either"
    watch: Window
    continuation: Distance
    reversal_to: Literal["opposite_extreme", "midpoint", "distance"] = "opposite_extreme"
    reversal: Optional[Distance] = None
    start: Optional[Literal["break_bar", "after_break_bar"]] = None  # None is left out of a stored plan, so ids given before it stay


class OpeningRange(Node):
    """The range of the first `minutes` from `start`; until `until`: was its high passed, its low, both, neither, and which first."""
    type: Literal["opening_range"] = "opening_range"
    start: Moment = Field(default_factory=lambda: Moment(clock="09:30"))
    minutes: int = Field(30, ge=1, le=240)
    until: Moment = Field(default_factory=lambda: Moment(clock="16:00"))


class TimeProfile(Node):
    """Each stretch of `bucket_minutes` of the window, over all trade dates: its average absolute change and range, its volume, and
    how its change relates to the next stretch's (negative: moves were followed by moves back)."""
    type: Literal["time_profile"] = "time_profile"
    bucket_minutes: int = Field(60, ge=5, le=720)
    window: Window = Field(default_factory=lambda: Window(session="eth"))


class Relationship(Node):
    """The plan's instrument beside another on the bars both have (same start, same size): the correlation of their bar-to-bar
    changes, how much one moves for a move of the other, and the same with one of them shifted by 1..`lags` bars."""
    type: Literal["relationship"] = "relationship"
    other: str = Field(min_length=1, max_length=24, description='The other instrument: a root ("ES", "BTC") or a series id.')
    other_provider: Optional[str] = None
    window: Optional[Window] = None
    lags: int = Field(3, ge=0, le=24)
    rolling_dates: int = Field(20, ge=5, le=250, description="The correlation is also given over every run of this many trade dates, to show how much it moves.")


Measure = Annotated[Union[FirstPassage, Excursion, TimeToMove, SessionStats, SessionConditional, LevelBreak, OpeningRange, TimeProfile, Relationship], Field(discriminator="type")]


class FuturesStudy(Node):
    kind: Literal["futures_study"] = "futures_study"
    symbol: str = Field(min_length=1, max_length=8, pattern=r"^[A-Z0-9]+$")
    series: Series = Field(default_factory=Series)
    bar_minutes: int
    period: Period = Field(default_factory=Period)
    weekdays: list[Literal["mon", "tue", "wed", "thu", "fri"]] = Field(default_factory=list)
    measure: Measure
    seed: int = Field(0, ge=0, le=2**31 - 1)
    assumptions: list[str] = Field(default_factory=list, max_length=8)


PLAN_KINDS = ("futures_study", "futures_backtest")

# ----------------------------------------------------------------------------- what the engine returns
# data_end_early: a flat time or a holding time was meant, and the bars stop more than a bar before it: an early close, or missing bars (V14)
EXIT_REASONS = ("stop", "target", "trail", "break_even", "max_minutes", "flat_at", "session_end", "daily_loss_limit", "roll", "data_end_early", "end_of_data")
ENTRY_REASONS = ("at_time", "every", "on_move", "on_break", "roll_reopen", "add")
# market_closed: the moment is in the daily halt on that date; after_flat: the trade could not be closed at its flat time any more (V14)
SKIP_REASONS = ("no_bar", "market_closed", "after_flat", "incomplete_window", "max_open_trades", "max_contracts", "max_trades_per_day", "daily_loss_limit", "risk_too_small",
                "distance_unavailable", "segment_end", "end_of_data")
LEFT_OUT = ("no_bars", "window_missing", "window_incomplete", "windows_overlap", "holiday", "spans_roll", "not_enough_history", "not_aligned", "no_bar", "market_closed",
            "distance_unavailable", "path_incomplete", "path_too_short",  # path_incomplete: the stored bars do not finish the path (review F4)
            "window_between_bars",  # the window begins or ends inside a stored bar (hourly bars from 09:30 and a window from 10:00): never measured shorter (V14)
            "already_beyond_high", "already_beyond_low")  # watched from later than the range's end, and the price was at or beyond that level then (V14)
# The features a plan may ask of the engine; engine.SUPPORTED says which exist, and the plan check refuses the others by name.
FEATURES = ("stop", "targets", "partial_exits", "trail", "break_even", "max_minutes", "flat_at", "overnight", "risk_sizing", "daily_loss_limit",
            "max_contracts", "max_open_trades", "max_trades_per_day", "on_move", "on_break", "roll_flat", "roll_reopen", "adds", "finer_bars")


class Mark(TypedDict):
    time: str     # ISO-8601 UTC, the bar's END
    low: float    # the trade's worst running result inside the bar, dollars
    high: float   # its best running result inside the bar, dollars
    close: float  # its running result at the bar's end, dollars


class Fill(TypedDict):
    time: str       # ISO-8601 UTC
    price: float    # the fill price, slippage included
    contracts: int  # positive: this many bought or sold to open or to close
    reason: str     # ENTRY_REASONS or EXIT_REASONS
    slippage: float    # dollars of this fill's slippage (already inside price)
    commission: float  # dollars


class Trade(TypedDict, total=False):
    # ---- the trade-path contract (shared with the account simulator)
    entry_time: str   # ISO-8601 UTC: the first fill
    exit_time: str    # ISO-8601 UTC: the last fill
    trade_date: str   # YYYY-MM-DD: the exchange trade date of the EXIT (the day the result counts toward)
    pnl: float        # net dollars after costs, realised at exit_time
    costs: float      # dollars of commission and slippage already inside pnl
    contracts: int    # the most contracts held at once
    mfe: float        # the most favourable running result while open (>= 0), dollars
    mae: float        # the most adverse running result while open (<= 0), dollars
    marks: list[Mark]
    # ---- what a futures trade adds
    id: int           # 1, 2, 3 ... in order of entry
    root: str
    series: str
    contract: Optional[str]  # the dated contract traded; null on a provider-rolled series
    segment: int
    side: str         # long | short
    entry_trade_date: str
    entry_price: float       # average over the entry fills, slippage included
    exit_price: float        # average over the exit fills, slippage included
    entry_reason: str
    exit_reason: str         # of the last exit fill
    fills: list[Fill]        # every fill, entries and exits, in order
    stop_price: Optional[float]     # the first stop's price
    target_prices: list[float]
    risk: Optional[float]    # dollars lost at the first stop, costs included; null without a stop
    r: Optional[float]       # pnl / risk
    gross: float             # dollars before commission, at the fill prices
    commission: float
    slippage: float
    points: float            # gross / (multiplier * contracts at entry)
    bars: int
    minutes: float
    ambiguous: bool          # a bar of this trade reached two levels whose order the bars do not establish
    linked_to: Optional[int]  # the id of the trade this one continues after a roll, or that continues this one


class Skipped(TypedDict, total=False):
    time: str        # ISO-8601 UTC: the moment an entry was due
    trade_date: str
    reason: str      # SKIP_REASONS
    detail: str


class EngineResult(TypedDict, total=False):
    convention: str            # conservative | optimistic
    trades: list[Trade]
    skipped: list[Skipped]
    skipped_counts: dict[str, int]
    entries_due: int           # trades + skipped
    ambiguous: dict[str, int]  # {"bars": .., "trades": .., "resolved_with_finer_bars": ..} (a moved stop acts from the next bar, so it is never ambiguous)
    equity: list[dict]         # one point a trade date: {"trade_date", "equity", "realised", "trades"}
    notes: list[str]
