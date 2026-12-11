# Thesis student (intraday momentum, SPY since 2016): notes

## Turn 1: first look (no assistant answer yet)

**Home, http://127.0.0.1:8842/**
- Clear first sentence: "Questions are answered from stored history: ... minute by minute since 2016". Good, the period I need is there.
- "Recent research" cards carry long "out of date" paragraphs like "Its outcome reads several sessions (a rolling window, a calendar period's final close, a streak, or an open to a later close count now), so neighbouring sessions share it; its range now comes from blocks three times the outcome's window..." This is engine-changelog text on the front page; as a reader I cannot tell whether the old figure is wrong or just recomputed differently. The "recover from a 5% swing" card repeats the same point twice in different words ("a small expected count now gets the exact test" and "A smallest expected count under 10 now gets the exact test").

**Data, http://127.0.0.1:8842/data**
- Useful: "Intraday underlying research ... yes 2,750 [sessions] 2016-01-04 2026-12-10 ... 2,750 at 1-minute". That is the sample frame I would cite. Good.

**Discover, http://127.0.0.1:8842/discover**
- First load showed "Counting what the lab has recorded…" and "Reading the findings…" for over 2.5 s; ready after ~7 s on reload. Slow but it got there.
- Headline is honest: "Nothing has survived historical validation ... 168 hypothesis families and 18,944 configurations". The paragraph after it ("10 families of a superseded copy of one team's registry ... 13 of them record the same configuration, class and figures as another") is bookkeeping I do not need and do not understand ("team", "registry").
- The search box has no visible label besides "Search" with placeholder "gap, VWAP, QQQ"; searching works and is fast.
- Searching "first 30" / "last 30" found my exact idea already tested: "The first 15-60 minutes' return (from previous close or open) predicts the return from 15:00/15:30/15:45 to the close." Rejected, "development +2.9 bp per trade over 790 trades (−1.1 to +7.4 bp)". It even cites Gao-Han-Li-Zhou. Impressive that it is there, and that rejected ideas are kept.
- Also 9 rows "The size or sign of first-half-hour (prev close -> 10:00) to last-half-hour (15:30 -> close) momentum differs between buckets of the pre-session regime variable 'trend200'" etc. Variable names like 'trend200', 'rv20', 'tom', 'vix_lvl' are raw code names; I guess 'tom' = turn of month but the page does not say.

**Finding page, http://127.0.0.1:8842/discover?finding=fam-A2-timeofday-a2-first30-last30**
- Problems for citation:
  1. The figures are for QQQ, not SPY. The headline hypothesis says nothing about the symbol; only "The rule. Buy QQQ on a custom signal" reveals it. A "custom signal" is not a definition I can quote.
  2. The stored rule (shown as raw code under "The rule as the lab stores it") has "mode": -1, "base": "open", "n": 60, "entry": 330, "bp": 25 with no explanation. Is mode -1 the fade (opposite) of the hypothesis? "What could be wrong with it?" says "Follow was positive in 3% of 162 follow configurations; the opposite (fade) best cell is a lone peak", so the configuration shown may be the FADE of the momentum idea while the title states the momentum idea. Confusing: the headline figure does not obviously belong to the headline claim.
  3. Two "chance" figures that seem to disagree, unexplained: "Chance of a mean this high if the true mean were zero 0.091" vs "Share of random-entry draws at least as good 0.008". The page does not reconcile them.
  4. Only development (2016-2021) is shown; 2022-2026 untouched. Fine for the protocol, but not the "SPY since 2016" result I need.
- Good: per-year table sums correctly (116+75+144+131+170+154 = 790 trades); "4 of 6 development years positive" matches (2017 −1.0, 2018 −3.2). Cost assumptions stated in plain terms ("SPY 0.5 bp ... per side"), 2x and 4x stress shown (+1.9 / −0.1 bp). The SPA / family-wise p 0.98 is stated. This is the kind of disclosure a thesis needs.
- "Not a plateau ... The record's corrected check says 'neighbourhood rule not applied: no custom signal 'a2_tod' is registered'" - internal error text leaking onto the page.

**Next:** ask the assistant directly for the classic definition on SPY, all sessions since 2016, with interval, costs and subperiods.

## Turn 2: the assistant's answer and its five result pages

**The answer (chat)** - mostly what a thesis needs: definitions in words, sample 2,728 days 2016-01-04 to 2026-12-10, the 23 excluded days named one by one (22 early closes + 2019-08-12 with bars stopping at 15:30), Wilson interval for the same-direction share, the rule before/after two cost levels, three subperiods with a chi-square test, the independence caveat, and an honest "Strata can't calculate the regression slope" instead of a substitute. Good. Missing for Gao et al.: the slope and its CI (the paper's main statistic), and the full day list (offered "in pages of 500" in chat, which is not a file I can load).

**Hand check of 2016-01-04 (session panel, minute table)** - reproduced, but only after detective work:
- 10:00 price 200.22 = Close of the bar labelled "09:59" (09:59 row: close $200.22). -> 200.22/203.87 - 1 = -1.790%. Matches "-1.79%".
- 15:30 price 199.21 = Close of the bar labelled "15:29". But the panel puts the "15:30" Mark on the 15:30 row, whose Close is $199.41. A reader following the mark computes 201.02/199.41 - 1 = +0.807%, not +0.91%.
- Close: the study row says close 201.02; the session panel header for the same day says "Open $200.49, high $201.03, low $198.59, close $200.99: -1.41% (-$2.88) from the previous close". Two different closes for one day on one page; nothing says one is the official close and the other the last minute bar. With 200.99 the last half hour is +0.894%. Only 201.02 with 199.21 gives the +0.909% shown.
- So the figure is right, but the convention (price "at 10:00" = close of the 09:59 bar; "close" = official close, not the last bar) is not stated anywhere I could find, and the chart/table mark points to the wrong row for it.

**/r/9055e3de9ff4 (returns, direction share, day list)**
- Headline is "+0.04% the average over 2,750 sessions" = the average FIRST-half-hour return. That is not the answer to my question (does the first half hour predict the last?). The same-direction share, the actual finding, is buried as "Third measure".
- Third measure: "Its 95% range is 47.1% to 50.8%." - the share itself (48.9%, 1,335 of 2,728) is not in the sentence; only the "By year" chart line says "all years 48.9%".
- Second measure: "The average was -0.00% and the median 0.00%" - "-0.00%" is a rounding artefact; for an effect measured in basis points two decimals of a percent hide everything.
- Day list: the plan says "at most 200 rows", the page says "The record keeps 20 of these 2,751 rows". I get 20 days with both returns and prices. The "Which sessions were these?" list has all 2,750 but shows only the first-half-hour value. No download/export anywhere (tried "Download", "CSV", "Export": nothing). For a thesis I cannot cite or refit from 20 rows.
- Good: "Checked: two independently written programs calculated this from one definition and agree session by session." Plan section lists the assumptions in plain words, incl. split-adjusted/not dividend-adjusted and 43 ex-dividend days. Interval method named ("Student t", "Wilson score", "sessions taken as independent").
- Same-direction check by hand on the first 20 listed days matches the yes/no list on /r/a4ebf7f21eae exactly.

**/r/0eafe0c7b9a5 (the rule, before/after costs)**
- Headline "0.00%" and table "Average -0.00%", "95% range of the average -0.01% to 0.01%". The assistant quoted -0.0012% (95% range -0.0126% to +0.0103%) - none of those digits are on the page, so I cannot cite the page for them. Cost measures show "-0.01%" and "-0.02%": that is just the cost itself, the page cannot show anything else at this rounding.
- "What was counted" is a nested formula: "(the percent change from the price at 15:30 to the close) times ((the percent change ...) divided by (the size of the percent change ... (ignoring its direction)))" - i.e. sign(first) x last. Correct, but "sign of" would be one word.

**/r/a4ebf7f21eae (direction share by subperiod)** - the best page: headline gives all three shares with counts, Wilson ranges, chi-square 1.16 / 2 df / "about 56 times in 100", with a fair warning about picking the gap after seeing it. Counts add up (497+356+482 = 1,335; 996+752+980 = 2,728).
- But "Period covered: 1993-01-29 to 2026-12-10, 8,525 sessions (2,750 of them with one-minute bars)" and "On 5,797 sessions that met the conditions the outcome could not be determined", directly under "Every session in the period could be judged." For a study titled "since 2016" that reads as a contradiction.
- "No difference between two groups is stored for 3 groups; the record holds no chance figure comparing them on this measure." right after a chance figure comparing them (the chi-square). Confusing wording.

**/r/3cd8489eaef8 and /r/6e07d3b63499 (rule by subperiod)**
- Headline begins with a dangling fragment "the average and median of" and then "2016-2019: an average of 0.00% ... 2020-2022: an average of 0.00% ... 2023 to now: an average of 0.00%" while the table says "-0.00%", "-0.00%", "0.00%". Useless at this precision; the assistant's -0.0040% / -0.0046% / +0.0043% are not on the page.
- Same "1993-01-29 ... 5,775 sessions could not be judged" text.
- "No difference between two groups is stored for 3 groups" - so no test of whether the rule's mean differs across subperiods.

**Next:** ask for the full day list as a file and the rule figures in basis points, and how 10:00 / 15:30 / close are taken from the minute bars.

## Turn 3: the basis-point page /r/ac4a524fab86 and the bar conventions

**The answer (chat), part (a)** - finally the convention in words: price "at 10:00" = close of the bar labelled 09:59 (bars labelled by start minute), "at 15:30" = close of the 15:29 bar, close = official close (201.02), not the 15:59 bar (200.99). That is what I reconstructed by hand; good that it is stated, and it offers a 15:31 / last-trade robustness rerun. But none of this is on any page: the day panel still shows "close $200.99" and puts the "15:30" mark on the bar whose close is 199.41. I can cite the chat, not the application.

**/r/ac4a524fab86 ("The simple rule's averages and 95% ranges in basis points ...")**
- Title promises "averages and 95% ranges in basis points, before and after costs, overall and for 2016-2019, 2020-2022 and 2023 to now". The page delivers only part of that:
  1. **Units are wrong on screen.** Every value carries a % sign: "Below 2020: an average of -0.40% (992 sessions)", table "-0.40%", "-0.12%", "-1.26% to 1.03%", and per-day values like "4 Jan 2016 ... -90.86%". These are basis points; -90.86% would be a 91% loss in half an hour. Only the fourth "assumption", deep inside "Show the plan part by part", says "times 100 to turn percent into basis points". Anyone copying the table into a thesis would be off by a factor of 100. The assistant had to warn me about this itself ("Strata writes these values with a % sign, but they are basis points") - a page that needs that warning is not citable.
  2. **No 95% ranges for the subperiods.** "How did the bands compare?" shows "—" in the range column for all three bands: "A dash: no 95% range of that band's average is given here." Only "All sessions ... -1.26% to 1.03%" has one. The assistant's chat table gives subperiod ranges (e.g. 2016-2019 "-1.73 to +0.93", after 1 bp "-2.73 to -0.07") - I cannot find those digits anywhere on the page or on its parent collection http://127.0.0.1:8842/i/s26ff915dac7c ("1 result").
  3. **No ranges after costs at all.** The second and third measures (minus 1 / minus 2 bp) give only averages and medians: "below 2020: average -1.40%, median -0.83% ...". The headline claim of the chat ("After 1 bp, the 2016-2019 range is entirely below zero") rests on a range that is not displayed. Since cost is a constant shift, I can derive it from a before-cost range - but the before-cost subperiod range is missing too.
  4. The measure descriptions promise "standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles, and how often it is above, below and exactly at zero" - none of these are shown; clicking "Second measure" changed nothing.
  5. "No chance figure for the difference between the bands is given for this measure." - so no test that the rule's mean differs between subperiods.
  6. Cosmetic but embarrassing: "separately by the session's year: below 2,020, 2,020 up to 2,023 (2,020 included), and 2,023 or more" - years printed with thousands separators. Headline uses "Below 2020 / 2020 to 2023 / 2023 or more" while the title says "2016-2019, 2020-2022, 2023 to now"; "2020 to 2023" actually means 2020-2022.
  7. Headline does not lead with the overall figure (-0.12 bp, 2,724 trades); it lists three subperiod averages.
  8. Provenance line "Claude Code, through the MCP server ... engine 7.2.3" - I do not know what an MCP server is; fine to cite the engine version and the id ac4a524fab86 though.
- **What earned praise:** counts add up (992+752+980 = 2,724; 2,751 - 1 not judged - 4 flat days - 22 without value = 2,724), the definition in "Show the plan part by part" is now clean ("the last-half-hour return (15:30 price to the official close) times the sign of the first-half-hour return ... times 100"), the cost assumption is stated ("1 basis point a round trip (0.5 per side ...) and 2 basis points as a stress; no other spread or slippage"), the independence caveat is there, and "Checked: two independently written programs ... agree session by session".
- **Hand check, five days, from the prices on /r/9055e3de9ff4 vs the per-day values here:** 4 Jan -90.86, 5 Jan -6.42 (200.92/201.02 down, 201.36/201.2308 = +6.42 bp), 8 Jan -52.87, 13 Jan -44.12, 20 Jan +89.15 - all five reproduce to the cent of a basis point. The per-day numbers are right; only their unit label is wrong.

**Day list / download** - confirmed no download. The assistant offers to paste 2,751 rows in six chat messages; clumsy but workable. Sessions list on the bp page shows 2,724 values (bp, labelled %), but only the rule value, not the prices.

**Next:** take up the offer of the rows, and ask for the subperiod ranges (before/after costs) and a test of subperiod differences on a page, with the unit shown correctly.

## Turn 4 (last): subperiod pages, the side-by-side page, three pairwise tests, rows 1-500

**The answer (chat)** - honest about what it cannot do: "Strata can't label the values as basis points", "There is no single test of whether the three subperiod means are equal", and it corrected its own earlier claim ("I said last time they were at full recorded precision, which was wrong: the listing shows cents"). Rows 1-500 pasted as CSV with the three early-close days left blank. Useful, but a thesis appendix built from a chat paste is not a data source I can cite; there is still no download in the application.

**Subperiod pages http://127.0.0.1:8842/r/b3b3a8886d45 , /r/5674e380adb6 , /r/42f9d77652d2**
- Before-cost range is now on each page: 2016-2019 "95% range of the average -1.73% to 0.93%", 2020-2022 "-3.74% to 2.81%", 2023+ "-0.98% to 1.85%", with SD, percentiles, share above/below/exactly zero (the measure description finally delivers what it promised, for the first measure).
- **Hand check of the interval and the tests (from the SDs on these pages):** 21.35/sqrt(992) x 1.962 = 1.33, so -0.40 +/- 1.33 = -1.73 to 0.93 - matches. Welch: 2016-19 vs 2023+: se = sqrt(21.35^2/992 + 22.59^2/980) = 0.990, t = -0.84, p ~ 0.40 - matches. 2016-19 vs 2020-22: se 1.80, t 0.03, p 0.97 - matches. 2020-22 vs 2023+: se 1.82, t 0.49, p 0.62 - matches. Sample count 1,006 - 1 not judged - 4 flat - 9 no value = 992 - adds up.
- Per-day values: four more days checked against the pasted prices (6, 7, 11, 12 Jan 2016: -16.12, -22.73, 11.46, 16.03 bp) - all match. Nine days in total now reproduce exactly.
- **Not as the assistant described:** it said the range "should show up as that page's main figure ... before costs, after 1 bp and after 2 bp". The main figure is the average "-0.40%" (no range), and the after-cost measures on these pages still show only "The average was -1.40% and the median -0.83%" - no range after costs on the subperiod pages.
- All three pages have the same title, "The simple rule's average and 95% range in basis points for one subperiod, before and after 1 and 2 bp costs"; the subperiod is only in the small grey subtitle ("from 2016 through 2019", "since 2023"). Title says "in basis points", the number right under it says "-0.40%". Exactly the contradiction a referee would circle.
- The units fix: the plan's assumption now reads "the values are basis points even where they are written with a % sign". Honest, but hidden behind "Show the plan part by part"; the histogram axis still runs "-143.4% ... 194.6%".

**Side-by-side page http://127.0.0.1:8842/r/f6e003d4b83d** - the most citable page Strata has produced for me, and better than the assistant thought:
- It DOES show each subperiod's 95% range for all three measures, e.g. after 1 bp "2016-2019 ... -1.40% ... -2.73% to -0.07%", after 2 bp "2023 to now ... -2.98% to -0.15%", "All sessions 2,724 ... -2.12% ... -3.26% to -0.97%". Every figure in the chat table is here. The assistant told me "Cite it only for the full-sample row, because I can't confirm it shows each subperiod's range" - so the assistant underclaims what its own page shows, and the bp page from last turn (/r/ac4a524fab86) showed dashes for the same thing. Two pages, same study, one with ranges and one without: I cannot predict which I will get.
- Title promises "... and a test of whether the average differs between 2016-2019, 2020-2022 and 2023 to now", and the page then says three times "No difference between two groups is stored for 3 groups; the record holds no chance figure comparing them on this measure." The title is a promise the page does not keep.
- Subtitle is garbled: "the average and median of · [2023 to now] every session that meets the study's…".
- Headline lists the three averages only; it does not lead with the full-sample result or say "no range excludes zero before costs".

**Pairwise tests /r/bcd2abc0063c , /r/4dae4b99a12e , /r/81cc852236a2**
- Good: plain-words reading of p ("would come up about 97 times in 100 by chance if both had the same underlying average (Welch's t-test (two-sided)). So a gap this size could easily be luck."). Test named, two-sided stated.
- "the average was 0.06 percentage points higher" - these are 0.06 basis points; "percentage points" is a third wrong unit on top of the % sign. Off by 100x if quoted.
- The headline sentence does not answer the title question: "Does the rule's average return differ between 2016-2019 and 2020-2022?" is followed by two averages, and the answer (p 0.97) is only in the paragraph under the table.
- Subtitle of /r/bcd2abc0063c says "one measure only · no groups" above a table of groups.
- The "All sessions 2,724" row on each pairwise page includes the subperiod that is not being compared, and on /r/81cc852236a2 the sessions list shows the 2016-2019 days with Group "none" while still counting "2,724 sessions". Confusing: which days were in the test?
- "Difference in average" column says "the comparison" for the reference row - reads like a placeholder.
- No correction for three comparisons and no joint test; the assistant said so plainly, which I credit.

## Overall verdict

- **What I can cite:** the definition (plan assumption, with 09:59/15:29/official close given in chat), the sample (2016-01-04 to 2026-12-10, 2,724 trades; 992 / 752 / 980 by subperiod), the full-sample mean -0.12 bp with 95% CI -1.26 to 1.03, the subperiod CIs before and after 1 and 2 bp (all on /r/f6e003d4b83d), and the pairwise Welch p-values. Every number I could reproduce by hand (nine per-day values, one CI, three t-tests, the sample arithmetic) reproduced exactly. The "two independently written programs ... agree session by session" note and the stated independence caveat are things my supervisor will like. Conclusion for the thesis: no intraday momentum on SPY since 2016 before costs; after 2 bp the rule loses money in the full sample.
- **What stops me trusting the pages as they stand:** every figure is printed with a wrong unit (% for bp, "percentage points" for bp differences) and the only correction is one sentence inside a collapsed section; titles promise things the pages do not contain (a three-group test, ranges after costs on subperiod pages); the same study gives a range on one page and a dash on another; there is no download, so the day list comes as chat pastes in 500-row chunks; there is no joint (F/ANOVA) test or clustered/HAC standard error, which any econometrics referee will ask for.
- **Would I come back tomorrow?** Yes, but as a calculator I check, not as a source I quote. I would re-type every figure into my own table in bp, cite the page ids and engine 7.2.3 as provenance, and run the joint test and Newey-West errors myself on the day list. Would I trust a number from Strata? The numbers themselves, yes - they survived every hand check. The labels on them, no.
