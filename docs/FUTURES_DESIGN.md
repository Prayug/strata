# Strata Futures (V13): design

The design three engineers build against tonight (F1 data, F2 engine, F3 studies) and a fourth connects (F4 plans, tools). The shared
definitions are code: `backend/strata/futures/types.py` (`T` below). Where this document and `T` differ, `T` wins. No engineer
changes `T`: one who needs a change says so in the report and works around it locally.

Rules of the build: every module lives in `backend/strata/futures/`; nothing in it imports `strata.engine`, `strata.plan.backtest`,
`strata.plan.study` or any option structure. It may import `strata.plan.schema` (Node, Period, ZONES), `strata.plan.stats`,
`strata.plan.validate.Problem/PlanError`, `strata.data.store` (MarketStore, DatasetKey, `_atomic_parquet`, `_atomic_text`),
`strata.core.calendar` (NYSE holidays, as a label only). Shared files are changed only by the patches of section 9.

## 1. Asset classes and instrument specifications (A)
An instrument's class is decided by where its definition lives, never by guessing from a ticker:

| Class | Defined by | Stored as (market store) | Read by |
|---|---|---|---|
| etf, equity, index, volatility_index | `SymbolMeta.kind` in `symbols.json` (unchanged) | `datasets/<provider>/<SYM>/underlying/...` and `.../options/...` | the existing study and option engines |
| future | `T.InstrumentSpec` (asset_class "future") | `datasets/<provider>/<series>/futures/trade/<res>/v1` | `strata.futures` only |
| crypto (spot, for the relationship study) | `T.SPOT_SPECS` | `datasets/<provider>/<ROOT>.spot/spot/trade/<res>/v1` | `strata.futures` only |

A future is never written to `symbols.json` and never gets a `SymbolMeta` (that structure is the option side's: exercise, settlement,
option multiplier). `specs.asset_class(symbol)` answers for any name: a futures root or series id -> "future"; a spot root -> "crypto";
otherwise `MarketStore.symbol_meta(symbol).kind`. A plan's `kind` (`futures_study`, `futures_backtest`) selects the futures code; the
existing kinds `study` and `backtest` never see a futures series (their readers ask for dtype `underlying`).
Specifications: `T.BUILTIN_SPECS` (below, from the CME Group contract specifications), overlaid by the user's own in
`<market>/reference/futures/specs.json` (`T.SPECS_FILE`; a JSON object root -> the fields of `InstrumentSpec`).

| Root | Contract | Exch. | $ a point | Tick | Tick value | Micro of | Months | Listed |
|---|---|---|---|---|---|---|---|---|
| NQ | E-mini Nasdaq-100 | CME | 20 | 0.25 | 5.00 | | H M U Z | 1999-06-21 |
| MNQ | Micro E-mini Nasdaq-100 | CME | 2 | 0.25 | 0.50 | NQ (1/10) | H M U Z | 2019-05-06 |
| ES | E-mini S&P 500 | CME | 50 | 0.25 | 12.50 | | H M U Z | 1997-09-09 |
| MES | Micro E-mini S&P 500 | CME | 5 | 0.25 | 1.25 | ES (1/10) | H M U Z | 2019-05-06 |
| RTY | E-mini Russell 2000 | CME | 50 | 0.10 | 5.00 | | H M U Z | 2017-07-10 |
| M2K | Micro E-mini Russell 2000 | CME | 5 | 0.10 | 0.50 | RTY (1/10) | H M U Z | 2019-05-06 |
| YM | E-mini Dow ($5) | CBOT | 5 | 1.00 | 5.00 | | H M U Z | 2002-04-05 |
| MYM | Micro E-mini Dow | CBOT | 0.50 | 1.00 | 0.50 | YM (1/10) | H M U Z | 2019-05-06 |

All eight: US dollars, cash settled, expiration = the third Friday of the contract month, trading in the expiring contract ends at
09:30 New York time that day; calendar `cme_equity_index` (section 3). `commission_per_side` (2.25 a mini, 0.60 a micro) is an
ASSUMPTION used only when a plan names none, and the reading says so. A user adds or corrects an instrument with
`specs.save_user_spec` (tool surface tonight: the importer's `spec=` argument and the JSON file; no editor page).

A micro without bars of its own (free sources gave none for MNQ, MES, M2K) runs on its mini's bars with the micro's multiplier
(same index, same tick): `SeriesInfo.priced_from` = the mini, and every reading and result says "MNQ, priced from NQ bars: the
micro's own prices and liquidity are not stored". It is the only substitution allowed; an ETF is never read for a future.

F1 `specs.py`:
```python
def get(root: str, store=None) -> T.InstrumentSpec                      # user spec, else T.BUILTIN_SPECS, else T.SPOT_SPECS, else KeyError naming the known roots
def all_specs(store=None) -> dict[str, T.InstrumentSpec]
def save_user_spec(store, spec: T.InstrumentSpec) -> None               # validates (multiplier > 0, tick > 0, months in MONTH_CODES); store write lock; atomic
def asset_class(symbol: str, store=None) -> str                         # T.ASSET_CLASSES
def parse_series(series_id: str) -> dict                                # {"root","kind","month","year","label"}; ValueError for a name T.SERIES_ID refuses
def contract_id(root: str, year: int, month: int) -> str                # ("NQ", 2026, 12) -> "NQZ2026"
def from_two_digit(name: str, near: date) -> str                        # ("NQZ26", a date of its bars) -> "NQZ2026": the year nearest to `near"
def expiration_date(spec, year: int, month: int) -> date                # third Friday (rule "third_friday"); "none" -> ValueError
def contracts_between(spec, first: date, last: date) -> list[tuple[str, date]]   # (contract id, expiration), every listed month whose life touches the span
def front_span(spec, contract: str, rule: T.RollRule = T.RollRule()) -> tuple[date, date]   # first and last trade date as the front contract (calendar rule)
def round_to_tick(price: float, tick: float) -> float                   # nearest tick, halves away from zero; exact in decimal (no 0.1 + 0.2 drift)
```

## 2. The bar frame, the store, the quality report (B)
### 2.1 The frame every futures function takes
A polars DataFrame with exactly `T.FRAME_SCHEMA`, sorted by `ts`, `ts` unique, one series and one bar size, and beside it a
`T.SeriesInfo` (what the frame honestly is). Functions take `(frame, info, spec, ...)`.

| Column | Type | Meaning |
|---|---|---|
| ts | Datetime(us, UTC) | the bar's START |
| open high low close | Float64 | prices as traded (or as the provider gave them). NEVER adjusted |
| volume, open_interest | Float64 | contracts; null when the source has none (never 0 for unknown) |
| trade_date | Date | exchange trade date: the New York calendar date of `ts`, plus one day when the New York time is 18:00 or later |
| series | String | series id, the same in every row: `NQZ2026`, `NQ.c`, `NQ.c.<label>`, `NQ.b` (built on reading), `BTC.spot` |
| contract | String | the dated contract whose prices the row holds; null where unknown |
| segment | Int32 | prices are comparable only inside one segment; it increases at every roll (section 4) |
| adj | Float64 | back-adjustment for signals only (section 4). Where there is nothing to adjust: 0.0 (`signal_adjust` none or difference), 1.0 (ratio) |
| bar_seconds | Int32 | the same in every row; 86400 marks a daily bar |

Daily bars use the same frame: `ts` = the start of that trade date's electronic session (18:00 New York the calendar evening
before), `trade_date` is the authority, `info.daily_basis` says which hours the bar covers (`unknown` unless the source states it).
The engine and every study that looks inside a day refuse a daily frame by validation, never by a wrong answer.
What a series is (`info.kind`), and what may be done with it:

| kind | Example | contract | Rolls | Profit and loss | Back-adjusted signals |
|---|---|---|---|---|---|
| contract | `NQZ2026` | itself | none (one segment) | yes, real prices | not needed |
| built_continuous | `NQ.b` from stored dated contracts | each row's | known (Strata's rule) | yes, per segment, explicit roll | yes, exact |
| provider_continuous | `NQ.c` (a vendor's or CNBC's daily series) | null unless the source gives it | declared (a roll table came with it) or detected | inside one segment only, labelled "contract not known" | declared: yes; detected: refused |
| spot | `BTC.spot` | null | none | not traded here (studies only) | not needed |

### 2.2 On disk
`<market>/datasets/<provider>/<series_id>/futures/trade/<res>/v1/` (`spot` in place of `futures` for a spot series), the layout the
store already has (`DatasetKey(provider, series_id, T.DTYPE, T.OBS, res)`): `dataset.json` (descriptor), `data/<UTC year>.parquet`
(intraday, `T.STORED_SCHEMA`) or `data/daily.parquet` (`T.STORED_DAILY_SCHEMA`), `data/rolls.parquet` (a declared roll table,
`T.ROLL_SCHEMA`, only when the source came with one), `provenance.json`, `manifests/`, `HEAD` (the store's own commit).
`res` is a `T.BAR_SIZES` name. Providers: `cnbc`, `coinbase`, `bitstamp`, `yahoo`, `import` (a user's file; a second import of
the same series by another source uses the label form `NQ.c.<label>`), `synthetic`.

Descriptor fields beyond the store's own (license, url, synthetic, limitations, label): `root`, `asset_class`, `series_kind`,
`contract`, `expiration`, `adjustment` (`T.ADJUSTMENTS`: what the stored prices are; `unknown` unless stated), `rolls`
(`T.ROLL_KNOWLEDGE`), `daily_basis`, `bar_seconds`, `source_symbol`, `source_tz`, `source_stamp` (`start`|`end`: what the file's
stamps meant before conversion), `delayed` (text; `unknown` for CNBC).

Writing (one path for a fetch and an import): `store.write_bars` conforms to the stored schema, drops rows with a null price,
converts an end stamp to a start stamp, and then, inside `MarketStore._lock` (the store's cross-process write lock): merges into
the year file (`unique(subset="ts", keep="last")`, sorted), writes with `_atomic_parquet`, calls `MarketStore._note`, and after the
last file `MarketStore.commit(key)` and `catalog.invalidate(store)`. Nothing is filled, resampled or smoothed on the way in; a
stored price that the provider adjusted stays as given and the descriptor says `adjustment: unknown`.
Fingerprint (`info.fingerprint`, part of every result id): sha256 over, sorted, `"<dataset id>:<HEAD manifest version>"` of every
dataset the frame was read from, the specification as JSON, the roll rule and `adjust` as JSON; first 16 hex digits.

F1 `store.py`:
```python
class FuturesStore:
    def __init__(self, market: MarketStore | None = None)
    def write_bars(self, provider: str, series_id: str, res: str, df: pl.DataFrame, **descriptor) -> DatasetKey
    def write_rolls(self, key: DatasetKey, rolls: pl.DataFrame) -> None
    def series(self, root: str | None = None) -> list[dict]             # one dict a dataset: provider, series_id, root, kind, res, first, last, bars, trade_dates, contract, expiration, synthetic
    def load(self, ref: T.SeriesRef, res: str, start: date | None = None, end: date | None = None) -> tuple[pl.DataFrame, T.SeriesInfo]   # start/end are TRADE dates, included
    def load_plan(self, symbol: str, series: T.Series, bar_minutes: int, period) -> tuple[pl.DataFrame, T.SeriesInfo, T.InstrumentSpec]   # the choice below; resamples; raises LookupError with words
    def choose(self, symbol: str, series: T.Series, bar_minutes: int) -> dict   # {"provider","id","res","kind","priced_from","first","last","why"}; what load_plan would read
    def finer(self, info: T.SeriesInfo, start: date, end: date) -> tuple[pl.DataFrame, T.SeriesInfo] | None   # the finest stored bars of the same series below info.bar_seconds
    def fingerprint(self, keys: list[DatasetKey], spec, series: T.Series | None = None) -> str
def resample(frame: pl.DataFrame, info: T.SeriesInfo, bar_seconds: int) -> tuple[pl.DataFrame, T.SeriesInfo]   # only to a whole multiple; buckets aligned to the UTC hour grid, never across a trade date or a segment; a bucket with no bar is absent
def to_frame(stored: pl.DataFrame, info: T.SeriesInfo) -> pl.DataFrame   # adds trade_date, series, contract, segment, adj, bar_seconds
```
The choice when a plan names no series (written into the plan before it is read back, so the reading states it): (1) the stored
dated contracts of the root, built by the plan's `roll` rule, when two or more cover the period; (2) else the single stored series
(dated or continuous) with the most trade dates at the plan's bar size, a stored size before a resampled one, `import` before any
other provider on a tie; (3) for a micro with nothing stored, the same for its mini (`priced_from`); (4) else `LookupError`. For a
dated contract and no `period.start`, the period starts at `info.front_from`. A plan that names `series.provider` without an id
(fix round 4) has every step restricted to that provider's series, and is refused in words (naming what other providers hold) when
it has none; before, the provider was honoured only beside an id. The page import of a continuous file stores it as
`<root>.c.import` unless a label is given, so it never shares an id with a provider's `<root>.c`.

Data sources, as built: the CNBC-derived bars are a sample collected once on 2026-12-11 and copied in from files; Strata never
fetches them. Micro contracts are priced from their mini's bars where the micro has none of its own stored. Deep (multi-year)
history is the owner's own purchase, imported from files.

F1 `providers.py` (in the style of `strata/data/providers/`, honours `STRATA_OFFLINE`; not wired into shared files):
```python
class CnbcFutures:  # source of the scout's files (collected once on 2026-12-11); fetch and ingest are disabled: CNBC's terms forbid automated collection
    def fetch(self, root: str, res: str, start: date, end: date) -> list[tuple[str, pl.DataFrame, dict]]   # (series_id, bars, descriptor): intraday -> the dated contract it names, 1d -> "<ROOT>.c"
    def ingest(self, store: FuturesStore, root: str, res: str, start: date, end: date) -> list[DatasetKey]
class CoinbaseSpot:  # BTC.spot
    def fetch(...), def ingest(...)                                       # same shapes
def ingest_scout_files(store: FuturesStore, folder: Path) -> list[DatasetKey]   # the Parquet files in $S/futures_raw (ts, open, high, low, close, volume, symbol, interval, provider)
```
F1 `importers.py`:
```python
def import_file(store: FuturesStore, path: str, root: str, kind: str, res: str | None = None, contract: str | None = None, tz: str = "UTC", stamp: str = "start",
                columns: dict | None = None, adjustment: str = "unknown", rolls_path: str | None = None, label: str | None = None, spec: T.InstrumentSpec | None = None) -> dict
# kind: T.SERIES_KINDS except built_continuous. Reads CSV (header; one timestamp column, or separate date and time columns in `tz`) and Parquet;
# recognises common names (Date/Time/Timestamp/Open/High/Low/Close/Last/Volume/Vol/OpenInterest); infers `res` from the commonest gap when not given.
# Returns {"dataset": id, "bars": n, "first", "last", "quality": quality.report(...)}; refuses (ValueError, in words) a file whose kind it cannot honour.
```
`table.py` (V14) reads the file as its program wrote it: `read` (comma, semicolon, tab or bar between the columns, UTF-16; a file without
a line of column names is refused), `numbers` (a decimal comma or a comma for thousands, decided for all prices together) and `times`.
A time that carries its own clock keeps it: Unix seconds, milliseconds, microseconds and nanoseconds, `Z` or an offset, a Parquet
column with a zone. Only a time without a clock is read on `tz`. A year of two digits is one of this century up to 69 and of the last
from 70. A date such as 03/04/2026 is read in the order in which the file's days follow one another without holes, Saturdays or dates to
come, and which order was taken is said. A daily bar keeps the date the file writes.

### 2.3 The data-quality report (F1 `quality.py`)
`def report(frame, info, spec) -> dict` and `def report_dataset(store, key) -> dict`. Counts, never repairs:
`bars`, `first`, `last`, `trade_dates`, `bars_per_trade_date` (median, min, max), `duplicates_dropped` (import only), `null_prices`,
`bad_bars` (high < low, open or close outside the range, a price <= 0), `off_tick` (prices not on the tick grid; share),
`in_break` (bars starting 17:00-18:00 New York), `outside_week` (Friday 17:00 to Sunday 18:00), `weekdays_without_bars`
(each labelled `nyse_holiday` or `unexplained`), `short_sessions` (date, last bar's end in New York time: early closes),
`gaps_inside_sessions` (runs of missing bars longer than 5 bars, with the largest), `zero_volume_share`, `volume_null`,
`flat_runs` (20 or more identical bars), `timezone_check` (`ok`, `words`: judged by where the bars stop and start again, which is 17:00 and
18:00 New York; `ok` true only when they do, false with the hours the file is early or late, null when the bars cannot tell. The hour with
the most volume is only a sign of a wrong clock, never of a right one), `back_month_share` (trade dates before `front_from`), `rolls` (the roll
table of section 4 with `how`, `gap`, `confidence`), `warnings` (sentences), `usable_for` (sentences: which bar sizes and periods).

## 3. Calendar and sessions (C)
Calendar `cme_equity_index`: trading from Sunday 18:00 to Friday 17:00 New York time, a break 17:00-18:00 every day, no bar starts
in the break. The trade date of a bar is the New York date of its start, plus one day from 18:00 (`T.TRADE_DATE_ROLLOVER`): Sunday
18:00 belongs to Monday. Calendar `always` (spot): no break, the same trade-date rule so that sessions line up with the futures.

Holidays and early closes are in no file: they are read from the data. `sessions.session_table(frame)` gives every trade date with
bars its first and last bar and a `status`: `full` (the last bar ends within `T.WINDOW_EDGE_MINUTES` of 17:00) or `short` (earlier: an
early close or a halt); weekdays with no bars are `closed`, each with `nyse_holiday` (from `strata.core.calendar`, a label only). A
window that a short or closed day does not hold is left out and counted (`window_missing`, `window_incomplete`), never assumed.
Consequence, stated in results: a day the source simply lacks looks like a holiday; the quality report lists both.

Zones: New York has daylight saving (second Sunday of March to first Sunday of November), London has it on other dates (last
Sunday of March to last Sunday of October), Tokyo has none. All three changes fall while the market is closed, so inside any one
trade date every zone's offset is constant. A moment (`T.Moment`: clock + IANA zone) is resolved for trade date D as the one
instant with that local clock time inside [18:00 New York on the calendar day before D, 18:00 New York on D). A window is
[start, end) and a bar belongs to it when it starts at or after the start and ends at or before the end.
Named sessions (`T.SESSION_DEFS`; a plan may replace one end, or give both moments with zones for a window of its own):

| Name | Definition, in its own zone | New York time, both on winter or both on summer time | New York time when the US is on summer time and Britain is not (about 3 weeks in March, 1 week Oct/Nov) |
|---|---|---|---|
| asia | 09:00-15:00 Asia/Tokyo | 19:00-01:00 (EST), 20:00-02:00 (EDT), beginning the evening BEFORE the trade date | same as EDT |
| london | 08:00-13:00 Europe/London | 03:00-08:00 | 04:00-09:00 |
| ny_morning | 09:30-12:00 America/New_York | 09:30-12:00 | same |
| ny_afternoon | 12:00-16:00 America/New_York | 12:00-16:00 | same |
| rth | 09:30-16:00 America/New_York | 09:30-16:00 | same |
| eth | 18:00 (evening before) - 17:00 America/New_York | the whole electronic session, 23 hours | same |

`london` ends at 13:00 London time on purpose: it never reaches 09:30 New York, so London and New York windows never overlap (the
London exchange's whole day is written out: start 08:00, end 16:30, zone Europe/London). A reading prints a window's clock times and zone.
A window on a trade date is `ok` when its first bar starts within 5 minutes of its start, its last bar ends within
the same of its end (whatever the bar size; before V14 within one bar), and it holds at least 80% of the bars its length allows (`T.WINDOW_*`); else `window_incomplete`; no bar at
all: `window_missing`; the bars span two segments: `spans_roll`; a bar lies across its start or end (hourly bars from 09:30, a window
from 10:00): `window_between_bars` (V14). A time at which no bar can start or end is refused when the plan is checked: the clock
decides (09:30 on 60-minute bars), or the stored bars when they start off it (`store.begins`, `feasible.between_bars`). So is a window
longer than the stored day, whose first or last bar is missing on most dates (`feasible.beyond_bars`); on fewer, those dates are left out.

F1 `sessions.py` (write this file FIRST; F2 and F3 import it):
```python
def trade_date_expr(col: str = "ts") -> pl.Expr                         # the rule above, as a polars expression
def trade_date_of(ts: datetime) -> date
def day_span(d: date) -> tuple[datetime, datetime]                      # UTC: [18:00 New York the calendar day before d, 18:00 New York on d)
def session_span(d: date, calendar: str = "cme_equity_index") -> tuple[datetime, datetime]   # UTC: [18:00 the evening before, 17:00); "always": day_span
def resolve(moment: T.Moment, d: date) -> datetime                      # UTC instant of that clock in its zone inside day_span(d)
def window_moments(window: T.Window) -> tuple[T.Moment, T.Moment]       # a named session's two moments, with any replaced end
def window_bounds(window: T.Window, d: date) -> tuple[datetime, datetime] | None   # UTC [start, end); None when the end is not after the start on that date
def window_text(window: T.Window) -> str                                # "the London session (08:00 to 13:00 London time)"; "from 06:30 Los Angeles time to 16:00 New York time"
def moment_text(moment: T.Moment) -> str                                # "06:30 Los Angeles time"
def on_grid(moment: T.Moment, bar_seconds: int) -> bool                 # the clock is a whole number of bars after the hour grid the bars use
def session_table(frame: pl.DataFrame) -> pl.DataFrame                  # trade_date, first_ts, last_ts, bars, status (full|short|closed), nyse_holiday, i0, i1 (row range)
def window_table(frame: pl.DataFrame, window: T.Window) -> pl.DataFrame # trade_date, start, end (UTC), i0, i1 (rows [i0, i1)), bars, expected, status (ok|window_missing|window_incomplete|spans_roll), segment
def trade_dates(frame: pl.DataFrame, period=None, weekdays: list[str] | None = None) -> list[date]
```
The two reference implementations (F2, F3) do NOT call `resolve` or `window_table`: they work the clock times out themselves with
`zoneinfo`, row by row. That is the independent check of this section.

## 4. Continuous series and rolls (D)
Three rules that no module may break:
1. Prices are compared, differenced or held ONLY inside one `segment`. No trade, path, move, range, level or indicator spans a
   segment boundary. Crossing one is counted (`spans_roll`, `segment_end`) and left out.
2. Profit and loss is always (exit fill - entry fill) of the rows' own `open/high/low/close`, both fills inside one segment. `adj`
   never enters a fill, a stop distance in dollars, or a mark.
3. A signal that looks back over a boundary (a multi-day average range, a level from an earlier day) reads `signal price`
   = price + adj (`difference`) or price * adj (`ratio`), and only when `info.signal_adjust` is not `none`; else it is
   `not_enough_history` until enough bars of the current segment exist.

Building (`kind` built_continuous, id `<ROOT>.b`, rolls `known`), from stored dated contracts at one bar size:
- `calendar` rule (default, `days` 8: the Thursday of the week before the third Friday): the new contract is read from the first
  bar of the trade date `expiration - days`, or of the next trade date with bars when that one has none. `volume` rule: from the trade date after the first on which the next contract's
  volume exceeded the front one's; never back; at the latest the trade date before expiration.
- A roll always falls at the start of a trade date (the 18:00 bar). `segment` increases there; `contract` names each row's contract.
- The roll table (`T.ROLL_SCHEMA`): `from_price`, `to_price` = both contracts' close at the last bar both have before the roll;
  `gap` = to - from, `ratio` = to / from, `how` = known.
- Back-adjustment: `difference`: adj(row) = sum of `gap` of every roll after the row; `ratio`: product of `ratio` of every roll
  after the row. The newest segment is unadjusted (0.0 / 1.0). A contract missing between two stored ones ends the series there:
  two series are not joined across a hole.

A roll inside an open position (engine, `plan.roll`): `flat` (default): the position is closed at the close of the old segment's
last bar (exit reason `roll`), with costs. `reopen`: the same, and a new trade of the same side and size is opened at the open of
the new segment's first bar, with costs; the two trades name each other in `linked_to`. With `exits.overnight` false (default) no
position reaches a roll at all. There is no third option: nothing is ever priced across a roll.

A provider-rolled series (`provider_continuous`): the roll dates are not known, the gaps are real prices of two different
contracts. `continuous.locate_rolls` looks, for every quarterly expiration in the frame, at the trade dates of the
`T.ROLL_WINDOW_DAYS` (12) calendar days before it through the expiration date:
- intraday bars: the gap at each daily break (first open of a trade date minus the last close before it), measured against the usual
  gap of its own kind before the window: a night against the median of the last 20 nights, a weekend or holiday against that of the last
  8. It is the roll when it is at least `T.ROLL_CONFIDENCE` (5) times the usual one AND stands alone, `T.ROLL_ALONE` (3) times as far out
  as the next one, itself under 5: `how` detected, `segment` increases at that trade date's first bar. (Until V14's second round the
  largest gap of the window was taken, so an ordinary weekend could pass for the roll and the true one was paid as a night's profit.)
- otherwise (no gap or more than one stands out, or the bars are daily, where a roll gap cannot be told from a day's move): `how` unlocated, and
  `segment` increases at EVERY trade date of the window, so nothing in that window is carried from one day to the next.
- a window without any bar, and with bars on both sides of it: a new segment after it, `how` unlocated (V14; before, the difference between
  the two contracts was paid to a trade held across it).
- a roll table that came with a file (`data/rolls.parquet`, `T.DECLARED_SCHEMA`) speaks for the trade dates of that file and of its own rows
  (`covers_from`, `covers_to`): its rolls are `how` declared, and no other is looked for between two of those dates or around an expiration it
  names a roll for. Outside them everything above holds. A later table takes the place of an earlier one on its own dates only
  (`store.write_rolls`; V14; before, it replaced it, and one table ruled the bars of every later file). The series is `declared` when a table
  names every roll there is, else `detected`.
What follows from rule 1 without further code: a roll-day jump is never a move, a break of a level, an overnight gain or a gap
signal. Results on such a series carry the notes: the contract is not known; how many changes were found only by the size of a price
jump and around how many expirations none stood out (`continuous.how_found`, also a caution at the top of the result); back-
adjusted signals are refused (`series.adjust` other than `none` is a validation problem unless the rolls are known or declared);
`roll: "reopen"` is allowed only at a detected or declared roll. Daily provider series: studies of whole days only, and every roll
window's days are left out of anything that compares two days (`spans_roll`), with the count.

F1 `continuous.py`:
```python
def build(contracts: list[tuple[pl.DataFrame, T.SeriesInfo]], spec, rule: T.RollRule = T.RollRule(), adjust: str = "none") -> tuple[pl.DataFrame, T.SeriesInfo, pl.DataFrame]   # frame, info, rolls
def locate_rolls(frame: pl.DataFrame, info: T.SeriesInfo, spec, declared: pl.DataFrame | None = None) -> tuple[pl.DataFrame, pl.DataFrame]   # frame with `segment` set, rolls (T.ROLL_SCHEMA)
def signal_prices(frame: pl.DataFrame, info: T.SeriesInfo) -> pl.DataFrame   # sopen, shigh, slow, sclose added (equal to the prices when signal_adjust is none)
def roll_windows(spec, first: date, last: date) -> list[tuple[date, date, date]]   # (window start, window end, expiration)
```
`FuturesStore.load` returns a frame on which `locate_rolls` (provider series) has already run; `load_plan` builds when asked.

## 5. The execution engine (E) and the trade-path contract (H)
Inputs: `frame, info, spec`, the typed strategy = `T.FuturesBacktest` (the engine reads `entry, direction, seed, exits, adds, size,
account, costs, roll, finer_bars`, never `symbol/series/period`: the caller has loaded the frame for them), a `convention`, and
optionally `finer = (frame, info)` of the same series at a smaller bar size. The engine never opens a store.

F2 `engine.py` (vectorised where it pays, its own author) and `engine_ref.py` (plain loops over `frame.iter_rows(named=True)`, clock
times worked out with `zoneinfo`, no import from `engine.py` or `sessions.py`):
```python
SUPPORTED: frozenset[str]                                               # the T.FEATURES this build executes
def features_of(plan: T.FuturesBacktest) -> set[str]
def refusals(plan: T.FuturesBacktest, info: T.SeriesInfo, spec) -> list[dict]   # [{"path", "message"}]: a feature not in SUPPORTED, a daily frame, a window off the bar grid, risk sizing without a stop, fractions over 1, reopen on an unlocated roll
def simulate(frame, info, spec, plan, convention: str = "conservative", finer=None) -> T.EngineResult       # engine.simulate and engine_ref.simulate: same signature
def compare(a: T.EngineResult, b: T.EngineResult) -> dict              # {"agree": bool, "differences": [{"trade": id, "field", "first", "second"}], "differences_total": n, "trades": n}
def summarise(result: T.EngineResult, plan, spec) -> dict              # the figures below
def run(frame, info, spec, plan, finer=None) -> dict
# run = both conventions on both implementations (four simulations) ->
# {"status": "confirmed"|"withheld", "conservative": EngineResult, "optimistic": EngineResult, "figures": summarise(conservative) + bounds,
#  "check": {"agree", "method", "differences"[:12], "differences_total", "trades_compared"}, "seconds": {"engine", "reference"}}
```
`compare` holds two results equal when, trade for trade in entry order: `entry_time, exit_time, trade_date, side, contracts, contract,
segment, entry_reason, exit_reason` and every fill's `time, contracts, reason` are identical; every price is equal to 1e-9; `pnl,
costs, gross, commission, slippage, mfe, mae, risk` to 0.005; marks equal in number and to 0.005; `skipped` identical (time, reason);
`ambiguous` identical. Anything else is a difference and the result is `withheld` with no figures (values under `unconfirmed`).

Conventions (both implementations follow these words; they are the specification):
1. Time. A decision uses only bars that have ENDED. `at_time` and `every` are known beforehand: the fill is the OPEN of the first bar
   starting in [moment, moment + 5 minutes); none: skipped `no_bar`. A bar made here from smaller ones counts by the start of the first of
   them (the frame's column `opens`, there only when one of its bars begins 5 minutes late or more), also for the fill of a signal and for adds. `on_move` and `on_break` are seen at a bar's
   close and filled at the NEXT bar's open (same trade date, same segment; else skipped `segment_end`). `on_move`: |close - close
   `within_minutes` earlier| >= move, both bars in the window; once filled, the next signal needs a bar where the condition was false.
2. Side. long, short as written; `alternate`: long first, then the opposite of the last entry; `follow`/`fade`: with or against the
   move or break; `random`: long when `hashlib.sha256(f"{seed}|{entry_time}".encode()).digest()[0] % 2 == 0`, else short, with
   `entry_time` in `T.ISO_FORMAT`. (No random-number generator: the draw depends on the seed and the moment alone.)
3. Distances become points once, at the entry: points as given; ticks * tick; percent of the entry bar's open; atr * the mean true
   range of the `atr_bars` bars before the entry bar (`atr_of` day: of the trade dates before; true range uses the previous close only
   inside one segment); then rounded to the nearest tick, at least one tick. ATR without enough bars: skipped `distance_unavailable`.
4. Fills. Market fills (entries, time exits, loss-limit exits, roll exits): the price plus `slippage_ticks` against the trade. Stop:
   triggered when the bar's low <= stop (long; high >= stop short); filled at the stop, or at the bar's open when the bar opens
   beyond it, with `slippage_ticks` against the trade. Target (limit): filled when high >= target (long); at the target, or at the
   open when the bar opens beyond it, with `slippage_ticks_target` against the trade. Every fill price is on the tick grid. The
   entry bar counts: a stop or target can fill in the bar that opened the trade.
5. Size. `contracts` as given. `risk_dollars` R: floor(R / (stop points * multiplier + slippage_ticks * tick value +
   2 * commission)); 0: skipped `risk_too_small`. (Corrected after the review, F8: the stop is placed from the entry price that already
   includes the entry's slippage, so a contract's risk is exactly what a full stop costs: the distance, one stop fill's slippage and two
   commissions; it was counting the entry's slippage twice.) `risk_percent`: R = that share of equity (starting equity + realised) at the entry.
6. Moving stops change at a bar's CLOSE and act from the next bar: `trail`: stop = best price since entry (bar highs for a long,
   through that bar) - distance, never loosened, from the bar after `after` was reached; `break_even`: once a bar's high has reached
   entry + after, stop = entry + offset. So a moved stop is never hit in the bar that moved it, and that order is not a guess.
7. One bar, several levels. A level the bar's open is already past fills first, at the open: that order is known. For the levels
   the bar reaches after its open: `conservative`: the stop fills first, on everything still open; no target
   fills in that bar. `optimistic`: every target the bar reaches fills first, then the stop on what is left if the bar reaches it.
   The trade is `ambiguous` and counted. With `finer` bars for that bar the same rules are applied to them in order; what they settle
   is counted `resolved_with_finer_bars` and is then the same under both conventions. They are read only when together they are that bar:
   the highest high and the lowest low of those stored inside it are its own, to the tick (V14; before, a 1-minute file of adjusted prices
   beside 5-minute bars as traded filled a 20-point target 750 points away). Otherwise the bar stays open and is counted `finer_differ`.
8. Partial exits: target i closes round(fraction_i * entry contracts) (at least 1, never more than what is open); the stop, trail and
   time exits close what is left. `adds`: at the open of the bar after the condition, part of the same trade (a fill with reason `add`);
   stops stay where they are; `entry_price` becomes the average.
9. Time exits, at the CLOSE of the last bar that ends at or before the moment: `max_minutes`, `flat_at`, the trade date's last bar
   when `overnight` is false (`session_end`), the segment's last bar (`roll`), the frame's last bar (`end_of_data`, flagged).
   A time exit (`max_minutes`, `flat_at`, `session_end`) whose bar is the frame's last bar and whose moment (the limit, the flat time,
   17:00 New York on the trade date) is more than one bar after that bar's end is named `end_of_data`: the bars stop there (an unfinished
   last session), so the plan's exit did not happen (review F4). Records made before this rule are never rewritten: their pages and
   the assistant's view rename such a last exit `end_of_data` (`web._cut_by_data_end`), with the flat time taken as the engine takes
   it: the flat moment of the exit's trade date (the record's `trade_date`), or without it the first weekday trade date from the
   entry's whose flat moment leaves room for the entry bar; never the flat time on the exit's calendar day (review 2, R2-5).
10. Account. `max_open_trades` and `max_contracts`: an entry that would pass them is skipped by that name. `max_trades_per_day`: by
    entry trade date. `daily_loss_limit` L: at each bar's close, when the trade date's realised result plus the open result at that
    close <= -L, everything is closed at that close (`daily_loss_limit`) and entries are skipped until the next trade date. Each trade
    counts what it made or lost DURING the trade date: its running result (rule 12, at a close, or its final `pnl` once closed) minus
    its running result at the close of the last bar before the trade date's first bar when it was opened on an earlier trade date
    (zero when opened on this one) (review F1: a carried trade was counted from its entry, so earlier dates' open profit hid a loss). (A limit
    passed and recovered inside one bar is not seen here; the account simulator works on the marks and gives bounds.)
11. Money. gross = sum over exit fills of (exit - entry average) * side * multiplier * contracts; commission = per side * contracts
    for every fill; slippage dollars = ticks * tick value * contracts for every fill (already inside the prices); `pnl` = gross -
    commission; `costs` = commission + slippage. Commission left out of the plan: the specification's assumption, said in the reading.
12. Running result ("unrealised dollars" of the contract) = realised on the part closed + the open part at a price, minus commission
    paid so far. A mark for every bar the trade was open in: `low` = the running result with every contract open at the bar's start
    valued at the bar's worst price for the trade, `high` = at its best, where a contract is never valued beyond the price it was
    filled at in that bar, nor beyond a stop or target standing at the bar's start; `close` = at the bar's close, or the final `pnl`
    in the bar where the trade ends. `mae` = min(0, lowest `low`). `mfe` = the largest of 0, the `high` of every bar before the exit
    bar, the exit bar's `high` when the trade's last exit was at that bar's close (a time exit or the daily loss limit: it was open for
    the whole bar), and the final `pnl`; `mfe_upper` = max(0, highest `high` including the exit bar), whose best price may come after a
    stop or target filled inside it (review F5). The exit bar's mark is unchanged and is still an upper bound.

THE TRADE-PATH CONTRACT (fixed; every trade of `T.Trade` carries these keys with these meanings; plain JSON-able dicts):
```
trade = { "entry_time": ISO-8601 UTC, "exit_time": ISO-8601 UTC, "trade_date": "YYYY-MM-DD" (the trading day the trade counts toward for daily rules; for futures the exchange trade date),
          "pnl": net dollars after costs, realised at exit_time, "costs": dollars already inside pnl, "contracts": size (number),
          "mfe": most favourable unrealised dollars while open (>= 0) or null, "mae": most adverse unrealised dollars (<= 0) or null,
          "marks": optional list, one per bar while the trade was open: { "time": ISO UTC bar end, "low": worst unrealised dollars inside the bar, "high": best unrealised dollars inside the bar, "close": unrealised dollars at the bar's end } }
The order of low and high inside one bar is unknown. Three levels of detail exist (marks; mae/mfe only; exit only) and a rule that cannot be decided at the level given must say so or give bounds, never guess.
```
The engine always emits the first level (marks). `trade_date` is the exchange trade date of the EXIT (where the result is realised);
`entry_trade_date` is beside it. `contracts` is the most held at once. Times are `T.ISO_FORMAT`. Futures trades add the fields of `T.Trade` (id, root, series, contract, segment,
side, prices, reasons, fills, stop and target prices, risk, r, gross, commission, slippage, points, bars, minutes, ambiguous,
linked_to, mfe_upper). `T.Skipped` and `T.EngineResult` are the other two outputs; `entries_due` = trades + skipped always.
`summarise` figures: `trades, winners, losers, win_rate_percent, net_pnl, gross_pnl` (after slippage, which is inside the prices),
`gross_pnl_before_slippage` (= net_pnl + total_costs), `total_costs, commission, slippage, average_trade,
average_winner, average_loser, profit_factor, average_r, max_drawdown_dollars` (closed-trade equity), `largest_winner, largest_loser,
average_minutes, long_trades, short_trades, by_exit_reason, by_weekday, by_year, entries_due, skipped, ambiguous_trades,
resolved_with_finer_bars`, and from the optimistic run `net_pnl_optimistic, win_rate_percent_optimistic`. The headline is the
conservative figure with the optimistic beside it whenever `ambiguous_trades` > 0.

Build order for F2 (what is not reached is left out of `SUPPORTED` and refused by name): long/short and the four entries; contracts
and risk sizing; stop and one target in the four units; time exits and `overnight`; daily loss limit, the three maxima; the two
conventions and marks; then trail, break-even, several targets, finer bars, adds, roll reopen.

## 6. Path and session studies (F)
F3 `studies.py` (polars/numpy) and `studies_ref.py` (plain loops, own clock arithmetic, no import from `studies.py` or `sessions.py`):
```python
def calculate(frame, info, spec, plan: T.FuturesStudy, other=None) -> dict   # studies.calculate and studies_ref.calculate: same signature; other = (frame, info, spec) of `relationship.other`, loaded by F4's run.job at the same bar size (a study never opens a store)
def compare(a: dict, b: dict) -> dict                                   # {"agree", "differences": [...], "differences_total"}: counts identical, rows identical in key and to 1e-9 in value
def exact_ranges(rows: list[dict], plan) -> dict                        # figure -> the exact 95% range of a share (Clopper-Pearson; the cases of one day count for as many as the spread between the days allows). In BOTH calculations, each its own way (a beta quantile; binomial sums and halving), and compared
def interval(rows: list[dict], figure: str, plan) -> list[float] | None # T.INTERVAL; the redrawn dates are computed ONCE, after the two calculations agree, from the agreed rows; a share's range is never narrower than its exact one
# HEADLINE_INTERVALS (fix 4): first_passage of side "both" also gives target_first_percent:long and :short; sessions gives
# mean_range_points:<window> first, then mean_up_points and mean_change_points
def run(frame, info, spec, plan, other=None) -> dict                    # {"status", "result": a, "intervals": {...}, "check": {...}, "seconds": {...}}; withheld when they differ
```
Every `calculate` returns the same envelope:
`{"type", "trade_dates": {"in_period": n, "used": n}, "left_out": {reason: n}, "left_out_examples": {reason: [up to 5 dates]},
"rows": [...], "figures": {...}, "baseline": {...} | None, "exact_ranges": {...}, "notes": [...]}` with reasons from `T.LEFT_OUT`. Rule 1 of section 4
holds everywhere: a path or window that reaches a segment end is `spans_roll`. No study includes costs; the words say so.

| Measure (`T`) | Answers | One row is | Figures |
|---|---|---|---|
| `first_passage` | "+50 before -25?", 1:1 against 1:2, random control | an entry moment and side: `time, trade_date, side, entry, outcome` (target, stop, both_in_one_bar, neither), `minutes` | per side and pooled: `entries, target_first, stop_first, both_in_one_bar, neither`; `target_first_percent` (of the entries that reached target or stop) with `_low`/`_high` bounds (both-in-one-bar counted as stop / as target); `median_minutes_to_target`, `..._to_stop`; `break_even_percent` = stop / (stop + target), the target-first share at which target and stop break even; `baseline.break_even_percent` the same as a driftless path's share, given only under the rule below |
| `excursion` | "largest favourable excursion by entry time" | an entry moment: `up_points, down_points, end_points, minutes` | mean, median, 75th, 90th percentile of up and down; share ending above the entry |
| `time_to_move` | "how long to move 20, 50, 100 points" | an entry moment and move: `minutes` or censored | per move: `reached_percent`, `median_minutes`, quartiles among those reached, `censored` (horizon or session ended first: said, never dropped) |
| `sessions` | session against session, MFE and MAE by session | a trade date and window: `open, close, high, low, change_points, change_percent, range_points, up_points, down_points, volume` | per window: `dates`, mean and median of each, `up_days_percent`, share of the trade date's range and volume; `ranked_by_mean_range_points` (the size of a session, which the headline leads with and gives an interval for) and `ranked_by_mean_up_points` |
| `session_conditional` | "after London rises strongly, New York?" | a trade date: `given_change`, `threshold`, `qualifies`, `then_change_points/percent`, `then_range`, `then_up` | qualifying dates: `dates, then_up_percent, then_mean_change, then_median_change, then_mean_range`; `baseline`: the same over every date with both windows; the difference with `strata.plan.stats` |
| `level_break` | "Asia high taken: reversal or continuation", "Asia low before another 50 up" | a trade date and side: `level, other_level, broken, break_time, outcome` (continuation, reversal, both_in_one_bar, undecided_in_break_bar, neither), `minutes` | `dates, broken, broken_percent`; of the broken: `continuation_first, reversal_first, both_in_one_bar, undecided_in_break_bar, neither`, percents of the decided (continuation + reversal) with bounds that count both_in_one_bar and undecided_in_break_bar as the one, then the other; `closed_back_inside_percent` (the watch window's last close back inside the level) |
| `opening_range` | "both sides of the opening range" | a trade date: `high, low, range_points, up_break_time, down_break_time, first, close_vs_range` | `dates, neither, only_high, only_low, both, both_percent, first_high_percent`; median minutes between the two breaks |
| `time_profile` | "best windows for mean-reversion research" | a trade date and bucket: `bucket` (its position in the window), `start` (New York clock), `start_window_zone` | per position in the window (review F6: never by New York clock, which moves at a clock change): `bucket`, `start` (its clock in the window's zone, e.g. "09:00 Europe/London"), `start_new_york` (every New York clock it had), `dates, mean_abs_change, mean_range, mean_volume, next_bucket_correlation, reversal_percent`, ranked by `next_bucket_correlation` (most negative first); a note that 20 or more buckets were looked at and the best of many is not a finding |
| `relationship` | NQ and BTC, NQ and ES | a pair of bars with the same start: both changes (percent) | `bars_aligned, bars_only_first, bars_only_second` (left out as `not_aligned`, never filled), `correlation`, `beta` (change of the first for 1% of the other), the same at each lag both ways, by window, and the minimum, median and maximum over runs of `rolling_dates` trade dates |

Definitions F3 fixes in code and words: an entry moment's price is the OPEN of its bar (rule 1 of section 5 for which bar); a level is
reached when a bar's high >= it (or low <= it); the entry bar counts; target and stop both inside one bar: `both_in_one_bar`, counted
apart and carried as bounds, never assigned. `level_break` alone reads `finer` bars, by rule 7 of section 5: only where together they
are the bar (`finer_bars_differ` counts the open bars where they are not). `level_break`: the level is the high (low)
of window `of`, complete on that date; "broken" = the first bar of `watch` whose high > the level (low < it). When `watch` begins
later than `of` ended, a level that its first open is at or beyond was passed before anybody watched: that is no break and no chance of
one, so that date gives no row for that end and is counted as `already_beyond_high` / `already_beyond_low` (V14; before, the price
standing 30 points beyond was a break that "went 20 further" at once). When `watch` begins where `of` ends nothing is missed, and a gap
beyond the level is a break. From the break bar,
`continuation` = level + distance (high side) and the reversal level = `opposite_extreme` (the window's low), `midpoint`, or
level - `reversal`. The break bar (review F2): if it opened beyond the level the break was at its open and the race starts at that
bar as for any path; otherwise its extreme on the other side may have come before the break, so if that extreme reaches the reversal
level the outcome is `undecided_in_break_bar`, else if its extreme beyond the level reaches the continuation level the outcome is
`continuation` (in that bar), else the race starts at the next bar. The driftless baseline (`first_passage`: stop / (stop + target);
`level_break`: reversal distance / both distances) is the share of DECIDED paths only when every path is decided, so it is given only
when at most 2% of the paths (entries, or broken dates) reached neither level, and is otherwise null with the reason in its words
(review F3). The page compares a share with it ("more often than chance") only when the paths left open inside one bar could not turn
the answer round, whichever way they went; otherwise it says how many are open and draws no line (`words._against`). An entry path (`first_passage`, `excursion`, `time_to_move`) that holds the frame's last bar, when its horizon end, at
the latest 17:00 New York on its trade date, is more than one bar after that bar's end, is left out as `path_incomplete`: the stored
bars stop before its horizon (an unfinished last session), so how it ended is not known (review F4). Since V14 a path on an earlier
date whose bars stop early (no last bar within five minutes of its end, or a fifth of it) is left out in the same way, except a
`first_passage` that had reached a level by then, whose outcome is known. `session_conditional`: `given` must end at or before `then` starts on every date (else that date is
`windows_overlap`; a plan where that is so on most dates is refused, as is a `level_break` whose `watch` starts before `of` has ended); `sigma`: the given window's change over the standard deviation of its change on the 60 trade dates before
(fewer than 20: `not_enough_history`). `opening_range`: breaks counted from the range's end until `until`. `relationship`: both
frames at the same bar size, joined on `ts`; changes are close-to-close of consecutive ALIGNED bars inside one segment and one
trade date of each instrument; BTC bars outside the future's hours are counted as `bars_only_second`.

F3 does NOT build these as study families; they are backtests, compared (section 7), and F3's part of them is `first_passage` and
`excursion` with `every` entries and `side: "random"`: one trade every hour (`every`), random-direction entries as a
control (`direction: "random"`, and beside any strategy the same plan with `random`), fixed against volatility-scaled stops,
1:1 against 1:2 with costs, and NQ against ES or MNQ at equal dollar risk (`size.risk_dollars` the same in each plan; the result
shows each one's contracts, dollars a trade risked and the share of entries skipped as `risk_too_small`).

## 7. Plans, results, tools (G)
Two plan kinds, `T.FuturesStudy` (`"kind": "futures_study"`) and `T.FuturesBacktest` (`"kind": "futures_backtest"`), validated by
pydantic (unknown fields refused), then by F4's checks, then rendered to one reading sentence. Examples the guide must carry:
```json
{"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}},
 "direction": "random", "seed": 1, "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}
{"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"},
 "target": 50, "stop": 25, "side": "both", "horizon": {"until": "16:00"}}}
{"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "level_break", "of": "asia", "side": "high",
 "watch": {"start": {"clock": "15:00", "zone": "Asia/Tokyo"}, "end": "16:00"}, "continuation": 50, "reversal_to": "opposite_extreme"}}
```
Reading of the first (its dates are an illustration): "NQ (E-mini Nasdaq-100, contract NQZ2026 from CNBC, 5-minute bars, 2026-09-10 to 2026-12-10): every trade
date at 06:30 Los Angeles time, long or short by a seeded draw (seed 1), 1 contract at the bar's open; stop 20 points, target 40
points, else closed at 16:00 New York time; 1 tick of slippage on market and stop fills, $2.25 a contract a side (Strata's
assumption); a bar that reaches both stop and target counts as the stop (the other order is shown beside it)."
F4 files and functions:
```python
# plan.py
def parse(plan: dict, store) -> T.FuturesStudy | T.FuturesBacktest      # upper-cases symbol, fills period {"last": ...} and the series choice (FuturesStore.choose), validates, checks; raises strata.plan.validate.PlanError(problems)
def problems(node, store) -> list[Problem]                              # scope (root known, bars stored at that size, period overlaps), windows on the grid, engine.refusals, adjust/reopen rules of section 4, measure rules of section 6
# render.py
def sentence(node, info: T.SeriesInfo, spec) -> str ; def parts(node, info, spec) -> list[dict] ; def conventions(node, info, spec) -> list[str]
# run.py  (runs in the worker process; reads the store, never writes it)
def job(payload: dict, store) -> dict                                   # {"plan": plan JSON} -> the record below
def headline(record: dict) -> str ; def notes(record: dict, info, quality: dict) -> list[str]
# tools.py  (what the toolkit's hooks call; a thin layer)
def describe(store) -> dict                                             # {"instruments": [{root, name, multiplier, tick_size, tick_value, series: [...FuturesStore.series], priced_from}], "spot": [...], "sessions": T.SESSION_DEFS as words, "not_stored": [...]}
def guide() -> str                                                      # under 1,500 words, the examples above and one per question of the brief's section 26
def describe_plan(node, store) -> dict                                  # {"kind", "reading", "parts", "assumptions", "conventions", "series"}
def brief(rec: dict) -> dict                                            # what a model is shown; a withheld record through toolkit._withheld_brief's rules (no figures)
def trades(rec, which, sort, offset, limit) -> dict ; def trade(rec, n: int) -> dict ; def rows(rec, which, sort, offset, limit) -> dict
def chart(rec) -> dict ; def bars(store, symbol: str, date: str, start, end, step_minutes) -> dict ; def compare(recs: list[dict]) -> dict
def mark(store) -> str ; def library_view(rec: dict) -> dict            # for hooks P8 and P11
def account_path(rec: dict, convention: str = "conservative") -> list[dict]   # the trade-path dicts, for strata.account.simulate.simulate(rules, trades)
```
The stored record (same store, `ResultStore`, so it is listed by `list_research` and the library): `result_id` =
`strata.plan.result.plan_id(node, info.fingerprint)`, `kind` = `"study"` or `"backtest"` (the library's two kinds, unchanged),
`asset_class` = `"future"`, `plan` (its `kind` is the futures kind), `symbol` (the root), `status` (confirmed | withheld | empty),
`reading, parts, assumptions, conventions, headline, figures, notes, check` (`agree`, `method`, `differences`), `series`
(`FuturesStore.choose` + kind, rolls, fingerprint, limitations), `quality` (the warnings), `period` (first and last trade date used),
`seconds`; a study adds `trade_dates, left_out, baseline, intervals` and `_rows`; a backtest adds `entries` (due, traded, skipped by
reason), `bounds` (optimistic figures), `ambiguous`, `_trades` (conservative, the trade-path contract inside), `_trades_optimistic`
(only the trades that differ), `equity`. A withheld record has no `figures`; its values are under `unconfirmed`.

Tool surface: NO new tool. `describe_data` gains a `futures` block; `plan_guide` a topic `futures`; `check_plan`, `run_study`, `run_backtest`,
`run_backtests` accept the futures kinds; `get_result`, `get_rows`, `get_trades`, `get_trade`, `chart_data`, `get_bars`, `list_research`,
`get_research` serve futures results by the record's `asset_class`; `compare_results` on futures backtests gives the figures side by
side and each one's result over the trade dates all of them traded (`tools.compare`), no cost grid.

## 8. Ownership (I)
| Who | Files (all under `backend/strata/futures/` unless said) | Tests |
|---|---|---|
| architect | `types.py`, `__init__.py`, this document | |
| F1 | `specs.py`, `sessions.py` (first), `store.py`, `continuous.py`, `quality.py`, `providers.py`, `importers.py` | `backend/tests/test_v13_futures_data_*.py` |
| F2 | `engine.py`, `engine_ref.py` | `backend/tests/test_v13_futures_engine_*.py` |
| F3 | `studies.py`, `studies_ref.py` | `backend/tests/test_v13_futures_studies_*.py` |
| F4 | `plan.py`, `render.py`, `guide.py`, `run.py`, `tools.py`, `docs/FUTURES.md` | `backend/tests/test_v13_futures_plan_*.py` |

F2 and F3 need no stored data and no F1 file to start: frames are built in tests with `pl.DataFrame(rows, schema=T.FRAME_SCHEMA)`,
`T.SeriesInfo(...)`, `T.BUILTIN_SPECS["NQ"]`. Only their fast implementation imports `strata.futures.sessions` (`resolve`, `window_bounds`,
`window_table`, `trade_dates`); if it is not there yet they code to section 3's signatures, test through their reference, and create no F1 file.

## 9. Hooks in shared files (the orchestrator applies them; F4 delivers each as old text / new text)
| # | File and place (V12.1 line) | Change |
|---|---|---|
| P1 | `data/store.py` `stored_symbols` (409-410). REQUIRED before a futures dataset is written to a store the application reads | `{k.symbol for k in self.datasets()}` -> `{k.symbol for k in self.datasets() if k.dtype not in ("futures", "spot")}`: otherwise `catalog.symbol_coverage` and the older tools treat `NQ.c` as an ETF with option datasets |
| P2 | `plan/jobs.py` `JOBS` (98) | add `"futures_study"` and `"futures_backtest"`, both `lambda payload, store: strata.futures.run.job(payload, store)` (imported inside) |
| P3 | `plan/toolkit.py` `parse` (738, before the kind check) | `if plan.get("kind") in ("futures_study", "futures_backtest"): return futures.plan.parse(plan, self.store)` (its `PlanError` is already turned into `invalid_plan` by `call`; `check_plan` catches the same) |
| P4 | `plan/toolkit.py` `describe_plan` (770), `tool_check_plan` (788-789) | first line: a futures node -> `futures.tools.describe_plan(node, self.store)`; the `next` sentence chooses run_study for `node.kind in ("study", "futures_study")` |
| P5 | `plan/toolkit.py` `tool_run_study`, `tool_run_backtest` (881-891), `one()` in `tool_run_backtests` (918) | a futures node of the matching kind -> `self._run_futures(node, question, uses, batch)`: `_room_for_a_result()`; `raw = self.runner.run(node.kind, {"plan": RS.plan_json(node)}, seconds)`; record = `{"result_id": RS.plan_id(node, raw["series"]["fingerprint"]), "created", "question", "symbol", **raw}`; `self._store(...)` |
| P6 | `plan/toolkit.py` `_store` (head keys, 490) | add `"asset_class"` to the listing entry |
| P7 | `plan/toolkit.py` `_brief` (804), `tool_get_rows` (1100), `_trades`/`tool_get_trades`/`tool_get_trade` (1290-1330), `tool_chart_data` (1195), `tool_get_bars` (1147), `tool_compare_results` (1007) | first lines: `rec.get("asset_class") == "future"` (for `get_bars`: `futures.specs.asset_class(symbol) in ("future", "crypto")`) -> the function of the same name in `futures.tools` |
| P8 | `plan/toolkit.py` `tool_describe_data` (mark at 524, result cached at 597) and `not_stored` | `out["futures"] = futures.tools.describe(st)` when any futures series is stored; the line "any other ticker, index, future, currency or crypto" loses "future" then; after P1 the cache mark no longer sees futures datasets, so `mark += futures.tools.mark(st)` (F4: a hash of every futures and spot dataset's HEAD) |
| P9 | `plan/toolkit.py` `tool_plan_guide` (614) and `TOOLS` (1677-1700), `INSTRUCTIONS` (1759) | topic enum gains `"futures"` (-> `futures.tools.guide()`; not part of `"all"`); one sentence each in the descriptions of describe_data, plan_guide, run_study, run_backtest; two lines in `INSTRUCTIONS` (futures exist when `describe_data.futures` lists them; a future is never answered with an ETF) |
| P10 | `api/plan_api.py` `plan_run` (103) | `plan.get("kind") in ("backtest", "futures_backtest")` |
| P11 | `plan/library.py` `_check` (550), `_withheld_check` (570), `_base_view` (582-600), `plan/insight.py` `answer` | a record with `asset_class == "future"` gets its check line, answer and a `futures` block from `futures.tools` (F4: `library_view(rec) -> dict`) in place of the option fields; `study` and `backtest` blocks stay null for it. Frontend `/r/<id>`: render that block (the integrator's task, not specified here) |

`mcp_server.py` needs no change: it serves `toolkit.TOOLS` and `toolkit.INSTRUCTIONS` as they are. No hook imports
`strata.futures` at module load: each imports inside the function, so a defect in the futures package cannot stop the option tools.

## 10. Out of scope tonight (J)
- Tick data, quotes, order books, queue position, partial fills by volume, market impact. Fills are bar-based by the rules of section 5.
- Margin, financing, exchange position limits, taxes (an account is equity, limits and costs only); options on futures; spreads
  between contracts and calendar-spread rolls (a roll is close and reopen at each contract's own price).
- Indicators as entry conditions (moving averages, VWAP, RSI) and combined conditions: the four entry rules of `T` only. The option
  side's study language (`where`, `groups`) is not available on futures; the measures of section 6 are the whole language.
- A calendar file of exchange holidays and early closes: read from the data, labelled with the NYSE calendar, as section 3 says.
- Automatic, scheduled collection of futures bars, and any source needing an account, a key or payment. Yahoo and Stooq refused
  the scout's requests tonight and CME forbids automated access; the provider written is CNBC (research use, delay unknown).
- History the free source does not have: intraday bars exist only for the current dated contract (months, not years) and no micro
  has bars of its own. Multi-year intraday work needs the user's own files through `importers.import_file`.
- Cross-asset plans, portfolios of futures strategies, optimisation sweeps, walk-forward (several plans in one `run_backtests` call
  is the only comparison); finer bars in studies; a cost grid in `compare_results`; an editor page for specifications; new pages.
- The account-constraint simulator (`backend/strata/account/`, another team): the engine's side is the trade-path contract and `tools.account_path`.

## 11. Not settled (decide when the data and the first runs are in)
1. CNBC's daily series (`<ROOT>.c`): the hours a daily bar covers and CNBC's roll dates are unverified: stored with `daily_basis:
   unknown`, every roll window `unlocated`; whole-day studies only. 2. The default commissions (2.25, 0.60 a side) are the architect's
   assumption; the user should set his own. 3. `T.ROLL_CONFIDENCE` = 5, `T.ROLL_ALONE` = 3 and the 12-day window were tried on made-up
   joined histories only (no real provider-rolled intraday data is stored). 4. The interval (block bootstrap) is computed once, not twice; the exact range of a share, which it is never
   narrower than, is computed twice. 5. `asia` is the Tokyo cash day
   and `london` the London morning; traders use other hours too, which is why the reading always prints the hours.
