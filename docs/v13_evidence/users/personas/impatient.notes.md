# Impatient trader — notes

## Turn 1: first look (no questions asked yet)

Speed: every page opened in under a second (home ~0.9 s, library ~0.9 s, a result page ~1 s). Good.

Home http://127.0.0.1:8840/
- Big headline, question box right there, examples clickable: clicking "Backtest buying a 0DTE SPY call..." drops it into the box. Good.
- Under the box: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code..." — I don't know what STRATA_OFFLINE or Claude Code is. (Test copy; expected, but the wording is developer-speak.)
- Says "minute by minute since 2016" but a study page covers 1993-2026 — fine, daily is older, but not said up front.

Study result http://127.0.0.1:8840/r/6af032d47cd7
- First thing: "55.6%  600 of 1,080 sessions". Answer in the first line. This is what I want.
- Then an "out of date" box: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." — the same sentence twice, and engine numbers mean nothing to me. Sits right under the answer, so I'm told the number may be wrong before I've seen the chart.
- Bar chart (this vs every session) is clear.
- "Change and run again" only lets me change symbol and dates. To change the 1% to 2% (what I'd actually do) the only way is "Edit the plan as JSON". I don't know what JSON is. So for "change one number", I must ask again.

Backtest result http://127.0.0.1:8840/r/a3284eff6108
- First line: "Over 36 trades from 18 Jan 2024 to 4 Dec 2026 this made $4,739.00, with no costs assumed." Answers it. Good.
- Then a 7-line grey paragraph about engine versions ("engine 7.0.3 or earlier", "how old each price was") before the win rate. Too long, in the best spot on the page.
- Account chart is clear. X axis has an odd "16 Oct" label between "Aug 2024" and "2025".
- Trade histogram: a grey bar of 23 trades left of $0 though the page says 50% of 36 (18) made money — the bar's range isn't shown, so it reads as 23 losers. Confusing.
- "What to be careful about" is useful ("Three trades decide the result") but it's a wall of text.

Library http://127.0.0.1:8840/library
- Results have names like "8b_es_risk", "1_random_0630", "Strategy E's sessions: Strategy B (call), gross" — no idea what they are. Many marked "out of date".
- Typing /tools in the address bar gives "Unexpected Application Error! 404 Not Found 💿 Hey developer 👋" (raw developer error page). The Tools menu itself is a dropdown with ~25 entries (Strategy IDE, Forward validation, ML research...). Too much; closed it.

First question asked (study): see next turn.

## Turn 2: answer to Q1 (study: SPY gap up >0.5% then close red)

Assistant replied in 5 s. First line: "**It happened on 230 of 1,262 days, or 18.2%.**" — the answer, first line, bold. Exactly what I asked for. It also gave a second reading (red candle, 43.1%) — useful, not padded. The "chart" in chat is a text bar chart; fine, readable.
But the reply is ~25 lines long after I said "just give me the number and a chart". Four headed sections (How I read / What supports / What limits / Result id). I stop reading after line 2.

Result page http://127.0.0.1:8840/r/c0d77bed199d (opened in ~1.0 s, no console errors)
- Top: "18.2%  230 of 1,262 sessions". Answer at a glance. Good. No "out of date" box this time — good.
- Right under it, large serif text: "A second measure on the same sessions came to 43.1% (544 of 1,262): 24.9 points higher." What is "a second measure"? The page doesn't say it is "close below its own open" until I scroll to "What else was measured?" far down. In the chart the orange bar is also only labelled "Second measure". The chat answer said "red candle"; the page never uses words a trader would.
- Comparison bar chart (this 18.2% / every session 45.7% / second measure 43.1%) with a whisker on the first bar: clean, checked whisker spans ~16-20%, matches the text.
- Paragraph under chart: "a difference of 32.3 points or more would come up fewer than 1 time in 1,000 by chance if both had the same underlying rate" — statistician-speak, skipped it.
- Day-of-week chart (Mon 14.6% ... Wed 21.1%) clear, with the 18.2% line. Good.
- Session list: only Date / Day / Happened (yes/no). No gap size, no close. Clicking "18 Feb 1993" opens a side panel that says only "Counted as yes ... No one-minute bars are stored for this session." — so I can't see the open, previous close or close that made it a "yes". The list header promises "Choose one to see its one-minute candles" but the first ~23 years of rows have none. Dead end.
- "What was left out?": "1 session of the 8,525 ... could not be judged and are left out" — grammar ("1 session ... are"), and doesn't say which day.
- Full-page screenshot only captured the first screen (page scrolls inside a container?) — so I scrolled with PageDown instead.

Verdict Q1: answer correct-looking, first line answers, fast. Too much text for me on both chat and page; "Second measure" label is meaningless.

"Change and run again" on the same page (tried SPY -> QQQ):
- Picking QQQ leaves "Run it" greyed out; I first have to click "Check what it would calculate" (it then says in plain words "On QQQ, over the whole stored history (1999-03-10 to 2026-12-10), ... how often the close is below the previous close"). Two clicks where I expected one, and nothing tells me why "Run it" is grey. Took me a failed click (15 s) to notice.
- After "Run it": new page http://127.0.0.1:8840/r/636bad1fde1d appeared in under 3 s. Fast. "21.7%  333 of 1,538 sessions". Good.
- The new page's heading still reads my SPY question with "(changed: symbol: SPY → QQQ)" tacked on the end — readable but clunky.
- Still can't change the 0.5% here without "Edit the plan as JSON". Symbol/dates only.

Next: asking for a backtest.

## Turn 3: answer to Q2 (backtest: SPY 0DTE 10-delta put spread, 10am in, 3pm out, since 2024)

Speed: the assistant took **110 seconds**. The study took 5 s. For me that is a long wait for one backtest; nothing on my side told me it was working or how long it would take.

Chat reply first line: "**Net result: a loss of $3,752.12 over 680 trades, or -3.75% of the default $100,000 account.**" Answers it, bold, first line. Good. Second line (84.6% winners but losers 9x bigger) is the real story and it's right there. Good.
But then ~70 lines: a 36-row text equity curve, "How I read your request", "What supports it", "What limits it" with nested bullets. I asked for a P&L and a chart. I'd stop after line 3.
The text bar chart in chat is ok-ish but a real chart exists on the page, so the 36 rows in chat are noise.

Result page http://127.0.0.1:8840/r/e8e6526364c3 (opened in ~1.0 s, no console errors, no failed requests)
- Headline: "Over 680 trades from 18 Jan 2024 to 10 Dec 2026 this lost $3,752.12 after costs. Before costs it lost $724.00; costs took $3,028.12." Answer in line one. Good. No "out of date" box this time — good.
- Two big numbers: "84.6% of 680 trades made money" and "-$3,922.13 largest fall from a peak". Clear.
- "Where did the money go?" waterfall (before costs / slippage / commissions / after) — instantly readable, best chart on the page for me.
- Equity curve is NOT on the first screen: I have to scroll past the waterfall to reach "How did the account do over time?". I asked for the equity curve; it should be the first chart.
- Equity curve itself is clean, with drawdown underneath. X axis again has a stray "16 Oct" label between "Aug 2024" and "2025" (same bug as the first backtest page).
- Trade histogram: again a grey bar next to $0 with no label of what it is (~60 trades). Same confusion as last time.
- Month heatmap: fine; no numbers in squares, need "Show as table".
- Trade table prices shown to 4 decimals ("$0.1752", "$0.0976"), many exits exactly "$0.02". Odd-looking but I can live with it.
- Plenty of exits not at 3pm: "later than planned: 1 minute later", "from an earlier trade: a trade 3 minutes old". Honest, but the page buries that only 323 of 680 closed at the planned time.
- Bottom: "Claude Code, through the MCP server. Made 11 Dec 2026, 05:57, engine 7.2.0." — developer words.

"Change and run again" on this page: again only Symbol / From / To. **No exit time field.** To change 3pm to 2pm the only route is "Edit the plan as JSON". So the one thing I wanted to change by hand I can't. I have to ask again.

Verdict Q2: honest, first line answers, page loads fast; the run itself was slow (110 s) and the equity curve I asked for sits below the fold.

Next: same backtest, close at 2pm instead — asking, since the page won't let me change the time.

## Turn 4 (last): answer to Q3 ("same thing but close at 2pm instead of 3pm. better or worse?")

Speed: assistant answered in **18 s** (the original backtest took 110 s). Fine for me.

Chat first line: "**Closing at 2pm did slightly worse: a net loss of $4,220.75 over 680 trades (-4.22% of the $100,000 account). Closing at 3pm lost $3,752.12.**" That is exactly the answer: worse, by how much, both numbers. Best first line of the day. Second line: "That gap is small enough that it could be chance." Good, honest.
Then ~60 lines again. Two things in there confused me:
- "could be chance" (by the average, p = 0.57) and then "The sign test rules out chance for that split (p reported as 0.0)". So is it chance or not? A trader reading fast gets two opposite verdicts. "p reported as 0.0" is lab talk.
- The side-by-side list (3pm vs 2pm) is useful, but as text bullets, not a table.

Result page http://127.0.0.1:8840/r/4b59520da8cb (opened ~1.0 s, no console errors, no failed requests)
- My question sits on top: "same thing but close at 2pm instead of 3pm. better or worse?" — and the big headline under it is "Over 680 trades from 18 Jan 2024 to 10 Dec 2026 this lost $4,220.75 after costs..." **The page never says better or worse.** No 3pm number, no "vs", anywhere on the page I scrolled. The answer to my actual question lives only in the chat. If I come back to this page tomorrow I can't tell which won.
- Same issues as the 3pm page: equity curve below the waterfall (not first screen), stray "16 Oct" x-axis label between "Aug 2024" and "2025", unlabelled grey bar at $0 in the trade histogram.
- "Change and run again" still Symbol / period / "the plan itself" — no exit-time box.
- Bottom: "Compare with... tick this and the other backtests in the library, then choose Compare." The link just dumps me on the Library (419 entries, other people's stuff on top: "On SPY options over whatever period you have, compare (a)..." and NQ breakouts). My two backtests were not on the first screen. I had to search "3pm" to find them, tick both boxes, press Compare. Four steps for what the page could have shown.

Compare page http://127.0.0.1:8840/compare?ids=4b59520da8cb,e8e6526364c3 (opened in ~1 s)
- This is the page I wanted: two equity curves on one chart, blue under orange at the end. Readable in 3 seconds.
- But it's labelled with my chat sentences, not the setting: "same thing but close at 2pm instead of 3pm. better or worse?" vs "sell a SPY 0DTE put credit spread every day at 10am", both with the sub-label "sell a put and buy a put every session". Nothing says "14:00 exit" vs "15:00 exit". The right-edge legend truncates to "sell a SPY 0DTE put cre" / "same thing but close at".
- Headline: "2 strategies over 680 common sessions, 19 Jan 2024 to 10 Dec 2026" — doesn't say which won. Further down it does, in one long sentence that repeats my whole question twice as a name: "same thing but close at 2pm instead of 3pm. better or worse? made $0.69 a session less than sell a SPY 0DTE put credit spread every day at 10am on average."
- The cost buttons ($0.00 / $0.35 / $0.70 / $1.00, slippage 0-5%) are a nice touch I'd actually click.
- Numbers match the chat (−$4,220.75 vs −$3,752.12; 128 vs 479 sessions; range −$3.10 to $1.72). Consistent, good.

Not done: I never asked the same question twice, so I can't say whether a repeat comes back instantly.

## Overall verdict

Three questions: study 5 s, backtest 110 s, change-one-thing 18 s. Pages open in about 1 s every time, no errors. In all three chat answers the first bold line answered the question. That part works.

What would stop me:
1. Too much text. Every answer is 50-70 lines, and so are the pages. I read line one and the chart.
2. I can't change the one number I care about (exit time, 0.5%, 1%) myself. "Change and run again" only does symbol and dates; anything else is "Edit the plan as JSON". So every tweak means asking and waiting.
3. A follow-up's result page doesn't answer the follow-up. "better or worse?" gets a page about 2pm alone. The comparison exists, but I had to dig through the Library to build it, and then it was labelled with my chat sentences.
4. The 110 s first backtest with no sign of progress.

Would I come back tomorrow? Maybe, for a quick "how often" study. Those were fast and the first line answered. For backtests, only if the result page showed the comparison and let me change the exit time myself.

Would I trust a number? More than most tools. It tells me without being asked when something's off: "353 at the planned time, 256 from an earlier trade and 71 later than planned", the skipped days with dates, "2 trades lost slightly more than the spread's maximum loss", and "'10 delta' wasn't checked independently." Numbers matched across chat, result page and compare page. What hurts trust is the chat saying "could be chance" and "rules out chance" one paragraph apart.
