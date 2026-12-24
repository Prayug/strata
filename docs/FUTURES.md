# Strata Futures: asking questions of NQ, ES, RTY and YM

Strata answers futures questions with two kinds of plan: `futures_study` (what the price did along paths and sessions) and
`futures_backtest` (a rule tested as simulated trades with stops, targets, size and costs). The **Futures** page has four forms that need no
assistant; a question typed in **Ask** that says what one of those forms asks ("always short NQ at 9:30, 40 point target, 20 point stop")
is read by Strata itself into the same form, and anything it does not fully understand is not guessed at. Any other question goes to Claude
Code, when it is signed in, which writes the plan. Strata calculates every plan twice (a fast calculation and an independent plain-loop
reference) and gives figures only when the two agree. The language is in `plan_guide` topic `futures`
(`backend/strata/futures/guide.py`); the design is `docs/FUTURES_DESIGN.md`.

## What data there is, and what it can and cannot answer
- Intraday bars of the current dated contracts from CNBC (a sample collected once on 2026-12-11; delay unknown; Strata does not fetch
  CNBC: its terms forbid automated collection): NQZ2026, ESZ2026, RTYZ2026, YMZ2026,
  MYMZ2026 at 1, 5, 10, 30 and 60 minutes. A plan uses a dated contract from the date it became the front month
  (2026-09-10), so **every intraday answer below rests on 67 trade dates, 2026-09-10 to 2026-12-11**: one contract, one quarter,
  one market regime. That is what happened then, not what usually happens.
- CNBC daily continuous series (NQ.c from 2005 and the others) and BTC spot (Coinbase 5-minute from 2026-09-02). Daily bars are
  refused by every futures plan, because a daily bar cannot place a moment, a window or a stop inside a trade date.
- The CNBC-derived bars are a sample collected once, on 2026-12-11. Strata never fetches them (the CNBC provider refuses every fetch
  and ingest); loading the sample on the Futures page copies the collected files into the store and changes nothing else.
- Micro contracts are priced from their mini contract's bars, with the micro's multiplier, where the micro has no bars of its own
  stored: MNQ (from NQ), MES (from ES) and M2K (from RTY) in the sample, and the reading says so. MYM has bars of its own in the
  sample (MYMZ2026), and a plan for MYM reads them. The Futures page works this out from the store, not from a fixed list.
- Deep history is the owner's own purchase: multi-year intraday bars are not part of the sample. Bars you buy or export are
  imported from files on the Futures page ("How do I add bars of my own?": a preview with its quality check first, nothing stored
  until you confirm) or with `strata futures import` (see `importers.import_file`). An imported continuous file is stored under an
  id of its own (`ES.c.import`), never over a provider's series. A daily file is stored and listed, but futures studies and
  backtests refuse daily bars, and the preview says so before anything is stored.
- A file is read as the program that wrote it meant it: comma, semicolon or tab between the columns, a decimal comma, times of day in
  12 or 24 hours, years of two digits, dates day first. A time that carries its own clock (Unix time, `Z`, an offset such as `-05:00`) keeps
  it, whatever clock is chosen, and the preview says so. Where a date could be read both ways, the preview says which way was taken. A file
  whose first line does not name its columns is refused with the line to write. The preview's first findings are the ones that matter
  most: bars that belong to another instrument, to another contract month than the one chosen, or to a history joined from months when one
  month was chosen (told from the names in the rows, such as `NQH27` or `NQ1!`, or else from the file's own name; V14), a clock that is read
  hours early or late (told from where the bars stop at 17:00 and begin again at 18:00 New York time), prices far from those of a series
  stored for the same instrument. Bars of two sizes in one file, such as one minute by day and five minutes by night, are stored as the
  smaller size, and that is said (V14).
- A second file of a series that is already imported (the same contract month, or `ES.c.import` again, at the same bar size) is
  merged into it: where both have a bar at the same time the file's bar replaces the stored one, and the series is then described
  as coming from the newer file. The page's preview says that the series is already stored, how many stored bars the file would
  replace, how many of those have other prices (with examples), and how many it would add, and the page stores it only after you
  tick that those bars may be replaced (the server refuses the commit otherwise). It looks again when you store: if more bars would be
  replaced than the preview said, or bars would get other prices than it said, because the series changed meanwhile, nothing is stored
  and the file is read again.
  `strata futures import` on the command line stores a file that only adds bars; one that would change a stored bar is refused with
  the same counts until you add `--replace`.
- A row that is no bar is refused, by reason, before anything is compared or replaced: a time that cannot be read, that the clocks
  skipped or that lies in the future, a price that is missing, or is zero or below (an instrument you added yourself may trade there,
  as crude oil has), a high under the low or under the open or close. So a broken row never takes a good bar's place. Prices that look
  wrong but could be real are stored and named: a jump of more than 10% that comes straight back leads the list. The preview also
  names double times, minutes missing inside the sessions and bars in the daily halt, and says in one sentence what would be stored.
- A joined history that comes without a table of its contract changes (`NQ.c.import`) holds jumps that are no move of the price. Around each
  expiration the one gap that stands alone among gaps of its kind is taken for the change; where none does, nothing is held over a night of
  that window, and nothing over days without bars that hold it (V14). The result says how many changes were found that way, and a trade closed
  there reads "Possible contract change". A table of the changes (`--rolls` on the command line) speaks for the dates of the file it came with:
  a second file keeps its own beside it, and one without a table is looked at as above (V14; before, the last table ruled every file).
- Which bars a plan reads is decided once, the same way for the check and for the run. Two or more dated contracts of ONE source that
  follow each other are joined at the roll (`NQ.b`); contracts of two sources are never joined; else the series with the most trade
  dates in the period is read. A contract that is missing ends the joined series there. What else is stored for the dates asked, and
  why it is not read, is said in the reading. Intraday questions can use dated contracts, an imported or provider's continuous
  intraday series and the joined series; the page lists for each instrument which of them a plan reads (`plans_read`).
- Every statement on the Futures page about how much history is stored (the headline, "what this data can and cannot support",
  each series' "Can a question use it?") is computed from the store when the page is read; the short-history threshold (250 trade
  dates) is the server's (`strata.futures.run.SHORT_HISTORY_DATES`).
- A plan that names a provider (`"series": {"provider": "import"}`) reads only that provider's bars, or is refused in words.
- On a backtest's page, "before costs" is at the market's prices: the fill prices hold the slippage, so it is added back once and
  before costs - commissions - slippage = after costs (per trade and in total).
- Every result's `notes` say this (the series, the dates, "Short history" under 250 trade dates (about a year), "Only N trades"
  under 30). A backtest's headline carries a 95% interval of its net result (its trade dates redrawn in runs of five, widened for
  how few runs there are; none is given under 15 trade dates or when fewer than 10 of them hold a trade, and the notes and the page say which), and the notes say when that interval includes
  zero and when the sides were drawn at random. A run whose direction (or side) is a
  seeded draw starts its headline "Random direction (seed N), a baseline, not a rule:" (also on the page of an older record).
- The 95% interval of a share is never narrower than the exact one for its number of cases. Redrawing dates is too sure near 0 or 100%:
  39 of 40 gave 91.1% to 100%, and it is 86.8% to 100% now. Cases of one day that move together count for fewer.
- A share is held against chance only when that is safe: where one bar held both levels too often, the page says how many it could not
  tell apart, gives the share with all of them counted the one way and the other, and names finer bars when they are stored.
- A `first_passage` study of `side: "both"` gives each side its own headline figure and 95% interval
  (`target_first_percent:long`, `target_first_percent:short`), then the pooled figure; a long and a short are two questions.
- A `sessions` study leads with each window's range (high minus low) and its interval (`mean_range_points:<window>`), and ranks
  the windows by it (`ranked_by_mean_range_points`; `ranked_by_mean_up_points` is kept). The high above the open is an excursion.
  One window is said to move most only when it beat every other one by more than chance, held against each other day by day. Otherwise
  the sizes are given and it is said that this is not certain. The same holds for the hours of a `time_profile`.
- Under 15 trade dates no interval can be given. The first sentence of a study then says how few they are ("On these 13 days NQ moved ...").
- Times on the pages name their zone (the exchange's, New York's). "Your clock" on the Futures page and on a result adds one more
  zone beside them (Pacific by default on a west-coast Mac; kept in the browser). It changes how a moment is written, never a
  window, an entry time or a figure: those are calculated in the zone the plan names. Pacific is 3 hours behind New York all year
  (both change their clocks on the same dates). A trade's chart opens on the hour before its entry to the hour after its exit,
  with a link to the whole trade date.

## What is refused before it runs
One check answers the form, a saved plan and the assistant, with a sentence that says what to write instead. It refuses a time in
the daily halt (17:00 to 18:00 New York, also when it is written in another zone, judged on the plan's own dates, because London and
New York change their clocks in different weeks), an entry at or after its flat time unless the trade is held overnight, targets
or limits that a fixed number of contracts cannot reach, a distance below one tick or as large as the price itself, times that are no
whole number of bars, a breakout watched before its range is complete, and a period without any trade date. What is true only on some of the dates is not refused: the reading says it, and those dates are named.

## Reading a backtest further
- **The same entries, both sides.** Two backtests of one rule, one long and one short, do not trade at the same moments when one
  trade is open at a time. A backtest's page can therefore make the result's own entries again, with the same contracts, exits and
  costs, always long and always short. Half of the two together is exactly what a coin flip makes on average, and 200 flips
  (seeds 1 to 200) show how often luck alone did as well. It is not given for a plan with a daily loss limit, where a trade is
  closed because of what the others lost, nor when the stored bars have changed since; the page says which.
- **Side by side.** Futures backtests are compared by the trade date a trade was entered on, with commission and slippage in their
  costs. Other costs need a new run, because stop and target are placed from the filled price. Futures beside options is refused.
- **When the stored bars change.** A result keeps a short hash of the bars of each trade date it read. When an import replaces some
  of them, the result says on which of its dates; bars added outside its period change nothing. An older result can only say that
  its series has changed.

## Sessions
Times are in their own zone; a trade date runs 18:00 New York the evening before to 17:00. Weekdays, on the form and in the tables, are
those of the trade date: "Mon" with an entry at 18:30 New York buys on Sunday evenings, and the form's question says so. `asia` 09:00-15:00 Tokyo (the evening
before in New York), `london` 08:00-13:00 London, `ny_morning` 09:30-12:00, `ny_afternoon` 12:00-16:00, `rth` 09:30-16:00,
`eth` 18:00-17:00, or your own window. Daylight saving is handled per zone. A window is used only on dates it is complete;
the others are counted in `left_out`.

## Demonstration on the stored bars (run 2026-12-11, re-run after the review's corrections)
The figures below stand as they were stored then. Run again today, the intervals come out wider (the older rule was too narrow on so
few dates), paths on a date whose bars end early are left out, and a level break reads the 1-minute bars. An older result names the
corrections that can change it.
Run in an isolated copy of the data (sandbox `futures-f4`, re-run in `fx3-futures`), through `strata.futures.tools.run`, which checks the plan, runs
it, and stores the result in the plan result store so that it appears in the library. All results are confirmed: the
two calculations agreed. Backtests use 1 tick of slippage and $2.25 a contract a side (Strata's assumption; set your own).
Every one of them is a simulation on recorded 5-minute (or 1-minute) bars of NQZ2026 or ESZ2026 from CNBC, 2026-09-10 to 2026-12-11.

1. **Random NQ entries at 06:30 Pacific, 20-point stop, 40-point target** (seed 1, closed at 16:00 New York; result `cfa217793b02`).
   "66 trades, net $-8,952 (95% interval $-15,386 to $-3,336) after $297 of commission and $585 of slippage (inside the fill
   prices), 22.7% winners, average $-136 a trade (with the 5 ambiguous bars taken the other way: net $-2,927)." 1 entry skipped (no bar); 18 bars that reached both levels were settled with 1-minute bars. Average holding
   time 5 minutes: at the 09:30 New York open a 20-point stop is narrow.
2. **1:1 against 1:2 in the London session** (one random entry every 60 minutes, stop 20, closed 09:30 New York).
   1:1 (`34d0ef853ed4`): "333 trades, net $-2,478 (95% interval $-20,439 to $12,576) after $1,498 of commission and $2,500 of
   slippage (inside the fill prices), 49.8% winners, average $-7 a trade."
   1:2 (`66d3ee1795c0`): "315 trades, net $8,042 (95% interval $-14,085 to $25,178) after $1,418 of commission and $2,585 of
   slippage (inside the fill prices), 36.2% winners, average $26 a trade."
   Both intervals include zero, so neither sign is established. With random sides this is a control, not a strategy, and one quarter is short.
3. **Share of NQ entries reaching +50 before -25** (every 30 minutes in London, both sides, until 16:00; `706def326abb`).
   "Target first on 34.6% of the 1316 entries decided by one level first (95% interval 32.6 to 35.9) (1320 entries, 0 reached
   neither, 4 reached both in one bar), against 33.3% for a driftless path, over 66 trade dates."
   Long 32.5%, short 36.7%; bounds 34.5% to 34.8%. The interval includes 33.3%. 9 entries of the unfinished last date (its bars stop
   at 12:00 UTC) are left out as `path_incomplete` (before the review they were counted, 1 of them as neither: 1338 entries). The
   driftless share stop / (stop + target) is given because every entry was decided (it is withheld when more than 2% reach neither
   level, as with a short horizon).
4. **Asia high taken: how often it reverses** (to the Asia low before 50 more points, watched 15:00 Tokyo to 16:00 New York; `db2e6d807f69`).
   "Broken on 64.1% of 64 trade dates; of the breaks, reversal first 17.1% (95% interval 5.4 to 26.8) and continuation first 82.9%
   of the 41 decided." That is 7 reversals in 41 breaks; 3 dates left out (Asia window incomplete). The break bar decides only what
   came after the break: here no break bar reached the Asia low, so no break was undecided. With a reversal level close to the
   level (for example 20 points back) many 5-minute break bars reach both, and the headline then gives the range.
5. **New York open against Asia open** (`d1990869e9eb`): on average how far the window's high was above its open / its low below,
   and the mean change, in points: Asia 122.1 / 152.6, change -26.7 (67 dates); London 112.3 / 114.8, -5.6 (66); New York morning
   179.5 / 200.7, -11.8 (66); New York afternoon 112.0 / 161.0, -32.4 (64). The New York morning has the largest excursions from its
   open both ways (interval for its mean high above the open 137.2 to 216.4); these are excursions, not changes.
6. **How long NQ takes to move 20, 50, 100 points** (1-minute bars, from each hour of regular hours, either way; `dbe017d6fffe`):
   20 points: reached on 100% of 456 entries, median 2 minutes; 50: 95.8%, median 12 minutes (19 censored at the session end);
   100: 76.3%, median 30 minutes among those reached (108 censored). The median of the reached understates the typical time when many are censored.
7. **Both sides of the opening range** (09:30, 30 minutes, until 16:00; `7f6ec0572604`):
   "Both sides of the opening range were passed on 29.7% of 64 trade dates (95% interval 21.9 to 37.5)." The high was passed first on 58.7%.
8. **NQ against ES at the same dollar risk** (09:30 New York, random side seed 1 (the same draws for both), stop 0.1%, target 0.2%,
   $1,000 risk a trade): NQ (`f64d3cf9f423`) 1 contract a trade, $588 mean risk: "66 trades, net $-12,797 (95% interval $-23,942 to
   $-1,090) after $297 of commission and $585 of slippage"; ES (`b557c438a149`) 2 contracts a trade, $794 mean risk: "66 trades, net
   $-15,594 (95% interval $-30,353 to $-1,868) after $594 of commission and $2,900 of slippage". A contract's risk is what a full stop
   costs (the distance, one tick of slippage on the stop fill, two commissions). Whole contracts make the dollars risked differ (NQ's
   single contract uses about $588 of the $1,000); ES pays four times NQ's costs here.
9. **NQ and BTC** (5-minute bars, regular hours, from 2026-09-10; BTC spot from Coinbase; `581ad8d8420d`):
   "Correlation of bar-to-bar changes 0.525 (95% interval 0.451 to 0.623) over 5079 aligned bars; beta 0.322" (NQ moves 0.32% for
   1% of BTC). 69 BTC bars without an NQ bar were left out, never filled; lags of 1 to 3 bars show correlations near 0.

Refusals the tools gave, in words: a daily plan ("daily bars cannot place a moment, a window or a stop inside a trade date"),
09:30 on 60-minute bars that start on the hour ("not on the 60-minute bar grid"), a time inside a stored bar (hourly bars from 09:30
and "at 10:00": it lists when the stored bars start), a bar size not stored (it lists what is stored), a relationship whose
other instrument has no bars. An MNQ plan ran on NQ bars and said "priced from NQ bars".

## Conventions corrected after the review (2026-12-11)
- A daily loss limit counts what the trades made or lost during the trade date: a trade carried from an earlier date counts from its
  result at the start of that date, not from its entry.
- A trade still open when the stored bars stop is closed there as `end_of_data`, even when a flat time, a time limit or the session's
  end was due later. A record made before this correction that named such a last exit `flat_at` or `max_minutes` (its exit more than
  one bar before the planned moment) is shown on its page as end of the data, with a note; its figures are unchanged. The assistant's
  tools say the same (V13 fix 6): `get_result`'s brief counts such a trade under `end_of_data` and adds the notice to its notes,
  `get_trades` / `get_trade` name it `end_of_data` with `exit_reason_stored`, and the library view adds the notice. The stored record
  is never rewritten.
- A run in which nothing qualified and every check passed (status "empty") is a confirmed "none", not a withheld result: the brief
  carries `empty` and an `answer` that says why ("No trade date qualified: of the 67 trade dates in the period, none could be used
  (67 because the condition's window and the window measured overlap ...)"); the result page reads `empty` / `empty_lead`.
- `mfe` counts only prices known to come while the trade was open; `mfe_upper` also counts the exit bar's best price.
- `level_break`: the break bar cannot decide a reversal with an extreme that may have come before the break (`undecided_in_break_bar`,
  carried in the bounds of both shares), unless finer bars are stored for all of it: they then say what came first
  (`ordered_with_finer_bars`). `start: after_break_bar` counts only from the bar after the break. Watched from later than the range's
  end (the Asia range from 09:30), a level the price is already at or beyond when the watch begins is no break: that date is left out for
  that end, out of "broken on N of M days" too, and its count stands beside the figure. A backtest that enters `on_break` is an order and
  is still filled there; its sentence says so. `time_profile` groups a window's
  stretches by their place in the window, named on the window's own clock.
- `first_passage`: the percent is of the entries decided by one level first, and the driftless baseline is given only when at most 2%
  of the entries reached neither level. A path of `first_passage`, `excursion` or `time_to_move` whose horizon the stored bars do not
  reach is left out as `path_incomplete`, on the unfinished last date and on any date whose bars stop early (an early close, or
  missing bars: told from the bars, no calendar is assumed). Inside the data an entry of `first_passage` that had reached a level
  before the bars stopped is known and counts; only one still undecided is left out (V14; before, it was counted as `neither`, which
  does not enter the percent). A backtest closes a trade there as `data_end_early` and names the dates.
- Finer bars settle which of two levels came first only when none of them is missing up to that moment and together they show the bar's
  own high and low, to the tick. Bars of other prices (another contract month, or adjusted ones) or without the minute that made one of
  the two settle nothing: the answer says on how many bars, and both orders are given. A joined series uses each
  contract's own. An entry at a time waits five minutes for its bar, whatever the bar size, and a signal as long for the next one;
  later it is skipped (V14; before, one whole bar, so "at 10:00" on hourly bars from 09:30 was entered at 10:30). The same holds for
  bars Strata makes from smaller ones: an hour whose first price comes at 09:30 is no bar of 09:00 for an entry.
- Bars that do not start on the clock (hourly bars of the day session: 09:30, 10:30 …; V14). The import says so and what it means. A
  time is taken when a stored bar starts or ends then, so 09:30 is and 10:00 is not. On a date whose bars lie across a window's start
  or end, the window is left out by name (`window_between_bars`; a backtest: `incomplete_window`), never measured shorter.
- A window that lacks its first or last bar on a date (bars from 09:30 and a window from 09:00) is left out on that date by name,
  whatever the bar size; where most dates lack it, the plan is refused with the time there is (V14; before, on bars of 10 minutes or
  more, half an hour less was measured and called the window asked).
- The account (users r2 A2, V13 fix 7): a backtest's page carries `account`, worked out from the stored record each time it is read
  (`strata.futures.run.account_state`; the record is never rewritten, so results stored earlier read the same way). It says the
  starting balance and whether it was Strata's default of $50,000 (`start_is_default`; `start_known` is false on a record stored
  before the run noted whether the plan wrote `account.equity`, and the words then say the record cannot tell), the largest fall from
  a peak as a percentage of the starting account (`drawdown_percent`, closed trades), and that margin is not modelled. When closed
  trades take the account to zero or below, `wiped_out` = {date, equity, trade_id} leads the headline ("The account was wiped out
  on ...; later trades could not have been placed"), and the trades entered after that moment are marked `after_wiped_out` in the
  list. The test is not stopped there and no stored figure changes: those trades are still in the figures, and the page says so.
- Words (users r2 A14, B5): a `level_break` measured on both levels counts side-days ("Broken on 76.6% of 128 side-days (64 trade
  dates)") and leads with continuation; records stored before say it the same way when read. A backtest's check says "66 trades ×
  2 conventions, 132 compared". A result page gives each distance of its plan in dollars a contract for the contract and its mini or
  micro (`distance_dollars`: "10 points (40 ticks) = $500 a contract on ES, $50 on MES"; a percent or ATR distance has no fixed
  dollar value and is said so). The import check warns when a file has no bars outside 09:30-16:00 New York (regular hours only:
  every date then reads as a short session), and a page no longer calls a short session an early close: Strata reads it from the
  bars, not from an exchange calendar.

## Limits, plainly
- Three months of one contract: none of these figures is evidence about other years. Intervals are block bootstraps over trade
  dates and say nothing about regimes that are not in the data.
- CNBC's bars are delayed by an unknown amount and may be revised; the source is fragile.
- Fills are bar-based: no order book, queue, partial fills or market impact. A bar holding both stop and target is counted as the
  stop, with the other order shown beside it, unless finer bars settle it; the result says whether finer bars were read.
- Not built: indicators (VWAP, moving averages), combined conditions, margin (every trade is placed at its full size whatever the account holds; each backtest page says so), options on futures.
