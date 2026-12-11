# ESL trader — turn 1 (first look, before asking)

Goal: does buying QQQ when it opens lower than yesterday close, sell end of day, make money? how much is luck?

## Home page http://127.0.0.1:8842/ (t1_home.png)
- Good: big title "Ask what the market has done before." and one sentence says QQQ since 1999. I know my stock is there. Plain.
- Good: first example "How often does SPY close above its open after a gap down of 0.5% or more?" is almost my question. Clicking it puts it in the box (t1_example_click.png). But it says "how often", not "how much money" — I do not know if Strata can say money for a stock (other examples with money are options / futures).
- Words I do not know on first screen: "0DTE", "at the money", "opening range", "trailing drawdown", "NQ, ES, RTY, YM". OK, these are examples, I can skip.
- Below the examples, "Recent research" list is a wall: every old result has a long grey "out of date : It was calculated by engine 7.1.0; the engine is now 7.2.3. May be affected: a session on which a condition could not be checked is now in neither the count nor the baseline..." One entry repeats the same idea twice in different words ("Its outcome spans several sessions ... Its outcome reads several sessions ..."). For me this is scary and I cannot understand: is the old answer wrong or not? Expected: one short line, "old result, run again to update".
- The full-page screenshot did not capture below the fold (page scrolls inside a box) — I read the rest from page text.

## Library http://127.0.0.1:8842/library (t1_library.png, t1_lib_search.png)
- Clear: "Every result saved so far, newest first". 361 entries.
- Searched "QQQ gap": "0 entries ... Nothing matches. Try fewer words or another filter." Fine, honest. Nothing done before on my question.
- Result lines are long: "the percent change from the previous close to the close averages +0.17% (median +0.16%; from -9.84% to +14.52%)" — "median" I do not know.

## Discover http://127.0.0.1:8842/discover (t1_discover.png, t1_discover_late.png)
- SLOW: after 2.5 s still "Counting what the lab has recorded…" and "Reading the findings…". Page load 6-8 s. A finding page (?finding=...) still "Reading the finding and its figures…" after 2.5 s.
- First sentence after load: "Nothing has survived historical validation. The lab has tried 168 hypothesis families and 18,944 configurations..." I do not understand "hypothesis families", "configurations", "holdout", "validation". The small grey paragraph is very hard: "10 families of a superseded copy of one team's registry", "E2-options-structures/probe-straddle, smoke: checks of the harness". This is internal talk, not for me.
- Search box placeholder "gap, VWAP, QQQ" — nice hint. Typed "gap": found an idea very close to mine:
  "An opening gap in SPY/QQQ/IWM is partly reversed during the session, so fading it at 09:31 or 09:35..." and the rule is "Buy QQQ at 09:31, only when the opening gap (bp) at most -30; out at 10:00."
  But result sentence: "Inconclusive, because not significant after the family-wise correction (this configuration's max-statistic adjusted p = 0.257) ... +8.3 bp per trade ... 95% interval". I do not know "fading", "bp", "family-wise correction", "p", "interval". There is a helpful line "1 bp is $1 per $10,000" — good, but only one word explained of many. List rows also show "s=+1", "trend200", "vix_lvl" — code words.
  Also: it exits at 10:00, not end of day, so it is not my question anyway.
- The "luck" part is there ("Random entries at the same times ... Share of random-entry draws at least as good: below 0.001") — but I cannot read it. I gave up on this page.

## Next: ask the assistant my question in my own words.

# Turn 2 — the assistant's answer to my question

Asked: "if QQQ open more down than yesterday close, i buy at open and sell at close same day. this make money or not? win percent? and how much is just luck?"

## The answer (in chat)
- GOOD: first words "Not really." and the first sentence gives win percent 52.9% (1,618 of 3,058 days) and average +0.02%, and ends "most or all of it is luck". This answers all three of my questions. Best part of the app so far.
- GOOD: "How I read your question" says what it took "open more down" to mean (any size). Honest. Costs not included is said.
- TOO LONG for me: ~400 words, 4 sections. Words I do not know: "median", "95% range", "p-value", "percentage points", "slippage", "independent", "volatile days come in clusters". I would read the first 3 lines and stop. The first paragraph alone was enough.
- "Chance alone would produce a gap that large or larger about 44 times in 100" — I understand this, nice. But then the money part says "p-value of 0.30" and THEN explains it; the word p-value is not needed.
- Cannot check: "One in ten lost 1.64% or more, one in ten gained 1.52% or more, and the extremes were -8.06% and +19.64%" — these numbers are on NEITHER result page. +19.64% in one day open-to-close for QQQ looks very big to me; I cannot see which day it was.
- It answers in percent, not in money. I asked "make money or not" — I would like "$10,000 each time = about $2 per day before costs".

## Win-rate page http://127.0.0.1:8842/r/ce20b1c8dddc (t2_winrate.png, t2_years.png, t2_plan.png)
- GOOD: very big "52.9%" and "1,618 of 3,058 sessions"; big sentence "chance alone would give a gap this large about 44 times in 100". Same as the chat answer. Year bars are clear: I can see 2022 low, 2023 high.
- Words: "sessions" (I say days), "conditions left out", "Wilson score interval", "p-values here are two-sided", "ex-dividend". The big sentence "On the 3,924 sessions the conditions left out" — took me time; "the other days" would be plain.
- Year chart x-axis labels are missing for some years (2000, 2002, 2004..., 2010, 2020, 2022, 2024, 2026) while 2011-2019 all shown. Cosmetic.
- "Show the plan part by part": the three assumptions are listed twice — once as rows "assumption / assumption / assumption" and again under a heading "Assumptions". Repeated.
- "Change and run again" text mentions "strikes, target, stop, thresholds" — not my question, confusing.

## Average page http://127.0.0.1:8842/r/ef5592a8382b (t2_avg.png, t2_session.png)
- First sentence: "Opens below the previous close: an average of +0.02% (3,058 sessions). all other days ...: an average of -0.02%". Clear enough. Second group starts with small letter "all other days".
- TABLE CUT OFF on the right at normal window width 1480: header "Diff" is cut, and the row text "0.04 percentage points higher than all other days (opens at or above th" is chopped. I cannot read the last column.
- "All sessions" average shows "-0.00%" — minus zero, strange.
- CONTRADICTION: the list of sessions starts "10 Mar 1999 ... Group: none ... -0.12%", and "All sessions" counts 6,983 while the two groups add to 6,982. But "What was left out?" says "Every session in the period could be judged." The win-rate page says 1 session could not be judged. Which is true?
- Words: "Welch's t-test (two-sided)", "Student t interval of the mean", "median", "Above zero".
- Session list: long group name "all other days (opens at or above the previous close)" wraps to 2 lines and the second line runs over the row line into the next row (t2_session.png). Looks broken.
- GOOD: clicking a day (12 Mar 1999) opens a side panel "Open $51.13, high $51.16, low $49.66, close $50.06: -2.44% (-$1.25) from the previous close", with Previous day / Next day. Plain, real prices, I like it. Small: value says -2.08% but 51.13 -> 50.06 is -2.09% by my calculator (rounding?).
- No candles for 1999 days: it says so honestly.

## Next question
Small gap down is luck. I want to know if a BIG gap down is different, and in dollars.

# Turn 3 — big gap down (1% or more), in dollars

Asked: "ok so small down is luck. what if QQQ open down big, like 1% or more under yesterday close? same thing, buy open sell close. better? please say in dollar, if i buy $10000 each time, and short answer please"

## The answer (in chat, 120 seconds)
- GOOD: first sentence answers all: "Not really. ... made +$14.79 on average ... won on 284 of 562 days (50.5%). That small gain can't be told apart from luck." In dollars, like I asked. This is the best thing so far.
- Shorter than last time, but I said "short answer please" and still got 4 bullets, ~250 words. Words I do not know again: "median", "p = 0.12", "95% range", "fractional shares", "slippage", "independent", "volatile days come in clusters".
- The "Luck" bullet says "12 times in 100 (p = 0.12)" — first half I understand, the "p" is extra.
- 120 seconds wait for a short answer: slow.
- Cannot check on the page: "one day in ten lost $251.83 ... worst day lost $791.45 and the best made $1,964.07". Not on the result page (I looked).

## Result page http://127.0.0.1:8842/r/1d81bf227a57 (t3_top.png, t3_year.png, t3_day.png)
- SERIOUS, MISLEADING: the page never says dollars. Big headline: "Opens 1% or more below the previous close: an average of +14.79% (562 sessions)". Table: Average "14.79%", 95% range "-5.61% to 35.20%", Median "6.63%", "16.27 percentage points higher". Day list: "12 Mar 1999 ... -207.82%", "19 Mar 1999 ... -381.45%". Side panel for 12 Apr 1999: "Value: 172.02%". For me this says QQQ goes up 14.79% on average in one day, and -207% in a day — impossible, I think the app is broken. Last turn the same day 12 Mar 1999 showed -2.08% on the other page; now -207.82%.
  Small grey line "What was counted: (the percent change from the open to the close) times 100" — I do not understand why "times 100", and it still writes "%". The chat says the page "shows the dollar figures as 'open-to-close change x 100', which equals dollars per $10,000" — the page itself never says this. Expected: "$14.79 per $10,000" or at least no % sign.
- "Every session in the period could be judged." but first row 10 Mar 1999 has Group "none", and 562 + 6,420 = 6,982, while "All sessions" = 6,983. Same contradiction as last turn, not fixed.
- Table still cut on the right at 1480 wide: header "Diffe", row "16.27 percentage points higher than all other days (open less than 1%" chopped.
- Headline second group starts with small letter: "all other days (open less than 1% below or higher)". Group names are long and repeated in every sentence; the session list group text wraps and runs over the row lines (t3_day.png) — looks broken.
- "By year" chart is "all sessions (the groups together)", not my big-gap days. I want to see if big-gap days worked in some years only. Year labels missing (2000, 2002, 2004, 2006, 2008, 2010, 2020, 2022, 2024, 2026).
- GOOD: side panel for 12 Apr 1999: "Open $54.50, high $55.81, low $54.44, close $55.44" — I can check: open to close +$0.94 on $54.50 = +1.72%, so $172 per $10,000. Correct, but labelled "172.02%".
- Still words: "Welch's t-test (two-sided)", "Student t interval of the mean", "Wilson score interval", "two-proportion z-test", "ex-dividend". "Change and run again" talks about "strikes, target, stop" — not my question.

## Library http://127.0.0.1:8842/library (t3_library.png)
- 405 entries, my three results not at the top (other IWM questions fill it); I would need to search. Each group says "Made in one Claude Code session, through the MCP server." — I do not know what MCP server is.

## Next
The page says +14.79% and the chat says $14.79. I am confused which is true. Ask.

# Turn 4 (last) — "is it % or $?"

Asked: "the page say "average of +14.79%" and one day "-207.82%". but you say $14.79. which is true? QQQ cannot go -207% in one day, no? i am confuse"

## The answer (in chat, time not shown)
- GOOD, HONEST: first sentence answers me: "The dollar figures are right. The "%" sign on the page is a labeling mistake." It says plainly the page has an error. I believe it more because it admits it. Explains 12 Mar 1999 with real prices (open $51.12, close $50.06) and says "A stock bought with cash can't lose more than 100%." Plain words, short enough (~200 words). Best-written answer of the four.
- WRONG ADVICE at the end: "Read every "%" on it as "$ per $10,000"." Not true for the same page: "Above zero 50.5%", "Share 50.5% (284 of 562)", "95% range 46.4% to 54.6%" in the second table and "90 of the 6,983 ... ex-dividend" are REAL percents (win percent). If I follow the advice I read win percent as "$50.50". The row of the first table mixes both: "14.79%" (dollars) next to "50.5%" (real percent) under one header line (t4_top.png).
- Small: I check with calculator: $51.12 -> $50.06 on $10,000 = -$207.36, not -$207.82 (side panel last turn said open $51.13 -> -$209.27). The prices shown are rounded, so the numbers do not match exactly. Small, but this is the day I was told to check.
- Still not fixed on the page: http://127.0.0.1:8842/r/1d81bf227a57 still says "an average of +14.79%", "-207.82%", "Value 172.02%". Nothing on the page says "$" or "dollar" or "per $10,000" even though my own question, printed at the top of the page, says "please say in dollar, if i buy $10000". Anyone who opens this page from the Library later (without the chat) will believe QQQ gains 14.79% per day on gap-down days.
- The day list also starts "10 Mar 1999 ... Group: none ... -12.22%" while "What was left out?" says "Every session in the period could be judged." 562 + 6,420 = 6,982, All sessions = 6,983. Same contradiction, third time I see it.
- Table "Difference" column still cut off at 1480 wide ("Diffe", "...than all other days (open less than 1%"). Clicking the "Value" column header to sort timed out this turn (no sort); I could not find the best day (+$1,964.07) or worst day (-$791.45) on the page to check them.

# OVERALL VERDICT (this person)

What I learned today: buying QQQ at the open on gap-down days and selling at the close is basically a coin flip — 52.9% win on any gap down (+0.02% average), 50.5% win on 1%+ gap down (+$14.79 per $10,000 before costs), and both "could easily be luck". The chat's FIRST SENTENCE answered me every time, with win percent and a luck number in words ("about 12 times in 100 by chance"). That is the reason I would maybe come back.

Would I come back tomorrow? Maybe, for the chat only. Each answer was too long for me (p-value, median, 95% range, Welch's t-test, slippage, independent, clusters) even after I wrote "short answer please", and one took 120 seconds. I read only the first 2-3 lines.

Would I trust a number from Strata? The chat: mostly yes — it gave consistent figures across turns and admitted the page error when I asked. The result pages: NO. The page I was sent showed "+14.79%" average and "-207.82%" for one ordinary day — for a trader this looks like a broken app, and I only found out it was dollars because I asked. It also says "every session could be judged" next to a session in group "none". And the assistant's fix ("read every % as $") is itself wrong for the win-percent numbers on the same page. If I had not asked, I would have left thinking the app is broken, or worse, thinking 1% gap downs earn 14.79% a day.

Top things to fix for someone like me:
1. A result whose value is dollars must show "$" (or "per $10,000"), never "%". (serious, misleading)
2. Don't tell the user "every % is $" when the same page has real percents.
3. Fix "every session could be judged" vs a "none" session and 6,982 vs 6,983.
4. Short answers when asked; no p-value / median / t-test words in the chat without plain meaning.
5. Table cut on the right at normal window width; long group names wrap over row lines.
