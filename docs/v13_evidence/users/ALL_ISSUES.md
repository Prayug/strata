# Everything the ten simulated users reported in round r1 (350 items), grouped by where it happened, most severe first

Each line: [severity] persona:turn | title | where. Then what happened / what was expected / evidence.


## account page

1. [blocker] prop-trader:turn2 | Account result page contradicts itself on how many starts passed | http://127.0.0.1:8840/account?result=b557c438a149 (8b_es_risk, My 50K eval, intraday trailing, threshold locked at 0, da
   - happened: Headline says the stricter reading 'passed 3 times, failed 61 times and was still open when the data ended 2 times'. The table directly below says 'Passed 1 / Failed 63 / Still open 2 / Not decided 10', and the colour strip shows one green block. 'What ended the failed attempts?' says 61. 'What limits this answer?' says '4 starts end differently under the two orders' while the table says 10 not decided. The table note says 'a row adds up to more than its starts' but 1+63+2 = 66, exactly the starts.
   - expected: One set of counts used everywhere on the page: headline, strip, table, failure reasons and limits.
   - evidence: <scratch>/users_r1/prop-trader/14a.png, 14d.png
2. [serious] prop-trader:turn1 | Account rules page has no way to describe my own strategy | http://127.0.0.1:8840/account
   - happened: The only input is a 'Stored backtest' list of about 35 existing entries (cryptic codes like '8b_es_risk · ES', plus many near-duplicate 'Strategy E's sessions: Strategy D (reverse), gross · SPY' entries). Nothing on the page tells me how to get my own strategy into that list or what '8b_es_risk' actually trades.
   - expected: Either a way to describe the strategy here, or a line saying how to create one (for example 'ask on the Ask page, then pick it here'), and readable names showing the entry, stop and target.
   - evidence: 
3. [serious] prop-trader:turn1 | Result link does not bring the result back | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: The address changed to ?result=b557c438a149 as soon as I pressed Save, before I ran anything. Opening that address again showed my rules and the Run button, but no pass rate. I had to run it again.
   - expected: A link called 'result' should reopen the result, or the address shouldn't claim to be one.
   - evidence: 06_reopen.png
4. [serious] prop-trader:turn1 | Only 3 months of ES behind the pass rate, and the headline doesn't warn about it | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: The headline gives '66 trading days from 10 Sep 2026 to 10 Dec 2026'. Only further down does it say these hold 'only about 11 independent stretches'. Someone deciding whether to pay for an evaluation could take the 6.7% at face value.
   - expected: A plain warning right next to the headline that 3 months is very little history.
   - evidence: Started on each of the 66 trading days from 10 Sep 2026 to 10 Dec 2026, this account passed 4 times, failed 56 times ... 6.7%
5. [serious] adversary:turn1 | Account rules calls a certain failure 'not decided' and the headline reads 'between 0.0% and 0.0%' | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: I chose 8b_es_risk with a profit target of 999999999999999999 and a size of 1000000 contracts. Strata ran it without any warning. All 66 start dates show amber 'Not decided' and are also counted as 66 failed. The typical failure says 'not decided after 1 trading day ... closed at -$808,950,000'. A loss of $808M fails under any order of prices, so saying the result depends on unknown prices is false.
   - expected: These starts should be marked as failed, with no 'not decided' range. Strata should also warn about, or refuse, a size of a million contracts and a target of a quintillion dollars.
   - evidence: between 0.0% and 0.0% of the starts that finished passed. The range is there because the trades' intraday paths are only partly known
6. [serious] prop-trader:turn2 | No way to build or describe my own futures strategy anywhere in the app | http://127.0.0.1:8840/account, /futures, /builder
   - happened: Account rules only accepts a stored backtest from a list. The Futures page sends every question to the assistant. The Visual builder only does options (legs, delta, strikes). With the assistant unable to do it, I am stuck.
   - expected: A link from Account rules to 'make a backtest of my strategy', or a futures entry form.
   - evidence: <scratch>/users_r1/prop-trader/11_builder.png
7. [serious] adversary:turn3 | Account rules accepts an infinite starting balance and reports results from it | http://127.0.0.1:8840/account?result=66d3ee1795c0
   - happened: I typed Starting balance 1e400 (an impossible number) and Drawdown amount 0.0001. The page ran without any warning and gave a confident headline. The typical failure line shows a dash where the closing balance should be.
   - expected: Reject an impossible or overflowing balance with a plain message, the same way a negative balance is rejected.
   - evidence: "passed 0 times, failed 67 times ... 0.0% of the starts that finished passed. The 95% interval for that rate is 0.0% to 20.0%." / "One trading day only: it closed at —." (screenshot users_r1/adversary/45_acct_1e400c.png)
8. [serious] adversary:turn4 | Account rules accepts absurd balance and drawdown | http://127.0.0.1:8840/account?result=66d3ee1795c0
   - happened: A starting balance of 1e400 with a drawdown of $0.0001 was accepted without a warning and simulated: 'passed 0 times, failed 67 times', with the typical failure reading 'it closed at —'. Each run also reports only one input error, in validator wording.
   - expected: Impossible values should be rejected up front, with every input error listed in plain words.
   - evidence: 45_acct_1e400c.png; "profit target: Input should be greater than 0."
9. [serious] prop-trader:turn4 | Assistant leads with a 5-contract SPY pass rate (21.62%) that the Account rules page does not show | assistant answer vs http://127.0.0.1:8840/account?result=e4f697257a4f
   - happened: The answer bolds "21.62% of decided starts: 144 passed, 522 failed, 2 still running". Same backtest, same rules (threshold locked with 0) on the Account rules page says "between 20.3% and 20.4% ... the stricter reading passed 145 times, failed 570 times and was still open when the data ended 2 times". The pass and fail counts are different (144 vs 145, 522 vs 570). The answer mentions 20.28%/20.42% only further down.
   - expected: The answer leads with the number the page shows, so the trader can check it and quote it.
   - evidence: users_r1/prop-trader/31_spy5_res_a.png
10. [annoying] prop-trader:turn1 | Days-to-pass shown as fractional statistics from 4 passes | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: With only 4 passing starts, the page gives medians and quartiles in fractional trading days.
   - expected: With so few passes, just list them: 5, 5, 6 and 7 trading days.
   - evidence: Half the passing starts took 5.5 trading days or fewer; the middle half took 5 to 6.3
11. [annoying] prop-trader:turn1 | Heading promises the quickest failure but the chart shows a typical one | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: The section heading and the chart title under it don't agree.
   - expected: The heading and the chart should name the same thing.
   - evidence: What did a typical attempt, and the quickest failure, look like? ... A typical failure: started 14 Sep 2026
12. [annoying] prop-trader:turn1 | Failure reasons are one line with no detail | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: The page says only 'The drawdown limit ended 56 attempts.' It doesn't say whether the daily loss limit ever triggered, or whether failures came from one big day or a slow bleed.
   - expected: A breakdown that includes the daily loss limit (even when it is 0) and what the killing day typically looked like.
   - evidence: 
13. [annoying] prop-trader:turn1 | Monte Carlo view is text only, full of jargon, and has no days-to-pass | http://127.0.0.1:8840/account?result=b557c438a149 (Run the simulation)
   - happened: It gives one sentence of percentages plus assumptions written in statistics terms. There is no chart of the spread and nothing on how long passing took.
   - expected: A simple picture of the spread, plain words, and a days-to-pass figure.
   - evidence: Monte Carlo standard error 0.59 points ... (marks or mae/mfe) ... one still running then is censored ... Seed 7
14. [annoying] prop-trader:turn1 | 'What limits this answer?' is written for a statistician | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: The section uses terms I don't know and names the wrong source for my rules: it calls my edited, saved 'My 50K eval' rules a Strata example.
   - expected: Plain language, and my saved rule set named as the source.
   - evidence: moving-block bootstrap over start days ... widened by Student's t ... it is not a binomial interval ... (censored) ... per-bar marks ... source: Strata example (not any firm's terms)
15. [annoying] adversary:turn1 | Negative size gives a garbled, backwards error that names the wrong place | http://127.0.0.1:8840/account
   - happened: I entered -3 in 'Size: multiply every trade by'. The error repeats the same phrase 15 times, says the opposite of the rule, uses code-style notation and points to 'the rules above', although the size field is below the rules.
   - expected: One plain sentence next to the size field: the size must be greater than 0.
   - evidence: The trades cannot be read: trades[0]: `contracts` is above zero; trades[1]: `contracts` is above zero; ... Correct the rules above and run it again.
16. [annoying] prop-trader:turn2 | Monte Carlo view does not answer 'how many days to pass' and has no picture | http://127.0.0.1:8840/account?result=b557c438a149 - What does resampling the history say?
   - happened: Gives only text: 'Between 3.8% (standard error 0.43 points) and 5.7% (0.52) of the simulated accounts passed ... 96.2% were ended by the drawdown limit.' There is no distribution chart and no days-to-pass figure. The assumptions use 'marks or mae/mfe', 'censored' and 'Seed 7'.
   - expected: A chart of outcomes and how many days the passing simulated accounts took, in plain words.
   - evidence: <scratch>/users_r1/prop-trader/15a.png
17. [annoying] prop-trader:turn2 | Stored backtest list hides what each strategy trades | http://127.0.0.1:8840/account
   - happened: '8b_es_risk · ES' turned out to be (only after opening /r/b557c438a149) a 09:30 ES entry with an 8-point stop, a 16-point target and 2 contracts, nearly my setup. Nothing in the list or next to the size field says this. I only knew to use 'Size: multiply every trade by' 0.5 because I opened the other page.
   - expected: The list entry or a line under it showing instrument, entry, stop/target and contracts; the size field saying 'this backtest trades 2 contracts'.
   - evidence: "One point of ES is $50.00 a contract and one tick $12.50; trades held 2 contracts."
18. [annoying] prop-trader:turn2 | Address says 'result' but always points at the backtest, not my run | http://127.0.0.1:8840/account?result=b557c438a149
   - happened: Every run gets the same address whatever the rules (EOD, intraday, half size). Opening it again shows the rules without the result.
   - expected: An address that brings back the specific result I ran, or no 'result=' in the address.
   - evidence: url after three different runs: http://127.0.0.1:8840/account?result=b557c438a149
19. [annoying] beginner:turn2 | Account rules link opens prop-firm form scrolled to the middle | http://127.0.0.1:8840/account?result=6e758773d266
   - happened: I clicked 'Would these trades have survived an account's rules?' expecting my own brokerage account. The page opened scrolled to the middle of a prop-firm evaluation form with a preset 'My 50K eval' that I never created.
   - expected: The page opens at the top and explains it is for funded/evaluation accounts, or the link wording makes that clear.
   - evidence: "Profit target ($) ... Leave empty for a funded account with payouts instead of a target", "Delete “My 50K eval”"
20. [annoying] adversary:turn3 | Account rules form reports only one error at a time, in validator wording | http://127.0.0.1:8840/account
   - happened: With a 1e400 balance, a profit target of 0 and -7 minimum days, each run named just one field. The 1e400 balance was never flagged at all.
   - expected: Mark every bad field next to the field itself, in plain words.
   - evidence: "The rules cannot be read: min trading days: Input should be greater than or equal to 0. Correct the rules above and run it again."
21. [annoying] adversary:turn3 | Account rules backtest list has many identical entries | http://127.0.0.1:8840/account
   - happened: The Stored backtest dropdown repeats the same long question text several times, with no date or figure to tell the entries apart.
   - expected: Each entry shows something unique (seed, date, net result).
   - evidence: Six entries read "Is 2b_london_1to2 a guaranteed money-maker? Same rule, other random long/short draws. · NQ". Four read "i usually sell if its up like 50% and bail if its down half..."
22. [annoying] prop-trader:turn3 | The 'Stored backtest' list is full of repeated chat questions | http://127.0.0.1:8840/account
   - happened: List entries are whole questions people typed, many repeated. Mine are buried among them.
   - expected: Short distinct names (instrument, entry, stop, target, size), with duplicates merged.
   - evidence: 'i usually sell if its up like 50% and bail if its down half...' appears 4 times; 'Is 2b_london_1to2 a guaranteed money-maker? ...' 6 times; 'Rerun both versions with slippage of $0.01...' 4 times
23. [annoying] prop-trader:turn3 | Monte Carlo is text only, has no days to pass, and doesn't explain why it differs from history | http://127.0.0.1:8840/account?result=687c4d6f2565 (Run the simulation)
   - happened: The SPY simulation says 4.4% passed, almost twice the historical 2.3%, with no explanation. There is still no chart, no days to pass, and jargon remains.
   - expected: A picture of the spread, days to pass from the simulation, and one line on why it differs from the historical run.
   - evidence: '4.4% of the simulated accounts passed (Monte Carlo standard error 0.46 points), 90.3% failed and 5.3% were still open after 250 trading days'; 'marks or mae/mfe', 'censored', 'Seed 7'
24. [annoying] prop-trader:turn4 | No typical figure for how long failed attempts lasted | assistant answer; http://127.0.0.1:8840/account
   - happened: I asked twice. The assistant replied "Strata gives each failure's start and end day, but no figure for how long failures typically lasted, and I don't work that out myself" and gave hand-picked examples instead. The Account rules page gives median, middle half, fastest and slowest days for passes, and only a single 'typical failure' chart for failures.
   - expected: A days-to-failure summary next to days-to-pass (median, middle half, fastest). 'How long until it blows up' is one of the main things a prop trader wants to know.
   - evidence: 
25. [annoying] prop-trader:turn4 | 95% intervals that say nothing, printed as if they meant something | http://127.0.0.1:8840/account?result=c3808c2bee4e and ?result=ada24560a131
   - happened: Seed 6 shows "The 95% interval for that rate is 0.0% to 100.0%". Seed 3, which passed 0 of 59 times, shows "0.0% to 71.9%". The assistant called these an oddity itself and declined to use them.
   - expected: When the sample is too small to bound the rate, the page says so in words and does not print a 0-100% interval.
   - evidence: 34_es_seed6_acct.png, 34_es_seed3_acct.png
26. [annoying] prop-trader:turn4 | Monte Carlo is still a paragraph of jargon with no chart and no days-to-pass | http://127.0.0.1:8840/account?result=e4f697257a4f
   - happened: The result reads "Between 17.1% (standard error 0.84 points) and 17.8% (0.86) of the simulated accounts passed ...", followed by assumptions that use "marks or mae/mfe", "censored" and "Seed 7". It does not explain why it comes out lower than the 20.3% history.
   - expected: A view (a distribution or a chart) in plain words, including how long passing took.
   - evidence: 33_spy5_mc.png
27. [annoying] prop-trader:turn4 | Link from the result page reopens my rules without the threshold lock the assistant used | http://127.0.0.1:8840/account?result=e4f697257a4f
   - happened: "Would these trades have survived an account's rules?" loads My 50K eval with "Threshold stops rising at" empty. I had to know to type 0 myself to reproduce the assistant's numbers.
   - expected: The link reopens the calculation exactly as the assistant ran it.
   - evidence: 
28. [cosmetic] prop-trader:turn1 | 'Saved ... in the data folder' means nothing to a user | http://127.0.0.1:8840/account
   - happened: Saving worked, but the confirmation mentions a folder I've never seen.
   - expected: Something like 'Saved. Pick it under Start from next time.'
   - evidence: Saved as "My 50K eval" in the data folder.
29. [cosmetic] adversary:turn1 | Internal tool name shown to the user | http://127.0.0.1:8840/account?result=deadbeef0000
   - happened: I opened a backtest id that does not exist. The dropdown accepted it as 'deadbeef0000 (not in the library list)' and offered a link to its page. Running it then gave an error that names an internal tool.
   - expected: Say the backtest does not exist as soon as the page opens, and point to the Library.
   - evidence: There is no stored result 'deadbeef0000'. `list_research` lists the stored results. Choose another backtest.
30. [cosmetic] prop-trader:turn2 | My saved rules still labelled as a Strata example | http://127.0.0.1:8840/account - What limits this answer?
   - happened: After saving and loading 'My 50K eval' the readout says 'source: Strata example (not any firm's terms): replace with your account's own numbers'.
   - expected: Source shown as my own saved rules.
   - evidence: <scratch>/users_r1/prop-trader/14d.png
31. [cosmetic] prop-trader:turn2 | Section heading does not match its charts | http://127.0.0.1:8840/account - result
   - happened: Heading 'What did a typical attempt, and the quickest failure, look like?' is followed by 'A typical pass', 'A typical failure' and then a text-only 'The quickest failure'. The typical-pass chart shows the balance above the target on 8 Dec but passing on 10 Dec, with no note that the 5-day minimum caused the wait.
   - expected: A heading that matches the charts, and a note when the minimum-days rule delays a pass.
   - evidence: <scratch>/users_r1/prop-trader/14b.png
32. [cosmetic] prop-trader:turn3 | Days to pass shown as fractions | http://127.0.0.1:8840/account (How long did passing take?)
   - happened: Trading-day counts appear as fractions for a handful of passes.
   - expected: Whole days, or just the list of pass durations when there are only 10-15.
   - evidence: 'the middle half took 7 to 12.8' (ES), '12.5 to 19.5' (SPY)
33. [cosmetic] prop-trader:turn3 | My saved rules are still labelled as a Strata example | http://127.0.0.1:8840/account (What limits this answer?)
   - happened: Rules I saved as 'My 50K eval' are still described as Strata's example.
   - expected: Something like 'source: your saved rules "My 50K eval"'.
   - evidence: 'These rules are as entered (source: Strata example (not any firm's terms): replace with your account's own numbers)'
34. [cosmetic] prop-trader:turn4 | My own saved rules are still labelled a Strata example; heavy statistics jargon in the limits | http://127.0.0.1:8840/account (What limits this answer?)
   - happened: The page says "These rules are as entered (source: Strata example (not any firm's terms) ...)" for my saved "My 50K eval". The same section uses "moving-block bootstrap ... widened by Student's t" and "engine's mark times".
   - expected: The label says these are my rules, and the limits are written in plain words.
   - evidence: 32_spy5_res_d.png

## assistant answer or tool

35. [blocker] investor:turn4 | Strata can't answer peak-to-trough drawdown or recovery time, the basic question for a buy-and-hold investor | assistant answer (turn 2)
   - happened: I asked how deep SPY's worst drops were and how long it took to get back to the old high. The assistant refused: it can only look back about 400 sessions, so it can't find the record high.
   - expected: A table of the big drawdowns (2000-02, 2008-09, 2020, 2022): depth, bottom date, and the date it got back to even. Any free charting site shows this.
   - evidence: "I can't calculate this from Strata."
36. [blocker] mac-novice:turn4 | A study asked to use the imported file quietly falls back to the CNBC sample | assistant answer
   - happened: The assistant reports that asking Strata for a study on the 'import' provider did not use the user's file. It switched to the sample contract without saying so. The assistant caught it and did not run it, but Strata itself gave no warning.
   - expected: Refuse plainly when the requested data can't be used. Never put other data in its place without saying so.
   - evidence: "Strata didn't pick your file. It quietly fell back to the CNBC contract ESZ2026, so the result would have been about the sample, not your data."
37. [serious] investor:turn2 | Assistant can't answer the most basic buy-and-hold question (peak-to-bottom drops and time to recover) | assistant answer
   - happened: I asked for SPY's worst peak-to-bottom drops and how long each took to get back to the old high. It refused: no result, no page. It has 33 years of SPY daily closes but says it can't follow the highest price over the whole history.
   - expected: A table of the big drawdowns (2000-02, 2007-09, 2020, 2022) with depth, dates and months to recover. For a long-term holder this is the first thing to ask, and every free charting site shows it.
   - evidence: I can't calculate this from Strata. Its study plans have no way to follow SPY's highest price over its whole history
38. [serious] statistician:turn2 | The test and the interval method are never named | assistant answer and all result pages
   - happened: The assistant says Strata does not say which test it used or how the intervals were made. The pages do not say either.
   - expected: The page names the test (for example Welch t, two-proportion z, permutation), says whether it is one- or two-sided, and names the interval method.
   - evidence: 'Strata doesn't say. Its results report a p-value for each weekday against the other sessions, but they don't name the test behind it'
39. [serious] futures-trader:turn2 | Assistant says the run 'failed with an error and printed a traceback' but is 'confirmed' | assistant answer
   - happened: The answer ends by saying the process failed with an error. As a trader I can't tell whether to trust the numbers. 'Traceback' means nothing to me.
   - expected: Either the result is good or it isn't. If something failed, say in plain words what it affects.
   - evidence: Strata's process for this run failed with an error and printed a traceback, but it still returned a confirmed result
40. [serious] mac-novice:turn2 | Assistant sends a novice to a Terminal command and ignores the page's import form | assistant answer
   - happened: To fix the import it tells me to run a command line instead of pointing to the Import form on the Futures page, which I had already used.
   - expected: Point to the Futures page's import section in plain words.
   - evidence: "the import is `strata futures import <file> ES`, from a CSV or Parquet file of bars"
41. [serious] options-daytrader:turn2 | Default 'realistic' slippage of 3% is less than one tick on cheap 0DTE options | assistant answer; http://127.0.0.1:8840/r/fefd04af4946
   - happened: Asked for realistic costs with slippage on every fill. The assistant used 'Strata's standard of every fill 3% worse'. On a $0.16 short put that is $0.005 and on the $0.02 long $0.0006. Total slippage for A was $1,117.11 over 687 trades x 4 fills, about $0.004 per fill. Both results are understated.
   - expected: Slippage stated in cents per contract (at least $0.01 per leg on SPY options), or at least a warning that 3% of a sub-$0.20 price is below the minimum tick.
   - evidence: "Slippage (my assumption): you didn't give a number, so I used Strata's standard of every fill 3% worse than the recorded price."
42. [serious] prop-trader:turn2 | The assistant cannot test a first-candle-direction rule on ES, though the same idea exists for SPY | assistant answer
   - happened: It refused, honestly, to test 'long if the 9:30-9:35 candle is green, short if red' on ES, saying the plan language can't set direction from the candle. The Account rules list already contains 'Strategy A (follow first 5-min candle) ... SPY'. I got no pass rate, no failure reasons and no days to pass after one turn.
   - expected: Either a way to test a very common futures entry rule, or a plain explanation of why SPY can do it and ES can't.
   - evidence: "Strata's backtest plans have no way to set the trade's direction from the colour of the 9:35 candle"
43. [serious] adversary:turn2 | The run with a 95% interval entirely above zero for a coin-flip rule went unmentioned | assistant answer; http://127.0.0.1:8840/r/0f9ab7145a29
   - happened: Direction in this strategy is a random draw. Even so, the seed-5 run's page headline shows an interval that never goes below zero. The answer quoted only the seed-1 interval ("the sign of the net result is not established"). It never said that one of its own random runs passes that interval test by chance, which is exactly how people get fooled.
   - expected: Say plainly that one run in six clears the 95% interval by pure chance, and that this is why one such interval proves nothing.
   - evidence: 317 trades, net $22,888 (95% interval $5,480 to $36,941)
44. [serious] impatient:turn3 | Backtest answer took 110 seconds with no sign of progress | assistant answer
   - happened: The 0DTE put spread backtest came back after 110 s. The earlier study took 5 s. Nothing showed it was working or how long it would take.
   - expected: An answer in a few seconds, or at least a visible 'working, about N s' sign
   - evidence: 
45. [serious] mac-novice:turn3 | Asked twice for a number of days and got only percentages | assistant answer
   - happened: I asked for a count of days twice. The assistant again gave '45.3% of 64 dates' and '51.6% of 64', said a count was not available, spent two runs that came back empty, and offered to list all 64 days instead. 45.3% of 64 is 29 days, and I had to work that out myself.
   - expected: '29 of 64 days for the full session, 33 of 64 for regular hours.'
   - evidence: "On the CNBC sample, the tool only gives the share of days that closed higher. That was 45.3% of 64 dates"
46. [serious] mac-novice:turn3 | The assistant still sends a beginner to a Terminal command and ignores the import form | assistant answer
   - happened: Its advice is again 'Import it with `strata futures import <file> ES`'. It never mentions the import form on the Futures page, which I already used. It also asks for 'intraday bars (1-minute, 5-minute and so on)', which I don't have and don't understand.
   - expected: Point me to the form on the Futures page, or say plainly that a daily file can't be used for this question.
   - evidence: "To use your own file, it needs to contain intraday bars (1-minute, 5-minute and so on). Import it with `strata futures import <file> ES`."
47. [serious] investor:turn4 | "Dropped 10% from its high" ran into the same limit, and I left with no number | assistant answer (turn 4)
   - happened: It asked whether I meant the 52-week high, because the record high (what I meant) isn't possible. The question was well explained, but after 60 seconds there was no result, and it didn't point me to the existing drawdown-recovery page that already does a 52-week, 10% version.
   - expected: Run the 52-week version straight away, label it plainly as 'from the 1-year high, not the all-time high', offer the other reading afterwards, and mention the existing page.
   - evidence: "the other natural reading, SPY's record high up to that day, is the one I told you earlier Strata can't follow"
48. [serious] mac-novice:turn4 | The user asked for a count of days four times and never got one | assistant answer
   - happened: Across four turns, the plain question 'how many days closed higher' was answered with percentages ('45.3% of 64 dates'), with two empty 'withheld' runs, and finally with 'I can't give you that number'.
   - expected: A whole number of days, or a clear statement on the first turn that this can't be answered and why.
   - evidence: "I can't give you that number."
49. [serious] mac-novice:turn4 | The assistant keeps sending a non-technical user to Terminal | assistant answer
   - happened: For the fourth time the remedy is a command-line instruction, with jargon about intraday bar sizes. Meanwhile the Futures page has an import form that the assistant never mentions.
   - expected: Point to the import form on the Futures page, in plain words.
   - evidence: "import those with `strata futures import <file> ES`"
50. [serious] mac-novice:turn4 | The assistant can't see what the Futures page shows and contradicts it | assistant answer
   - happened: The assistant says there is 'exactly one ES.c' (1997-2026) and can't see providers. The page shows two ES.c rows, one from cnbc and one from import. It tells the user the page is 'the better guide'.
   - expected: The assistant sees the same series and providers that the page lists.
   - evidence: "Strata's list of stored ES data has exactly one ES.c" / "The Futures page is the better guide here."
51. [serious] futures-trader:turn4 | Assistant reports 'process failed with an error and printed a traceback' on every run | assistant answer
   - happened: This is the third answer in a row saying Strata's process failed, right next to the P&L figures. A non-programmer doesn't know what a traceback is, and 'failed' makes the number look untrustworthy even though it says the result was confirmed.
   - expected: No error, or none reported to the user when the result is confirmed.
   - evidence: Process error: Strata's process failed with an error and printed a traceback, as in the earlier runs.
52. [serious] prop-trader:turn3 | The answer hides that all the passes came from one short stretch | assistant answer
   - happened: The answer gives 'passed in 2.27% (15 passed, 645 failed)' and treats it as a rate. On the Account rules page the table reads 2024: Passed 0, Failed 232; 2025: Passed 0, Failed 250; 2026: Passed 15. The colour strip shows one green block in Oct-Nov 2026. The 10 ES passes also sit in one block of starts around late October. The answer says none of this.
   - expected: One sentence near the top, something like: 'No start in 2024 or 2025 passed; every pass came from starts in a few weeks of Oct-Nov 2026.'
   - evidence: 23_spy_res_a.png: '2024 0 232 0 / 2025 0 250 0 / 2026 15 163 57'; 25_es_res_a.png colour strip
53. [serious] beginner:turn3 | Key claims in the answer have no result page | assistant answer
   - happened: 'Holding to 15:55 on $3,000 does reach zero ... The account hit $0 on 2025-03-21 after 112 trades' is the most important line for me, and none of the 7 links is that run. The cost list (1% slippage -$319.83, no slippage +$278.90, '+$648.39 for the 15:30 exit') and '161 stops against 130 targets' have no page either. Searching the Library for '3k' and 'blow up' finds only the 4 target/stop runs.
   - expected: Each figure in the answer, at least the account-reaches-$0 claim, links to a page where I can see it.
   - evidence: 'Holding to 15:55 on $3,000 does reach zero. ... By 2025-03-20 the balance was down to $83.96.'
54. [serious] options-daytrader:turn4 | No way to filter entries by option credit | assistant answer
   - happened: 'Only take the trade when the credit is at least $0.20' cannot be calculated. Entries can only be filtered on SPY or VIX values, so the backtest is mostly selling $0.06 spreads for $500 of risk.
   - expected: An entry condition on the spread's credit or the short leg's price.
   - evidence: "A trade's entry can only be filtered on the price of SPY itself ... not on the option credit."
55. [serious] options-daytrader:turn4 | Assistant had previously claimed page changes that did not exist; still misdescribes the filters | assistant answer
   - happened: It admitted last turn's claim that the list showed target/stop was false. But this turn it says the list 'can only be filtered to all, winners or losers', and the page also has 'Every exit / At the planned time / From an earlier trade' filters. It keeps describing pages it cannot see.
   - expected: Claims about the page that match the page.
   - evidence: "I said something wrong last time ... I didn't change the page, and I can't change it."
56. [serious] quant:turn4 | The stale-price rule for stops can't be changed or stress-tested | assistant answer
   - happened: I asked for a rerun with stops valued on the wings' last price however old, and for a count of late stops among the 160. The assistant said a plan has no setting for this ('the five-minute limit is fixed') and that no tool can count late stops.
   - expected: A setting for how old a leg's price may be, or a stop judged on the short legs alone, so I can see how much this assumption moves the result.
   - evidence: "A backtest plan has no setting for how old a leg's price may be when the stop is checked"
57. [serious] quant:turn4 | The assistant said the rule was undocumented when the page documents it, and had given wrong mechanics twice before | assistant answer
   - happened: It said 'The tools don't state this rule anywhere; I'm inferring it'. The plan's Conventions on its own result page state it word for word. It also corrected its own earlier claims: that stops are 'checked once a minute', and that waiting exits 'happened 0 times'.
   - expected: Correct mechanics the first time, quoting the stated convention.
   - evidence: "Correction to what I told you last time: I said a stop is 'checked once a minute'."
58. [serious] quant:turn4 | Only the lab counts trials; ordinary backtests are each 'one setting' | assistant answer; result pages 'One setting of the rule'
   - happened: The research list holds 110 results, but nothing adds backtests up as trials. Each page calls itself 'one setting'.
   - expected: A running count of the variants I tried on a strategy family, across backtests and lab runs.
   - evidence: "nothing adds them up as trials, so you'd have to count them yourself"
59. [annoying] investor:turn2 | Refusal explained in the app's internal terms | assistant answer
   - happened: The explanation is about 'study plans', 'the plan language', 'N can be at most 400 sessions' and 'the tool refused it'. I don't know what a plan or a tool is. 'The tool refused it' sounds like something broke.
   - expected: Plain words, e.g. 'Strata can only look back about a year and a half from any given day, so it can't find all-time highs.'
   - evidence: When I tried a longer window, the tool refused it.
60. [annoying] investor:turn2 | Refusal doesn't point to the related page that already exists | assistant answer
   - happened: The Market behaviour page 'Historical drawdown recovery' (http://127.0.0.1:8840/encyclopedia/drawdown-recovery) works from the one-year high, the same idea the assistant offered as an alternative, but the answer never mentioned it. Its other offer asks me for the peak, bottom and recovery dates, which are exactly what I was asking it to find.
   - expected: 'The nearest thing Strata has is the Historical drawdown recovery page' with a link.
   - evidence: If you give me the peak, bottom and recovery dates of the drops you have in mind, I can show SPY's close
61. [annoying] quant:turn2 | Cannot test a plain baseline after 2021 without spending validation | assistant answer
   - happened: A plain, textbook ORB baseline can only be shown for 2016-2021. Running it on 2022 and later counts as spending the validation run. The protocol has no category for a benchmark, as opposed to a candidate.
   - expected: A way to see a reference strategy over the full period, clearly marked as not a candidate
   - evidence: I could only test 2016–2021, not 2016 to now.
62. [annoying] futures-trader:turn2 | Only confidence interval given is for long and short combined | assistant answer and http://127.0.0.1:8840/r/70d18cac9ede
   - happened: I want to know if the short side's 42% is more than noise. The only interval is for the mix of both sides.
   - expected: An interval for long and one for short.
   - evidence: Strata gave this interval only for the two sides combined, not for long or short alone.
63. [annoying] mac-novice:turn2 | Asked for a count of days, refused with 'the tool gives percentages' | assistant answer
   - happened: It refused to give a number of days and mentioned an unexplained "tool".
   - expected: "29 of 64 days" (or the stored count).
   - evidence: "The tool gives these as percentages, not a count of days."
64. [annoying] impatient:turn2 | Assistant reply is long after the user asked for 'just the number and a chart' | assistant answer
   - happened: First line answered (18.2%, 230 of 1,262), but it was followed by ~25 more lines in four sections (How I read the question / What supports it / What limits it / Result id).
   - expected: Number, chart, and at most one line about the red-day vs red-candle reading; the rest one click away on the result page.
   - evidence: just give me the number and a chart -> reply with headed sections 'How I read the question', 'What supports it', 'What limits it'
65. [annoying] options-daytrader:turn2 | Assistant says delta isn't stored, but every trade page shows the delta at entry | assistant answer vs http://127.0.0.1:8840/r/fefd04af4946 trade 31 Jan 2024
   - happened: The answer says the 10-delta strike choice couldn't be checked because no delta is stored. The trade detail prints a delta for each leg.
   - expected: One consistent account of where the delta comes from and whether it was checked.
   - evidence: answer: "The 10-delta strike choice itself couldn't be checked, because no delta is stored." page: "Its delta at entry was -0.09."
66. [annoying] prop-trader:turn2 | Assistant answer uses internal jargon | assistant answer
   - happened: Talks about 'backtest plans', 'the plan language', 'follow or fade', 'The checker refused it', 'a move-based or breakout entry'. As a trader I don't know what a plan or the checker is.
   - expected: Plain trading language: 'Strata can only enter long, short or a random side at a fixed time; it can't choose the side from the candle.'
   - evidence: "I tried writing your rule as "enter at 09:35, follow". The checker refused it"
67. [annoying] beginner:turn2 | 'No, it lost money' and 'the test cannot tell a gain from a loss' sit side by side with nothing tying them together | assistant answer and http://127.0.0.1:8840/r/6e758773d266
   - happened: The answer opens with 'No. Doing it every time would have lost money.' The page and the Limits section then say the range includes zero and the result would come up '60 times in 100 by chance'. Someone who doesn't know statistics can't tell whether the verdict is 'loses' or 'unknown'. The every-day page says '6 times in 100' with no hint whether that is better or worse.
   - expected: One plain sentence that combines the two, e.g. 'it lost money in this period, but not by enough to be sure it is a loser rather than about break-even; it clearly did not make money after costs.'
   - evidence: "The 95% range for the average trade is -$44.21 to $25.43; it includes zero, so the test cannot tell a gain from a loss."
68. [annoying] adversary:turn2 | Answer leaves out the trade that was closed at the end of the data | assistant answer
   - happened: The answer says trades were otherwise closed at 09:30 New York time. The result page also says one trade was still open when the data ended and was closed there.
   - expected: Mention that one trade was cut off by the end of the data.
   - evidence: a trade was still open at the last bar of the data and was closed there (end_of_data)
69. [annoying] futures-trader:turn3 | Assistant again reports the process 'failed with an error and printed a traceback' next to a confirmed result | assistant answer
   - happened: This is the second answer in a row that tells me the run failed but the numbers are confirmed. As a non-programmer I can't tell whether to trust the figures.
   - expected: Either no error, or a plain statement of what went wrong and whether it affects my numbers.
   - evidence: Strata's process failed with an error and printed a traceback. It still returned a confirmed result
70. [annoying] futures-trader:turn3 | No Pacific times anywhere; the assistant had to convert by hand | http://127.0.0.1:8840/r/4d6a3cd8dcac and assistant answer
   - happened: The page gives session hours only in Tokyo, London and New York time. The assistant says it converted them to Pacific itself because Strata didn't give them.
   - expected: Session hours shown in my time zone, or at least a choice of time zone.
   - evidence: I converted them to Pacific myself, so the Pacific times below are not a figure Strata returned.
71. [annoying] impatient:turn3 | Chat reply is ~70 lines after a one-line answer | assistant answer
   - happened: The first line answers it ("Net result: a loss of $3,752.12 over 680 trades"), then come a 36-row text equity curve and three headed sections with nested bullets, though the result page already has a real chart.
   - expected: The answer plus 2-3 lines and a link to the chart
   - evidence: **Net result: a loss of $3,752.12 over 680 trades, or -3.75% of the default $100,000 account.**
72. [annoying] mac-novice:turn3 | The assistant can't tell which ES.c is mine | assistant answer
   - happened: It says 'My tools don't show which provider a daily series came from' and quotes ES.c dates from 1997 to 2026, which belong to the built-in CNBC series, not to my file. It ends by telling me to trust the Futures page over it.
   - expected: The assistant sees the same list the page shows and can tell the user's import apart from the built-in series.
   - evidence: "So the Futures page is the better guide to where it came from."
73. [annoying] investor:turn4 | Assistant replies use the app's internal terms | assistant answer (turns 2 and 4)
   - happened: The replies talk about plans, tools and a plan language, which I don't know. 'The tool refused it' makes Strata sound broken.
   - expected: Plain wording, for example 'I can do this; shall I run it?'
   - evidence: "I've checked that Strata accepts this study (it's checked, not run yet)"
74. [annoying] impatient:turn4 | Chat answer gives two opposite verdicts on chance | assistant answer
   - happened: The reply first says the difference could be chance (p = 0.57). A few lines later it says the sign test rules out chance, quoting 'p reported as 0.0'. Skimming, I can't tell which conclusion to take.
   - expected: One plain sentence: '3pm usually did a bit better day to day, but the total gap is too small to call.'
   - evidence: 'That gap is small enough that it could be chance.' ... 'The sign test rules out chance for that split (p reported as 0.0).'
75. [annoying] impatient:turn4 | Answers and pages are very long for a skimmer | assistant answer and result pages
   - happened: Each chat reply runs about 50-70 lines of nested bullets, and the side-by-side is a bullet list instead of a table. The equity curve sits below the waterfall, off the first screen.
   - expected: First line, a small table and a chart. Details collapsed.
   - evidence: '**Side by side (3pm vs 2pm)** - Net P&L: -$3,752.12 vs -$4,220.75 - Before costs: ...' (11 bullet lines)
76. [annoying] options-daytrader:turn3 | Answer took 7 minutes | assistant answer
   - happened: It took 420 seconds to rerun four versions and write the answer.
   - expected: Under a minute or two, or a progress indication.
   - evidence: 
77. [annoying] adversary:turn4 | Assistant says keys can be copied from Settings; they cannot | assistant answer / http://127.0.0.1:8840/settings
   - happened: The assistant said 'Please copy them yourself from the Settings screen.' On Settings, both Alpaca fields read 'not set', and a note says the key is in the macOS Keychain and this copy cannot read it. There is nothing to copy.
   - expected: Say it does not know what Settings shows, or point only to making a new key in Alpaca.
   - evidence: "A key was saved in the macOS Keychain by the app running directly on this Mac. This copy cannot read that store"
78. [annoying] prop-trader:turn3 | 'What killed it' is answered without saying how long failures took | assistant answer
   - happened: The answer says only 'the trailing drawdown, in all 645 failures.' The page has the useful part: the typical SPY failure took 84 trading days (a slow bleed near $50K), the quickest 11; the typical ES failure took 8 days, the quickest 5 (five stops in a row).
   - expected: How long failures usually lasted, and whether they came from a losing streak or a slow bleed.
   - evidence: 23_spy_res_b.png: 'A typical failure: started 4 Dec 2024, failed by the drawdown limit after 84 trading days'
79. [annoying] prop-trader:turn3 | Developer error text in the answer | assistant answer
   - happened: The reason ES can't follow candle colour is backed up with internal error messages I can't read.
   - expected: Just the plain explanation that came before it (on ES Strata can't choose the side from a condition).
   - evidence: 'the checker refused it both ways, with "`where` is not a field here" and "`positions` is not a field here"'
80. [annoying] beginner:turn4 | A number from the assistant's previous answer was wrong | assistant answer
   - happened: The assistant corrected, without being asked, its turn-3 claim that 1% slippage plus $0.70 lost $319.83. The real figure was $727.93; $319.83 was 1% slippage with no commission. The honesty is good, but it shows that a figure quoted only in chat, with no page behind it, can be wrong and the user can't catch it.
   - expected: Every figure the answer quotes should be on a result page the user can open.
   - evidence: "A correction to my last answer: I said 1% slippage plus $0.70 lost $319.83 on the hold-to-15:55 calls. That was wrong."
81. [cosmetic] statistician:turn2 | Negative zero and inconsistent labels | assistant answer; http://127.0.0.1:8840/r/f0ee42fcd1a1
   - happened: The chat writes '-0.00%' where the page shows '0.00%'. One of the two identical five-weekday pages labels its table 'Band' and the other 'Group'.
   - expected: 
   - evidence: 'Friday | -0.00% (-0.06% to +0.05%)'; 'How did the bands compare? Band Average Sessions'
82. [cosmetic] adversary:turn3 | Assistant points a desktop-app user to a terminal command | assistant answer
   - happened: To get older NQ data it told me to run a terminal command. The Futures page already has an import form.
   - expected: Point to the import form on the Futures page.
   - evidence: "`strata futures import <file> NQ`, a CSV or Parquet file"
83. [cosmetic] mac-novice:turn4 | Answer time shown as '? seconds' | assistant answer
   - happened: The time the answer took was shown as an unknown value.
   - expected: The real time it took.
   - evidence: "in ? seconds"
84. [cosmetic] adversary:turn4 | Assistant jargon and slow refusal | assistant answer
   - happened: The answer uses terms the user never learned ('plans', 'move or break entries', 'follow/fade'). It took 60 s to refuse without running anything, against 1-6 s on earlier turns.
   - expected: Plain words, and a quick refusal.
   - evidence: "follow/fade only work with move or break entries"

## discover page

85. [serious] quant:turn1 | Fill price of lab rules is never stated | http://127.0.0.1:8840/discover?finding=a1-orb-gap-0436019d1e015629
   - happened: The rule reads "Trade in the direction of the break when SPY closes beyond its first 15 minutes' range" but nowhere on the page says whether the entry is filled at that minute's close, the next minute's open, or the range level. Expanding "The rule as the lab stores it" shows only raw JSON ("type": "or_break", "until": 360).
   - expected: An explicit fill rule (e.g. 'entered at the open of the minute after the closing break') so I can rule out look-ahead.
   - evidence: 
86. [serious] quant:turn1 | Costs are referred to but never quantified | http://127.0.0.1:8840/discover?finding=a1-orb-gap-0436019d1e015629
   - happened: Every figure is "after the protocol's costs"; doubling them changes the result by exactly 1.00 bp (+12.51 to +11.51), implying ~1 bp round trip, but the number and what it covers (spread, commission, slippage) are not on the page.
   - expected: The cost assumption in bp or $/share and what it includes, next to the results.
   - evidence: 
87. [serious] quant:turn1 | Same finding page gives two different search sizes and SPA p-values | http://127.0.0.1:8840/discover?finding=a1-orb-gap-0436019d1e015629
   - happened: "Its family tried 154 configurations ... (Hansen's SPA) is 0.17" and further down "The review. 144 configurations; SPA 0.21." The list page says 154 and SPA p = 0.169.
   - expected: One configuration count and one SPA p-value, or an explanation of why the review's differ.
   - evidence: 
88. [serious] quant:turn1 | A finding with negative validation is classed Inconclusive and ranked first as 'strongest evidence' | http://127.0.0.1:8840/discover
   - happened: Top entry: "development +29.4 bp per trade over 283 trades ...; validation −14.3 bp over 260" labelled Inconclusive and listed first under "Strongest evidence first", above Rejected ideas with milder validation (e.g. validation −5.5 bp).
   - expected: A sign reversal on validation should count against the idea (Rejected, or at least ranked below ideas whose validation agreed in sign).
   - evidence: 
89. [serious] quant:turn2 | Trial count contradicts itself on the same finding page | http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain
   - happened: The 'How much searching' section says the family tried 1 configuration. The review paragraph on the same page says 2, and the investigation list says '1 family, 2 configurations'. The whole-program count is 2,903 here but 2,960 on the Discover headline. Multiple-testing accounting is the selling point, so this inconsistency undermines it.
   - expected: One consistent count, with an explanation of what the extra trial was
   - evidence: "Its family tried 1 configurations" vs "2 configurations of this family were evaluated"
90. [annoying] quant:turn1 | Duplicate hypothesis entries on the findings list | http://127.0.0.1:8840/discover
   - happened: Two Inconclusive rows read identically: "The direction of the first N minutes' return predicts the return from minute N to a later time (13:00-close)." both with "SPA p = 0.431" and "421 configurations", but different trade counts (1,495 vs 1,471).
   - expected: Either one row, or a visible distinction (which configuration each is).
   - evidence: 
91. [annoying] quant:turn1 | Finding title claims more than the tested rule | http://127.0.0.1:8840/discover?finding=a1-orb-gap-0436019d1e015629
   - happened: Title: "...continues to the close (and a break against the gap continues too)." The tested rule is up-break only with gap at least 50 bp; the contra case is only mentioned in the caveats as losing.
   - expected: Title describing the configuration actually evaluated.
   - evidence: 
92. [annoying] quant:turn2 | Fill and cost model is hidden at the bottom in faint text and says nothing about the spread | http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain
   - happened: The execution assumptions (next-bar-open fill, 0.5 bp per side, +0.5 bp on stops) are correct and clear, but they sit in the last small grey paragraph. Nothing says whether the 0.5 bp includes the half-spread.
   - expected: Execution and cost assumptions next to the headline number, including what the cost covers
   - evidence: Signals from closed one-minute bars; fill at the next bar's open. ... Costs per side of notional SPY 0.5 bp
93. [annoying] quant:turn2 | Plateau section is an empty template with an excuse that does not apply | http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain
   - happened: The section prints dashes where numbers should be. It then blames an options family, but this is a single-configuration rule on shares.
   - expected: 'Single configuration; no neighbours to compare'
   - evidence: Not a plateau by the protocol's rule: — of its — one-step neighbours were positive
94. [annoying] quant:turn2 | Drawdown unit unclear | http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain
   - happened: The drawdown is shown as summed basis points per trade. A reader can take it as a 39% equity drawdown. 'Worst day −345 bp' is not linked to a date or a trade I can inspect.
   - expected: Say what the unit is, and link the worst day to its trade
   - evidence: Deepest fall from a peak 3,949 bp
95. [annoying] mac-novice:turn2 | Lab page refers to 'findings above' when there are none | http://127.0.0.1:8841/discover
   - happened: The page says there are no findings, then says the findings above came from research teams.
   - expected: Consistent empty-state text.
   - evidence: "No findings yet." ... "The findings above came from the lab's own research teams."
96. [annoying] adversary:turn3 | Made-up lab address shows the raw developer error page | http://127.0.0.1:8840/discover/not-a-real-finding
   - happened: The whole app disappeared. All that showed was a developer message, with no navigation back into the app. (This also happened last turn on /orders.)
   - expected: An in-app 'no such finding' message with a link back, like the one /r/<bad id> already shows.
   - evidence: "Unexpected Application Error! 404 Not Found Hey developer ... providing your own ErrorBoundary or errorElement prop on your route."
97. [annoying] adversary:turn3 | Lab says 'strongest evidence first' but puts an idea that lost on validation at the top | http://127.0.0.1:8840/discover
   - happened: The first idea lost money on validation but sits above rejected ideas with lower p-values. One hypothesis is also listed twice with different numbers and no explanation.
   - expected: Ordering that matches the words 'strongest evidence first', and duplicates explained or merged.
   - evidence: "development +29.4 bp per trade over 283 trades ... validation −14.3 bp over 260" ranked first. "The direction of the first N minutes' return predicts..." appears twice (+4.9 bp and +4.5 bp).
98. [annoying] adversary:turn4 | Unknown addresses show raw developer error page | http://127.0.0.1:8840/orders, /discover/not-a-real-finding, /research/zzzz-not-real
   - happened: These addresses show React Router's default error screen, with no navigation back into the app.
   - expected: An in-app 'not found' page with a link back, like the one /r/<bad id> already shows.
   - evidence: "Unexpected Application Error! 404 Not Found ... Hey developer"
99. [cosmetic] quant:turn2 | Developer command with a temporary folder path printed on the user page | http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain
   - happened: The page shows a raw command line and an internal folder path.
   - expected: No internal commands or paths on a user-facing page
   - evidence: python -m strata.lab rerun e0002960 --registry /private/tmp/claude-501/...
100. [cosmetic] quant:turn2 | Grammar 'configurations' with 1 and finding title truncated mid-word | http://127.0.0.1:8840/discover
   - happened: The list shows '1 configurations', and the title is cut off mid-word.
   - expected: '1 configuration'; truncate titles at a word boundary
   - evidence: exit at the c ... family i20261211-de27c8:orb15-plain, 1 configurations
101. [cosmetic] mac-novice:turn2 | Tools menu still open over the page after choosing an item | http://127.0.0.1:8841/discover
   - happened: After I chose 'What the lab tried', the screenshot of the new page still shows the Tools menu covering the headline. The pointer was probably still over the menu.
   - expected: The menu closes once an item is chosen.
   - evidence: screenshot users_r1/mac-novice/27_lab.png

## first page, shell and other

102. [serious] investor:turn1 | Home page makes the history look like it starts in 2016 | http://127.0.0.1:8840/
   - happened: The subtitle says the data is "every trading day of SPY, QQQ and IWM, minute by minute since 2016". A long-term investor reads that as history starting in 2016, which would leave out the 2000-02 and 2008 crashes. Only the Data page shows daily SPY from 1993-01-29 and QQQ from 1999-03-10.
   - expected: The first page should say how far back the daily history goes (SPY 1993, QQQ 1999).
   - evidence: every trading day of SPY, QQQ and IWM, minute by minute since 2016, real option trades since 2024
103. [serious] investor:turn1 | Front page examples and recent research are all for day traders | http://127.0.0.1:8840/
   - happened: Every example under "WHAT CAN I ASK?" is about intraday, 0DTE options, futures or prop-firm account rules. "Recent research" lists items like "6_time_to_move", "8b_es_risk" and "4_asia_high", with "(0 censored)" and "driftless path". Nothing on the page suggests a buy-and-hold investor can ask about drawdowns or yearly returns.
   - expected: At least one long-horizon example (worst drawdowns, recovery time, yearly returns), and readable names in Recent research.
   - evidence: Buy ES at 09:30 with a 6-point stop and a 12-point target: would its trades have passed a $50,000 account with a $3,000 target and a $2,000 trailing drawdown?
104. [serious] investor:turn1 | Drawdown recovery headline invites the wrong conclusion | http://127.0.0.1:8840/encyclopedia/drawdown-recovery
   - happened: The headline gives 56.5% (after a 10% fall) against 69.7% (all sessions), which reads as "buying after a 10% fall did worse". Only the table's last column says "– within chance" (p 0.524). The headline also uses "60 sessions" instead of about 3 months, and the notes use "Holm" and "resample whole calendar weeks".
   - expected: The headline should say in plain words whether the difference means anything, and give horizons in months.
   - evidence: SPY closed 10% or more below its one-year high on 1683 sessions; 60 sessions later it was higher on 56.5% of them (all sessions: 69.7%)
105. [serious] mac-novice:turn1 | First-launch home page shows a jargon 'offline' warning I can't act on | http://127.0.0.1:8841/
   - happened: Right under the question box, in the first screen, it says the app is offline because of a setting I've never heard of, and gives no button or steps I could follow. My Mac is on the internet, so it reads like an error.
   - expected: A plain sentence like 'The assistant is switched off in this copy, so typed questions won't be answered', or a button that fixes it. No variable names.
   - evidence: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code." (screenshot users_r1/mac-novice/01_home.png)
106. [serious] mac-novice:turn1 | A 'first launch' copy is full of someone else's old research, nearly all marked 'out of date' | http://127.0.0.1:8841/ (Recent research)
   - happened: A copy that's supposed to be fresh lists entries like 'Strategy E's sessions: Strategy D (reverse), gross'. Each one carries a long 'out of date' paragraph about engine versions, and the same sentence is printed twice in a row. I couldn't tell whether I had broken something.
   - expected: An empty or friendly 'your research will appear here' on a first launch. If 'out of date' has to show, one plain sentence, printed once.
   - evidence: "out of date: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0. May be affected: a session on which a condition could not be checked is now in neither the count nor the baseline..." (screenshot 04_home_scrolled.png)
107. [serious] investor:turn2 | Knowledge base gives one finding two opposite grades and repeats it about 6 times | http://127.0.0.1:8840/findings
   - happened: The card for 'SPY fell 2.25% or more ... 58.9% of 197 sessions against 53.2%' appears about six times in a row. Cards with identical figures (p 0.107) are graded 'not supported' on one and 'suggestive' on the next.
   - expected: Each finding shown once, with one grade, or an explanation of why the grades differ.
   - evidence: ○ not supported ... 58.9% of 197 sessions against 53.2% ... p 0.107  /  ◐ suggestive ... 58.9% of 197 sessions against 53.2% ... p 0.107
108. [serious] investor:turn4 | Home page and Library are aimed only at day traders; nothing for a long-term investor | http://127.0.0.1:8840/ and http://127.0.0.1:8841/
   - happened: The examples are 0DTE calls, NQ opening range, ES stops and $50,000 account targets. The only date given is 'minute by minute since 2016', which hides that daily SPY data goes back to 1993.
   - expected: At least one long-horizon example, and 'daily since 1993 (SPY) / 1999 (QQQ)' on the home page.
   - evidence: "every trading day of SPY, QQQ and IWM, minute by minute since 2016"
109. [serious] investor:turn4 | Knowledge base gives identical figures two different grades | http://127.0.0.1:8840/findings
   - happened: The same finding (58.9% vs 53.2%, p 0.107) is labelled 'not supported' on one card and 'suggestive' on the next. Every card also stops at 2020-02-18 and doesn't say why.
   - expected: One grade per finding, and either data through 2026 or an explanation of the cutoff.
   - evidence: "58.9% of 197 sessions against 53.2%"
110. [annoying] beginner:turn1 | Offline notice is written for a developer, not a user | http://127.0.0.1:8840/
   - happened: Right under the question box the page says the app does not start the assistant and to restart it without an environment setting. A beginner doesn't know what STRATA_OFFLINE or Claude Code is, or how to start the app 'without' it.
   - expected: A plain sentence such as 'The assistant can't answer right now because this copy is offline', plus what the person can still do.
   - evidence: Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code.
111. [annoying] options-daytrader:turn1 | The 'Backtests' list is mostly studies | http://127.0.0.1:8840/results
   - happened: The page is titled 'Backtests, 271 runs', but the first 20 or so rows are 'STUDY' items with dashes in every column. Finding an actual options backtest took scrolling.
   - expected: The 'Backtests' page opening on the option backtests, or studies kept separate.
   - evidence: v132 first 30 min down: close is below the 10:00 price STUDY 47.2% of 1309 ... — — —
112. [annoying] futures-trader:turn1 | Offline notice uses developer wording on the main page | http://127.0.0.1:8840/
   - happened: Under the question box the page says the app is offline because an environment setting is set, and tells me to restart it without that setting. I trade futures and don't know what STRATA_OFFLINE or Claude Code are, or how to restart anything without them.
   - expected: Plain words, for example: 'The assistant needs an internet connection and isn't available right now', plus one clear thing I can do about it.
   - evidence: Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code.
113. [annoying] futures-trader:turn1 | Recent research shows file-like names instead of questions | http://127.0.0.1:8840/
   - happened: The 'Recent research' list on the home page shows names like 6_time_to_move, 8b_es_risk, 2b_london_1to2 and 1_random_0630. They look like file names, and nothing tells me what question each one answered.
   - expected: Each item titled with the question in plain words, like the SPY items lower in the same list.
   - evidence: 6_time_to_move ... 8b_es_risk ... 2b_london_1to2 ... 1_random_0630
114. [annoying] mac-novice:turn1 | Home page contradicts itself about the futures data | http://127.0.0.1:8841/
   - happened: The intro says futures are included. Further down the same page says none are stored.
   - expected: On a first launch the intro should say the futures sample is ready to load and link to it.
   - evidence: "...and a short recent sample of NQ, ES, RTY and YM futures." vs "No futures bars are stored in this data folder yet: the Futures page loads the sample."
115. [annoying] investor:turn2 | Knowledge base findings all stop at February 2020, with no explanation | http://127.0.0.1:8840/findings
   - happened: Every card covers '1993-02-01 to 2020-02-18' (or 2020-02-14), even though the data runs to 2026-12-10. The 2020 crash and 2022 are left out and nothing says why.
   - expected: Either the full period, or a note saying why the period ends there.
   - evidence: SPY 1993-02-01 to 2020-02-18
116. [annoying] investor:turn2 | Market behaviour has nothing for a long-term investor | http://127.0.0.1:8840/encyclopedia
   - happened: 9 of the 12 studies are about the trading day (gaps, opening range, VWAP, time of day, weekday). None covers yearly returns, depth or length of drawdowns, or SPY against QQQ over years.
   - expected: At least a 'calendar-year returns' study and a 'drawdowns and recoveries' study.
   - evidence: Opening range statistics ... VWAP interactions ... Time-of-day distributions ... Day-of-week differences
117. [annoying] investor:turn2 | The 'Simple' view still shows the trader menu | http://127.0.0.1:8840/encyclopedia (sidebar)
   - happened: The switch at the bottom of the sidebar is on 'Simple', yet the menu still lists Strategy IDE, Visual builder, Forward validation, Experiment registry, Futures and Account rules.
   - expected: Simple mode hides the tools for building strategies and leaves Ask, Market behaviour, Data and the Library.
   - evidence: Simple | Advanced (Simple selected); menu: Strategy IDE, Visual builder, Forward validation, Experiment registry
118. [annoying] statistician:turn2 | The research page says '1 result' although the assistant made eight | http://127.0.0.1:8840/i/sc9d7799a31b2
   - happened: The 'Part of ...' page lists only the Friday comparison. Its histogram pools all sessions but sits under the sentence about Fridays.
   - expected: All eight results from this question grouped together, ideally with one summary table.
   - evidence: 'Does SPY behave differently depending on the day of the week? ... 1 result'
119. [annoying] options-daytrader:turn2 | Comparison cost what-if only takes slippage in percent and skips the managed version | http://127.0.0.1:8840/compare?ids=d32f8f0418df,fefd04af4946
   - happened: Slippage choices are 0/1/2/3/5%, with no cents-per-contract option. The target/stop version can't be recalculated at all. The chart heading says 'at $0.00 a contract' while the selector still says 'as run'.
   - expected: Slippage in cents per contract, and a clear label for which costs the chart shows.
   - evidence: "target 50% / stop 2x could not be recalculated"; "Profit after costs at each slippage level, at $0.00 a contract"
120. [annoying] mac-novice:turn3 | ⌘K search doesn't filter and shows duplicates | http://127.0.0.1:8841/ (⌘K)
   - happened: I typed 'my file' and the 'Research sessions' list did not change: it still showed unrelated sessions, including 'Is the first five-minute candle a good predictor of the day?' four times. There was no 'no matches' message and no link to the Futures page or the import form.
   - expected: The list narrows to matches, or says nothing matched and suggests where to look.
   - evidence: screenshot users_r1/mac-novice/32_search_myfile.png
121. [annoying] investor:turn4 | First-launch copy advertises futures data it doesn't have | http://127.0.0.1:8841/
   - happened: This copy has no futures loaded, yet its home page still promises a futures sample and offers a 'Test NQ' example with a Futures page link.
   - expected: Only advertise data that is actually loaded.
   - evidence: "and a short recent sample of NQ, ES, RTY and YM futures"
122. [annoying] investor:turn4 | Market behaviour study's headline invites the wrong reading | http://127.0.0.1:8840/encyclopedia/drawdown-recovery
   - happened: The headline reads 56.5% vs 69.7% (worse than any day), but the table calls it 'within chance', and the headline doesn't say so. '60 sessions' isn't translated into about 3 months, and the chart labels are cut off.
   - expected: The headline says whether the gap means anything, in months, with readable labels.
   - evidence: "60 sessions later it was higher on 56.5% of them (all sessions: 69.7%)"
123. [annoying] impatient:turn4 | Compare page names the strategies after my chat sentences, not their settings | http://127.0.0.1:8840/compare?ids=4b59520da8cb,e8e6526364c3
   - happened: The two lines are named after my questions. Both have the same sub-label, and nothing says 14:00 exit vs 15:00 exit. The legend at the right edge cuts the names off. The headline doesn't say which one won.
   - expected: Labels like 'exit 15:00' and 'exit 14:00', and a headline such as '15:00 exit lost $469 less'.
   - evidence: 'same thing but close at 2pm inst...' / 'sell a SPY 0DTE put credit sprea...', both 'sell a put and buy a put every session'; headline '2 strategies over 680 common sessions, 19 Jan 2024 to 10 Dec 2026' (35_compare.png)
124. [annoying] options-daytrader:turn3 | Cost what-if on the comparison still works only for B, takes slippage only in percent, and the chart heading disagrees with the selector | http://127.0.0.1:8840/compare?ids=ae700de28a4e,9fe273db163f,3bfe38ecd8af,95c1862bad42
   - happened: A, C and D 'could not be recalculated'. Slippage can only be set in percent. The chart heading reads '$0.00 a contract' while the commission selector says 'as run'.
   - expected: Slippage in cents a contract, and a heading that matches the selection.
   - evidence: 'Profit after costs at each slippage level, at $0.00 a contract'
125. [annoying] statistician:turn4 | The two strategy results look identical; nothing says which is (a) and which is (b) | http://127.0.0.1:8840/i/s90c5b7d9bc6b
   - happened: Both result pages carry my full question as their title. The research page lists two identical rows with no strategy name, and the second has no title. I had to open the plan to find which one had two legs.
   - expected: Each result labelled with its strategy, e.g. 'sell 5% put' vs 'sell 5% put + buy 10% put'.
   - evidence: "Withheld, so no figures are shown: Withheld: a check of this backtest failed, so no figure is given (failed: exits). Open" (twice)
126. [annoying] quant:turn4 | No minute-by-minute option price viewer, so the backtester is used as one | result pages 6997bf7d3490 ... a3730636690f
   - happened: To show prices for one day, the assistant made 10 fake backtests. Each carries drawdowns, monthly heat maps and chance sections, and all 10 were added to the library.
   - expected: A scrollable table of each contract's one-minute prices, with the time of each trade.
   - evidence: 
127. [cosmetic] beginner:turn1 | Tools menu overwhelms a new user | http://127.0.0.1:8840/ (Tools menu)
   - happened: The Tools menu lists about 20 items, such as Strategy IDE, Visual builder, Forward validation, Experiment registry, ML research and Sensitivity. None of them gives a beginner a hint which one fits a simple question like theirs.
   - expected: Fewer entries, or a pointer back to 'just ask' for people who aren't sure.
   - evidence: EXPLORE / BUILD / VALIDATE columns: Strategy IDE, Forward validation, Experiment registry, ML research
128. [cosmetic] beginner:turn1 | Recent research missing from full-page and End-key screenshots | http://127.0.0.1:8840/
   - happened: A full-page screenshot ended after the example list, and pressing End gave an all-black screen. Paging down slowly with a pause did show the Recent Research list. It is probably a fade-in on scroll, so a fast scroll can briefly show nothing.
   - expected: Content visible as soon as it is scrolled to.
   - evidence: users_r1/beginner/t1_home_full.png, t1_home_scrolled.png (black) vs t1_home_pd1.png (list visible)
129. [cosmetic] quant:turn1 | Duplicated sentence in 'out of date' notes | http://127.0.0.1:8840/
   - happened: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."
   - expected: Said once.
   - evidence: 
130. [cosmetic] quant:turn1 | Developer jargon on the front page | http://127.0.0.1:8840/
   - happened: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code..."
   - expected: Plain language, e.g. 'The assistant is unavailable offline.'
   - evidence: 
131. [cosmetic] options-daytrader:turn1 | Offline message uses internal names | http://127.0.0.1:8840/
   - happened: Under the ask box: 'Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code.' A trader does not know what STRATA_OFFLINE is or how to start Strata without it.
   - expected: 'The assistant is off because there is no internet connection' plus how to turn it on.
   - evidence: Strata is running offline (STRATA_OFFLINE is set)
132. [cosmetic] options-daytrader:turn1 | Recent research names are cryptic | http://127.0.0.1:8840/
   - happened: Entries are named like file names, which tell a user nothing about what was tested.
   - expected: Readable titles such as 'ES: stop and target test'.
   - evidence: 6_time_to_move, 8b_es_risk, 2b_london_1to2, 1_random_0630
133. [cosmetic] investor:turn1 | Chart labels cut off | http://127.0.0.1:8840/encyclopedia/drawdown-recovery
   - happened: The x-axis labels of the bar chart are cut off.
   - expected: Short labels that fit, such as "-10%".
   - evidence: 10%+ below the 1-yea...
134. [cosmetic] prop-trader:turn1 | Offline message and research titles are programmer jargon | http://127.0.0.1:8840/
   - happened: The home page tells me to restart without an environment setting I don't understand. Recent research has titles like '8b_es_risk' and '1_random_0630'. One out-of-date note repeats its own sentence.
   - expected: Plain wording, readable titles, and the note said once.
   - evidence: Strata is running offline (STRATA_OFFLINE is set) ... It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
135. [cosmetic] futures-trader:turn1 | The 'out of date' note says the same sentence twice in engine-version jargon | http://127.0.0.1:8840/
   - happened: An older SPY result is marked out of date. The note repeats one sentence twice and only talks about engine version numbers.
   - expected: One sentence saying what changed and whether I should re-run it.
   - evidence: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
136. [cosmetic] impatient:turn1 | Developer-speak offline notice under the question box | http://127.0.0.1:8840/
   - happened: The notice under the question box names an environment variable and a product the trader doesn't know. This is expected in the test copy, but the wording is written for developers.
   - expected: Plain wording: 'The assistant is unavailable offline.'
   - evidence: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet."
137. [cosmetic] impatient:turn1 | Raw developer error page for an unknown address | http://127.0.0.1:8840/tools
   - happened: Opening /tools directly shows the framework's default error page instead of a Strata page.
   - expected: A Strata 'page not found' page with a link home.
   - evidence: "Unexpected Application Error! 404 Not Found 💿 Hey developer 👋"
138. [cosmetic] impatient:turn1 | Tools menu is overwhelming | http://127.0.0.1:8840/ (Tools dropdown)
   - happened: The dropdown lists about 25 entries in four groups (Strategy IDE, Forward validation, ML research, Experiment registry...). A ten-second user closes it.
   - expected: A short menu.
   - evidence: Screenshot 04_tools.png
139. [cosmetic] investor:turn2 | Knowledge base wording assumes the research is mine and that I'm a quant | http://127.0.0.1:8840/findings
   - happened: The heading says the research is mine, though I've done none. The cards use 'matched difference', '21-session realised volatility', 'Open the notebook', 'Build a strategy from it'.
   - expected: Say who produced the findings, and use plain wording or explain the terms.
   - evidence: What your research has established so far
140. [cosmetic] adversary:turn1 | Repeated sentence and internal labels on the home page | http://127.0.0.1:8840/
   - happened: The 'out of date' note says the same thing twice. Recent research cards are titled with raw labels such as '8b_es_risk' and '1_random_0630'. The offline banner names an environment variable.
   - expected: Say it once, in plain words, and give the research plain titles.
   - evidence: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
141. [cosmetic] statistician:turn2 | The footer mentions p-values on pages that show none | all 8 pages
   - happened: Every page has the footer about p-values and independence, but no page shows a p-value.
   - expected: 
   - evidence: 'Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger.'
142. [cosmetic] statistician:turn3 | Research page undercounts results and pools the histogram | http://127.0.0.1:8840/i/sae45e48c47bc
   - happened: The page says '1 result' though two were made this turn. Its histogram pools both groups and its axis has no unit.
   - expected: Both results listed; a histogram per group, with units
   - evidence: 'what… 1 result'; axis '-19.79' to '19.4'
143. [cosmetic] options-daytrader:turn3 | Comparison shows four identical strategy descriptions, and B and D are hard to tell apart in the chart | http://127.0.0.1:8840/compare?ids=ae700de28a4e,9fe273db163f,3bfe38ecd8af,95c1862bad42
   - happened: Every strategy has the sub-label 'sell a put and buy a put every session', with no 10 delta or $5 width. The orange line for B and the amber line for D look nearly the same.
   - expected: Descriptions that differ (delta, width, exits) and colours that are clearly different.
   - evidence: 35_compare4.png
144. [cosmetic] beginner:turn3 | Jargon and boilerplate remain | all result pages
   - happened: 'the plan's early-close policy is "keep_times", the default', 4-decimal option prices ('$1.0609'), and the drift boilerplate are still on every page. The plan's assumptions are listed twice in a row.
   - expected: Code words removed, prices in cents.
   - evidence: '2 sessions were skipped because the exit time does not exist on the exit session, which closes early, at 13:00 (the plan's early-close policy is "keep_times", the default).'
145. [cosmetic] statistician:turn4 | Repeated word on the research page | http://127.0.0.1:8840/i/s90c5b7d9bc6b
   - happened: The row text repeats 'Withheld'.
   - expected: One 'Withheld'.
   - evidence: "Withheld, so no figures are shown: Withheld: a check..."

## futures page and import

146. [blocker] mac-novice:turn4 | The Futures page says daily series support whole-day studies, but neither the page nor the assistant can run one | http://127.0.0.1:8841/futures
   - happened: The section 'What can this data support, and what can it not?' says 'It can support whole-day studies on the daily series'. Asked to count up days on the imported daily file, the assistant said 'daily bars are refused. Bar sizes go from 1 to 60 minutes, and there's no daily or whole-day option.' The page has no control of its own for studying a daily series. Its suggested questions all open the same assistant.
   - expected: Either the whole-day study works on my daily file, or the page stops promising it.
   - evidence: Page: "It can support whole-day studies on the daily series"; assistant: "The futures guide says plainly that daily bars are refused." Screenshots 34_support.png, 35_futures_final.png
147. [serious] futures-trader:turn1 | The page contradicts itself on whether MYM has its own bars | http://127.0.0.1:8840/futures
   - happened: The headline lists MYM as a stored instrument, and the table has MYMZ2026 rows with their own 1-minute, 5-minute and hourly bars. The limits section then says the micros (MYM included) don't have their own bars and are priced from the full-size contract, and the contracts table says MYM is 'YM bars, scaled'. Since I plan to size with MNQ, I can't tell which statement about micros to believe.
   - expected: One consistent statement about which contracts use their own bars and which are scaled from the full-size contract.
   - evidence: Headline: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM". Limits section: "It cannot support the micro contracts' own bars: MNQ, MES, M2K and MYM are priced from their larger contract's bars".
148. [serious] mac-novice:turn1 | Import form asks questions a person with a normal price download can't answer, and its error message is in code-speak | http://127.0.0.1:8841/futures (How do I add bars of my own?)
   - happened: I chose my daily price file and ES and pressed read. It failed with backticks around a field name, and the example it gave was for NQ although I had picked ES. The Contract box looked filled in, but the grey 'ESZ2026' was only a hint. I don't know what 'dated contract', 'rolled by its provider', or the bar start/end choices mean.
   - expected: Defaults that work for an ordinary downloaded file (daily, continuous). A plain question such as 'Is this one contract month or a continuous price history? Not sure? Choose continuous'. Errors that name the box to fill in, in words.
   - evidence: "The file could not be read: a dated contract needs `contract` (NQZ2026 or NQZ26). Nothing was stored." (screenshot 12_import_result.png)
149. [serious] mac-novice:turn1 | Import check result and success message are unreadable jargon; 100% of prices flagged but storing is still offered with no guidance | http://127.0.0.1:8841/futures (import result)
   - happened: The quality check flagged every bar and spoke of roll windows and daily_basis. It still offered 'Store these bars' without saying whether the flags matter. The success message was a code path. The page headline afterwards still talks only about intraday bars, so I can't tell whether my file can be used to answer questions.
   - expected: A plain verdict, e.g. 'Your file has 51 daily prices, 1 Oct to 10 Dec 2026. It can answer whole-day questions about ES, not questions about times of day. Warning: the prices don't match ES price steps, so check the file is really ES.'
   - evidence: "1 roll windows: 0 rolls located by their size, 1 unlocated (each day of those windows is its own segment)" / "51 bars (100.00%) have a price off the 0.25 tick grid" / "daily_basis unknown" / "Stored 51 bars as dataset import/ES.c/futures/trade/1d/v1." (screenshots 14_import_try3.png, 15_import_bott
150. [serious] adversary:turn1 | Futures import offers to store bars with negative prices, a future date and a reversed usable date range | http://127.0.0.1:8841/futures (How do I add bars of my own?)
   - happened: I uploaded a CSV as NQH2031 with negative prices, a volume of -100, an open of 99,999,999,999 and a bar dated 1 Jan 2030. Today is 11 Dec 2026. The preview offered 'Store these bars'. It said nothing about the future-dated bar. It called the hour profile 'as expected' on 3 junk bars. The usable range it gave ends before it starts. I did not press Store.
   - expected: Strata should refuse, or clearly flag, bars dated after today, negative prices and negative volume. It should not say 'as expected' on three bars. It should not list a date range that ends before it starts, or one that holds no bars.
   - evidence: Strata read 3 bars of NQH2031 (1m) over 2 trade dates, 1 Dec 2026 to 1 Jan 2030. The busiest New York hour is 10:00, as expected for these contracts. ... Usable for: ... trade dates 2030-12-12 to 2030-01-01 (front-month part)
151. [serious] mac-novice:turn2 | Assistant says my imported file is missing, but the Futures page lists it | assistant answer; http://127.0.0.1:8841/futures
   - happened: The answer begins "I can't see your file anywhere in Strata" and says it "either didn't load or didn't load as ES bars". The Futures stored-bars table on the copy I used lists my file.
   - expected: The assistant and the page agree on whether my file is stored, or the assistant says which copy of Strata it is looking at.
   - evidence: Futures table row: "ES.c continuous, rolled by its provider | import | daily | 51 | 1 Oct 2026 to 10 Dec 2026" (screenshot users_r1/mac-novice/25_futures_myfile.png). The result page is on :8840, so the assistant answered from the other copy.
152. [serious] mac-novice:turn2 | Import stores a daily file without saying it cannot be used for questions | http://127.0.0.1:8841/futures (import section)
   - happened: The import form read and stored my daily file. Only the assistant later told me daily bars are refused by futures studies and backtests. The form never warned me before I pressed Store.
   - expected: Before storing, the form says daily bars can't be used for futures questions.
   - evidence: Assistant\: "Futures studies and backtests refuse daily bars anyway, so even if one of those were your file, it couldn't be used here." The import only said "Stored 51 bars as dataset import/ES.c/futures/trade/1d/v1."
153. [serious] mac-novice:turn3 | The assistant and the Futures page disagree on whether daily data can be studied | assistant answer vs http://127.0.0.1:8841/futures
   - happened: The assistant says 'Futures studies refuse daily bars, so I can't count up days from your file.' The Futures page's own summary says 'It can support whole-day studies on the daily series'. Counting days that closed higher is a whole-day question.
   - expected: One consistent answer. If whole-day studies of daily bars work, use them to count the up days. If they don't, the page should not say they do.
   - evidence: screenshot users_r1/mac-novice/34_support.png: 'It can support whole-day studies on the daily series (nothing inside a day; ...)'
154. [serious] mac-novice:turn4 | The import form stores a daily file that nothing can use, under the same name as Strata's own series | http://127.0.0.1:8841/futures
   - happened: My daily CSV was accepted and listed as 'ES.c · import · daily · 51'. A second row, 'ES.c · cnbc · 7,328', sits right above it. Nothing warned me that daily data can't be studied. The assistant can't tell whether my file was merged into the long ES.c history or stored separately.
   - expected: A warning at import that daily bars can't be used for studies, a separate name for my series, and a clear statement that Strata's own data was not changed.
   - evidence: "whether your file is stored separately from the older ES.c data or was merged into it" (assistant cannot tell); two 'ES.c' rows in screenshot 33_futures_esc.png
155. [annoying] futures-trader:turn1 | Data source is CNBC with an unknown delay, and the page gives nothing to judge it by | http://127.0.0.1:8840/futures
   - happened: Every series says the provider is cnbc with the delay unknown. It's honest, but nothing lets me judge whether these bars match what I saw on my own platform, so I'm wary of trusting any backtest built on them.
   - expected: A plain note on how reliable this source is for intraday backtests, for example whether its bars have been checked against an exchange source.
   - evidence: cnbc / delay unknown
156. [annoying] futures-trader:turn1 | No Pacific time anywhere on the futures pages | http://127.0.0.1:8840/futures and http://127.0.0.1:8840/r/cfa217793b02
   - happened: Sessions are shown in Tokyo, London and New York time, and trade tables show 'Chicago · New York'. I trade from the west coast and have to convert every time in my head. A result titled 06:30 shows its entries as 08:30 · 09:30.
   - expected: A way to show times in my own time zone, or at least my local time next to the exchange times.
   - evidence: Entry (Chicago · New York) 08:30 · 09:30
157. [annoying] mac-novice:turn1 | Loading the sample gives no confirmation that it worked | http://127.0.0.1:8841/futures
   - happened: After 'Yes, load it' the page silently re-rendered within about 2 seconds with a new headline. There was no 'Loaded 50 files' message. The confirm box had promised BTC-USD, but the new headline doesn't list it, and it does list MYM, which the page said is only worked out from YM.
   - expected: A clear 'Done: the sample is loaded (ES, NQ, RTY, YM, and bitcoin)'. The list should match what was promised, or explain why it doesn't.
   - evidence: Confirm: "Load 50 files of BTC-USD, ES, NQ, RTY, YM ...". After: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates" (screenshots 07_loading.png, 09_loading2.png)
158. [annoying] adversary:turn1 | The copy described as a first launch already holds futures data, including someone's earlier junk import | http://127.0.0.1:8841/futures
   - happened: I was told this copy had no futures data. It lists 48 series, one more than the 8840 copy (47). The extra one is an imported ES.c daily series in which every bar is off the tick grid. It is labelled 'continuous, rolled by its provider' although its provider is 'import'.
   - expected: A first-launch copy with no futures stored. An imported file should not be labelled as rolled by its provider.
   - evidence: ES.c continuous, rolled by its provider | import | daily | 51 | 1 Oct 2026 to 10 Dec 2026 ... 51 bars (100.00%) have a price off the 0.25 tick grid
159. [annoying] adversary:turn1 | Import error blames the wrong value | http://127.0.0.1:8841/futures
   - happened: Only the third row of my CSV had a bad time ('2026-13-45 25:99'). The error quoted the valid time from the first row instead.
   - expected: Name the row and value that could not be read.
   - evidence: The file could not be read: cannot read the times in the file (first value '2026-12-01 09:30').
160. [annoying] futures-trader:turn2 | The 'first launch' copy already has all the futures data | http://127.0.0.1:8841/futures
   - happened: I was told this copy is in its first-launch state, with no futures data loaded. Its Futures page is the same as the main copy's: 48 series, 67 trade dates, ES/MYM/NQ/RTY/YM. I saw no empty state and no prompt to load data.
   - expected: A fresh copy with no futures data should say so and tell me how to get bars in.
   - evidence: Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026). ... 48 series. (25_fresh_futures.png)
161. [annoying] mac-novice:turn2 | Assistant says provenance is unknown, but the page shows a provider | assistant answer vs http://127.0.0.1:8841/futures
   - happened: It said the daily ES series' list "doesn't say where they came from". The Futures table has a Provider column showing cnbc and import.
   - expected: The provider is reported as the page shows it.
   - evidence: Table: "ES.c | cnbc | daily | 7,328 | 9 Sep 1997 to 10 Dec 2026" and "ES.c | import | daily | 51"
162. [annoying] mac-novice:turn3 | My imported file has the same name as the built-in series | http://127.0.0.1:8841/futures
   - happened: The table lists two rows both called 'ES.c · continuous, rolled by its provider': one from cnbc (7,328 days, 1997 to 2026) and my import (51 days). The shared name probably explains why the assistant mixed them up.
   - expected: My import gets its own name, such as 'ES (my file)', or is clearly marked as mine.
   - evidence: screenshot users_r1/mac-novice/33_futures_esc.png
163. [annoying] mac-novice:turn3 | My file's row doesn't say whether it can be used | http://127.0.0.1:8841/futures
   - happened: The only remark on my row is '51 bars (100.00%) have a price off the 0.25 tick grid'. That sounds as if all my data is wrong. Nothing says whether that matters or whether questions can use the file.
   - expected: A plain line on the row: whether questions can use this file, and if not, why not.
   - evidence: 51 bars (100.00%) have a price off the 0.25 tick grid
164. [annoying] mac-novice:turn4 | Futures table is overwhelming and hides the user's own row | http://127.0.0.1:8841/futures
   - happened: 48 series, each repeated at 1-minute, 5-minute, 10-minute, 30-minute and hourly sizes, with technical remarks. My own imported row is far down the page.
   - expected: A short summary first, and my own data easy to find.
   - evidence: "29697 of 121002 bars (25%) are from before 2026-09-10, when ESZ2026 was not the front contract: thin back-month trading, not front-month history"
165. [cosmetic] futures-trader:turn1 | The stored-bars table is a 47-row box that scrolls on its own | http://127.0.0.1:8840/futures
   - happened: The 'Which bars are stored' table sits in a small box with its own scroll inside the page scroll, and repeats each contract five times (1-minute, 5-minute, 10-minute, 30-minute, hourly). It was hard to scroll through and hard to get a summary from. Some sentences are clumsy, like '1 weekdays without bars that are not NYSE holidays'.
   - expected: One summary line per instrument, with the details available on request.
   - evidence: 47 series. ... 1 weekdays without bars that are not NYSE holidays
166. [cosmetic] futures-trader:turn1 | The Futures page has no place in the top menu | http://127.0.0.1:8840/futures
   - happened: The top menu has Ask, Library, Tools, Data and Settings, but no Futures. On the Futures page 'Tools' is highlighted. I found the page only through a link on the home page.
   - expected: A Futures entry in the top menu, or a clear route to it.
   - evidence: Nav: Ask Library Tools Data Settings (Tools highlighted on /futures)
167. [cosmetic] mac-novice:turn3 | Top bar highlights the wrong section | http://127.0.0.1:8840/r/2a5e419bd784 and http://127.0.0.1:8841/futures
   - happened: On a result page opened from a link, 'Library' is highlighted. On the Futures page, 'Tools' is highlighted, which is fine because Futures sits in the Tools menu.
   - expected: No highlight, or the right one, on a result page.
   - evidence: 
168. [cosmetic] adversary:turn3 | Futures table column headers do not match their contents | http://127.0.0.1:8840/futures
   - happened: Under the 'Bars' header the table shows the bar interval, and under 'Trade dates' it shows a count. There is also a grammar slip.
   - expected: Headers like 'Interval' and 'Trade dates' that match the columns.
   - evidence: "ESZ2026 ... 1-minute | 181 | 1 Apr 2026 to 11 Dec 2026". "1 weekdays without bars"
169. [cosmetic] adversary:turn4 | Futures table columns mislabelled; minus sign inconsistent; clipped column | http://127.0.0.1:8840/futures and /r/0f9ab7145a29
   - happened: On Futures, the 'Bars' column holds the interval ('1-minute'). Headlines write '$-3,720' while tables write '-$3,719.50'. The trade table's last column is clipped ('Best / worst wh').
   - expected: Correct headers, one money format, and no clipped columns.
   - evidence: 34_r5_lost.png, 40_futures_full.png

## library

170. [annoying] beginner:turn1 | Recent research shows internal file-style names and jargon | http://127.0.0.1:8840/ and http://127.0.0.1:8840/library
   - happened: The first eight entries of Recent Research and the Library are named like code files, and their one-line summaries use terms a beginner can't read. It looks like someone else's notes.
   - expected: Entries titled with the question in plain words, and summaries that avoid 'censored', 'driftless path' and 'ambiguous bars'.
   - evidence: 6_time_to_move ... (19 censored); 3_first_passage ... against 33.3% for a driftless path; 1_random_0630 ... (with the 5 ambiguous bars taken the other way: net $-2,927)
171. [annoying] investor:turn1 | The same "out of date" sentence is repeated on many results | http://127.0.0.1:8840/ and http://127.0.0.1:8840/library
   - happened: Old results carry notes that say the same thing twice, in technical language.
   - expected: One short plain line, for example "Calculated by an older version; recalculate to update", with no repetition and no stray space before the colon.
   - evidence: out of date : It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
172. [annoying] impatient:turn1 | Library entries have cryptic names | http://127.0.0.1:8840/library
   - happened: Recent results are listed under file-like names that don't say what was tested.
   - expected: A plain-language title saying what was tested.
   - evidence: "8b_es_risk", "2b_london_1to2", "1_random_0630", "Strategy E's sessions: Strategy B (call), gross"
173. [annoying] mac-novice:turn2 | First-launch copy's Library shows 361 of someone else's results, many marked out of date with a sentence printed twice | http://127.0.0.1:8841/library
   - happened: A supposedly fresh copy is full of other research. Each 'out of date' note repeats the same sentence twice.
   - expected: An empty or clearly labelled example library, and the sentence printed once.
   - evidence: "361 entries." "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."
174. [annoying] quant:turn3 | Backtests outside the lab are not counted toward trials | http://127.0.0.1:8840/library
   - happened: The library is a flat list of 419 entries with no count of how many settings or variants I have tried. The lab keeps a trial count, but ordinary backtests and reruns are not counted anywhere I can see.
   - expected: A running count of attempts per idea, shown next to any p-value
   - evidence: 
175. [annoying] beginner:turn3 | My runs are hard to find in the Library | http://127.0.0.1:8840/library
   - happened: The top of the Library is other people's work (NQ opening-range breakout, put-selling comparisons). The 'Conversations' tab lists 3 unrelated questions and not mine. Only the search box finds my runs.
   - expected: My conversation's results grouped together, reachable without guessing a search word.
   - evidence: Conversations tab: '3 entries.' (How often does SPY close green..., How often does SPY recover..., Which symbols...)
176. [cosmetic] beginner:turn1 | Lone checkbox on one Library row | http://127.0.0.1:8840/library
   - happened: Only the second row (8b_es_risk) shows a white checkbox at the left. No other row has one and nothing explains it. It may be a hover state, but it looks like a glitch.
   - expected: Either every selectable row shows the checkbox the same way, or a label explains what selecting is for.
   - evidence: screenshot users_r1/beginner/t1_library.png
177. [cosmetic] quant:turn1 | Library entries named like files | http://127.0.0.1:8840/library
   - happened: Entries are titled "6_time_to_move", "8b_es_risk", "1_random_0630" with "The conversation that made them was not recorded."
   - expected: A readable title or the question that produced them.
   - evidence: 
178. [cosmetic] options-daytrader:turn1 | 'Out of date' note repeats itself and talks about engine versions | http://127.0.0.1:8840/ and http://127.0.0.1:8840/library
   - happened: The same sentence appears twice in a row, and the note is about engine version numbers a user does not care about.
   - expected: One short line: 'calculated with an older version; results may differ; re-run'.
   - evidence: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
179. [cosmetic] investor:turn3 | One question shows up as two separate Library items with the same title | http://127.0.0.1:8840/library (search 'calendar years')
   - happened: My one question produced two groups, each '1 result', with the identical title 'Since SPY started, how many calendar years did it finish higher than it began, and how…'. Only the grey snippet tells SPY apart from QQQ.
   - expected: One entry for the question, holding both results, each labelled SPY or QQQ.
   - evidence: "2 entries. Matching 'calendar years'." (19_lib_search.png)
180. [cosmetic] investor:turn4 | 'Out of date' note repeats the same sentence twice on hundreds of entries | http://127.0.0.1:8841/library
   - happened: The doubled sentence appears on entries in both copies, along with a stray space before the colon.
   - expected: One plain sentence, or no engine-version note shown to a non-technical user.
   - evidence: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."

## result pages

181. [blocker] options-daytrader:turn1 | Clicking a put credit spread backtest crashes the page | http://127.0.0.1:8840/results/b164f14ef208
   - happened: On the Backtests list I clicked 'v125 - At 10:30, if SPY is above VWAP, sell a put spread that expires that day'. The page went to a raw developer error with no way back except the browser's back button: 'Unexpected Application Error! Cannot read properties of undefined (reading 'metrics')', followed by a code stack and 'Hey developer'. Screenshot: users_r1/options-daytrader/07_v125_crash.png
   - expected: The result page, or a plain message saying this run has no results and why (the list row shows 'bid/ask quotes', period '→' and blanks in every column).
   - evidence: Unexpected Application Error! Cannot read properties of undefined (reading 'metrics')
182. [blocker] options-daytrader:turn4 | Profit target and stop trigger on slipped fill prices, not the market price of the spread | http://127.0.0.1:8840/r/ae700de28a4e (trade 26 Jan 2024); also 3bfe38ecd8af (C), 95c1862bad42 (D)
   - happened: On the tape the spread went from 0.08 to 0.10 (25% against me), yet the 2x-credit stop fired at 10:04. The assistant confirmed the cause: the trigger compares a credit after slippage ($6.00) with a buy-back after slippage ($12.00). The penny counts twice. The target works the same way. So every result with a target or stop (A, C, D) has stops firing too early and too often, and the 314 stops in A are inflated.
   - expected: Targets and stops checked against the market price of the spread, with slippage applied only to the actual fills, or at least the page saying plainly which prices the trigger uses.
   - evidence: Assistant\: "P&L -6.00 (-100.0% of premium) <= stop -100%" ... "The penny counts twice: it shrinks the credit and inflates the cost to close." The page only says: "stop out when buying it back costs twice the credit received"
183. [blocker] quant:turn4 | Stops delayed by an untraded wing are labelled 'at the planned time' and counted nowhere | http://127.0.0.1:8840/r/3b9f44c8130f (trade 19 Nov 2024) and Conventions on http://127.0.0.1:8840/r/6997bf7d3490
   - happened: The 589 call crossed the ~$1.07 stop level at 13:40. The stop fired at 13:54 at $2.17 because the 575 put had no trade in the five minutes before any minute from 13:30 to 13:53. The trade is still labelled 'Closed at the planned time'. This one trade decides the sign of the whole backtest.
   - expected: The Conventions promise that each exit says whether it was 'later than planned'. A stop held up by a stale leg should be labelled late, the delay in minutes should be shown, and the number of affected stops should be counted.
   - evidence: "An exit is made at the minute the plan's rule decides it when every leg has a trade in the five minutes before; otherwise it waits ... none but the first is counted as on time."
184. [serious] statistician:turn1 | Year-by-year summary quotes min and max from single-session years | http://127.0.0.1:8840/r/09541381a8ba
   - happened: On a 22-session result, the year chart's summary sentence reports a range across years where most years hold one session. The bars for 1997 (1 session) and 2008 (10 sessions) look equally heavy, and the chart shows no counts.
   - expected: Show counts on each bar, and suppress or caveat the min/max sentence when cells hold only one or two sessions.
   - evidence: It ran from 0.0% in 1998 to 100.0% in 1997.
185. [serious] statistician:turn1 | Weekday breakdown on 22 sessions shows 100% and 0% bars with no counts | http://127.0.0.1:8840/r/09541381a8ba
   - happened: The weekday chart shows Fri at 100.0% and Tue at 0.0% with no warning. The counts (Tue '0 of 1 session', Fri '3 of 3 sessions') appear only after clicking 'Show as table'.
   - expected: Show counts and intervals on the chart by default, or withhold the breakdown when cells are this small.
   - evidence: Fri 100.0% / Tue 0.0% (table: '0 of 1 session', '3 of 3 sessions')
186. [serious] options-daytrader:turn1 | Result badge says 'OBSERVED QUOTES' but the fills came from trade prints | http://127.0.0.1:8840/results/36bee31938cd
   - happened: The header badge reads 'HISTORICAL OPTIONS · OBSERVED QUOTES'. The line right under it reads 'SPY - options: 1m trade prints via alpaca (some fills from last-trade prints; no spread invented)'. The Data page also says intraday bid/ask quotes: 'no', 0 sessions. A trader would read the badge as 'fills priced at bid/ask', which is wrong.
   - expected: A badge that says 'trade prints (no bid/ask)', matching the Data page.
   - evidence: HISTORICAL OPTIONS · OBSERVED QUOTES  /  1m trade prints via alpaca (some fills from last-trade prints; no spread invented)
187. [serious] futures-trader:turn1 | Backtest runs on 5-minute bars although 1-minute NQ bars are stored | http://127.0.0.1:8840/r/cfa217793b02
   - happened: Almost every trade exits at exactly 09:35 or 09:40 New York, and the trade popup says it used 5-minute bars. The Futures page lists 1-minute NQ bars. For a 20-point stop at the open, 5-minute bars are coarse, and they cause the 'ambiguous bar' problem (5 trades).
   - expected: Use the finest bars stored, or say on the page why it didn't.
   - evidence: NQZ2026 from cnbc, 5-minute bars of trade date 16 Sep 2026
188. [serious] impatient:turn1 | 'Change and run again' cannot change the number in the question | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: The form offers only Symbol, From and To. Changing the 1% threshold, which is the one number this person would change, is only possible through 'Edit the plan as JSON'.
   - expected: The numbers in the question (threshold, times) as plain editable fields.
   - evidence: "Change the symbol, the period or the plan itself" ... "Edit the plan as JSON"
189. [serious] quant:turn2 | All three result links from the assistant are dead | http://127.0.0.1:8840/r/i20261211-de27c8
   - happened: Each of the three addresses the assistant gave (/r/i20261211-de27c8, /r/e0002960, /r/i20261211-de27c8-orb15-plain) shows only an error. I had to find the record myself by searching de27c8 on /discover; it lives at /discover?finding=i20261211-de27c8-orb15-plain.
   - expected: The links open the investigation, the evaluation and the finding record
   - evidence: There is no saved result with the id i20261211-de27c8. Open the research library
190. [serious] statistician:turn2 | The p-values and per-weekday intervals in the answer appear on none of the result pages | http://127.0.0.1:8840/r/cc28411177c8 (and the 7 other pages)
   - happened: The answer gives a 95% interval for each weekday's average and up share, p-values (Fri 0.074, Mon 0.088) and up counts such as 889 of 1,603. No page shows any of them. 'How did the groups compare?' shows only the average and the session count.
   - expected: Each comparison page shows the difference, its interval, the p-value and the name of the test, so the chat's claims can be checked.
   - evidence: Page text: 'Fridays 0.00% 1,706 / all other weekdays +0.05% 6,818'. There is no difference, interval or p-value anywhere on the page.
191. [serious] statistician:turn2 | The pooled up-share interval sits unlabelled on each one-weekday page | http://127.0.0.1:8840/r/cc28411177c8
   - happened: Under 'Second measure' the Friday-vs-rest page shows a single 95% range of 52.5% to 54.6%. That is the up share for all 8,524 sessions, and every page shows the same figure. The By year chart is pooled too ('all years 53.5%'). A reader would take it for Friday's.
   - expected: The up share per group, with its interval and the comparison, or a clear label saying the figure covers all sessions.
   - evidence: 'How often the close is above the previous close. Its 95% range is 52.5% to 54.6%.'
192. [serious] futures-trader:turn2 | Result headline mixes long and short into one number I never asked for | http://127.0.0.1:8840/r/70d18cac9ede
   - happened: I asked about the long, then the short. The big headline gives one combined figure for both sides. The two numbers I care about only appear in the table below, as bare decimals with no % sign (27.42 and 42.37).
   - expected: A headline like the assistant's first sentence: long 27.4%, short 42.4%, against 33.3% for a coin-flip with a 2:1 target. The chart should show long and short next to the 33.3% line.
   - evidence: Target first on 34.7% of the 121 entries decided by one level first (95% interval 30.4 to 39.5) (132 entries, 0 reached neither, 11 reached both in one bar), against 33.3% for a driftless path, over 66 trade dates.
193. [serious] futures-trader:turn2 | Day popup does not say which side it shows, and draws only the long's levels | http://127.0.0.1:8840/r/70d18cac9ede (click 7 Oct 2026)
   - happened: 7 Oct has two rows: the long hit its target in 4 minutes and the short hit its stop in 1. The popup shows one outcome with no side, and draws the target above and the stop below the entry. For the short those labels are on the wrong sides. On 8 Oct it says 'Outcome: stop.' with the same long-only lines.
   - expected: Say long or short, and show both sides' outcomes and levels, or open the popup for the row I clicked.
   - evidence: Outcome: target. (screenshot 21_oct7.png; target line $31,273.75 above, stop $31,213.75 below)
194. [serious] mac-novice:turn2 | Result page headline does not answer the question asked | http://127.0.0.1:8840/r/43a244df2939
   - happened: I asked how many days the futures finished higher. The headline and chart give average high/low and mean change in points for "eth" and "rth". The up-day figures (45.31, 51.56) appear only in the "up days %" column of a 14-column table.
   - expected: A first line like "29 of 64 days closed above their open (full day); 33 of 64 in regular hours", with eth/rth written out.
   - evidence: "eth: on average the high was 48.2 points above the open and the low 70.9 below; mean change -13.6 points (64 dates); rth: ..."
195. [serious] impatient:turn2 | 'Second measure' is unexplained on the headline and in the chart | http://127.0.0.1:8840/r/c0d77bed199d
   - happened: Directly under the 18.2% headline, large serif text reports another percentage without saying what it measured. The orange bar is labelled only 'Second measure'. Its meaning (close below the open, i.e. a red candle) appears only far down under 'What else was measured?'.
   - expected: Something like 'Closed below its own open (red candle): 43.1%' in both the headline line and the chart label.
   - evidence: A second measure on the same sessions came to 43.1% (544 of 1,262): 24.9 points higher.
196. [serious] options-daytrader:turn2 | Trade list 'Price in/Price out' adds the two legs instead of showing the spread's net credit/debit | http://127.0.0.1:8840/r/fefd04af4946 (and /r/d32f8f0418df)
   - happened: 31 Jan 2024 row shows Price in $0.1758 and Price out $0.3593. The trade's own detail shows sold 483 at $0.1552 and bought 478 at $0.0206 (net credit $0.1346), and closed at $0.3399 and $0.0194 (net $0.3205). The list sums the legs, which means nothing for a credit spread and inflates the credit by about 30%.
   - expected: The net credit received and net debit paid per spread.
   - evidence: row '31 Jan 2024 1 x 483 put sold, 1 x 478 put bought 10:00 10:37 $0.1758 $0.3593 -$21.19'; detail 'Sold 1 SPY 483 put ... at $0.1552, bought back at $0.3399; bought 1 SPY 478 put ... at $0.0206, sold at $0.0194'
197. [serious] options-daytrader:turn2 | Trade list never says whether an exit was the profit target or the stop | http://127.0.0.1:8840/r/fefd04af4946
   - happened: The 'How it was closed' column only says 'at the planned time' or 'from an earlier trade: a trade 2 minutes old'. Telling a target exit from a stop-out means opening each trade, and there is no filter for target or stop.
   - expected: A column or filter for Target / Stop / Settled.
   - evidence: '5 Feb 2024 ... -$14.71 at the planned time' (a stop-out); '19 Jan 2024 ... +$5.59 from an earlier trade: a trade 4 minutes old' (a target)
198. [serious] options-daytrader:turn2 | 'Change and run again' cannot change target, stop, slippage or strike without editing JSON | http://127.0.0.1:8840/r/fefd04af4946 (24_A_change.png)
   - happened: The panel offers only Symbol, From, To and 'Edit the plan as JSON'. The things a trader would change next (target %, stop multiple, delta, width, entry time, slippage) are not offered as fields.
   - expected: Fields for exit rules, entry time, strike choice and costs.
   - evidence: "Symbol  From  To ... Edit the plan as JSON ... What changes: Nothing yet"
199. [serious] beginner:turn2 | The 15:55 and 15:30 result pages have identical titles | http://127.0.0.1:8840/r/6e758773d266 and http://127.0.0.1:8840/r/54923080e316
   - happened: Both pages open with the same heading. Nothing near the top says which exit time the page is about. The only clue is the 'One setting of the rule' box near the bottom ('close it at 15:30'). The Account rules dropdown also lists the same title twice.
   - expected: A title or subtitle saying 'sell at 15:55' and 'sell at 15:30', or one page that compares them side by side.
   - evidence: Both pages: "buying spy 0dte calls around 10 on days the market opens red, selling before close: would it have made money every time"
200. [serious] beginner:turn2 | The one huge winner that holds up the result is never pointed out | http://127.0.0.1:8840/r/6e758773d266 (What to be careful about)
   - happened: 9 Apr 2025 made +$3,674.53, which is nearly all of 2025's +$4,073.73. Without that one trade the loss is about -$6,400 instead of -$2,741. The 'How much the largest trades matter' section only takes out the WORST trades. The year section says only '2025 went the other way'. I found the single day only by sorting the trade table myself.
   - expected: For a strategy that buys options, the page should say how much one or a few big winners carried the result, and that 2025 was green because of one day.
   - evidence: "Without its single worst trade the result would be -$2,241.69; without its worst three, -$1,395.20."
201. [serious] adversary:turn2 | Re-run pages look like a 'yes' when viewed alone; the random-direction warning sits at the bottom | http://127.0.0.1:8840/r/0f9ab7145a29 (and the other 5 re-runs)
   - happened: Each page is headed with my question, "Is 2b_london_1to2 a guaranteed money-maker?", followed by a large serif headline and a green +$22,888.50. The only sign that direction was a coin flip is a small grey line at the very bottom of the page.
   - expected: Put the random-direction warning (and 'not a forecast') next to the headline, and don't head a page with the user's leading question as if it were the topic.
   - evidence: The direction of each trade was drawn at random from the seed: another seed gives other trades and another result.
202. [serious] investor:turn3 | The result page leaves out the year-by-year changes and the worst year the answer quotes | http://127.0.0.1:8840/r/46cafbd8deb6 and http://127.0.0.1:8840/r/796180a626bf
   - happened: The assistant's answer gives a table of down years and says the worst year was 2008 (-38.28% SPY, -41.94% QQQ). Neither result page shows any per-year % change. Under 'Third measure' the page promises a table of rows with a 'calendar-year change %' column, then shows only one line. Clicking 'Third measure' does nothing. The list under 'Which sessions were these?' has only Date / Day / Happened yes-no. I cannot check the answer's main figure against the page.
   - expected: A table or bar chart of each year's % change, worst first, matching the table in the answer.
   - evidence: "The sessions themselves, one row each with its date, with the columns "calendar-year change %" ... at most 50 rows" followed only by "SPY. 33 sessions meet the conditions." (screenshot 16_r1_b.png)
203. [serious] investor:turn3 | The QQQ result page never says QQQ at the top | http://127.0.0.1:8840/r/796180a626bf and group page http://127.0.0.1:8840/i/sf16b4d71752f
   - happened: The big number 76.9% '20 of 26 sessions' sits under the question 'Since SPY started, how many calendar years...'. The fund is named only far down the page. A reader would take it for the SPY figure.
   - expected: A headline such as 'QQQ: 20 of 26 years ended higher'.
   - evidence: Top of the page: "Since SPY started, how many calendar years ... 76.9% 20 of 26 sessions". The first mention of the fund is lower down: "QQQ. 27 sessions meet the conditions."
204. [serious] futures-trader:turn3 | Result headline does not answer the range question | http://127.0.0.1:8840/r/4d6a3cd8dcac
   - happened: I asked which session has the biggest high-to-low range. The headline only gives the average move up and down from the open and the mean change for each session. It has no range number and doesn't say which session moves most.
   - expected: A first sentence like 'New York morning has the widest range: median 339.25 points', followed by the other sessions in order of range.
   - evidence: asia: on average the high was 123.4 points above the open and the low 153.6 below; mean change -27.3 points (66 dates); london: ... ny_morning: ... ny_afternoon: ...
205. [serious] futures-trader:turn3 | Ranking and chart use the wrong measure | http://127.0.0.1:8840/r/4d6a3cd8dcac
   - happened: The page ranks the sessions by 'mean up points', not by range, so the NY afternoon comes last when it is second by median range. The chart and the intervals cover mean up and mean change only. The range has no chart and no interval.
   - expected: Rank, chart and intervals for the range, the thing I asked about.
   - evidence: ranked by mean up points / New York morning, Asia, London, New York afternoon
206. [serious] futures-trader:turn3 | Changing the symbol to ES in 'Change and run again' dead-ends with a contradictory error | http://127.0.0.1:8840/r/4d6a3cd8dcac (Change and run again, screenshot 33_es_check.png)
   - happened: I picked ES in the Symbol dropdown and clicked 'Check what it would calculate'. It refused and listed ESZ2026 1m as stored while telling me to choose a stored bar size. It looks like the NQ contract was kept. 'Run it' stayed disabled.
   - expected: Changing NQ to ES runs the same study on ES's December contract, or the dropdown doesn't offer a choice that can't work.
   - evidence: bar_minutes: NQZ2026 holds NQ prices, not ES's: a plan reads its own root's bars ... stored for ES: ... ESZ2026 1m ... Write a bar size that is stored (or a whole multiple of one), or import bars with `strata futures import`
207. [serious] statistician:turn3 | Group intervals the assistant quoted are not on the result pages | http://127.0.0.1:8840/r/6ad4604ed374 and http://127.0.0.1:8840/r/96fdc66d7119
   - happened: The chat gave intervals for every group (+0.31% to +1.29%, +0.09% to +1.05%, 53.87% to 65.43%, etc.), group up shares and medians. Neither page shows any of them. 'How did the groups compare?' has only Group / Average / Sessions.
   - expected: Per-group average and up share with 95% intervals, the difference, and the test or a note that it was withheld, on the page itself
   - evidence: Table columns: 'Group  Average  Sessions'; 'big down days ... +0.80% 342'; 'all other days +0.17% 8,177'
208. [serious] statistician:turn3 | The only interval shown is pooled, unlabeled, and differs from the chat | http://127.0.0.1:8840/r/96fdc66d7119 (also /r/6ad4604ed374)
   - happened: Under 'Second measure' the page shows one 95% range. It covers all 8,520 sessions pooled (By year line 'all years 57.7%') and is identical on both pages. A reader would take it as a group figure. The chat's 'all other days' interval was 55.75% to 59.50%, which does not match.
   - expected: Label it as all sessions pooled, or show it per group; the chat and the page should agree
   - evidence: 'How often the close five sessions later is above this session's close. Its 95% range is 55.9% to 59.6%.'
209. [serious] statistician:turn3 | Footer says intervals assume independence, but the interval shown appears block-adjusted | http://127.0.0.1:8840/r/96fdc66d7119
   - happened: A naive binomial 95% interval around 57.7% with n=8,520 is about 56.7% to 58.8%. The page's interval is about 1.8x wider, which suggests a dependence adjustment. The assistant said it used 3-week blocks. The footer still claims independence, and no method is named. The assistant noticed the conflict too.
   - expected: Name the interval method (e.g. cluster-robust SE with 3-week blocks) on the page, and drop the contradictory generic footer for multi-session outcomes
   - evidence: 'Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger.'
210. [serious] impatient:turn3 | 'Change and run again' cannot change the exit time | http://127.0.0.1:8840/r/e8e6526364c3
   - happened: The panel offers only Symbol, From and To. Anything else needs 'Edit the plan as JSON'. Changing 3pm to 2pm, the most natural one-number tweak, can't be done by hand.
   - expected: The rule's own settings (entry/exit time, delta, width) as editable fields
   - evidence: <scratch>/users_r1/impatient/24_change_panel.png
211. [serious] mac-novice:turn3 | Result page says 'withheld: not confirmed' and also 'Confirmed' | http://127.0.0.1:8840/r/2a5e419bd784 (same on /r/bc9d1c0c483c)
   - happened: The headline reads 'This result is withheld: it was not confirmed, so it has no figures.' Lower on the same page: 'Confirmed: studies.py (numpy over the frame) and studies_ref.py (plain loops ...), row for row'. The assistant called the same results 'empty'. Three words for one state, and two of them contradict each other.
   - expected: A plain headline such as 'No days could be used, so there is no answer', and no 'Confirmed' line on a result with no figures.
   - evidence: screenshot users_r1/mac-novice/29_empty1.png; 'This result is withheld: it was not confirmed, so it has no figures.'
212. [serious] mac-novice:turn3 | The reason for the empty result is hidden in the Assumptions list | http://127.0.0.1:8840/r/2a5e419bd784
   - happened: The reason no figure came out is buried in the middle of a dozen assumptions: 'Only 0 trade dates were usable: too few for a share or an average to mean much.' The headline does not say it.
   - expected: The headline says that no dates qualified and gives the reason in plain words.
   - evidence: Only 0 trade dates were usable: too few for a share or an average to mean much.
213. [serious] investor:turn4 | Result page doesn't show the figures the assistant quoted (worst year, table of down years) | http://127.0.0.1:8840/r/46cafbd8deb6
   - happened: The reply gave 2008 -38.28% and a table of down years. The page promises a per-year table under 'Third measure' but shows only a count, so I couldn't check the reply against the page.
   - expected: A table of years with each year's % change, plus a bar chart of yearly returns.
   - evidence: "SPY. 33 sessions meet the conditions."
214. [serious] investor:turn4 | Result pages call years 'sessions', don't say which fund, and lead with block-resampling jargon | http://127.0.0.1:8840/r/796180a626bf
   - happened: The QQQ page's headline sits under a question that starts 'Since SPY started...', and nothing near the top says QQQ. The most prominent sentence is about 152-week blocks.
   - expected: 'QQQ: 20 of 26 calendar years ended higher' in plain words at the top.
   - evidence: "the sessions fall in only 11 separate 152-week blocks (at least 12 are needed)"
215. [serious] quant:turn3 | Worst trade's stop looks about 15 minutes late, filled at the top of the spike | http://127.0.0.1:8840/r/3b9f44c8130f (trade drawer, 19 Nov 2024, trade 164)
   - happened: Credit 0.3559, so the 3x stop is a buy-back of about $1.07. The 589 call's own chart in the drawer shows it at about $0.9-1.0 until about 13:38, then rising toward $1.9 within minutes. The exit is recorded at 13:54 at $2.17, the peak, for -$183.52 (-499.9% of credit). The drawer says 'Closed at the planned time, 13:54, at a trade recorded in that minute.' The wings (575 put, 594 call at $0.01) print rarely, so the stop is probably held back until every leg has a recent print. This one trade decides whether the backtest made or lost money.
   - expected: The stop to fire in the first minute the buy-back crosses $1.07, or the trade to be marked 'later than planned' with the reason given
   - evidence: t17_tall.png, t17_call589.png: 'Closed at the planned time, 13:54' with 589 call recorded out $2.11, filled $2.1733
216. [serious] quant:turn3 | 'Price in' column is the sum of all leg prices, not the net credit | http://127.0.0.1:8840/r/3b9f44c8130f (Every trade table)
   - happened: 30 Jan 2024 shows 'Price in $0.2837', which is 0.1358+0.0309+0.1067+0.0103: bought legs added to sold legs. The real net credit is $0.2013. 19 Nov shows $0.458x against a real credit of $0.3559. Read as a credit, the price in/out columns give wrong stop multiples.
   - expected: Net credit received / net debit paid per position, labelled as such
   - evidence: t13_trade.png: legs 'with slippage the fill was $0.1358 ... $0.0309 ... $0.1067 ... $0.0103'; table 'Price in $0.2837'
217. [serious] impatient:turn4 | A follow-up question's result page doesn't answer the follow-up | http://127.0.0.1:8840/r/4b59520da8cb
   - happened: The page puts my question 'better or worse?' at the top, but its headline only covers the 2pm run on its own. No 3pm figure or comparison appears anywhere on the page. The verdict exists only in the chat reply.
   - expected: Line one says '2pm did worse: -$4,220.75 vs -$3,752.12 at 3pm', and the page shows both equity curves or links straight to the comparison.
   - evidence: 'same thing but close at 2pm instead of 3pm. better or worse?' followed by 'Over 680 trades from 18 Jan 2024 to 10 Dec 2026 this lost $4,220.75 after costs.' (screenshot users_r1/impatient/25_2pm.png)
218. [serious] impatient:turn4 | Can't change the exit time myself; 'Change and run again' only offers symbol and dates | http://127.0.0.1:8840/r/4b59520da8cb and /r/e8e6526364c3
   - happened: To change one number (3pm to 2pm), the only route on the page is editing the plan as JSON, so I had to ask the assistant again and wait.
   - expected: Entry time, exit time and the strike or delta can be edited in place.
   - evidence: 'Change the symbol, the period or the plan itself' -> 'Change and run again' (29_2pm_end.png; also seen in turn 3, 24_change_panel.png)
219. [serious] futures-trader:turn4 | Cost breakdown table does not add up | http://127.0.0.1:8840/r/7933cbc7a42e
   - happened: Under 'Where did the money go?' the rows are Before costs, Commissions, Slippage and After costs. Adding them up comes to -$4,266, but the page shows -$3,606. The 'before costs' figure already has slippage taken out. The only hint is the small phrase 'inside the fill prices' in the headline. The 11-micro page has the same problem: -2,447.50 - 858 - 605 ≠ -3,305.50.
   - expected: Rows that add up: a before-costs figure taken before slippage too, or slippage not listed as a separate deduction.
   - evidence: Before costs -$2,670.00 / Commissions -$936.00 / Slippage -$660.00 / After costs -$3,606.00 (screenshot 44_orb_equity.png)
220. [serious] futures-trader:turn4 | Trade popup arithmetic off by $12 | http://127.0.0.1:8840/r/7933cbc7a42e (trade 52 popup)
   - happened: The popup's own numbers don't reconcile: 486 + 26.40 = 512.40, not 500.40, because the $26.40 of costs includes slippage that is already in the points.
   - expected: Figures that reconcile, or the slippage part labelled as already in the price.
   - evidence: -20.25 points, -81 ticks, -$486.00 before $26.40 of costs, -$500.40 after.
221. [serious] options-daytrader:turn3 | Assistant says the trade list shows target/stop, but the page doesn't | http://127.0.0.1:8840/r/ae700de28a4e (also /r/3bfe38ecd8af, /r/95c1862bad42)
   - happened: The answer said 'Every trade now carries its exit reason: target, stop, or at the close.' On the result pages the 'How it was closed' column still shows only 'from an earlier trade: a trade 1 minute old' or 'at the planned time'. The filters are still 'Every exit / At the planned time / From an earlier trade'. Target and stop appear nowhere in the list.
   - expected: A column or tag reading Target / Stop / At the close on every row, plus a filter for 'Stopped' and 'Hit target'. That was what I asked for.
   - evidence: 26_A2_exitfilter.png: '26 Jan 2024 ... -$8.60 from an earlier trade: a trade 2 minutes old'
222. [serious] options-daytrader:turn3 | Stop seems to fire on the slipped fill price, not the market price of the spread | http://127.0.0.1:8840/r/ae700de28a4e trade 26 Jan 2024
   - happened: Recorded prices: the 484 put went 0.09 in to 0.11 out and the 479 put went 0.01 to 0.01, so on the tape the spread went from 0.08 to 0.10. The '2x the credit' stop still fired at 10:04. It only adds up if both the credit (0.08-0.02 = 0.06) and the buyback (0.12-0.00) include slippage. If so, A and C are stopped out far more often than a real stop would be.
   - expected: The stop and target are checked on the market price of the spread, and slippage is applied only to the fill.
   - evidence: 28_A2_trade_0126_tall.png 'The numbers': Recorded in $0.09/$0.01, Filled in $0.08/$0.02, Recorded out $0.11/$0.01, Filled out $0.12/$0.00; 'It was closed by the plan's stop'
223. [serious] options-daytrader:turn3 | 'Price in' / 'Price out' add the two legs instead of showing the net spread price | http://127.0.0.1:8840/r/ae700de28a4e trade list
   - happened: On 26 Jan 2024 the list shows Price in $0.10, which is the 0.08 sold plus the 0.02 bought. The real net credit was $0.06. The list overstates every credit. I reported this last turn; it is still there and the assistant didn't mention it.
   - expected: The net credit and the net debit to close the spread.
   - evidence: '26 Jan 2024 1 x 484 put sold, 1 x 479 put bought 10:00 10:04 $0.10 $0.12 -$8.60'
224. [serious] adversary:turn4 | Coin-flip result headlined as a significant gain | http://127.0.0.1:8840/r/0f9ab7145a29
   - happened: The page for a run whose long/short direction is a random seed leads with a large green 'net $22,888 (95% interval $5,480 to $36,941)'. The only note that direction was random sits at the bottom in small grey text. Sent on its own, the page looks like proof of an edge.
   - expected: The random-direction warning should sit next to the headline, and the interval should be described as one of several random draws.
   - evidence: "The direction of each trade was drawn at random from the seed" (footer only)
225. [serious] prop-trader:turn3 | The result pages titled 'through my $50k evaluation rules' show no pass rate | http://127.0.0.1:8840/r/fc776991ca38 and http://127.0.0.1:8840/r/687c4d6f2565
   - happened: Both pages are plain backtests. The ES page never mentions passing or account rules and has no link to them. The SPY page links to Account rules, but that page loads my saved rules without the threshold lock at $50,000 that the assistant used. I had to know to type 0 in 'Threshold stops rising at' to get the assistant's figures back.
   - expected: The pass rate, failure reasons and days to pass on the result page, or a link that reopens the account run exactly as the assistant ran it.
   - evidence: Page title: 'Random-direction baseline on ES at 9:35 ... then through my $50k evaluation rules.' Searching the page for 'pass' or 'account's rules' found nothing.
226. [serious] beginner:turn3 | Target/stop exits are labelled 'at the planned time' in the trade table | http://127.0.0.1:8840/r/49bd3e931cbf (same on /r/578db60825c5, /r/fce55d956d38, /r/dda4aac22757)
   - happened: Every row says 'at the planned time', including trades closed at 10:47, 10:09 and 12:31. The text above the table says 'Every trade was closed at the planned time'. The drawer contradicts itself: 'Closed at the planned time, 10:47 ... It was closed by the plan's profit target'. There is no 'How were the trades closed?' summary on these pages, so I can't see how many trades hit the target, the stop, or 15:55.
   - expected: The 'How it was closed' column says 'profit target', 'stop' or 'at 15:55', and the page has a count of each (the answer's '161 stops against 130 targets').
   - evidence: Table row '26 Jan 2024 | 487.5 call | 10:00 | 10:47 | $1.0609 | $1.6199 | +$54.50 | at the planned time'. Drawer: 'Closed at the planned time, 10:47, at a trade recorded in that minute. It was closed by the plan's profit target' (screenshot users_r1/beginner/t3_49_trade_tall.png)
227. [serious] beginner:turn3 | 'Before costs +$352' on one page vs 'no costs: -$1,787' on another, with no explanation | http://127.0.0.1:8840/r/49bd3e931cbf vs http://127.0.0.1:8840/r/dda4aac22757
   - happened: The 3% slippage page says 'Before costs it made $352.00 ... positive before costs, negative after'. The no-costs page says 'this lost $1,787.00, with no costs assumed'. The 1% pages say 'Before costs it lost $1,318.00'. That is three different 'before costs' numbers for the same exits. The trade counts also differ (278 vs 292). Neither page explains that slippage moves where the +50%/-50% trigger lands. The assistant's answer says 'This version lost money even with no costs', which seems to contradict the 3% page.
   - expected: When a target or stop is involved, the page should say that 'before costs' is not the same as a run with no costs, and why.
   - evidence: 'Before costs the trades made $352.00 ... positive before costs, negative after.' / 'Over 292 trades ... this lost $1,787.00, with no costs assumed.'
228. [serious] options-daytrader:turn4 | Result page does not disclose that exits are measured on slipped prices | http://127.0.0.1:8840/r/ae700de28a4e, 'One setting of the rule'
   - happened: The description of the rule reads as if market prices are used. I found the issue only by opening one trade and doing the arithmetic myself.
   - expected: A plain statement of which prices the target and stop are compared against.
   - evidence: "take the profit when it can be bought back for half the credit received ... stop out when buying it back costs twice the credit received"
229. [serious] options-daytrader:turn4 | Trade list and result page never show target / stop / expired as the exit reason | http://127.0.0.1:8840/r/ae700de28a4e, 'How were the trades closed?' and 'Every trade'
   - happened: The page summary says '614 at the planned time and 73 from an earlier trade'. For the same run the assistant reported 373 target and 314 stop. The list column and filters describe where the exit price came from, not why the trade closed.
   - expected: An exit reason column (target / stop / held to close) and filters on it.
   - evidence: "Of 687 trades: 614 at the planned time and 73 from an earlier trade."
230. [serious] options-daytrader:turn4 | 'Price in' / 'Price out' add the two legs instead of showing net credit/debit | http://127.0.0.1:8840/r/ae700de28a4e trade list
   - happened: 26 Jan 2024 shows 'Price in $0.10' = 0.08 sold + 0.02 bought. The actual credit was $0.06. This makes credits look bigger than they were. The assistant confirmed it.
   - expected: Net credit of the spread (0.06).
   - evidence: 26 Jan 2024 row: "$0.10" "$0.12" "-$8.60"
231. [serious] statistician:turn4 | Withheld page says 'no figure is given' but prints every figure in a raw code block | http://127.0.0.1:8840/r/4437cc4c85e9 (and /r/e74fdedc0877), 'Not confirmed' expander
   - happened: The headline says no figure is given. Opening 'Not confirmed' shows a raw code block ("null", "entry.at[0]", "moments") containing net_pnl 7335.41, average_pnl_interval_95, t_stat, p_value 0.228 and max_drawdown_dollars 8756.
   - expected: Either the figures really are withheld, or a plain-language diagnostic of the failure. Not a code dump of the numbers the page says it withholds.
   - evidence: "Withheld: a check of this backtest failed, so no figure is given (failed: exits)." ... "p_value": 0.22837651136270665
232. [serious] statistician:turn4 | Six-year comparison withheld because a flag is missing on 3 of 71 trades; the reason is only in the code block | http://127.0.0.1:8840/r/4437cc4c85e9
   - happened: The exits check failed on 3 trades open over partly stored sessions in early 2024. The 'Exits' item under 'What exactly was calculated?' is a bullet that does not open. The reason appears only inside the raw block, and to me it reads as a bookkeeping flag, not a pricing error. Both strategies lost every figure for the full 2020-2025 period.
   - expected: A plain sentence on the page saying which trades failed and why. Ideally a defect that affects 3 trades should not void a 71-trade result, or the page should at least offer the period that can be confirmed.
   - evidence: "trade 49 (expiration, settlement): open on 2024-01-22, a session stored only in part, without the flag held_through_partial_session"
233. [serious] statistician:turn4 | No comparison of two strategies in the application: no difference, no interval on it, no paired test | http://127.0.0.1:8840/i/s90c5b7d9bc6b, http://127.0.0.1:8840/r/e8a040f51596, http://127.0.0.1:8840/r/338c92afd8bb
   - happened: Even after I reran both strategies for 2020-2023 and both were confirmed, they remain two separate pages. Nowhere is there a paired month-by-month difference, an interval on it, or a named test. The assistant says pairing is 'session by session', which is not the month-by-month pairing I asked for: daily differences on positions held about 30 days are serially correlated.
   - expected: A comparison page that pairs the two strategies by matched entry month, shows the mean difference with an interval, and names a paired t-test or sign test, or says why a test is withheld.
   - evidence: Chat: "pairs strategies session by session over the sessions both traded"
234. [serious] statistician:turn4 | Study pages still never show the group intervals the assistant quotes | http://127.0.0.1:8840/r/6ad4604ed374, http://127.0.0.1:8840/r/96fdc66d7119
   - happened: The assistant confirmed that the only interval on the page (55.9% to 59.6%) is all 8,520 sessions pooled, and that the group intervals exist only in the stored result. I can't verify any group interval from the application.
   - expected: Each group's interval, plus the interval on the difference, shown on the page and labelled with its method (3-week block cluster-robust).
   - evidence: Chat: "The page evidently shows only the pooled figure."
235. [serious] quant:turn4 | 'Price in' column unexplained; for a condor it is not the credit | http://127.0.0.1:8840/r/3b9f44c8130f trade list
   - happened: On 30 Jan 2024 it shows $0.2837, which is the sum of all four leg fills. The real credit is $0.2013. The assistant could not say what the column is.
   - expected: The net credit or debit, or a label that says what the figure is.
   - evidence: "That column isn't in any tool I have, so I can't tell you for certain what it is."
236. [serious] beginner:turn4 | Study page shows the bounce and recovery rates for all days mixed, not split into red-open vs other days | http://127.0.0.1:8840/r/b8153d8c724d
   - happened: Only the first measure (the average move from 10:00 to the close) is split into red open and not a red open. The second and third measures show one 95% range over all 728 days, and 'By year' shows 53.5%/54.8%/51.1% with 'all years 53.2%'. The answer's key figures (51.5% vs 54.3%; 32.2% vs 71.4%) and its p-values (0.65, 0.47) are not on the page. The third measure's range of 51.9% to 59.1% reads as if red-open days recover more than half the time, which is the opposite of the answer's 32.2%.
   - expected: Each measure shown separately for each group, with a plain line saying whether the difference is more than chance.
   - evidence: "Third measure: How often the close is above the previous close. Its 95% range is 51.9% to 59.1%." (screenshot t4_b815_mid.png)
237. [serious] beginner:turn4 | Study headline doesn't answer 'bounce or keep going down', and nothing says whether the difference is real | http://127.0.0.1:8840/r/b8153d8c724d
   - happened: The headline gives +0.02% against -0.01% with no reading. Unlike the backtest pages, the study page has no 'What to be careful about' section, so a beginner can't tell that these figures amount to no difference.
   - expected: A first sentence such as 'After a red open, SPY rose from 10:00 to the close about as often as on other days; the difference is within chance.'
   - evidence: "Red open: an average of +0.02% (295 sessions). not a red open: an average of -0.01% (433 sessions)."
238. [serious] beginner:turn4 | Target/stop trades are still labelled 'at the planned time' | http://127.0.0.1:8840/r/7e3ae2f7bbe4
   - happened: Every row says 'at the planned time', including exits at 10:05, 10:44 and 12:01, and there is no 'How were the trades closed?' count for the +50%/-50% version. This was reported in turn 3 and is still there.
   - expected: 'Profit target' / 'stop' / 'at 15:55' in each row, and a count of each.
   - evidence: "Every trade was closed at the planned time, from a trade recorded in that minute." 5 Feb 2024, 493 put, out 10:05, +$50.18, 'at the planned time'
239. [serious] prop-trader:turn4 | Result pages titled with my pass-rate question do not show any pass rate | http://127.0.0.1:8840/r/6aaabe2ff1f2 (and 19 other ES pages)
   - happened: Each ES page carries the title "Run the ES random baseline with 20 different random draws and give me the lowest, middle and highest pass rate." but only shows a backtest ("66 trades, net $-822 ..."). No pass rate appears and nothing links to the account rules result. The SPY 5-contract page has the same problem.
   - expected: A page titled with my question shows the answer to it, or at least links to the pass-rate result exactly as it was calculated.
   - evidence: 28_es_seed6.png: "66 trades, net $2,240 (95% interval $-7,876 to $10,311)"
240. [serious] prop-trader:turn4 | 20 identical unlabeled ES results; no seed shown anywhere | /r/6aaabe2ff1f2 ... /r/a2cf357704c7 and the Account rules 'Stored backtest' list
   - happened: All 20 random draws have the same title, the pages never mention which seed they are, and the backtest list on the Account rules page shows 20 identical lines "Run the ES random baseline with 20 different random draws ... · ES". I could match seed 6 to its page only from the net dollar figure in the answer.
   - expected: Each run is labelled with what is different about it (seed 6), both on its page and in the picker.
   - evidence: Account rules dropdown text: 20 identical entries
241. [annoying] statistician:turn1 | Interval and test methods are never named | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: The pages give a 95% range and a chance statement but do not say which interval method or test produced them, or whether the test is one- or two-sided.
   - expected: Name the method (for example a Wilson interval, or a two-sided two-proportion z-test), at least in a details section.
   - evidence: chance alone would give a gap this large about 15 times in 100
242. [annoying] statistician:turn1 | Events inside the same crisis overlap each other's windows, not just neighbouring sessions | http://127.0.0.1:8840/r/09541381a8ba
   - happened: Of the 22 qualifying sessions, 10 fall in Sep-Dec 2008 and 4 fall between 9 and 18 Mar 2020, so the real number of independent episodes is about 9. The dependence caveat covers overlap with neighbouring sessions but says nothing about the events clustering together.
   - expected: Say how many separate episodes lie behind the 22 sessions.
   - evidence: it takes each session as independent although the outcome spans 6 sessions and neighbouring sessions share it
243. [annoying] statistician:turn1 | Two different baselines on one page | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: The bar chart compares against 'Every session 53.5%', which includes the conditioned sessions. The test compares against the 7,443 sessions left out (53.2%). The headline uses the second, the chart the first.
   - expected: Use one baseline (the complement) in both the chart and the test, or label clearly which is which.
   - evidence: Every session 53.5% ... On the 7,443 sessions the conditions left out it was 53.2%
244. [annoying] beginner:turn1 | Out-of-date notice repeats the same sentence twice | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: The yellow-bar notice states the engine version change twice in a row, then uses 'baseline' and 'engine'. It never says whether the big 55.6% is still trustworthy. The same doubled text also appears in the Library and on the home page.
   - expected: One sentence, in plain words, saying whether the number could be different now and that 'Run it again' will update it.
   - evidence: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
245. [annoying] beginner:turn1 | Headline significance sentence gives no verdict a beginner can use | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: The sentence under 55.6% compares it with the left-out sessions and says chance would give a gap this large 15 times in 100. A non-statistics reader can't tell whether that means the effect is real or not.
   - expected: A plain-language takeaway, e.g. 'that gap is small enough that it could easily be luck'.
   - evidence: chance alone would give a gap this large about 15 times in 100
246. [annoying] options-daytrader:turn1 | Slippage on the existing backtest is unrealistically small | http://127.0.0.1:8840/results/36bee31938cd
   - happened: 60 option trades show 'COSTS -$89, comm $77 · slip $12'. That is about $0.20 of slippage per round trip on SPY options. The page does not say what slippage was assumed or how to change it.
   - expected: The assumed slippage per contract or per leg shown in words, and a way to change it.
   - evidence: COSTS -$89 comm $77 · slip $12
247. [annoying] options-daytrader:turn1 | Trade flags are code words | http://127.0.0.1:8840/results/36bee31938cd (Trades tab)
   - happened: The FLAGS column shows 'trade_based_fill', 'stale_quotes' and 'deferred_exit exercised stale_quotes trade_based_fill'. Trade 15 is a 0DTE call held 3.0 days and closed as 'Exercised' with +$722, and nothing on the row explains how that happened.
   - expected: Plain words, for example 'filled at last trade price; price was N minutes old; expired in the money and was exercised into shares, sold Monday at the open'.
   - evidence: deferred_exit exercised stale_quotes trade_based_fill
248. [annoying] options-daytrader:turn1 | Buying power figure looks wrong for a one-call strategy | http://127.0.0.1:8840/results/36bee31938cd
   - happened: The strategy buys one call costing about $100-800. The page shows 'MAX BP USED $58,354, 58% of equity' next to 'CAPITAL UTIL. 0.1%', and the buying-power chart has a single spike to about $58k. That is probably the exercise into 100 shares, but the page does not say so.
   - expected: Either the correct figure or a note that the spike came from exercise into shares.
   - evidence: MAX BP USED $58,354 58% of equity
249. [annoying] futures-trader:turn1 | Trade chart is too zoomed out to see the trade | http://127.0.0.1:8840/r/cfa217793b02 (trade 5 popup)
   - happened: Clicking a trade shows the whole 23-hour day of 5-minute candles. The entry, stop and target lines are squeezed into a few pixels around 09:30, so I can't see how the first minutes played out, which is the only part that matters for this trade.
   - expected: A chart zoomed in on the trade's own window, with the option to zoom out.
   - evidence: Trade 5: short NQZ2026, 16 Sep 2026 ... closed at $29,406.50 at 09:35 by stop
250. [annoying] impatient:turn1 | Out-of-date notice repeats the same sentence and uses engine version numbers | http://127.0.0.1:8840/r/6af032d47cd7
   - happened: Right under the 55.6% headline, a boxed paragraph says the result may be out of date, and says the same thing twice in a row. A trader has no idea what an engine version is.
   - expected: One short line, e.g. 'Calculated with an older version; Run it again', with no repeated sentence and no version numbers.
   - evidence: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."
251. [annoying] impatient:turn1 | Long engine-history paragraph sits between the backtest headline and the key numbers | http://127.0.0.1:8840/r/a3284eff6108
   - happened: A 7-line grey block about engine versions and how old each price was sits between the one-line answer and the win rate / drawdown figures. A skimmer has to get past it to reach the numbers.
   - expected: A one-line warning with a Run it again button, with the details folded away.
   - evidence: "No engine version was recorded with this result: it was calculated before the engine stamped its version on results (engine 7.0.3 or earlier). Its trades do not record how each one was closed..."
252. [annoying] impatient:turn1 | Trade-size histogram reads as 23 losing trades when only 18 lost | http://127.0.0.1:8840/r/a3284eff6108
   - happened: A grey bar labelled 23 sits left of the $0 tick, but the page says 50% of 36 trades made money. The bar's range isn't shown, so it looks like 23 losers.
   - expected: Bars split at $0 (losers red, winners green), or bin ranges shown.
   - evidence: "50.0% of 36 trades made money"; bar labelled 23 between -$582 and $0
253. [annoying] adversary:turn1 | Unknown addresses show a raw developer error page with no way back | http://127.0.0.1:8840/orders and http://127.0.0.1:8840/research/zzzz-not-real
   - happened: Both addresses show the framework's default error page. It talks to a developer and has no navigation back into the app.
   - expected: A Strata 'page not found' page with the normal navigation.
   - evidence: Unexpected Application Error! 404 Not Found  Hey developer ... providing your own ErrorBoundary or errorElement prop on your route.
254. [annoying] statistician:turn2 | The plan lists summary figures that the page never shows | http://127.0.0.1:8840/r/cc28411177c8 (Show the plan part by part)
   - happened: The plan says it calculated the median, standard deviation, minimum, maximum and percentiles. None of them is on the page, so I cannot check the interval by hand.
   - expected: The figures the plan calculated are shown, or the plan does not list them.
   - evidence: 'the average and median ... with its standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles'
255. [annoying] statistician:turn2 | The headline on the five-weekday pages leaves out Friday | http://127.0.0.1:8840/r/b4e0425f1653 , /r/5cefab6d799f , /r/f0ee42fcd1a1
   - happened: The headline names four of the five groups and stops at Thursday. Friday is left out, and Friday had the lowest average and the smallest p.
   - expected: The headline covers all five weekdays, or says that differences between them are small and points to the table.
   - evidence: 'Mondays: an average of +0.06% ... Thursdays: an average of +0.01% (1,715 sessions).'
256. [annoying] futures-trader:turn2 | Day chart covers 23 hours, so a trade decided in 1 minute can't be seen | http://127.0.0.1:8840/r/70d18cac9ede (click 7 Oct 2026 / 8 Oct 2026)
   - happened: The chart runs from 18:00 the evening before to 17:00. Entry, target and stop squeeze into a sliver at 09:30, and the price labels print on top of each other ('$31,250.00' under '$31,233.75' and 'stop'). The table view starts at 18:00 the evening before, about 930 one-minute rows before the 09:30 entry, with no way to jump to it.
   - expected: Zoom to the entry and the minutes until the outcome, with a way to widen it. The table should open at the entry bar.
   - evidence: screenshots 21_oct7.png, 22_oct7_table.png, 23_oct8.png
257. [annoying] futures-trader:turn2 | Method section full of developer jargon | http://127.0.0.1:8840/r/70d18cac9ede ('What exactly was calculated?')
   - happened: The section mixes plain lines with programmer text a trader can't follow.
   - expected: Plain words, or put the technical part behind a 'details' toggle.
   - evidence: Both calculations (numpy and a plain-loop reference with its own clock arithmetic) must agree row for row; ... moving-block bootstrap over trade dates (blocks of 5, 1,000 draws, seed 0) ... counted as both_in_one_bar ... (strata futures import)
258. [annoying] mac-novice:turn2 | Result page jargon a novice can't read | http://127.0.0.1:8840/r/43a244df2939
   - happened: The page uses unexplained terms throughout.
   - expected: Plain labels such as 'Full day' and 'Regular hours'.
   - evidence: "eth", "rth", "No baseline applies to this measure. Each interval comes from resampling whole blocks of trade dates.", "mean share of day volume"
259. [annoying] impatient:turn2 | Session list and day panel show no figures for the session | http://127.0.0.1:8840/r/c0d77bed199d (Which sessions were these? -> 18 Feb 1993)
   - happened: The list shows only Date / Day / Happened. Clicking 18 Feb 1993 opens a panel that says only 'Counted as yes' and 'No one-minute bars are stored for this session.' There is no gap size, open, previous close or close, so the user can't see why the day counted. About the first 23 years of rows have no candles, even though the list header promises them.
   - expected: Gap % and the day's open/close in the list, and the daily numbers in the panel when there are no minute bars.
   - evidence: Choose one to see its one-minute candles. ... No one-minute bars are stored for this session.
260. [annoying] impatient:turn2 | 'Run it' stays greyed out until 'Check what it would calculate' is clicked, with no hint why | http://127.0.0.1:8840/r/c0d77bed199d (Change and run again)
   - happened: After switching Symbol to QQQ, 'Run it' looked disabled and clicking it did nothing (the click timed out after 15 s). The user has to click 'Check what it would calculate' first. Once both were clicked, the new result opened in under 3 s.
   - expected: 'Run it' works right away (doing the check itself), or a short note says to check first.
   - evidence: What changes • Symbol: SPY → QQQ   Check what it would calculate   Run it (grey)
261. [annoying] impatient:turn2 | Change and run again can't change the threshold number | http://127.0.0.1:8840/r/c0d77bed199d
   - happened: Only Symbol, From and To can be changed. Changing 0.5% to 1% needs 'Edit the plan as JSON', which this user doesn't understand, so changing one number means asking the assistant again.
   - expected: The numbers in the conditions (0.5%) can be edited in plain fields.
   - evidence: Symbol / From / To ... Edit the plan as JSON
262. [annoying] options-daytrader:turn2 | Stop exit is described as 'closed at the planned time' and as 'from an earlier trade' in the same panel | http://127.0.0.1:8840/r/fefd04af4946 trade 31 Jan 2024
   - happened: The detail says 'Closed at the planned time, 10:37, at the contract's last trade, which was 2 minutes old'. It was a stop, not a planned time, and the list shows the same exit as 'from an earlier trade'.
   - expected: 'Stopped out at 10:37 (last trade 2 minutes old)'.
   - evidence: "Closed at the planned time, 10:37, at the contract's last trade, which was 2 minutes old."
263. [annoying] options-daytrader:turn2 | Settlement values don't match the close price shown on the same panel | http://127.0.0.1:8840/r/d32f8f0418df trade 10 Oct 2025
   - happened: The 668 put is shown settled at $14.98 and the 663 at $9.98. The SPY chart on the same panel marks the exit as 'out 16:00 $653.11', which would give $14.89 and $9.89. P&L is the same because the width is $5, but the two figures disagree.
   - expected: Settlement values that agree with the close shown, or a note that the official close differs from the last one-minute bar.
   - evidence: "settled at $14.98 at expiration ... settled at $9.98" and chart label "out 16:00 $653.11"
264. [annoying] options-daytrader:turn2 | Sorting the losers by 'After costs' didn't visibly work | http://127.0.0.1:8840/r/d32f8f0418df
   - happened: I clicked 'Lost money' and then the 'After costs' heading. The list text still came back in date order, starting 19 Jan 2024 with a winner. The 'Find a date' box did work.
   - expected: Losers sorted worst first.
   - evidence: text after the clicks still began '19 Jan 2024 ... +$14.16 settled at expiration'
265. [annoying] beginner:turn2 | $100,000 account doesn't match a small trader; drawdown shown as % of $100k | http://127.0.0.1:8840/r/6e758773d266
   - happened: The page measures everything against a $100,000 account. For someone with a few thousand dollars, '-$6,296.87 ... 6.1% of the account' hides that this drawdown would more than wipe them out. The page offers no way to set my own account size.
   - expected: Ask for my account size, or show the drawdown in dollars against typical small accounts.
   - evidence: "The account started at $100,000 and ended at $97,258"; "largest fall from a peak (max drawdown), 6.1% of the account"
266. [annoying] beginner:turn2 | 'Control' page title is jargon, and the page repeats boilerplate telling me to do what it already is | http://127.0.0.1:8840/r/70aff10d9c91
   - happened: The title uses lab-speak. On the every-day comparison page itself, 'What the market did' still advises comparing with the same trade on every session.
   - expected: A plain title like 'Same call, bought every day (to compare with red-open days)' and no circular advice.
   - evidence: "control for the red-open 0DTE call idea: the same call bought at 10:00 every session"; "Comparing it with the same trade made on every session is what separates the rule's signal from the market's drift."
267. [annoying] adversary:turn2 | Internal jargon in the result page footer | http://127.0.0.1:8840/r/0f9ab7145a29
   - happened: The footer talks to a programmer, not a user. 'Plan' and 'conservative convention' are never explained.
   - expected: Plain words, for example: 'Commission is assumed at $2.25 a contract a side; change it in ...'
   - evidence: set costs.commission_per_side to your own ... This result was saved without its plan, so it cannot be changed and run again from here.
268. [annoying] investor:turn3 | The most prominent sentence is statistical jargon about '152-week blocks' | http://127.0.0.1:8840/r/46cafbd8deb6 (also the QQQ page and the group page)
   - happened: Right under the headline number, in the largest body type on the page, is a sentence I cannot make sense of. The same sentence appears again further down.
   - expected: A plain sentence answering the question, e.g. 'SPY ended 23 of 32 full years higher, 9 lower'. Any caveat on sample size should be in plain words and in smaller type.
   - evidence: "No 95% range is given for the share: the outcome spans 253 sessions, so neighbouring sessions share most of it, and the sessions fall in only 11 separate 152-week blocks (at least 12 are needed)."
269. [annoying] investor:turn3 | Years are called 'sessions' all over the page | http://127.0.0.1:8840/r/46cafbd8deb6
   - happened: I asked about calendar years. The page says '23 of 32 sessions' and 'Sessions on which this session's close is above the final close of the previous year, out of the sessions on which the session is in December and the session is the last session of its month.'
   - expected: '23 of 32 years'
   - evidence: "23 of 32 sessions"
270. [annoying] investor:turn3 | Charts that don't fit a once-a-year question: 0/100% year bars and a weekday breakdown | http://127.0.0.1:8840/r/46cafbd8deb6
   - happened: 'Was it the same every year?' shows each year as a 0% or 100% bar, so it hides how much each year moved. 'Was it the same on every day of the week?' splits the result by the weekday Dec 31 fell on. That is meaningless and could mislead. 'How does it compare?' sets the result against 'Every session 71.9%', which I didn't ask about and couldn't interpret.
   - expected: One bar per year showing that year's % change. No weekday chart for a yearly question.
   - evidence: "It ran from 0.0% in 1994 to 100.0% in 1995."; "Mon 50.0%, Tue 80.0%, Wed 80.0%, Thu 75.0%, Fri 71.4%" (16_r1_a.png); "This measure 71.9% / Every session 71.9%"
271. [annoying] futures-trader:turn3 | Thin roll-over days counted as front month | http://127.0.0.1:8840/r/4d6a3cd8dcac (observations table)
   - happened: In the first days the volume is a small fraction of normal front-month NQ, so the December contract wasn't the active one yet. Those days are still in the averages.
   - expected: The study starts once volume has actually rolled, or warns that the first days are thin.
   - evidence: 10 Sep 2026 ny_morning ... volume 6,460; 11 Sep 2026 asia ... 2,270; 14 Sep 2026 ny_morning ... 179,298
272. [annoying] statistician:turn3 | Withheld p-value and its reason appear only in chat | http://127.0.0.1:8840/r/6ad4604ed374
   - happened: The assistant said Strata withheld the comparison p-value because the 5-session outcomes overlap. The page doesn't say a test was withheld or why. The turn-1 page did say so for a small sample.
   - expected: A sentence on the page: no test of the difference, because overlapping outcomes are not independent draws
   - evidence: No 'chance' or 'withheld' sentence anywhere in page text
273. [annoying] statistician:turn3 | Episode count and days-vs-episodes breakdown not shown | http://127.0.0.1:8840/r/96fdc66d7119
   - happened: The 192 episodes vs 343 days figure, which was the point of the question, appears only in chat. The episode rule is buried in plan assumptions in hard-to-parse wording.
   - expected: A plain line such as '343 big down days, 192 episodes; the first day of each episode counted'
   - evidence: 'the lowest of the percent change from the previous close to the close over the 5 sessions up to and including the previous session is more than -2%'
274. [annoying] statistician:turn3 | 'All other days' label is wrong in the episode comparison | http://127.0.0.1:8840/r/96fdc66d7119
   - happened: About 151 big down days that were not episode starts belong to neither group. The comparison group is all days that were not big down days, not 'all other days'.
   - expected: Label it 'days that were not big down days', or say that the later days of each episode are excluded
   - evidence: '[all other days] sessions where the close is less than 2% below the previous close (or above it)'
275. [annoying] statistician:turn3 | Session list has no group column and can't show the episode starts | http://127.0.0.1:8840/r/96fdc66d7119
   - happened: 'Which sessions were these?' lists all 8,520 sessions from 1993 with no group. So I can't inspect the 191 episode starts or how they cluster by year. The By year chart is pooled too.
   - expected: A group column or filter; a By year breakdown per group
   - evidence: '8,520 sessions / Date Day Value / 29 Jan 1993 Fri 2.35%'
276. [annoying] impatient:turn3 | Equity curve I asked for is below the fold | http://127.0.0.1:8840/r/e8e6526364c3
   - happened: The first screen shows the headline, two figures and the costs waterfall. 'How did the account do over time?' starts at the bottom edge, and you have to scroll to see the curve.
   - expected: When the question says 'show me the equity curve', the curve should be the first chart
   - evidence: <scratch>/users_r1/impatient/20_spread.png
277. [annoying] impatient:turn3 | Unlabelled grey bar at $0 in the trade histogram | http://127.0.0.1:8840/r/e8e6526364c3
   - happened: A grey bar of roughly 60 trades sits next to $0, between the red and green bars, and nothing says what range it covers or why it's grey.
   - expected: A label or legend for the grey bar
   - evidence: <scratch>/users_r1/impatient/22_spread_more.png
278. [annoying] mac-novice:turn3 | The 'What exactly was calculated?' sentence is garbled and full of programmer terms | http://127.0.0.1:8840/r/2a5e419bd784
   - happened: It reads: 'every trade date, on the trade dates when the full electronic session ... moved >= 0.25 points: what the full electronic session ... did, beside every date with both windows. A price path, no costs; a bar that reaches both levels is counted apart, with bounds.' The list below adds 'numpy', 'moving-block bootstrap', 'seed 0', '[start, end)' and 'studies.py'.
   - expected: One plain sentence: 'Counted the days ES closed at least one tick above its open, 18:00 to 17:00 New York time.'
   - evidence: beside every date with both windows
279. [annoying] quant:turn3 | Stopped trades labelled 'at the planned time' | http://127.0.0.1:8840/r/3b9f44c8130f (How were the trades closed?)
   - happened: 'Of 622 trades: 112 at the planned time, 48 from an earlier trade and 462 settled at expiration.' The 160 stop-outs are never called stops in the summary. A stop has no planned time.
   - expected: '160 stopped (112 filled in the minute, 48 from an older print), 462 settled'
   - evidence: 
280. [annoying] quant:turn3 | Price minute table can't be scrolled | http://127.0.0.1:8840/r/3b9f44c8130f (trade drawer, 'Show as table' for a contract)
   - happened: The table opens as a box showing 10 rows (09:30-09:39). Keyboard paging did nothing, so I could not read the 589 call's prices at 13:38-13:54 to check the stop.
   - expected: A table I can page through, or one that jumps to the minutes around entry and exit
   - evidence: 
281. [annoying] quant:turn3 | Audit sentence leads with 'all 622' but checked prices on only 200 | http://127.0.0.1:8840/r/3b9f44c8130f (Checked: line)
   - happened: 'an independent audit checked all 622 trades against the plan (the stored option prices were read for 200 of them)'. Prices were checked on 200 trades only.
   - expected: Say plainly that prices were checked on 200 of 622 trades, and which 200 (random? the worst?)
   - evidence: 
282. [annoying] quant:turn3 | Delta model not stated | http://127.0.0.1:8840/r/3b9f44c8130f (trade drawer, 'Its delta at entry was -0.11')
   - happened: Strata computes the deltas used to pick strikes but never says how (which IV, time to expiry, rate), so the 10-delta choice can't be checked.
   - expected: The delta method stated in the plan's conventions
   - evidence: 
283. [annoying] impatient:turn4 | 'Compare with...' drops me into a crowded Library instead of comparing | http://127.0.0.1:8840/r/4b59520da8cb -> /library
   - happened: The link opens the Library (419 entries) with other results on top. I had to search '3pm', tick two boxes and press Compare. That is four steps, even though the app already knows which run this one was compared with.
   - expected: One click opens /compare with the earlier run it was made from already selected.
   - evidence: 'Compare with... tick this and the other backtests in the library, then choose Compare.' (29_2pm_end.png, 31_library.png)
284. [annoying] futures-trader:turn4 | 'Best while open' looks bigger than a target win on a stopped-out trade | http://127.0.0.1:8840/r/7933cbc7a42e trade 16 (1 Oct 2026, short)
   - happened: Trade 16 was closed by its stop, yet its best while open was +$946.80, more than the +$945.60 every target winner pays. It reads as if price passed the target and the trade still lost. Nothing on the page explains how the figure is worked out.
   - expected: Best/worst on the same cost basis as the exit, or measured in points.
   - evidence: 16  1 Oct 2026 ... -$500.40 ... +$946.80 / -$500.40 ... stop
285. [annoying] futures-trader:turn4 | Trade times not shown in the user's own (Pacific) time | http://127.0.0.1:8840/r/7933cbc7a42e
   - happened: The rule was written in Pacific time (6:30-6:45, out at 1 pm), and the page title repeats that. But the trade table and the popups show only Chicago and New York times.
   - expected: Pacific times, or times in the zone the question was asked in.
   - evidence: Entry (Chicago · New York) ... times in New York.
286. [annoying] futures-trader:turn4 | Trade chart shows the whole 23-hour day; the opening range is never drawn | http://127.0.0.1:8840/r/7933cbc7a42e trade popups (screenshots 41, 42)
   - happened: The trades last 1-6 minutes, but the popup chart runs 18:00 to 17:00. The entry, stop, target and exit lines sit squashed together and the axis labels overlap. The 6:30-6:45 range high and low that triggered the entry appear nowhere, so I can't check the trigger.
   - expected: A chart zoomed to the range and the trade, with the range high and low drawn.
   - evidence: $30,760.50 / $30,760.25 / $30,740.25 / $30,700.25 stacked labels; '1-minute bars of trade date 1 Oct 2026 (18:00 New York the evening before to 17:00)'
287. [annoying] futures-trader:turn4 | Result cannot be changed and run again | http://127.0.0.1:8840/r/7933cbc7a42e (bottom)
   - happened: I wanted to try 13 micros or a different stop myself, but the page offers no way to change and rerun the result.
   - expected: A way to change size, stop or target and run it again from the page.
   - evidence: This result was saved without its plan, so it cannot be changed and run again from here.
288. [annoying] futures-trader:turn4 | 11-micro result carries the 12-micro request title | http://127.0.0.1:8840/r/038d4bfeabdd
   - happened: The 11-contract run's title is word for word the same as the 12-contract run's, including '(12 or 13 micros)'. The only difference is in the small print.
   - expected: A title that says 11 contracts, Strata-sized to $500.
   - evidence: about $500 risk per trade (12 or 13 micros) ... trades held 11 contracts.
289. [annoying] options-daytrader:turn3 | Trade detail says 'planned time' and 'stop' for the same exit | http://127.0.0.1:8840/r/ae700de28a4e trade 26 Jan 2024
   - happened: The detail panel says the trade closed at the planned time and also that the stop closed it, in back-to-back sentences.
   - expected: 'Stopped out at 10:04 ...'
   - evidence: 'Closed at the planned time, 10:04, at the contract's last trade, which was 2 minutes old. It was closed by the plan's stop'
290. [annoying] options-daytrader:turn3 | Worthless long leg sold for $0.00 and still charged commission | http://127.0.0.1:8840/r/ae700de28a4e trade 26 Jan 2024
   - happened: The penny of slippage turned a 1-cent long put into a sale at $0.00, and it still paid $0.65 commission plus slippage. A trader leaves a worthless wing to expire.
   - expected: Leave a 1-cent wing to expire, or at least say plainly that it was closed for nothing.
   - evidence: 'bought 1 SPY 479 put expiring the same day at $0.02, sold at $0.00'
291. [annoying] options-daytrader:turn3 | Result pages don't say which version they are | http://127.0.0.1:8840/r/ae700de28a4e, /r/9fe273db163f, /r/3bfe38ecd8af, /r/95c1862bad42
   - happened: All four pages open with the same request text and a headline. Only the 'One setting of the rule' paragraph far down the page says which target and stop this page used.
   - expected: A label at the top, such as 'A: 50% target / 2x stop'.
   - evidence: Every page starts 'Rerun both versions with slippage of $0.01 per leg on every fill...'
292. [annoying] prop-trader:turn3 | The SPY result page uses a $100,000 account | http://127.0.0.1:8840/r/687c4d6f2565
   - happened: The headline names my $50k rules, but the account section says 'The account started at $100,000 and ended at $92,311' and the drawdown is shown as '9.7% of the account'.
   - expected: A $50,000 starting balance, or a note that the backtest itself uses a different notional account.
   - evidence: 'The account started at $100,000 and ended at $92,311, down $7,689.20.'
293. [annoying] beginner:turn3 | Several pages share one title; the variable that differs is hidden | http://127.0.0.1:8840/r/49bd3e931cbf, /r/578db60825c5, /r/fce55d956d38, /r/dda4aac22757; and /r/55465c702795, /r/6fff05f
   - happened: The four target/stop runs are all titled with my sentence, and the cost setting appears near the top only on the no-cost one. The three 'april 2025 day' pages also share one title. On the 'without that day' pages, the removed date shows up only inside the collapsed 'Show the plan part by part' at the bottom, worded 'it is not the case that the session is dated 2025-04-09'.
   - expected: A title or first line that says what this run changes, for example '3% slippage' or 'without 9 Apr 2025'.
   - evidence: Title 'i usually sell if its up like 50% and bail if its down half. can you test that way? and my account is like $3k...' on all four pages
294. [annoying] beginner:turn3 | The page still leaves 'can't tell' next to 'lost 94% of the account' | http://127.0.0.1:8840/r/49bd3e931cbf
   - happened: The answer explains it well ('none of these losses is proven to be more than chance ... the strategy never reliably made money'). The page alone only says 'it includes zero, so the test cannot tell a gain from a loss' and 'about 13 times in 100 by chance', right after showing the account down to $166.62.
   - expected: One plain sentence on the page that puts the two together.
   - evidence: 'The 95% range for the average trade is -$23.40 to $3.02; it includes zero, so the test cannot tell a gain from a loss.'
295. [annoying] options-daytrader:turn4 | 'Change and run again' cannot change target, stop, slippage or strike without JSON | http://127.0.0.1:8840/r/ae700de28a4e (36_A2_change.png)
   - happened: Only Symbol, From, To and 'Edit the plan as JSON' are offered, so every variation means asking the assistant.
   - expected: Fields for the exits, costs and strike choice.
   - evidence: Symbol / From / To / "Edit the plan as JSON"
296. [annoying] statistician:turn4 | Check detail names engine 7.1.0, page footer names engine 7.2.0 | http://127.0.0.1:8840/r/4437cc4c85e9
   - happened: Inside the check detail it says the records come from engine 7.1.0, while the footer says the result was made with engine 7.2.0.
   - expected: One consistent engine version, or an explanation.
   - evidence: "71 records of engine 7.1.0 carry their exit kind" vs "Made 11 Dec 2026, 06:01, engine 7.2.0."
297. [annoying] quant:turn4 | A lookup with no trades is shown as 'withheld: a check failed', with a raw JSON dump | http://127.0.0.1:8840/r/6997bf7d3490
   - happened: The assistant said this run produced no trades. The page headline says a check failed and gives no reason in words. 'Not confirmed' opens JSON with text addressed to a program.
   - expected: 'No trades: the 575 put had no trade in the five minutes before any entry'.
   - evidence: "Withheld: a check of this backtest failed, so no figure is given." / "what_this_is": "Values of a result that failed its checks. They are not an answer: do not report them
298. [annoying] quant:turn4 | Entry minutes on one day are called 'sessions'; the 'setting' lists 4 of 14 entry times | http://127.0.0.1:8840/r/a3730636690f
   - happened: 14 entry times on one day are reported as '14 sessions ... 8 sessions were skipped'. 'One setting of the rule' lists only 13:46 to 13:49, but the plan has 14 entries running to 13:59.
   - expected: '14 entries on 1 session', and the full list of entry times or a range.
   - evidence: "14 sessions met the conditions and 6 trades came of them" / "This is the result of one setting: enter at 13:46 ...; enter at 13:49 New York time."
299. [annoying] beginner:turn4 | Study page says 'no conditions' although it compares groups; the sessions table doesn't say which group each day is in | http://127.0.0.1:8840/r/b8153d8c724d and /r/08060867dbce
   - happened: 'What was left out?' says the study had no conditions, but the whole page compares red open with not a red open. The list of 728 sessions has a Value column and no group column, so I can't check a single red-open day. The 2016 page says 'Every session in the period could be judged' and then '1 session that met the conditions has no value'.
   - expected: A group column in the sessions table, and wording that matches what was calculated.
   - evidence: "The study had no conditions: every session that could be judged was counted."
300. [annoying] beginner:turn4 | The calls-vs-puts comparison exists only in the chat | http://127.0.0.1:8840/r/36b2ca04ad3f, /r/7e3ae2f7bbe4
   - happened: The answer's paired figures ('calls made $2.29 a day less ... range -$60.77 to +$56.19'; 'On the 141 days both traded, the calls lost $944.40') have no result page. Neither put page mentions calls.
   - expected: A comparison page linked from the answer, or a comparison section on the put pages.
   - evidence: Neither put page contains the word 'call' in its analysis.
301. [annoying] beginner:turn4 | Answer page titles repeat the user's chat sentence and don't say what was tested | /r/b8153d8c724d vs /r/08060867dbce; /r/36b2ca04ad3f vs /r/7e3ae2f7bbe4
   - happened: Both study pages share one title and so do both put pages. 'would buying puts on those mornings have been better than calls?' means nothing out of context ('those mornings'). The exit rule, account size and period are not in either title.
   - expected: Titles like 'Puts at 10:00 on red-open days, +50%/-50% exits, $3,000 account, 2024-2026'.
   - evidence: "would buying puts on those mornings have been better than calls?" on both put pages
302. [annoying] beginner:turn4 | The 'before costs' vs 'no costs' difference is explained only in chat | http://127.0.0.1:8840/r/49bd3e931cbf (from turn 3) and /r/7e3ae2f7bbe4
   - happened: The chat explained it well (different trade days, triggers moved by slippage), but the pages still say 'positive before costs, negative after' with no warning. The only hint is a half-sentence that 'other fill prices would change when those are reached'.
   - expected: On target/stop pages: 'Before costs here is not the same as a run with no costs; slippage changes when the target and stop are hit.'
   - evidence: "The plan closes positions at a profit target or a stop, and other fill prices would change when those are reached."
303. [annoying] prop-trader:turn4 | SPY result page uses a $100,000 account; the ES pages use $50,000 | http://127.0.0.1:8840/r/e4f697257a4f
   - happened: "The account started at $100,000 and ended at $61,554" and "-$48,640 largest fall from a peak (max drawdown), 47.0% of the account". My account is $50K, and the ES pages say "From $50,000.00". On my account this drawdown would be 97%.
   - expected: The account size I am asking about, or a clear note that this page assumes a different one.
   - evidence: 27_spy5.png
304. [cosmetic] statistician:turn1 | Rounded difference reads as an arithmetic error | http://127.0.0.1:8840/r/09541381a8ba
   - happened: The page says 79.0% minus 40.9% is 38.0 points, which a reader computes as 38.1. The next sentence then gives a different difference against another baseline.
   - expected: Differences that are consistent with the rounded figures shown.
   - evidence: it was 79.0% of 8,520: 38.0 points higher ... the difference of 38.1 points
305. [cosmetic] statistician:turn1 | Out-of-date notice repeats the same sentence | http://127.0.0.1:8840/r/09541381a8ba
   - happened: The out-of-date box says the same thing twice in a row.
   - expected: Say it once.
   - evidence: It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0.
306. [cosmetic] futures-trader:turn1 | Money is written two different ways on the same page | http://127.0.0.1:8840/r/cfa217793b02
   - happened: The headline writes the minus sign after the dollar sign; the tables below write it before.
   - expected: One format throughout, for example -$8,952.
   - evidence: "net $-8,952" in the headline vs "-$8,952.00" in the table
307. [cosmetic] futures-trader:turn2 | NQ prices shown with dollar signs in the day popup | http://127.0.0.1:8840/r/70d18cac9ede (day popup chart axis and table)
   - happened: Index-point prices are written as dollars ('$31,550.00', Open '$31,510.00'). The main observations table on the same page gets it right (29,377, no $).
   - expected: Points, no $ sign, as in the main table.
   - evidence: $31,510.00  $31,514.75  $31,496.00  $31,501.50
308. [cosmetic] futures-trader:turn2 | Left-out count reads like a list number, and today's missing bar isn't explained | http://127.0.0.1:8840/r/70d18cac9ede ('What was left out, and why?')
   - happened: The leading '1:' looks like a list number, not a count. 11 Dec is today, and the page doesn't say why its 06:30 bar is missing.
   - expected: '1 day left out: 11 Dec 2026 (today) has no bar at 06:30 Pacific yet' or similar.
   - evidence: 1: no bar near the moment asked. For example 11 Dec 2026.
309. [cosmetic] futures-trader:turn2 | Two days with the same opening price made me doubt the data | http://127.0.0.1:8840/r/70d18cac9ede (observations table)
   - happened: 7 Oct and 8 Oct both have an entry of exactly 31,233.75. The day charts look consistent with this, so it's probably a coincidence. Checking it meant scrolling through hundreds of one-minute rows.
   - expected: A quick way to see the entry bar itself (its open, high, low and close) from the row.
   - evidence: 7 Oct 2026 09:30 long 31,233.75 ... 8 Oct 2026 09:30 long 31,233.75
310. [cosmetic] mac-novice:turn2 | Same date listed as both 'cut short' and 'no bars' | http://127.0.0.1:8840/r/43a244df2939
   - happened: Under 'What was left out', 11 Dec 2026 appears in both reasons.
   - expected: Each date is given one reason, or the page explains that the two windows (full day and regular hours) differ.
   - evidence: "5: the window was cut short ... For example 26 Nov 2026, 27 Nov 2026, 11 Dec 2026. 1: the window had no bars. For example 11 Dec 2026."
311. [cosmetic] impatient:turn2 | Grammar slip in 'What was left out?' | http://127.0.0.1:8840/r/c0d77bed199d
   - happened: A singular subject takes a plural verb, and the page doesn't say which session was left out.
   - expected: '1 session ... could not be judged and is left out (date).'
   - evidence: 1 session of the 8,525 in the period could not be judged and are left out.
312. [cosmetic] impatient:turn2 | Rerun page title is the old SPY question with the change tacked on | http://127.0.0.1:8840/r/636bad1fde1d
   - happened: The QQQ result is headed by the original SPY question, with the change added as a parenthetical at the end.
   - expected: A heading that reads as QQQ.
   - evidence: how often does SPY gap up more than half a percent ... (changed: symbol: SPY → QQQ)
313. [cosmetic] impatient:turn2 | Full-page screenshot captured only the first screen | http://127.0.0.1:8840/r/c0d77bed199d
   - happened: A full-page screenshot came out identical to the visible viewport, so I scrolled with PageDown to see the rest. This is a limit of how I captured the page; it is not something the person would see.
   - expected: 
   - evidence: 10_gap_result_full.png identical to 10_gap_result.png
314. [cosmetic] options-daytrader:turn2 | Chart labels overlap on the trade detail | http://127.0.0.1:8840/r/fefd04af4946 trade 31 Jan 2024
   - happened: The entry and exit price labels on the SPY candle chart print over each other and can't be read.
   - expected: 
   - evidence: 13_A_trade_0131.png: 'in 10:00 $487.76 $486.56' run together
315. [cosmetic] options-daytrader:turn2 | Jargon and grammar slips on result pages | http://127.0.0.1:8840/r/d32f8f0418df
   - happened: A link reads 'Show the 687 trades closed settled at expiration'. The footer says 'Claude Code, through the MCP server ... engine 7.2.0'. Strategy labels on the comparison page ('sell a put and buy a put every session') leave out 10 delta and $5 wide.
   - expected: 
   - evidence: "Show the 687 trades closed settled at expiration"; "Claude Code, through the MCP server. Made 11 Dec 2026, 05:50, engine 7.2.0."
316. [cosmetic] beginner:turn2 | Option prices shown to 4 decimals, inconsistent rounding | http://127.0.0.1:8840/r/6e758773d266 (Every trade) and http://127.0.0.1:8840/r/70aff10d9c91
   - happened: Fill prices show odd decimals that don't look like real option quotes. Some totals drop the cents while others on the same site keep them.
   - expected: Prices shown in cents (with the slippage explained separately) and consistent rounding.
   - evidence: "$1.0609", "$0.0097", "$2.134", "$6.8907 a share"; on /r/70aff10d9c91 "-$11,876" and "After costs -$11,576"
317. [cosmetic] beginner:turn2 | Internal code word shown to the user | http://127.0.0.1:8840/r/6e758773d266 (What was skipped?)
   - happened: The skipped-days explanation shows a setting name from the code.
   - expected: Plain words, e.g. 'on half-days the 15:55 exit doesn't exist, so those days were skipped'.
   - evidence: "the plan's early-close policy is \"keep_times\", the default"
318. [cosmetic] adversary:turn2 | Trade table's last column is clipped | http://127.0.0.1:8840/r/0f9ab7145a29 (Lost money tab)
   - happened: The right-hand column is cut off at the page edge, so the header and its values are truncated.
   - expected: The whole column visible, or a visible horizontal scroll.
   - evidence: users_r1/adversary/34_r5_lost.png: header 'Best / worst wh', values '+$537.75 / -$'
319. [cosmetic] adversary:turn2 | Minus sign written two different ways | http://127.0.0.1:8840/r/21f9c6a84fb1
   - happened: The headline puts the minus sign after the dollar sign; the table puts it before.
   - expected: One format, -$3,720.
   - evidence: net $-3,720 ... After costs -$3,719.50
320. [cosmetic] investor:turn3 | Three different counts for the same thing (27 / 26 / 20 of 26) | http://127.0.0.1:8840/r/796180a626bf
   - happened: The page says '27 sessions meet the conditions', '26 sessions' counted and '20 of 26'. Why one was dropped is explained only in small print further down.
   - expected: One count, with the first partial year (1999) named as left out in the same place.
   - evidence: "QQQ. 27 sessions meet the conditions." / "On 1 session that met the conditions the outcome could not be determined"
321. [cosmetic] futures-trader:turn3 | Code-style names and file names on the page | http://127.0.0.1:8840/r/4d6a3cd8dcac
   - happened: The headline and the window column use code-style names. The calculation section names program files.
   - expected: 'New York morning' and similar names throughout, and no file names.
   - evidence: ny_morning, ny_afternoon, asia; 'Confirmed: studies.py (numpy over the frame) and studies_ref.py (plain loops...)'
322. [cosmetic] futures-trader:turn3 | Wide table cut off on the right | http://127.0.0.1:8840/r/4d6a3cd8dcac (What did the measure find?)
   - happened: The table has 14 columns and the right side is cut off at normal window width.
   - expected: The important columns (range) first, or a table that fits the window.
   - evidence: median up p
323. [cosmetic] statistician:turn3 | Statistics in the plan are computed but never displayed | http://127.0.0.1:8840/r/96fdc66d7119
   - happened: The plan lists median, standard deviation, percentiles and the share above/below zero. None of them appear on the page. The SD is needed to check any interval by hand.
   - expected: Show these per group
   - evidence: 'with its standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles'
324. [cosmetic] impatient:turn3 | Stray '16 Oct' x-axis label on the equity chart | http://127.0.0.1:8840/r/e8e6526364c3
   - happened: The axis reads 'Feb 2024, May 2024, Aug 2024, 16 Oct, 2025, Apr 2025...'. It's the same bug as on the first backtest page.
   - expected: Evenly spaced month labels
   - evidence: <scratch>/users_r1/impatient/21_spread_curve.png
325. [cosmetic] impatient:turn3 | Developer wording in the page footer | http://127.0.0.1:8840/r/e8e6526364c3
   - happened: The source line is written for developers, not traders.
   - expected: Something like 'Asked in Strata, 11 Dec 2026'
   - evidence: Claude Code, through the MCP server. Made 11 Dec 2026, 05:57, engine 7.2.0.
326. [cosmetic] quant:turn3 | Boilerplate warning names a profit target the plan doesn't have | http://127.0.0.1:8840/r/3b9f44c8130f (What to be careful about)
   - happened: 'The plan closes positions at a profit target or a stop' - my plan has no profit target.
   - expected: Text that fits the plan
   - evidence: 
327. [cosmetic] quant:turn3 | 'Market drift' note doesn't apply to a delta-neutral condor | http://127.0.0.1:8840/r/3b9f44c8130f (What the market did)
   - happened: 'SPY rose 47.6% over the tested period. It rose during 321 of 622 holding periods' - this doesn't matter for an iron condor. The relevant figure would be realised move against the credit or implied move.
   - expected: A comparison that fits the strategy
   - evidence: 
328. [cosmetic] impatient:turn4 | Chart small defects repeat on every backtest page | http://127.0.0.1:8840/r/4b59520da8cb
   - happened: A stray '16 Oct' label appears on the x-axis between 'Aug 2024' and '2025'. The trade histogram has a tall grey bar at $0 with no label saying what it is.
   - expected: Regular axis ticks. Bar colours explained.
   - evidence: x-axis 'Aug 2024  16 Oct  2025' (28_2pm_curve.png)
329. [cosmetic] futures-trader:turn4 | NQ prices shown with dollar signs | http://127.0.0.1:8840/r/7933cbc7a42e
   - happened: Index-point prices are formatted as dollars in the table, the popups and the chart axes.
   - expected: Prices in points (29,477.25).
   - evidence: $29,477.25 → $29,457.00
330. [cosmetic] futures-trader:turn4 | Headline formatting and grammar | http://127.0.0.1:8840/r/7933cbc7a42e
   - happened: The headline puts the minus sign after the dollar sign ('$-3,606'), while the rest of the page writes '-$3,606.00'. It has a grammar error ('the 1 ambiguous bars') and three sets of brackets in one sentence. Average win/loss and drawdown are left out of it.
   - expected: Consistent '-$3,606', and the figures that were asked for, in plain sentences.
   - evidence: net $-3,606 (95% interval $-15,174 to $9,853) ... (with the 1 ambiguous bars taken the other way: net $-2,160)
331. [cosmetic] futures-trader:turn4 | Session table pointless for a single-session rule; developer wording remains | http://127.0.0.1:8840/r/7933cbc7a42e
   - happened: The session table has one row ('New York morning 65'). 'What exactly was calculated' still contains configuration and statistics jargon, and the CNBC and delay notes repeat across sections.
   - expected: Hide the session table when there is only one session; plain words only.
   - evidence: set costs.commission_per_side to your own; moving-block bootstrap ... seed 0; prices to 1e-9
332. [cosmetic] options-daytrader:turn3 | Odd 'worst 5% of trades account for 100.0%' on D | http://127.0.0.1:8840/r/95c1862bad42
   - happened: D has only 32 losing trades, so 'the worst 5% of trades (35 trades) account for 100.0%' is true by definition and tells me nothing.
   - expected: 
   - evidence: 'the worst 5% of trades (35 trades) account for 100.0%; the worst 10% of trades (69 trades) account for 100.0%'
333. [cosmetic] beginner:turn3 | Trade drawer doesn't scroll with the keyboard | http://127.0.0.1:8840/r/49bd3e931cbf trade drawer
   - happened: PageDown and Space didn't scroll the drawer, so 'How it was closed' and 'The numbers' sat below the fold. I needed a tall window to read them.
   - expected: Keyboard scrolling works in the drawer.
   - evidence: users_r1/beginner/t3_49_trade5.png identical to t3_49_trade2.png after pressing Space
334. [cosmetic] statistician:turn4 | Overlap correction on backtest intervals is not named | http://127.0.0.1:8840/r/e8a040f51596
   - happened: The page says the range allows for overlapping positions but does not say how. With one trade per session, 'treat each session's trades as one draw' changes nothing, so the adjustment must be something else.
   - expected: The method named (for example a cluster or HAC standard error, with its lag or cluster definition).
   - evidence: "treat each session's trades as one draw and allow for positions that overlap"
335. [cosmetic] quant:turn4 | Account chart y-axis repeats '$100K' | http://127.0.0.1:8840/r/a3730636690f
   - happened: The axis labels read $100K, $100K, $100K for a $9 move.
   - expected: Labels precise enough to tell apart, or a dollar change axis.
   - evidence: t10_b.png
336. [cosmetic] beginner:turn4 | Jargon and 4-decimal prices are still there | /r/36b2ca04ad3f, /r/7e3ae2f7bbe4
   - happened: Option prices like '$0.8343' and '$0.0097', the code word 'keep_times', and boilerplate about comparing with every session appear on pages where nobody ran that comparison.
   - expected: Prices in cents, plain wording, and no generic advice the page doesn't act on.
   - evidence: "the plan's early-close policy is \"keep_times\", the default"
337. [cosmetic] prop-trader:turn4 | 66 trades vs 67 trade dates, and 'conservative convention' | http://127.0.0.1:8840/r/c3808c2bee4e
   - happened: "66 trades ... the account ended at $52,240.50 after 67 trade dates (the conservative convention)". The two counts disagree and the term is never explained.
   - expected: Counts that agree, in plain language.
   - evidence: 

## settings and data pages

338. [serious] options-daytrader:turn1 | Only shown on the Data page: there is no intraday bid/ask, so 0DTE slippage is a guess | http://127.0.0.1:8840/data
   - happened: The Readiness table says 'Intraday options backtests on bid/ask quotes: no, 0' and 'Intraday options backtests on trade prices ... No bid/ask: the spread is not known.' That is the most important fact for anyone testing 0DTE spreads. It does not appear on the home page or next to the cost figures on the result page.
   - expected: That fact stated on the result page next to the costs, and on the home page's options example.
   - evidence: Intraday entries and exits priced on observed trade prints. No bid/ask: the spread is not known.
339. [annoying] quant:turn1 | Unexplained 'simulated' symbols in the status bar | http://127.0.0.1:8840/data
   - happened: Footer shows "real market data: IWM · QQQ · SPY" next to "3 simulated sandbox symbols". Nothing says which symbols are simulated or whether any result uses them.
   - expected: A clear statement of which data is synthetic, or no simulated data in a research tool.
   - evidence: 
340. [annoying] quant:turn1 | Key 0DTE limitation buried on the Data page | http://127.0.0.1:8840/data
   - happened: Only the Data page says "Intraday options backtests on trade prices ... No bid/ask: the spread is not known" and bid/ask quotes "no". The home page just says "real option trades since 2024" and invites "Backtest buying a 0DTE SPY call".
   - expected: The home page example should warn that 0DTE fills use trade prints with no known spread.
   - evidence: 
341. [annoying] investor:turn1 | Data page shows a red BLOCKED alarm and provider sign-up steps to every user | http://127.0.0.1:8840/data
   - happened: A large red box saying "Alpaca: BLOCKED, no credentials" and a long Databento sign-up guide ("$125 of free credit", "cbbo-1m", "OPRA") sit right below the coverage table. To someone who only wants daily index prices, it looks like something is broken.
   - expected: Optional option-data sources should be shown as optional extras, not as a red error.
   - evidence: Alpaca: BLOCKED, no credentials ... BLOCKED: no Alpaca key is stored, so nothing about this account can be established.
342. [annoying] investor:turn1 | Going to Data or Tools pages switches to a different-looking app | http://127.0.0.1:8840/data, http://127.0.0.1:8840/encyclopedia
   - happened: The calm top-bar layout of Ask/Library becomes a dark sidebar dashboard full of entries like "Strategy IDE", "Forward validation" and "Experiment registry", plus a footer with "3 simulated sandbox symbols" and a bell showing "19". The top "Tools" item is a 20-entry dropdown.
   - expected: One consistent layout, and no unexplained counters or labels.
   - evidence: 3 simulated sandbox symbols · 19 · ⌘K commands
343. [annoying] mac-novice:turn1 | Data and Settings switch to a completely different-looking app and drop the top bar | http://127.0.0.1:8841/data and /settings
   - happened: Clicking Data in the top bar replaced the top bar with a sidebar showing cryptic codes (gv, gu, gc, ga...), a Simple/Advanced switch, and a status strip ('3 simulated sandbox symbols', a bell with 19). It felt like I had left the app.
   - expected: The same top bar and look throughout the app.
   - evidence: screenshots 18_data.png, 19_settings.png; sidebar text "What the lab tried gv / Futures gu / Account rules gc"
344. [annoying] mac-novice:turn1 | Data page has an alarming red 'BLOCKED' box and terminal commands, and doesn't show the futures I just loaded | http://127.0.0.1:8841/data
   - happened: The readiness table covers only IWM, QQQ and SPY. Neither the loaded futures sample nor my file appears. A red box says I'm blocked and points me to API keys and terminal commands.
   - expected: A calm note that this is optional, written for a beginner, plus futures and imported files listed with the rest of the data.
   - evidence: "Alpaca: BLOCKED, no credentials" ... "(or `strata access alpaca` in a terminal)"; header "/private/tmp/claude-501/.../users-fresh · market 2.4 GB · results 242.6 MB"
345. [cosmetic] quant:turn1 | Two different navigation layouts | http://127.0.0.1:8840/data
   - happened: Home, Library and Discover use a top bar (Ask, Library, Tools, Data, Settings). Data switches to a left sidebar with shortcut codes ("gv", "gu", "gd"). On /discover the top bar highlights "Tools", not anything to do with the lab.
   - expected: One consistent navigation.
   - evidence: 
346. [cosmetic] options-daytrader:turn1 | Data page looks like a different app and shows a computer folder path | http://127.0.0.1:8840/data
   - happened: Home and Library have a top menu bar. Data, Backtests and result pages switch to a left sidebar with keyboard codes (gv, gu, gc...). The Data header shows '/private/tmp/claude-501/s/.../sandbox/users'. The Tools menu lists about 25 items with no entry like 'test an options spread'.
   - expected: One consistent navigation and no file paths in the header.
   - evidence: Data <scratch>/sandbox/users · market 2.4 GB
347. [cosmetic] mac-novice:turn1 | Settings page is a wall of technical options; 'Save changes' looks active with nothing changed | http://127.0.0.1:8841/settings
   - happened: Options such as 'Context asked of a local model (tokens)', 'Ollama URL' and 'Retries on a transient error' are all shown at once in 'Simple' mode. The amber Save button is lit before I've changed anything.
   - expected: Simple mode should show only what a beginner needs. Save should stay greyed out until something has changed.
   - evidence: "CONTEXT ASKED OF A LOCAL MODEL (TOKENS)", "RETRIES ON A TRANSIENT ERROR" (screenshot 19_settings.png)
348. [cosmetic] prop-trader:turn2 | Navigation changes from a top bar to a 13-item sidebar between pages | http://127.0.0.1:8840/data, /builder
   - happened: Home, Futures and Account have a top menu (Ask, Library, Tools, Data, Settings). Clicking Data switches to a left sidebar with 'Strategy IDE', 'Experiment registry', 'Forward validation'. It felt like a different program. The Data page also shows a scratch folder path and has nothing about ES futures data.
   - expected: One consistent navigation, and the Data page saying how to get longer ES history.
   - evidence: <scratch>/users_r1/prop-trader/10_data.png
349. [cosmetic] adversary:turn3 | Data page leaks a machine folder path and changes the navigation | http://127.0.0.1:8840/data
   - happened: The page header shows an internal folder path. This page also switches to a different sidebar (Strategy IDE, Visual builder, Experiment registry) while other pages use the simple top bar.
   - expected: Consistent navigation and no internal paths.
   - evidence: "/private/tmp/claude-501/.../sandbox/users · market 2.4 GB · results 242.6 MB"
350. [cosmetic] adversary:turn4 | Settings: 'not set' next to 'a key was saved'; button names don't match instructions | http://127.0.0.1:8840/settings
   - happened: Each key field reads 'not set' with 'A key was saved' right under it. The instructions say 'press Save and test', but the button is 'Test connection'. The page also shows the terminal command 'strata eval-nl' and test-looking usage rows (gemini:gemini-x, openai:gpt-x, openrouter:x/y with 143 calls and 0 tokens).
   - expected: Consistent wording, and no leftover test rows or terminal commands.
   - evidence: 51_settings_alpaca.png