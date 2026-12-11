# Swing trader (QQQ/IWM follow-through) — notes

## Turn 1: first look around (http://127.0.0.1:8842)

Home (/): Clean, calm, no sales talk. Headline "Ask what the market has done before." and the list of stored history (QQQ daily since 1999, IWM since 2000) tells me right away my question is in range. The banner says the assistant is off in this copy; fine, I ask via the harness.
- Bell with "19" top right: no idea what it is; never explained.
- Recent research on the home page carries long "out of date" paragraphs, e.g. "a small expected count now gets the exact test instead of the normal approximation", "its range now comes from blocks three times the outcome's window ... it gets no z-test". That's statistician talk. For me it reads as noise and makes me less sure whether older results can be trusted at all.

Library (/library): "361 entries", search box, tabs All/Studies/Backtests/Conversations. Readable. The same jargon "out of date" text repeats under every entry, making the list a wall of text.

Discover (/discover): sat on "Counting what the lab has recorded…" and "Reading the findings…" after 2 s; filled in after ~10 s. Says "Nothing has survived historical validation ... 168 hypothesis families and 18,944 configurations". Honest, I like that it admits nothing worked. But "hypothesis families", "holdout", "protocol's order" is not my language.

Opened a saved study close to my question: "How often does SPY close green after being down at least 1% the previous day?" (/i/ce1090fb14db3, then Open -> /r/6af032d47cd7)
- Good: first thing is "55.6% / 600 of 1,080 sessions" and then plainly "chance alone would give a gap this large about 15 times in 100" and later "So a gap this size could easily be luck." That's the straight talk I want.
- Year-by-year bar chart on /i/ce1090fb14db3: some bars have NO year under them (the tallest bar, between 2002 and 2007, and one between 2007 and 2009). Only "Show as table" told me those are 2003 (75.7%) and 2008 (48.7%). An unlabeled tallest bar is exactly the one I'd want to know about.
- Same result, two cutoffs: the short view says "years of 30 sessions or more", the full page says "Among the years with 20 or more sessions". Which is it?
- The short view (/i/...) does not say the result is out of date; the full page (/r/...) does. Inconsistent.
- "Which sessions were these?" list: only Date / Day / Happened yes/no. No size of the drop, no next-day %. I have to click each day to see a number.
- Clicked 15 Mar 1993: side panel shows one line of O/H/L/C and "No one-minute bars are stored for this session, so there are no candles to draw". I read daily charts; the daily bars ARE stored (it just quoted them), so why no daily chart of the days around it? I can't see the setup day or the follow-through.
- "Change and run again": Symbol drop-down SPY/QQQ/IWM is great and obvious. But the numbers are labeled "Condition 1, right side: value (compared with <=)" with "-1" and "Measure right side: value (compared with >)" with "0", plus "Edit the plan as JSON". I can guess -1 means -1%, but I'm guessing. Not my language.

Next: asking the assistant my QQQ question.

## Turn 2: the QQQ answer and its four result pages

Assistant answer (160 s): first sentence "neither move reliably keeps going" answers me straight. Gap up >=1%: next day higher 303 of 599 (50.6%) vs 54.6% on other days. Down day >=2%: fell again next day 280 of 608 (46.1%) vs 45.1%. It separates "bounced more often" from "bounced more than usual", which is exactly the trap I'd fall into. Good, honest, no hype. Too long though (a wall of bullets), and a few problems:
- Several numbers it quotes are NOT on any of the four pages: "next day was up on 53.5%", "higher after 5 days on 55.7%", "-18.91% to +20.42%", "95% range for the average +0.15% to +1.13%", "Five days starting on any day averaged +0.24%". The pages only show "The average was 0.64% and the median 0.67%" even though the measure's own description promises "standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles, and how often it is above, below and exactly at zero". So I can't check them.
- Year swings: it quotes "8 of 8 in 2012" and "1 of 8 (12.5%) in 2019" as the extremes. The page itself says only years with 20+ sessions count and that "a share from so few says little" (page: 31.4% in 2022 to 65.0% in 2003). The answer picked the most dramatic tiny years.

Result pages:
- All four pages carry the same title (my whole two-part question). /r/25edbae8b06b and /r/daba91dbec4d have no line saying which half (gap up or down day) they are; I had to read "What was counted". The 5-day pages do get a subtitle ("the close is at least 2% below the previous close · how often the close five sessions later is below this…", cut off).
- /r/25edbae8b06b: big "50.6%", then the big serif sentence talks about a "second measure ... 3.7 points higher". Higher than what? Than the 50.6%, not than normal days. Reads like good news when it isn't. The comparison bar "Every session, these included 54.3%" happens to equal the 2-day figure 54.3%, very easy to mix up.
- /r/9fda64fb38d5: the biggest sentence on the page is "whole 3-week blocks taken as the independent draws, 250 of them, with a cluster-robust standard error". Meaningless to me, in the most prominent spot.
- /r/daba91dbec4d: "46.1% ... came to 46.2%: 0.2 points higher" - looks like bad arithmetic to me (rounding).
- Year chart (/r/9fda64fb38d5) again leaves every other bar unlabeled: 2004 (one of the tallest), 2008, 2020, 2022 have no year under them, and 2020 and 2022 are exactly the years the text names. The year table works but the first column runs year and count together ("1999 39") with no header.
- List of sessions: Date / Day / Happened only. No size of the move, no next-days %. Starts in 1999, no way I found to sort or jump to 2020 (clicking the "Date" header does nothing).
- One day (19 Mar 1999, down-day list): "Counted as yes: it happened on this session" then shows the DOWN day's OHLC (-2.56%). But "yes" is about the next day, which is not shown at all. "Next day >" goes to the next date in the list (23 Mar 1999), not the next trading day (22 Mar), which is the day I actually want to see. Still no daily chart around the day.
- Change and run again (on /r/25edbae8b06b): switched Symbol to IWM, "Check what it would calculate" gave a plain sentence ("On IWM, over the whole stored history (2000-05-26 to 2026-12-10), on sessions where the open is at least 1% above the previous close: how often the next session closes above...") - clear, I liked it. Run it -> new page /r/35320e290857 in about 3 s. IWM gap up: next day higher 257 of 488 (52.7%) vs 52.8% on every session; "about 94 times in 100 by chance". But the new page's title still reads "When QQQ has a big move..." with "(changed: symbol: QQQ → IWM)" tacked on, plus a long "Run again from <the whole question again>" line. Clumsy: the headline names the wrong ticker.

Next: asking for IWM the same way (both halves) and how it compares with QQQ.

## Turn 3: the IWM answer, its four pages, and my own 3% re-run

Assistant answer (19.5 s, much faster than the 160 s QQQ one). First sentence "IWM acts like QQQ. Neither one reliably keeps going after these moves." answers both parts. The core figures check out on the pages: gap up next day 257 of 488 = 52.7% vs 52.9% on other days, "about 94 times in 100" (/r/7299c407bfaa); down day next day 217 of 456 = 47.6% vs 46.8%, "about 75 times in 100" (/r/36d02d654a89); 5-day 55.9% (51.1% to 60.8%) and 43.2% (38.0% to 48.5%); averages -0.10%/0.08%, 0.03%/0.42%, 0.21%/0.16%, 0.49%/0.58%. Saying outright "No formal test of the difference was possible" because the funds overlap is honest and I appreciate it.

BUT I asked in plain words: "only give me numbers I can find on the result pages." It still gave many I cannot find on any of the four pages:
- the bracketed "other days" figures for 2, 3 and 4 days on gap ups (53.6%, 54.0%, 54.8%) and down days (46.3%, 45.8%, 45.5%). The pages show the "other days" figure only for 1 day and 5 days.
- "Five days starting on any day averaged +0.18%"
- "the next day was up on 52.2% of these days", "After 5 days IWM was higher on 56.4%", "95% range for that average is -0.04% to +1.02%"
- "the 5-day changes ran from -24.00% to +22.87%"
- the QQQ "+0.15% to +1.13%" range (also not on the QQQ pages last turn)
- the by-year extremes "3 of 9 (33.3%) in 2019 to 6 of 8 (75.0%) in 2013" and "0 of 5 in 2013 to 6 of 9 (66.7%) in 2004". The pages say, for years with 20+ sessions, "34.8% in 2002 (8 of 23) to 71.4% in 2021 (15 of 21)" and "37.5% in 2011 (12 of 32) to 62.9% in 2022 (22 of 35)", and warn "a share from so few says little". Same cherry-picking of tiny years as last turn, after I asked it not to.
- Also shorter? Barely. Still ~30 lines.
- The key "IWM rebound range reaches below zero, QQQ's stays above" conclusion rests entirely on two ranges that are on neither page. That's the one comparison that sounded like an actual difference, and I can't check it.

Pages:
- All four titles are my whole question incl. "Does IWM behave differently from QQQ?", although each page is IWM only and answers one quarter of it.
- /r/7299c407bfaa subtitle: "the same plan as 35320e290857, run again". Meaningless code to me. (35320e290857 is the IWM page I made myself last turn; the assistant evidently re-ran mine. Fine, but say it in words.)
- /r/36d02d654a89 (down days, 1-4 days) has NO subtitle at all, the 5-day pages do. Same inconsistency as with QQQ.
- Filter tabs: gap-up list says "All / Yes / No", down-day list says "Counted / Yes / No / Not known". Different words for the same thing.
- /r/b6af89998c33 and /r/d7b7960a7c08: the big serif sentence is "whole 3-week blocks taken as the independent draws, 240 of them, with a cluster-robust standard error". Still the most prominent words on the page and still gibberish to me.
- The average-move sections still only give average and median, though each promises "standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles, and how often it is above, below and exactly at zero". That's exactly where the answer's extra numbers must have come from; the page hides them.

My own re-run: on /r/36d02d654a89 "Change and run again", changed "Condition 1, right side: value (compared with <=)" from -2 to -3 (I guessed that's the 2%). "Check what it would calculate" said plainly "on sessions where the close is at least 3% below the previous close" - that confirmed my guess, good. "Run it" gave /r/cf16108870fd in about 3 s: after a 3% down day IWM fell again the next day only 65 of 157 = 41.4% (95% range 34.0% to 49.2%) vs 47.0% other days, "about 17 times in 100 by chance". Interesting lean toward a bounce, but small sample.
- Its headline still says "has a down day of 2% or more ... (changed: condition 1, right side: value (compared with <=): -2 → -3)". The headline contradicts the page; the subtitle "the close is at least 3% below the previous close" is the only correct line.
- One day (17 Sep 2001, "yes"): panel shows only that day's -4.95% and "No one-minute bars are stored ... the line above is its daily record". "yes" is about 18 Sep, which isn't shown. Still no daily chart around the day. Same as last turn.

Next: asking whether the bounce after a 3% down day is real, for QQQ and IWM, with average moves vs normal days.

## Turn 4 (last): is the bounce after a 3% down day real? QQQ and IWM

Answer: first sentence answers me directly ("QQQ shows no real bounce after a 3% down day. IWM shows a larger next-day gain than an ordinary day, but the evidence is weak and could still be luck."). It confirmed my own 41.4% / 65 of 157 figure. The "Real or luck?" part is the best thing Strata has told me in four turns: it says the 3% cut-off was picked after looking at the 2% result, that volatile days cluster, and that the 2% IWM result didn't show it. That's the honest caveat a good trading buddy would give. No sales pitch. The format (per fund, 1 day / 5 days / average) was exactly what I asked for.

Checked against the pages:
- On the pages: QQQ 151 of 281 = 53.7% vs 54.3% other days, "about 85 times in 100" (/r/be353171348f); 5 days 56.6% (159 of 281); average +0.34% / median 0.24%, 5-day 0.63% / 0.69%. IWM 91 of 157 = 58.0% vs 52.7%, "about 19 times in 100" (/r/ca21b4877335); 5 days 58.6%; 0.54% / 0.43%, 0.74% / 1.18%. Average vs other days: QQQ +0.34% vs +0.04% (median 0.11%), "about 12 times in 100" (/r/59b4e308c5e2); IWM +0.54% vs +0.02% (median 0.09%), "about 3 times in 100" (/r/16001d80e367). All match.
- NOT on any of the four pages, for the fourth time after I asked: the 5-day "other days" figures (QQQ 57.2%, IWM 54.6%) and the 5-day "all days" averages (QQQ +0.24% median +0.48%, IWM +0.18% median +0.31%). These are the yardsticks for the 5-day half of my question, the part a swing trader cares about most, and I can't check them. The 5-day pages only compare the 5-day share with the 1-day share ("58.6% ... 0.6 points higher"), which is not the comparison I need. It did leave out the year swings and ranges this time, as I asked, so it improved, but the rule "if a number isn't on a result page, leave it out" was still broken.

Errors on the pages themselves:
- /r/ca21b4877335 (IWM): "On every session that could be judged, without the conditions, it was 52.8% of 6,673: 5.2 points lower." On first read I took this to mean the 3% down days were 5.2 points LOWER, the opposite of the bar chart (58.0% vs 52.8%). Reading it again, the subject is "every session", so it means the ordinary days are 5.2 lower. Technically right, but it is written backwards from how I think: the sentence is about my down days, and I read it as about them. The QQQ page does the same ("54.3% ... 0.6 points higher" = ordinary days higher). Say "the down days were 5.2 points higher than every session" instead.
- Same page: "Among the years with 20 or more sessions it ran from 57.1% in 2008 (16 of 28) to 57.1% in 2008 (16 of 28)." A range from one year to the same year. Looks broken.
- Both 1-and-5-day pages still put "whole 3-week blocks taken as the independent draws, ... with a cluster-robust standard error" in the 5-day section, and still promise "standard deviation, smallest and largest values and 10th, 25th, 75th, and 90th percentiles" for the averages but show only average and median.
- Titles: these two pages carry my full question about both funds again; neither page says in its heading which fund it is. I had to read the list of days (IWM starts in 2000) or the footer to tell.

Good: /r/16001d80e367 and /r/59b4e308c5e2, the average-against-other-days pages. Title in plain words ("Is the average next-day move after a 3% down day on IWM different from an ordinary day, or is it luck?"), headline sentence "3% down days: an average of +0.54% (157 sessions). all other days: an average of +0.02%", a clean table with sessions, average, range, median, % above zero, and a verdict in my language: "Luck gives a gap this size now and then, so it is a hint at most." This is the page I wanted from day one. (Small thing: "all other days" in lower case at the start of a sentence.)

But its list of days on that page: 6,674 rows, every session, no filter to show only the 157 down days. And the "Value" next to a date is the NEXT day's move, never labelled as such: the 22 Mar 1999 row says -3.52%, which is actually 23 Mar's drop. One day (22 Jun 2000, IWM): "Value: -0.67%" then "close $51.25: -3.02% from the previous close". Two numbers, no word that the -0.67% is 23 Jun. Here "Next day >" goes to the next trading day (this list has every day), which is better than before. Still no daily chart around the day, four turns in a row.

Library (/library): "457 entries", newest first; the top entries are SPY 0DTE option backtests and a gap-down list I didn't make. My own research is buried below; I'd need search or a filter by symbol to find my QQQ work tomorrow.

## Overall verdict

Would I come back tomorrow? Probably yes, cautiously. Strata answered the actual trading question (QQQ: no edge after big down days or gaps; IWM: maybe a small next-day bounce after 3%+ drops, weak, possibly a fluke from my own cut-off fishing), and it was willing to tell me "could easily be luck" instead of selling me a pattern. The plain-English "Check what it would calculate" and "Change and run again" in about 3 seconds is genuinely useful; I changed 2% to 3% myself without help.

Would I trust a number from Strata? A number printed in the big headline or in a table on a result page, mostly yes: every one I checked matched the answer, and the pages say they were calculated twice. A number that only appears in the assistant's answer, no: four turns in a row it gave me figures that are on no page, even after I explicitly asked it not to. And the result pages' wording trips me up: "52.8% ...: 5.2 points lower" made me think for a minute the page contradicted its own chart (it compares the ordinary days to mine, backwards from how I read), and a year range "from 57.1% in 2008 ... to 57.1% in 2008" looks broken. Little things like that make me re-check every line myself.

What would make me a regular: every number in the answer on a page, a 5-day "ordinary day" comparison on the page, headlines that name the fund and the condition I actually ran, the next day's move labelled as such, a filter to show only the qualifying days, and a daily chart around a chosen day.
