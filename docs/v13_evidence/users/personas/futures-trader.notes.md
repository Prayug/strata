# Futures trader (NQ/ES, Pacific time) — round 1 notes

## Turn 1: first look (http://127.0.0.1:8840)

### Home page (/) — screenshot 01_home.png
- Headline is clear: "Ask what the market has done before." It says plainly futures are "a short recent sample of NQ, ES, RTY and YM futures". Good to know up front.
- Under the question box: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code." As a trader I have no idea what STRATA_OFFLINE or "Claude Code" is or how to "start Strata without" it. Developer wording on the main page. (The test copy switches the assistant off, but the wording itself is what a real user would see whenever it is offline.)
- "Recent research" is full of items called "6_time_to_move", "8b_es_risk", "2b_london_1to2", "1_random_0630". These look like file names, not questions. I did not make them and can't tell what was asked.
- One item is marked "out of date" and the explanation repeats itself: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." Same sentence twice, and "engine 7.1.0" means nothing to me.

### Futures page (/futures) — 02, 08-12, 05, 06, 10 screenshots
- First sentence: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)." Honest and up front: about 3 months, one contract (Dec). Not enough to trust any edge, and the page says so ("It can support a first look: months, not years").
- Provider column says "cnbc / delay unknown" for every series. CNBC chart data for a backtest makes me nervous; nothing tells me whether the bars match what I saw on my platform. "delay unknown" is honest but unsettling.
- Contradiction about micros: the headline and "It can support intraday studies ... of ES, MYM, NQ, RTY, YM" list MYM as a stored instrument, and the table has MYMZ2026 rows with their own bars. A few lines lower: "It cannot support the micro contracts' own bars: MNQ, MES, M2K and MYM are priced from their larger contract's bars". So does MYM have its own bars or not? And the contracts table says MYM is "YM bars, scaled".
- Good for me: the contracts table shows "MNQ  Micro E-mini Nasdaq-100  $2.00 a point, tick 0.25, $0.50 a tick, $0.60 commission a side, NQ bars, scaled". That is what I need for MNQ sizing, and it says honestly that MNQ is NQ scaled.
- Quality column: "32075 of 122934 bars (26%) are from before 2026-09-10, when NQZ2026 was not the front contract: thin back-month trading", "3 weekdays without bars that are not NYSE holidays". Plain-spoken, but "weekdays without bars that are not NYSE holidays" is a clumsy sentence (and "1 weekdays").
- The "which bars are stored" table is 47 rows inside a small box that scrolls on its own; with the page scroll on top of it, it was hard to get through. Mostly the same thing repeated five times per contract (1-min, 5-min, 10-min, 30-min, hourly).
- Session chart ("When does each session trade?") is clear and nicely drawn, but every time is in Tokyo/London/New York. I'm in Pacific; I have to convert in my head. The trades table on result pages shows "Chicago · New York", never my time zone.
- Nav bar highlights "Tools" while I'm on the Futures page; there is no "Futures" in the top menu. I got here only from the link on the home page.
- Suggested questions are on point for me (06:30 Pacific, Asia high, which session moves most). Clicking one would open a conversation with the assistant (off in this copy).

### Existing result: "1_random_0630" (http://127.0.0.1:8840/r/cfa217793b02) — 13-16 screenshots
- First sentence answers: "66 trades, net $-8,952 after $882 of costs, 22.7% winners, average $-136 a trade (with the 5 ambiguous bars taken the other way: net $-2,927)." Clear to me. "$-8,952" here vs "-$8,952.00" lower down: inconsistent money formatting.
- The "which came first inside a bar" section is honest and useful (range -$8,952 to -$2,927).
- Cost breakdown, average winner/loser (+$795.50 / -$409.50) and the "One point of NQ is $20.00 a contract and one tick $5.00" line are exactly the language I think in.
- Trade list: nearly every trade exits at exactly 09:35 or 09:40 NY: the test is run on 5-minute bars even though 1-minute NQ bars are stored. The trade popup confirms "5-minute bars". For a 20-point stop on NQ at the open, 5-minute bars are coarse; I'd want to know why it didn't use the 1-minute bars.
- Trade popup (Trade 5, 16 Sep) shows the whole day 18:00-17:00 of 5-minute candles; entry, stop and target lines are squeezed into a few pixels around 09:30. I can't see what happened in the first minutes, which is the only part that matters for this trade.
- Title "1_random_0630" says 06:30 but the page never says "Pacific"; entries show "08:30 · 09:30" (Chicago · New York). Correct (06:30 PT = 09:30 ET) but I had to work it out.

## Turn 2: my +40 / -20 question from 06:30 Pacific

### The assistant's answer (60 seconds)
- The first sentence answers me directly, side by side: long 27.4% (17 to 45), short 42.4% (25 to 34), against 33.3% for a coin-flip with a 2:1 target. That's the answer I wanted, in points, in my time. The time conversion (06:30 PT = 09:30 NY) is stated. Good.
- The "range if the 4 / 7 both-in-one-bar days went one way or the other" (long 25.8%-31.8%, short 37.9%-48.5%) is honest and I understand it.
- "Strata gave this interval only for the two sides combined, not for long or short alone." So the one confidence figure I get is for a number I never asked for (long and short mixed). I wanted to know if the short side's 42% is real or noise.
- Last line: "Strata's process for this run failed with an error and printed a traceback, but it still returned a confirmed result". That scares me. Either it worked or it failed; "failed but confirmed" makes me trust the numbers less, not more. I don't know what a traceback is.
- "Median time to either level was about 1 minute": believable for NQ at the cash open, and useful: the trade is decided almost immediately.

### Result page http://127.0.0.1:8840/r/70d18cac9ede (screenshots 17-23)
- Headline does NOT answer my question: "Target first on 34.7% of the 121 entries decided by one level first (95% interval 30.4 to 39.5) (132 entries, 0 reached neither, 11 reached both in one bar), against 33.3% for a driftless path, over 66 trade dates." That is long and short lumped together. I asked about long, then short. The two numbers I care about (27.42 and 42.37) are only in the table underneath, written as "27.42" without a % sign. Two sets of brackets back to back in one sentence is hard to read. "Driftless path" is not trader language.
- The bar chart under "How sure is it" shows one bar, the combined 34.7%, next to the 33.3% baseline. Again not long vs short. A chart of long vs short vs 33.3% would have told me everything at a glance.
- Table columns are clear enough ("target first", "stop first", "both in one bar", "median minutes to target"). "break even %" 33.33 repeated on every row is the same number three times.
- "What was left out": "1: no bar near the moment asked. For example 11 Dec 2026." 11 Dec is today; the 06:30 bar is missing because today's data was collected before or without it? Not explained. The leading "1:" reads like a list number, not a count.
- The observations table is good: every day, entry price, target price, stop price, outcome, minutes. I can check days against my own charts. Prices are in points (29,377), no dollar signs. Good.
- Odd: 7 Oct and 8 Oct both have the same 09:30 entry of 31,233.75. Made me suspicious of the data. The two day charts do both show the price near 31,233 at the open, so probably a coincidence, but the page gives me no way to see that 09:30 bar quickly.
- Day popup (7 Oct): "Outcome: target." but that day had TWO rows, long hit target in 4 minutes and short hit stop in 1. The popup doesn't say which side it is showing, and draws only the long's target above / stop below. On 8 Oct it says "Outcome: stop." (both sides stopped, but again only the long lines are drawn). For a short, the chart's "target" and "stop" labels are on the wrong sides.
- The day chart is again the whole 23 hours (18:00 to 17:00). The trade is decided in 1-4 minutes, so the three level lines sit on top of each other in a sliver at 09:30 and the price axis labels collide ("$31,250.00" overprinted by "$31,233.75" and "stop"). I can't see what happened in the first minutes, the only part that matters.
- "Show as table" in the popup starts at 6 Oct 18:00 and lists every minute: about 930 rows to scroll before the 09:30 bar. No way to jump to the entry.
- Price axis and table use dollar signs for NQ prices ("$31,550.00", "Open $31,510.00"). NQ prices are index points, not dollars. The observations table on the main page gets it right (no $), the popup doesn't.
- "What exactly was calculated?" section is developer talk: "numpy and a plain-loop reference with its own clock arithmetic", "moving-block bootstrap over trade dates (blocks of 5, 1,000 draws, seed 0)", "within max(5 minutes, one bar) of its ends, at least 80% of its bars", "counted as both_in_one_bar", "(strata futures import)". I skipped it. The plain lines ("Entry at the 06:30 Pacific (09:30 New York) bar, long and short counted separately", "No costs are included") are fine.
- "What is the sample?" is clear and honest: one contract, CNBC data collected once, delay unknown, months not years.

### The "first launch" copy, http://127.0.0.1:8841 (24, 25)
- I was told this copy has no futures data loaded. Its Futures page shows exactly the same as the main copy: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates", 48 series. So either it's not a fresh copy or the futures bars come with the app. A first-time user sees no "load your data" step at all.
- Its home page shows the same STRATA_OFFLINE developer message under the question box.

## Turn 3: which session moves NQ the most

### The assistant's answer (3.1 seconds)
- First sentence answers me: "The New York morning moves NQ the most. On a typical day (the median) its high-to-low range was 339.25 points." Then the order of the others, median and average. That is what I asked.
- It gave me the hours in Pacific, including the odd week (25 Oct to 1 Nov) when London had changed clocks and the US hadn't. Useful and correct as far as I know. But it says "I converted them to Pacific myself, so the Pacific times below are not a figure Strata returned": so Strata itself cannot show me my own time zone; the assistant had to do it by hand.
- Honest that Asia vs NY afternoon is a tie and that there is no interval for range differences.
- Again: "Strata's process failed with an error and printed a traceback. It still returned a confirmed result". Second time in a row. I don't know what a traceback is; "failed" next to my numbers makes me doubt them.

### Result page http://127.0.0.1:8840/r/4d6a3cd8dcac (screenshots 26-31)
- The big headline does NOT answer my question. I asked for the high-to-low range. The headline is: "asia: on average the high was 123.4 points above the open and the low 153.6 below; mean change -27.3 points (66 dates); london: ... ny_morning: ... ny_afternoon: ...". No range number in it at all, and no "New York morning moves most". I'd have to add 123.4 + 153.6 myself. It's one huge run-on sentence in big serif type, with code-style names in lowercase ("asia", "ny_morning", "ny_afternoon").
- The chart under "How sure is it" shows "mean up points" and "mean change points" for each session, not the range. The thing I asked about (range) has no chart and no interval. The intervals shown are for numbers I didn't ask for.
- Under the table: "ranked by mean up points: New York morning, Asia, London, New York afternoon". Ranked by the wrong thing: by range the afternoon is 2nd (median 236.75), here it is last. If I only read the page I'd get a different order than the assistant gave me.
- The table does have "mean range points" and "median range points" (380.28 / 339.25 for NY morning), matching the assistant. The table is 14 columns wide and cut off on the right ("median up p...").
- Pacific time appears nowhere on the page. Session hours are only in Tokyo/London/New York ("Sessions use Strata standard windows: Asia 09:00-15:00 Tokyo (the evening before) ...").
- Observations table: one row per session per day, with open/close/high/low/range. Good for checking against my charts. "window" column again shows "ny_morning", "asia".
- Data worry: volume in the first days is tiny for front-month NQ: 10 Sep NY morning 6,460 contracts, 11 Sep 19,155, then 14 Sep 179,298. Asia 11 Sep 2,270. So the first couple of days the December contract was still thin (the roll wasn't done), yet they're counted with the rest. The page says "used from 2026-09-10, when it became the front month", but the volume says it wasn't really the active contract yet.
- "What exactly was calculated?" ends with "Confirmed: studies.py (numpy over the frame) and studies_ref.py (plain loops, own trade dates and clock arithmetic), row for row" and "(strata futures import)". File names and programmer talk.
- The "What is the sample?" section is clear and honest (one contract, CNBC, collected once, delay unknown, months not years). Repeated almost word for word in the next section.

### "Change and run again" on the same page (screenshots 32, 33)
- I tried the obvious thing: switch Symbol from NQ to ES and run the same session comparison. "What changes: Symbol: NQ -> ES". Clicked "Check what it would calculate". Result: "The plan cannot be calculated as written." then "bar_minutes: NQZ2026 holds NQ prices, not ES's: a plan reads its own root's bars (a micro may read its mini's); stored for ES: ES.c 1d, ESH2027 1d, ESU2026 1d, ESZ2026 1d, ESZ2026 10m, ESZ2026 1m, ... Write a bar size that is stored (or a whole multiple of one), or import bars with `strata futures import`".
- That is a dead end. The message itself lists "ESZ2026 1m" as stored and then tells me to "write a bar size that is stored". The real problem seems to be that it kept the NQ contract when I changed the symbol to ES. The Symbol dropdown offers ES but cannot do ES. "Run it" stays greyed out. "bar_minutes", "plan", "root", "strata futures import" mean nothing to me. I would give up here and ask the assistant.

## Turn 4 (last): opening-range breakout in MNQ, 12 micros, $500 risk

### The assistant's answer (60 seconds)
- First sentence answers every number I asked for: "I used 12 MNQ ... won 30.8% of the time and lost -$3,606 net ... average win $945.60, average loss -$500.40, worst drawdown $8,116.80." Exactly what I wanted, in dollars, with the contract count.
- It read my rule correctly: range 6:30-6:45 Pacific, first break after 6:45, next bar's open, one trade a day, out at 1 pm. It told me which pieces it had to assume (commission $0.60 a side is "not a broker's quote"; no slippage on target fills even though I said "each way"). That's honest. I'd rather it had asked about commission, but it said so up front.
- Sizing: it explained why Strata's own $500 sizing chose 11 (12 costs $500.40 at the stop) and reran at 12. A trader would just take 12; good that it did.
- Honest about what limits it: 95% interval -$15,174 to +$9,853 ("can't tell whether this rule loses money or makes it"), 67 days, one contract, CNBC data of unknown delay. This is the most trustworthy part of the whole app.
- Third answer in a row with "Strata's process failed with an error and printed a traceback". I still don't know what that is, and "failed" next to a P&L figure makes me nervous every time.

### Result page http://127.0.0.1:8840/r/7933cbc7a42e (screenshots 35-44)
- Headline: "65 trades, net $-3,606 (95% interval $-15,174 to $9,853) after $936 of commission and $660 of slippage (inside the fill prices), 30.8% winners, average $-55 a trade (with the 1 ambiguous bars taken the other way: net $-2,160)." It does answer, but: "$-3,606" here vs "-$3,606.00" a few lines lower; "the 1 ambiguous bars"; three brackets in one sentence. Average win/loss and drawdown are not in the headline.
- THE COST TABLE DOES NOT ADD UP. "Where did the money go?": Before costs -$2,670.00, Commissions -$936.00, Slippage -$660.00, After costs -$3,606.00. -2,670 - 936 - 660 = -4,266, not -3,606. The "before costs" figure already has the slippage taken out (the small headline words "inside the fill prices" are the only hint). First thing I did was add the column, and it is $660 off. That alone would make me doubt the rest.
- Same problem in the trade popup (trade 52): "-20.25 points, -81 ticks, -$486.00 before $26.40 of costs, -$500.40 after." 486 + 26.40 = 512.40, not 500.40.
- The "Best / worst while open" column is confusing: trade 16 (1 Oct, short) shows best "+$946.80" and was closed by its stop, while a full target winner pays "+$945.60". It reads like the trade was past its target and still lost. (I suppose the best figure leaves out the exit commission and price came within a tick, but the page doesn't say.)
- Good: the account chart (From $50,000, ended $46,394) is clean and the drop from the late-September peak to 22 Oct matches the $8,116.80 drawdown. The weekday table adds up to the total and trade counts add to 65. Every trade is listed with entry/exit price, points, ticks, net, costs, closed by. I can check them against my own charts. That is what I'd use.
- "Order in a bar unknown" filter took me straight to the one ambiguous trade (#52, 20 Nov, long, entry 09:55, closed by "stop (order in the bar unknown)"). Nice touch, and the conservative/optimistic pair (-$3,606 / -$2,160) is shown plainly.
- Times: the rule is in Pacific, but the trade table says "Entry (Chicago · New York)" and the popups say "times in New York". My own time zone, the one the whole question was written in, is nowhere in the trades.
- Prices still carry dollar signs ("$29,477.25 → $29,457.00", axis "$26,404.25"). NQ is in points.
- Trade popup chart is the whole 23-hour day again. These trades last 1-6 minutes; entry, stop, target and exit lines are squashed together and the axis labels stack on each other ("$30,760.50 / $30,760.25 / $30,740.25 / $30,700.25"). I can't see the breakout bar or the range at all. The opening range itself (high/low of 6:30-6:45) is never shown on the chart or in the table, so I can't verify the entry trigger.
- The "Did it depend on the session" table is pointless for this rule: one row, "New York morning 65".
- Bottom of page: "What if it were another symbol or period? This result was saved without its plan, so it cannot be changed and run again from here." So I can't try 13 micros, a 30-point stop, or ES myself. Dead end; back to the assistant for every tweak.
- "What exactly was calculated" is mostly readable this time, but still has "set costs.commission_per_side to your own", "moving-block bootstrap ... seed 0", "(strata futures import)", "prices to 1e-9". Same CNBC/delay lines repeated three times in two sections.

### 11-micro result http://127.0.0.1:8840/r/038d4bfeabdd (45)
- Its title line is word for word the same as the 12-micro one, including "(12 or 13 micros)", though it used 11 contracts. Only the small print "trades held 11 contracts" tells them apart. In a list I couldn't tell which is which.

## Overall verdict
- Would I come back tomorrow? Maybe, for the assistant, not for the pages. The assistant understood trader language (points, 6:30 Pacific, MNQ sizing, first break only, flat at 1 pm) and gave straight, honest answers with the limits spelled out. That's rare and is the reason I'd return.
- Would I trust a number from Strata? Partly. The trade list is checkable and the totals I re-added (wins x $945.60 + losses x $500.40 = -$3,606; weekday rows) match. But the cost table on the same page doesn't add up by $660, the per-trade popup is off by $12, the "best while open" figure looks like a target hit on a losing trade, and every answer says the process "failed with an error". Each of those is small, but a trader checks the arithmetic first; three months of one contract from CNBC with unknown delay is also too little history for me to act on. I'd use it to sanity-check an idea, not to size real money, until I can load years of my own data.
- Biggest wishes: Pacific (my) time on trades; zoom the trade chart to the trade and draw the opening range; make "before costs" really before costs; let me change size/stop/target myself on the result page; NQ prices without dollar signs.
