# Held-out users r2, BACKEND pass, key "account" (2026-12-11 08:23-08:37 PST by `date`)

(The review-pass report that was in this file before is kept, byte for byte, in fixes/w7a-account.md.)

Git read-only. Real data folder and port 8765 untouched. Nothing built into frontend/dist: builds went to $S/dist/account-r2.
Sandbox: $S/sandbox/acct-r2 (cp -Rc of sandbox/users2; users2 never written). Servers I started: :8856 (sandbox server on acct-r2,
stopped by me), :8858 (Playwright's throw-away server, two runs, stopped by Playwright). Browser runs on tree snapshots
($S/acct-r2w/snap.sh, a copy of w7acc-snap.sh with my dist and port). Hand checks and outputs: $S/acct-r2w/.

Files changed: backend/strata/account/passrate.py, backend/strata/account/montecarlo.py, backend/strata/api/account_api.py,
frontend/src/pages/v13/account/{Outcome.tsx,api.ts}, frontend/src/pages/v13/Account.tsx, docs/ACCOUNT.md,
frontend/e2e/zz_v13_account.spec.ts (one test added, comment "fix7 account2"), new backend/tests/test_v13_fix7_account2_survival.py.

## A6: -$239.51 (page) against -$222.76 (account_simulate) for "the same moment". REAL as a contradiction on the page; BOTH FIGURES ARE RIGHT.
- Reproduced on acct-r2 with the risk-manager's rules ($100,000, trailing intraday $9,663, no target, commission 0; $S/acct-r2w/rules.json):
  `st.py account_simulate` (start 19 Jan 2024): failed 10 Dec 2026, failing_day_result -222.76 (day start 90,916.24, threshold 90,693.48).
  `st.py account_pass_rate`: failing_day_result median -239.51, p25 -239.51, p75 -239.51, worst -239.51, best -222.76, 12 failures.
- By hand ($S/acct-r2w/byhand.py: an independent loop over the 713 stored trades, mae/mfe at mid, high first): every failed start's figure
  equals the engine's. 19 Jan 2024: peak 100,356.48 (trade 1's mfe 356.48), threshold 90,693.48, -222.76. 25 Jan 2024: -235.97. The ten
  starts 26 Jan to 12 Feb 2024: -239.51. So the page's -239.51 is the median of 12 different accounts and the tool's -222.76 is the day-one
  start's own: different starts, not the same moment. Both already come from ONE function (simulate._run's failing_day_result) through
  judge(); there was nothing to merge. The defect was the page's sentence (a quartile sentence over 12 values that hid -235.97 and -222.76).
- Change (passrate.py): failing_day_result also carries `values` (each figure with its starts), `all_on_one_day` and `words`; the page shows
  `words`: "All 12 failures fell on 10 Dec 2026: that day's trading came to -$239.51 for 10 of them, -$235.97 for the start of 25 Jan 2024
  and -$222.76 for the start of 19 Jan 2024. Each start is a different account: ..." (seen on the sandbox page). New `drawdown_basis`
  (shown in "What limits this answer?"): this page follows equity with open results (at mid prices for stored options backtests), the
  backtest page's largest fall is closed trades at the end of each day; the same dollar figure can survive there and fail here.
  The backtest page's own drawdown tile label is the backtestpage engineer's (LEAD A6 label), not done here.
- Tests: test_the_failing_day_result_is_listed_start_by_start_and_matches_the_single_account_of_that_start,
  test_one_failing_day_value_for_every_start_is_said_once, test_the_drawdown_basis_is_said_against_... FAIL WITHOUT THE FIX (seen: run on a
  copy of backend/ with HEAD's passrate.py and montecarlo.py, $S/acct-r2w/be_old: all 7 tests of the file then existing failed).

## A4: no profit target. REAL (reproduced: same rules, old output led "passed 0 times ... 0%" with interval and "if every one had passed").
- Root cause: passrate always built a pass-rate headline, interval and censored range, whatever the rules; the page rendered them.
- Change (server): `answer_kind` = "survival" when profit_target is None, else "pass_rate". In survival `pass_rate` holds survival counts
  (answer_kind, starts, failed, survived_to_end_of_data, still_running, still_running_starts, failed_by_rule, all_failed_on,
  kinder_reading_failed, words); pass_rate_percent and pass_rate_range_over_censored_percent are removed from both readings, from the
  commission/size sensitivity rows and the control; interval_95 is null and interval_is says why; `answer`, `censoring`, `not_decided`
  have survival wording. Real case now: "...survived to the end of the data 701 times and failed 12 times (12 by the drawdown limit; all 12
  failed on 10 Dec 2026). The rules have no profit target, so no start can pass and no pass rate is given. Surviving to the end of the
  data is not passing: the late starts had only a few days left in which to fail."
- Page (follows answer_kind only): leads with pass_rate.words; no interval paragraph, no censored-range line, no "Passed" column, no
  "How long did passing take?", strip legend without green; Monte Carlo says "X% failed and Y% were still open ... no account can pass",
  no Passed bar (seen on the sandbox page after clicking Run: "4.9% of the simulated accounts failed and 95.1% were still open after 250
  trading days").
- Effective blocks never a dash: the server writes the number into interval_is ("only about N independent pieces"); the one-sided bound's
  method prints "1 independent blocks" style via round(.,1):g instead of "1.0".
- Monte Carlo on fewer than 30 trades: montecarlo.py `few_trades` sentence (FEW_TRADES = 30); the page shows it as a Problem.
- "The quickest failure" when every failure fell on one day: account_api labels it "The latest start that failed (every failure fell on
  the same day)" (seen on the sandbox page).
- Tests (all in test_v13_fix7_account2_survival.py, 8 tests, all fail without the fix as above): survival answer and no rate anywhere;
  pass-rate answer unchanged with a target; the tool's say_first; effective blocks number; few_trades. The example label has no test
  (API route needs a stored backtest; seen on the sandbox page only).

## D5 (part): "Some of them have no box in this form" now names the fields (Account.tsx droppedNames). Typechecked and built only: I found
no valid rule field without a box to drive it in a browser test, so it is NOT browser-verified.

## Tests run
- backend: test_v13_fix7_account2_survival.py (8), test_v13_account_*.py (70), fix3_account_calendar, fix3_account_interval,
  fix4_account_{denominator,failures,inputs}, fix4_tools13_{users,w5}, int_tools, v11_toolkit, fix7_account_rulesets: 191 passed;
  test_v13_fix7_tools13_review2.py: 11 passed. `import strata.api.app`: ok. `pnpm typecheck`: clean after the last edit.
- browser: e2e/zz_v13_account.spec.ts on a snapshot with $S/dist/account-r2: 7 passed (twice; the second after the last page edit). The
  new e2e test was not run against the old build.

## Stored results affected
None. Account answers are computed on request and not stored; no trade, figure or count of a backtest changed. No affected.py entry.

## NOT done
- A4 "time counted in trading days of the calendar" (51 traded Mondays read as 51 trading days): not reached. It needs exchange sessions
  between start and end per start; `trading_days` must stay days traded (min/max_trading_days rules count those).
- D5: starting balance following the backtest's account, short stored-rule links, the size sweep: not reached.
- Monte Carlo "filtered after looking" is said in the few_trades sentence only as a possibility; Strata cannot know it.

## PATCHES FOR OTHERS
backend/strata/account/tools.py (tools13): the rule given to the model still says "its rate is over every start" for a survival answer.
OLD:
        head = {"say_first": say, **{k: v for k, v in head.items() if k != "say_first"}, "rule": SUBSET_RULE}
NEW:
        head = {"say_first": say, **{k: v for k, v in head.items() if k != "say_first"},
                "rule": SURVIVAL_RULE if head.get("answer_kind") == "survival" else SUBSET_RULE}
and after the SUBSET_RULE assignment add:
SURVIVAL_RULE = ("Lead with `say_first`: the rules have no profit target, so no start can pass and no pass rate is given. Say how many starts "
                 "failed and how many survived to the end of the data; never call surviving to the end of the data a pass.")
(The tool already returns answer_kind at the top level and the survival say_first; this only fixes the instruction text.)

## Browser tests affected
zz_v13_account.spec.ts: one test added ("an account with no profit target is answered as survival, with no pass rate anywhere on the
page"); no existing test changed.
