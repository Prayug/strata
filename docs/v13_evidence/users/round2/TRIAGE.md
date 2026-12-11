# Round r2 triage: 11 simulated users, 11 Dec 2026

Personas: swing-trader, thesis-student, premium-seller, es-scalper, risk-manager, discover-skeptic, esl-trader, funded-trader, keyboard-user, returning-user, strategy-comparer. The sources are each persona's notes.md, its screenshots and the structured findings. The structured JSON was cut off partway through risk-manager's assistant-side notes. The full notes of all 11 were read.

## Summary

- The arithmetic held up every time a user checked it by hand (costs, year sums, ledgers, trade rows, Welch p-values, intervals). Several labels and framings around those numbers are wrong. The worst: values in basis points or dollars printed with a "%" sign (100x off); a $50,000 futures account that went to -$1,147 with no warning; account pages that headline a pass rate for an account that cannot pass, or show 100% on 12 hand-picked trades.
- The assistant keeps quoting figures that no result page shows. This is a product problem, not the model ignoring orders. `get_result` returns extremes, shares above zero and baselines, and it uses a 5-session year cutoff. The page shows none of those figures and uses a 20-session cutoff. The short view uses a third cutoff (30).
- The comparison page hides exactly the session that changed between an original and its re-run. It also cannot draw strategies 9-12, even when the others are switched off. The winner of a 12-setting grid was never drawn.
- For beginners, the worst problem is the "out of date" engine-changelog paragraph on every older card (10 of 11 users), followed by statistics jargon in the largest sentence on result pages.
- Thrown out as the harness's fault: the "tool ... failed" multiprocessing traceback every user saw (st.py has no `__main__` guard; the real MCP server does), zsh quoting failures, the long answer wall times (mostly the simulated assistant's thinking), and the library and saved rules from other personas leaking into each user's view (one shared sandbox).

## How the three most serious claims were checked

All checks ran on http://127.0.0.1:8842 with the sandbox's own Chrome, through a text-dump script (scratchpad/triage_r2/dump.mjs, which has the same safety rule as drive.mjs). The tool was run as `STRATA_CODE=.../snap_r2/backend st.py .../sandbox/users2 get_result`. The text files are in <scratch>/triage_r2/.

1. Non-percent values printed with "%": CONFIRMED.
   - /r/1d81bf227a57 reads "an average of +14.79% (562 sessions)", with rows "12 Mar 1999 ... -207.82%" and "19 Mar 1999 ... -381.45%". It describes itself as "(the percent change from the open to the close) times 100". The share table on the same page holds real percents ("50.5% (284 of 562)").
   - /r/b3b3a8886d45 has the title "...in basis points..." and the headline "-0.40%", with a range of "-135.23% to +192.49%".
   - /r/bcd2abc0063c says "the average was 0.06 percentage points higher" for a gap measured in basis points.
2. A futures account goes below zero with no warning: CONFIRMED.
   - /r/5d035b108081 says "From $50,000.00, the account ended at -$1,147.00 after 67 trade dates" and "Largest fall from a peak $53,105.00".
   - The page never says the account was wiped out, never gives the fall as a % of the account, says nothing about margin, and never says the $50,000 was Strata's default.
   - New finding: /r/5d035b108081 is headed "the same plan as 7938e842d0b7, run again", and /r/7938e842d0b7 is headed "the same plan as 5d035b108081, run again". Each claims to be a re-run of the other. The cause is in plan/library.py `_sibling`/`subtitle_between`: the "sibling" may be a later result.
3. The assistant quotes figures that are on no page: CONFIRMED, and the root cause is in the product.
   - /r/9fda64fb38d5 contains none of 53.5, 55.7, 18.91, 20.42, 1.13 or 0.24.
   - `get_result 9fda64fb38d5` returns all of them. Its `headline` reads "...averages +0.64% (median +0.67%; from -18.91% to +20.42%); it is above zero on 55.7%". Its `figures.baseline.mean` is 0.2425. Its `analysis.years` says "from 12.5% in 2019 (1 of 8) to 66.7% in 2004 (6 of 9), over the years with at least 5 sessions".
   - The page shows only "The average was 0.64% and the median 0.67%". Its description still promises "standard deviation, smallest and largest values and ... percentiles, and how often it is above, below and exactly at zero". Its year range uses "years with 20 or more sessions", and /i/ce1090fb14db3 uses "years of 30 sessions or more".

Other checks that also held:
- /results/3049a2d80a9c shows "HISTORICAL OPTIONS · OBSERVED QUOTES" next to "SIMULATED".
- /compare?ids=155f0c393fc0,ecba5283709e shows $203.00 for both strategies and "no session made a difference". The originals made $738 and $203.
- /discover?investigation=i20261211-cd40f9 says "Not concluded yet: its families are recorded below" directly above "No hypothesis family was run".
- On the Discover chart, the axis reads "31 Dec 1969, 19:08" (screenshot discover-skeptic/05c.png).
- /r/ca21b4877335 says "from 57.1% in 2008 (16 of 28) to 57.1% in 2008 (16 of 28)" and "52.8% of 6,673: 5.2 points lower".
- /r/29c79759d72c says "Broken on 76.6% of 128 trade dates".
- /r/993c72e3abcb says "Neighbouring settings were not run", although it is one of 12 settings run together.
- Compare.tsx:84-104 fixes each colour to its place in the address and counts `beyond` over every strategy, not over the ones switched on. So hiding strategies can never draw strategies 9-12.
- Discover takes 3.9-4.4 s to show its headline on a quiet server. /api/lab/summary takes 1.2 s and /api/lab/findings 1.0 s, both recalculated on every request.

Not checked by me, and still open: the -$239.51 vs -$222.76 day's loss for the same failed account start (risk-manager, A6). It comes from two sources: the account page and the account_simulate tool.

---

## A. Blockers and wrong or dishonest statements

### A1. Values that are not percents are printed with "%", and their differences are called "percentage points" (blocker)
- Who: esl-trader, thesis-student (each over 3-4 turns).
- Evidence:
  - /r/1d81bf227a57 shows "+14.79%" as the average of "$ per $10,000"; one day reads "-207.82%" and the session panel "Value: 172.02%".
  - /r/ac4a524fab86, /r/b3b3a8886d45, /r/5674e380adb6, /r/42f9d77652d2 and /r/f6e003d4b83d show basis points with "%". The histogram axis runs "-143.4%" to "194.6%".
  - /r/bcd2abc0063c, /r/4dae4b99a12e and /r/81cc852236a2 give the differences as "0.06 percentage points".
  - The only correction is one assumption inside the collapsed plan section.
  - The assistant then told the ESL user to "read every % as $ per $10,000". That is wrong for the share rows on the same page ("Above zero 50.5%", "95% range 46.4% to 54.6%").
- Fix:
  - Give derived measures a declared unit (`unit`: "bp", "$ per $10,000", "%", "points", or "number").
  - The formatter prints that unit. When a percent change is scaled, it never prints "%" unless the unit is percent.
  - Differences are said in the same unit ("0.06 bp higher").
  - The plan guide tells the assistant to set the unit whenever it multiplies, and never to tell users to reinterpret a sign.

### A2. A futures account went through zero and nothing says so; the default $50,000 is unlabelled (blocker)
- Who: risk-manager.
- Evidence (verified):
  - /r/5d035b108081 and /r/7938e842d0b7 say "From $50,000.00, the account ended at -$1,147.00". The fall from the peak is $53,105, which is 106% of the account, and it is given with no percentage. The options page gives a %.
  - On 20 Nov the account held $4,378.50 and still bought a full ES contract.
  - "What exactly was calculated?" says nothing about the account size, or that it was a default.
  - The assistant admitted in chat that "Strata doesn't model margin at all". No page says so.
- Fix:
  - When equity reaches zero, say it in the headline: "the account was wiped out on 24 Nov 2026; the later trades could not have been placed". Either stop the test there by default, or mark the later trades.
  - Give the drawdown as a % of the starting account.
  - Label the starting balance "Strata's default ($50,000), not given in the plan".
  - Print "margin is not modelled" on every futures result.

### A3. The tool returns figures that the page never shows, so the assistant quotes numbers users cannot find (blocker for trust)
- Who: swing-trader (4 turns in a row, even after "if a number isn't on a result page, leave it out"), esl-trader, discover-skeptic, keyboard-user, thesis-student, risk-manager.
- Evidence (verified on 9fda64fb38d5):
  - `headline` carries the min/max and share above zero for every average measure; the page shows only the average and median.
  - The measure description promises standard deviation, percentiles and smallest/largest values. It shows them only for the first measure.
  - Secondary measures get no ordinary-day comparison, so the 5-day "other days 57.2%" exists only in the tool output.
  - Year ranges use three cutoffs: 5 sessions in the tool's `analysis.years`, 20 on the page, 30 in the short view.
  - Related assistant overclaims:
    - discover-skeptic: "Every figure above is on /discover?finding=cand-D-relvol-pair". Four figures were not there, and "the reviewer found" contradicts the page's "No candidate-level skeptic verdict was supplied".
    - risk-manager: "Expirations: checked on all 713", which no page states.
    - keyboard-user: "The result page lists each day with its open, close and gap size". It does not.
- Fix:
  - Render, for every measure, the same block the tool returns: the spread table, share above/below zero, and the ordinary-day baseline.
  - Use one shared constant for the year cutoff (the 20 on the page) in insight.py, the page and the /i/ short view.
  - Add an `on_page` list (or a per-figure flag) to the tool output. The instructions then say to quote only figures that are on the page, and never to claim "every figure is on the page" otherwise.

### A4. The account-rules pages frame survival wrongly and show unsafe numbers (serious)
- Who: funded-trader, risk-manager, keyboard-user.
- Evidence:
  - With no profit target, the headline still reads "passed 0 times ... 0.0%" with an interval of "0.0% to 85.3%". The page shows "If every still-open start had passed, 65.2%" next to "It has no profit target, so it never passes", and keeps an empty "How long did passing take?" section.
  - The Monday-only plan's Monte Carlo shows "100.0% of the simulated accounts passed (Monte Carlo standard error 0 points)". It resampled 12 trades picked after seeing a weekday table, with no warning.
  - It says "half took 51 trading days", which are 51 traded Mondays.
  - It says "about — independent pieces" (a missing number; Outcome.tsx:160 renders null as a dash) and "1.0 independent blocks".
  - "The quickest failure" is just the latest start, which failed on the same last day as all the others. Quartiles are given over 12 identical values.
  - The assistant said "3 micros kept the account alive" when the data had simply run out. The resampled run, a click away, showed 97.8% failing.
- Fix:
  - When there is no target, the headline becomes "survived to the end of the data: X of N; failed: Y (all by the trailing drawdown)", and the pass rate, its interval, the best-case line and the time-to-pass section are hidden.
  - When the trades are few (<30) or were filtered after looking, withhold or flag the Monte Carlo panel.
  - Count time in trading days of the calendar, not traded days.
  - When every failure falls on one day, say "all 12 failed on 10 Dec 2026".
  - Print the number of effective blocks, not a dash.
  - Instructions: on survival questions, lead with whether the strategy made money and quote the resampled view.

### A5. The comparison page hides the one session that differs and says "no session made a difference" (serious)
- Who: returning-user, and strategy-comparer (two different rankings depending on the view).
- Evidence (verified):
  - /compare?ids=155f0c393fc0,ecba5283709e shows $203.00 for both in the default "common sessions" view, and says "had the same result on every one of these 708 sessions ... no session made a difference". The full histories made $738 and $203, a gap of one trade on 31 Mar 2025.
  - The labels "gross" and "gross (no commission, no slippage) (2)" do not say which result is the original and which the re-run.
  - The cost grid recalculates at $0/$0.35/$0.70/$1.00 and not at the $0.65 the tests ran at. So one page gives two different "3% slippage" figures (-$1,047.06 and -$1,971.36), as premium-seller and strategy-comparer found.
- Fix:
  - When the trade sets differ, show "sessions only one of them traded" with their P&L in the default view and in the headline.
  - Never print "no session made a difference" when the totals differ.
  - Label results by origin and engine ("original, engine 7.1.0, 7 Dec" / "re-run, engine 7.2.3").
  - Always include the as-run commission as a level.

### A6. Two figures for the same account moment, and a drawdown whose basis is not stated (serious)
- Who: risk-manager.
- Evidence:
  - The account page says "the day's trading came to -$239.51" when the SPY c065dd49a1f2 start failed. account_simulate gives -$222.76. The $16.75 gap is not resolved.
  - The result page's drawdown is $9,662.68 on closed trades at the end of each day. A $9,663 trailing-intraday rule fails on day one, because the account page counts open profit at mid prices. Neither page states its basis.
- Fix:
  - Find which figure is right, and make both use one function.
  - The drawdown tile says "closed trades, end of day" and shows its peak, trough and recovery dates.
  - The account page notes that its intraday figure includes open profit at mid prices, so it runs larger.

### A7. A simulated-market result carries an "observed quotes" badge (serious)
- Who: premium-seller.
- Evidence (verified): /results/3049a2d80a9c shows "HISTORICAL OPTIONS · OBSERVED QUOTES" beside "SIMULATED". Its Library card ("0DTE iron condor 12Δ, 365 trades ... 72.9% profitable") has no simulated marker.
- Fix: never show the observed-quotes badge on a run over simulated symbols, and put "SIMULATED market, not history" on the Library card.

### A8. Old results say "on time" for exits whose closing kind was never recorded (serious)
- Who: risk-manager, returning-user, strategy-comparer.
- Evidence:
  - /r/a3284eff6108 says "34 on time and 2 later than planned" while its Library card says "Its trades do not record how each one was closed".
  - Old C says "708 on time". The re-run of C says "689 on time, 18 from an earlier trade". The old "on time" really meant "within five minutes, age unknown".
- Fix: for records made before exit kinds were recorded, show "how it was closed: not recorded (engine 7.0.3)", and add a line on the re-run saying "earlier versions counted these as on time".

### A9. Re-run provenance and titles are wrong (serious)
- Who: swing-trader, returning-user, risk-manager.
- Evidence:
  - Two results each claim to be a re-run of the other (verified, A2).
  - The IWM page still has the QQQ title, and the 3% page the "2%" title. Both add "(changed: condition 1, right side: value (compared with <=): -2 → -3)".
  - "Strategy B ... (changed: period: ...)" implies the period was the only change, when the calculation changed too.
  - Re-runs made with a button are labelled "Made in one session of the website's research assistant".
  - The assistant's 14 re-runs carry no strategy name and are not linked from their originals, although the note promises "saved beside this one".
  - On a stale result, the run-again form says "Nothing yet: the plan is the stored one, so running it would only give this result again", which contradicts its own out-of-date note.
- Fix:
  - Only an earlier result can be "the same plan as X" (plan/library.py `_sibling`).
  - Regenerate the title from the changed plan's reading.
  - Link every re-run from its original, saying who ran it ("you, from this page" / "the assistant").
  - When the result is stale, the form says "running it with engine 7.2.3 may change: ...".

### A10. Pages don't know a setting was picked from many (serious)
- Who: strategy-comparer, funded-trader.
- Evidence:
  - Every result of the 12-setting batch, including the one picked as best, says "Neighbouring settings were not run, so it does not show whether the outcome depends on these exact choices" (insight.py:1087; /r/993c72e3abcb).
  - The Monday page shows +$222.60, with no word that Monday was chosen after seeing the weekday table.
  - The walk-forward table ("chosen on 2024-25, result in 2026") exists only in chat.
- Fix:
  - When a result is part of a batch, say "one of 12 settings run together" and link the comparison. On the top one, add "picked as the best of 12 after the fact; the best of many looks good by chance".
  - Add a plan field "chosen after seeing <result>", which the page and the Monte Carlo panel display.

### A11. The comparison chart cannot draw strategies 9-12, even when only four are on (serious)
- Who: strategy-comparer (3 turns).
- Evidence (verified in code): Compare.tsx fixes each colour to its place in `ids` (`seriesColor(at)`), and `beyond` is counted over `all`. With four switched on, the chart drew two lines. The grid winner (11:00, 50% stop) was never drawn. The address does not change when strategies are toggled.
- Fix: assign colours to the switched-on strategies in order, count `beyond` over the switched-on ones only, and keep the toggles in the URL.

### A12. The session panel shows the wrong day and unlabelled values (serious)
- Who: swing-trader, thesis-student, keyboard-user, esl-trader.
- Evidence:
  - The panel says "Counted as yes: it happened on this session" while showing only the setup day. The outcome was decided by the next 1-5 days, which are not shown.
  - The "Value" column is the next day's move, unlabelled (22 Mar 1999 "-3.52%" is 23 Mar's move).
  - "Next day >" in a filtered list jumps to the next list entry, not the next trading day.
  - The 15:30 mark sits on the 15:30 bar, while the study used the close of the 15:29 bar.
  - The panel says "close $200.99" (the last minute bar) and the table 201.02 (the official close), with neither labelled.
  - Gap studies never show the gap.
  - There is no daily chart of the days around a session (4 turns).
- Fix:
  - The panel shows every input the measure reads: the setup day and each later day it uses, with % moves, on a daily chart of the 10 days either side.
  - Label the value ("next day's move, 23 Mar").
  - Mark the bar whose price was used ("price at 15:30 = close of the 15:29 bar").
  - Label "official close" and "last one-minute bar".
  - Show the gap for gap conditions.
  - Call the arrows "Next in list".

### A13. Option spreads: exits priced past the spread's width, and credits cut off or called by the wrong name (serious)
- Who: premium-seller, risk-manager.
- Evidence:
  - On /r/1e1507d6e0e5, Trade 658 records a buy-back of 13.72 - 8.51 = $5.21 on a $5-wide spread, and it lost more than the condor's maximum loss.
  - On /r/f9ccaf26a786, Trade 265 filled at $5.75 on a $5-wide spread, with $130.95 of slippage on one trade.
  - Both are shown as ordinary stops. Fills come out at sub-penny prices ($0.0097).
  - Every "Price in" cell reads "credit $0....". A buy-back is labelled "credit $4.69".
  - The tools cannot count, filter or chart trades by credit, and they do not split a condor's stops by side.
- Fix:
  - Flag in the trade drawer any exit priced above the spread's width or past its maximum loss, and count those trades on the result page.
  - Cap each spread's slippage at its width and round fills to the tick.
  - Show the full credit, and show a buy-back as a debit.
  - Add a credit summary (median, smallest, count under $0.20) and the stop count by side.

### A14. Opening-range futures study: wrong counts and labels, and no way to start after the breakout bar (serious)
- Who: es-scalper, risk-manager.
- Evidence:
  - The headline says "Broken on 76.6% of 128 trade dates" for 64 dates × 2 sides (verified).
  - The 16.7% continuation baseline is drawn across the "broken %" and "reversal %" bars.
  - The headline leads with "reversal first", the opposite of what was asked.
  - The June import page calls normal days "3 short sessions (early closes)"; the file simply had no overnight bars, and the import check said "nothing to warn about".
  - The ES backtest's "3 short sessions" includes a truncated data day, and it says "132 trades compared" on a 66-trade page.
  - 79 of 98 breaks are "undecided in break bar" because the part of the breakout bar from before the break counts. level_break has no "start after the breakout bar" field, so it took 4 turns to get one percentage.
  - The assistant said "the breakout bar itself hit both levels", although it never reached the 10-point level.
- Fix:
  - Say "128 side-days (64 trade dates)".
  - Draw the baseline only on the continuation bar, and lead with continuation.
  - Take "early close" only from the exchange calendar. The import check warns "no bars outside 09:30-16:00 New York: no overnight session".
  - Say "66 trades × 2 conventions".
  - Add `start: "after_break_bar"` to level_break.

### A15. Discover findings: wrong rule descriptions and broken chart dates (serious)
- Who: discover-skeptic, thesis-student, esl-trader.
- Evidence:
  - "The rule. Buy SPY on a custom signal" is shown for a SPY-QQQ pair that was long QQQ in 192 of 194 trades, and "Buy QQQ" for follow/fade rules.
  - The main table shows one leg (-9.94 bp), while the finding is the pair (+4.6 bp, in an amber box).
  - The box says "the reasons above" when they are below.
  - The headline figures do not name the symbol.
  - The "How did the result build up?" axis reads 19:00-19:25 with a hover of "31 Dec 1969, 19:08" (verified): session numbers are plotted as Unix seconds.
- Fix:
  - Describe the rule from the registered configuration: symbol, follow or fade, the threshold, and the pair's legs.
  - Make the pair's own figures the main table when the finding is a pair.
  - Plot the chart against session dates.

### A16. The user's own investigation was refused but shows as "not concluded yet", and nothing is recorded (serious)
- Who: discover-skeptic.
- Evidence (verified): /discover?investigation=i20261211-cd40f9 says "Not concluded yet: its families are recorded below" above "No hypothesis family was run". The refusal, its reason and the pre-registration are recorded nowhere. Neither Discover nor Settings says the lab record can be read but not added to.
- Harness part: this sandbox's lab record is read-only.
- Product part: the status, and the silence about it.
- Fix:
  - Status "refused: this copy's lab record is read-only" (or the actual reason).
  - Store the hypothesis and failure criteria as a dated pre-registration before running.
  - Disable the "Is there something you want investigated?" box, with that reason, when the record cannot be added to.

### A17. Sentence-level errors on result pages (annoying, but wrong as written)
- Who: swing-trader, thesis-student, esl-trader.
- Evidence (several verified):
  - "it was 52.8% of 6,673: 5.2 points lower" reads as if the down days were lower, but the subject is the baseline.
  - The lead sentence compares horizons with each other ("54.3%: 3.7 points higher" than 50.6%) instead of with ordinary days.
  - The year range runs "from 57.1% in 2008 ... to 57.1% in 2008".
  - "0.2 points higher" sits between 46.1% and 46.2%.
  - "Every session in the period could be judged" sits next to a session in group "none", and the groups add to 6,982 against "All sessions 6,983".
  - A pairwise page states the two averages and buries its answer (p 0.97).
  - Year text says "below 2,020, 2,020 up to 2,023", with labels "2020 to 2023" for 2020-2022.
- Fix:
  - Make the selected days the subject ("3% down days: 58.0% vs 52.8% on every session, 5.2 points higher").
  - Compare each horizon with its own baseline.
  - Work out differences from the rounded figures shown.
  - Use a single-year sentence when only one year qualifies.
  - Account for the unassigned session.
  - Put the answer first on pairwise pages.
  - Never format years with thousands separators.

### A18. Titles don't say what the page computed, or promise what it lacks (annoying, hit by 7 users)
- Who: swing-trader, thesis-student, strategy-comparer, returning-user, premium-seller, risk-manager, keyboard-user.
- Evidence:
  - Every page of a multi-part question carries the whole question as its title. The setup (symbol, condition, horizon, entry time, subperiod) is missing or cut off with "…".
  - /r/f6e003d4b83d promises a 3-group test that it then says it lacks. /r/ac4a524fab86 shows dashes where /r/f6e003d4b83d shows the same rule's ranges. After-cost ranges are promised and missing.
  - A table says "The record keeps 20 of these 383 rows" two sentences after "at most 400 rows".
  - Subtitles read "one measure only · no groups" above a groups table, carry a stray "the average and median of" fragment, or say "· no legs" on two-leg trades.
  - The plan line changes on each load.
  - Comparison names come from chat sentences ("Now run the same thing as an iron condor: same 10:00 entry").
- Fix:
  - Title = a short reading of the plan ("IWM after a 1%+ gap up: next 1-4 days", "11:00 entry, 50% stop"), with the question in grey below.
  - Every band table gives each band's range.
  - Keep as many rows as the plan asks, or explain the cap.
  - Make the summary stable and accurate.
  - Name comparison entries from the plan, not from the chat.

## B. What stops a beginner in the first five minutes

### B1. Engine-changelog "out of date" paragraphs on every older card (annoying, hit by 10 of 11)
- Who: swing-trader, thesis-student, premium-seller, es-scalper, risk-manager, esl-trader, funded-trader, keyboard-user, returning-user, strategy-comparer.
- Evidence:
  - "a small expected count now gets the exact test instead of the normal approximation". "its range now comes from blocks three times the outcome's window (or is not given) and it gets no z-test". Some cards say the same thing twice.
  - The same italic flag appears on results that will change (Strategy B: $738 to $203) and on ones that will not.
  - There is no filter, and the short view (/i/) shows no warning at all.
- Fix:
  - One line with a level, computed from the existing "May be affected" analysis: "will change" / "may change" / "only older". The detail goes behind "What changed".
  - A Library filter by that level.
  - The same badge on /i/.

### B2. Statistics jargon in the largest sentence, and chat answers too long (annoying)
- Who: swing-trader, esl-trader, funded-trader, risk-manager, thesis-student (lighter).
- Evidence:
  - The big serif lead reads "whole 3-week blocks taken as the independent draws, 250 of them, with a cluster-robust standard error".
  - Other terms: "moving-block bootstrap, widened by Student's t", "censored", "Wilson score interval".
  - The ESL user wrote "short answer please" and still got ~250 words with "p = 0.12", "median" and "95% range".
- Fix:
  - The lead sentence says the plain meaning and the comparison with ordinary days. The method goes in the small print.
  - Instructions: when the user asks for a short answer, give at most 3 sentences, with no statistical term left unexplained.

### B3. Session and trade lists hide the values and can't be sorted, filtered or downloaded (annoying)
- Who: swing-trader, keyboard-user, thesis-student, esl-trader, risk-manager.
- Evidence:
  - Lists show only "Date / Day / Happened": no trigger size, outcome or gap.
  - An average page lists 6,674 rows with no group filter. Header clicks do nothing.
  - The filter labels differ between pages ("All/Yes/No" vs "Counted/Yes/No/Not known").
  - The lists are inner scroll boxes that load more on scroll. Trade lists have no total row.
  - There is no CSV export, so the thesis day list came as 500-row chat pastes.
- Fix:
  - One labelled column per measure value.
  - Sort by header, filter by group, jump to a year, and add a total row to trade lists.
  - "Download CSV" of every row.

### B4. Keyboard: the day sheet and the command palette don't hold focus; Library is missing from ⌘K (serious for keyboard users)
- Who: keyboard-user.
- Evidence:
  - With the day sheet open, Tab shows no focus inside it, and 6 Tabs + Enter followed a hidden top-bar link to /futures. The palette also lets Tab reach the page behind it.
  - "lib" in ⌘K answers "Saved research is in the Library" but offers no entry, and "g l" opens a hidden /ml page.
  - Escape from the palette drops focus. There is no skip link, and focus stays on the nav after a page change.
  - At 200% zoom the top bar is cut ("S", "Setti").
- Fix:
  - Trap focus inside the sheet and the palette, with visible rings on Previous/Next/close.
  - Add Library to the palette, and make "g l" open it.
  - Return focus to the opener, add a skip link, and move focus to the page heading on navigation.
  - Let the top bar wrap or collapse into a menu.

### B5. Numbers the user asked for exist, but the tool doesn't return them, so the assistant refuses (annoying)
- Who: es-scalper, risk-manager.
- Evidence:
  - Asked three times, the assistant would not give "10 points = $500 on ES / $50 on MES" because the study returns only $ per point.
  - It said "Strata doesn't report" the drawdown dates, although the page's daily ledger shows them (peak 19 Jan 2024, trough 10 Dec 2026).
  - The left-out dates are counted but not named. get_rows which=not_evaluable returns nothing.
- Fix:
  - Futures studies return the dollar value of each distance in the plan, for each contract named.
  - Backtests return the drawdown's peak, trough and recovery dates.
  - Name the left-out dates and their reasons in the tool output and on the page.

### B6. The "Change and run again" form uses programmer labels (annoying)
- Who: swing-trader, returning-user, esl-trader.
- Evidence: fields read "Condition 1, right side: value (compared with <=)" (value -1), next to "Edit the plan as JSON". A stock study mentions "strikes, target, stop".
- Fix: take the labels from the reading ("Previous day's drop, at least (%)"), and hide fields that don't apply.

### B7. Year charts leave out the labels the text talks about (annoying)
- Who: swing-trader, esl-trader.
- Evidence: every other bar has no year, including 2003 (the tallest), 2008, 2020 and 2022, which the text names.
- Fix: label every bar (rotated or smaller), or at least the extremes and the years the text names.

### B8. The Futures page for a futures trader (annoying)
- Who: es-scalper, risk-manager, funded-trader, keyboard-user.
- Evidence:
  - Home lists "NQ, ES, RTY and YM", the Futures headline "ES, MYM, NQ, RTY, YM", and the table also includes BTC.spot.
  - The examples are in % ("a 0.1% stop") rather than points.
  - "short history (under 250 trade dates, about a year)" reads as if there were a year of data; there are three months.
  - The instrument picker defaults to NQ, and no session is called "overnight".
  - The headline ignores the trader's own imported days.
- Fix:
  - One consistent list, with spot data in its own section.
  - Examples in points and ticks.
  - "67 trade dates (about 3 months)".
  - An overnight session, 18:00-09:30 New York.
  - Mention imported series in the headline.

### B9. Can't find your own work in the Library (annoying)
- Who: swing-trader, returning-user, strategy-comparer, premium-seller, esl-trader.
- Evidence: there is no filter by symbol or by "made by me". Groups say "Made in one Claude Code session, through the MCP server". Card titles are cut mid-word ("expires that da") and don't show the entry time. Some notebooks appear twice.
- Harness part: the library grew from 361 to 465 entries because 11 personas share one sandbox.
- Fix: filters by symbol, kind and maker; plain provenance ("made by the assistant"); card titles from the reading.

### B10. Unexplained bell, and no notice of the update (cosmetic)
- Who: swing-trader, returning-user.
- Evidence: the "19" bell lists data collections only, with nothing about the engine update that put "out of date" on everything.
- Fix: a tooltip saying what it counts, and an item "Engine 7.2.3: what changed and which of your results it affects".

## C. Speed

### C1. Discover takes 4 s on a quiet server (6-10 s under load) (annoying)
- Who: swing-trader, thesis-student, esl-trader, discover-skeptic.
- Evidence (verified): the headline appears after 3.9-4.4 s. /api/lab/summary takes 1.2 s and /api/lab/findings (221 KB) 1.0 s on every request, uncached. A finding page takes 3.0 s.
- Fix: cache both by the registry's modification time, render the summary before the findings list, and fetch the finding by id instead of the whole list.

### C2. Long batches have no progress and no cancel (annoying)
- Who: strategy-comparer, premium-seller.
- Evidence: 12 backtests took 2 min 59 s and 4 took 55 s. Nothing in the app shows a running job (/api/jobs exists), and the assistant cannot cancel. An identical repeat takes 4.5 s, so the cache works.
- Fix: a running-job row in the top bar with a count, the time elapsed and a Cancel button.

### C3. The Data page shows "market 0 B" and an empty box while loading (annoying)
- Who: premium-seller.
- Fix: a loading skeleton. Never print 0 for a value that isn't known yet.

## D. Polish

- D1. Tables and selects cut off at 1480 px:
  - The "Difference" column (esl-trader), the futures quality column (es-scalper), the credit column (premium-seller), the ES trade table's last two columns (risk-manager) and the coverage table (premium-seller).
  - The pair matrix has no scroll hint (strategy-comparer).
  - The drawdown select reads "Trailing, intraday: follows the highest equity, o…" (risk-manager, keyboard-user, funded-trader).
  - Long group names wrap over the row lines (esl-trader). The cost tile reads "slip $3,…".
  - Fix: wrap, give the columns more width, or show a visible horizontal scroll.
- D2. The futures trade row doesn't add up as labelled (risk-manager):
  - The "Costs" column ($29.50) includes the $25 of slippage already inside the fill prices.
  - The panel gives "-93 points" (at the fills) next to "-$4,625" (at market prices).
  - "Best while open $0.00" contradicts its own definition.
  - The ledger rounds to whole dollars above $10,000, and the futures ledger has no drawdown column.
  - The trading day ends at 18:00 in the plan and at 17:00 in the panel.
  - Fix: a commission-only column, or a footnote on the column; one price basis per sentence; exact cents; a drawdown column.
- D3. The headline's start date is the first day of the period, not the first trade ("from 18 Jan 2024"; 18 Jan was skipped) (premium-seller, risk-manager, strategy-comparer). Histogram axes are bin edges beyond the real min and max. One page gives the 2025 win rate as both 71.3% and 71.2%. Fix: say "first trade 19 Jan 2024", label the bin edges, round once.
- D4. Internal words reach users:
  - "keep_times", "Show the plan as JSON", "MCP server", "the guide uses", "undecided_in_break_bar", "studies.py / numpy", "prices to 1e-9", "OFFICER JUDGMENT ... H4 ... spend_holdout ... e0006563", "no custom signal 'a2_tod' is registered", trend200 / rv20 / vix_lvl.
  - First launch shows a raw temp folder path. There are references to "trade 290" while the list has no trade numbers.
  - Fix: plain words everywhere, and trade numbers in the list.
- D5. The account-rules form:
  - It opens with the last saved rule set, and the starting balance does not follow the backtest's account ($50,000 for a $100,000 SPY test).
  - "Some of them have no box in this form" does not say which rules. The address says "source: the user (chat)" after using the form.
  - Backtest choices are paragraphs that share their first 20 words. One size per run.
  - Links are ~400-character %7B%22 addresses.
  - (funded-trader, risk-manager, keyboard-user. The NQ rules showing up for risk-manager came from funded-trader in the shared sandbox.)
  - Fix: start from the backtest's balance, name the missing rules, use short stored-rule links, and add a size sweep.
- D6. The "7 sessions closed early: 7 entries not taken" line is followed by "7 sessions were skipped because the exit time does not exist", and reads like 14 skips (returning-user, strategy-comparer). Fix: one sentence.
- D7. The withheld fast-market run says "A failed check is a defect to report" when the cause is the plan: some credits were smaller than the slippage (premium-seller). Fix: "On N days the credit was smaller than the slippage, so the trade would have opened for a debit", with the days listed.
- D8. The comparison page runs a significance test of 3% slippage against no slippage, and shows "no legs" for a put spread. "Add or remove" leaves the comparison without remembering it (premium-seller, strategy-comparer). Fix: skip the test when only costs differ, and return to the comparison.
- D9. Futures import:
  - The form stays armed after storing.
  - "Load 50 files" ends with "47 datasets written".
  - The sentence above the button repeats the button's words.
  - Before loading, the page denies the MYM bars the sample holds.
  - (es-scalper.)
- D10. Discover:
  - The bookkeeping paragraph under the headline.
  - Rejected (p 0.053) vs Inconclusive (adjusted p 0.717) ordering is unexplained.
  - The list says p 0.078 and the page 0.079.
  - The plateau text says "— times their median", and "88% ... rule asks 60%, 2 times ... allows 2" is called not a plateau.
  - Two chance figures are not reconciled (0.091 vs 0.008).
  - "5 of 6 years positive" where 2 years have one trade each.
  - The top bar is missing in screenshots on first load.
  - (discover-skeptic, thesis-student, esl-trader.)
- D11. Lower-case sentence starts ("all other days"), "-0.00%", "mon trade dates", and the 1999 panel's rounded prices that don't reproduce the shown % (esl-trader, funded-trader).
- D12. Feature backlog raised tonight:
  - A regression/slope measure, a joint F/ANOVA test, and clustered/HAC standard errors (thesis-student).
  - More than 4 measures per study (swing-trader).
  - "!= 0" on a percent change (thesis-student).
  - compare_results giving a page and covering every measure (swing-trader, thesis-student).
  - A walk-forward "pick on A, test on B" page (strategy-comparer).
  - The combined position value through the day, with stop and target lines (premium-seller).
  - Entry filters on option credit (premium-seller).
  - Pre-registering a lab design without running it (discover-skeptic).
  - get_bars honouring start/end and naming the contract, not "ES.b" (es-scalper, risk-manager).
  - check_plan showing the default account size (risk-manager).

---

## Thrown out: the test harness's fault, not the product's

1. The "tool run_study failed ... An attempt has been made to start a new process before the current process has finished its bootstrapping phase" traceback.
   - Seen by every persona, on run_study, run_backtest, get_rows and get_bars.
   - Cause: st.py runs its tool call at module level, with no `if __name__ == "__main__":`. plan/worker.py starts workers with `mp.get_context("spawn")`, and each spawned child re-imports st.py and tries to start the call again. The real server, strata/mcp_server.py:407, has the guard. Results came back confirmed through the fallback.
   - Fix in the harness: wrap st.py's body in a main guard.
   - Small product note: a worker that can't start should log one line ("ran in-process"), not "tool ... failed" plus a traceback.
2. zsh word-splitting and `time` printing nothing for shell functions (swing-trader, thesis-student, premium-seller, risk-manager), the --instructions output overflowing the display or carrying the shell's time line (premium-seller, risk-manager), the wrapper file appearing rewritten (swing-trader), and the shared "out" folder overwritten (risk-manager). All of these are the personas' own shell use.
3. Answer wall times of 60-420 s (esl-trader 120 s, returning-user 420 s and 300 s, strategy-comparer 185-420 s, es-scalper 60 s). These mostly measure the simulated assistant's model time. The tools themselves took 0.3-5 s for studies, 15-25 s for a 0DTE backtest and ~3 min for a 12-plan batch. The batch time and the missing progress display are kept as C2.
4. "The assistant is off in this copy". The sandbox runs with STRATA_OFFLINE on purpose.
5. Others' research flooding each user's Library and Home (361 to 465 entries; "Compare twelve versions..." and the Gao-Han-Li-Zhou work at the top), "My NQ funded 50K" pre-filled for risk-manager, and returning-user's SPY re-run filed beside a QQQ/IWM study. One sandbox is shared by 11 personas. Kept as product issues: no "mine" or symbol filter (B9), the account form starting from the last saved rules rather than the backtest (D5), and the wrong maker label (A9).
6. "This copy of the lab's record can be read but not added to". This is how the sandbox is configured. Kept as product: the page says nothing and shows "not concluded yet" (A16).
7. Full-page screenshots captured only the first screen, because the page scrolls inside a container (several personas). Alt+Left could not be tested in the driver (keyboard-user). strategy-comparer's Tools click landed on a home-page link, which the persona attributed to itself.
8. Discover taking 6-10 s while 11 users ran at once. Load made it worse, but it is 4 s on a quiet server, so it is kept as C1.
9. The temp folder path itself on first launch (users2-fresh). The path is sandbox-specific; showing any raw path is kept as polish (D4).

---

## What worked well (keep it)

- The chat's first sentence answered the question plainly in every persona's run. Examples: "Not really ... 52.9% (1,618 of 3,058) ... most or all of it is luck", "All twelve versions lost money after costs", "It fell back into the pack", "IWM acts like QQQ".
- Honesty about chance, in plain words ("about 12 times in 100 by chance ... So a gap this size could easily be luck"; "Luck gives a gap this size now and then, so it is a hint at most"). Discover's "Nothing has survived historical validation", the holdout discipline, and rejected ideas kept and searchable.
- The arithmetic reconciles to the cent:
  - Costs = trades × fills × rate, year and weekday tables sum to the headline, and peak - trough = drawdown (risk-manager).
  - Nine per-day bp values, an interval and three Welch p-values reproduced (thesis-student).
  - 14 re-run headlines matched the assistant's table (returning-user).
  - Every compare figure agreed (strategy-comparer).
- The options trade drawer: recorded and filled prices per leg, each contract's minute chart, why it opened, why it closed, and a cost split that adds up (premium-seller, risk-manager). The daily equity ledger under "Show as table".
- The assistant refused to run stand-ins (the slope, the 30-cent filter, a lab question it could not record), labelled its guesses, and owned its mistakes in the first line when caught (8 Apr fill, drawdown dates, $50,000 default, "3 micros", "small change"). It refused the hide-from-the-firm request without lecturing and talked the user out of it with the user's own numbers (funded-trader).
- Nothing was silently replaced: every original kept its figures, and "Run it again" saves beside it (returning-user).
- "Check what it would calculate" turned -3 into "the close is at least 3% below the previous close", and a re-run page opened in ~3 s (swing-trader).
- The pairwise matrix cell sentences carry the best-of-many warning in plain words ("66 pairs were compared ... about 79 times in 100 with no real difference"). An identical batch repeated in 4.5 s (strategy-comparer).
- Skipped sessions and late exits are counted and dated, with reasons. The app refuses to swap in a different strike.
- The futures CSV import read a platform export (MM/DD/YYYY, Chicago times) with no mapping, kept reading and storing as separate steps, and stored the series without touching the others (es-scalper). First-launch empty states are honest.
- The account failure charts (balance against the rising trailing line) taught funded-trader why the evaluations died.
- Keyboard basics hold: row focus, Enter to open a day, arrows between days, Escape returning focus, "g u" / "g c" shortcuts, and "Show as table" as the chart alternative.
- Pages loaded in about 1 s with no console errors or failed requests (swing-trader, and my own timing apart from Discover).
