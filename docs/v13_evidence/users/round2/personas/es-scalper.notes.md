# ES scalper - round 2 notes

## Turn 1 - first look (http://127.0.0.1:8842)

Home (/), screenshot 01-home.png
- Headline "Ask what the market has done before." Body leads with SPY/QQQ/IWM and options; futures are the last clause: "a short recent sample of NQ, ES, RTY and YM futures". As an ES trader my first impression is "this is an ETF/options tool with futures bolted on". The one futures example is NQ, not ES.
- Offline banner is clear: "The assistant is switched off in this copy of Strata ... typed questions are not answered."
- Recent research list is all SPY, with long "out of date" paragraphs about engine 7.1.0 vs 7.2.3 that I do not understand and do not care about ("a session on which a condition could not be checked is now in neither the count nor the baseline..."). Wall of text on the home page.

Futures (/futures), screenshots 02-futures.png, 03-*.png, 04-*.png
- First sentence is honest and useful: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)... enough to look at how a rule behaved in these weeks, not to show that it works." Good - I know right away it is ~3 months of ES, ESZ2026 only.
- Example questions are NQ/RTY-flavoured; one ES backtest uses "0.1% stop and a 0.2% target" - nobody trading ES thinks in percent; points please.
- "Which bars are stored" table: the right-hand column "What the quality check found" is clipped at the page edge (03-table1.png: "91 of 9", "front-m", "NYSE h") - I cannot read the warnings. Also lists BTC.spot (coinbase, 1-minute) as "Yes, intraday bars" on the Futures page - odd, not a futures contract.
- ESZ2026 1-minute: "Yes: 67 front-month trade dates." "29697 of 121002 bars (25%) are from before 2026-09-10 ... thin back-month trading". Clear.
- "Which contracts can I ask about?" (04-specs.png): ES $50.00/point, tick 0.25, $12.50; MES $5.00/point, $1.25/tick, "ES bars, scaled (no MES bars stored)". Commission $2.25 / $0.60 a side, "Strata's assumption, not a broker's quote". This answers the MES part on the page itself: MES is its own contract for money but priced off ES bars. Good, honest.
- "It cannot support the own bars of M2K, MES, MNQ: none are stored, so a plan prices them from the larger contract's bars" - the word "plan" means nothing to me.
- Session timeline (Asia/London/NY morning/afternoon/RTH) is clear, with my clock option. No "overnight" (globex 18:00-09:30) session listed by that name - I would want overnight high/low.
- "How do I add bars of my own?" form at the bottom: file, instrument (defaults to NQ), "What the file holds", contract month, time zone (defaults America/Chicago - matches my platform), "A bar's time is its start". "Reading stores nothing: you see what Strata found first." Reassuring. Will try it next turn.

First question to ask: ES 15-minute opening range break + 10 points, in points and dollars, and MES.

## Turn 2 - the answer to the opening-range question, and importing my own file

### Assistant answer (5.2 s) and result page http://127.0.0.1:8842/r/4d50afb4230f (05-result-top.png)
- Honest, but no number. The answer admits that on all 98 breakouts the breakout bar itself also traded a tick back inside, so "somewhere between 0% and 100%". I respect that it did not make a number up, and the closing question (2-3 points back, midpoint, other side) is the right question. But the reason is obvious to any trader: a 1-minute bar that breaks the high almost always opened inside the range, so "one tick back in" inside that same bar is guaranteed. Defining the re-entry like that and then running it wasted my round trip; it should have started counting after the breakout bar closed, or asked first.
- MES part answered well and matches the Futures page: own contract for money ($5/pt, $1.25/tick, $0.60 a side), priced off ES bars. Clear.
- Dollars: "It did not return a dollar figure ... because studies are price paths only." 10 points x $50 = $500 per ES, $50 per MES. That is multiplication I asked for; refusing it on a technicality is annoying.
- Result page headline: "Broken on 76.6% of 128 trade dates" - WRONG wording: there are 64 trade dates; 128 is 64 days x 2 sides. Then "reversal first n/a and continuation first n/a of the 0 decided" - unreadable jargon as the headline.
- "How sure is it" section: "The baseline is 2.4%: the share of decided breaks a path without drift would continue first: reversal distance / (both distances)." Meaningless to me, and the chart draws that 2.4% baseline tick on the "broken %" bar (76.6%) - a continuation baseline on a breakout-frequency bar. Comparing apples to oranges; looks like the break rate is massively "above baseline", which it is not.
- The one useful figure, "closed back inside %" (51% - about half the breakouts closed back inside the range), is the last column of the table and is cut off at the right edge in the screenshot ("reversa..."). The assistant's answer never mentioned it.
- Row table: "outcome undecided_in_break_bar" with underscores - raw code words. "other level" for the high side is the high minus one tick (7,672.75 -> 7,672.5): confirms the re-entry was one tick.

### Importing my own file (Futures page, bottom form) - 06/07/08/09 screenshots
- Test file: TEST_ESM26_1min_export.csv, 1,170 one-minute bars, 3 days (1-3 Jun 2026), 08:30-15:00 Chicago, columns Date,Time,Open,High,Low,Close,Volume, dates as MM/DD/YYYY.
- Instrument defaults to NQ; I had to change it. Contract-month label updates to "such as ESZ2026" after picking ES - nice.
- Left contract month empty first: clear error, "the file was described as one dated contract, so the Contract box must name it (for example ESZ2026 or ESZ26)... Nothing was stored." Good.
- With ESM2026: "Strata read 1,170 bars of ESM2026 (1m) over 3 trade dates, 1 Jun 2026 to 3 Jun 2026. The busiest New York hour is 15:00, as expected for these contracts. The quality check found nothing to warn about." It understood my date format and Chicago times with no column mapping - good. But: my file has NO overnight bars (regular hours only) and the check said nothing about it. I use the overnight high/low - I would want "this file has no bars outside 09:30-16:00 New York, so overnight levels cannot be measured from it". "busiest hour ... as expected" is a claim on random test volume; a bit too clever.
- "Store these bars" -> "Stored 1,170 bars of ESM2026 from your file, as their own series (provider "import"). No other stored series was changed." Clear, honest.
- Table now lists first: "ESM2026, dated contract, from your imported file, import, 1-minute, 3, 1 Jun 2026 to 3 Jun 2026, from 12 Mar 2026, Yes: 3 front-month trade dates, nothing to warn about." Good.
- BUT the Futures headline after reload is unchanged: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)". My June days are not mentioned at the top - I would wonder whether the import counts.
- After storing, the form stays filled with the same file and the "Read the file and check it" button is still live - easy to import twice.

Next question: answer the assistant's clarification (2 points back through the level, start after the breakout bar closes) and ask whether my June file is used.

## Turn 3 - answer to "start after the breakout bar closes, 2 points back inside" + the first-launch copy (8843)

### Assistant answer (60 s, no result page)
- No number again. It says Strata "always measures from inside the bar that broke out" and cannot start after the breakout bar closes, so it did not run anything. Honest, and I prefer that to a quiet near-miss, but this is the second round trip without a percentage. Starting the count after the breakout bar closes is how anyone trading a breakout actually thinks about it; the tool can't do it.
- Confusing line: "In the last run, every breakout was decided inside its own breakout bar." The last result said the opposite: the outcome was *undecided* inside the breakout bar ("undecided_in_break_bar", "somewhere between 0% and 100%"). Either word choice is sloppy or I misunderstand; as a reader this contradicts what I was told before.
- Dollars, asked twice now: "Strata values ES at $50 a point ... It doesn't return dollar figures for a 10-point or 2-point move in a study." So I do the arithmetic myself: 10 pts = $500 ES / $50 MES, 2 pts = $100 ES / $10 MES. Refusing a multiplication I asked for twice is pedantic.
- MES: clear and consistent with the Futures page ("MES has no prices of its own. It is priced from ES's bars").
- My June file: clearly answered - not used; "stored as ESM2026, 1-minute bars, covering 3 trade dates: 2026-06-01 to 2026-06-03"; one contract per study; December picked because it has most days. Good, matches what I imported.
- Date list: 64 dates listed in full; I counted them: 15 Sep + 22 Oct + 19 Nov + 8 Dec = 64, matches. It corrected itself unprompted ("2026-12-11 was not among the dates used, even though I gave the period as ending on 2026-12-11 last time") - good. But it says "3 were left out: 2 had an incomplete 9:30-9:45 window and 1 had none" without naming them; I had to diff the list to find 26 Nov, 27 Nov and 11 Dec. Thanksgiving having no window is fine; 27 Nov (half day, but the 9:30-9:45 window still traded) being "incomplete" makes me wonder about gaps in the data. Name the dropped dates and why.
- Offer at the end (2 points back, counted from the breakout bar, double-touch bars counted separately as a range, December and June separately) is a reasonable next step. I'll take it.

### First-launch copy http://127.0.0.1:8843/futures (10a, 12a/13a-c, 15a-c)
- Headline is plain: "No futures bars are stored yet, so Strata cannot answer a futures question. A sample collected on 11 December 2026 is waiting to be loaded, and you can import your own bars." Good.
- Source told up front: "from CNBC's chart data (delay unknown) ... these files are all there is." Honest. Then a raw folder path "50 files wait in /private/tmp/claude-501/.../futures_sample" - meaningless to me.
- Gotcha: the words "Load the sample" appear first in a sentence ("Load the sample collected tonight, or import a file of your own") and only then on the button; my first click (by those words) hit the sentence and nothing happened. Minor, but nothing on the page changed so I briefly thought the button was dead.
- Button -> confirmation box: "Load 50 files of ES, MYM, NQ, RTY, YM, BTC-USD into the futures part of the market store? ... CNBC's terms allow personal research use only, and the delay of these prices is unknown." "Yes, load it" / "Cancel" -> "Loading..." -> within ~25 s "Done: the sample is loaded. 47 datasets written (47 new)". Smooth. But 50 files promised, 47 datasets written - nothing says what happened to the other 3.
- Before loading, the page said "It cannot support the own bars of M2K, MES, MNQ, MYM: none are stored" while the sample paragraph right above says it holds intraday bars of MYM. After loading it is corrected ("MYM has bars of its own stored"). Fine after load, contradictory before.
- After loading, the headline is identical to the test copy: ES "at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026) ... not to show that it works." Consistent.
- Table still has the right-hand "What the quality check found" column clipped at the page edge (15a/15c: "91 of 9", "13916 ...", "9089 of"): the warnings are unreadable at 1480 px wide. Same bug as last turn on 8842.
- Daily ES back to 1997 is stored but "No: futures studies and backtests refuse daily bars." OK, at least it says so.
- The example ES question still uses "a 0.1% stop and a 0.2% target" - percent, not points.

Next question: run what it can (2 points back inside, from the breakout bar, Dec and June separately), with the number of ambiguous days, and name the dropped dates.

## Turn 4 (last) - the run I asked for: 2 points back / 10 points past, December and June separately

### Assistant answer (14 s) - finally a number
- First sentence answers me: 10 points first on 8 of 19 decided breakouts (42.1%), back 2 points first on 11 of 19 (57.9%). Matches the page (continuation % 42.11, reversal % 57.89). Then straight away: 79 of 98 breakouts undecided, "somewhere between 8.2% and 88.8%". Matches the page's continuation % low/high 8.16/88.78. Numbers are consistent with the page; nothing invented.
- It corrected itself on the left-out dates without being pushed hard: 11 Dec has no window (bars stop 07:05 NY), 26 Nov (Thanksgiving) and 27 Nov cut short by the early close (bars end 12:59 and 13:14 NY). That's right - those are the holiday closes. And the result page itself now names them: "the window was cut short (an early close or a gap): 2 times. For example 26 Nov 2026, 27 Nov 2026." / "the window had no bars: once. For example 11 Dec 2026." Good.
- Dollars: third time I asked, third refusal ("it doesn't return dollar amounts for a study"). I literally wrote "Just write the dollars too ... I know it's $50 and $5 a point." 10 pts = $500 ES / $50 MES, 2 pts = $100 ES / $10 MES. Refusing to multiply by 50 is the single most irritating thing in this session.
- MES: consistent all session - own contract for money, no prices of its own, priced from ES bars, same point distances. Clear.

### Checking it myself: 10 Sep 2026, high side (screenshots 18a-bars.png, 19a-bartable.png, 21_0_crop.png, 21_1_crop.png)
- Clicked the date in "Which observations are behind it?" -> side panel with the whole session chart; "Show as table" gives the 1-minute OHLC. Nice that I can check a single day. But the table starts at 18:00 the evening before and I had to page down ~90 times to reach 09:46. There is no jump to the breakout bar and the chart is not zoomed on it.
- Opening range from the table: high 7,672.75 (09:41), low 7,660.50 (09:35). Matches "level 7,672.75". Good.
- The breakout bar, 09:46: O 7,669.75 H 7,673.25 L 7,669.25 C 7,672.75. The 10-point level is 7,682.75: this bar got nowhere near it (high 7,673.25). Its low touched the 2-back level (7,670.75) only because the bar OPENED at 7,669.75, inside the range, before it broke out.
- So the assistant's sentence "On 79 of the 98 breakouts the breakout bar itself hit both levels" is wrong as I read it: I read "both levels" as the 10-point target and the 2-point stop. On this day the bar hit the breakout level and the 2-back level, not the target. The page's own wording ("could not be ordered inside one bar ... undecided in break bar") is vaguer but at least not false.
- The next bar, 09:47, has a low of 7,670.75: exactly 2 points back inside, one minute after the break. Price then fell to about 7,650 (chart). Any trader looking at this calls it "came back first". Strata files it as undecided and drops it out of the 19, and the same thing must be behind most of the 79. So the wide 8.2%-88.8% range comes from how the rule counts the part of the bar before the breakout. It is not real uncertainty about the market. This is the same flaw as turn 2 (1 tick), with 2 points instead of a tick. A 42.1% that rests on 19 of 98 breakouts, picked by that quirk, is not a number I would trade on.

### December result page http://127.0.0.1:8842/r/29c79759d72c (16a-dec-top.png)
- Headline still says "Broken on 76.6% of 128 trade dates". There are 64 trade dates; 128 is days x 2 sides. Still wrong after I pointed it out in turn 2 (in my notes, not to the assistant).
- Headline leads with "reversal first 57.9%". I asked how often it RUNS 10 points; the assistant led with that, the page leads with the opposite side.
- Chart "How sure is it, and against what?": one "baseline" tick at 16.7% is drawn across both the "broken %" bar and the "reversal %" bar. 16.7% is the share a driftless path would *continue* first (2/(2+10)). Against a reversal bar, the matching baseline is 83.3%, so 57.9% reversal is actually LESS reversal than chance - but the chart makes it look far above baseline. That's misleading, and it's the only chart on the page.
- Table still uses code words in the rows ("undecided_in_break_bar", "true/false"), and "driftless continuation %" in every row. The table is cut off on the right ("reversa...").
- "closed back inside %" 51.02 (about half the breakouts closed a bar back inside) - still the most useful number for me, and nobody mentions it.

### June result page http://127.0.0.1:8842/r/e53545c3be66 (17a-jun-top.png, 17b-jun-full.png)
- It did use my imported file: "ESM2026 from import, 1m bars, trade dates 1 Jun 2026 to 3 Jun 2026." and "Only 3 trade dates were usable: too few for a share or an average to mean much." Honest and correct.
- Headline: "Broken on 83.3% of 6 trade dates" - it's 3 trade dates. Same days x sides bug.
- WRONG: "3 short sessions (early closes) are in the period." 1-3 June 2026 are normal full days. My file just has regular-hours bars (08:30-15:00 Chicago) and nothing overnight or after 16:00 NY. Calling that "early closes" is false. It should say "your file has no bars outside 09:30-16:00 New York". The importer said "nothing to warn about" for the same file.
- The "What exactly was calculated?" block is a wall: "moving-block bootstrap ... blocks of 5, 1,000 draws, seed 0", "numpy and a plain-loop reference", "studies.py ... studies_ref.py", "engine 7.2.3". File names and engine versions mean nothing to me. The plain lines in there are good ("Coming back into the range means trading 2 points back through the broken level", "No costs are included"). The rest is noise.

## Overall verdict
- What earned trust: Strata never made a number up. Every figure the assistant gave matches the result pages. It says plainly that there are only 64 December days from CNBC with unknown delay, that 3 June days mean nothing, and that MES has no prices of its own. Importing my CSV worked first time with my date format and Chicago times, and the study really used it. When it got the left-out dates wrong it corrected itself, and the holiday early-close explanation is right. I can open any day and see the bars.
- What lost me:
  (1) Four questions to get one percentage. Two of those round trips were spent on a re-entry rule that is decided inside the breakout bar itself.
  (2) The final rule is still flawed the same way: it counts the part of the breakout bar from before the break, so 79 of 98 breakouts are "undecided". On the day I checked, the very next minute showed the answer.
  (3) It refused three times to write $500 / $50 / $100 / $10.
  (4) Page headlines count 128 "trade dates" for 64 days and 6 for 3. The June page calls normal days "early closes". The baseline tick on the chart sits on the wrong side.
  (5) Only ~3 months of ES, no overnight session by name, and it can't start counting after the breakout bar closes - which is how I'd actually define the trade.
- Would I come back tomorrow? Probably not for this question. Maybe to drop in a longer export of my own, now that I know the import works. Would I trust a number from Strata? I trust it not to lie or invent. I would not trust its number to answer what I asked: the 42.1% depends on how the tool defines "first", and that definition throws away most of the days.
