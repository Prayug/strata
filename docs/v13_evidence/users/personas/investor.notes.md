# Investor (50s, buy-and-hold SPY/QQQ) — notes

## Turn 1: first look (2026-12-11)

Technical note: the first launch of the page driver failed (Chrome failed to start: "Library not loaded ... Google Chrome Framework"); a retry worked. Not the app's fault.

### Home, http://127.0.0.1:8840/ (01_home.png)
- Headline "Ask what the market has done before." is inviting and fits me.
- Subtitle: "every trading day of SPY, QQQ and IWM, minute by minute since 2016 ...". I read this as "history starts in 2016", which would miss 2000-02 and 2008, the drawdowns I care about most. Only the Data page told me daily SPY goes back to 1993-01-29 and QQQ to 1999-03-10. The home page should say "daily since 1993 (SPY) / 1999 (QQQ)".
- The offline notice uses "STRATA_OFFLINE is set" and "Claude Code". Means nothing to me. (Expected in a test copy, but the wording would be wrong for a real person too.)
- "WHAT CAN I ASK?": 0DTE calls, NQ opening range, ES with 6-point stop, "$50,000 account with a $3,000 target and a $2,000 trailing drawdown". None for a long-term holder. Only the first example ("gap down of 0.5%") is about prices, and it's still a day-trader question. I'd come away thinking "this isn't for me".
- "RECENT RESEARCH": "6_time_to_move", "8b_es_risk", "4_asia_high", "(0 censored)", "driftless path". Off-putting jargon, and it fills the front page.
- Repeated "out of date : It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." The same sentence twice in one note, plus a stray space before the colon.

### Library, http://127.0.0.1:8840/library (02_library.png)
- "369 entries." Newest first, all futures/options items with names like "8b_es_risk". Searching "drawdown" found 1 entry: a 0DTE options backtest. Nothing for me.
- Every old entry has a long "out of date" paragraph about engine versions, "At the money is now counted over the listed strikes". Noise for me.

### Tools menu (04_tools.png)
- The top "Tools" item opens a dropdown of 20 entries (Strategy IDE, Forward validation, Experiment registry, ML research...). "Market behaviour" was the only one that sounded like it was for me.

### Data, http://127.0.0.1:8840/data (03_data.png, 05_data_qqq.png)
- Opening it changes the whole look: the top bar disappears and a dark sidebar appears with "Strategy IDE", "Forward validation". It feels like a different program.
- Useful: SPY daily 1993-01-29 to 2026-12-10 (8,525 sessions), QQQ daily 1999-03-10 to 2026-12-10 (6,983). That reassures me.
- A big red box "Alpaca: BLOCKED, no credentials" plus a long Databento sign-up guide with "$125 of free credit", "cbbo-1m", "OPRA". Alarming. I wondered if something was broken. I don't need any of it.
- Footer: "3 simulated sandbox symbols" and a bell with "19". No idea what either means.

### Market behaviour > Historical drawdown recovery, http://127.0.0.1:8840/encyclopedia/drawdown-recovery (08_drawdown_recovery.png)
- The closest thing to my questions. Headline: "SPY closed 10% or more below its one-year high on 1683 sessions; 60 sessions later it was higher on 56.5% of them (all sessions: 69.7%), with an average change of +1.2%."
- Good: it's honest that "one bear market contributes hundreds of them".
- Confusing: 56.5% against 69.7% reads to me as "buying after a 10% fall was WORSE than buying any day", but the table's "Reading" says "– within chance" (p 0.524). The headline doesn't say whether that gap means anything. "60 sessions" means about 3 months, but I had to work that out. "p, corrected", "Holm", "resample whole calendar weeks" mean nothing to me.
- The chart's x labels are cut off ("10%+ below the 1-yea...").
- It doesn't tell me how deep the drops were or how long the recoveries took, which is what I actually want first.

## Turn 2 (2026-12-11)

### Assistant's answer to "worst drops SPY has had from a peak to the bottom ... how long to get back to the old high?"
- Result: refused, no result pages. "I can't calculate this from Strata."
- Credit: honest. It said what it checked (SPY daily 1993-01-29 to 2026-12-10, 8,525 sessions) and didn't pass off something nearby as the answer. It offered two alternatives and said plainly that both answer a different question.
- But for me this is THE basic question about holding an index: how deep did 2000-02, 2008-09, 2020 and 2022 go, and how long until I was back to even. Any free charting site shows it. A research app that has 33 years of SPY closes and can't answer it is a big letdown. My first real question and I got nothing.
- The answer talks in the app's own terms: "Its study plans", "The closest thing a plan can describe", "N can be at most 400 sessions", "When I tried a longer window, the tool refused it", "The plan language also can't mark...". I don't know what a plan, a tool or a "plan language" is, and I don't need to. "The tool refused it" makes it sound broken. It should just say "Strata can only look back about a year and a half from any day, so it can't find the all-time high."
- It also didn't point me to the page I found myself, Market behaviour > "Historical drawdown recovery" (http://127.0.0.1:8840/encyclopedia/drawdown-recovery), which uses the same "one-year high" idea. I expected it to say "the closest thing in Strata is this page".
- "Your own list. If you give me the peak, bottom and recovery dates..." That's backwards: those dates are exactly what I came to find out.

### Market behaviour index, http://127.0.0.1:8840/encyclopedia (09_mb_index.png)
- 12 studies. Only 3 are about anything longer than one day: "Recovery after a large decline" (a sharp ONE-DAY decline, 1/5/20 sessions), "Consecutive bullish and bearish sessions" (the next session), "Historical drawdown recovery". The other 9 are gaps, opening ranges, VWAP, time of day, weekdays. Nothing on yearly returns, nothing comparing SPY with QQQ over years, nothing on how deep or how long drawdowns were.
- The sidebar switch at the bottom is already on "Simple", yet the menu still lists "Strategy IDE", "Visual builder", "Forward validation", "Experiment registry", "Futures", "Account rules". If that's the simple view, it isn't simple for me.
- "Research this as a hypothesis" is the big orange button. I'm not testing hypotheses, I want to know what happened.

### Knowledge base, http://127.0.0.1:8840/findings (10_kb.png)
- Subtitle "What your research has established so far". It's not my research. These are someone else's findings (or the app's own demo).
- Every card stops at 2020-02-18 ("1993-02-01 to 2020-02-18"). That leaves out the 2020 crash and 2022, the very periods I'd want counted. Nothing says why.
- The same finding is repeated: "SPY fell 2.25% or more ... 58.9% of 197 sessions against 53.2%" appears about 6 times in a row. Worse, the identical figures (58.9% vs 53.2%, p 0.107) are labelled "not supported" on one card and "suggestive" on the next. Which is it? That makes me trust the grades less.
- "21-session realised volatility", "matched difference", "persists after matching", "Open the notebook", "Build a strategy from it", "reproducible · cddcd06f". Not my language.

## Turn 3 (2026-12-11)

### Assistant's answer to "how many calendar years higher / lower, SPY and QQQ, worst year"
- The written answer is the best thing I've had from Strata so far. First sentence answers exactly what I asked: "SPY finished higher in 23 of the 32 full calendar years ... QQQ ... 20 of the 26 ... worst year for both was 2008: SPY fell 38.28% and QQQ fell 41.94%." Plain words, down-year tables worst first, honest limits ("Price only ... not total returns", 2011 and 2015 "might not have been down at all"). It explained why 1993/1999 and 2026 were left out. This is what I wanted.
- One oddity: "the data stops at 2026-12-10, before the year ends." Fine, but it offers to show 2026 so far; good offer.

### Result page SPY, http://127.0.0.1:8840/r/46cafbd8deb6 (11_r1_top.png, 16_r1_a/b.png, 15_r1_p1-3.png)
- The page does NOT show what the answer told me. The worst year (2008, −38.28%) and the table of down years appear nowhere on the page. Under "Third measure" it promises "The sessions themselves, one row each with its date, with the columns "calendar-year change %" ..." and then shows only "SPY. 33 sessions meet the conditions." No table. Clicking "Third measure" did nothing. So I can't check the assistant's table against the page.
- Big headline "71.9% / 23 of 32 sessions". The page never says which fund it's about at the top (the question at the top mentions both SPY and QQQ). It calls the 32 years "sessions". I asked about years.
- The biggest sentence on the page, in large type right under the number, is: "No 95% range is given for the share: the outcome spans 253 sessions, so neighbouring sessions share most of it, and the sessions fall in only 11 separate 152-week blocks (at least 12 are needed)." Means nothing to me, and it's given the most prominent spot. The same sentence is repeated again lower down.
- "What was counted: Sessions on which this session's close is above the final close of the previous year, out of the sessions on which the session is in December and the session is the last session of its month." Correct once I decode it, but a roundabout way of saying "years that ended higher than they started".
- "How does it compare?": "This measure 71.9%" against "Every session 71.9%". Compared with what? I had to read the paragraph to guess that "every session" means "any day of the year, is it above last year's close". Not a comparison I asked for or care about.
- "Was it the same every year?": a bar chart where each year is either 100% or 0% ("It ran from 0.0% in 1994 to 100.0% in 1995"). With one value per year that's just up/down, and it hides how much each year went up or down — the one chart I'd actually want (yearly % change bars) isn't there.
- "Was it the same on every day of the week?": "Mon 50.0%, Tue 80.0%, Wed 80.0%..." for which weekday Dec 31 fell on. Meaningless, and it could mislead someone into thinking the weekday matters.
- "Which sessions were these? ... Choose one to see its one-minute candles." A list of Dec 31 dates with "Happened yes/no". No % change column. One-minute candles are of no use to me.
- Footer: "Claude Code, through the MCP server ... engine 7.2.0". Jargon. "Checked: two independently written programs calculated this ... and agree" is reassuring, I'll take that.

### Result page QQQ, http://127.0.0.1:8840/r/796180a626bf (13_r2_top.png)
- Same layout. Headline "76.9% / 20 of 26 sessions" under a question that starts "Since SPY started...". Nothing near the top says this page is QQQ. I'd have thought it was the SPY figure until I found "QQQ. 27 sessions meet the conditions." far down the page.
- "27 sessions meet the conditions" vs "26 sessions" counted vs "20 of 26": three different counts for one thing. The 27th (the first year) is explained as "could not be determined", but only in small print further down.

### Library, http://127.0.0.1:8840/library (18_library_top.png, 19_lib_search.png)
- Newest entries are other people's futures questions ("Which session moves NQ the most: Asia, London..."). Searching "calendar years" found my two results as TWO separate groups with the identical title "Since SPY started, how many calendar years did it finish higher than it began, and how…" and "1 result" each. They should be one item with two results. Only the grey snippet tells them apart ("QQQ. On 20 of 26 ..." / "SPY. On 23 of 32 ..."); credit: the snippet does include the range "from -38.28% to +34.95%", which is more than the result page shows prominently.
- The group page (http://127.0.0.1:8840/i/sf16b4d71752f) again shows "76.9%" under "Since SPY started..." with no QQQ label, plus the 152-week-blocks sentence in big type.
- (My attempt to click the "Part of ..." link failed because I typed three dots where the page shows an ellipsis character; my mistake, not the app's. I reached the same group page from the Library instead.)

### Next question (asked at end of turn 3)
"Suppose I'd bought SPY every time it had dropped 10% from its high and then just held it for a year. How did that year usually turn out, compared with buying on any old day? And the same for QQQ."

## Turn 4 (2026-12-11, last turn)

### Assistant's answer to "bought SPY every time it dropped 10% from its high, held a year, vs any old day; same for QQQ"
- Result: no number, no result pages. After 60 seconds it asked me a question instead: "when you say "its high", do you mean the 52-week high".
- Fair question, well explained: it says why the two readings differ ("In 2002–2006 and again around 2009–2012, SPY stayed more than 10% below its record high for years") and lays out exactly what it would calculate (first day of each drop only, 252 sessions held, average/median, how often higher, the any-day comparison, a chance test, price only). That's careful and honest, and the "only the first day of each drop counts" detail is the kind of thing I wouldn't have thought of. Credit.
- But for me, "dropped 10% from its high" means from the top, the record high. That is again the reading Strata can't do ("the one I told you earlier Strata can't follow"). Two of my three real questions have now hit the same wall: Strata can't see a high further back than "the last 400 sessions". For a buy-and-hold investor the record high IS the reference point.
- Still app-speak: "The highest close a plan can look back to", "I've checked that Strata accepts this study (it's checked, not run yet)". I don't know what a plan is, and "checked, not run" means nothing to me. Just say "I can do this; shall I?".
- It didn't mention that the "Historical drawdown recovery" page (http://127.0.0.1:8840/encyclopedia/drawdown-recovery) already does this exact 52-week-high, 10% idea for SPY (3 months out, not 1 year). Pointing me there while I decide would have given me something today.
- Net: I leave without an answer to this question. I'd have preferred it to run the 52-week version straight away, say clearly "this is from the 1-year high, not the all-time high", and offer the alternative afterwards. The question cost me a round trip and I got nothing.

### First-launch copy, http://127.0.0.1:8841/ (21_fresh_home.png) and its Library (22_fresh_library.png)
- Home looks identical to the other copy: same "STRATA_OFFLINE is set ... Claude Code" notice, same day-trader examples (0DTE, NQ opening range, ES 6-point stop, $50,000 account target).
- It still says "and a short recent sample of NQ, ES, RTY and YM futures", and the examples include "Test NQ ..." with a "Futures page" link, although I was told this copy has no futures data loaded. A new user would try that example and (I assume) hit nothing. The home page should not promise data that isn't there.
- Again "minute by minute since 2016" is the only date on the page; nothing says daily SPY goes back to 1993.
- Library on this copy: "361 entries" already, the top ones "out of date" with the same doubled sentence ("It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0."). Not what I'd expect on a first launch, and the doubled sentence is still there.
- Library entries come in pairs: the study and a "conversation" row with the same title and no text. Two lines for one thing.

## Overall verdict

What I came for, and what I got:
1. How bad have drawdowns been, how long to recover: REFUSED ("I can't calculate this from Strata"). The most basic question for an index holder.
2. How often a year ends positive: ANSWERED, well, in the written reply (SPY 23 of 32, QQQ 20 of 26, worst 2008: -38.28% / -41.94%). But the result pages didn't show the worst years or the year-by-year table the reply quoted, called years "sessions", and led with a sentence about "152-week blocks".
3. Buying after a 10% fall and holding a year: NOT ANSWERED. A reasonable clarifying question, but only because the natural meaning (from the record high) is again out of reach.
4. QQQ vs SPY recovery speed: never got to it; given (1), I expect the same refusal.

Would this person come back tomorrow? Probably not. The front page, the Library, the Tools menu and the Market behaviour pages are all written for day traders and options people (0DTE, NQ, ES, VWAP, opening ranges, account targets). The one long-horizon study that fits ("Historical drawdown recovery") stops at 60 sessions and doesn't show depth or recovery time. One good answer in four questions, and the two "can't do" answers come from the same limit (no look-back beyond about 400 sessions), which rules out exactly the record-high and drawdown questions a retirement investor asks.

Would they trust a number from Strata? The written answers I did get I would trust more than most sites: the assistant refuses rather than fudges, states its limits (price only, no dividends, which years were left out), and the pages say two independent programs agreed. That honesty is the best thing about it. What undercuts trust: the result page not showing the figures the reply quoted, the Knowledge base giving identical figures two different grades ("not supported" vs "suggestive"), cards stopping at 2020-02-18 without saying why, doubled "out of date" sentences on hundreds of entries, and app vocabulary in the replies ("plan", "the tool refused it", "checked, not run yet") that makes it sound unfinished.

Things not asked but expected to be missing (individual stocks, bonds, dividends): the assistant volunteered "price only, prices aren't adjusted for dividends" each time, which is honest; I didn't test individual stocks or bonds.
