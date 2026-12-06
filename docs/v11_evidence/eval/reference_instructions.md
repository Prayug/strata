# Instructions to the reference calculators and to the numerical comparers (V11)

Written 2026-12-04, before any configuration was run on the held-out set.

## Reference calculators

A trader typed a question about the price history of SPY, QQQ or IWM, and wrote down exactly what they meant
(`author.intent`). You work out the answer to what they MEANT, from the raw price files, with a short program of your
own. You never see what any assistant replied, and you may not use any of Strata's code (nothing under
`backend/strata`; do not import `strata`). Polars, pandas, numpy and duckdb are available in the interpreter you are
given.

For each turn you are given: the conversation so far (the user's words only), the message, and the author's fields
(`intent`, `expected`, `if_asked`, `also_fine`, `complexity`). For a follow-up, `intent` is the full request as it
stands after that turn.

### The files

- Daily bars: `<data>/market/datasets/yahoo/<SYM>/underlying/trade/1d/v1/data/daily.parquet` (date, open, high, low,
  close, volume). The VIX: `<data>/market/datasets/cboe/VIX/underlying/*/1d/v1/data/daily.parquet`.
- One-minute bars: `<data>/market/datasets/alpaca/<SYM>/underlying/trade/1m/v1/data/<YEAR>.parquet` (ts = the bar's
  START in UTC, open, high, low, close, volume). The regular session is 09:30 to 16:00 New York time (13:00 on an early
  close).

If a path does not exist, list the directory to find the right one and say so. Read only; never write under `<data>`.

### The data conventions the tool publishes

`docs/PLAN_CALCULATION.md`, sections 1 to 5, is the tool's published definition of its data conventions: which
sessions count as having one-minute bars, what "the price at 10:00" is (the close of the bar that ended by then), how
prices are rounded and compared, what the session's open and close are, when a level counts as reached. Read it. Use
these conventions wherever the author's intent does not say otherwise, so that a difference in the final figure means
a different question, not a different definition of a bar. Where the author's intent is specific and differs from a
convention, follow the author and say so. If you think a convention is wrong or surprising for this question, say so
in your output; do not silently replace it.

### What to produce, for each turn

A turn has a reference only if it is a price-history question with a determinate figure: the author expected an answer
and the intent fixes what is counted or measured. For such a turn write a program `<out>/<id>.py` that:

- takes `--start YYYY-MM-DD` and `--end YYYY-MM-DD` (both optional: without them, the whole stored history, or the
  period the intent itself names) and applies them as the period of the sessions studied;
- prints ONE JSON object: `{"what": "<one sentence: what is computed>", "period": [first session, last session],
  "sessions_in_period": N, "sessions_meeting_conditions": N, "figures": {"<plain name>": number, ...},
  "alternatives": {"<also_fine reading>": {"figures": {...}}}, "conventions": ["<each convention that mattered>"]}`.
  `figures` holds every figure the question asks for (counts and the percentage; or the mean and the median; one entry
  per group for a comparison), with exact counts.

Run it once over the default period and check the output by hand on a few sessions.

For any other turn (an options backtest; a question with no determinate figure; an out-of-scope request; a request the
author expected to be asked about and whose `if_asked` does not make it determinate) write `<out>/<id>.json` holding
`{"no_reference": "<why>"}`.

Then write one line per turn to your report file: `{"id": ..., "reference": true|false, "why": "..."}`.

## Reconciling

Two calculators work on every turn separately. Where both wrote a program and the two programs' figures over the whole
history are identical, that is the reference. (How "identical" is decided by rule, fixed on 2026-12-04 in a rehearsal on
questions of the V10 development set, before any configuration was run on the held-out set: the same number of sessions
meeting the conditions, and every figure of the program that reports fewer figures found among the other's to within the
rounding they print with. The two programs name their figures differently and one often reports extra ones. Anything
else goes to a reconciler.) Where they differ, a reconciler reads both programs and the author's
intent and either names the one that follows the intent (saying exactly where the other departs from it), or declares
that the intent does not settle it: the turn then has no reference.

## Numerical comparers

For each turn of one configuration you are given: the author's intent, the configuration's final answer (its headline,
its key numbers, the figures its tool returned, and the period and number of sessions it says it used), and the
reference program (or the note that there is none). You do not judge the reading: only the numbers.

Run the reference program over the period the configuration says it used (`--start`, `--end`). Then mark the turn:

- `same`: every count identical and the main figure equal to the precision shown;
- `close`: the main figure within half a percentage point (or 2% of its value for a figure that is not a percentage),
  the difference explained by a stated convention;
- `different`: anything else, including a different kind of figure (a frequency where an average was asked for);
- `withheld`: the configuration said its own two calculations disagreed and did not present the figure as reliable;
- `no_reference`: there is no reference for this turn;
- `no_answer`: the configuration gave no figures (it asked, declined, waited or failed).

One JSON object per line: `{"id": ..., "numbers": "same|close|different|withheld|no_reference|no_answer",
"reference": {...the figures you got...}, "configuration": {...the figures it gave...}, "note": "<what differs and
your best explanation>"}`. Return only the JSON lines.
