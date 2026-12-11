# W5 account (second pass): account-rules page and account simulator

Sandbox: <scratch>/sandbox/account-w5 (with library; I copied e4f697257a4f.json and .head.json
into it from the users sandbox: a read of the users sandbox, which was not changed). Page build: <scratch>/dist/w5-account
(vite build --outDir). Server: port 8858, started and stopped by me. Scripts: <scratch>/w5acct/
(drive_link.mjs, drive_form.mjs, drive_run.mjs, drive_mc.mjs, url.txt), <scratch>/w5_args.json, w5_before.json, w5_after.json.
The real data folder, port 8765, frontend/dist and git were not touched.

Patches addressed to my files in the w4 reports: none (I checked the PATCHES FOR OTHERS section of all nine).

Files changed: backend/strata/account/passrate.py, simulate.py, montecarlo.py; docs/ACCOUNT.md; frontend/src/pages/v13/Account.tsx,
account/Outcome.tsx, account/api.ts; tests/test_v13_account_passrate.py (one assertion: `decided` changed shape);
new tests/test_v13_fix4_account_denominator.py (3 tests, one is a Hypothesis property) and tests/test_v13_fix4_account_failures.py (4 tests).

Tests: account (all test_v13_account_*, fix3, fix4 files), test_v13_int_tools.py, test_v11_toolkit.py, test_v13_fix4_tools13_users.py,
test_v13_fix4_tools13_w5.py: 182 passed. Old code: with HEAD's passrate.py, simulate.py and montecarlo.py in a scratch copy of the package
(<scratch>/w5old), 5 of the 7 new tests fail (the one that passes checks that a key is absent).
On that old code the synthetic path gives a decided rate of 80.0% against the readings' 57.14% and 71.43%: the defect, reproduced by hand.
`import strata.api.app` works; `pnpm typecheck` is clean.

## Specific 1: the pass rate's denominator (verifier; ALL_ISSUES #9)
- Reproduced: st.py account_pass_rate on e4f697257a4f with the verifier's rules (pr_args.json): decided 144/522 = 21.62%, conservative 145/570
  with 2 running = 20.28%, optimistic 20.42%. The decided rate lay above both readings, as the verifier said.
- Root cause: `_summary` gave a full rate (`_rate`) over the decided starts only. "Decided" means the two readings agree in everything (status,
  rule AND day), so starts that fail under both readings on different days, or with different daily-limit stops, were dropped from that rate's
  denominator. 49 starts were dropped, nearly all failures, so the rate went up. The output had three rates and did not say which one to lead with.
- Change (passrate.py): the denominator is defined once, in a new block `pass_rate`: every start, less only the starts still running when the
  data ended. Those are counted (`still_running`) and named (`still_running_starts`, up to 60). Also: `denominator`, `denominator_is`, and
  `pass_rate_percent`, which is the stricter reading's rate. `bounds_percent` is [min, max] of the two readings' rates over the same starts, so the
  headline lies inside its bounds by construction. `if_still_running_all_failed_or_all_passed_percent` uses every start as the denominator.
  `decided` is now counts only: passed, failed, unresolved_censored, not_decided, not_decided_with_the_same_ending_under_both, plus `is`.
  No rate over part of the starts exists anywhere in the output. The `answer` sentence is built from `pass_rate`. It names the still-running starts,
  says "145 of the 715 starts that ended within the data passed, 20.28%", gives the two readings' range, and gives the range if every running start failed or passed.
  `control` carries `pass_rate`. The page's lead now says the denominator ("145 of the 715 starts that finished passed, 20.3%"). It takes its
  "between" bounds from `pass_rate.bounds_percent`, so the order is right even when the kinder reading is lower. Under the strip it says the rate
  leaves out only the N still-open starts and names them (10 or fewer listed; otherwise the first and the last).
- The tools engineer adapted tools.py to this while I worked: account_pass_rate now takes `pass_rate` as its `headline` and uses `answer` as
  `say_first`. I did not edit tools.py.
- Test: test_v13_fix4_account_denominator.py. A synthetic path "TLTWWWWWW" (one-bar trades, trailing intraday $500, target $300), worked by
  hand in the test's comments: stricter 4/3/2 = 57.14%, kinder 5/2/2 = 71.43%, old decided-only 4/1 = 80% (absent now). A Hypothesis property
  over random T/L/W paths: passed + failed + running = starts = denominator + running, and the headline is inside its bounds.
- Seen: w5_after.json: pass_rate 145/570/2, denominator 715, 20.28%, bounds [20.28, 20.42], running starts 2026-12-09 and 2026-12-10. On the page
  (drive_link.mjs): "between 20.3% and 20.4% ... The stricter reading passed 145 times, failed 570 times and was still open ... 2 times: 145 of the
  715 starts that finished passed, 20.3%". Note: the verifier's "2026-12-10 and 2026-12-11" are on the verify-r1 rerun. My sandbox's copy of
  e4f697257a4f ends 2026-12-10.
- What changes for a stored answer: stored assistant answers keep their text. The one that quoted 21.62% still says it. Asked again, the tool
  leads with 20.28% (between 20.28% and 20.42%), and the page has always led with the stricter reading. No stored pass-rate record exists
  (page runs are not stored), so no record changes and no affected.py entry is needed. Any code or prompt that read `decided.pass_rate_percent`
  gets nothing now. tools.py's `_mark_subset` already copes, and I found no other reader (grep over backend/strata, frontend/src, tests).

## Specific 2: address parameters ?backtest=&rules=&size= (ALL_ISSUES #3, #18, #27 in part)
- Change (Account.tsx): `linkedQuestion(params)` reads `rules` (JSON) and `size` when the page opens. With a backtest it fills the form
  (fromRules), sets the size, and runs exactly the link's rules object once, so a field the form has no box for still takes part. A note says the
  page was opened from a link. If the form cannot hold some value (deep comparison with toRules(fromRules(rules))), the note says that running again
  from the form would leave those values out. Rules that are not a JSON object: a Problem "The link's rules could not be read ... nothing was run".
  After every run that answered, the page writes ?backtest=&rules=&size= into the address (replace), so reopening or sharing it runs the same question again.
  This also corrects #3 and #18 without stored runs; the run is deterministic, seed 7.
- Seen: drive_link.mjs opens the link with the verifier's rules: the form is filled (50000 / 3000 / 5 days / trailing_end_of_day 2000 locked at 0
  / daily 1000 stop_for_day), the run is automatic, and the lead is as above. A bad link shows the problem and no outcome. drive_form.mjs: with
  an extra unknown key the note warns, and the server refuses the key in words. drive_run.mjs: a manual run at size 0.5 rewrites the address;
  reopening it gives the identical lead, with size 0.5 and the linked note.
- Test: no frontend unit-test runner exists (only Playwright). I propose the e2e test below (PATCHES FOR OTHERS).

## Specific 3: `subtitle` in the backtest dropdown (#17, #21, #22 in part)
- Each option now reads "title — subtitle · symbol · date · id". The subtitle is the library's own field (plan/library.py) and is omitted when empty.
  It is read as `(e as Entry & {subtitle?: string}).subtitle`, because v12/api.ts's Entry type lacks it (see patches).
- Seen: drive_link.mjs OPTIONS, e.g. "Strategy E's sessions: Strategy C (put), gross — buy 1 put at the at-the-money strike · SPY · 2026-12-07 · 9c6fe6a95730".

## Further items fixed
- #12 (failure reasons one line: "one big day or a slow bleed?"): simulate._run returns `failing_day_result`: the trading result of the
  day a drawdown or daily-limit failure ended, before any payout that day; None otherwise. pass_rate summarises it (`failing_day_result`:
  median, p25, p75, worst, best, failures, `is`). The page adds: "On the day an attempt failed, the day's trading came to -$190.70 at the
  median (the middle half -$336.08 to -$97.55, the worst -$1,122.10), against a drawdown allowance of $2,000.00." The `is` text says that the
  simulator closes the account at its threshold, so that loss is at most the distance left to the threshold.
  Tests: test_the_day_each_failed_attempt_ended_is_summarised_by_its_trading_result (hand values -200, -500, -200),
  test_a_history_without_failures_has_no_failing_day_summary.
- #17 (the size field does not say what a trade holds): `path.contracts_per_trade_before_size` {min, median, max}. After a run the page shows
  "Each trade of this backtest held 5 contracts; the size 0.5 multiplies that." Test: test_the_answer_says_how_many_contracts_....
  (Shown only after a run: the library entry does not carry contracts.)
- #13, #16, #23, #26 (Monte Carlo jargon, no picture): the assumptions no longer say "marks or mae/mfe" or "censored". They say "recorded ups
  and downs while open (bar by bar ..., otherwise only its largest unrealised gain and loss)" and "reported as still open (counted apart, never as a
  pass or a failure)". Test: test_monte_carlo_assumptions_are_in_plain_words. The view now has a bar picture of the server's three shares (passed /
  failed / still open; "Passed (stricter reading)" when the readings differ), with "Show as table". Seen: <scratch>/w5acct/mc.png.

## Rejected / not mine
- #2, #6 (describe or build my own futures strategy on this page): a feature, not a defect fix. The pointer to the Ask page stays.
- #27 the result page's own link (BacktestView.tsx) is not my file: first pass's patch 2 stands. With this page now reading ?rules=, that link
  could carry rules once a page knows them; today only the assistant's link does.

## NOT done
- The kinder forced-close fill at the daily limit ignores tick size (from w4; needs a design decision).
- Contracts per trade before the first run (needs the library entry to carry it: assistant/library owner).
- Merging duplicate list entries (subtitles now distinguish them). A days-to-pass chart for Monte Carlo (only the shares are drawn).
- I did not run the Playwright e2e suite.

## PATCHES FOR OTHERS
1. frontend/src/pages/v12/api.ts (owner of v12 api types), so pages need no cast: in `interface Entry`, after the line `title: string;` add
   `  subtitle?: string;            // server phrase: what differs from the closest sibling result (plan/library.py); may be empty`
   Then in Account.tsx (mine) `subtitleOf` can become `(e.subtitle ?? "").trim()`. This is optional: it works as it is.
2. frontend/e2e/zz_v13_account.spec.ts (owner of e2e). The w4 wording patch still applies (lines 50 and 58). Add this test, which checks that
   a link runs exactly its question, and that a run writes its question into the address:
```ts
test("a link with rules and size fills the form and runs that question; a run puts its question in the address", async ({ page, request }) => {
  const id = await aBacktest(request);
  const rules = { starting_balance: 50000, profit_target: 3000, drawdown: { kind: "trailing_end_of_day", amount: 2000, stops_rising_at: 0 } };
  await page.goto(`/account?backtest=${id}&rules=${encodeURIComponent(JSON.stringify(rules))}&size=2`);
  await expect(page.getByTestId("account-linked")).toContainText("Opened from a link");
  await expect(page.getByTestId("account-lead")).toContainText(/Started on each of the \d+ trading days/);
  await expect(page.getByLabel("Starting balance ($)")).toHaveValue("50000");
  await expect(page.locator("#acc-size")).toHaveValue("2");
  await page.goto(`/account?backtest=${id}&rules=%7Bbad&size=1`);
  await expect(page.getByTestId("account-link-problem")).toContainText("nothing was run");
  await expect(page.getByTestId("account-lead")).toHaveCount(0);
  await page.goto(`/account?backtest=${id}`);
  await page.getByTestId("account-run").click();
  await expect(page.getByTestId("account-lead")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("rules")).toContain("starting_balance");
});
```
3. None for strata/plan/guide.py: its account topic (lines 494-495) already says to lead with `answer` and calls the subset `decided_subset`,
   which is consistent with this change.

## Browser tests affected
- frontend/e2e/zz_v13_account.spec.ts. Its existing assertions still hold: the lead keeps "Started on each of the N trading days"; ?result= is
  still read; no linked run happens without ?rules=. The two w4 wording lines are still outdated. Patch 2 adds the link test.
  zz_v13_shell.spec.ts opens /account and expects the address to end in /account. That still holds: the address changes only after a run.
