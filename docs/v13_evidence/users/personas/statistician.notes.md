# Statistician — notes

## Turn 1 (look around, no question asked yet)

Home http://127.0.0.1:8840/ : clear one-line scope ("every trading day of SPY, QQQ and IWM, minute by minute since 2016"). Result pages say period covered from 1993-01-29, so daily history goes further back than the home page suggests; fine, but the home page undersells it.

### http://127.0.0.1:8840/r/09541381a8ba ("recover from a 5% swing within a week", 9 of 22, 40.9%)
Good:
- Headline caveat is honest and specific: "it takes each session as independent although the outcome spans 6 sessions and neighbouring sessions share it, so the real range is wider. Fewer than 30 sessions are too few to say much." Exactly the dependence warning I want.
- Comparison test withheld rather than faked: "Fewer than 30 sessions met the conditions, too few to say whether the difference of 38.1 points is more than chance."
- Lists every one of the 22 sessions, so I can see the clustering myself (10 in Sep-Dec 2008, 4 in 9-18 Mar 2020, two consecutive days 19/20 Nov 2008). Effective sample is ~9 episodes, not 22. The page warns about overlap with neighbours but never says the events themselves overlap each other's windows.
Problems:
- Interval method not named (95% range 23.3% to 61.3% — looks like Wilson; I should not have to guess).
- "Was it the same every year?" summary sentence: "It ran from 0.0% in 1998 to 100.0% in 1997." Each of those years has ONE session. A min/max across years of n=1 cells is noise presented as a finding. The bars for 1997 (1 session) and 2008 (10 sessions) have identical visual weight; no counts on the chart.
- Weekday chart: Fri 100.0%, Tue 0.0% shown as long/empty bars with no counts and no warning; counts only appear under "Show as table" (Tue "0 of 1 session", Fri "3 of 3 sessions"). On a 22-session result this breakdown should be suppressed or carry counts and intervals by default.
- Rounding reads as an arithmetic error: "79.0% of 8,520: 38.0 points higher" (79.0-40.9 = 38.1), then "difference of 38.1 points" against the 79.1% complement.
- Repeated sentence in the out-of-date box: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."
- "5% swing" in the question was read as close at least 5% below previous close (down only, close-to-close). Reasonable, but the reading is only in "What was counted", not flagged as an interpretation.

### http://127.0.0.1:8840/r/6af032d47cd7 ("close green after down >=1% day", 600 of 1,080)
- "chance alone would give a gap this large about 15 times in 100" — sensibly worded, not "significant". But the test is never named (two-proportion z? one- or two-sided?), and the baseline is the complement (7,443 sessions), which is right, while the bar chart shows "Every session 53.5%" which includes the 1,080. Two baselines on one page.
- Footer: "Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger." Honest, but generic; no attempt to quantify (e.g. block bootstrap) even though the out-of-date note on the other page says the new engine does use "resampled blocks" for multi-session outcomes.

## Turn 2 — weekday question (answer in 40 s, 8 result pages)

Asked: per-weekday average close-to-close change and up share, with intervals, whether any weekday differs once five comparisons are accounted for, and which test.

### The chat answer
Good:
- First sentence answers the question ("No weekday ... stands out"), with the smallest p (Fri 0.074 for the average, Mon 0.088 for up share).
- Honest that Strata does not name the test or the interval method, and that it applies no multiple-comparison correction. The argument "a correction never makes a p-value smaller, so nothing becomes significant" is valid for familywise corrections. It also counts 10 comparisons (5 weekdays x 2 measures), not 5. Good.
- It repeats the independence caveat and the dividend caveat (136 ex-dividend sessions).
Problems:
- "Strata doesn't say which test" — for a research tool this is the core omission. A Welch t-test, a permutation test and a two-proportion z-test give different answers under fat tails. Monday's average interval "-0.00% to +0.12%" is symmetric around 0.06, so it looks like a normal approximation (mean ± 1.96 SE). With daily returns (kurtosis well above 3, volatility clustering) that is optimistic, which the caveat admits only in general terms.
- "-0.00%" (Monday lower bound, Friday average) is sloppy. The page shows "0.00%" for Friday, the chat shows "-0.00%".
- Each weekday is compared with "all other sessions", so the five tests are not independent (each pair of tests shares sessions). No omnibus test (one-way ANOVA / Kruskal-Wallis / chi-square 5x2) was offered, though that would be the natural single answer to "does any weekday differ".

### The result pages: the figures in the answer are NOT on them (main finding)
Pages: /r/b4e0425f1653 and /r/f0ee42fcd1a1 (all five weekdays, the second one's table says "Band" instead of "Group"), /r/5cefab6d799f (five groups), /r/c6a1b786086a, /r/a59d1baa68db, /r/062d6c670ee8, /r/fbcf108a17c1, /r/cc28411177c8 (one weekday against all the others).
- Not one page shows an interval for any weekday's average, a per-weekday up share, a difference, or a p-value. I searched every page's text: the only interval is "Its 95% range is 52.5% to 54.6%". That is the POOLED up share for all 8,524 sessions, and it is the same on every page. On the "Fridays vs all other weekdays" page (/r/cc28411177c8) it sits under "What else was measured? / Second measure" with no group name, so a reader would take it as Friday's. Its "By year" chart is also pooled ("all years 53.5%").
- So I cannot check a single p-value the assistant gave me (Fri 0.074, Mon 0.088, ...). Nor the per-weekday up counts "889 of 1,603" etc. They exist only in the chat.
- Yet every page's footer says "Intervals and p-values treat sessions as independent", on pages that show no p-values and, apart from the pooled one, no intervals.
- "How did the groups compare?" shows only averages and counts: no difference, no test, no "chance alone would give..." sentence. Turn 1's page /r/6af032d47cd7 did have such a sentence, so this is inconsistent.
- The plan (under "Show the plan part by part") says it calculated "median ... standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles, and how often it is above, below and exactly at zero". NONE of these appear on the page. The SD is the one figure I would need to check the interval myself.
- The headline on the five-weekday pages stops at Thursday: "Mondays: ... Thursdays: an average of +0.01% (1,715 sessions)." Friday is missing from the sentence (it is in the table). On a weekday question, dropping the weekday with the lowest average and the smallest p from the headline is a bad truncation.
- "Which sessions were these? 8,524 sessions" on a two-group page mixes both groups with no group column.
- The research page http://127.0.0.1:8840/i/sc9d7799a31b2 ("Part of ...") says "1 result" and shows only the Friday comparison, though eight pages were made. Its histogram ("How the value was spread over the sessions") pools Friday and the other days under a sentence about Fridays.
- Eight near-identical pages for one question: the one with the numbers I wanted (a table of weekday, mean, CI, up share, CI, p) does not exist.
Verdict: the chat answer reads as honest about chance, but the application's own pages give no evidence for its inferential claims. To a statistician, "trust the chat" is not acceptable.

## Turn 3 — five sessions after a big down day (answer in 150 s, 2 result pages)

Asked: after SPY closes >=2% below the previous close, average 5-session return and share higher, vs all other days, with intervals; how overlap and clustering were handled; episodes vs days.

### The chat answer
Good:
- First sentence answers with both groups and intervals (+0.80%, 95% +0.31% to +1.29%, vs +0.17%).
- Counts episodes (192, 191 with a result) separately from days (343/342) and re-runs once per episode: +0.57% (+0.09% to +1.05%). This is the right sensitivity analysis, and the episode rule (no big down day in the 5 sessions before) does make episode-start windows non-overlapping. It also says the 5-session gap is its own choice.
- p-value withheld, with a defensible reason (overlapping 5-session outcomes), and it does not then claim a difference: "there's no test result to support the claim". It reads non-overlap of intervals correctly as weak evidence, not a test. Honest.
- Flags the conflict itself: block-based intervals vs the generic footer "treat sessions as independent". Good catch, but it is the application's bug.
Problems:
- "3-week blocks ... cluster-robust standard error": a reasonable choice, but the 3 weeks is arbitrary for a 5-session outcome with volatility clustering lasting months; no sensitivity to block length.
- Still no actual test of the difference (e.g. a block bootstrap of the difference in means). Withholding is honest, but a cluster-robust SE is already computed for each group; a cluster-robust test of the difference is the natural next step and is not offered.
- "All other days" in the episode comparison is NOT all other days: the ~151 big down days that are not episode starts are in neither group (plan: "[all other days] sessions where the close is less than 2% below the previous close"). The label is wrong.
- The 'all other days' up-share interval in the chat (55.75% to 59.50%) does not match the page (55.9% to 59.6%). See below.

### The result pages: http://127.0.0.1:8840/r/6ad4604ed374 (every big down day) and http://127.0.0.1:8840/r/96fdc66d7119 (episode starts)
Same problem as turn 2, now worse because the question was explicitly about intervals and dependence:
- Neither page shows ANY group interval. "How did the groups compare?" has only Group / Average / Sessions. No +0.31% to +1.29%, no +0.09% to +1.05%, no up shares per group (59.6%, 60.2%, 57.6%), no medians, no difference.
- The only interval is "Its 95% range is 55.9% to 59.6%" under "Second measure" and the "By year" chart line "all years 57.7%". That is the up share for all 8,520 sessions pooled, identical on both pages. A reader will take it as a group figure. It is not the 55.75%-59.50% the assistant gave for "all other days".
- Its width (3.7 points around 57.7% with n=8,520) is roughly 1.8x a naive binomial interval (about 56.7% to 58.8%), so it is probably block-adjusted. Yet the footer on the same page says "Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger." The page contradicts itself about the one interval it shows, and names no method.
- The withheld p-value and its reason exist only in the chat. The page neither shows a test nor says one was withheld. Turn 1's page did say when a test was withheld; this one is silent.
- Episode count (192) and the days-vs-episodes breakdown appear nowhere. The episode rule appears only as an assumption under "Show the plan part by part", worded as "the lowest of the percent change from the previous close to the close over the 5 sessions up to and including the previous session is more than -2%" (correct, but hard to parse).
- "Which sessions were these? 8,520 sessions": every session from 29 Jan 1993, no group column. I cannot list the 191 episode starts, so I cannot check their clustering by year (the thing the chat warns about). The turn-1 page with 22 sessions did list them.
- "By year" chart is pooled ("all years 57.7%"), not by group, so it says nothing about whether the after-big-down-day effect is concentrated in 2008/2020.
- The research page http://127.0.0.1:8840/i/sae45e48c47bc says "1 result" though two were made; its histogram ("How the value was spread over the sessions", axis -19.79 to 19.4, no unit) pools both groups.
- The plan says it computed SD, percentiles, share above/below zero. None shown.
Verdict: the chat's statistical reasoning on dependence is the best yet and honest about what cannot be concluded. But I cannot verify a single interval it quoted from the application, and the one interval the application shows is unlabeled as pooled, unnamed in method, and contradicted by its own footer.

## Turn 4 — two strategies compared (sold put vs sold put + protective put); result pages http://127.0.0.1:8840/r/4437cc4c85e9 (a) and http://127.0.0.1:8840/r/e74fdedc0877 (b)

### The chat answer
Good:
- It owned the turn-3 discrepancy plainly: 55.86%-59.56% is all 8,520 sessions pooled (what the page shows), 55.75%-59.50% is the "all other days" group. That matches what I suspected. It also confirmed that the episode version's "all other days" leaves out the ~151 big down days that were not episode starts, and said "I should have said so". Honest correction.
- It refused to give any figure for the strategy comparison because both backtests were withheld, and said why ("3 failed (about 4% of those checked)", trades open across partly stored sessions in early 2024). I checked the page: 71 checked, 3 failed; the examples are trades 49 and 50, open on 2024-01-22 and 2024-02-02, "a session stored only in part". The chat matches the page.
- It named the test it would use (paired t-test and sign test), and offered the 2020-2023 rerun as a labelled shorter period instead of quietly substituting it.
Problems:
- It says the comparison "pairs strategies session by session over the sessions both traded". I asked for month-by-month pairing. A paired t-test on daily P&L differences would be serially correlated (positions are held ~30 days), so session pairing is NOT the same test and would understate the standard error unless adjusted. Not clarified.
- Still no group interval visible on any page; "the page evidently shows only the pooled figure" is the assistant admitting the page is incomplete, not fixing it.

### The withheld pages
- Headline: "The figures of this result are withheld, so it gives no answer. Withheld: a check of this backtest failed, so no figure is given (failed: exits)." Clear enough, and better than a quiet number.
- BUT "no figure is given" is false. Opening "Not confirmed" shows a raw code block ("what_this_is", "null", "entry.at[0]", "moments") containing every figure: net_pnl 7335.41, average_pnl_interval_95 [-67.85, 274.48], "t_stat", "p_value": 0.228, max_drawdown_dollars 8756, etc. A reader WILL read them. The page contradicts itself, and the block is code, not something a user should be handed.
- The reason, buried in that block: "open on 2024-01-22, a session stored only in part, without the flag held_through_partial_session". To me this reads as a bookkeeping flag missing on 3 of 71 trades, and the whole six-year result is thrown out for it. The "Exits" item under "What exactly was calculated?" is a bullet that does not open; the plain-language explanation of what failed exists only in the chat.
- The check detail says "71 records of engine 7.1.0" while the page footer says "engine 7.2.0". Which engine made this?
- Both pages carry the identical title (my whole question, including "(a)" and "(b)"); nothing on either page says which strategy it is. I had to open the plan to see that e74fdedc0877 has two legs. The research page http://127.0.0.1:8840/i/s90c5b7d9bc6b lists two identical rows: "Withheld, so no figures are shown: Withheld: a check of this backtest failed..." (word repeated), the second with no title at all.

### I ran the 2020-2023 version myself ("Change and run again", To = 12/31/2023)
Works and quick (~15 s): it showed "What changes: Period: the whole stored history -> up to 31 Dec 2023" before running. Both came back CONFIRMED:
- (a) http://127.0.0.1:8840/r/e8a040f51596: 48 trades, $6,423.97 after costs, $133.83 a trade, "95% range for the average trade is -$43.85 to $311.51; it includes zero", max drawdown -$6,797.50 (6.8%).
- (b) http://127.0.0.1:8840/r/338c92afd8bb: 48 trades, $1,814.50, $37.80 a trade, range -$56.83 to $132.44, max drawdown -$3,243.98 (3.1%); "2022 went the other way" (-$2,002.75).
What earned praise on these pages:
- "These trades are not independent draws (positions were still open at up to 1 later entry session) ... the range and chance figure below treat each session's trades as one draw and allow for positions that overlap." Dependence acknowledged on the page itself (method still not named: which overlap correction?).
- "Rare large losses may be missing from the sample ... the worst -$4,246.38, against a largest possible loss of $45,193.12 a trade ... its 95% range and any chance figure overstate how sure the result is." This is exactly the caveat a short-volatility backtest needs. Best statistical sentence I saw in Strata.
- Concentration ("without its best three, $3,987.49"), year by year, market drift ("SPY rose 46.3%") are all there. Months counted plainly: 48.
What is still missing:
- No comparison in the application. Two separate pages; no difference, no interval on the difference, no paired test. "42 of 48 months made money" on both, but I cannot see whether they are the same months without copying 96 rows by hand. The paired test exists only through the assistant.
- With n=48 and a payoff this skewed (median +$260, worst -$4,246), a t-type interval is questionable; the page warns about it (good) but still prints the interval.
- "Some legs were priced from quotes or a model rather than from recorded trades": which legs, and what model? Unexplained.

## Overall verdict
Would I come back tomorrow? Yes, cautiously, but as an auditor more than a user. Would I trust a number from Strata? A number on a confirmed backtest page, mostly yes: the backtest pages say the right things about dependence, rare losses, concentration and drift, and the withholding logic clearly refuses rather than approximates. A chance statement on a study page, no: across turns 2-3 the pages showed one pooled interval while the footer said intervals "treat sessions as independent", never showed the group intervals or tests the chat quoted, and never named a method. I could only verify the assistant by trusting the assistant.
Honesty: the assistant is consistently candid, corrects itself, and withholds when it should. That earns credit. But "withheld" pages that print every withheld figure in a raw code block, and a six-year result discarded over a missing flag on three trades, undercut the honesty story from the other side. The comparison I came for was never produced by the application; I had to build half of it myself, and the paired test I asked for still does not exist on any page.
