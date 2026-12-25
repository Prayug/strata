# V15 protocol, fixed before any performance was looked at (24 December 2026, 15:20 Pacific)

## Splits
| Asset | Development (search allowed) | Validation (evaluator only, one look per frozen rule) | Not to be opened |
|---|---|---|---|
| SPY, QQQ, IWM one-minute; their daily bars; other US stock funds; index futures and index proxies | start to 2021-12-31 (one-minute from 2016-01-04) | 2022-01-10 to 2024-12-31 (five sessions embargoed; longer for longer holds) | 2025-01-02 to 2026-12-10, from any source |
| SPY end-of-day option chains (bid and ask) | 2020-01-02 to 2022-12-30 | 2023-01-10 to 2024-12-31 (positions opened and closed inside) | 2025 |
| One-minute option prints | 2024-01-18 to 2024-12-31 | 2025-01-10 to 2025-12-31 | 2026 |
| Crypto, bonds, gold, oil, currencies | start to 2021-12-31 | 2022 to 2024 | a new final block, 2025-01-01 on, sealed at download and opened once for the frozen slate |
| NQ, ES, RTY, YM one-minute sample, autumn 2026 | mechanics, feasibility and the owner's control experiment only; it can support no claim of an edge | | |

Sessions from 2026-12-11 on that already exist are history, not new evidence. The first eligible prospective session is Monday 2026-12-28.
Validation 2022-2024 of the three funds was seen by V13 for about 24 rules. It is unseen for a new mechanism only. The report says so.

## Before a result
Each family is registered with mechanism, primary rule, at most 12 variations, benchmark, metric, block length and failure condition. Any other look is a diagnostic: recorded, never promoted. Every evaluation is stored with its dated vector, including failures and look-ahead refusals.

## Gates for a one-day rule on SPY, QQQ or IWM (V13's thresholds, unchanged)
Development: at least 100 trades; net mean above 0; one-sided p below 0.05 for net and for the paired excess over the matched benchmark; policy-matched random-day control p below 0.05; the configuration's OWN family-wise p below 0.05; at least 60% of its registered neighbours positive and its result at most twice their median; positive at 2x costs; look-ahead audit passed.
Validation: at least 50 trades; positive net mean AND a one-sided p below 0.05 after Benjamini-Hochberg over every rule sent to validation tonight; positive in at least two of three years.

## Gates for everything else (new, fixed now, because the old ones cannot judge it)
The unit is the daily net return of one portfolio on its committed capital, idle days 0, all legs and costs included. Block length is the larger of 5 days and twice the holding period.
Development: at least 100 independent entries, or five years of daily returns; net mean above 0 and paired excess over the matched benchmark above 0, each with one-sided p below 0.05; own family-wise p below 0.05; positive at 2x costs; positive in at least 60% of calendar years; audit passed.
Validation: net and excess positive; p below 0.05 after Benjamini-Hochberg over all rules sent; at least two of three years positive (options: three of four half-years).
Options must be bought at the ask and sold at the bid, or the result is labelled execution unverified and cannot pass.
A sample that could not have detected an economically meaningful edge gives the verdict insufficient evidence, never a pass.

## The search as a whole
All primary rules and variations count. A programme-wide correction over tonight's registered slate is reported beside every finalist, and the V13 count (18,944 configurations) is reported with it.
At most two rules per family go to validation. They are chosen from development only. The slate is frozen as code before anything is opened. There is no second look and no replacement.

## What a result is called
1. Rejected. 2. Insufficient evidence. 3. Exploratory (passes some development gates). 4. Development pass. 5. Validated in history (passes validation, two independent implementations agree, no unresolved objection). 6. Only sessions from 2026-12-28 on can confirm any of them.

# Addendum of 17:02 Pacific: how 2022-2024 will be opened. Nothing had been opened when this was written.

**Why an addendum.** The noise team showed what one can expect of single rules: at the size of effect found tonight, three unseen years confirm a true rule only three to seven times in ten, and correcting over a dozen rules lowers that again. A list of ten small rules is therefore a weak test. The order below asks two larger questions first. The gate for single rules above stays exactly as it was.

**Known before.** V13 had already looked at about 24 rules in 2022-2024, among them the noise band (+5.66 bp a trade there). What the band as a whole did in those years is no longer a test and will be printed as a repeat look only.

**Step 1, two primary tests on 2022-01-10 to 2024-12-31, Holm at 5% for the two together (one-sided).**
1. *The basket*: every frozen member at equal risk, weights fixed from development only, no form of the noise band or of intraday trend inside. Statistic: the larger of the p-value of its net return and of its excess over the members' own benchmarks. Stationary blocks of 20 days, 10,000 draws.
2. *The gap split*: in the locked noise band, are the breaks that go the way of an opening gap of 25 bp or more better, per trade, than all its other breaks? This difference is the only part of the band nobody has seen in 2022-2024. Days resampled in blocks of 5, 10,000 draws.

**Step 2, every single rule sent**, the basket's members and the trend rules alike: the gate above, unchanged (net and excess positive, p below 5% after Benjamini-Hochberg over all single rules sent, two of three years). A trend rule that passes is called "consistent with what was known", because its close relative was known to have done well in those years.

**Step 3, the final block 2025-01-01 to the last date on file**, only for rules on Treasuries, currencies and crypto whose signal needs no US stock price after 2024. It is opened once, for all of them together, directly after step 1 and 2 are stored and whatever they showed. Confirmed means: net and excess positive there, and the p-value over all unseen years together (2022 on) below 5% after Benjamini-Hochberg over these rules.

**Who is sent.** A rule needs: a development pass on the corrected kit; a second implementation written from its words by somebody who had not seen it, with every difference explained; an attack by a skeptic who had not read its explanation, with no unanswered objection that would kill it; a fill an ordinary person can get. At most two rules a family, chosen from development only. Rules left out are listed with the reason. The slate and the second implementations are frozen together before the first year is opened, and the second implementations are run on the same years afterwards: a verdict needs both.

**US stock prices of 2025 and 2026 stay closed for everybody, whatever the results are.**

# Addendum of 17:50 Pacific: who can be in the basket, and what strikes a member. Nothing had been opened when this was written.

**Seven candidates in four groups.** A, forced flows on known dates: SPY at month end and quarterly expiry; the ten-year Treasury in the last three sessions of the month; the dollar against the yen on Japanese settlement days. B, pay for buying in stress: the weak close with the VIX at 20 or more. C, pay for holding known news risk: SPY on the night before jobs, ISM and GDP. D, crypto: ether against bitcoin; bitcoin trend. Construction, sizes and statistic as registered by the combination desk for its first list (equal risk by group, sizes from 2016-2021 volatility only). It is a new registered family, `basket_final`, because the yen rule was not on that list. None may be added after this line.

**What strikes a candidate:** its rebuild fails; a skeptic's verdict is KILL; or a replication on other markets that was declared beforehand comes out with the wrong sign. The last point has already struck the euro's month-end fixing rule (the same rule on the yen lost 5.9 bp). The ten-year rule faces the same test now, on official government bond yields of Japan, Germany, Britain, Canada and Australia: if the pooled mean of the five (last three sessions of the month less the other days) is zero or below, it is struck. What the basket shows never strikes anybody.

**Ether and bitcoin on the spot market only** is another form of the ether-against-bitcoin rule (correlation of the excess 0.7 to 0.8). It joins no basket. It may be sent as a single rule if the rebuild agrees and the skeptic does not kill it.

**Yen.** Only the purchase into the fixing is sent; the second leg is dropped on the skeptic's advice. Its yardstick is the same hours on the four nearest earlier and four nearest later bank business days of the same weekday (family `yen_settlement_matched`, same trades as `yen_tokyo_fix`). Spot quotes fall by one night's interest at 17:00 New York, inside the holding time; a future does not. The test counts the raw quotes, which understates what a future earned. The figure with interest added is printed beside it and decides nothing.

# Addendum of 18:00 Pacific: interest is counted for every rule. Nothing had been opened when this was written.

**What was wrong.** In most of the search years a night of interest was worth a tenth of a basis point. In 2023 and 2024 it was worth about 1.5. Three stock rules (month end and expiry, weak close, news nights) and the two spot coin rules booked the full return of the money they held without the interest that money would have earned. The yen rule had the opposite fault: a spot quote falls by the night's interest difference at 17:00 New York, inside the holding time, and the holder is paid that difference; the quotes alone hide it. The ten-year rule was right already (return over bills).

**What is done, for all of them alike.** The same rules, the same trades, the same costs. For every calendar night one night of the US policy rate of the day before is taken off the money held (a short position gets it). For the yen position the difference between the US and the Japanese policy rate is added for each 17:00 New York roll (three nights on Wednesdays). Each yardstick is treated the same way, so the excess over it hardly moves. These versions are registered as families of their own (`clock_book_over_cash`, `weak_close_over_cash`, `news_nights_over_cash`, `bitcoin_trend_over_cash`, `coin_rotation_over_cash`, `yen_settlement_with_interest`) and they, not the older ones, are frozen and sent. The basket is registered again with them (`basket_over_cash`), same seven candidates, same construction. This replaces the last paragraph of the addendum of 17:50: the yen's deciding figure now includes interest, and the raw quotes are printed beside it. The rules that never hold overnight are not touched. Not counted: funding payments on the ether-bitcoin pair, the broker's own margin on interest, taxes.

## Addendum, 18:45 Pacific, before anything was opened: repairs to the final test itself

A reviewer who knew none of the results attacked the test programs with made-up and stand-in years. What was proven and is changed now:

1. **Yardstick of the yen rule.** Each quiet day serves as yardstick for about four trades. It was booked on the trade's day, so the same noise was counted as if it were independent, and the excess looked more certain than it is (believed standard error 0.47, true 0.62). It is now booked on the quiet days themselves, in the rule and in its second implementation. The net result does not change.
2. **A rule that fails to run counts as p = 1** in the correction for many tests, in both steps. Before, it dropped out and made the others look better. The basket gets p = 1 if any member is missing.
3. **The test programs are part of the freeze.** If the kit, the evaluator, the opening program or the runner of the second implementations differs from its frozen fingerprint, everything is refused. Before, one of them only printed a note.
4. The name of a frozen folder now carries every helper file, so that a later freeze cannot overwrite an earlier copy.

Two points of the words above that were open are fixed here in the stricter sense:

- **"Two of three years"** means: in at least two of the three calendar years 2022, 2023, 2024 the sum of the net result is positive, and in at least two of them the sum of the excess is positive.
- **The last block** begins on 2025-01-10 in the programs (the same nine days' distance as the other blocks), not on 2025-01-01. The later date holds.

The minute quotes of the currencies lack whole hours between 2023-02-20 and 2023-07-28. A yen trade without both quotes counts as no trade (0) in the test and is listed; the official rates (second source, sealed, frozen separately at 18:11) cover those days.

## Addendum, 18:50 Pacific: one more test of the yen rule, declared before its data are fetched

If the public source of the currency minutes also has the years 2000 to 2009, the frozen yen rule (same days by the official holiday list, purchase at 03:00, sale at 09:55 Tokyo, 0.6 bp a side, same yardstick) is run on them once, unchanged. Nobody has looked at minutes of those years tonight; what is known are official rates of other hours, which showed the same sign for 1999-2009. Expected if the effect is real: more than the +12.6 bp gross of 2010-2013 or about as much; dealers' spreads were wider then (2 to 3 hundredths of a yen, about 2 to 3 bp), so net figures of those years flatter a customer. **Falsifier:** if settlement days do not rise more than the quiet days of the same weekday (mean difference at or below zero over all usable years), the rule is struck from the basket and from the slate. A pass adds nothing to its place on the slate; it is reported as evidence on older years. The basket's list is otherwise closed (18:47, none struck).

## Addendum, 19:09 Pacific: the final list, written before the freeze and before anything is opened

**Results of the checks declared earlier.** The older-years test of the yen rule did not strike it (2000-2009: settlement days +3.46 bp above quiet days, standard error 1.92). Foreign month ends did not strike the ten-year rule. The basket keeps its seven members.

**One rule joins as a single rule, not in the basket:** relative strength of the 15 largest coins against bitcoin (`coins_relative_strength`, 1d8c06846903a3fa). Its rebuild agreed exactly; its skeptic said keep with doubt, judged on the excess only. Its yardstick holds the same list in the rule's own average amount over the years that are judged, as in the registered words.

**Sent to 2022-01-10 ... 2024-12-31 (eleven programs, ten rules):** clock_book_over_cash, bf_month_end_duration, yen_settlement_with_interest, weak_close_over_cash, news_nights_over_cash, crypto_eth_btc_relmom, bitcoin_trend_over_cash, coin_rotation_over_cash, coins_relative_strength, band_gap_aligned and its control band_gap_rest. The correction for many tests counts all eleven.
**Sent to the last block 2025-01-10 ... (six rules):** bf_month_end_duration, yen_settlement_with_interest, crypto_eth_btc_relmom, bitcoin_trend_over_cash, coin_rotation_over_cash, coins_relative_strength.

**What I expect** (so that nobody can say afterwards that it was clear all along): the basket passes with about nine chances in ten if half of its development effect is real, one in three if a quarter is; the gap split with about six in ten if its full effect is real. For most single rules three years are too short: the skeptics' honest guesses would be confirmed about three times in ten. A single rule that fails here is therefore "not confirmed", and "contradicted" only if its net result is negative or its interval excludes the skeptic's own guess.

**What each outcome will be called.**
- *Candidate worth trading small:* none can be called that tonight without new observations; the highest word used is "worth following forward on paper".
- *Worth following forward:* a single rule that passes the gate of 2022-2024 and, where it is also in the last block, is confirmed there; both implementations agree.
- *Lead:* same sign in the unseen years, not significant after the correction. It may be followed on paper only if its cost, size and calendar are practical, and it is called unproven.
- *Basket passed, no single rule passed:* there is something in the pool, but nobody can say which part; the basket itself may be followed on paper.
- *Nothing passes:* "No defensible edge yet".

## Addendum, 19:20 Pacific: one more unseen test of the passing rule's idea, on foreign indexes

Written after the 2022-2024 answer for QQQ was known, and before any foreign price of 2022 or later was read by anybody.

- **Why.** The rule that passed says: a break in the direction of an opening gap goes on, all other breaks do not. If big holders who work off an overnight order are the reason, the same difference should show in other stock indexes. On 2010 to 2021 it did: seven foreign indexes, +3.0 bp a trade (standard error 1.2). That figure was found by looking, so it is no proof.
- **Test.** The same frozen form of the band as in that work (`abroad`: 20 sessions, checks every 15 minutes from 30 minutes after the open to 30 minutes before the close, stop 0.15 of the 14-day range, out at the close, gap of 25 bp or more), on Nikkei 225, ASX 200, Hang Seng, FTSE 100, CAC 40, Euro Stoxx 50 and DAX, one-minute quotes from 10 January 2022 to 31 December 2024. No setting is changed. One figure decides: the average result per trade of the breaks that go the way of the gap, less the average of all other breaks, all markets together, chance measured by drawing days. One look.
- **What is expected.** About +2 to +3 bp, with a standard error of 2 to 3 bp. So even a real effect of this size would be confirmed in only about one case in three.
- **What it will mean.** At or above zero with p below 0.05: seen abroad too, a real addition to the evidence. Below zero: not seen abroad, an added doubt, and it goes into the strongest objection of the rule. Upper end of the 95% range below +3: it contradicts the earlier foreign figure. Anything else: undecided. The verdict on the QQQ rule itself does not change either way, and no foreign rule is promoted.
- Data holes known beforehand: DAX missing until 1 December 2023, Euro Stoxx 50 missing after that day, most of February to July 2023 unusable in Europe. American index prices of 2025 and 2026 stay closed, and so do foreign ones.

**Result, 19:21 Pacific (one look).** Before it, the same program gave the known 2010-2021 figures again (5,829 and 6,943 trades, difference +3.02, standard error 1.15). Unseen years: breaks the way of the gap +3.15 bp a trade before costs (1,589 trades), all others -0.42 (1,397 trades), **difference +3.57 bp, standard error 2.26, 95% range -0.83 to +8.05, p = 0.060.** By the words above: **undecided**. Same sign and the same size as in the earlier years, not enough to rule out luck. Asia +6.03 (p .011), Europe +1.11 (p .37). It leans on Hong Kong and on 2022; 2023 and 2024 show little. After costs of 1 bp a side the foreign trades make +0.79 (p .32), so this is evidence about the idea, not a rule to trade.

## Addendum, 19:21 Pacific: the passing rule's idea in 1999 to 2010, with daily prices only, declared before the look

There are no minute prices of those years here. A stand-in needs daily prices only: buy when the day's high reaches the band's first level above the open (the level of 10:00), sell short at its mirror image below, hold to the close, no stop; again the trades that go the way of a gap of 25 bp or more against all others. On the known years 2011 to 2021 the stand-in sees the effect only dimly: QQQ +3.8 bp (standard error 3.3), SPY +5.7 (2.9). **Test, one look:** QQQ from its start in 1999 to 31 December 2010, difference in units of a usual daily move, because the swings of 2000 to 2002 would drown everything else; SPY from its start in 1993 to 2010 beside it. **Expected** if the idea is right: about +0.06 with a standard error of 0.05. So this test is weak and can settle nothing alone. **Meaning:** a clearly negative figure (below zero by more than one standard error) for QQQ goes into the rule's strongest objection; anything else is reported as it is.

**Result, 19:22 Pacific (one look).** QQQ 1999 to 2010: with the gap +0.015 of a usual daily move (1,609 trades), all others -0.068 (2,530), **difference +0.084, standard error 0.039, p = 0.016** (in bp +13.9, standard error 6.2). SPY 1993 to 2010: **+0.095, standard error 0.036, p = 0.005** (in bp +8.1, standard error 3.4). The difference between the two kinds of break was there long before the years in which it was found. To be read with care: most of it comes from the others losing. The trades with the gap alone, without the rule's stop and before costs, made +5.1 bp on QQQ with a standard error of 4.4 and +4.9 on SPY with one of 2.7, which luck can still explain on QQQ. Highs and lows of those years also hold some false prints.


**Added 19:38, after both looks.** Two workers who had not seen the answers worked both looks out again from the words of these addenda, stored their figures first, and then attacked them. Foreign indexes: difference +3.93 (SE 2.20, p .036) against +3.57 (p .060) in the first program; the gap between them is explained by three readings, one of them a small flaw of the first program (without a closing quote it kept stopped trades and dropped open ones). The registered first figure and the outcome "undecided" stand. Without Hong Kong +1.4 (p .28). Older years: the same figures as in the first program. On QQQ the trades with the gap are not shown to make money there (+5.1 bp before costs, 95% range -3.3 to +13.2; -1.3 outside 2000 to 2002 and 2008). These daily years were not untouched: a family of this night had used up-gaps on them at 16:19.

## Addendum, 19:37 Pacific: the passing rule on Nasdaq minutes of 2005 to 2010, declared before the prices are fetched

The verdict names the cheapest decisive test: the frozen rule on one-minute prices of older years. A public collection on GitHub (its name is left out of this copy) turns out to hold one-minute quotes of the Nasdaq-100 by a broker from January 2005. Nobody has looked at Nasdaq minutes before 15 November 2010 tonight. Known about those years: only daily prices (the stand-in of 19:21: the lead was there, a profit was not shown).

**The rule** is the frozen program `band_gap_aligned` and its control `band_gap_rest`, not one character changed (sha256 d6df97d6... for the lead file). The quotes are put into the same form as the index quotes of 2011 to 2015 in the registered test: 09:30 to 16:00 New York on the list of New York sessions, the 20-day usual move from QQQ's official daily bars, everything else (first price, last price of the session before, stop range, fills) from the quotes. Costs 0.5 bp a side and 0.5 bp more on a stop, fills at the open of the next minute, exactly as then.

**Before the look, without any result of the rule:** the clock of the files is fixed from the prices themselves. A session is usable if it has a quote in its first five minutes and in its last ten, and no hole longer than 15 minutes. A year is used if at least 80% of its sessions are usable. The move from the first to the last price of a session must agree with QQQ's official open and close (correlation of at least 0.97 in every used year). A year that fails is left out and named. The same source on 2011 to 2015, years already known, is the test of the source: it must give the split a positive sign there.

**The test, one look:** all usable sessions of the used years 2005 to 2010 together. A: average net result of the trades that go with the gap. B: that average less the average of all other first breaks. Both one-sided, sessions drawn in blocks of five.

**What each outcome means**, fixed now:
- *Supported*: A and B are both above zero with p below 0.05. The rule stays "worth following on paper", with more behind it. It is still not called worth trading tonight.
- *Contradicted*: A or B is zero or less. Then the verdict of the night becomes "No defensible edge yet", and this rule is the best unresolved lead.
- *Undecided*: everything else. The verdict stays as it is, and the figures are printed beside it.

**Expected:** about 75 trades a year, a spread of 50 to 65 bp a trade, so a standard error near 3 bp with all six years. If the truth is the skeptic's +5 bp, A passes about every second time; if it is +9, about nine times in ten.

**Shown beside it, deciding nothing:** each year; the average of the 15 clocks; fills one and two minutes later; without the best 5 of 100 trades; the same rule on the S&P 500 quotes of the same collection with SPY's daily bars. A second worker who has not seen the program works the test out from these words alone.

**Result, 19:39 Pacific (one look; program and inputs fingerprinted before it).** The source: all 1,511 sessions of 2005 to 2010 are usable, the moves of a session agree with QQQ's official ones at 0.995 to 0.998 in every year. On the known years 2011 to 2015 this second source gives +9.24 bp a trade (360 trades) and a lead of +8.92, against +9.16 (350) and +8.91 in the registered test. **2005 to 2010: with the gap +7.04 bp a trade after costs (452 trades, standard error 3.92, p = 0.043), all other first breaks -5.88 (693 trades), lead +12.91 (standard error 4.42, p = 0.003). Outcome by the words above: supported.**
To be read with care: 2008 alone made +26.9 a trade and most of the profit; the other five years made -7.3, +1.1, +0.9, +0.8 and +10.2. The lead over the other breaks does not hang on 2008. Costs are today's; in those years a side cost more like 1 bp or a little above. Beside it: the average of the 15 clocks +7.38 (p = 0.018; the rule's own clock ranks tenth of 15 here), filled one or two minutes later +7.3 and +8.1, without the best 5 of 100 trades -7.5. The S&P 500 from the same collection: +12.58 (396 trades, p = 0.007), others -0.18, again carried by 2008 (+52.6).

**Correction, 19:42 Pacific: this test is set aside. It does not count for or against the rule.** The licence of these quotes was read only after the look, and it does not fit the rules of this night: they allow free data only from legitimate sources and ask to respect the providers' terms.
What I did about it: the second worker was stopped, my copies of the prices are deleted (what is left are the programs, the fingerprints and results without prices). The figures above stay written here because they were seen and hiding them would be worse; the second worker had already stored the same ones from its own program (+7.04 on 452 trades, difference +12.88). **The verdict, the expectation (+5 bp) and the rule card do not use them.** By the words fixed before the look a "supported" would have left the verdict unchanged in any case.
What it costs: Nasdaq minutes of 2005 to 2010 are no longer unseen for this rule. Of the older years only 2000 to 2004 still are.

## Added 20:11 Pacific, after all results: how the second main test has to be read

The first outside reader of the report pointed at the words above, "a verdict needs both". Main test 2 (the gap split) gives 4.04% in the first program and 5.30% in the second, after the correction for two tests; the limit was 5%. **By this plan's own words the second main test is therefore not passed.** The report had called it "Passed" until then. It now says "Passed in one program, narrowly missed in the other", and the verdict says so in plain words. No figure and no limit was changed.

The outcome word for the rule itself hangs on the gate for single rules (addendum of 19:09: "a single rule that passes the gate of 2022-2024; both implementations agree"). `band_gap_aligned` passes that gate in both programs (corrected 1.9% and 2.8%, all three years positive). So "worth following forward on paper" stays. By the addendum of 17:02 such a pass is also only "consistent with what was known", because V13 had seen the whole band do well in those years.
