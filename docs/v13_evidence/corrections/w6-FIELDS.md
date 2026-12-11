# w6-FIELDS: fields the backend (w6-backend) adds for the pages (written 07:15 PST, final 07:22; all are in the working tree now)

Source of the engine's own fields: fixes/w5-ENG-exits.md (engine 7.2.3). The page derives nothing: it prints these.

## Backtest result view: GET /api/lib/results/{id} -> `backtest`
- `backtest.trigger_basis`: "recorded" | "mixed" | null (copied from `figures.trigger_basis`; null = record made before engine 7.2.3).
- `backtest.trigger_basis_words`: string or null. "Targets and stops are checked on recorded prices; slippage is charged on the fills."
  when trigger_basis is "recorded"; a "mixed" sentence otherwise; null for older records (show nothing then).
- `backtest.late_price_exits`: the engine's `figures.late_price_exits` as stored ({recorded, price_exits, count, stops,
  median_wait_minutes, longest_wait_minutes, loss_beyond_stop_dollars, example{trade, entry_date, reason, waited_for}}) or null.
  `recorded` false means "not known" (older record), never "none".
- `backtest.slippage_per_share`: {dollars, cents, dollars_a_contract, basis: "engine" | "legs"} or null: the average slippage charged per
  option share on the fills (engine figure `fill_slippage_per_share` when present, else worked out from the legs).
- "What to be careful about" (`backtest.insight.findings`, each {id, tone, title, text, numbers}):
  - id `late_price_exits` (tone caution, title "Targets and stops carried out late"): numbers = the late_price_exits dict. Only when count >= 1.
  - id `slippage_under_a_tick` (existing id, new numbers): numbers {slippage_per_share (dollars), slippage_cents_per_share, slippage_per_contract (dollars),
    slippage_break_even_percent (null when not worked out), basis}. Text gives the cents and the break-even cost.
  - id `trigger_basis` (tone plain, title "How targets and stops were checked"): only when the plan has a price exit and the record says
    "recorded"; numbers {trigger_basis}.

## Trade rows: GET /api/lib/results/{id}/trades (each row) and the trade view's `row`
- `exit_words`: string, always present: the rule that closed it and how, e.g. "stop, reached 13:43, carried out 11 minutes later: the
  575 put had not traded", "profit target, on time", "planned closing time, on time", "settled at expiration". Show this as the row's exit.
- `exit_late`: null, or {reason ("stop_loss" | "profit_target" | "trailing_stop"), rule ("stop" | "target" | "trailing stop"),
  reached_time ("13:43", New York), carried_out_time ("13:54", with the day in front when another day), minutes_later (int),
  waited_for (list of leg names, e.g. ["575 put"]), beyond_level_dollars (stops only, else null), settled (true when the leg never traded
  again and the position was settled at expiration: words then "reached 15:59; the 536 put did not trade again, so it was settled at
  expiration"), words (as in exit_words without the rule)}.
  Only for a price exit carried out later than the minute its condition was met (the trade's `price_exit.late`).

## Trade view: GET /api/lib/results/{id}/trades/{n} -> `exit`
- `exit.late_price_exit`: same object as the row's `exit_late` (or null). `exit.note` already says it in a sentence for such trades
  ("The stop was reached at 13:43 on the legs' last known prices; the 575 put had not traded in the five minutes before, so it was
  carried out 11 minutes later, at 13:54, the first minute every leg had a recent trade.").
- `exit.label` for such trades: "carried out late" (instead of "later than planned"; never "on time" / "at the planned time").

## Futures result page: GET /api/futures/results/{id}
- `empty`: true when nothing qualified and every check passed (status "empty"); `empty_lead`: the lead to print instead of
  "This result is withheld" (e.g. "No trade date qualified: of the 67 trade dates in the period, none could be used (67 because the
  condition's window and the window measured overlap, ...). Nothing was measured, so there is no figure to report.").
  `status` stays "empty". See PATCHES FOR OTHERS in w6-backend.md for the FuturesResult.tsx change.
- (already there, w5-futures) trades cut by the end of the data: `exit_reason` "end_of_data", `exit_reason_stored`, and a note.

## Subtitles (w5-shell PATCH 3, now sent)
- GET /api/lib/results/{id}/card -> `subtitle` (string, may be ""); GET /api/lib/groups/{gid}/cards -> each `cards[id].subtitle`;
  GET /api/lib/compare -> each `items[i].subtitle`. Same text as the result page's `subtitle`.

## Seen on real records (read-only, in memory)
- Engineer's 7.2.3 run of 3b9f44c8130f (exits/out/case_after_3b9f44c8130f.json), trade 164: exit_words "stop, reached 13:43, carried out
  11 minutes later: the 575 put had not traded"; exit.label "carried out late"; slippage_per_share {dollars 0.004745, cents 0.475,
  dollars_a_contract 0.4745, basis "engine"}; findings late_price_exits ("10 of the 148 ... median wait 2.5 minutes, longest 82 minutes
  ... $378.00 more than their stop levels"), slippage_under_a_tick (with "about 3.5%" break-even), trigger_basis.
