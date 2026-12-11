# Premium seller (0DTE SPY put credit spread / iron condor) — notes

## Turn 1: first look around (no question asked yet)

- Home http://127.0.0.1:8842/ : headline "Ask what the market has done before." Clear. The small print says the thing I care most about, in plain words: "Intraday option prices are recorded trades, with no bid and ask, so the spread a 0DTE fill would have paid is not known: a backtest charges the slippage it is given instead." Honest and earned. But it is buried in a grey paragraph under the example list; for a 0DTE seller this is the headline.
- Home "Recent research" is a wall of "out of date" notices in engine-speak ("engine 7.1.0 ... exact test instead of the normal approximation", "blocks three times the outcome's window ... z-test"). One entry carries ~8 lines of this. I don't know what an engine version is; it reads as noise and makes me distrust every old number.
- Data http://127.0.0.1:8842/data (Readiness): first 1.5 s shows "market 0 B · results — " and an empty grey box under "Kinds of research, by symbol and period". Later it became "market 2.4 GB". A first glance says "you have no data". (screenshot 03-data.png)
- Data > Coverage: SPY option quotes with bid/ask are end-of-day only, 2020-01-02 → 2025-12-12. Intraday option data is "1m 2024-01-18 → 2026-12-10 · 728 sessions" of TRADE PRINTS, "stored selectively ... (no bid/ask)". So: about 3 years of 0DTE, prices = last trades, no spread. "Selectively" worries me: which strikes? A put 3-4 strikes OTM at 10:00 may have no print in that minute.
- The SPY quality report box says "End-of-day option quotes support entries and exits at the close only. Intraday entries, 0DTE trades and intraday option exits are refused rather than approximated." Read alone this says 0DTE is refused. The column next door says 1m trades exist. Contradictory to me; I can't tell whether my test can run at all.
- Coverage table is cut off on the right at 1480px wide ("728 sessi"), the "what this cannot answer" column is off-screen. (05-coverage.png)
- Option chain tab: a chain of 12 Dec 2025 EOD quotes. Deep ITM calls show IV 397.6% and the 400 put "0.00 / 0.01"; fine for EOD, but no way to see a 0DTE intraday chain, which is what I'd want to sanity-check fills.
- Library search "condor" http://127.0.0.1:8842/library : "v32 iron condor, 7DTE ... 50 trades, -$2,454.00 after costs, 4.0% of trades profitable". An iron condor winning 4% of the time is not believable; it smells like a broken test. v31 is identical to v32 to the cent.
- Opened "0DTE iron condor 12Δ" (365 trades, 72.9% profitable) → http://127.0.0.1:8842/results/3049a2d80a9c . The top shows a green badge "HISTORICAL OPTIONS · OBSERVED QUOTES" right next to a purple "SIMULATED" badge, and below: "Computed on SIMULATED sandbox symbols: performance reflects a simulated market, not history." The benchmark label reads "buy & hold DEMO". So this is fake-market data, but the library list gave no hint of that, and the green badge claims observed quotes. SERIOUS: a past result that looks like a real SPY 0DTE condor test is a simulation. (12-ic-result.png)
- That page itself is dense but useful to me: win rate 72.9%, avg win/loss "$11 / -$50", worst -$131, "COSTS -$4,983 comm $1,895 · slip $3,088" (costs > 2x the net loss — exactly the kind of thing I want to see up front). Costs line truncated "slip $3,…" in the tile.
- Library headlines are cut mid-word: "sell a put spread that expires that da", and the same notebook appears twice (18:04 and 18:06).
- Tools menu works (dropdown), a lot of options (Strategy IDE, Visual builder, Forward validation, Experiment registry...). Too many for me; the menu itself says "Not sure which one? Type the question into Ask instead", so I'll ask.

## Turn 2: the 0DTE put credit spread answer (asked in 160 s)

Answer's first sentence answers me: 714 days, 67.6% winners, lost $6,420.10, -$8.99 a trade, already -$904 before costs. Good, blunt, and the "how believable the fills are" section is the most honest thing I have seen in a backtester ("It has no bid or ask during the day, so it cannot test fills at the bid, the ask or the mid"). Commissions check out by hand: 714 x 4 fills x $0.65 = $1,856.40.

Result page http://127.0.0.1:8842/r/74f91bdd4fa0 (20-main.png):
- Headline and "Where did the money go?" waterfall (before costs -$904 / slippage -$3,659.70 / commissions -$1,856.40) are exactly what I want first. "there is no break-even cost: it loses before any cost" — clear and earned.
- The thing I asked for first — how much CREDIT I collect — is nowhere on the page as a number or a spread of values. In the trade table the "Price in" and "Price out" columns are cut off: "credit $0...." / "credit $1...." on every row (22-trades.png, 24-find.png). The single most important column for a premium seller is truncated at 1480 px. SERIOUS.
- "Price out" also says "credit $3...." for a buy-back that cost me money. Buying back a spread is a debit to me; calling it "credit" confuses.
- 231 losing trades but only 229 stops: so 2 profit-target exits lost money after costs (credit so small that commissions beat half of it). 5 Feb 2024 stopped at 10:04 for -$14.71. Nothing on the page tells me how many days I sold for pennies.
- Histogram x-axis ends "$67.69" while the best trade is "$67.04" (bin edge, cosmetic).
- Headline says "from 18 Jan 2024" but 18 Jan was a skipped day; the first trade is 19 Jan (the compare page says 19 Jan). Cosmetic.
- "What was skipped?" is plain and specific with dates. Good. "falls in a gap of the strikes stored for this session (no stored strike within half their usual spacing, or a count of strikes across the gap)" is wordy but I get it: they refused rather than swap contracts. I like that.
- First filter click "Lost money" in my first try hit something else on the page (the page has the phrase elsewhere); with the tab itself it worked: "231 of 714 trades".

One losing trade in full: 8 Apr 2025, "Trade 296" drawer (25-trade.png, 27-trade3.png, 28-trade4.png). Excellent: legs, recorded vs filled prices both ways ("Recorded in $3.47 / Filled in $3.3659 / Recorded out $6.86 / Filled out $7.0658"), each contract's own minute chart with fills marked, why it opened (520 put, delta -0.41), why it closed ("Closed when the plan's stop fired, 11:17, at a trade recorded in that minute"), and a before-costs/slippage/commission breakdown (-$142.00 / -$49.44 / -$2.60 = -$194.04). This earns trust.
- BUT it contradicts the assistant. The assistant wrote "In a fast drop the buy-back can land well past twice the credit, as on 8 Apr 2025." The drawer shows recorded credit 3.47-2.09 = $1.38 and recorded buy-back 6.86-4.06 = $2.80, i.e. the stop filled right at 2x ($2.76) on the recorded prices. The extra damage that day was the 3% slippage on bigger option prices ($49.44), not a late stop. The assistant's example is wrong/misleading.
- Also learned: on 8 Apr 2025 "3 strikes below" was a 0.41-delta put — basically at the money on a high-vol day. Fixed-strike-distance selling is a different risk every day; worth remembering.

Compare http://127.0.0.1:8842/compare?ids=74f91bdd4fa0,862ca67a3157 (29-compare.png): clear two-line chart, side-by-side table, top-10 differing sessions. But:
- It runs a significance test on "3% slippage vs no slippage": "unlikely to be chance alone ... did better on 0 of them". Of course slippage always costs; a p-value here is noise.
- The cost grid offers $0.00/$0.35/$0.70/$1.00, not my $0.65: "the tests were run at $0.65 a contract, which is not one of the levels recalculated". So the break-even table never shows MY commission.

Fast-market run http://127.0.0.1:8842/r/65619479f1c1 (30-withheld.png): headline "The figures of this result are withheld ... (failed: each trade was a credit or a debit as the plan's multiple of the entry price implies)" and "A failed check is a defect to report, not a result." To me that reads as "the software broke". The real story (from the assistant, not the page): with 5 cents a leg worse, some spreads would have been opened for no credit at all, i.e. I was selling some spreads for under 10 cents. That is an important fact about my trade and the page hides it behind engine wording.

## Turn 3: the 8 Apr correction and the iron condor (answered in 29 s)

Assistant's answer:
- It admitted the 8 Apr 2025 overstatement plainly ("You're right about 8 Apr 2025, and I overstated it last time") and the corrected numbers match the trade drawer I read last turn (credit 3.47-2.09, slippage $49.44, commissions $2.60). Good: it corrected itself instead of defending.
- "How many days did I sell this for less than 20 cents?" -> "I can't give you that count. Strata ... has no way to count or filter trades by the credit taken in". Honest, but it is the single most basic question a premium seller asks about a backtest, and the trade table cannot answer it either because the credit column is cut off (see below). SERIOUS gap.
- "Which side got me stopped more, puts or calls?" -> "Strata doesn't split a condor's stops by side". Also honest, also a gap. It offered to run the call spread alone; reasonable workaround.
- First sentence answers me (condor collected ~2x credit, same win rate, lost more: -$7,371.32 vs -$5,862.12 on 672 shared days). The average credit ($86.33 vs $44.92) is not on either page, so I have to take it on faith.

Condor result http://127.0.0.1:8842/r/1e1507d6e0e5 (40-ic.png):
- Headline is the right one for me: "this lost $7,371.32 after costs. Before costs it made $1,707.00; costs took $9,078.32." The waterfall makes the point instantly: the condor makes money on paper and the costs of four legs eat it. Earned.
- "No break-even commission is given: the plan's slippage of 3.0% alone already takes the whole profit." Clear.
- Title line still says "from 18 Jan 2024" while the page itself lists 18 Jan 2024 as a skipped day; the compare page says the shared days start 26 Jan 2024. Cosmetic, repeated from last turn.
- The "plan" line under my question is cut: "sell 1 call at the listed strike 3 strikes above the… · buy 1 call at the listed strike nearest $5 above leg 3's…". It shows only the call legs, cut mid-sentence, and says "leg 3", which means nothing to me.
- Trade table: "Price in" still "credit $2...." (truncated) on every row with plenty of empty room to the right (43-ic-find.png, 49-ic-0424-row.png). "Price out" for a buy-back that cost me money is still called "credit $4.69". Not fixed since last turn.
- "Targets and stops carried out late: 32 ... The 6 late stops lost $164.00 more than their stop levels" — exactly the kind of fill-honesty I want. Earned.

Worst condor day, 19 Nov 2026, Trade 658 (44-ic-trade.png, 45/46/47):
- Recorded entry credit 1.78-0.68+1.76-0.53 = $2.33, so the stop level is a $4.66 buy-back. At 12:08 the recorded buy-back was 13.72-8.51 = $5.21 for the PUT SPREAD ALONE, which is $5 wide. Before costs -$292.00, i.e. more than the most a $5-wide condor with $2.33 credit can lose at expiry ($267). No market lets a $5-wide spread be worth $5.21; the two legs were printed at different seconds of a fast minute. The drawer presents this as a normal stop: "Closed when the plan's stop fired, 12:08, at a trade recorded in that minute." Nothing on the drawer flags that the exit is above the spread's width. Then 3% slippage on a $14 option adds another $81.18 on this one trade. The assistant did mention "4 trades lost more than the condor's maximum loss" — but the page does not. SERIOUS for believability.
- Entry deltas -0.34 and +0.36: "3 strikes out" on SPY with $1 strikes is a ~35-delta short strike, close to a straddle-ish condor, not what I picture as "a few strikes OTM". My spec, but the page made it visible, which is good.
- Missing: a single line of the whole condor's buy-back price through the day against my stop and target levels. I get four separate leg charts and have to add them in my head. For a premium seller that combined line IS the trade.

24 Apr 2025, Trade 272 (50-ic-0424.png, 53-ic-0424d.png): credit 1.68-0.70+1.74-0.53 = $2.19, stop at a $4.38 buy-back. SPY ran from 539.48 to 546.54; the 542 call settled at $4.69, so I ended paying more than twice the credit and lost $266.55, yet "It was closed by expiration." The drawer never says whether the stop level was reached during the afternoon, or why it did not fire. As a trader my first question is "why didn't my stop take me out?" and the page is silent. SERIOUS.

Compare http://127.0.0.1:8842/compare?ids=74f91bdd4fa0,1e1507d6e0e5 (41-compare.png, 55, 56):
- The put spread is labelled "standard 3% slippage" and the condor "Now run the same thing as an iron condor: same 10:00 entry" — the names are leftovers of my chat sentences, not strategy names. The legend at the right of the chart truncates the condor to "Now run the same thing". In "Each result on its own" the put spread says "no legs". Confusing and sloppy.
- Paired comparison sentence is clear and honest ("That could well be chance ... 95% range, -$4.10 to $8.59"), but then repeats itself: "standard 3% slippage did better on 228 of them, Now run the same thing ... on 444" right after saying the same.
- "Which sessions made the difference" list is useful: 9 Mar 2026, 24 Apr 2025 etc. — the call-side rallies where the put spread made +$35-$53 and the condor lost $250+. That tells me the call side is what hurts the condor on its worst relative days, which the assistant said it could not measure.
- Cost grid still offers $0.00/$0.35/$0.70/$1.00 and not my $0.65.

## Turn 4 (last): call spread alone, the two suspicious condor trades, the 30-cent filter (answered in 420 s)

Assistant's answer:
- First sentence answers me: call spread stopped 193 of 677 vs put spread 229 of 714, lost less (-$3,871.42 vs -$6,420.10). Figures match the page http://127.0.0.1:8842/r/f9ccaf26a786 (60-call.png). Good.
- 19 Nov 2026: "You're right: that isn't a believable fill. Each price is that leg's own last trade, and they weren't made at the same instant." Straight admission, and it explained the mechanism (two legs printed at different SPY levels inside the 12:08 minute). It bounded "how many stops paid more than the width" with the over-max-loss count (condor 4, put 0, call 1). That's honest reasoning. BUT the product itself still shows Trade 658 as a normal stop with no warning; I only know because I did the arithmetic and asked.
- 24 Apr 2025: "the stop line was first crossed at 16:00, the moment the options expired ... settled instead of bought back." Plausible and it labelled its guess ("That part is my reading, not a measured figure"). Still: the page cannot show the condor's combined value through the day, so neither of us can see how close the stop came. For a premium seller that line is the trade.
- 30-cent filter: "Strata has no way to choose entry days by what the options are paying, so I didn't run anything in its place." Honest refusal, no substitute smuggled in. But this is now the third question in a row about the credit received that Strata cannot answer (days under 20c, filter on 30c, credit column truncated on the table). For how I trade, that's a deal-breaker, not a footnote.
- Small error: answer says "50 mornings had no trade" then lists 35+8+7+1 = 51; the page says "728 sessions met the conditions and 677 trades came of them; 51 had no trade." Off by one in the assistant's own summary.
- It took 420 seconds. Long but tolerable for three runs plus the digging.

Call spread page http://127.0.0.1:8842/r/f9ccaf26a786 (60-call.png):
- Plan line still reads "sell 1 call at the listed strike 3 strikes above the… · buy 1 call at the listed strike nearest $5 above leg 1's… · no legs". Truncated, "leg 1's", and a stray "· no legs" on a 2-leg trade. Title is my chat sentence.
- "Where did the money go?" paragraph repeats itself: "Before costs the trades made $408.00 ... Before any cost these trades made $408.00."
- Same page, two numbers for one fact: year table says 2025 "71.3%", the "Year by year" text below says "2025: ... (71.2% profitable)". Cosmetic, but it's exactly the sort of thing that makes me double-check everything else.
- Still says "from 18 Jan 2024" while listing 18 Jan 2024 among skipped sessions.

7 Apr 2025, call spread's worst trade, Trade 265 (63/64/65-call-0407.png):
- Drawer is excellent again: SPY 495.69 -> 517.22 between 10:00 and 10:14, each leg's minute chart with fills, deltas (+0.43 short, +0.31 long), table of recorded vs filled.
- Recorded credit 5.08-3.26 = $1.82; recorded buy-back 20.00-15.31 = $4.69 (under the $5 width, believable for a 14-minute 4% spike). Before costs -$287.00 matches.
- BUT filled buy-back = 20.60 - 14.8507 = $5.75 for a $5-wide spread. The 3% slippage is charged on each leg's price, so on this one trade slippage was $130.95, more than a third of the loss, and the modelled fill is 75 cents above the width. Meanwhile on normal days the slippage averages "0.93 cents" a share, under one tick. So the cost model is too kind on ordinary days and absurd on blow-up days. Neither is what my fills look like (I pay a few cents per spread on entry, and on a stop the spread is near width, never past it). The page warns about the first ("real fills are usually worse") but says nothing about the second.
- "How it was closed: Closed when the plan's stop fired, 10:14, at a trade recorded in that minute." Nothing says it jumped from a 2x stop (3.64) to 4.69 (157.7% loss). The assistant said it; the page did not.
- Again "3 strikes above" = 0.43 delta. My "a few strikes OTM" is nearly at the money on SPY with $1 strikes. Strata made that visible; useful, and it tells me my spec was the wrong one to test.

Three-way compare http://127.0.0.1:8842/compare?ids=74f91bdd4fa0,f9ccaf26a786,1e1507d6e0e5 (66, 69, 70):
- Chart is clear: all three bleed steadily for three years; put spread and condor fall off a cliff in Nov 2026.
- The strategy names are my chat sentences, so the paired-test text is close to unreadable: "Run the call spread alone on the same terms so I can see the call stops next to the put spread's 229. made $5.44 a session more than Now run the same thing as an iron condor: same 10:00 entry on average." The legend at the right truncates to "Run the call spread alor" and "Now run the same thing". The put spread is still called "standard 3% slippage". There's no way I can see to rename them. SERIOUS for usability.
- The sessions table is genuinely informative: the put and call spreads never blow up on the same day (7 Apr 2025: put +$67.04, call -$420.55; 4 Apr 2025: put -$188.10, call +$60.88). And 19 Nov 2026: put spread alone lost -$154.38, the condor lost -$378.38 the same day, because a stop on the whole condor's credit lets the losing side run further. That's a real lesson for how I'd set condor stops, and I got it from the page.
- Cost grid still lacks my $0.65 ("the tests were run at $0.65 a contract, which is not one of the levels recalculated").

## Overall verdict

What earned trust:
- The trade drawer (legs, recorded vs filled, minute charts, why opened, why closed, cost breakdown) is the best part of Strata. I could check every number by hand, and they added up.
- The assistant corrected itself twice when I caught it (8 Apr, 19 Nov), refused to run a lookalike when it couldn't do what I asked, and labelled its guesses. It didn't oversell: every result says it lost money and that costs are the reason.
- Skipped days with reasons, late exits counted, before/after-cost waterfall: that's the fill-honesty I wanted.

What kills it for me:
1. I can't see or use the credit received: no filter on credit, no count of cheap days, and the credit column on the trade table is cut off ("credit $2....").
2. The fills aren't believable at the extremes, and the page doesn't flag them: a $5-wide spread bought back at $5.21 recorded (19 Nov 2026) and $5.75 filled (7 Apr 2025), both shown as ordinary stops. Slippage as a percent of leg price is under a tick on normal days and over the width on bad days.
3. Nothing shows the spread's or condor's combined value through the day, so "why didn't my stop fire" (24 Apr 2025) can only be answered by the assistant's reasoning.
4. Comparison pages named after my chat sentences are hard to read.

Would I come back tomorrow? Maybe, to dig through single bad days, because the drawer is that good. Would I trust a headline number? The direction, yes: "this loses after costs" is solid, and the waterfall shows why. The exact dollars, no: the cost model is wrong in both directions, and the worst days, the ones I care most about, rest on leg prints from different seconds that no broker would fill. I'd trust Strata's honesty more than its fills.
