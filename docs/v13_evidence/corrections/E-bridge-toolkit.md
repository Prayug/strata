# Fixes E: bridge and toolkit (engineer E)

Started 04:19 PST. Findings in priority order: ai-bridge-1, ai-bridge-2, data-time-1, ai-bridge-3, ai-bridge-5, ai-bridge-6, ai-bridge-7,
ai-bridge-13, ai-bridge-11, ai-bridge-8, ai-bridge-9, ai-bridge-10, ai-bridge-14, ai-bridge-15.

## ai-bridge-1 (high): unconfirmed values of a withheld result counted as checked. FIXED
- Reproduced: p8_withheld_and_pending.py part (1): status done, figures_check {'checked': 3, 'not_found': []}.
- Root cause: `_tool_result` pooled every number of every tool result, `unconfirmed` subtree included; nothing told them apart.
- Change: `backend/strata/ai/claude_code.py` figures-check section (~:555-735): the pool is now kinded (`new_pool`: pct / frac / num /
  withheld / any); `numbers_in` with a pool puts everything under an `unconfirmed` key (any depth, so batch items too) into `withheld`
  only. `figures_check` lists a figure found only there under a new key `withheld` (present only when non-empty) and as not found.
  Page: `frontend/src/pages/v12/Conversation.tsx` FiguresCheck prints "N figures in this answer are taken from a withheld result,
  which failed a check and has no confirmed figures: ...".
- Test: tests/test_v13_fix_e_figures.py.
- Stored results: no calculated figure. Stored turns keep their stored figures_check (not recomputed); turns stored before keep a flat
  `_numbers` list, read as the lenient legacy kind `any` when a later turn of that conversation is checked.

## ai-bridge-2 (high): "Figures checked" passed wrong figures. FIXED IN PART (and the wording corrected)
- Reproduced: p7_figures_check.py: 'Plan 1 lost $5,256.00.' (real +5,256) -> checked; whole percentages 70.6% pass; 15k unread.
- Root cause: one flat pool of absolute values of every number of every tool result (the guide's text, ids, row numbers included),
  matched without sign or kind; % also matched any v/100.
- Change (claude_code.py): plan_guide results are not pooled; JSON keys that name things (result_id, id, batch, seq, session, trade,
  row, index, uses, consulted) are skipped; numbers are kept with their sign (JSON sign; in strings a minus or, for amounts, a word
  of loss/gain just before: lost, loss of, down, fell / made, gained, earned, profit of, up, rose); a written sign must match; a
  written percentage is looked for only among percentages (JSON keys named percent/pct/points/interval/rate, or numbers written
  with %) and fractions (keys fraction/share/probability, as v/100); 15k, $1.2M, 2.4x are read (lower-case m left alone: 15m is a
  bar size). Page wording changed from "Figures checked against the calculated results: N" to "N figures of this answer occur in
  the calculated results (matched by value and sign, not by which result they come from)".
- A study's statistics (keys mean, median, std, min, max, low, high, pNN, percentiles, mean_interval_95) are kind `stat`, matched by
  both percentages and plain numbers, because their unit is the measured value's (often a percent change): without this a correct
  "averaged 0.42%" would be reported as not found.
- After (scratchpad/fixes/E/p7_pool.py, the auditor's p7 with the kinded pool): 'Plan 1 lost $5,256.00.' -> not_found;
  whole % 10-99 pass 12.5% (was 70.6%); one-decimal % 2.9% (was 15.6%); whole numbers 10-999 21.1% (was 22.7%); whole dollars 0.9%;
  "about 15k" read (and correctly not found: no result near 15,000).
- NOT fixed (said plainly on the page now): which result / which quantity a figure belongs to ("Plan 2's net result was $5,256.00"
  still passes: that is plan 1's figure). Whole numbers 10-999 still pass about 1 in 5 (counts, strikes and trade figures are real
  numbers of the results). Attribution would need the answer parsed against result labels: not attempted.
- Test: tests/test_v13_fix_e_figures.py.
- Stored results: no calculated figure; stored figures_check of old turns unchanged.

## data-time-1 (high): same result id for different data. FIXED (fingerprint by engineer C2; engine part here)
- Reproduced before by C2; after C2's change in toolkit.py `_fingerprint` (it now hashes `store.dataset_version(sym)`), I re-ran
  findings/data-time/result_overwrite.py: run 1 83ead4f71a0f, run 2 d4f97130735f, both files kept: "same id for different data: False".
- Remaining root cause found here: the result id did not include the engine version, so once the lead bumps ENGINE_VERSION the same
  plan on the same data run again would write over the record calculated by the older engine (the brief requires it stay and be
  identifiable).
- Change: `backend/strata/plan/toolkit.py` `_run`: `rid = RS.plan_id(node, self._mark(node.symbol) + "|engine " + ENGINE_VERSION)`.
- Test: tests/test_v13_fix_e_toolkit.py::test_a_result_of_an_older_engine_is_not_written_over_...
- Stored results: none rewritten. A re-run of a stored plan now gets a new id (the old record stays readable under its own id);
  C2's fingerprint change already had that effect once.

## ai-bridge-5 (medium): two writers of one id share one temporary file. FIXED
- Reproduced: p9b (30 of 60 saves raised) before; after: p9b "0 saves raised; 0 of 60 checks missing/invalid"; p9 part B 0 raised.
- Change: toolkit.py `ResultStore.save`: `tempfile.mkstemp(dir=root, prefix=".<id><part>.", suffix=".tmp")`, write, `os.replace`,
  unlink on failure. `Toolkit.call`: last `except Exception` -> {"error": {"kind": "internal", "message": "`tool` failed inside Strata
  (ExcName); ..."}} with the traceback logged, never the Python message (no path) to the model.
- Test: tests/test_v13_fix_e_toolkit.py (two writers; internal error without the message).
- Stored results: no figure changes.

## ai-bridge-11 (low): `group` not a string raised. FIXED
- Reproduced via p9 part A before (2 of 25 raised); after: 0 of 25.
- Change: toolkit.py `_block`: refuse a non-string group with ToolError("invalid_arguments"); plus the catch-all above.
- Test: tests/test_v13_fix_e_toolkit.py::test_a_group_that_is_not_text_is_refused_in_words[chart_data|get_rows].

## ai-bridge-3 (medium): an exception in `_finish` left the turn running for ever. FIXED
- Reproduced: p1_unguarded_finish.py before (case A not finished after 12 s, case B row 'running'); after: A finished in 0.2 s as
  failed, B finished in 0.2 s and stored 'done' with its text, follow-up and new conversations accepted.
- Change (claude_code.py): `_run_turn` guards the first event too; `_finish` is now try/except/finally around `_finish_turn` (the
  old body): the finally always appends "done" and sets `finished` under `run["lock"]`; `_finish_failed` stores a turn not yet
  stored as failed ("Strata could not complete this turn (ExcName).") or keeps it in run["unsaved"]; a raising figures check leaves
  the answer standing without a figures line; the log print is wrapped in try/except (OSError, ValueError).
- Tests: tests/test_v13_fix_e_bridge.py (figures check raises; closed pipe under the print; storing raises).
- Stored results: none.

## ai-bridge-7 (medium): wrong reason (usage limit / not signed in). FIXED
- Reproduced: p3_wrong_reason.py cases 1-3 gave usage_limit / usage_limit / not_signed_in; after: failed / failed / failed, control
  (status rejected) still usage_limit with reset time.
- Change (claude_code.py `_execute`): the reason is read from the program's own words only: usage limit when the last usage line
  is 'rejected', or the result line says "usage limit|limit reached", or stderr says "usage limit"; not signed in when an api_retry
  said authentication_failed, or the result line / stderr says "not logged/signed in|please run /login|invalid api key". The
  bridge's own diagnostics are no longer searched; bare `rate.?limit` and `authentication` dropped.
- Tests: tests/test_v13_fix_e_bridge.py (retry then max turns; 'authentication' in stderr; rejected still a limit).

## ai-bridge-9 (low): Stop during the sign-in check waited for it. FIXED
- Reproduced: p2_stop_latency.py case 4: 7.8 s before; after: 0.0 s, stored stopped.
- Change (claude_code.py): `_signed_in_unless_stopped` runs `signed_in` in a helper thread and polls `run["stop_reason"]` every
  0.05 s; `_execute` returns the stop at once (the check finishes in the background and is remembered as before).
- Test: tests/test_v13_fix_e_bridge.py::test_stop_during_a_slow_sign_in_check_is_acted_on_at_once.

## ai-bridge-8 (low): an answered program that does not exit held the conversation. FIXED
- Reproduced in my test against the old code path by reading (p5_lingering.out shows stop() {'stopped': False} and still running 12 s
  later); after: the turn is finished well under 15 s and stored done.
- Change (claude_code.py): `ANSWERED_EXIT_SECONDS = 10.0`; the result line notes `answered_at`; `_watch` ends the process group
  (`_end_all`, no reason recorded) of a program still alive 10 s after its complete answer; `_terminate` with "stopped" on an answered
  run still returns False (the answer is not stopped; the existing test pinning that is unchanged) but now ends the lingering program.
- Tests: tests/test_v13_fix_e_bridge.py (lingering ended by the watcher; Stop after the answer ends it).

## ai-bridge-6 (medium): a backtest with no trade shown as withheld. FIXED (card, library list, conversation event); result page not
- Reproduced: p13_empty_backtest.py before (page headline "Withheld as unconfirmed...", card status withheld, why "a check of this
  backtest failed"); after: page headline and card `why` are the record's own "no trade, because no session met the entry
  conditions", card status 'empty'.
- Change: `backend/strata/plan/library.py` `public_head` replaces the headline only when status is not confirmed/empty;
  `_result_entry` keeps status 'empty' (the list's ui.tsx shows WITHHELD only for status 'withheld', so it shows the true headline);
  `card_of` returns status 'empty' with `why` = the record's headline. `frontend/src/pages/v12/ResultCard.tsx`: a card with status
  'empty' reads "No trades: <headline>" (data-status="empty"), never "Withheld". `pnpm typecheck` passes.
- NOT changed (outside my files): the result page /r/<id> (`library._base_view` gives status 'withheld' to any non-confirmed record
  and Result.tsx renders its Withheld block; `insight.withheld_reason` falls back to "a check of this backtest failed"). Fix would be:
  in insight.withheld_reason return the record's headline for status 'empty', and in Result.tsx render status 'empty' without the
  word withheld. api.ts types say status "confirmed" | "withheld" (runtime now also "empty"; I cast in ResultCard rather than edit api.ts).
- Test: tests/test_v13_fix_e_library.py.
- Stored results: no figure; stored 'empty' backtests now display as no-trade (the snapshot holds none).

## ai-bridge-10 (low): pending tool server throws away a derived figure. NOT A DEFECT (deliberate, pinned)
- Reproduced as described (p8 part 2). But the behaviour is the designed rule, documented in `_judged`'s docstring and pinned by
  tests/test_v12_claude_code.py::test_while_the_tools_start_a_follow_up_that_only_uses_earlier_results_is_kept ("A follow-up that
  brings a figure no earlier result holds is still refused"): when the program began without Strata's tools and called none, a
  figure no result holds cannot be told apart from an invented one (the model may have answered without tools because they were
  not there). The check cannot know a figure was derived. Changing it is a product decision, not a correction; left as is.

## ai-bridge-13 (medium, suspected): resume of a session the program never saved. NOT FIXED
- Not reproduced: it needs the real Claude Code program (forbidden here), and the texts it prints for `--resume` of an unknown id
  and `--session-id` of an id in use are not known/verified. A fallback keyed on guessed message texts could not be tested against
  the real program. Fix when it can be checked: on a failed turn whose result line says the session is unknown / in use, rotate
  `claude_session` to a new uuid and clear `claude_started` (and say so in the turn's diagnostics), then retry once.

## ai-bridge-14 (low, suspected): largest tool results may exceed Claude Code's per-call limit. NOT FIXED
- Not reproduced (needs the real program; the 25,000-token figure is the auditor's memory). Lowering `Limits.rows` from 500 and
  sending one copy of each result changes what tools return to every client; without the real limit measured it would be a guess.
  Fix when measurable: cap get_trades/get_rows at 100 rows a call, and keep every result under about 40,000 characters.

## ai-bridge-15 (low, suspected): remembered pids signalled without checking identity. FIXED (outside pids); killpg part not
- Not reproducible naturally (pid reuse within a turn); reproduced with test doubles of os.kill / the start-time reader.
- Change (claude_code.py): `_started(pid)` reads `ps -o lstart= -p pid`; `_note_outside` notes each new outside pid's start time in
  `run["outside_started"]`; `_signal_all(..., started)` signals a remembered pid only when `_same_process` (start time unchanged; a pid
  with no noted time is signalled as before), and forgets it otherwise. `_end_all` passes the noted times.
- Not changed: `os.killpg(pgid)` after the program is reaped (a new group leader with the very same pid is needed for harm; telling
  it apart would need the group's members listed and dated). Left as is.
- Tests: tests/test_v13_fix_e_bridge.py (number given to another process not signalled; start time of this process read).

## Tests run (final, after the last change)
- `cd backend && .venv/bin/python -m pytest -p no:warnings -q tests/test_v12_claude_code.py tests/test_v12_ask_api.py
  tests/test_v13_fix_e_figures.py tests/test_v13_fix_e_bridge.py tests/test_v13_fix_e_library.py tests/test_v13_fix_e_toolkit.py`
  -> 89 passed (exit 0).
- Earlier in the session, on this code minus only the `stat` kind: tests/test_v11_mcp.py test_v11_toolkit.py test_v11_toolkit_backtest.py
  test_v12_tools.py test_v12_lib_api.py test_v12_fill.py test_v12_plan_execution.py test_v12_shutdown.py test_v121_claude.py
  test_v13_fix_c2_fingerprint.py test_v11_guide.py test_v11_heldout_tool.py -> 357 passed; test_v12_library.py -> 37 passed;
  test_v12_owner_watch.py test_v11_toolagent.py test_v11_posteval_plan.py test_v121_server.py test_v121_desktop.py
  test_v13_account_tools.py test_v13_fix_d_local_origins.py (+ the bridge set) -> all passed, 1 skipped.
- One transient failure seen once in test_v12_ask_api.py::test_a_changing_request_sent_by_a_page_of_another_site_is_refused while
  engineer D was editing app.py; it passed on every later run.
- `pnpm typecheck` in frontend: passes.
- Regression tests: the new tests encode the auditors' reproductions (which failed on the old code as recorded above); I could not
  run them against the old code (git is read-only here), so "fails before" rests on the auditors' scripts run before my changes.

## Files changed
- backend/strata/ai/claude_code.py, backend/strata/plan/toolkit.py, backend/strata/plan/library.py (all mine)
- frontend/src/pages/v12/Conversation.tsx, frontend/src/pages/v12/ResultCard.tsx (mine)
- New: backend/tests/test_v13_fix_e_figures.py, test_v13_fix_e_bridge.py, test_v13_fix_e_library.py, test_v13_fix_e_toolkit.py
- No edit outside my ownership. Note: engineer C2 edited my toolkit.py `_fingerprint` (data-time-1); I left that change as it is.
- ENGINE_VERSION not changed. No stored result rewritten.
