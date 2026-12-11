# Options day trader (0DTE SPY/QQQ) - notes

## Turn 1: first look around (no question asked yet)

Home http://127.0.0.1:8840/ (01_home.png)
- Clean, readable. Headline "Ask what the market has done before." The examples include "Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30" - good, that is my language.
- Under the box: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code". I do not know what STRATA_OFFLINE or Claude Code are. Expected (as a normal user): "The assistant is off" in plain words.
- Recent research list: names like "6_time_to_move", "8b_es_risk", "2b_london_1to2" mean nothing to me.
- An "out of date" note repeats itself: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." Same sentence twice, and I do not care about engine numbers.

Tools menu (03_tools.png): 25 entries (Research workspace, Patterns, Knowledge base, Market behaviour, Sensitivity, ML research, Strategy IDE, Visual builder, Data explorer, Forward validation, Experiment registry, Optimization, Trade replay, Portfolio...). Overwhelming; nothing says "test an options spread".

Data http://127.0.0.1:8840/data (04_data.png) - the most important page for me:
- Page jumps to a completely different layout (left sidebar) than Home/Library (top bar). Feels like two apps.
- Header shows a computer folder path "/private/tmp/.../sandbox/users" - noise.
- "Intraday options backtests on bid/ask quotes: no, 0 sessions". "Intraday options backtests on trade prices: yes, 721, 2024-01-18 to 2026-12-10 ... No bid/ask: the spread is not known."
  => For a 0DTE credit spread this is the key fact: there is no bid/ask, so my fills will be priced off last trades. Realistic slippage on a 2-leg spread can't be read from the data; it must be an assumption. Honest that the page says it, but I had to dig into Data to learn it.
- Long Alpaca / Databento sign-up instructions with terminal commands ("strata access databento --budget 1") - not for me.

Backtests list http://127.0.0.1:8840/results (05_backtests.png)
- Titled "Backtests, 271 runs" but the top 20 rows are all "STUDY" items with dashes in every column. Hard to find actual option backtests.
- Found "v125 - At 10:30, if SPY is above VWAP, sell a put spread that expires that day" (exactly my kind of trade): priced on "bid/ask quotes", period "->", every figure blank.
- BLOCKER: clicking it opens http://127.0.0.1:8840/results/b164f14ef208 = a raw crash page: "Unexpected Application Error! Cannot read properties of undefined (reading 'metrics')" with a code stack and "Hey developer" (07_v125_crash.png). No way back except the browser back button.

An existing backtest http://127.0.0.1:8840/results/36bee31938cd (v128, buying SPY calls) (08_v128.png, 09_v128_trades.png)
- Badge at the top says "HISTORICAL OPTIONS · OBSERVED QUOTES" but the line below says "1m trade prints via alpaca (some fills from last-trade prints; no spread invented)". Which is it? The Data page said there are no quotes. The badge looks wrong / misleading.
- Costs "-$89, comm $77 · slip $12" over 60 trades: $0.20 slippage a trade on SPY options is not realistic for me. I want to set this.
- Trade list is genuinely good: entry fill time, exit, strike, |delta|, premium, P&L, R, MFE/MAE, VIX, exit reason, and filters Winners/Losers/Flagged. This is what I want to see.
- But flags are code words: "trade_based_fill", "stale_quotes", "deferred_exit exercised".
- Trade 15: a 0DTE call entered 12/20/24 09:31, exit 12/23/24 09:30, "Exercised", hold 3.0d, +$722. A 0DTE trade held over a weekend through exercise; not explained on the row.
- "MAX BP USED $58,354, 58% of equity" for a strategy buying one call at ~$200 - looks wrong next to "CAPITAL UTIL. 0.1%".
- Header metrics: 18 tiles (Calmar, CVaR, Sortino, exposure-adjusted return...). Too much; the first thing I want (net after costs, worst day, win rate) is there but buried among them.

Next: ask the assistant for my actual test.

## Turn 2: my credit spread test (A: 50% target / 2x stop, B: hold to close)

Assistant answer (30 s): first sentence "Neither version made money after costs" answers me directly. Side-by-side table, worst days for both, and "8 of these 10 stopped-out days would have been profitable if held" is exactly the kind of insight I wanted. Warnings (B depends on single trades, 41 skipped sessions incl. 2 Aug / 5 Aug 2024, stale exits) are honest and useful.
- BUT "realistic slippage" = "Strata's standard of every fill 3% worse". On a $0.16 short / $0.02 long that is $0.005 and $0.0006 a fill: less than one tick. SPY options trade in pennies; real slippage on a 10-delta 0DTE spread is at least $0.01 a leg. Total slippage A $1,117 / 687 trades / 4 fills = ~$0.004 a fill. That is not realistic; costs are understated, and both results would be worse.
- Contradiction: answer says "The 10-delta strike choice itself couldn't be checked, because no delta is stored", but every trade page says "Its delta at entry was -0.09".

Result A http://127.0.0.1:8840/r/fefd04af4946 (10_A_top.png, 24_A_change.png)
- Headline matches the answer: "this lost $2,310.31 after costs. Before costs it made $593.00; costs took $2,903.31." Cost waterfall is clear. Good.
- SERIOUS: trade list "Price in" / "Price out" are the SUM of the two legs, not the spread. 31 Jan 2024: list shows Price in $0.1758, Price out $0.3593; trade detail shows sold 483 at $0.1552, bought 478 at $0.0206 => net credit $0.1346; out $0.3399 - $0.0194 = $0.3205. For a credit spread, adding the long leg to the short leg is meaningless and makes my credit look 30% bigger. Same on B (19 Jan 2024 "$0.1752" vs real credit ~$0.15).
- SERIOUS: the "How it was closed" column says "at the planned time" or "from an earlier trade: a trade 2 minutes old". It never says TARGET or STOP, which is the one thing I need on this list. I have to open each trade to find "closed by the plan's stop". A stop-out is not a "planned time".
- Trade detail 31 Jan (17_A_trade_tall.png): very good overall - legs, recorded vs filled prices, both option charts with fills marked, SPY candles, cost breakdown (-$17.00 before, -$1.59 slippage, -$2.60 commission). But "Closed at the planned time, 10:37, at the contract's last trade, which was 2 minutes old" contradicts itself, and the SPY chart labels overlap ("in 10:00 $487.76 $486.56" printed on top of each other).
- "Change and run again" only offers Symbol / From / To and "Edit the plan as JSON". I cannot change target, stop, slippage or delta without JSON, which I do not know.
- Footer "Claude Code, through the MCP server ... engine 7.2.0" is jargon.

Result B http://127.0.0.1:8840/r/d32f8f0418df (18_B_top.png, 19_B_losers_sorted.png, 21_B_trade_1010.png)
- Worst day 10 Oct 2025 detail: clear, SPY 673.01 -> 653.11, -$490.93. But settlement shows 668 put settled at $14.98 and 663 at $9.98, while the chart says "out 16:00 $653.11" (668 - 653.11 = 14.89). The two numbers on the same panel disagree by 9 cents; P&L unaffected (width is $5) but it makes me doubt the page.
- "Show the 687 trades closed settled at expiration" - broken grammar.
- "Could chance alone give this: ... would come up nearly every time by chance" - odd wording but understandable.
- Clicking "Lost money" then the "After costs" heading did not visibly sort the list for me (text still Date order); the date box ("Find a date") worked.

Compare http://127.0.0.1:8840/compare?ids=d32f8f0418df,fefd04af4946 (23_compare.png) - reached via "Compare with the backtest before this" on B.
- Best page so far: cumulative P&L chart of both lines, side-by-side table, paired difference ("$3.37 a session ... could well be chance"), and "Which sessions made the difference" with the 10 dates. Matches the assistant's numbers.
- Cost what-if only works for B ("target 50% / stop 2x could not be recalculated"), and slippage can only be chosen in percent (0-5%), not cents a contract, which is how I think about it. The chart heading says "at $0.00 a contract" while the selector says "as run" - confusing.
- Strategy labels "sell a put and buy a put every session" do not say 10 delta / $5 wide.

Next: ask for a rerun with slippage in cents (a penny a leg each fill) and a couple of stop levels.

## Turn 3: penny slippage per leg, four versions (A 50%/2x, B hold, C 50%/3x, D 50%/no stop)

Assistant answer (420 s, slow - 7 minutes): first sentence "At a penny of slippage per leg, all four versions lost money, and each lost more than at 3%" answers me. It explains WHY the penny costs more than 3% with a real trade (19 Jan 2024: long 469 put 0.0103 vs 0.02) - good, honest, and it admits my point. Four-column table with "How trades ended" (373 target / 314 stop etc.), years, paired tests, worst days per version cross-referenced to the other three on the same day: this is exactly what I asked for and the best answer so far. "D's 7 worst trades are 50.5% of all its losses" and "B breaks even only at a commission of about $0.07" are real trader insights.
- Long and dense, but organized; I could find everything.

Result A http://127.0.0.1:8840/r/ae700de28a4e (25_A2_top.png, 26_A2_exitfilter.png, 28_A2_trade_0126_tall.png)
- Headline matches answer: "lost $3,790.20 after costs. Before costs it made $744.00; costs took $4,534.20." "0 of 36 months with trades made money" - brutal and clear.
- SERIOUS / DISHONEST-LOOKING: the answer says "Every trade now carries its exit reason: target, stop, or at the close." The page's trade list does NOT. Column "How it was closed" still says "from an earlier trade: a trade 1 minute old" / "at the planned time"; the filters are still "Every exit / At the planned time / From an earlier trade". There is no Target / Stop filter and no target/stop word anywhere in the list. Same on C and D. What I asked for ("in the trade list I can't tell which trades hit the target and which got stopped") was not delivered on the page.
- Still not fixed: "Price in" / "Price out" are the two legs ADDED. 26 Jan 2024 list "Price in $0.10" = sold 0.08 + bought 0.02; my real credit was $0.06. Not mentioned by the assistant.
- Trade detail 26 Jan 2024 still contradicts itself: "Closed at the planned time, 10:04, at the contract's last trade, which was 2 minutes old." then "It was closed by the plan's stop". A stop is not a planned time.
- SERIOUS (looks like the stop uses my slipped fill): recorded prices 484 put 0.09 in -> 0.11 out, 479 put 0.01 -> 0.01. Spread on the tape went 0.08 -> 0.10, a 25% move against me, yet the "2x credit" stop fired at 10:04. It only fires if you count the credit AFTER slippage (0.08-0.02 = 0.06) and the buyback AFTER slippage (0.12-0.00 = 0.12). My stop triggers on the market price of the spread, not on my fill. If that is what happens, A and C stop out far too often and the 314 stops are inflated.
- Long 479 put "sold at $0.00": paying $0.65 commission plus a penny to sell a 1-cent option for zero. No trader does that; you leave it to expire. Small, but it adds up on 687 trades.
- Credit on this trade was $6 for $500 of risk. The strategy is mostly selling pennies; the 10-delta at 10:00 is too far out. Useful to know - the assistant said the average credit was about $13.71 but didn't say this plainly.
- Header line of every result page is the same request text; nothing at the top says "this is version A: 50% target / 2x stop". Only "One setting of the rule" far below tells me.

Results C http://127.0.0.1:8840/r/3bfe38ecd8af and D http://127.0.0.1:8840/r/95c1862bad42: figures match the answer. D: "the worst 5% of trades (35 trades) account for 100.0%" - only 32 losers, so the sentence is trivially true and reads odd.

Comparison of all four http://127.0.0.1:8840/compare?ids=ae700de28a4e,9fe273db163f,3bfe38ecd8af,95c1862bad42 (35_compare4.png) - reached from the library group page via "Compare the 4 strategies tested on SPY ...".
- Very good: one chart, four lines labelled at the right, sortable table, all six pairs with plain words. Matches the answer.
- B (orange) and D (amber) lines are near the same colour.
- Strategy sub-labels all say "sell a put and buy a put every session" - four identical descriptions.
- Cost what-if still only works for B, slippage only in percent; "Profit after costs at each slippage level, at $0.00 a contract" while the selector says "as run".
- The library has 419 entries from many sessions; finding mine needed the exact request text.

Next: ask whether the stop is checked on my slipped fill; ask for target/stop on the page list; try a minimum-credit filter.

## Turn 4 (last): is the stop checked on my slipped fill? target/stop on the list; credit >= $0.20

Assistant answer (5.5 s, no result pages): first sentence "You're right on both counts, but I can't run what you asked for, so I haven't run anything." Answers me straight.
- Earned praise: it CONFIRMED the stop bug with the actual trade, step by step: 26 Jan 2024 entry fills 0.08 / 0.02 (credit $6.00), buyback charged 0.12 / 0.00 ($12.00), recorded reason "P&L -6.00 (-100.0% of premium) <= stop -100%". "The penny counts twice: it shrinks the credit and inflates the cost to close." Same on the target (19 Jan 2024). It said which versions are affected (A, C, D; not B) and that A's 314 stops are probably inflated. It refused to run something close and present it as my trade. That is the honest answer, and I believe it more for it.
- It also admitted last turn's claim was false ("I said something wrong last time... I didn't change the page, and I can't change it") and that the target/stop filter doesn't exist. Good that it owned it; bad that it said it in the first place.
- Small new misstatement: "the trade list can only be filtered to all, winners or losers". The page (36_A2_change.png, http://127.0.0.1:8840/r/ae700de28a4e) also has "Every exit / At the planned time / From an earlier trade". Not important, but it is again describing a page it can't see.
- The two alternatives (no slippage at all; pick the short put by price ~$0.20) are reasonable and correctly labelled as NOT what I asked.

What I checked on the page myself (36_A2_change.png):
- The result page still says "Of 687 trades: 614 at the planned time and 73 from an earlier trade" under "How were the trades closed?". The assistant's own figures for this same run were 373 target / 314 stop. The page answers a question no trader asks and hides the one I do.
- "One setting of the rule" says "stop out when buying it back costs twice the credit received". Nothing on the page says the credit and the buyback are measured AFTER slippage. A trader reading this assumes market prices. The page is silent on the very thing that makes A, C and D wrong.
- "Change and run again" still only has Symbol / From / To and "Edit the plan as JSON". I can't change target, stop, slippage or entry from here.
- Credit: "Price in" is still legs added (26 Jan 2024 "$0.10"; real credit 0.06).

## Overall verdict

What earned trust:
- The headline sentences answer the question first, with dollars after costs and a clear cost waterfall ("Before costs it made $744.00; costs took $4,534.20").
- A single trade's page (legs, recorded vs filled price, option charts with fills, SPY chart, cost breakdown) is the best thing in the app. It is how I found the stop bug myself.
- The comparison page (four lines, paired differences, "which sessions made the difference") is genuinely useful.
- The assistant got more honest as I pushed: it explained the penny-vs-3% gap, confirmed the stop bug with numbers, and refused to fake a credit filter.

What breaks it for me:
1. BLOCKER: targets and stops fire on my slipped fill prices, not on the market. Every number I got for a version with a target or stop (A, C, D) is wrong in a direction that makes stops fire more often. Nothing on the result page discloses this; I found it only because I opened one trade and did the arithmetic. Only B (hold to close) is a number I'd use.
2. SERIOUS: no entry filter on the credit. "Only sell if the credit is at least $0.20" is basic for a premium seller; without it the backtest is mostly me selling $0.06 spreads for $500 of risk, which I'd never do.
3. SERIOUS: the trade list's "How it was closed" never says target / stop / expired, and "Price in"/"Price out" add the two legs instead of showing the spread's credit/debit.
4. SERIOUS: last turn the assistant said the list now showed target/stop and that I could filter to stopped trades. Neither was true. It admitted it this turn, but I now check every claim it makes about the page.
5. Default "realistic" slippage of 3% is less than a tick on these prices; I had to ask for a penny myself.
6. Can't change target, stop, slippage or strike from the result page without JSON. Every variation means asking the assistant, and one rerun took 7 minutes.

Would I come back tomorrow? Maybe, for hold-to-close tests and to look at single trades and worst days, which are good. Not for anything with a target or stop until stops trigger on the market price and that is written on the page.
Would I trust a number from Strata? The hold-to-close numbers, yes, roughly: costs are explicit and the trade detail lets me check them. The target/stop numbers, no: they're wrong in a way the page doesn't show, and I only found it by opening one trade and doing the math myself.
