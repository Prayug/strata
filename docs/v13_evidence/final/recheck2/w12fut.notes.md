# w12fut notes (verifier; nothing in the repository changed)
Copy: sandbox/w12fut (sample already loaded in final-check: cnbc datasets present; overview loaded=true). Server 8858 pid in pid.
Second copy sandbox/w12fut-nosample (cnbc, bitstamp, coinbase datasets and market/catalog_cache.json removed), server 8859 pid in pid2.
Own code (no strata import): code/mine.py (first passage, sessions), code/bt.py (backtest), code/med.py (minutes, entry-bar hits).
1. FP 40/20 /r/22a2f7f1a46c: page 66 entries, 17 target, 45 stop, 4 both, 0 neither, 27.4% of 62 (bounds 25.76/31.82, medians 1/1). Mine identical.
2. Sessions /r/17792f538bd5: completeness rule taken from the record's conventions. Mine: asia 66 276.97/234.625, london 65 227.41/195.75,
   nym 66 380.28/339.25, nya 64 273.02/236.75; up/down/change means+medians, up-days% all equal; all 261 rows open/close/high/low equal.
3. Backtest /r/6f44e93ff83d: stop/target measured from fill (open+1 tick), stop filled 1 tick worse, target at price (from record).
   Mine: 66 trades, 16 target, 50 stop, 0 time exits, 5 ambiguous, net -7747, commission 297, slippage 580, before costs -6870,
   optimistic -1722, weekday table, end 42253, max DD 10741 (21.5%). All 66 trades equal (entry, exit, kind, net).
4. Unchanged reading = result reading. Stop 0 -> "exits.stop.points: Input should be greater than 0", Run disabled. Bar 7 refused verbatim.
   From 17:30 (until 16:00): check VALID, Run enabled, run stored empty /r/eaf02197a9f6 ("no bar at the moment asked", true: no bars 17:00-17:59). Defect.
   Target 30 -> /r/9c89e9b7fe8e, stored plan target 30; mine 21/37/8/0 36.21% bounds 31.82/43.94 = page. 22a2f7f1a46c still stored.
   Lede "as the first sentence of this page says" (CNBC, once, unknown delay, short history): first sentence names none of CNBC/once/delay. Defect.
5. No-sample copy: block disabled, reason shown, no POST at all in server log, Run click times out. Select still shows "NQ" (disabled). Cosmetic.
