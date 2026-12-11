# Strategy comparer (engineer, wants a grid of 0DTE variants) — notes

## Turn 1 — first look (http://127.0.0.1:8842)

- Home (/): clear headline "Ask what the market has done before." and a plain notice that the assistant is off in this copy. Example "Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30" is exactly my kind of thing. Good: it says up front that intraday option prices are recorded trades with no bid/ask, so 0DTE spread is unknown and slippage is charged instead. Honest, useful.
- Nothing on the home page or the Tools menu says "grid", "sweep", "variants" or "parameter". Tools menu (click "Tools") has Backtests, Forward validation, Experiment registry, Strategy IDE, Visual builder; no obvious "run a grid" entry. I expect I must ask the assistant.
- Library (/library): 361 entries. Every older result carries a long grey "out of date" paragraph ("It was calculated by engine 7.1.0; the engine is now 7.2.3. May be affected: ..."). On the Backtests filter, each card repeats ~80 words of engine-version caveats. Noise: I stop reading them by the third card. Expected: one short badge, details on click.
- Compare: tick boxes on backtests, then "Compare (3)" appears top right. Works, fast (page loaded in <1 s). /compare?ids=12c8f11b3093,9c6fe6a95730,a3284eff6108
  - Headline "3 strategies over 36 common sessions, 2 Aug 2024 to 25 Nov 2026" — good, says up front it restricts to common sessions; toggle "Each strategy's own full history".
  - Names are awful: "Strategy E's sessions: Strategy D" etc. On the equity chart the right-edge labels are truncated to "Strategy E's sessions: S" for all three lines: identical, useless. With 12 variants this will be unreadable.
  - "Side by side" table: Trades, Before costs, Costs, After costs, Profitable, Average trade, Best trade, Worst trade, Largest fall; sortable. Good.
  - "Do the costs decide it?": re-prices at other commission/slippage without re-running. Very good.
  - "Is one really better than another?": pairwise, each with a 95% range and "That could well be chance". Good plain wording. 3 pairs -> with 12 variants that is 66 pair paragraphs; worry it will be a wall.
  - Only at the very bottom, "What to keep in mind": "3 pairs were tested; the chances given for them allow for that (Holm's adjustment)". Good that it exists, but it is buried below the month heatmaps, and it is about the pairs shown, not about "I picked the top one out of N after looking". Unclear whether the 95% ranges in the pair sentences are the adjusted ones.
  - Full-page screenshot only captured the first screen (page scrolls inside a container) — not a user issue, just my tooling.
- Experiment registry (/registry): counts "435 configurations, 947 evaluations", "EVALUATED MORE THAN ONCE 100", holdouts "untouched / already seen / contaminated". Shows the app counts repeated looks — exactly the "best of many" concern. But jargon ("ret_1", "dist_high252", "v34 - Changed kind, structure, dte", "◈ no") I cannot decode.

First question to the assistant: a 12-variant grid (4 entry times x 3 stop levels).

## Turn 8 — the 12-variant grid came back (assistant took 185 s; it says the batch itself ran in 2 min 59 s)

Answer itself: first sentence answers me ("All twelve versions lost money after costs. The one that lost least was enter at 11:00 with the 50% stop"), and it says straight out "It is not really better than the others" with the 66-pair adjustment, the top-two gap ($0.16 a session, range -$8.02 to $8.34), and that on the 711 common sessions the 10:30 version is actually ahead. That is exactly the honest answer I wanted; the "it hangs on one trade" ($4,113.02 best trade; -$6,250.97 without it) is the killer fact. Good. Slippage decomposition and break-even 1.9% are useful.

Comparison page /compare?ids=2673b7d9d813,...,c076ba88a713 (loaded in ~2 s):
- Names are now readable ("11:00 entry, -50% stop") — big improvement over turn 1.
- BLOCKER for me: "Only eight lines can be told apart: the last 4 appear in the tables, not in the charts." The last 4 are 10:30 no stop, 11:00 -25%, 11:00 -50%, 11:00 no stop — so THE WINNER (11:00 -50%) is not on the equity chart, not in the slippage bars, not in the trade histograms. Screenshot t8_cmp1.png.
- "Compare fewer to draw them" does not work: I switched off 09:45 -25%, 09:45 -50%, 10:00 -25%, 10:00 -50% (header changed to "8 strategies over 711 common sessions") but the chart then drew only 4 lines and the same message still said "the last 4 appear in the tables, not in the charts"; the 11:00 lines stayed undrawn (t8_toggled.png). The 8-line cap follows the original order, not what is switched on. The only way to see the winner's curve is to rebuild the address by hand.
- Colours: 09:45 -50% (orange) and 10:30 -50% (salmon red) are hard to tell apart on the chart.
- Pair matrix ("Is one really better than another?"): 66 cells with a small range line each, row minus column. Compact and good, much better than 66 paragraphs. But it is wider than the page: the right-hand columns are clipped ("10:30 entr" cut off, t8_pairs.png) until you click a cell and it scrolls sideways. No visible scroll hint. No cell is highlighted as significant (correct, none are), but nothing in the matrix itself says "none of these 66 survives"; that sentence lives only at the very bottom ("66 pairs were tested; ... (Holm's adjustment)").
- Clicking +$0.16 gives the sentence "Over the 712 sessions both traded, 10:30 entry, -50% stop made $0.16 a session more than 11:00 entry, -50% stop ... That could well be chance" — clear.
- "Do the costs decide it?": the per-strategy slippage bars are titled "at $0.00 a contract (the tests were run at $0.65 a contract, which is not one of the levels recalculated)". So the "3% slippage" bar for 10:30 -50% reads -$1,047.06 while the table above, also at 3% slippage, says -$1,971.36. Two different numbers for "3% slippage" on one page; I had to read the small print to see why. $0.65 should simply be one of the levels when it is what I ran at.
- Nowhere on the compare page: "you are looking at the best of 12 after the fact; the top one is expected to look good by chance". The pairwise test is there, but the selection warning is only in the assistant's text.

Winner's own page /r/993c72e3abcb:
- Top of page: my whole batch question, then "stop out when it is worth half what was paid". It never says 11:00 entry at the top. The 10:30 -50% page /r/e132591921d0 has the identical header lines (t8_best.png vs t8_other.png). With 12 tabs open I cannot tell which version I am on without scrolling to "One setting of the rule".
- WRONG for a grid: "One setting of the rule ... Neighbouring settings were not run, so it does not show whether the outcome depends on these exact choices. Running a few of them and comparing is how to find out." The neighbouring settings WERE run, in the same batch, and the page does not know. It also does not say it was chosen as the best of twelve.
- "7 sessions in the period closed early: 7 entries not taken." followed by "7 sessions were skipped because the exit time does not exist ..." — reads like 14 skips; it is the same 7 (728 - 712 = 16 = 7+7+1+1, where the second 7 is the incomplete-records days). Confusing double mention.
- "6 from an earlier trade and 1 later than planned" — I don't know what "closed from an earlier trade" means.

Library: my 12 runs are not at the top (newer entries from elsewhere), fine.

Next: speed of asking again (is a repeat instant?) and the 12 at lower slippage.

## Turn 9 — repeat speed, and the twelve at 1% and 2% slippage (assistant took 420 s in all)

The answer:
- First sentence answers the speed question: "Running the same twelve again was instant: 4.5 seconds, compared with 2 minutes 59 seconds the first time." Exactly what I wanted to know. Library search for "11:00" shows 36 entries (3 groups of 12), so the repeat does not seem to have piled 12 duplicate entries into the library. Good.
- Honest correction, which I value: "Last time I said I could re-price these without running them again. That turned out to be only partly true. The quick re-pricing works only at fixed commissions of $0, $0.35, $0.70 and $1.00, not your $0.65." But the consequence is a product gap: my own commission, the one every test was run at, is not one of the re-pricing levels, so 1% and 2% cost me 2 min 51 s + 2 min 42 s of fresh runs instead of an instant re-price. The compare page says the same in small print: "at $0.00 a contract (the tests were run at $0.65 a contract, which is not one of the levels recalculated)".
- Verdict "the best one is still most likely just the luckiest of twelve" is backed with: leader flips with costs (11:00/50% at 3%, 10:30/50% at 1% and 2%), top two differ by $0.58 a session (range -$7.78 to $8.94), none of 66 pairs survives, winner loses money without its single best trade (-$1,544.90), and 2026 lost money for all three profitable versions. That is the answer an honest quant would give. 
- One garbled line: "The 50% stop beats no stop at 11:00 by $6.53 a session at 1% (range $1.44 to $11.39 at 3%, $1.44 to $11.62 here)." Two ranges, two cost levels, in one parenthesis — I had to reread it. The page itself says it cleanly (below).

1% comparison page /compare?ids=b1e31b30176b,...,3df443612606 (loaded in ~1.9 s), t9_cmp1.png:
- Names are now short and readable: "09:45 stop 25%" ... "11:00 no stop". Good, better than turn 8.
- STILL BROKEN, same as turn 8: "Only eight lines can be told apart: the last 4 appear in the tables, not in the charts." At 1% the three profitable versions are 10:30 stop 50%, 11:00 stop 50%, 11:00 stop 25% — two of the three are not drawn. I switched off 09:45 stop 25%, 09:45 stop 50%, 10:00 stop 25%, 10:00 stop 50% (header becomes "8 strategies over 711 common sessions") and the chart drew FOUR lines (09:45 no stop, 10:00 no stop, 10:30 stop 25%, 10:30 stop 50%); the 11:00 lines stay undrawn and the same message stays (t9_toggled.png). "Compare fewer to draw them" is advice the page itself does not honour. The address does not change when toggling either, so I cannot share the reduced view.
- "Add or remove" takes me to the whole Library (/library, t9_addremove.png), leaving the comparison; no sign it remembers what I was comparing.
- Pair cell sentences are excellent. 11:00 stop 50% against 11:00 no stop: "On its own the difference looks unlikely to be chance (its 95% range, $1.44 to $11.62 a session, does not include zero), but 66 pairs were compared here, and allowing for that, one this large somewhere among them would come up about 79 times in 100 with no real difference: it could be chance." (t9_cell.png). That is precisely the best-of-many warning I came for, in plain words. It only appears when I click a cell, though; the matrix itself does not mark which cells look "significant alone".
- 10:30 stop 50% vs 11:00 stop 50%: "+$0.58 ... That could well be chance ... (-$7.78 to $8.94)". Matches the assistant.
- Cost bars still at $0.00 commission, so the "1% slippage" bar for 09:45 stop 25% reads -$1,162.43 while the table above (also 1% slippage, at $0.65) gives -$2,086.73. Two different "1% slippage" numbers on one page again.
- Still nothing at the top of the compare page saying "the top row was picked out of 12 after the fact".

2% comparison page /compare?ids=5b6d84281608,... (t9_cmp2.png, t9_cmp2_bottom.png): same layout, same 8-line cap. When I clicked into the lower part, the matrix row labels sat alone on the left with empty space where the cells should be (t9_cmp2_bottom.png): the wide matrix scrolled sideways and the labels no longer line up with any visible cells. Disorienting.

Leader page /r/31cafb0b8dbc (t9_leader.png):
- Top lines: my whole question, then "stop out when it is worth half what was paid". Again it does not say "10:30 entry" anywhere near the top; I only learn it in "One setting of the rule" far down. Same as turn 8.
- STILL WRONG for a grid: "One setting of the rule ... Neighbouring settings were not run, so it does not show whether the outcome depends on these exact choices." Eleven neighbouring settings were run, three times over now, and the leader is the leader precisely because it was picked from them. Nothing on the page says so.
- "At the costs the guide uses when none are given ($0.70 a contract each side and 3% slippage)" — what guide? I never saw a guide.
- Good: "Without its single best trade the result would be -$1,544.90 ... Removing one trade changes whether the test made or lost money." and the year table showing 2026 at -$597.47. Honest and prominent enough.
- "7 sessions in the period closed early: 7 entries not taken." immediately followed by "7 sessions were skipped because the exit time does not exist ... early" — same double mention as turn 8.

Library (/library, Backtests, t9_lib_bt.png):
- Each of my 36 runs shows the entire question as its title (two lines of serif text, truncated with "...") and then only "no stop" / "stop out when it is worth half what was paid" / "stop out when it is worth three quarters of what was paid". The entry time is not shown on any card. Inside the 2% group I cannot tell 09:45 no stop from 11:00 no stop without reading the dollar figures. For a grid this is the most important label and it is missing.
- "Made in one Claude Code session, through the MCP server." — I do not know what an MCP server is.
- Cards say "1 entry moment was left out because the strike asked for was never downloaded for that session" for the 11:00 versions. Honest, but "never downloaded" sounds like something I could fix; nothing tells me how.

Progress / cancelling: nothing in the pages shows a batch while it runs or offers a cancel. I only know the timings because the assistant told me. (Tools menu click landed me on an unrelated study page — my click hit a home-page link, not a menu item; not counting that against the app.)

Next: the real out-of-sample test — choose the winner using 2024–2025 only and see what it did in 2026.

## Turn 10 — the honest test: pick on 2024–25, check on 2026 (assistant took 420 s in all; it says the 24 runs took 2 min 25 s)

The answer:
- First sentence answers me exactly: "It fell back into the pack." The pick (11:00, 25% stop, +$3,046.14 in 2024–25) lost $2,345.06 in 2026 and came 7th of 12; the two 2026 leaders had been 9th and 11th. This is the test I actually care about and it was run and reported without spin. The table with both periods side by side, sorted by 2026, with "1 (the pick)" in bold, is the single most useful thing Strata has shown me in ten turns.
- The "why" is good and checkable on the pages: its 2024–25 profit hung on one $4,222.14 trade (without it -$1,176.00; page /r/df6ef2afadc6 says the same); 2024 only made $264.74; "53 times in 100 by chance" (page agrees); SPY +43.1% vs +3.0% (pages agree). The self-check ("10:30 with the 50% stop lost $597.47 in 2026 here. Last time's three-year run showed exactly the same figure") is the kind of thing that builds trust.
- The table I trust most exists ONLY in the chat. No page in Strata shows "chosen on period A, result on period B". I had to open two separate compare pages and line them up myself.
- Progress / cancel: the assistant says plainly "I can't do either ... I can't cancel it once it's running." Honest, but it means a 2.5-minute batch (7 minutes of waiting in all) is a black box. Nothing in the app showed me anything was running. The offer to "show you exactly how I've read a request before running it" is a reasonable substitute but not a cancel button.

2024–25 comparison /compare?ids=dfa2cc612867,... (t10_cmp2425.png, loaded in 1.6 s):
- Names now carry the period: "2024-25 11:00 -25% stop". Clear. Good.
- STILL BROKEN, and now it matters most: the pick (11:00 -25%) and the #3 (11:00 -50%) are in the "last 4" that are NOT drawn ("Only eight lines can be told apart: the last 4 appear in the tables, not in the charts"). On the page that is supposed to show the winner, the winner has no line.
- Table on 476 common sessions: 11:00 -25% $3,074.05, 10:30 -50% $2,677.79, 11:00 -50% $2,657.26 — same order as the assistant's (it used each strategy's own 477 trades: $3,046.14). The small gap is explained by the "Only the sessions all of them traded / Each strategy's own full history" switch. OK.
- The chart shows one session in spring 2025 where the 10:30 -50% line jumps by ~$3,500 in a day. Seeing that jump is honest and useful: one day made the year.

2026 comparison /compare?ids=c77c6c692675,... (t10_cmp26.png):
- On the page's default (235 common sessions) the 2026 leader is 09:45 -50% ($275.61) ahead of 09:45 -25% ($233.04); the assistant's table (own 236 trades) has 09:45 -25% first (+$145.12) and 09:45 -50% second. Dropping one session (5 Nov 2026) swaps the top two and moves 09:45 no stop from -$2,024.96 to -$1,749.93. That actually reinforces the point (rankings are fragile), but nothing on the page or in the answer warns that "1st" and "2nd" swap depending on which view you read. I noticed only because I compared numbers.
- CONFIRMED BUG: I switched off eight strategies, leaving 09:45 -25%, 10:30 -50%, 11:00 -25%, 11:00 -50%. Header changes to "4 strategies over 235 common sessions", but the chart draws only TWO lines (09:45 -25% and 10:30 -50%). Both 11:00 versions, including the pick, are still undrawn and the "Only eight lines ... Compare fewer to draw them" text is still there (t10_cmp26_four.png). Following the page's own advice does not work. The address does not change either, so I cannot share the reduced view.
- Cost bars still recalculated at "$0.00 a contract (the tests were run at $0.65 a contract, which is not one of the levels recalculated)" — same gap as turn 9.

The pick's two result pages (/r/df6ef2afadc6 for 2024–25, /r/5b45294a1081 for 2026; t10_pick2425.png, t10_pick26.png):
- Both have the SAME heading text: "Pretend it's the start of 2026: pick the best of the twelve on 2024 and 2025 only ...". On the 2026 page this reads as if the page were the 2024–25 selection. Neither heading says "11:00 entry" or which period; the first line I see is "stop out when it is worth three quarters of what was paid". The period is only in the big sentence ("Over 235 trades from 1 Jan 2026 ...").
- "from 1 Jan 2026" — a market holiday; first trade is 2 Jan. Small, but on a page this precise it jars.
- STILL WRONG on both pages: "One setting of the rule ... Neighbouring settings were not run, so it does not show whether the outcome depends on these exact choices." Eleven neighbours were run, twice, and this page is literally the one picked as best of them. The page should say "picked as the best of 12 on 2024–25", and the 2026 page should say "this is the out-of-sample check of that pick".
- Good and honest: "386 stop · 91 planned closing time" (2024–25) and "204 stop · 31" (2026): the 25% stop fires on most trades. "Removing one trade changes whether the test made or lost money." Year table 2024 +$264.74 / 2025 +$2,781.40, then "Every year went the same way as the whole" — technically true, but it hides that 2024 was flat; the assistant said it better.
- "At the costs the guide uses when none are given" — still no idea what "the guide" is.

Speed overall: 24 new runs in 2 min 25 s (about 6 s each) is acceptable for a batch. Repeat of identical runs was 4.5 s last turn. Compare pages open in 1–2 s. But the total wait per question (7 minutes here, every turn 5–7 minutes) is long, with nothing to watch.

## Overall verdict

Would I come back tomorrow? Yes, for the assistant's answers. Across ten turns it did the thing I most needed and least expected: it stopped me from fooling myself. It told me the leader flips with costs, that none of 66 pairs survives allowing for many comparisons, that the winner rests on one trade, and finally ran the out-of-sample test and reported plainly that my pick fell to 7th of 12. It corrected its own earlier over-claim (re-pricing only at $0, $0.35, $0.70, $1.00). That is rarer than a pretty chart.

Would I trust a number from Strata? A single figure, mostly yes: every number I cross-checked between answer, result pages and compare pages agreed to the cent, and the differences I found (476 vs 477, 235 vs 236 sessions) were explained by a visible switch. What I would NOT trust is the app's own pages to tell me the right story about a grid without the assistant:
1. The comparison chart cannot draw strategies 9–12, even when only 4 are switched on — the winner of my grid was never drawn on any compare page.
2. Every result page says "Neighbouring settings were not run" even when it is one of 12 and was picked as the best — the exact best-of-many warning I came for is contradicted by the page.
3. No page shows "chosen on period A, tested on period B"; the walk-forward table exists only in chat.
4. No progress, no cancel, 5–7 minutes per question with nothing to look at.
5. Cost recalculation does not include my own $0.65 commission, so the "Do the costs decide it?" section shows a second, different set of "1% slippage" numbers on the same page.
6. Labels: result pages and library cards hide the entry time (the main grid dimension) behind the whole question text; jargon leaks ("MCP server", "the guide", "keep_times").

Net: the reasoning layer earns trust; the comparison screens need the four fixes above before I would use them without the assistant holding my hand.
