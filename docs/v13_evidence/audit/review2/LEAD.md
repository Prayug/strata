# Second review: the lead's decisions (BINDING). Written 07:59 on 2026-12-11.

The three reviews are in this folder: results/REVIEW.md (R2-*), engine2/REVIEW.md (E2-*), surface/REVIEW.md (S2-*), each
with the scripts that reproduce its findings. Every finding below is ACCEPTED as real unless your own reproduction shows
otherwise (then say exactly what you ran). Work in the order given for your key. A fix needs a regression test that
fails without it.

Two things landed just before you started and are part of the tree you edit:
- commit "engine speed" (the PERF-2 patch): engine/engine.py and engine/market.py have a fast path (quiet minutes skip
  the rule phases; a session's option chain is built without its two sorts) with the kill switch
  STRATA_ENGINE_PLAIN_LOOP=1, and tests/test_v13_perf2_identity.py + tests/test_v13_perf_identity.py that compare the
  fast path with the plain loop. Whoever edits backend/strata/engine/** or plan/backtest.py MUST keep both paths
  identical and run those two test files.
- the engine is 7.2.3 in the committed tree. The "eng" engineer raises it to 7.2.4 (E2-1 changes figures). Nobody else
  touches config.py.

## Who does what (file ownership is in your prompt; these are the findings in YOUR files)

### eng  (engine/**, plan/{backtest,audit,prices,affected}.py, config.py)   NOT plan/worker.py this pass (see "assistant")
1. E2-1 (high): sizing by the loss at the stop. The loss per unit at the stop = the stop's level at recorded prices
   + the entry slippage of one unit + the slippage the exit fills are charged at the stop's prices (+ commissions when
   the present rule counts them), capped at the maximum loss as now. The same formula in the audit's unit-risk range
   (the audit must then REFUSE the old figure). ENGINE_VERSION 7.2.4 with a history comment in config.py; an entry in
   plan/affected.py: a backtest sized by the loss at the stop with slippage above zero, engine before 7.2.4: "its
   position sizes were too large (the loss at the stop left the slippage out); every dollar figure changes".
2. E2-2 with E2-6: keep the first-met minute PER RULE (drop a rule's entry at the first minute it is not met; the
   record of a price exit uses only the entry of the rule that closed the trade); waited_for names every leg that was
   stale at any minute of the wait. The audit gets the same definition.
3. E2-4: a price condition met on the last known prices that is never carried out (the trade ends by another rule or by
   settlement while the condition stands). Record it. FIELD NAMES ARE FIXED (another engineer words them at the same
   time, from these names):
     trade["price_exit_unfilled"] = {"reason": <the rule: "stop_loss", "profit_target", ...>, "condition_ts": <ISO minute
       it was first met>, "waited_for": [<leg labels>], "level_pnl": <dollars the trade would have made at the level>,
       "beyond_level_dollars": <for a stop: how much worse than the level the trade ended, 0 when not worse; else 0>}
     figures["late_price_exits"] gains: "never_carried_out": <count of such trades>, "never_carried_out_stops": <count
       whose reason is a stop>, "never_carried_out_beyond_stop_dollars": <sum of beyond_level_dollars over the stops>.
   Existing keys of late_price_exits keep their meaning. A record made before 7.2.4 has none of the three new keys
   (absent = not recorded, never zero).
4. E2-3: the audit's recomputation of a late exit's condition minute includes the position's shares.
5. E2-5: one stated rule for the exit kind of a trade whose near leg settled on an earlier session and whose remaining
   legs a rule closed; engine and audit the same; say it in docs/PLAN_BACKTEST.md.
6. R2-4 (plan/affected.py:498): count the sessions of the source the record was tested on (intraday, end of day,
   modeled), not always the intraday option sessions.
7. The affected.py entry for R2-3: key "users-r1-A2", fixed in 7.2.3, a backtest with at least one trade closed by a
   price rule (target, stop and the like) that has no price_exit record: "may be affected: before engine 7.2.3 a target
   or stop was held while a leg had no fresh trade, and the record does not say when its level was reached".
8. E2-9 if time is left (words and counts only; the audit must agree). E2-8: do NOT change the ladder rule tonight; it
   goes to the owner as an open decision.

### assistant  (plan/toolkit.py, plan/result.py, plan/library.py, plan/worker.py THIS PASS, mcp_server.py, ai/**)   NOT insight.py, NOT stats.py this pass (see "words")
1. R2-1 (high): when the data identity changes during a run, calculate again (at most 2 more tries) until the identity
   is the same before and after; if it never is, store the record marked data_changed_during_run: true under an id of
   its own, say so in words on the result, and never reuse such a record (_reusable refuses it). Never file a record
   under an identity its calculation did not read.
2. R2-2 (high): the code fingerprint is fixed when the process starts (worked out at import, or taken from the
   environment variable the server hands its workers), never lazily from the files on disk. Each pool worker refuses a
   job (the existing CODE_CHANGED refusal) when its code is not the server's. _run_futures takes the fingerprint before
   the run. Show with a test that a result can no longer carry the fingerprint of code that did not calculate it.
3. R2-7: run_again_from must name a stored plan record of the same kind; otherwise run without the link and say so
   (do it in the toolkit so the page route and the tool both get it; if the only place is api/plan_api.py, give the
   exact patch in your report).

### words  (plan/insight.py, plan/stats.py and their tests; new tests test_v13_fix7_words_*.py)
1. E2-4 words: read trade["price_exit_unfilled"] and figures.late_price_exits.never_carried_out* (names above; "eng"
   writes them at the same time: build your tests on synthetic records). The "Targets and stops carried out late"
   finding says, when the count is above zero: how many stops (and targets) were reached on the last known prices and
   could never be carried out because a leg did not trade again, how those trades ended, and the dollars beyond the
   stop levels. A trade row's exit words say it too ("stop reached 10:04 on last known prices, never carried out;
   closed at 15:45"). Absent keys (records before 7.2.4): say nothing about them, never "0".
2. R2-3: a price-rule exit with no price_exit record (engines before 7.2.3) is never worded "on time" and never "fired
   at": "carried out HH:MM (whether its level was reached earlier is not recorded before engine 7.2.3)".
3. E2-7: measure first (the reviewer's calib.py). If blocks of four times the window for outcomes of fewer than 10
   sessions bring the miss rate of the 95% range to 5% within sampling error, make that change and give the entry for
   plan/affected.py as an exact patch in your report (a study with a range on a multi-session outcome of fewer than 10
   sessions: "its 95% range was slightly too narrow: it missed about 7 times in 100, not 5"). If it does not, change
   nothing and say what you measured.

### tools13  (futures/tools.py, account/tools.py, lab/tools.py and their guides)
1. R2-6: the assistant no longer receives the figures of spent holdouts (keep holdout_status), so that what its tool
   says is true.
2. R2-8: the page address carries the size exactly as computed (no rounding to 6 digits, no exponent form).
3. R2-9: store_record follows the same reuse rule as the toolkit, or the tests go through the path production uses.

### futures  (futures/** except tools.py and guide.py, api/futures_api.py, the futures pages)
1. R2-5: the due time of flat_at is the first such clock time at or after the trade's entry.
2. S2-3: the import preview says when a dataset of that id is already stored, how many stored bars the import would
   replace, and the commit needs an explicit confirmation to replace them (the page asks in words; never silent).

### account  (account/** except tools.py, api/account_api.py, the account page)
1. S2-1 (high): an unreadable rule_sets.json is never overwritten: saving and deleting refuse and name the file (or
   move it aside under a dated name first and say so); the list says the file cannot be read. Test with a damaged file.
2. S2-2: a Size that is not a number above zero runs nothing and says so beside the box; no fallback to 1; the address
   only ever carries a size that was read as a number.
