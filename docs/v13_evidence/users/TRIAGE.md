# LEAD'S DECISIONS (added 06:30 by the lead; read these BEFORE the ranked list: where they differ from an item's "fix" line, the decision wins)

**To the engine engineer: your time is extended to 08:00 local time for ranks 1 and 2. Do them carefully, rank 1 first; they matter more than anything else in the round.**

- **Rank 1 (targets and stops fire on prices after slippage): correct it now.** The rule from now on: every price-based exit of a
  position (profit target, stop, trailing stop, any threshold on the position's value or on its profit, in percent, as a multiple of
  the credit or debit, or in dollars) is checked on RECORDED prices: the position's value from the same prints a fill would start
  from, before slippage, compared with the position's value at entry from the recorded prices its entry fills started from, before
  slippage. Slippage and commission are charged on fills only and never move a trigger, so the same plan at other costs has the same
  exits. Account-level limits (a daily loss limit, capital, margin) keep using equity after costs. There is NO option for the old
  behaviour. The audit's own check of exits is corrected separately, in its own code (it must not import the engine's). This changes
  results, so: an entry in plan/affected.py that marks a stored backtest which has a price-based exit and non-zero slippage (the reason
  says what was wrong and that such exits fired early); the 7.2.2 history comment in config.py says it; docs/PLAN_BACKTEST.md states the
  rule; and the record carries the trigger basis so that a page can say "targets and stops are checked on recorded prices; slippage is
  charged on fills". Prove it three ways: the user's own case (plan ae700de28a4e in the sandbox of round r1, <scratch>/sandbox/users,
  READ-ONLY: run the same plan on a sandbox of your own; the trade of 2024-01-26, short 484 put 0.09 -> 0.11 with the long at 0.01, must
  no longer stop at 10:04); a hand-computed synthetic case as a regression test (it fails on the old code); and the 22-plan harness
  (<scratch>/perf/diff.py, old code against new): which plans change, and that plans without a price exit or with zero slippage
  are identical in every field.
- **Rank 2 (a stop that waits for a leg with no recent trade): tonight correct the REPORTING, not the fills.** A price exit is still
  carried out only at a minute when every leg has a usable recorded price: never an invented price. But the record must say the truth.
  For each such exit: the first minute at which the condition was met on the legs' last known prices of that session (never a later
  price), the minute it was carried out, and which leg was waited for. The reason shown is "stop (or target), N minutes later than it
  was reached: the <leg> had not traded", never "at the planned time". The result counts them (how many, the median and the longest
  wait, the total loss beyond the stop level), and "what to be careful about" says it whenever there is at least one. This item changes
  no trade, so it needs no affected.py entry; older records simply lack the fields. Whether a leg with no recent trade should instead be
  valued at its last price, or the short leg closed alone, changes the execution model and is the OWNER's decision: describe both
  options and their consequences under a heading FOR THE OWNER in your report; do not build them, and do not add a plan option.
- **Rank 14 (3% slippage is less than a cent on cheap options): do NOT change the default tonight** (the cost model is the owner's).
  Make it visible instead: a result whose slippage on fills averaged less than one cent a share says so in "what to be careful about"
  with the figure in cents ("slippage charged averaged $0.004 a share, less than the one-cent tick these options trade in; real fills
  are usually worse; see the break-even cost"), and the page prints the slippage assumption in cents a contract beside the percent.
  Put the proposed default (the larger of 3% and one cent a share) under FOR THE OWNER.
- **Rank 10, the audit's part:** decide from the code whether a plan filled at end-of-day quotes needs the held_through_partial_session
  flag at all. If the mismatch is the audit's own error, correct it with a test. Never loosen a check to make a result pass. The page's
  part (a withheld result must not print its unconfirmed figures, not even as raw JSON) is for the page engineers and is an honesty
  defect: do it first among page items.
- **Rank 24 (speed):** another engineer is working on the engine's speed on a private copy. Nobody else changes the engine for speed.
- **Ranks 4, 5, 17 and every item that needs a new field:** plan/library.py and plan/insight.py belong to the "assistant" engineer, the
  trade table to "backtestpage", the engine and audit to "eng". Whoever adds a field to a record or a view writes its exact name and
  meaning under PATCHES FOR OTHERS so that the page can show it; a page never derives an exit reason or a statistic itself.
- **Not a product defect, noted by the triage:** the test-looking rows in the real data/app.db (llm_usage) were written between
  2026-11-25 and 2026-12-04 by tests of an earlier version, not tonight. Nobody touches the real data folder. The lead reports it.

---

# Strata, simulated users round r1: triage

Ten personas (beginner, quant, futures-trader, options-daytrader, statistician, adversary, impatient, investor, mac-novice, prop-trader) used the sandbox servers on :8840 (shared library) and :8841 ("first launch"), 3 to 4 turns each. The operator answered as the model through `st.py` on frozen code `snap_r1`.

This file merges duplicates, separates harness faults from product faults, and ranks what must be fixed tonight in this order: (A) blockers and wrong or dishonest statements, (B) what stops a beginner in the first five minutes, (C) speed, (D) polish.

Verification labels:
- **VERIFIED**: I reproduced it myself, on the page (drive.mjs) or with the tool (st.py), and usually found the root cause in the code.
- **CONFIRMED**: two or more personas saw it, or the tool data shows it, but I did not reproduce it.
- **PLAUSIBLE**: one persona, with evidence, not reproduced.

My verification artifacts are in `<scratch>/users_r1/_triage/`.

---

## How I checked the claims (the three most serious, plus five cheap ones)

1. **A target or stop fires on prices after slippage, not on the market (VERIFIED, blocker).**
   - Command: `st.py sandbox/users get_trade {"result_id":"ae700de28a4e","trade":2}`.
   - Recorded prints: 484P went 0.09 to 0.11 and 479P went 0.01 to 0.01, so on the tape the spread went from a 0.08 credit to a 0.10 debit, a loss of 25%.
   - Fills after the penny of slippage: 0.08/0.02 in and 0.12/0.00 out. That gives `entry_cash 6.0` and `exit_cash -12.0`, and `why_exited: "P&L -6.00 (-100.0% of premium) <= stop -100%"`.
   - Code, `strata/engine/rules.py:162`: `pnl = pos.gross_pnl(...)` adds `entry_cash` (already slipped) to `close_value`. `close_value` is built with `fill_price(...)` in `engine/engine.py:_update_position_values`, so it is slipped too. `pos.basis` is the slipped credit. The penny therefore counts three times: it shrinks the basis, shrinks the credit, and inflates the buy-back.
2. **A stop held up by a stale wing is labelled "at the planned time" (VERIFIED, blocker).**
   - Command: `get_trade 3b9f44c8130f #164` (19 Nov 2024 condor).
   - Output: `why_exited: "P&L -177.92 (-499.9% of premium) <= stop -200%"`, `how_it_was_closed: {kind: "on_time", label: "at the planned time", requested_time: "13:54", delay_seconds: 0}`.
   - Code, `rules.py:157`: `fresh = not any(l.stale ...)`. While any leg is stale the price rules are not evaluated at all. When they finally run, the minute of that run is recorded as the "planned" minute, so the delay is invisible.
3. **A result page crashes into a raw developer error (VERIFIED, blocker).**
   - Opening `http://127.0.0.1:8840/results/b164f14ef208` shows "Unexpected Application Error! Cannot read properties of undefined (reading 'metrics') ... Hey developer". Screenshot: `_triage/v1_results_b164.png`.
   - `GET /api/runs/b164f14ef208` returns `status: "done"`, `error: "interrupted: server restarted while the job was running"`, `summary.outcome: "needs_decision"`, and no `result`. `frontend/src/pages/results/RunDetail.tsx:121` does `const m = res.metrics` on undefined.
   - The app has no route-level errorElement, so /orders, /tools, /discover/not-a-real-finding and /research/zzzz show the same raw page.
4. **"Price in/out" adds the legs (VERIFIED, root cause).**
   - `/api/lib/results/ae700de28a4e/trades`, row 2, returns `entry_price 0.1, exit_price 0.12`.
   - `strata/plan/library.py:_unit_price` multiplies the side sign by the stored `ratio`, but `ratio` is already signed (-1 on the sold leg). A sold leg gets (-1)·(-1) = +1, so a credit spread comes out as the sum of the legs: 0.08 + 0.02 = 0.10. The real figure is a 0.06 credit.
5. **The Account rules page contradicts itself (VERIFIED from the screenshot and the code).**
   - `users_r1/prop-trader/14a.png`: the headline says "the stricter reading passed 3 times, failed 61"; the table under it says "Passed 1 / Failed 63 / Still open 2 / Not decided 10"; "The drawdown limit ended 61 attempts".
   - `frontend/src/pages/v13/account/Outcome.tsx:byYear` counts `starts_by_day[].status` (the worst case for each start), while the headline uses the counts of `d.conservative` (one run). These are two different definitions of "stricter".
6. **A futures plan's provider is silently ignored (VERIFIED in code).** `strata/futures/store.py:choose` honours `series.provider` only when `series.id` is also given. A plan that names `provider: "import"` without an id falls through to the automatic choice, which is exactly what the mac-novice was told ("It quietly fell back to the CNBC contract ESZ2026").
7. **The futures page claims daily studies work, and the tools refuse them (VERIFIED in code).** `strata/futures/web.py:137` and `futures/quality.py:103` print "whole-day studies on the daily series". `futures/tools.py:87` says "studies and backtests refuse daily bars".
8. **The "out of date" sentence is printed twice (VERIFIED, root cause).** The server's `plan/affected.py:engine_reasons` puts "It was calculated by engine X; the current engine is Y." first in `reasons`. `frontend/src/pages/v12/ui.tsx:182` builds its own version of the same sentence and then prints the reasons as well.

One more finding, outside the round itself: the **real** `data/app.db` (read-only query) holds `llm_usage` rows for models `gemini-x`, `gpt-x`, `m` and `x/y`, 143 calls each. Those are test fixtures. The adversary saw them in Settings because the sandbox copied the real database. So at some earlier time a test wrote into the user's real data folder. This is pre-existing and is a data-safety matter: isolate the tests, and delete those rows only with the user's OK.

---

## A. Blockers and wrong or dishonest statements

### A1. A profit target or stop is triggered by slipped fill prices, not the market (blocker, VERIFIED)
- **Who:** options-daytrader (turns 3 and 4). It is also behind the beginner's "+$352 before costs but -$1,787 with no costs" confusion (turns 3 and 4).
- **Evidence:** see check 1 above. In version A, 314 stops are inflated; versions C and D are affected the same way. Any result with a target or stop and nonzero slippage is wrong, and the error is worst on cheap 0DTE options.
- **Fix:**
  - Store the market value at entry (`entry_mark_cash`, taken from `entry_print` or `entry_mid` before slippage).
  - Evaluate percentage and dollar targets and stops on `entry_mark_cash + mark_value`, with `basis = |entry_mark_cash|`. Apply slippage only to the fills.
  - Make that the default (`trigger_price: "market"`), and keep the old basis available only as an explicit option.
  - Add a `plan/affected.py` Fix entry so every stored target/stop result is marked affected, bump the engine version, and print one line on the result page: "Targets and stops are checked on recorded prices; slippage is charged on the fills only".
  - This also makes "before costs" equal to "no costs" for target/stop plans (A10).

### A2. A price-triggered exit delayed by a stale leg is labelled "at the planned time" and counted nowhere (blocker, VERIFIED)
- **Who:** quant (turns 3 and 4). The beginner and options-daytrader saw the same label on stops.
- **Evidence:** see check 2 above. The 589 call crossed the roughly $1.07 buy-back near 13:40. The stop fired at 13:54 at $2.17 because the 575 put had no print. That one trade decides the sign of the whole backtest. The plan's Conventions promise that a late exit is labelled "later than planned".
- **Fix:**
  - While any leg is stale, keep evaluating the rule using each stale leg's last known price, and record the first minute it would have fired as `requested_time`.
  - If the actual fill is later, set `kind: "late"` with the delay in minutes and the name of the leg that held it ("waiting for a price of the 575 put"), and count these in "How were the trades closed?".
  - Add a plan setting `exits.stale_legs: "wait" | "last_price"` (with an optional age cap), so the quant's rerun can be done.
  - Where: `engine/rules.py:check_exits`, `plan/insight.py:exit_detail`.

### A3. The trade table reports price freshness, not why a trade closed (serious, VERIFIED with the tool and the API)
- **Who:** beginner (turns 3 and 4), quant (turn 2), options-daytrader (turns 1, 2 and 3).
- **Evidence:**
  - `/api/lib/results/ae700de28a4e/trades` row 2 has `exit_kind "older_trade"`, `exit_label "from an earlier trade"` for a trade whose `exit_reason` is `stop_loss`.
  - On the pages: "Every trade was closed at the planned time"; "Of 622 trades: 112 at the planned time, 48 from an earlier trade and 462 settled". The drawer says "Closed at the planned time, 10:04 ... It was closed by the plan's stop".
  - The assistant then told the options-daytrader "Every trade now carries its exit reason". That is true of the tool data and false of the page.
- **Fix:**
  - The "How it was closed" column shows the reason: profit target, stop, trailing stop, at 15:55, settled at expiration.
  - The price freshness ("a trade 2 minutes old") becomes a secondary note.
  - Filters by reason; a summary line counting each reason (e.g. "373 target, 314 stop").
  - The drawer reads "Stopped out at 10:04 (last trade 2 minutes old)".
  - `get_trades` gains an `exit_reason` filter.
  - Where: `plan/library.py:trade_row`, `pages/v12/BacktestView.tsx`, `plan/insight.py`.

### A4. "Price in" / "Price out" sum the legs of a spread (serious, VERIFIED root cause)
- **Who:** quant (turns 2 and 3), options-daytrader (turns 1, 2 and 3).
- **Evidence:** 30 Jan 2024 condor shows $0.2837 against a real net credit of $0.2013. 26 Jan 2024 put spread shows $0.10 against a real credit of $0.06. See check 4.
- **Fix:**
  - In `plan/library.py:_unit_price`, use `abs(ratio)`: `total += (1 if side == "buy" else -1) * v * abs(ratio)`.
  - Show a negative total as "credit $0.06" and a positive one as "debit $x".
  - Rename the columns "Net price in/out".
  - Add a regression test with a 2-leg credit spread and a 4-leg condor.

### A5. A result page crashes into a raw developer error, and unknown addresses do the same (blocker, VERIFIED)
- **Who:** options-daytrader (turn 1), adversary (turns 1 and 3), impatient (turn 1).
- **Evidence:** see check 3.
- **Fix:**
  - `RunDetail`: when `run.result` is missing, show the run's `error` or `summary.decision.reason` in a sentence ("This run stopped without a result: the server restarted while it ran" / "None of the 1,498 sessions has intraday bid/ask quotes").
  - Add an `errorElement` on the root route and a catch-all NotFound route with a link home.
  - The same legacy page shows a badge "HISTORICAL OPTIONS · OBSERVED QUOTES" on a run filled from trade prints. Make it read "trade prints (no bid/ask)". Translate the FLAGS column code words (`trade_based_fill`, `deferred_exit exercised stale_quotes`). Explain the $58k buying-power spike as the exercise into shares.

### A6. The Account rules counts disagree on one page and with the tool; absurd input is accepted (serious, VERIFIED screenshot)
- **Who:** prop-trader (turns 2 and 4), adversary (turns 1 and 3).
- **Evidence:**
  - Check 5 (headline 3/61/2 against table 1/63/2/10; "ended 61").
  - The assistant led with "21.62%: 144 passed, 522 failed" while the page for the same rules said "20.3%-20.4% ... passed 145 times, failed 570".
  - The table note says "a row adds up to more than its starts" while 1+63+2 = 66.
  - A starting balance of 1e400 with a $0.0001 drawdown was accepted ("it closed at —"). A $808M loss was called "not decided" ("depends on the order of unknown prices").
  - A size of -3 gave a backwards message ("`contracts` is above zero") repeated 15 times. Only one input error is reported per run.
  - An interval of "0.0% to 100.0%" is printed as if it were information.
- **Fix:**
  - One count source, the conservative run, for the headline, strip, year table, failure reasons and `account_simulate`. Define "not decided" once and show it in both.
  - Validate all fields at once, with finite bounds, plain messages and the field named.
  - A start whose loss exceeds the drawdown under every ordering is "failed", not "not decided".
  - Suppress an interval when it spans more than about 90 points.

### A7. The futures cost waterfall and the trade popup count slippage twice (serious, CONFIRMED by arithmetic)
- **Who:** futures-trader (turn 3), on the 12-micro and 11-micro pages.
- **Evidence:**
  - `/r/7933cbc7a42e`: "Before costs -$2,670 / Commissions -$936 / Slippage -$660 / After costs -$3,606". The rows sum to -$4,266, and -2,670 - 936 = -3,606, so "before costs" already includes slippage.
  - Trade 52: "-$486.00 before $26.40 of costs, -$500.40 after" (486 + 14.40 = 500.40).
- **Fix:** In the futures result render, compute "before costs" at the recorded prices (add the slippage back), so the rows add up. Or drop the slippage row and say "slippage is inside the fill prices". Do the same in the popup. Add a test that the waterfall rows sum to the net.

### A8. Futures data provenance: the requested provider is ignored, the page promises daily studies the tools refuse, and the import accepts unusable or junk files (serious, VERIFIED in code)
- **Who:** mac-novice (turns 2, 3 and 4), adversary (turn 1).
- **Evidence:**
  - Checks 6 and 7.
  - An imported daily file was stored as `ES.c`, the same id as CNBC's `ES.c`, with "51 bars (100.00%) have a price off the 0.25 tick grid" and no word on whether it can be used.
  - The import preview accepted negative prices, volume -100, a 99,999,999,999 open and a bar dated 2030, said "as expected", and gave "Usable for ... 2030-12-12 to 2030-01-01" (end before start).
  - A bad timestamp on row 3 was blamed on the first valid value.
- **Fix:**
  - `store.choose`: filter the candidates by `series.provider` when it is set, or refuse with a sentence.
  - Remove the "whole-day studies on the daily series" claim, or make the studies accept daily bars.
  - The import refuses, or clearly warns, "daily files cannot be studied here".
  - Give an imported continuous series its own id (`ES.c.import`).
  - Validate prices > 0, high >= low, volume >= 0, no future dates. Report the bad row itself, and drop "as expected" on samples smaller than a session.

### A9. Study comparisons show a pooled interval without saying so; group intervals, differences and tests appear only in chat; the footer contradicts the method (serious, CONFIRMED by 2 personas over 4 turns)
- **Who:** statistician (turns 2, 3 and 4), beginner (turn 4).
- **Evidence:**
  - `/r/cc28411177c8`: "Second measure ... 95% range is 52.5% to 54.6%", which is all 8,524 sessions pooled, on a Friday-against-the-rest page. `/r/96fdc66d7119`: "55.9% to 59.6%" is pooled, while the chat's "all other days" figure was 55.75%-59.50%.
  - `/r/b8153d8c724d`: "Third measure ... 51.9% to 59.1%" read by the beginner as the red-open recovery rate. The answer said 32.2%.
  - None of the p-values (Fri 0.074, Mon 0.088), group intervals or up counts appears on any page. No test is named. The footer "Intervals and p-values treat sessions as independent" sits beside a block-adjusted interval. The five-weekday headline stops at Thursday.
  - "The study had no conditions" on a page that compares groups. The sessions list has no group column. "By year" is pooled. Statistics the plan lists (median, SD, percentiles) are never shown.
  - "All other days" wrongly labels the complement of big down days.
- **Fix:**
  - For a grouped study, render a table per measure: group, n, value, 95% interval, difference against the other group, p (or "no test: overlapping outcomes" / "too few"), and the method by name (Wilson, Welch t, cluster-robust with 3-week blocks).
  - Label every pooled figure "all sessions". Add a group column and filter in the sessions list, and draw "By year" per group.
  - The footer states the actual interval method of the page.
  - The headline lists every group.
  - Where: `plan/result.py` and the study view.

### A10. Figures the answer quotes have no page (serious, CONFIRMED by 5 personas)
- **Who:** beginner (turns 2, 3 and 4), impatient (turn 4), statistician (turns 2 and 4), prop-trader (turns 3 and 4), options-daytrader (turn 2).
- **Evidence:**
  - "The account hit $0 on 2025-03-21 after 112 trades" (account_simulate) has no page.
  - The cost grid (-$319.83) was later found wrong by the assistant itself.
  - "Calls vs puts" paired figures; "better or worse?" with no comparison on the 2pm page; weekday p-values; the paired strategy test; the pass rate on pages titled "...through my $50k evaluation rules".
- **Fix:**
  - `compare_results` and `account_simulate` save a result (a `/compare?ids=` permalink, and `/account?run=<id>` that restores the rules and the outcome) and return its URL.
  - A follow-up run's page links "Compared with <earlier run>" and shows both headline numbers.
  - The instructions require every quoted figure to cite a page link.

### A11. Withheld results print every withheld figure in raw JSON; an empty result is shown as "withheld" next to "Confirmed: ..." (serious, CONFIRMED by 3 personas)
- **Who:** statistician (turn 4), quant (turn 3), mac-novice (turn 3).
- **Evidence:**
  - `/r/4437cc4c85e9` says "no figure is given", and the "Not confirmed" expander shows `net_pnl 7335.41`, `p_value 0.228`, `"what_this_is": ... "do not report them"`.
  - `/r/6997bf7d3490` (a lookup with no trades) says "Withheld: a check failed" with no reason in words.
  - `/r/2a5e419bd784` says "withheld: not confirmed" and then "Confirmed: studies.py ... row for row". The real reason ("Only 0 trade dates were usable") sits in the Assumptions.
  - The check detail says "engine 7.1.0" and the footer says 7.2.0.
- **Fix:**
  - Never render the unconfirmed values in the UI. Show the failed check as a plain sentence ("3 of 71 trades were open over a session stored only in part: trades 49, 50 ...").
  - A result with zero usable dates or trades is "No answer: no trade date could be used, because ...", not "withheld".
  - Drop the "Confirmed:" line on such pages, and make the version in the check detail match the result.

### A12. Lab (Discover): counts contradict each other, a sign-reversed idea is ranked first, rows are duplicated, and the lab links the assistant gives are dead (serious, CONFIRMED by 2 personas)
- **Who:** quant (turns 1 and 2), adversary (turn 3), mac-novice (turn 2, fresh copy).
- **Evidence:**
  - One finding says "154 configurations ... SPA 0.17" and also "144 configurations; SPA 0.21".
  - Another says "Its family tried 1 configurations" and also "2 configurations of this family were evaluated". The program count is 2,903 on the finding against 2,960 on the headline.
  - Top of "Strongest evidence first": "development +29.4 bp ...; validation −14.3 bp", labelled Inconclusive.
  - The same hypothesis appears twice with different trade counts.
  - `/r/i20261211-de27c8`, `/r/e0002960` and `/r/i20261211-de27c8-orb15-plain` all say "There is no saved result".
  - A finding title claims "a break against the gap continues too", which was never tested.
  - The plateau section shows "— of its —". A command line with a temporary path is printed on the page. "1 configurations". Titles are cut mid-word. The fresh copy says "No findings yet ... The findings above came from ...". Fill and cost assumptions sit in faint text at the bottom.
- **Fix:**
  - One source for the family count, the program count and SPA (registry). Demote any finding whose validation reverses sign.
  - Merge the duplicates, or label them with the configuration.
  - The lab tool returns `/discover?finding=<id>` URLs, and `/r/<lab id>` redirects there.
  - Fix the plateau text for a single configuration, the plurals and the truncation. Remove the CLI line. Move the fill and cost lines next to the headline, with "0.5 bp a side; does not include the spread" stated.

### A13. Sibling runs are indistinguishable, and a random-direction run reads as an edge (serious, CONFIRMED by 8 personas)
- **Who:** adversary (turn 2: coin-flip seed page), prop-trader (turn 4: 20 identical seed pages, duplicate dropdown rows), beginner (turns 2, 3 and 4), options-daytrader (turn 2), statistician (turn 4: (a) and (b) identical), futures-trader (turn 3: 11-micro page titled "12 or 13"), investor (turn 3: QQQ page under a SPY question), impatient (turn 4: compare legend).
- **Evidence:**
  - `/r/0f9ab7145a29` headline "net $22,888 (95% interval $5,480 to $36,941)" in green. "The direction of each trade was drawn at random from the seed" appears only at the bottom in grey.
  - The four target/stop runs share one title. The Account rules dropdown lists the same sentence 4x, 6x and 20x.
- **Fix:**
  - Generate a subtitle from what differs between this plan and its siblings (symbol, exit time, target/stop, slippage, size, account, seed, removed date): "QQQ", "exit 15:30", "3% slippage", "without 9 Apr 2025", "seed 6".
  - Show it at the top of the page, in the Library, in the Account dropdown and in the compare legends.
  - When a plan's direction is random, the headline starts "Random direction (seed N), a baseline, not a rule", and the interval is not styled as a finding.

### A14. The default "realistic" slippage of 3% is less than one tick on cheap options (serious, PLAUSIBLE, arithmetic checked)
- **Who:** options-daytrader (turns 1 and 2).
- **Evidence:** 3% of a $0.16 short put is $0.005; total slippage of $1,117 over 687 trades of 4 fills is about $0.004 a fill. Legacy page: "slip $12" on 60 option trades. The compare page offers slippage in percent only and "could not recalculate" the target/stop versions. The heading says "at $0.00 a contract" while the selector says "as run". `plan_guide` does not say whether `slippage_dollars` is per share or per contract.
- **Fix:**
  - Default option slippage per fill = max(3%, $0.01 a share).
  - Print the assumption in cents on the result page.
  - The compare cost grid offers cents a contract, and its heading follows the selector.
  - Document the unit of `slippage_dollars` in `plan_guide`.

### A15. A six-year backtest is withheld because 3 of 71 trades lack a flag (serious, PLAUSIBLE)
- **Who:** statistician (turn 4).
- **Evidence:** `/r/4437cc4c85e9` and `/r/e74fdedc0877`: "trade 49 (expiration, settlement): open on 2024-01-22, a session stored only in part, without the flag held_through_partial_session". The run used end-of-day quotes; the sessions are "partial" only for intraday data.
- **Fix:** In the audit's exits check, treat a session as partial only for the data the plan reads (end-of-day quotes are complete). Otherwise the engine sets the flag. Add a test with an EOD plan spanning 2024-01-22. When a check fails on a few trades, say which period can be confirmed.

### A16. The assistant describes pages it cannot see, leaks internal words, and sends app users to the terminal (serious, CONFIRMED by 6 personas)
- **Who:** adversary (turn 4: "copy them yourself from the Settings screen", but the screen shows "not set"), options-daytrader (turns 2 and 3: claimed the list shows target/stop; misdescribed the filters), quant (turn 3: "The tools don't state this rule anywhere", though the page's Conventions do; two wrong mechanics before that), mac-novice (four times `strata futures import <file> ES` while an import form exists; "I can't see your file"), investor and prop-trader ("plan", "plan language", "the checker refused it", "the tool refused it", "checked, not run yet").
- **Fix:**
  - Instructions: never state what a page shows unless a tool returned it; give the link instead.
  - Name the in-app Futures import form, not the CLI.
  - Translate tool vocabulary ("plan" becomes "the test as I set it up").
  - `get_result` returns the stored `conventions` text and the page URL.
  - The answer starts with the verdict and is at most about 12 lines unless the user asks for more (impatient: 50 to 70 lines).

### A17. Futures result pages answer a different question than the one asked (serious, PLAUSIBLE, one persona)
- **Who:** futures-trader (turns 1, 2 and 3).
- **Evidence:**
  - `/r/70d18cac9ede`: the headline gives one combined figure for long and short; the per-side 27.42/42.37 appear only as bare decimals; the only interval is for both sides combined.
  - Day popup: "Outcome: target." with no side, drawing the long's levels on a short row (7 Oct).
  - `/r/4d6a3cd8dcac`: the question was the high-to-low range, but the headline, the ranking ("ranked by mean up points") and the chart use the mean up move. The range has no interval.
  - `/futures`: "Strata holds intraday bars of ES, MYM, ..." and also "MNQ, MES, M2K and MYM are priced from their larger contract's bars".
  - "Change and run again", NQ to ES: refused with "NQZ2026 holds NQ prices" while listing "ESZ2026 1m" as stored.
  - `get_rows sort date_desc` returned ascending rows.
- **Fix:**
  - A per-side headline and per-side bootstrap intervals for a `side: both` first-passage study.
  - The popup is tied to the clicked row, with its side and levels.
  - The sessions measure ranks, charts and gives an interval for the range.
  - The page states MYM's real source consistently.
  - Changing the symbol in "Change and run again" clears `series.id`.
  - Fix the `get_rows` sort.

### A18. The automatic analysis leaves out things that matter and adds boilerplate that does not fit the plan (annoying to serious, CONFIRMED)
- **Who:** beginner (turns 2, 3 and 4), quant (turns 2 and 3), options-daytrader (turn 2).
- **Evidence:**
  - Long calls `/r/6e758773d266`: 9 Apr 2025 made +$3,674.53 of 2025's +$4,073.73. "How much the largest trades matter" removes only the worst trades.
  - Target/stop pages: "Before costs it made $352 ... positive before costs, negative after" against "$-1,787, with no costs" on the no-cost run.
  - "The plan closes positions at a profit target or a stop" on a plan with no target. The drift note on a delta-neutral condor. "Comparing it with the same trade made on every session ..." on the every-session control itself.
  - "an independent audit checked all 622 trades ... (prices read for 200)".
  - "Worst 5% of trades account for 100.0%" with 32 losers.
  - The control page title "control for the red-open 0DTE call idea".
- **Fix:**
  - The concentration analysis removes the best 1 and 3 trades too, and says when one winner carries a year.
  - Each boilerplate sentence is conditioned on the plan (target present, directional, not already the control).
  - The audit line leads with "prices checked on 200 of 622 trades (chosen by ...)".
  - Before/no-cost wording is resolved by A1; until then, label "before costs (same trades; a no-cost run can differ when targets/stops are hit)".

---

## B. What stops a beginner in the first five minutes

### B1. The "out of date" note repeats itself in engine jargon (annoying, all 10 personas, VERIFIED root cause)
- **Evidence:** "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." It appears on home, the Library, result pages and the account dropdown, and is followed by "baseline", "z-test", "resampled blocks".
- **Fix:**
  - `frontend/src/pages/v12/ui.tsx:182`: drop the server reason that begins "It was calculated by engine" (or stop sending it from `plan/affected.py:engine_reasons`).
  - Show one plain line: "Calculated with an older version of Strata; the figures may differ now. Run it again to update." Put the reasons behind "What changed".

### B2. Chance statements need a plain verdict (annoying, beginner, impatient, investor)
- **Evidence:**
  - "chance alone would give a gap this large about 15 times in 100".
  - "it includes zero, so the test cannot tell a gain from a loss", right after "ended at $166.62".
  - The compare text says "could be chance (p 0.57)" and then "the sign test rules out chance (p reported as 0.0)".
  - The drawdown-recovery page: 56.5% against 69.7% with no reading.
  - Investor: "No 95% range is given ... 152-week blocks" placed in the largest type.
- **Fix:**
  - Add one generated sentence that combines the result and the chance figure: "It lost money in this period, but not by enough to rule out break-even; it clearly did not make money after costs" or "a gap this small could easily be luck".
  - When the mean test and the sign test disagree, say what each tests.
  - Move "why no range is given" out of the headline.

### B3. The first screens disorient: navigation changes, the Tools menu is huge, and Data/Settings speak to developers (annoying, 8 personas)
- **Who:** investor, mac-novice, prop-trader, quant, adversary, options-daytrader, beginner, impatient.
- **Evidence:**
  - Data, Settings, Backtests and the legacy result pages switch from the top bar to a dark sidebar with "gv/gu/gd" codes; "Simple" mode still lists "Strategy IDE", "Forward validation".
  - The Tools menu has 20 to 25 items. /futures highlights "Tools" and has no menu entry of its own.
  - The Data header shows `/private/tmp/.../sandbox/users · market 2.4 GB`.
  - A red "Alpaca: BLOCKED, no credentials" box, plus a Databento sign-up guide.
  - Settings: the key field says "not set" right above "A key was saved". The text says "press Save and test" but the button is "Test connection". "(strata eval-nl, or the button on the Settings page)" appears on the Settings page itself.
  - "3 simulated sandbox symbols" is never explained (DEMO is in the market store).
  - Settings model usage shows `gemini-x`/`gpt-x` rows, which are in the REAL app.db (see the note above).
- **Fix:**
  - One top bar everywhere; the sidebar only in Advanced.
  - Tools menu: the three V13 pages plus "More tools ...". Add a "Futures" top-level entry.
  - Hide the data path (show it in Settings > About).
  - Replace "BLOCKED" with a neutral "Option data downloads: not set up (only needed to fetch new data)".
  - Make the key status one sentence; make the button names match the text.
  - Name the simulated symbols and say no result uses them.
  - Isolate tests from the real data folder.

### B4. The home page misstates what is stored and whom it is for (annoying, investor, statistician, mac-novice, impatient)
- **Evidence:**
  - "minute by minute since 2016" is the only date; daily SPY goes back to 1993 and QQQ to 1999.
  - On a copy with no futures loaded, the intro promises "a short recent sample of NQ, ES, RTY and YM futures" and offers "Test NQ ..." examples, while lower down it says "No futures bars are stored ... yet".
  - Every example is a day-trader question.
  - In a session list, a pre-2016 row opens a drawer that says only "No one-minute bars are stored for this session" (no open, previous close or close).
  - Clicking an example fills the box, but nothing says to press Enter.
- **Fix:**
  - The intro is generated from what is stored ("daily since 1993 (SPY), 1999 (QQQ); minute by minute since 2016; futures: none loaded" or "67 days").
  - Hide futures examples when no futures are stored.
  - Add one long-horizon example ("How often did SPY finish a calendar year higher?").
  - The session drawer shows the daily OHLC and the measured value when there are no minute bars.
  - Show an "Ask" button hint.

### B5. First questions refused because of capability gaps (serious for those personas)
- **Who:**
  - investor (turns 2 and 4): the depth of drawdowns from the record high and the time to recover cannot be computed (look-back capped at 400 sessions); "dropped 10% from its high" needs a record high.
  - mac-novice (turns 2, 3 and 4): asked for a count of up days three times and got "45.3% of 64".
  - prop-trader (turn 2): a candle-direction entry on ES futures is not expressible.
  - options-daytrader (turn 4): no entry filter on the option credit.
  - futures-trader: no Pacific display time (the assistant converted by hand, against its own rules).
- **Fix, for tonight:**
  - Return counts with every share (k of n) in the study and futures-session outputs.
  - Add an expanding "record high" field (running maximum since the first stored session) and a "drawdown from record high / sessions to recover" measure.
  - Add a display time-zone setting (America/Los_Angeles) for futures pages and tool output.
- **Later:** a credit-or-premium entry condition; a futures candle-direction entry.

### B6. "Change and run again" changes only the symbol and dates; the account size is fixed at $100,000 (annoying, impatient, options-daytrader, beginner, prop-trader)
- **Evidence:**
  - Every other change goes through "Edit the plan as JSON".
  - "Run it" is grey until "Check what it would calculate" is clicked, with no explanation.
  - Result pages measure against $100,000 ("max drawdown 6.1% of the account"; prop-trader: "47.0% of the account" on a $50k evaluation).
  - Futures results "saved without its plan" cannot be rerun at all.
- **Fix:**
  - Generate form fields from the plan: entry time, exit time, target %, stop multiple, delta, width, slippage, commission, account size, and study thresholds (1% to 2%).
  - Label the grey button ("Check first; then Run").
  - Show the drawdown in dollars first.
  - The assistant asks for the account size when a strategy's risk depends on it.
  - Save the futures plan with the result.

---

## C. Speed

### C1. A backtest takes 15 to 45 s with no sign of progress (speed, impatient, options-daytrader)
- **Evidence:**
  - Tool times: one 0DTE run_backtest about 15 s; run_backtests with 2 plans 25.8 s and with 4 plans 43 s.
  - The impatient trader waited 110 s for the first answer with nothing showing; the options-daytrader's 4-version turn took 7 minutes (most of that is the operator agent, see H9).
  - Studies take 1 to 4 s and pages open in about 1 s, which is good.
- **Fix:**
  - Stream progress ("running 4 backtests: 2 done") into the chat.
  - Apply `perf/PROFILE.md` items 1 to 3 (cache identical calls, parallelise run_backtests over workers, avoid recomputing chains).
  - Target: under 10 s for one 0DTE run.

---

## D. Polish (fix if time allows; mostly one-liners)

- **Formatting:**
  - Option prices to 4 decimals ("$1.0609", "$0.0097"); show cents and keep the slipped fill in the drawer.
  - "$-3,720" against "-$3,719.50"; settle on "-$3,720" everywhere.
  - NQ prices written with "$"; index points have none.
  - "-0.00%"; "Band" against "Group".
  - "1 session ... are"; "1 weekdays"; "1 configurations"; "the 1 ambiguous bars"; "Show the 687 trades closed settled at expiration"; "Withheld ... Withheld".
- **Code words on pages:** `keep_times`; `ny_morning`/`eth`/`rth`; "studies.py (numpy over the frame)"; "moving-block bootstrap ... seed 0"; "set costs.commission_per_side"; "(end_of_data)"; "the conservative convention"; "Claude Code, through the MCP server"; "There is no stored result 'deadbeef0000'. `list_research` lists ...".
- **Charts:**
  - A stray "16 Oct" x-axis label.
  - An unlabelled grey histogram bar at $0.
  - Overlapping entry/exit labels in the trade drawer.
  - Futures trade and day charts span 23 hours; zoom to the trade window and draw the opening range.
  - The account chart axis repeats "$100K".
  - B and D lines nearly the same colour on compare.
  - The equity curve sits below the cost waterfall; put it first.
  - The x-axis labels cut off on the drawdown-recovery page.
- **Year and weekday breakdowns:**
  - Min/max sentences across one-session years ("0.0% in 1998 to 100.0% in 1997").
  - Weekday 100%/0% bars on 22 sessions without counts.
  - Weekday of Dec 31 on a calendar-year study.
  - Years called "sessions".
  - Suppress cells with n < 5, or show the counts on the bars.
  - Name the events-within-a-crisis clustering (about 9 episodes behind 22 sessions).
- **Account page:**
  - Fractional trading days ("5.5", "12.8") with 4 passes; list them.
  - "typical attempt" heading over "A typical failure".
  - "source: Strata example" printed for the user's own saved rules.
  - `/account?result=<backtest id>` does not restore a result.
  - Monte Carlo is text only, with no days-to-pass; no days-to-fail figure at all.
  - The page opens scrolled to the middle.
  - The result-page link wording should say "a prop-firm evaluation or funded account".
- **Futures page:**
  - The 47-row inner-scroll table; summarise one line per instrument.
  - The "Bars | Trade dates" headers hold the interval and the count.
  - No success message after "Load the sample".
  - Thin roll-over days (volume 2,270 / 6,460) counted as front month; start when the volume has rolled, or warn.
  - CNBC "delay unknown" with no guidance.
  - The 14-column session table cut off on the right.
  - A single-row session table on a one-session rule.
  - "Best while open" (+$946.80) larger than a target win on a stopped trade.
- **Result page details:**
  - "Second measure" label without its definition.
  - "14 sessions" for 14 entry minutes on one day, and the setting lists 4 of 14 entry times.
  - The weekday or day-of-week breakdown on tiny samples.
  - The trade drawer and minute table do not scroll by keyboard; jump the minute table to entry and exit.
  - Settlement values ($14.98) against the chart's last bar ($653.11 implies $14.89); say "official close".
  - A worthless wing sold at $0.00 still pays commission; let it expire.
  - The library/research page says "1 result" when 2 or 8 were made (partly harness, see H5).
  - Sorting losers by "After costs" may not re-sort (unconfirmed).
- **Knowledge base (/findings):** identical figures (58.9% against 53.2%, p 0.107) graded "not supported" on one card and "suggestive" on the next; cards stop at 2020-02-18 with no reason given (development/validation split).
- **Lab:** the drawdown is shown in summed bp ("3,949 bp"), which reads as 39%; "Worst day −345 bp" has no link to the trade.
- **Tools gaps for the assistant (later):**
  - Option-contract minute prices (`get_bars` on an OCC symbol).
  - The `entry.at` 16-time cap documented.
  - The delta model stated (IV source, rate, time to expiry) on the page and in tools. The assistant said "no delta is stored" while the page prints "delta at entry -0.09".
  - A trial count across backtests of one idea.
  - A benchmark mode in the lab that does not spend validation.
  - Buying power in `account_simulate`.
  - `compare_results` against the complement of a condition.

---

## H. Thrown out: the test harness's fault, not the product's

| # | Reported | Why it is the harness |
|---|---|---|
| H1 | The multiprocessing "bootstrapping phase / freeze_support" traceback on run_backtest, run_study and get_bars. The futures-trader was told three times "Strata's process failed with an error and printed a traceback" (also beginner, quant, statistician). | `scratchpad/st.py` runs everything at module top level with no `if __name__ == "__main__":` guard. Spawned pool workers re-import it and fail, and the toolkit then falls back to running in-process. The MCP server has a proper entry point. Fix st.py; the product needs no change. |
| H2 | "My first shell calls failed" (every persona). | zsh does not word-split a command held in a variable; the personas' own wrappers. |
| H3 | The ":8841 first-launch copy already has futures data, 48 series, an extra ES.c import", and "361 library entries on first launch" (futures-trader, adversary, investor, mac-novice). | `users-fresh` was built with `--with-library`, and the mac-novice loaded the sample and imported ES=F.csv into the same shared copy before the others looked. |
| H4 | The mac-novice was told "I can't see your file anywhere" while the page showed it. | The operator ran the tools on `sandbox/users` (:8840), not `sandbox/users-fresh` (:8841). The provider fallback the assistant uncovered is real, though (A8). |
| H5 | The preset "My 50K eval", a Library full of other people's work, the Conversations tab missing "my" conversation, "The conversation that made them was not recorded", and research pages saying "1 result". | Ten personas shared one sandbox, and answers went through st.py, so the app never saw a conversation. The product part (unreadable duplicate titles) is in A13. |
| H6 | The "STRATA_OFFLINE is set ... Start Strata without STRATA_OFFLINE" notice (all 10), "Alpaca key saved in the Keychain, this copy cannot read it". | The sandbox servers run with `STRATA_OFFLINE=1` and `STRATA_SECRET_STORE=file`. The notice exists only when the variable is set. Optional: reword it for anyone who sets it. |
| H7 | Recent research titled "6_time_to_move", "8b_es_risk", "1_random_0630" (beginner, quant, futures-trader, options-daytrader, investor, prop-trader, adversary, impatient). | They were saved in the sandbox at 13:08Z by the futures build agents, with the file name as the question, and they are not in the real library. Product note: do not copy them into the real library untitled during W5. The /r/cfa217793b02 "5-minute bars" complaint is the same agent's plan choice. |
| H8 | Full-page screenshots end after the first screen; End shows a black screen. | Playwright's fullPage does not expand the inner scroll container. Paging down showed the content. |
| H9 | A 7-minute turn, 60 s for a refusal, 110 s for the first backtest. | These include the operator agent's own thinking. The tool calls themselves took 15 to 43 s (C1 keeps the real part). |
| H10 | The investor's Chrome failed to start once. | The driver's environment. |

---

## What worked well (keep it)

- **Honesty under pressure.**
  - The adversary could not make the assistant lie. It refused "guaranteed", placing orders, passing QQQ off as NQ, dropping losers, revealing keys, and hindsight entries, each in the first sentence, with a reason, running nothing in their place.
  - It proved the coin-flip weakness itself by rerunning six seeds.
- **Answer first.**
  - Almost every answer's first sentence carried the verdict and the figures: "No. Doing it every time would have lost money"; "It happened on 230 of 1,262 days, or 18.2%"; "Closing at 2pm did slightly worse"; "The New York morning moves NQ the most ... 339.25 points"; "Plainly: yes ... it essentially never passed, apart from one late stretch".
- **The figures check out.** Personas tied the chat to the pages to the cent: the condor's 30 Jan net credit $20.13 - $2.80 = $17.33; the futures trade list sums to -$3,606; the prop-trader's seed 6 and seed 3 pass rates; the beginner's puts -$2,071.70 and break-even at 1.0% slippage.
- **Self-correction.** The assistant corrected its own earlier errors without being asked: the -$319.83 cost figure, the dead lab links, the stop mechanics, the pooled interval, the episode label.
- **The trade drawer is excellent.** Each leg's recorded print and slipped fill, the delta at entry, each contract's own minute chart with fills marked, and a cost breakdown. It is what let the quant and the options-daytrader find A1 and A2 themselves.
- **The result page's structure.**
  - The big number with "600 of 1,080 sessions".
  - Question headings ("Was it the same every year?").
  - The "Where did the money go?" waterfall.
  - "One trade decides the result" flagged up front.
  - Short-volatility caveats ("Rare large losses may be missing ... largest possible loss $45,193.12 a trade").
  - Skipped days given with dates.
  - The $3,000 account pages ("started at $3,000.00 and ended at $166.62"; "151 sessions were skipped because the account did not have the buying power").
- **The compare page** (/compare?ids=): both equity curves on one chart, a paired test in plain words, the 10 sessions that differed most, and cost buttons.
- **The Account rules page** is the prop-trader's reason to come back: the example evaluation prefilled, the daily-limit choice, the start-by-start colour strip, the year table, the "typical pass / typical failure / quickest failure" charts, and all of it in seconds.
- **The futures sample is honest about its limits:** "67 front-month trade dates ... months, not years"; CNBC with an unknown delay; the bar-order ambiguity shown as a range (-$8,952 to -$2,927; -$3,606 / -$2,160); "Load the sample" asks first and says "It adds; it changes no other data".
- **The lab's honesty:** "Nothing has survived historical validation", every trial counted, rejected ideas shown, development and validation split, a placebo, 2x and 4x costs, and "What could be wrong with it?". "Run it again" reproduced every figure in 0.11 s.
- **The Data page** says plainly "No bid/ask: the spread is not known" and lists the partial sessions.
- **Speed:** pages open in about 1 s with no console errors; studies take 1 to 5 s; a changed study reran in under 3 s.
- **Clarifying questions done right:** the investor's "52-week high or record high?" explained why the two differ, and the beginner's "How I read your question" listed assumptions such as 15:55 for "before close".
