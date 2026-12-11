# Prop trader (50K eval) - notes

## Turn 1: first look (http://127.0.0.1:8840)

Home page (01_home.png)
- Good: the "What can I ask?" list has an example that is almost exactly my situation ("Buy ES at 09:30 ... $50,000 account with a $3,000 target and a $2,000 trailing drawdown") plus a link "Account rules page". Found my way in under a minute.
- The offline message says "STRATA_OFFLINE is set" and "Start Strata without STRATA_OFFLINE": that is programmer talk; I would not know what to do with it. (Test copy has the assistant off deliberately, but the wording itself is the problem.)
- "Recent research" titles like "8b_es_risk", "2b_london_1to2", "1_random_0630" mean nothing to me.
- An "out of date" note repeats itself: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." and then talks about "baseline", "z-test", "resampled blocks".
- Home page says only "a short recent sample of NQ, ES, RTY and YM futures". I trade ES, so this matters a lot and I can't see how short until I run something.

Account rules page (/account; 02, 03)
- Good: the heading "Would this strategy have survived my account's rules?" is exactly my question, and the intro explains it starts an account on every trading day. Honest that no firm's rules are built in and that trading hours / flat-by time can't be simulated.
- The "Stored backtest" list is a wall of ~35 entries: cryptic codes ("8b_es_risk · ES") and long near-duplicates ("Strategy E's sessions: Strategy D (reverse), gross · SPY"). Nothing tells me what "8b_es_risk" trades (entry/stop/target) unless I open its page. No way to describe MY strategy here; it has to exist as a backtest first, and the page doesn't say how to make one.
- The "Start from" example was already filled with 50K / 3000 / 2000 trailing EOD / 5 min days. I only had to add the $1,000 daily loss limit. A new field appeared: "When the daily limit is reached: The open trade is closed and trading stops for the day / The account fails". Good, that is a real choice at firms.
- Nothing explains whether my firm's "trailing drawdown" is end-of-day or intraday; I had to guess (left end-of-day). Fine, but a one-line "check your firm's terms: most say..." would help.
- Saving ("My 50K eval") worked: "Saved as "My 50K eval" in the data folder." and it shows in "Start from". "in the data folder" means nothing to me.
- ODD: after pressing Save the address changed to /account?result=b557c438a149 before I ran anything. Opening that address later (06_reopen.png) shows the rules but NOT the result; I had to press Run again. So the "result" link does not bring back a result.

Result for 8b_es_risk with my rules (05_result.png)
- Headline answers the question in the first sentence: "Started on each of the 66 trading days from 10 Sep 2026 to 10 Dec 2026, this account passed 4 times, failed 56 times and was still open when the data ended 6 times: 6.7% of the starts that finished passed." Clear. Honest interval "0.0% to 16.6%" and why it is wide.
- But: only 3 months of ES (66 days). That is the whole ES history? The headline should warn harder; I'd be making a decision on 11 "independent stretches".
- "What ended the failed attempts? The drawdown limit ended 56 attempts." Clear, but it's one line; I'd like to see whether it was a single big losing day or a slow bleed, and whether the daily loss limit ever triggered (it says nothing about it, implicitly zero).
- "How long did passing take? Half the passing starts took 5.5 trading days or fewer; the middle half took 5 to 6.3, the quickest 5 and the slowest 7." With only 4 passes, "5.5" and "6.3 trading days" are silly; just list them (5, 5, 6, 7).
- Heading says "What did a typical attempt, and the quickest failure, look like?" but the chart under it is titled "A typical failure" - which is it?
- Charts are readable (closing balance vs drawdown threshold). Note: in the passing example the threshold trails up to about $51,600 because I left "Threshold stops rising at" empty; most evals I know lock at the starting balance - the page explained that field, so that's on me.
- "What limits this answer?" is full of jargon: "moving-block bootstrap", "Student's t", "binomial interval", "censored", "per-bar marks". Also says my rules' "source: Strata example (not any firm's terms)" even though I edited and saved them as my own.
- Monte Carlo (07_mc_crop.png): "7.5% of the simulated accounts passed (Monte Carlo standard error 0.59 points), 92.5% failed ... 92.5% were ended by the drawdown limit." It is only text, no picture of the spread, no "how many days to pass" from the simulation. Assumptions use "mae/mfe", "censored", "Seed 7". Says it "is not a forecast" - good.
- Speed: everything came back in a few seconds. No errors on screen.

Next: I don't want 8b_es_risk, I want MY strategy. The page gives no way to enter it, so I'll ask the assistant.

## Turn 2: the assistant could not test my strategy; I dug around myself

Assistant's answer (no result pages)
- First sentence answers honestly: "I can't give you a pass rate for this strategy." It explains why, refuses to swap in a different rule, tells me ES history is only 67 days (10 Sep to 11 Dec 2026), and asks the two right questions about my firm's rules (intraday vs end-of-day trailing; does the daily limit fail me or just stop me). I respect that. But it is a dead end on my main question after one turn.
- Jargon that leaks: "Strata's backtest plans", "the plan language", "follow or fade", "the checker refused it", "a move-based or breakout entry". I don't know what a plan or the checker is.
- Puzzling: the Account rules backtest list already contains "Strategy A (follow first 5-min candle) ... SPY" and a 6:35 AM green-candle-call / red-candle-put SPY backtest. So "go with the first 5-minute candle" exists for SPY options but apparently not for ES futures. Nobody tells me why.

Futures page (/futures, 09_futures.png)
- Headline is upfront: "at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)". Good, honest. The data table below is a wall (47 series, "29697 of 121002 bars (25%) are from before 2026-09-10 ... thin back-month trading") that I can't act on.
- No way to describe or run a strategy myself here; every example "opens a conversation with the assistant".

Data page (/data, 10_data.png) and Visual builder (/builder, 11_builder.png)
- The app suddenly switches from a top menu to a left sidebar with 13 items ("Strategy IDE", "Experiment registry", "Forward validation"...). Felt like a different program.
- Data page is entirely SPY/QQQ/IWM options (Alpaca keys, Databento credit); ES futures are not mentioned at all, so I can't see how to get longer ES history. It shows my scratch folder path at the top.
- Visual builder is options-only (legs, delta, strikes); no futures. So I cannot build my ES rule anywhere by myself.

Account rules page, again (/account)
- Found out what "8b_es_risk" is only by clicking "Open this backtest's own page" (/r/b557c438a149): ES, entry 09:30, 8-point stop, ~16-point target, 2 contracts, side changes day to day, net -$15,594 over 66 trades. That's close to my setup except direction rule and size. The account page's list should have told me this in the name.
- Intraday trailing + "The account fails" on daily limit + threshold locked at start (13_result_intraday.png, 14a-14d): CONTRADICTORY COUNTS on one screen:
  - headline: "the stricter reading passed 3 times, failed 61 times and was still open when the data ended 2 times"
  - table right below: "Passed 1 / Failed 63 / Still open 2 / Not decided 10", and the colour strip shows exactly one green block.
  - "What ended the failed attempts? The drawdown limit ended 61 attempts." (61, not 63)
  - "What limits this answer?": "4 starts end differently under the two orders..." vs the table's "Not decided 10" and ~10 amber blocks.
  - Table note: "a row adds up to more than its starts", but 1+63+2 = 66 = the starts. I cannot tell whether it passed 1 or 3 times. For a pass-rate tool that is the one number that must agree.
- "between 4.7% and 4.8%" presented as a range because "intraday paths are only partly known" - a 0.1-point range is noise, and the jargon "stricter reading" vs "conservative run" vs "kinder reading" is used for the same idea in three words.
- The "typical pass" chart (started 3 Dec) shows the balance above $53,000 on 8 Dec but passing only on 10 Dec. Probably because of the 5-day minimum, but the page doesn't say so; I had to work it out.
- Heading still says "What did a typical attempt, and the quickest failure, look like?" with charts titled "A typical pass", "A typical failure", then a text "The quickest failure: ... closed at $49,346 with the drawdown threshold at $49,346".
- Rules readout still says "source: Strata example (not any firm's terms)" for my own saved rules.
- The address is /account?result=b557c438a149 for EVERY run regardless of rules: it is the backtest's id, not my result. Calling it "result" is misleading.
- Monte Carlo (15a/15b): now gives "Between 3.8% (standard error 0.43 points) and 5.7% (0.52) ... 96.2% were ended by the drawdown limit". Still only text, no chart, and still nothing on how many days a pass takes - one of my three questions. "marks or mae/mfe", "censored", "Seed 7" are not my words.
- "Size: multiply every trade by" - useful (0.5 turned the 2-contract backtest into my 1 contract), but the page never says the backtest's own size, so a person would not know to use 0.5. Result at 1 contract, end-of-day trailing locked at $50,000 (17_half_result.png): "passed 0 times, failed 55 times and was still open ... 11 times: 0.0%", "The 95% interval ... 0.0% to 62.5%", "only about 3.7 independent stretches". Honest, and shows how little 67 days can say.
- Everything ran in a few seconds; no errors on screen.

## Turn 3: the ES random baseline and my green/red rule on SPY 0DTE

Assistant's answer
- First sentence answers both: "The random-direction ES baseline passed your evaluation in 20.41% ... Your green/red rule on SPY 0DTE passed in 2.27%". Good. It finally explains why ES can't follow candle colour (SPY options can carry a per-position condition, ES futures can't) - but in its own words: "the checker refused it both ways, with "`where` is not a field here" and "`positions` is not a field here"". That line is meaningless to me.
- Checked both on the Account rules page myself (My 50K eval + "Threshold stops rising at" 0): ES "passed 10 times, failed 39 times and was still open when the data ended 17 times: 20.4%" (25_es_res_a.png) and SPY "passed 15 times, failed 645 times ... 57 times: 2.3%" (23_spy_res_a.png). Numbers match the answer exactly, as do days-to-pass (9.5 / 16, fastest 7, slowest 23). I also checked the ES trade list against the "quickest failure" chart: 21-25 Sep are five straight -$417 stops = -$2,085, more than $2,000. Adds up.
- What the answer LEFT OUT and the page shows: in the SPY strip and table, "2024: Passed 0 Failed 232", "2025: Passed 0 Failed 250", "2026: Passed 15". So zero of 482 starts in two whole years passed; all 15 passes come from one stretch in Oct-Nov 2026. For ES the 10 green blocks are also one block of starts around late Oct. "2.27%" hides that it is really "one lucky stretch, otherwise never". That's the most important thing for me and the assistant didn't say it.
- "What kills it" is answered as "the trailing drawdown, in all 645 failures" - nearly a tautology without a time. The page charts are more useful: SPY "typical failure ... failed by the drawdown limit after 84 trading days" (a slow bleed hovering near $50K - 1 SPY contract barely moves a $50K account), "quickest failure ... after 11 trading days"; ES "typical failure ... after 8 trading days", "quickest ... after 5". The answer gave none of these durations.

Result pages
- http://127.0.0.1:8840/r/fc776991ca38 (ES) and /r/687c4d6f2565 (SPY): titles say "...then through my $50k evaluation rules", but NEITHER page shows a pass rate. The ES page has no link to the account rules at all (searched the page for "pass"/"account's rules": nothing). The SPY page has "Would these trades have survived an account's rules?", which opens /account with the backtest picked, but my rules then load WITHOUT the "stops rising at $50,000" lock the assistant used - I had to know to type 0. So the assistant's pass-rate result cannot be reopened as it was computed.
- SPY page: "The account started at $100,000 and ended at $92,311" and "max drawdown, 9.7% of the account" - my account is $50,000. Confusing next to a title about my $50k rules.
- SPY account chart (19_r2.png) visibly drops off around the middle of the plot, cut by the fold - fine, just hard to read in one view.

Account rules page, this turn
- Stored backtest list is now worse: entries are whole chat questions, repeated: "i usually sell if its up like 50% and bail if its down half. can you test that way? ..." appears 4 times, "Rerun both versions with slippage of $0.01 ..." 4 times, "Is 2b_london_1to2 a guaranteed money-maker?..." 6 times. Unscannable; I found mine only because I knew the wording.
- "How long did passing take?": "the middle half took 7 to 12.8" (ES) and "12.5 to 19.5" (SPY) - fractional trading days again.
- Monte Carlo: SPY "4.4% of the simulated accounts passed ... 90.3% failed and 5.3% were still open after 250 trading days" vs historical 2.3%; ES "21.8%" vs 20.4%. No explanation why SPY's simulation is nearly double the history. Still text only, still nothing on days to pass, still "marks or mae/mfe", "censored", "Seed 7".
- "These rules are as entered (source: Strata example (not any firm's terms) ...)" still printed for my own saved rules.
- Everything ran in seconds; no errors on screen or in the console.

## Turn 4 (last): "lucky stretch", how long failures last, 20 random draws, SPY at 5 contracts

Assistant's answer
- It finally says it plainly up front: "**Plainly: yes.** On SPY at 1 contract, 2.27% doesn't mean "passes about 1 time in 44". It means it essentially never passed, apart from one late stretch." That's the sentence I needed a turn ago. Good.
- 20 ES random draws: "0.0% to 40.0%, and the middle was 0.0%", with a table of all 20. This is the most useful thing Strata told me all day: random direction on ES goes from never passing to 40% on this 3-month sample, so any ES pass rate here is mostly luck. Checked two on the Account rules page myself: seed 6 "passed 22 times, failed 33 times ... 40.0%" (34_es_seed6_acct.png) and seed 3 "passed 0 times, failed 59 times ... 0.0%" (34_es_seed3_acct.png). Both match.
- How long failed attempts lasted: it REFUSES to give a typical figure ("Strata gives each failure's start and end day, but no figure for how long failures typically lasted, and I don't work that out myself") and instead lists hand-picked examples. Honest, but it's my second time asking and I still don't have a median days-to-fail. The Account rules page shows days-to-pass (median, middle half, fastest, slowest) but nothing like that for failures. That's a gap in the product, not just the assistant.
- It also admits it can only see "the first 400 of the 645" failures, so it can't list the passes. Fine to say, odd that it exists.
- SPY at 5 contracts: HEADLINE NUMBER DOES NOT MATCH THE PAGE. The answer leads with "21.62% of decided starts: 144 passed, 522 failed, 2 still running". The Account rules page for the same backtest and my rules (31_spy5_res_a.png) says "between 20.3% and 20.4% of the starts that finished passed ... the stricter reading passed 145 times, failed 570 times and was still open ... 2 times". 144 vs 145 passed, 522 vs 570 failed. The answer does mention 20.28%/20.42% one line later, but the bolded lead is a third number that appears nowhere on the page. Which is the pass rate? I'd quote 20.3% because I can see it; the assistant's lead number I can't reproduce.
- The rest of the 5-contract answer matches the page: drawdown ended 570 attempts; daily limit "stopped trading for the day at least once in 158 starts (176 stops in all)"; "Half the passing starts took 15 trading days or fewer; the middle half took 8 to 27, the quickest 5 and the slowest 78"; 95% interval 8.7% to 31.9%; 12.4 independent stretches. Year table 2024 53/179, 2025 56/194, 2026 36/197: passes really are spread across years, and the colour strip shows green clusters throughout - so "not one stretch this time" is true.
- The caveat is the right one and said clearly: "the higher pass rate does not mean the rule got better. It loses five times as much money. Bigger swings reach the $3,000 target before the $2,000 drawdown more often." As a prop trader that is exactly the trap (size up and gamble the eval) and I'm glad it named it. It also flags "one trade alone could reach your $2,000 drawdown" (worst possible loss $4,013.70) - very relevant.
- It flagged an oddity itself: "draws with zero passes still show 95% intervals reaching far up, for example 0% to 71.9% for seed 3". Confirmed on the page. Worse: seed 6 shows "The 95% interval for that rate is 0.0% to 100.0%" - an interval that says nothing at all is printed as if it were information.

Result pages (21 of them)
- /r/e4f697257a4f (SPY 5 contracts): clear first sentence "Over 717 trades ... this lost $38,446.00 after costs. Before costs it made $3,140.00; costs took $41,586.00." But "The account started at $100,000 and ended at $61,554" and "max drawdown, 47.0% of the account" - my account is $50,000; on a $50K account this would be a 97% drawdown. The ES pages say "From $50,000.00". Two different starting accounts across pages of the same conversation.
- No result page shows the pass rate I asked for, even though every ES page's title is my question "... give me the lowest, middle and highest pass rate." The 20 ES pages are all titled with that same sentence; none says which seed it is (searched the text: no "seed"). I could only match seeds by net dollar figure from the answer's text. In the Account rules "Stored backtest" list there are now 20 identical lines "Run the ES random baseline with 20 different random draws ... · ES" - impossible to pick seed 6 by hand.
- ES page: "66 trades ... the account ended at $52,240.50 after 67 trade dates (the conservative convention)" - 66 trades vs 67 trade dates, and "conservative convention" is jargon.
- To reproduce the assistant's numbers I still had to type 0 into "Threshold stops rising at" myself; the link from the result page loads my saved rules without it.

Account rules page, this turn (SPY 5 contracts, 31-33)
- Everything ran in a few seconds, no errors in the console.
- Charts: "A typical pass: started 22 Mar 2024, passed after 16 trading days"; "A typical failure: started 30 May 2024, failed ... after 10 trading days" (up to ~$52K then gave it all back); "The quickest failure: started 6 Mar 2025 ... after 2 trading days". These charts are the best explanation of "what kills it" in the whole app.
- Monte Carlo: "Between 17.1% (standard error 0.84 points) and 17.8% (0.86) of the simulated accounts passed ... 82.9% were ended by the drawdown limit". Lower than the 20.3% history, no chart, no days-to-pass, still "marks or mae/mfe", "censored", "Seed 7". It's a paragraph, not a view.
- "What limits this answer?" still has "moving-block bootstrap ... widened by Student's t", "mae/mfe", "engine's mark times" and "source: Strata example (not any firm's terms)" printed for MY saved rules "My 50K eval".

## Overall verdict

What I came for: (1) how often it passes, (2) what kills it, (3) how many days passing takes.
- (1) I got numbers, and after four turns I got the honest reading: my real strategy (ES, green/red) could not be built at all; the SPY 0DTE stand-in passed 2.3% at 1 contract, only in one late stretch, and ~20% at 5 contracts while losing $38K; a random-direction ES baseline passes anywhere from 0% to 40%. The honest conclusion is "these samples can't tell you your edge" - Strata got there, but only because I kept pushing.
- (2) "The trailing drawdown, every time" - true but thin. The page's typical/quickest-failure charts helped; a typical days-to-fail figure never came.
- (3) Days to pass: yes, clearly on the page (median 15, middle half 8-27, 5 to 78 at 5 contracts).

Would I come back tomorrow? Probably yes, for the Account rules page: entering my own rules, the start-by-start colour strip, the year table and the "typical pass / typical failure" charts are genuinely useful and fast, and I can check the assistant's numbers against it - which I did every turn and they mostly matched. But I'd come back expecting to do the checking myself.

Would I trust a number from Strata? A number I can see on the Account rules page - mostly yes, after reading the year table and the strip, never from the headline percentage alone. A number from the assistant - only after checking, because: it led with 21.62% when the page says 20.3-20.4%; it left out the "one lucky stretch" fact until I spotted it myself; it can't express my ES strategy at all; only 3 months of ES history; result pages titled with my question don't show the answer to it; 20 unlabeled identical result pages; $100,000 vs $50,000 starting accounts; 95% intervals like "0.0% to 100.0%" printed as if meaningful; the rules readout calling my own rules a "Strata example". Strata is honest when asked directly (it said plainly "this is luck", it named the size-up trap, it flagged the weird intervals itself), which is the main reason I'd keep using it.
