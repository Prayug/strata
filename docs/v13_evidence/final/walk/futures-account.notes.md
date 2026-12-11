# Futures and account rules — final walk (port 8850, final-verify copy)
Started 09:43 PST; ended about 10:05 PST.

## (1) /futures before the load
- Headline: "No futures bars are stored yet, so Strata cannot answer a futures question. A sample collected on 11 December 2026 is waiting to be loaded..."
- Source and delay: "A sample collected once, on 2026-12-11, from CNBC's chart data (delay unknown). Strata never fetches CNBC bars: its terms restrict automated collection..."
- It says what it cannot support: no intraday bars of a dated contract yet; micros priced from the larger contract; no ticks or order book.
- Before the load it gives no date span for the bars. The span (10 Sep 2026 to 11 Dec 2026, 67 front-month trade dates) appears only after loading.
- It never says "real-time". Every CNBC row says "delay unknown". After the load, the text has no match for /real[- ]?time|live/.

## (2) Load the sample
- Clicking "Load the sample" opens an in-page confirmation: "Load 50 files of ES, MYM, NQ, RTY, YM, BTC-USD into the futures part of the market store? ... CNBC's terms allow personal research use only, and the delay of these prices is unknown." It offers "Yes, load it" and "Cancel".
- After "Yes, load it": "Done: the sample is loaded. 47 datasets written (47 new) for BTC, ES, MYM, NQ, RTY, YM". It was on the page within about 1 s. The 122 s my first script printed came from its own wait loop, not from the server. One POST /api/futures/sample/load.
- 50 files became 47 datasets, and the page does not say why. From the file names: YMZ26_{1h,1m,5m} and YM_cnbc_front_{1h,1m,5m} both go into YMZ2026 at the same bar sizes. This is honest but awkward.
- A second click cannot happen: after the load the button is gone (0 matching buttons), so it is harmless.
- After the load: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026). That is a short history..." MYM now shows "its own stored bars"; MNQ, MES and M2K show "... bars, scaled". The quality notes are frank (for example "1200 bars with high below low..." on NQ.c daily).
- Contract check: NQ_cnbc_front_1m is stored as NQZ2026. I compared daily closes from May to October against NQU26 and NQZ26 (for example 2026-07-15: front 29996.5, Z26 29994.5, U26 29693.25). The file follows Z26 throughout, so there is no silent roll or substitution. The page calls the pre-10-Sep bars "thin back-month trading", which is right: a few bars a day before September.
- The home page says "a short recent sample of NQ, ES, RTY and YM futures". It leaves out MYM (stored) and BTC. Cosmetic.

## (3) Futures study and backtests through the page's own forms: NOT REACHABLE
- No page has a form that starts a futures study or backtest. The Futures page's "What could I ask?" says "Each question opens a conversation with the assistant". "Run again" (RunAgain.tsx) works only from an existing futures result, and the Library has none (367 entries, no futures symbol). This copy also says: "The assistant is switched off in this copy of Strata: it was started in offline mode". The Futures page does not mention that, yet still offers questions that open the assistant.
- So nothing about Short history, SIMULATED, wiped out, drawdown basis, margin note, 1 versus 5 contracts or the $50,000 account could be seen on a page.
- My own recompute from raw bars (recompute_nq.py): NQ_cnbc_front_1m, trade dates from 2026-09-10 (front month), first touch of +40 or -20 from the open of the 09:30 New York bar, same-bar ties counted apart, window to 16:00 and to 17:00 (both give the same):
  66 days, 62 clear, 17 up first, 45 down first, 4 same-bar (2026-11-10, 11-18, 11-23, 11-24), 0 neither. First 2026-09-10, last 2026-12-10. 2026-12-11 has no 09:30 bar: the data ends at 07:03 New York.
  This equals the lead's figure from the night. There was no page figure to compare.
- The raw file also has bars on Saturdays (2026-10-17, 10-31, 11-07, 11-28) with no 09:30 bar. They did not enter my count.

## (4) /account: backtest a056957201e7 (owner's 7 Dec question: ATM 0DTE call on green, put on red)
Rules: $50,000 start, $3,000 target, $2,000 trailing drawdown taken as end of day, $1,000 daily loss limit that stops the day.
- The page opens with "Start from" set to "Example: 50K evaluation, end-of-day trailing". That example fills in Minimum trading days = 5 and a source line. My first run carried min days 5 by accident. Clearing it changed nothing (130/557/19 both times).
- Size 1: "...passed 130 times, failed 557 times and was still open when the data ended 19 times: 130 of the 687 starts that finished passed, 18.9%." "The 95% interval for that rate is 0.0% to 44.9%... about 4.2 independent stretches of 168 trading days." If every still-open start had failed, 18.4%; if every one had passed, 21.1%. By year: 2024 27/202/0, 2025 7/240/0, 2026 96/115/19.
- Size 5: "between 20.4% and 20.5%... The stricter reading passed 143 times, failed 559 times and was still open... 4 times". Interval 12.3% to 28.4%. By year: 31/198, 60/187, 52/174/4.
- My recompute (walk2.py). Trades from GET /api/lib/results/<id>/trades (706, one page, total 706). The mae values are not in that API, so I read them from the copy's plan_results/a056957201e7.json. I walked every start day: each trade's day is its exit's New York date; the account fails when the closed balance plus the trade's mae is at or under the threshold; the threshold moves to the closing balance minus $2,000 at each new closing high; the daily limit stops the day; the target counts on the closed balance only.
  Size 1: 130 / 557 / 19, 18.9%. Same by year. EQUAL.
  Size 5: daily-limit close at the worst mae gives 143/559/4 (20.4%); close at the limit gives 144/558/4 (20.5%). EQUAL to both bounds.
- Choice the definition leaves open: whether an end-of-day trailing threshold also ends the account on an open loss during the day. The page answers it: "it also ends an account whose open loss touches the threshold during the day". On closed balances only, size 1 would be 224/463/19 = 32.6% (walk.py). The difference is large, and the page names its basis.
- No target: "...survived to the end of the data 115 times and failed 591 times (591 by the drawdown limit). The rules have no profit target, so no start can pass and no pass rate is given." There is no interval and no rate. The page footer still says "a past pass rate promises no future payout" (boilerplate).
- Size "five" and size "1,5": "The size is not a number above zero, so nothing was run. Write it as a plain number with a point for decimals, for example 1.5." No POST was sent.
- Time: the pass-rate response came 427 ms after the page opened (a link to a question already asked, so possibly cached). The 63 s my scripts printed came from their wait loop matching "still running" in the result text.
- After I changed the rules (removed the target), the readback still says "These rules are as entered (source: Strata example (not any firm's terms): replace with your account's own numbers)". "Start from" still names the example. Awkward.
- "the middle half took 33.3 to 72.8" trading days. Fractional trading days; cosmetic.

## (5) /compare?ids=a056957201e7,155f0c393fc0,16f2e8603f8b
- "3 strategies over 36 common sessions, 2 Aug 2024 to 25 Nov 2026". Not shared: "[A] traded 670 sessions that not all the others did, for -$7,372.73; Strategy B traded 673 ... -$4,001.00. The comparison over the shared sessions leaves these out." Then "Strategy E traded on only 36 sessions; the other two share 706 without it. Leave Strategy E out".
- The sums add up. A: 5,020.83 + (-7,372.73) = -2,351.90, which matches A's 706 trades from the trades API (-2,351.90; before costs 5,988.00; costs 8,339.90). B: 4,739 - 4,001 = 738 (709 sessions). With E switched off, B over 706 is 1,116 and its 3 own sessions are -378 (27 Sep 2024, 9 Jun 2026, 10 Aug 2026): 1,116 - 378 = 738.
- Toggles: clicking Strategy E adds &off=16f2e8603f8b. The page then reads "2 strategies over 706 common sessions", "Strategy E is left out. With it, all 3 shared only 36 sessions. Put Strategy E back". Putting it back restores 36. "Each strategy's own full history" gives "3 strategies over 709 sessions in all" and a table from each strategy's own sessions.
- Colours stay fixed per strategy in the cards, the legend, the lines and the table: A blue rgb(51,140,237), B orange rgb(231,102,36), E green rgb(0,168,136). They stayed the same when E was turned off.
- Three Strategy E variants (0%, 1%, 3% slippage) compared together are labelled "0% slippage", "1% slippage" and "3% slippage", so they can be told apart.
- Awkward wording: "traded 670 sessions that not all the others did". A's card label "Backtest buying one ATM SPY 0DTE call ... when the first five-minute candle is green" is the question cut short; its subtitle gives the put side.
