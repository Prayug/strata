"""The futures plan guide a language model reads (plan_guide topic "futures"). Kept under 1,500 words on purpose."""

GUIDE = r"""FUTURES PLANS (NQ, MNQ, ES, MES, RTY, M2K, YM, MYM; BTC only as the `other` of a relationship)
Two kinds. "futures_study": what the price did along paths or sessions (run_study). "futures_backtest": a rule tested as simulated
trades with stops, targets, size and costs (run_backtest; several at once with run_backtests). Call describe_data first: its
`futures` block lists what is stored. A micro with no bars of its own is priced from its mini (said in the reading). Never answer a
futures question with an ETF (QQQ is not NQ, SPY is not ES).
WHAT IS STORED (V13): CNBC chart data, a sample collected once on 2026-12-11, delay unknown: each index future's front contract
from the day it became the front month (describe_data gives the dates; about three months); a micro with no bars of its own (MNQ, MES, M2K) is priced from its mini's bars, MYM has its own.
Strata does not fetch futures. History that is not stored cannot be answered: say so, and that it needs the user's own file of
intraday bars, imported with the form at the bottom of the Futures page (a daily file can be stored but not studied). A plan that
names a "series" provider or id reads that series or is refused: never rerun it on the built-in sample without the user's consent.
Every result on this sample is a short sample of one market period: say so with its trade dates (the brief's `sample`).

COMMON FIELDS: "symbol" (root), "bar_minutes" (1,2,3,5,10,15,30,60; must be stored or a whole multiple of a stored size; daily bars are
refused; the examples use 5 for brevity: when the user names no size and the stops or targets are a few points, use the finest stored
size and say so in "assumptions", since coarse bars leave more bars that reach both), "period" {"start","end"} (trade dates, optional), "weekdays" ["mon",...] (of the TRADE DATE,
which begins at 18:00 New York the evening before: a trade at 18:30 on Monday evenings is "tue", and "mon" is entered on Sunday evenings), "series" (leave out: the tools choose and the
reading says which), "seed", "assumptions".
TIMES: a moment is "09:30" (New York) or {"clock":"06:30","zone":"America/Los_Angeles"}; a bar must start or end then. A trade date
runs 18:00 New York the evening before to 17:00. Windows: "asia" (09:00-15:00 Tokyo, the evening before), "london" (08:00-13:00
London), "ny_morning" (09:30-12:00), "ny_afternoon" (12:00-16:00), "rth" (09:30-16:00), "eth" (18:00-17:00), or
{"session":"london","end":"09:30"} or {"start":{...},"end":{...}}. Daylight saving is handled per zone. A window is used only on
dates it is complete; others are counted in `left_out`. Nothing trades from 17:00 to 18:00 New York: a plan whose times fall there, or
whose entries come at or after its flat time, is refused with what to write instead; `cautions` name what is only true on some dates.
DISTANCES: a number is points; or {"ticks":n}, {"percent":x}, {"atr":k,"atr_bars":14}.

BACKTEST FIELDS: "entry": {"type":"at_time","at":M} | {"type":"every","minutes":60,"window":W} |
{"type":"on_move","move":D,"within_minutes":30,"window":W} | {"type":"on_break","of":W,"side":"high|low|either","watch":W}.
"direction": long, short, random (seeded control), alternate, follow/fade (on_move, on_break only). "exits": {"stop":D,
"targets":[{"distance":D,"fraction":0.5}], "trail":{"distance":D,"after":D}, "break_even":{"after":D,"offset_ticks":0},
"max_minutes":n, "flat_at":M, "overnight":false}. "size": {"contracts":n} | {"risk_dollars":x} | {"risk_percent":x} (risk sizing
needs a stop). "account": {"equity","daily_loss_limit","max_open_trades","max_contracts","max_trades_per_day"}. "costs":
{"commission_per_side","slippage_ticks":1,"slippage_ticks_target":0}; commission left out is Strata's assumption, said in the reading.

STUDY MEASURES ("measure"): first_passage {entries, target, stop, side: long|short|both|random, horizon}; excursion {entries,
horizon}; time_to_move {entries, moves:[...], direction: either|up|down, horizon}; sessions {windows:[...]}; session_conditional
{given, move:{"op":">=","points"|"percent"|"sigma":x}, then}; level_break {of, side, watch, continuation:D,
reversal_to: opposite_extreme|midpoint|distance, reversal:D, start: break_bar (default)|after_break_bar} (watch starts when of has ended, or later); opening_range {start, minutes, until}; time_profile {bucket_minutes,
window}; relationship {other, window, lags, rolling_dates}. "entries" is an at_time or every entry. "horizon": {"minutes":n} or
{"until":M}; neither: the trade date's last bar. Studies include no costs. side "both" gives each side its own figure and interval
(intervals "target_first_percent:long" and ":short"): report each side first. sessions ranks windows by their range
("ranked_by_mean_range_points", intervals "mean_range_points:<window>"): a question about which session moves most is the range. When
the headline says which moves more is not certain, do not say that one moves most.

WORKED EXAMPLES (one per kind of question)
1 Random NQ entries at 06:30 Pacific, 20-point stop, 40-point target:
{"kind":"futures_backtest","symbol":"NQ","bar_minutes":5,"entry":{"type":"at_time","at":{"clock":"06:30","zone":"America/Los_Angeles"}},
 "direction":"random","seed":1,"exits":{"stop":20,"targets":[{"distance":40}],"flat_at":"16:00"},"size":{"contracts":1}}
2 1:1 against 1:2 in London: run_backtests with two plans that differ only in the target:
{"kind":"futures_backtest","symbol":"NQ","bar_minutes":5,"entry":{"type":"every","minutes":60,"window":"london"},"direction":"random","seed":1,
 "exits":{"stop":20,"targets":[{"distance":20}],"flat_at":"09:30"},"size":{"contracts":1}} and the same with "distance":40.
3 Share of entries reaching +50 before -25:
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"first_passage","entries":{"type":"every","minutes":30,"window":"london"},
 "target":50,"stop":25,"side":"both","horizon":{"until":"16:00"}}}
4 Asia high taken, how often it reverses (to the Asia low before another 50 up):
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"level_break","of":"asia","side":"high",
 "watch":{"start":{"clock":"15:00","zone":"Asia/Tokyo"},"end":"16:00"},"continuation":50,"reversal_to":"opposite_extreme"}}
5 New York open against Asia open; which session has the largest favourable excursion:
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"sessions","windows":["asia","london","ny_morning","ny_afternoon"]}}
6 Best windows for mean-reversion research:
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"time_profile","bucket_minutes":60,"window":"eth"}}
7 Fading a 100-point move:
{"kind":"futures_backtest","symbol":"NQ","bar_minutes":5,"entry":{"type":"on_move","move":100,"within_minutes":30,"window":"rth"},
 "direction":"fade","exits":{"stop":40,"targets":[{"distance":40}],"max_minutes":120},"size":{"contracts":1}}
8 One trade every hour: entry {"type":"every","minutes":60,"window":"rth"} (any direction, exits and size).
9 Fixed against volatility-adjusted stops: two plans in run_backtests, "stop":20 against "stop":{"atr":1.5,"atr_bars":14}.
10 How long to move 20, 50 and 100 points:
{"kind":"futures_study","symbol":"NQ","bar_minutes":1,"measure":{"type":"time_to_move","entries":{"type":"every","minutes":60,"window":"rth"},
 "moves":[20,50,100],"direction":"either"}}
11 Both sides of the opening range:
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"opening_range","start":"09:30","minutes":30,"until":"16:00"}}
12 NQ against ES at the same dollar risk: run_backtests with two plans identical except "symbol" and stop in comparable units (for
example {"atr":1} or {"percent":0.1}), each with "size":{"risk_dollars":500}; the result shows each one's contracts and skips.
13 NQ and BTC: {"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"relationship","other":"BTC","window":"rth"}}
Uses only bars both have with the same start; set "period" to the overlap.
14 After a strong London rise, New York:
{"kind":"futures_study","symbol":"NQ","bar_minutes":5,"measure":{"type":"session_conditional","given":"london",
 "move":{"op":">=","sigma":1},"then":"ny_morning"}}

READING THE RESULT: `reading` is what was calculated (series, provider, bar size, trade dates). `notes` say what limits it: say the
data period and that it is short when a note says so. A both-in-one-bar case is counted apart with bounds. `withheld` means the two
calculations disagreed: no figure may be reported. A backtest's headline is conservative (stop first when a bar holds both), with
the optimistic figure beside it when any bar was ambiguous. `exits` counts how the trades were closed; a trade in
`closed_by_end_of_data` was cut off by the end of the stored bars, not closed by the plan: say so. A 95% interval needs 15 trade dates,
10 of them with a trade; below that none is given, so do not call a side better. Where the notes say that single bars leave too much open, do not
hold the share against its `baseline` (chance) either way. These are simulations on recorded
bars, not evidence of an edge.
NOT AVAILABLE: indicators (VWAP, moving averages, RSI), combined conditions, order books, margin, options on futures, years of
intraday history beyond what describe_data lists. Say so and stop rather than running something close. Say a refusal in plain
trading words (for example "Strata can enter long, short or at random at a set time, but cannot pick the side from the first
candle's colour"), never by quoting the checker's field messages.
"""
