# w7-futures, users r2 pass (08:23-08:40, 2026-12-11)

Sandbox: a cp -Rc copy of sandbox/users2 at scratchpad/sandbox/futures-r2 (users2 was not written). Sandbox server (mine, port 8867,
stopped at the end) on the working tree with the scratch build scratchpad/dist/futures-w7.

## A2 / C-5: the futures account went through zero and nothing said so (blocker): REAL, FIXED (both sides)
- Reproduced: /r/5d035b108081 and /r/7938e842d0b7 (stored, engine 7.2.3): equity from 50,000.0 to -1,147.0 on 2026-12-10;
  max_drawdown_dollars 53,105 with no percentage; plan.account {"equity": 50000.0} with nothing saying it was the default; no
  word on margin anywhere.
- Root cause: the record keeps the equity series and the figures but nothing reads them for the account's state; the stored plan is
  re-dumped with the default filled in (futures/plan.py plan_json), so even run.job could not tell a default $50,000 from a given one.
- Change (the record is read, never rewritten; no figure, trade or count changes):
  - backend/strata/futures/run.py: `account_state(rec)` worked out at read time: `start`, `start_is_default`, `start_known`,
    `start_words`, `drawdown_percent` (max_drawdown_dollars / start, closed trades), `drawdown_basis`, `wiped_out` = {date, equity,
    trade_id, time} (closed trades in exit order, conservative convention, as engine.summarise counts the fall), `after_wiped_out`
    (ids of trades entered at or after that moment), `later_trades`, `later_net`, `wiped_words` (says "later trades could not have
    been placed"; when there are later trades it says they are still in the figures and marked), `margin_note` ("Margin is not
    modelled: ..."). `start_given(payload)` and `rec["account_start_given"]` for new runs; `DEFAULT_START` from types.Account.
  - backend/strata/futures/plan.py: `job_payload(node)` = {"plan": plan_json(node), "account_start_given": "equity" in
    node.account.model_fields_set} for backtests (the callers are not mine: PATCHES below).
  - backend/strata/futures/web.py result_page: `account` on every confirmed backtest; the wipe-out sentence leads the headline;
    each trade row carries `after_wiped_out`; notes gain "Starting balance: ..." and the margin note (shown in "What exactly was
    calculated?").
  - Page (BacktestPage.tsx, api.ts, futures.css): the account lede says "(Strata's default, not given in the plan)" or, on a record
    that cannot tell, "(Strata's default)"; the wipe-out sentence above the chart; starting balance, fall as % of the starting account
    and the margin note under the chart; "Largest fall from a peak $53,105.00, 106.2% of the starting account"; trades after zero are
    marked "after zero" in the # column and the list's lede says they could not have been placed and are still in the figures.
- Older records (made before account_start_given): start_is_default = start equals Strata's default, start_known false, and the
  words say the record cannot tell whether the plan wrote the same figure (never claims "not given in the plan").
- Seen fixed on the copy of the sandbox: /api/futures/results/5d035b108081 headline now begins "The account was wiped out on 10 Dec
  2026: closed trades took it from $50,000 to -$1,147 (trade 66); later trades could not have been placed, and as this was the last
  trade of the test, none is in the figures."; account.drawdown_percent 106.2; the page (drive.mjs, text) shows the lede, the
  wipe-out line, "Starting balance: $50,000, Strata's default (...)", "106.2% of the starting account" and the margin note.
  (drive.mjs screenshots came out blank apart from the top bar; the page text was read instead.) No console errors.
- Tests: backend/tests/test_v13_fix7_futures2_account.py, 10 tests; 9 of the 10 fail on the pre-fix snapshot code (snap_r2 copied to
  scratchpad/fut2_pre), the 10th (job_payload) errors there too. Pass now.

## A14 (my parts): REAL, FIXED
- "Broken on 76.6% of 128 trade dates" for 64 dates x 2 levels (reproduced on stored 29c79759d72c, 4d50afb4230f, e53545c3be66):
  run._headline counted rows (side-days) as trade dates and led with reversal. Now "Broken on 76.6% of 128 side-days (64 trade
  dates); of the breaks, continuation first 42.1% and reversal first 57.9% (95% interval ...)". Stored records get the same words
  when read (web.result_page says the level_break headline again from the record's own figures and rows; record not written).
- "132 trades compared" on a 66-trade page: result_page adds check.trades_compared_words "66 trades × 2 conventions, 132 compared"
  (or the two counts when they differ); common.tsx prints it (falls back to the old words on an older server). Seen: API of
  5d035b108081 gives "66 trades × 2 conventions, 132 compared".
- Baseline drawn across the "broken" and "reversal" bars: StudyPage draws the hairline only when every bar is the baseline's own
  measure (driftless_continuation_percent -> continuation_percent, break_even_percent -> target_first_percent); otherwise the bars of
  that measure carry "baseline X%" in their note. On 29c79759d72c (bars: broken, reversal) no hairline is drawn now; the lede still
  states the 16.7% baseline in words.
- Import check: quality.report adds `bars_outside_regular_hours` and the warning "no bars outside 09:30-16:00 New York: the file
  holds regular hours only, no overnight session, ..." (at 300 bars or more). The page no longer calls short sessions "early closes"
  (common.tsx: "N trade dates in the period end before 17:00 New York (an early close, a halt, the unfinished last date, or bars the
  file does not hold); Strata reads this from the bars, not from an exchange calendar").
- Tests: test_v13_fix7_futures2_words.py (side-days, stored record read and not rewritten, conventions words, regular-hours warning);
  each fails on the pre-fix code except the one-level guard (by design it passes on both).

## B5 (my part): REAL, FIXED
- web.distance_dollars(plan) / result_page `distance_dollars`: each distance of the plan in dollars a contract for the plan's
  contract and its mini or micro ("The continuation distance: 10 points (40 ticks) = $500 a contract on ES, $50 on MES"); percent
  and ATR distances are said to have no fixed dollar value. Shown in "What exactly was calculated?". Seen on 29c79759d72c's API.
  Test in test_v13_fix7_futures2_words.py (fails pre-fix: no such function).

## D2 (part): REAL, labels fixed
- The trade table's Costs column is labelled "Costs (commission + slippage in the fills)"; the trade panel says the points and ticks
  are "at the fill prices". Not done: a commission-only column, exact cents in the ledger, a drawdown column, 17:00 vs 18:00.

## B8 (part): REAL, wording fixed
- "short history (under 250 trade dates, about a year)" read as if a year were stored. Futures.tsx now says "That is a short history:
  67 trade dates, where a year is about 250." (seen on the sandbox /futures page); the result page's sample line says the same way
  (common.tsx). Not done: one consistent instrument list, examples in points, an overnight session, imported series in the headline.

## Note on this file
This file replaces the review pass's w7-futures.md (the brief named this path); its earlier content is not kept here.

## Stored results affected
None in figures, trades or counts: every change is words or fields worked out when a record is read. No affected.py entry needed.
Words that change when read: every futures backtest (account block, notes; headline only when the account reached zero:
5d035b108081, 7938e842d0b7 in the users' sandbox), every level_break study (headline wording).

## Tests run
- New: test_v13_fix7_futures2_account.py (10) + test_v13_fix7_futures2_words.py (6) = 16 passed; 15 of 16 fail on the pre-fix code.
- Related, all passed: test_v13_futures_api, fix4_futures_page, fix6_futures_empty_page, fix7_futures_cut_and_import,
  futures_plan_tools, futures_studies_families, fix3_futures_review, fix4_futures_sides_and_times, fix6_reporting,
  futures_data_store with the two new files: 144 passed. `python -c "import strata.api.app"` ok; `pnpm typecheck` ok.
- With the PATCHES below applied in a scratch copy (scratchpad/futw7-patch): futures_plan_tools, fix7_futures_cut_and_import,
  fix6_reporting, fix3_futures_review, futures_api, fix7_futures2_account passed (72); fix4_tools13_w5, int_b, int_tools,
  fix3_account_overnight passed (37); tools.brief of 5d035b108081 leads with the wipe-out and carries account + margin note.
- Browser: e2e/zz_v13_futures.spec.ts on a tree snapshot with the scratch build (PW_CHANNEL=chrome, E2E_DIST, port 8869): 3 passed
  (run twice, the second after the last page edit).
  It covers no result page, so none of it needed an update.

## NOT done
- The assistant's tool output (tools.py brief) and the production run path (plan/toolkit.py) are not mine: PATCHES below. Until
  they are applied, the brief does not say the wipe-out/margin/start, and new runs cannot record account_start_given (their pages
  say "Strata's default" without "not given in the plan").
- No browser spec for the futures result page (the e2e seed holds no futures result); verified with drive.mjs text instead.
- A14: "early close" from an exchange calendar (Strata has none; the wording no longer claims it); A14's after_break_bar option is
  owner backlog. The rest of B8, D9, the rest of D2: not reached.

## PATCHES FOR OTHERS (exact; tested together in scratchpad/futw7-patch)
1. backend/strata/futures/tools.py (run):
   old: `        raw = RUN.job({"plan": P.plan_json(node)}, store)`
   new: `        raw = RUN.job(P.job_payload(node), store)`
2. backend/strata/plan/toolkit.py (_run_futures):
   old: `        raw = self.runner.run(node.kind, {"plan": _fp.plan_json(node)}, seconds)`
   new: `        raw = self.runner.run(node.kind, _fp.job_payload(node), seconds)`
3. backend/strata/futures/tools.py (brief), after `    out = {k: rec.get(k) for k in keys}` insert:
```
    if rec.get("kind") == "study" and rec.get("status") == "confirmed" and ((rec.get("plan") or {}).get("measure") or {}).get("type") == "level_break":
        from strata.futures.run import headline as _said
        out["headline"] = _said(rec)  # users r2 A14: side-days and continuation first, for records stored before (words only)
    from strata.futures.web import distance_dollars
    out["distance_dollars"] = [d["words"] for d in distance_dollars(rec.get("plan"))]  # users r2 B5
```
4. backend/strata/futures/tools.py (brief), after `        out.update(_exits(rec))` insert:
```
        from strata.futures.run import account_state
        acct = account_state(rec)  # C-5 (users r2 A2): read from the record, as on its page; no stored figure changes
        if acct is not None:
            out["account"] = {k: acct[k] for k in ("start", "start_is_default", "start_words", "drawdown_percent", "drawdown_basis", "wiped_out",
                                                    "after_wiped_out", "later_trades", "later_net", "margin_note")}
            if acct["wiped_words"]:
                out["headline"] = f"{acct['wiped_words']} {out.get('headline') or ''}".strip()
```
5. backend/strata/futures/tools.py (brief), after
```
    if cut_by_data_end(rec):
        out["notes"] = [*(out["notes"] or []), END_OF_DATA_NOTICE]
```
   insert:
```
    if out.get("account"):
        out["notes"] = [*(out["notes"] or []), f"Starting balance: {out['account']['start_words']}.", out["account"]["margin_note"]]
```
6. get_trades (tools.py, not mine) could carry `after_wiped_out` per trade from `account_state(rec)["after_wiped_out"]`: not drafted.

## Browser tests affected
None changed. zz_v13_futures.spec.ts: 3 passed on the change.
