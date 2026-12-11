# W4 account: account-rules page and account simulator (users r1)

Triage: TRIAGE.md appeared at 06:30. My items are rank 5 / section A6 and the account-page list in the "annoying" section.
Sandbox: <scratch>/sandbox/account-w4 (with library; I copied b557c438a149 into it from the users
sandbox, read-only copy). Page build: <scratch>/dist/w4-account; server on 8857, started and stopped by me.
Scripts: <scratch>/w4acct/ (repro1-4.py, drive_acct.mjs, drive_mc.mjs).
The real data folder, port 8765, frontend/dist and git were not touched.

Files changed: backend/strata/account/rules.py, simulate.py, passrate.py; backend/strata/api/account_api.py;
frontend/src/pages/v13/Account.tsx, account/Outcome.tsx, account/api.ts; docs/ACCOUNT.md; tests/test_v13_account_api.py (one assertion
reworded for the new plain message); new tests/test_v13_fix4_account_inputs.py (18 tests).

Tests: the account files, fix3 account files, the new file, test_v13_int_tools.py and test_v11_toolkit.py: 162 passed.
Old-code proof: with rules.py put back to its HEAD version (it had no other changes), 3 of the new tests fail: all errors at once,
the 1e18 target and infinity/NaN. account_api.py is untracked and no earlier copy exists, so I could not run the API tests on the old route.
I checked those against the users' evidence and my own reproductions instead. `import strata.api.app` works and `pnpm typecheck` is clean.

## Rank 5 / ALL_ISSUES #1 (blocker): headline, strip and table disagree
- Reproduced: no, not on the current code. With the prop-trader's rules (intraday trailing $2,000 locked at 0, $1,000 daily limit, both
  breach choices) the route gives 3/61/2 with 4 undecided in the headline and in starts_by_day. The users' server code may have been older.
- Root cause (structural, as the triage says): the route computed the counts in passrate.pass_rate and computed the per-start rows a second time in
  `_example_paths`, so the two could disagree. The page's note "a row adds up to more than its starts" was also false: the not-decided
  starts are a subset of the stricter reading's passed, failed and still-open counts.
- Change: `pass_rate(..., per_start=True)` returns `starts_by_day` from the same rows as the counts. The route uses it, and
  `_example_paths` now only picks the examples from those rows. The assistant's tool does not ask for the rows, so its output does not
  grow. The table note now says the three counts add up to the starts and that Not decided is a subset (amber in the strip).
- Test: test_the_strip_and_table_rows_come_from_the_same_computation_as_the_headline, test_the_assistants_pass_rate_does_not_carry_every_start.
- Seen: drive_acct.mjs on b557c438a149 gives a headline of 3/60/3 and a table of 3/60/3.

## #9: the assistant led with 144/522 (the decided-only rate), the page with 145/570
- Root cause: the tool output has `decided`, `conservative` and `optimistic`, and nothing says which one the page leads with.
- Change: pass_rate adds `answer`, one sentence with the stricter reading's counts and rate, which says these are the page's lead
  figures and that `decided` counts only the starts both readings agree on. Test: test_the_pass_rate_says_in_one_sentence_...
- NOT verified through the assistant: whether the assistant now leads with it depends on its prompt (not my file).

## #5, #7, #8, #15, #20 and the hostile values in the brief (negative size, 999999999999999999, 1e400, drawdown -2000, unknown id)
- Reproduced (repro3.py before the fix, and the users' evidence): size -3 gave the per-trade message 15 times, and it said the opposite of the rule.
  1e400 (the page sends the text, and pydantic read it as infinity) was accepted. A target of 1e18 was simulated. Only pydantic's words were shown.
- Root causes: `Node` allowed inf/NaN and set no upper bounds. Size was checked once per trade inside compile_path. The body numbers
  were not checked in the API.
- Changes:
  - rules.py: `allow_inf_nan=False`. Every dollar field is at most $1,000,000,000 (MAX_DOLLARS) and every day count at most 100,000.
    `plain_message` turns pydantic's error types into "must be more than 0", "must be at most 1,000,000,000", "must be an ordinary number ...".
  - simulate.compile_path checks the size once ("size" path). The per-trade wording is corrected to "`contracts` must be more than zero".
  - account_api: `_check_inputs` collects EVERY problem (rules, size 0 < s <= 1,000, commissions, sizes; for Monte Carlo n_sims 100-20,000,
    horizon 1-2,520, block 1-250). It returns one 422 sentence starting "Nothing was run.", before any trade is read.
  - Page: the hint after an error now reads "Correct the fields named here", not "the rules above".
- Tests: test_a_size_that_cannot_be_simulated_... (6 values), test_impossible_rule_values_are_all_named_at_once_...,
  test_a_profit_target_beyond_a_billion_dollars_is_refused, test_rules_refuse_infinity_and_nan_..., test_monte_carlo_numbers_are_checked_...,
  test_compile_path_reports_a_bad_size_once_not_per_trade.
- Seen: repro3.py now gives 422 sentences for size -3, 1e400 and 1e18. The page shows "Nothing was run. size must be a number more than 0 and at most 1,000 ...".
- #5 "not decided" for a certain $808M loss: reproduced with repro4.py under EOD trailing plus a $1,000 stop_for_day daily limit, at size 1e6 and also at 1000.
  It is not a false "not decided". The kinder reading fills the daily limit's forced close AT the limit, and the stricter one at the bar's
  worst value. Those are the documented two scenarios, so the outcome really is not settled by the model. The defect was the stated reason
  ("order of prices"). judge() now names the forced-close fill when a daily stop caused the difference.
  Test: test_an_undecided_start_under_a_daily_stop_names_the_forced_close_fill_.... When both readings give the same rate, the headline no longer
  says "between 0.0% and 0.0%": it says the rate held under both readings and how many starts differed.
  NOT done: the kinder fill exactly at the limit ignores tick size. With thousands of contracts one tick is larger than the limit, so that fill
  is physically impossible. The account module has no tick size; this needs a design decision.

## #29: unknown result id
- 404 sentence without `list_research`: "There is no stored backtest with that id ... Choose a backtest from the list, or open the Library".
  The page says the id was not found as soon as it opens (testid account-unknown-backtest).
  Test: test_an_unknown_backtest_is_named_without_internal_tool_names. Seen in the drive.

## #14, #30, #33, #34: saved rules labelled "Strata example"
- Root cause: saving an example kept the example's `source`. Change: `_own()` relabels it on save and on listing: "your saved rule set “My 50K eval”,
  started from a Strata example (not any firm's terms)". The note that the numbers may still be the example's stays.
  Test: test_a_saved_rule_set_that_began_as_an_example_is_named_as_the_users_own.
- #14 jargon: INDEPENDENCE_NOTE is now plain words first, with the method names in brackets.

## Other page items fixed (wording/display; checked with drive_acct.mjs / drive_mc.mjs and the typecheck; no frontend unit test)
- #3, #18: the address is now ?backtest=<id>; ?result= is still read. I did not add stored page runs (`/account?run=`); that needs
  persistence the triage gives to the assistant engineer.
- #4: a "Short history" warning box right under the headline when the history is under 250 trading days. Seen: "only 66 trading days ...".
- #10, #32: with 15 or fewer passes the whole days are listed ("The 3 passing starts took 2, 4, 5 trading days.").
- #11, #31: the heading is built from the examples shown ("What did a typical pass, a typical failure and the quickest failure look like?").
- #12: "The daily loss limit ended none." when a fail-type daily limit is set and ended nothing.
- #24: `trading_days_to_fail` in pass_rate (test_failed_attempts_report_how_long_they_lasted), shown under "What ended the failed attempts?".
- #25: an interval 60 or more points wide reads "These data are too few to pin the rate down: ... runs from X to Y, which rules out very little".
  The numbers are kept.
- #13, #16, #23, #26 (in part): the Monte Carlo view now shows the simulation's days to pass and to fail. It adds one line on why it differs from
  history, and "Random seed 7: running it again gives the same figures". Seen in drive_mc.mjs. No chart was added.
- #19: the page scrolls to the top on open, and the intro says it is for evaluation or funded accounts, not an ordinary brokerage account.
- #2, #6, #17: a line under the list tells the user to describe their strategy on the Ask page, and the backtest page link says what it shows.
  A futures strategy form is not done (a feature).
- #21, #22: each list entry shows its date and id, so duplicates can be told apart. The duplicates are not merged and no subtitles were made
  (triage item for plan/library, not mine).
- #28: "Saved as “X”. Next time, pick it under “Start from”."

## Judged not a defect / not mine
- #27: the link from the result page (BacktestView.tsx) and the assistant's run cannot carry the rules. That is not my file: it needs the triage's
  `/account?run=` design.
- Assistant-side items (#9's prompt, the other groups' account mentions: $100,000 account on result pages) are not my files.

## NOT done
- The tick-size limit of the kinder forced-close fill (above). Monte Carlo chart. A futures strategy form. Saved, reopenable page runs.
- Remaining Monte Carlo jargon in montecarlo.py assumptions ("marks or mae/mfe", "censored"). Merging duplicate list entries.
- I did not run e2e (Playwright suite).

## PATCHES FOR OTHERS
1. frontend/e2e/zz_v13_account.spec.ts (owner: whoever owns e2e), because the wording changed:
   - line 50 old: `await expect(page.getByTestId("account-error")).toContainText("Correct the rules above");`
     new: `await expect(page.getByTestId("account-error")).toContainText("Correct the fields named here");`
   - line 58 old: `await expect(page.getByText("Saved as “E2E rules” in the data folder.")).toBeVisible();`
     new: `await expect(page.getByText("Saved as “E2E rules”. Next time, pick it under “Start from”.")).toBeVisible();`
2. frontend/src/pages/v12/BacktestView.tsx:277 (triage asks for the wording; optional param rename):
   old: `<Link className="link" to={`/account?result=${id}`} data-testid="bt-account-rules">Would these trades have survived an account's rules?</Link>`
   new: `<Link className="link" to={`/account?backtest=${id}`} data-testid="bt-account-rules">Would these trades have passed a prop-firm evaluation or funded account's rules?</Link>`
3. strata/plan/guide.py, account topic (assistant engineer): add "Lead with account_pass_rate's `answer` sentence (the stricter reading's counts,
   the figures the Account rules page shows); `decided` counts only starts both readings agree on."
