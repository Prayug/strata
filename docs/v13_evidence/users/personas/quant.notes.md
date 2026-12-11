# Quant researcher — turn 1 (first look, 8840)

## Home (http://127.0.0.1:8840/)
- Offline banner is developer-speak: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code". An environment variable name on the front page.
- Examples cover options, futures, account rules — nothing says I can test a strategy on SPY *shares*. Unclear if ORB on the stock is even supported outside the lab.
- Recent research "out of date" notes repeat themselves: "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." Sloppy, and makes me trust the bookkeeping less.
- Library (/library): entries named "6_time_to_move", "8b_es_risk", "1_random_0630" — file names, not questions. "The conversation that made them was not recorded."

## Lab findings (/discover) — the best thing so far
- Headline is honest: "Nothing has survived historical validation. ... tried 16 hypothesis families and 2,958 configurations ... has spent no holdout." 7 Inconclusive, 11 Rejected. Exactly the kind of accounting I want.
- But: top-ranked "Inconclusive" (A1-hv-fade) has validation "−14.3 bp over 260" — negative out-of-sample and still ranked first as "strongest evidence", above Rejected ones with milder validation. A sign flip on validation should not be "Inconclusive".
- Two entries are word-for-word the same hypothesis ("The direction of the first N minutes' return predicts...", both "421 configurations", SPA 0.431) with different numbers — duplicates, not explained.

## Finding record (/discover?finding=a1-orb-gap-0436019d1e015629)
- Very thorough: dev/validation table, session-clustered CI, drift-excess, random-entry placebo, 2x/4x costs, by-year, neighbour plateau grid, SPA and BH. "What could be wrong with it?" is genuinely self-critical ("Only gap-UP days work ... a gap-up drift in 2016-2021, not a breakout effect"; "Buying at 09:31 ... earned more"). Good.
- Inconsistent search counts on the same page: "Its family tried 154 configurations ... SPA ... is 0.17" vs "The review. 144 configurations; SPA 0.21." Which is it?
- Title claims "(and a break against the gap continues too)" but the tested rule is up-break only with gap >= 50.
- NOT stated anywhere: the fill price. "Trade ... when SPY closes beyond its first 15 minutes' range" — filled at that minute's close (look-ahead-ish) or next minute's open? Also the costs: only "after the protocol's costs". Doubling costs moves it by exactly 1.00 bp, so costs are apparently ~1 bp round trip, but the page never says the number or what it includes (spread? commission? slippage?).
- "The rule as the lab stores it" expands to raw JSON (direction/entry/or_break/until: 360) — not a definition a reader can check; "until 360" is unexplained.
- Validation starts "10 Jan 2022" not 3 Jan — gap/embargo not explained.

## Data (/data)
- Switches to a completely different layout (left sidebar, keyboard hints "gv", "gu") from the top-nav pages. Two apps in one.
- Crucial for my 0DTE test: "Intraday options backtests on trade prices ... No bid/ask: the spread is not known." and bid/ask quotes: "no", 0 sessions. So any 0DTE fill is on trade prints. Good that it is said; bad that it is buried on the Data page.
- Footer: "3 simulated sandbox symbols" next to "real market data: IWM · QQQ · SPY" — which symbols are simulated? Alarming without explanation.
- Tools menu: ~20 tools (Patterns, ML research, Optimization, Sensitivity...). Optimization next to a lab that counts trials — does the optimizer's search count toward the lab's multiple-testing tally?

## First question asked
ORB on SPY shares: exact fill rule, costs, number of variants tried.

# Turn 2 — ORB answer and its evidence

## Assistant answer (9.3 s)
- First sentence answers: "-1.44 bp per trade after costs over 1,507 trades", interval -4.6 to +1.49, Rejected. Up front that it could only do 2016-2021 and why (validation/holdout discipline). Good and honest.
- It answered all three of my questions directly: fill = next bar's open after a 1-minute close beyond the range; costs 0.5 bp per side + 0.5 bp on stop fills; spread "the lab doesn't say". It volunteered that the lab's own trial counts disagree (1 vs 2 configurations, 2,960 vs 2,903). That candour earned trust.
- Weak: "I could only test 2016-2021, not 2016 to now" is policy, not data. I can't run plain shares 2022+ without "spending" validation. For a plain baseline I'd want to just see it; the protocol has no notion of "this is a benchmark, not a candidate".

## All three result links are dead (serious)
- http://127.0.0.1:8840/r/i20261211-de27c8 , /r/e0002960 , /r/i20261211-de27c8-orb15-plain all show only: "There is no saved result with the id i20261211-de27c8. Open the research library". (404s.) The assistant handed me addresses that do not exist.
- I found the real record myself via /discover, searching "de27c8": http://127.0.0.1:8840/discover?finding=i20261211-de27c8-orb15-plain

## The finding record
- "Under what assumptions?" (bottom, small grey text) finally states the execution model: "Signals from closed one-minute bars; fill at the next bar's open. Stop at the stop price (or the open beyond it) ... stop and target in one bar counted as stopped ... Costs per side of notional SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill; stressed at 2x and 4x." This is exactly what I needed and it is correct practice (no same-bar fill). But it is the last, faintest paragraph on the page; it should be next to the headline number. Still silent on whether the 0.5 bp is meant to include the half-spread.
- Search count contradicts itself on one page: "Its family tried 1 configurations" vs "The review ... 2 configurations of this family were evaluated"; the investigation list says "1 family, 2 configurations". Also "1 configurations" (grammar).
- Plateau section is an empty template: "Not a plateau by the protocol's rule: — of its — one-step neighbours were positive" then "(an options family, or a configuration outside a recorded grid)". This is a shares rule; the excuse doesn't fit. Should just say "single configuration, no neighbours".
- "Deepest fall from a peak 3,949 bp" — summed bp per trade, not a % of equity; unit not explained, reads like a 39% drawdown.
- "Worst day −345 bp" for a trade whose stop is the other edge of a 15-minute range — plausible only on a very wide-range day (2020?). Not shown which day; I can't click through to the trade.
- A raw developer command with a temp-folder path is printed on the page: "python -m strata.lab rerun e0002960 --registry /private/tmp/claude-501/..." Not for a user.
- "Run it again" reproduced instantly: "e0002960 -> e0002961: the same figures, the same result in every session; same data; same lab code; 0.11 s." Good — and it warns each rerun is counted as one more evaluation. (I did press it, so the tally went up by one.)

## Discover page now
- "17 hypothesis families and 2,960 configurations", 12 Rejected — my idea counted in. Good bookkeeping. Finding title truncated mid-word in the list ("an exit at the c").

# Turn 3 — 0DTE iron condor (result http://127.0.0.1:8840/r/3b9f44c8130f)

## The answer
- Answered every pricing question before the P&L, as I asked: last trade print within 5 min, 3% worse; $0.70/contract; stop checked once a minute on last prints; settlement against SPY official close; no early assignment. Also owned up to last turn's dead links ("That was my mistake ... lab's own ids ... not result ids"). Candid and useful.
- It volunteered the bad news: one trade decides the sign (without the worst trade +$166.19), 2025 vs 2026 opposite, stop fills at -499.9% of credit rather than -200%. Good.
- It flagged its reading of "loss reaches twice the credit" (3x buy-back) instead of silently choosing. Good.

## Result page
- Headline matches the answer: "Over 622 trades from 18 Jan 2024 to 10 Dec 2026 this lost $17.33 after costs. Before costs it made $3,639.00; costs took $3,656.33." Cost waterfall is clear.
- "What exactly was calculated?" -> "Show the plan part by part" is the best definition page I've seen in the app: legs, entry, exit, costs, stale-print rules, "a price can jump through a stop between two looks", early assignment not modelled, unknown strikes not treated as untraded. Exactly what I'd want written down. But it is collapsed at the very bottom.
- Trade drawer (click a row) is genuinely good evidence: each leg's recorded print, the fill after slippage, delta at entry, and the contracts' own one-minute charts with the fills marked. I could check the arithmetic: 30 Jan 2024 legs 0.14/0.03/0.11/0.01 -> fills 0.1358/0.0309/0.1067/0.0103 (3% each) -> net credit 0.2013 -> $20.13 - $2.80 commission = $17.33. Ties out.

## Problems
1. SERIOUS — the worst trade's stop looks late. 19 Nov 2024 (trade 164): credit 0.3559, so the stop is a buy-back of ~$1.07. The 589 call's own chart in the drawer shows it around $0.9-1.0 until ~13:38, then jumping to ~$1.9 within minutes; the stop "fired" at 13:54 at $2.17 — the top of the spike — for -$183.52. The drawer says "Closed at the planned time, 13:54, at a trade recorded in that minute." The cheap wings (575 put, 594 call at $0.01) barely trade; the 575 put chart shows prints around 12:01 and then ~14:52. My suspicion: the stop can only be evaluated when all four legs have a recent print, so a $0.01 wing that doesn't print delays the stop ~15 minutes. This single trade decides the sign of the whole backtest. I cannot confirm from the page: the minute table ("Show as table") is a 10-row box that would not scroll for me (keyboard did nothing).
2. "Price in" column in the trade list is NOT the credit. 30 Jan 2024 shows "Price in $0.2837" = 0.1358+0.0309+0.1067+0.0103 (sum of all four leg prices, buys added to sells); the real net credit is $0.2013. 19 Nov shows $0.458x vs real credit $0.3559. For a short-premium structure this is misleading; anyone reading "price in / price out" as credit and debit gets wrong stop multiples.
3. Exit labels: stopped trades are labelled "at the planned time" (112) — a stop has no planned time. "How were the trades closed? 112 at the planned time, 48 from an earlier trade, 462 settled". Nothing says "stopped" in the summary.
4. "Costs it could bear ... The plan closes positions at a profit target or a stop" — there is no profit target in my plan. Boilerplate.
5. "What the market did: SPY rose 47.6% ... rose during 321 of 622 holding periods" — irrelevant for a delta-neutral condor; the relevant comparison is realised vs implied move.
6. "Checked: ... an independent audit checked all 622 trades against the plan (the stored option prices were read for 200 of them)." So prices were verified on 200 of 622, not all; the sentence leads with "all".
7. Delta is computed by Strata with no stated model (assistant: "doesn't say how"). Deltas shown (-0.09, +0.12) are plausible, but which IV/rate/time convention for 0DTE is unknown.
8. Library (/library): 419 entries, a flat list; no tally of how many option backtests or settings I've tried. The lab counts trials; ordinary backtests are not counted anywhere I can see.

## Next question
The 19 Nov 2024 stop timing and whether stops are delayed by untraded wings across the 160 stops; what "Price in" means.

# Turn 4 (last) — the stop-timing answer and its 10 result pages

## The answer (35 s)
- First sentence answers my main question: yes, the stop waited because the 575 put had no trade in the prior five minutes from 13:30 to 13:53; 13:54 is the first minute the condor could be valued and the stop fired there at the same four prices (-$213.51, matching the original trade). Its reproduction is clever and the numbers tie to my stopped trade.
- It corrected itself unprompted ("I said a stop is 'checked once a minute'. In fact it isn't checked at all in a minute when any leg's last trade is more than five minutes old"). Honest, but it means two earlier answers to me were wrong on the exact point I was interrogating.
- It declined the two things I most needed: how many of the 160 stops fired late (and by how much), and a rerun with the stop valued on stale wing prices. Reason given: no setting exists, five-minute rule is fixed. So the single assumption that decides the sign of my backtest cannot be stress-tested inside Strata. That is the verdict-level finding.
- "Price in" still unexplained ("That column isn't in any tool I have"). Its guess (sum of all four prices) is what I had already worked out myself.
- Trial counting: confirmed that ordinary backtests are not counted as trials anywhere; "Each one calls itself 'one setting'". 110 results in the research list, nobody adds them up.

## The assistant missed that the rule IS written on the page
- On http://127.0.0.1:8840/r/6997bf7d3490 -> "Show the plan part by part" -> Conventions: "An exit is made at the minute the plan's rule decides it when every leg has a trade in the five minutes before; otherwise it waits for the first minute at which every leg has one ... Each trade says how its exit was made (at the planned time, from an older trade, later than planned, or settled), and none but the first is counted as on time."
- So the assistant's "The tools don't state this rule anywhere; I'm inferring it" is wrong: the page states it. But the page's own promise is broken for stops: the 19 Nov stop waited 14 minutes (13:40 -> 13:54) and is labelled "at the planned time", not "later than planned". The stop is only "decided" once the condor can be valued, so the delay never appears in any count. The "on time" label hides exactly the bias I was hunting.

## The result pages
- http://127.0.0.1:8840/r/6997bf7d3490 : headline "The figures of this result are withheld ... Withheld: a check of this backtest failed". The assistant said it "produced no trades because the 575 put never traded". The page says a check failed, and gives no reason in words; "Not confirmed" opens a raw JSON dump starting "what_this_is": "Values of a result that failed its checks. They are not an answer: do not report them..." (text addressed to a program, not to me). A zero-trade diagnostic is called a failed check: confusing, and makes me wonder what else gets "withheld".
- http://127.0.0.1:8840/r/a3730636690f (575 put alone, 13:46-13:59): 6 trades all on 19 Nov at $0.0097 in / $0.0103 out. Consistent with "first priced minute 13:54". But:
  - "14 sessions met the conditions and 6 trades came of them; 8 had no trade. 8 sessions were skipped ..." These are 14 entry minutes of ONE session. Wrong noun, wrong count of sessions.
  - "One setting of the rule ... enter at 13:46; 13:47; 13:48; 13:49." The plan has 14 entry times; the page lists 4 and stops, as if that were the whole setting.
  - "Before costs it broke even" while each trade sells at $0.0097 and buys back at $0.0103: true on raw prints ($0.01/$0.01), the 3% is booked as slippage. OK, but the "Price in/Price out" columns show post-slippage fills while "Before costs" is pre-slippage: two different bases on one page.
  - Account chart y-axis labels read "$100K / $100K / $100K" (cosmetic, a $9 move on $100K).
  - All the scaffolding (drawdown, monthly heat map, "fewer than 30 trades", "What the market did") is printed for a one-day price lookup. The assistant had to misuse the backtester as a price viewer because there is no minute-by-minute option price table for me to open.
- Ten result pages for one question, all with the same long title, added to my library. Fine as an audit trail, noisy as a library.

# Overall verdict

What earned trust:
- The execution model is the right kind: signal on closed bar, fill at next bar's open for shares; option fills on recorded trades, 3% adverse, $0.70/contract; stale-print rule; no early assignment. All written down in "Show the plan part by part" and the lab's "Under what assumptions?" (once I found them, at the bottom, collapsed).
- The trade drawer (leg prints, fills, the contracts' own minute charts) let me catch the stop delay myself. Arithmetic ties out to the cent. The lab counts trials, reruns reproduce exactly, and the assistant volunteered bad news (one trade decides the sign; 2025 vs 2026 flip; trial-count discrepancies).

What breaks it:
1. The condor result's sign depends on a stop rule that silently waits for a $0.01 wing to print. The delay is labelled "at the planned time", is not counted anywhere, and cannot be switched off or stress-tested. I cannot know how many of 160 stops are affected.
2. The assistant gave me wrong mechanics twice before correcting itself, and said the rule was undocumented when the page documents it.
3. Multiple testing is only counted inside the lab. My ordinary backtests (110 in the list) are each "one setting". The lab's own counts disagreed with each other (1 vs 2 configurations).
4. "Price in" for a multi-leg trade is the sum of leg prices, not the credit; nobody can tell me what it is.
5. Dead links in turn 2, a "withheld / check failed" page for what was really a no-trade lookup, "sessions" that are minutes, a "setting" that lists 4 of 14 entries.

Would I come back tomorrow? Yes, probably, for the shares ORB work in the lab: its protocol (fixed periods, holdout, costs stressed 2x/4x, every trial counted) is better discipline than most in-house tooling, and its fill rule is stated. Would I trust a number from Strata? Not an options number with stops, until stops are timed on the short leg (or stale wing prices are allowed with a stated age) and late stops are counted and labelled. A shares-lab number I would trust provisionally, after reproducing it myself.
