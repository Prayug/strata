# Live test of the assistant (the lead's log entry of 07:46 PST, 2026-12-11, copied as written)

## 07:46 real: LIVE-BRIDGE TEST DONE (4 real Claude Code turns through POST /api/ask on a sandbox server:
port 8844, frozen code $S/code_c2 (cb69adb), sandbox $S/sandbox/bridge; server STOPPED; conversations saved in
$S/bridge/*.json; driver $S/bridge_turn.py). The bridge runs model claude-opus-5-5, only mcp__strata__* tools.
 T1 17 s  plan_guide, run_study: "SPY closed higher the day after a fall of 1% or more: 167 of 307 (54.4%); other days
          54.8%; 2022: 22 of 64; 2025: 22 of 30" -> ALL RECOMPUTED EXACTLY by me from the raw daily parquet with separate
          code under the reading Strata stated (the measured session is in 2016+; the fall of 2015-12-31 (-1.000%)
          counts; the other reading, falls dated 2016+, gives 167 of 306). Page /r/046cc79e7fef.
 T2 14 s  follow-up "And the same for QQQ?" (one part changed): 247 of 448 (55.1%), others 56.1%, 2022: 34 of 88,
          2017: 10 of 12 -> ALL EXACT from raw.
 T3 23 s  futures: NQ +40 before -20 from 09:30 NY: 17 of 62 clear days (27.4%), 45 down first, 4 unclear (same bar),
          bounds 25.8-31.8%, 66 days used -> ALL EXACT from the raw 1-minute bars (my own loop). Honest about the
          sample (one contract, one quarter, unknown delay), names the import form.
 T4 51 s  options backtest with a stop (+2 neighbours via run_backtests, 12.4 s for the three): 235 trades, 74.5%,
          net $360.00, costs $1,194, 51 stops + 184 time exits, no stop late, slippage 0.59 cent a share, neighbours
          -$72.52 / $247.92 -> every figure equals the result views (GET /api/lib/results/<id>; trigger_basis
          "recorded"). The turn's own figures_check: 42 checked, 1 not found ("15" = 12 + 3 added by the assistant).
 -> for the report sec. 12/14: "four real turns, 14-51 s, figures exact".
