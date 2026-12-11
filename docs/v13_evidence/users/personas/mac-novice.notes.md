# Mac novice, turn 1 (first-launch copy, http://127.0.0.1:8841)

## Home page (/) — screenshots 01, 02, 04, 05
- Headline "Ask what the market has done before." is clear and friendly. The examples list helps me guess what to type.
- Right under the question box: "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet. Start Strata without STRATA_OFFLINE to ask Claude Code." My Mac IS on the internet. I do not know what STRATA_OFFLINE is, where it is "set", or how to "start Strata without" it. It reads like an error and offers nothing I can click. First thing I see after the headline is a scary message.
- The intro promises "a short recent sample of NQ, ES, RTY and YM futures", but lower down the same page says "No futures bars are stored in this data folder yet". Which is it? ("bars", "data folder" also mean nothing to me.)
- This is supposed to be a brand-new copy, but "RECENT RESEARCH" is full of someone else's work: "Strategy E's sessions: Strategy D (reverse), gross", "Common sessions (A,B,C,D all tradeable)". Almost every row is tagged "out of date" with paragraphs like "It was calculated by engine 7.1.0; the engine is now 7.2.0 ... a session on which a condition could not be checked is now in neither the count nor the baseline". The same sentence about the engine is printed twice in a row. I can't tell if I broke something.
- Clicking an example copies it into the box (turns amber). OK, but nothing tells me I still need to press Enter.
- Full-page screenshot (02) shows a huge empty black area below the examples; the research list only appears once I scroll. Minor.

## Tools menu (screenshot 03)
- 3 friendly items on top (What the lab tried / Futures / Account rules), then 20 more: "Strategy IDE", "Forward validation", "Experiment registry", "Sensitivity", "ML research"... Overwhelming. Footer "⌘K searches everything" is nice.

## Futures page (/futures) — screenshots 06-10, 17
- GOOD: the first sentence tells me plainly "No futures bars are stored yet... A sample ... is waiting to be loaded". There is one obvious button "Load the sample", and it asks before doing anything ("Yes, load it" / "Cancel") and says "It adds; it changes no other data." That reassured me.
- Jargon right next to the button: "50 files wait in /private/tmp/claude-501/.../imports/futures_sample", "front-month sessions", "Coinbase's public API", "market store, as their own datasets". The file path is meaningless to me.
- "the sample collected tonight" vs "collected on 2026-12-11" — fine, but which night?
- After "Yes, load it" the page changed within ~2 s with NO "Done / loaded 50 files" message; the headline just became "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates". I had to work out myself that it worked.
- The confirm box promised BTC-USD (bitcoin?) too; the new headline lists ES, MYM, NQ, RTY, YM and no BTC. And MYM appears although the page said micro contracts "are priced from their larger contract's bars". Inconsistent to me.
- Heading "What can this data support, and what can it not?" only lists what it can NOT do.
- Quality table is a wall: "29697 of 121002 bars (25%) are from before 2026-09-10, when ESZ2026 was not the front contract: thin back-month trading", "1 weekdays without bars" (grammar).

## Importing my own file (bottom of /futures) — screenshots 11-16
My file: ES=F.csv, a daily price download (Date, Open, High, Low, Close, Adj Close, Volume).
- The form asks things I cannot answer: "What the file holds: One dated contract / A continuous series, rolled by its provider", "Contract (such as NQZ2026 or NQZ26)", "Time zone of the file's times", "A bar's time is its start/end".
- First try with defaults: the Contract box looked filled in (grey "ESZ2026") but that was only a hint. Error: "The file could not be read: a dated contract needs `contract` (NQZ2026 or NQZ26). Nothing was stored." Backticks around `contract`, and the example says NQ although I picked ES.
- I typed ESZ2026 (copying the hint): it read "51 bars of ESZ2026 (1d)" and warned "51 bars (100.00%) have a price off the 0.25 tick grid" and "daily_basis unknown (which hours a bar covers is not stated)". I don't know if that is bad.
- With "A continuous series": "Strata read 51 bars of ES.c (1d) ... 1 roll windows: 0 rolls located by their size, 1 unlocated (each day of those windows is its own segment)". Gibberish to me. It still let me press "Store these bars" even though 100% of prices were flagged.
- Stored: "Stored 51 bars as dataset import/ES.c/futures/trade/1d/v1." The good part: it showed me a check before storing and said "Reading stores nothing". The bad part: every message is in code-speak, and nothing told me whether my daily file is actually useful for questions. The headline at the top still only talks about "intraday bars" and doesn't mention my file.

## Data (/data) and Settings (/settings) — screenshots 18, 19
- Clicking Data or Settings in the top bar throws me into what looks like a DIFFERENT app: the top bar is gone, a dark sidebar with odd codes ("gv", "gu", "gc", "ga") appears, a "Simple / Advanced" switch, and a status strip "engine 7.2.0 · 3 simulated sandbox symbols · bell 19". No obvious way back to the friendly home page except "Ask" in the sidebar.
- Data header shows a computer path and "market 2.4 GB · results 242.6 MB". The table only covers IWM/QQQ/SPY — no sign of the futures I just loaded or my own file.
- A red box "Alpaca: BLOCKED, no credentials" — alarming; I don't know what Alpaca is or whether I need it. Long instructions mention "API Keys", "`strata access alpaca` in a terminal", Databento credit and billing. Exactly what I'm scared of.
- Settings: a wall of "AI INTERPRETER", "Ollama URL", "CONTEXT ASKED OF A LOCAL MODEL (TOKENS)", "RETRIES ON A TRANSIENT ERROR", "Hosted-model spending limit". I would not touch anything here. The amber "Save changes" button looks active although I changed nothing.

# Turn 2 — the assistant's answer to "Did my file go in properly? ... how many days did the S&P futures finish higher?"

## The written answer
- First sentence starts "I can't see your file anywhere in Strata." But on the copy I used, the Futures page (http://127.0.0.1:8841/futures, screenshot 25) lists it plainly: "ES.c · continuous, rolled by its provider · import · daily · 51 · 1 Oct 2026 to 10 Dec 2026". So the assistant told me my file did not load when the page shows it did. I don't know whom to believe. (It also answered from http://127.0.0.1:8840 — the result page is on the other copy — but as a user I just see two parts of "Strata" contradicting each other.)
- It says the daily ES series' list "doesn't say where they came from"; the Futures table I see has a Provider column saying "cnbc" for the 1997-2026 one and "import" for mine.
- Its fix for me is a Terminal command: "the import is `strata futures import <file> ES`, from a CSV or Parquet file of bars". I have never opened Terminal, and I already used the import form on the Futures page. It never mentions that form. Exactly the kind of words (Parquet, bars) that scare me.
- It says "Futures studies and backtests refuse daily bars anyway, so even if one of those were your file, it couldn't be used here." Then why did the import form happily read and "Store these bars" from my daily file without warning me it would be useless? I only learn that now, from the assistant.
- The numbers part is mostly understandable: "up on 45.3% of 64 dates ... full electronic day" and "51.6% ... regular hours". The explanation of the two kinds of "day" is helpful. But I asked HOW MANY days and it refuses: "The tool gives these as percentages, not a count of days." What tool? 45.3% of 64 is about 29 — why can't it just say that?
- Ends with "result 43a244df2939" — a code, means nothing to me.

## Result page http://127.0.0.1:8840/r/43a244df2939 (screenshots 20, 21, 22)
- The big headline does NOT answer my question: "eth: on average the high was 48.2 points above the open and the low 70.9 below; mean change -13.6 points (64 dates); rth: ...". What are "eth" and "rth"? Nothing about how many days went up.
- The chart shows "mean up points" and "mean change points" — again not up days. The 45.31 / 51.56 I was told about are only hidden in column "up days %" of a 14-column table ("mean share of day range", "mean share of day volume"...). I would never find it.
- "No baseline applies to this measure. Each interval comes from resampling whole blocks of trade dates." Meaningless to me.
- GOOD: "What is the sample?" says in plain words "Still months, not years: one market period" and that the source is CNBC chart data collected once. Honest. "What was left out, and why?" is also clear (5 dates cut short, 1 with no bars). But "For example 26 Nov 2026, 27 Nov 2026, 11 Dec 2026" lists 11 Dec in both the "cut short" and "had no bars" lines — which is it?
- Full-page screenshot only captured the top (the page scrolls inside a box), so I paged down by keyboard.

## Library (http://127.0.0.1:8841/library, screenshot 24)
- On my "first launch" copy: "361 entries" of someone else's research, mostly SPY strategies, nearly every one flagged "out of date" with the duplicated sentence "It was calculated by engine 7.1.0; the engine is now 7.2.0. It was calculated by engine 7.1.0; the current engine is 7.2.0." My S&P futures question is not in it (it was saved on the other copy).

## Tools > What the lab tried (http://127.0.0.1:8841/discover, screenshot 27)
- Says "No findings yet" and then further down "No investigation has been run from the application yet. The findings above came from the lab's own research teams." There are no findings above. Contradiction.
- The investigation box again shows the "STRATA_OFFLINE is set" message.
- After I picked "What the lab tried" from the Tools menu, the screenshot still shows the Tools menu open over the page, covering the headline (may be because the pointer was still over it, but it hid the page).
- "pre-registered hypotheses", "8 families, 4,000 configurations", "It cannot spend a holdout" — not for me.

## Account rules (http://127.0.0.1:8841/account, screenshot 28)
- The clearest page so far in tone: "Would this strategy have survived my account's rules?" and an honest note "Strata has no firm's rules built in". But "Pick a stored backtest" offers only someone else's 29 SPY strategies ("Strategy E's sessions: Strategy D (reverse), gross"); "Maximum drawdown: Trailing, end of day" is jargon. Not something I can use on day one. I did not press anything.

# Turn 3 — the assistant's answer to "did my file go in or not? ... how many days went up (a number)? ... what are eth and rth?"

## The written answer
- GOOD: it admits its earlier mistake in the first lines ("I also got something wrong last time"). That builds some trust.
- GOOD: the eth / rth explanation is the clearest thing I have read in Strata: "eth: the full electronic session, from 18:00 New York time the evening before to 17:00 ... rth: regular trading hours, 09:30 to 16:00 New York time, the same hours as the stock market." Finally I understand why there were two numbers.
- Still no straight answer to "did it go in?": "If it says 'import', your file loaded". It tells me to trust the Futures page over itself. So the assistant cannot see the thing I can see.
- It says "Futures studies refuse daily bars, so I can't count up days from your file." But the Futures page itself (http://127.0.0.1:8841/futures, "What can this data support, and what can it not?", screenshot 34) says: "It can support whole-day studies on the daily series (nothing inside a day ...)". Counting days that closed up is a whole-day question. The page and the assistant contradict each other.
- Again sends me to Terminal: "Import it with `strata futures import <file> ES`". I used the import form on the Futures page; it never mentions that. And I do not have "intraday bars"; I have the daily file I downloaded.
- I asked for a NUMBER of days, twice now. It still gives "45.3% of 64 dates" and "51.6% of 64". 45.3% of 64 is 29 days and 51.6% is 33 days; I worked that out with a calculator. It says it ran two more tries that "came back empty", and offers to list 64 days instead. Feels like it is being difficult over a simple sum.
- Its explanation of the empty runs: "the method I used left out every one of the 67 dates". Code-ish, and it used my question's time on two failed runs.
- More codes: "result 43a244df2939", "results 2a5e419bd784 and bc9d1c0c483c".

## The two new result pages: http://127.0.0.1:8840/r/2a5e419bd784 and http://127.0.0.1:8840/r/bc9d1c0c483c (screenshots 29, 30)
- The headline: "This result is withheld: it was not confirmed, so it has no figures." Further down the same page: "Confirmed: studies.py (numpy over the frame) and studies_ref.py (plain loops ...), row for row". So is it confirmed or not? Withheld sounds like something went wrong or is being hidden; the assistant called them "empty". Three different words for one thing.
- The real reason is hidden in a list of "Assumptions" half way down: "Only 0 trade dates were usable: too few for a share or an average to mean much." The headline should just say "No days could be used, so there is no answer."
- The "What exactly was calculated?" sentence is unreadable even for a careful reader: "every trade date, on the trade dates when the full electronic session ... moved >= 0.25 points: what the full electronic session ... did, beside every date with both windows. A price path, no costs; a bar that reaches both levels is counted apart, with bounds."
- "numpy", "moving-block bootstrap", "seed 0", "[start, end)", "max(5 minutes, one bar)", "studies.py" — programmer words on a page meant for me.
- It says "longer intraday history needs the user's own files (strata futures import)" — Terminal again.
- The two pages are identical except for the hours; a "Change and run again" button at the bottom. I did not press it.
- The top bar highlights "Library" on a result page I opened from a link (minor).

## Futures page again (http://127.0.0.1:8841/futures, screenshot 33)
- My file IS there: "ES.c · continuous, rolled by its provider · import · daily · 51 · 1 Oct 2026 to 10 Dec 2026". But directly above it is ANOTHER row also called "ES.c ... cnbc ... 7,328 ... 9 Sep 1997 to 10 Dec 2026". Two things with the same name: no wonder the assistant mixed them up. Strata named my file the same as its own.
- Nothing on my row says "can't be used for studies" (which the assistant claims) or "can be used for whole-day studies" (which the page's own summary claims). The only remark: "51 bars (100.00%) have a price off the 0.25 tick grid" — which sounds like all my data is wrong, and nobody tells me whether that matters.

## ⌘K search (http://127.0.0.1:8841/, screenshots 31, 32)
- Typed "my file". The list under "Research sessions" did not filter at all: it shows other people's sessions like "Is the first five-minute candle a good predictor of the day?" four times in a row, "Buy ATM SPY 0DTE calls at 6:30 AM Pacific...". Nothing about my file, the Futures page or importing. The search "searches everything" but found nothing useful and gave no "no matches" message.

# Turn 4 (last): the assistant's answer to "the page says whole-day studies on the daily series work. On how many of my 51 days did the close beat the open? And why is my file also called ES.c?"

## The written answer
- First sentence: "I can't give you that number." That is honest, but it is the third time running I asked for a simple count and got none. For my one simple question, I never got a number of days from Strata.
- It says the futures guide refuses daily bars. The Futures page I read (http://127.0.0.1:8841/futures, screenshot 34) still says "It can support whole-day studies on the daily series". The assistant now says "I can't check what the Futures page says ... It may be a feature of the page that isn't open to me." I looked on that page (screenshot 35): there is no button or form for asking anything about my daily file. The only "What could I ask?" questions are about NQ, ES and RTY at certain hours, and each one "opens a conversation with the assistant", the same assistant that just said it can't. So the page promises something that neither the page nor the assistant can do. That is the biggest problem I found.
- Worrying detail: "Asking for a study on the 'import' provider: Strata didn't pick your file. It quietly fell back to the CNBC contract ESZ2026". If I had not pushed, would it have given me a number about the sample and let me think it was about my file? Good that the assistant caught it and said so. Frightening that Strata itself does the swap quietly.
- Name question: "I can't tell for certain ... My guess is that an imported daily file gets the same name". It tells me "The Futures page is the better guide here." Four turns in, the assistant still can't see what I see on the page, and it keeps pointing me back to the page.
- Its numbers contradict each other: "Strata's list of stored ES data has exactly one ES.c ... 1997-09-09 to 2026-12-10", while the page shows two ES.c rows (cnbc 7,328 days, and mine with 51). It admits it can't tell whether my file was "merged into" the old one. So I don't know whether importing my file changed Strata's own S&P history. That scares me.
- For the fourth time the fix is Terminal: "`strata futures import <file> ES`". I have never opened Terminal. And it uses "intraday bars (1-minute, 5-minute and so on)", which I don't have.
- The ending repeats the old CNBC figures and "result 43a244df2939". It is clear that these are not about my file. Fair, but not what I asked.
- Speed is shown as "? seconds", so I could not tell how long it took.

## Last look: Futures page (http://127.0.0.1:8841/futures, screenshot 35)
- The headline is plain and honest: "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)." But it doesn't mention daily series, my imported file, or that daily data can't be studied.
- The table below starts with long remarks like "29697 of 121002 bars (25%) are from before 2026-09-10, when ESZ2026 was not the front contract: thin back-month trading". "48 series", each listed again for "1-minute, 5-minute, 10-minute, 30-minute, hourly". Too much for me. I have to scroll a long way to find my own row.

# OVERALL VERDICT (mac-novice)

What I wanted: understand what Strata is, load the futures sample, import my own file, ask one simple question.
- Loading the sample: worked, and the page was clear about where it came from (CNBC, months not years).
- Importing my file: the form on the Futures page took my daily file and stored it without warning me. Then everything else said daily files can't be used. Strata let me do something useless, gave it the same name as its own series (ES.c), and marked "51 bars (100.00%) have a price off the 0.25 tick grid" without saying whether that matters.
- My one simple question (how many days went up): never answered as a count, not on the sample and not on my file. On the sample I got percentages ("45.3% of 64"); I had to use a calculator to get 29 and 33. Two extra tries came back "withheld", with a page that said "not confirmed" and "Confirmed: ..." at once.
- Understanding: the eth/rth explanation and the "What is the sample?" box were the only parts I really understood and liked. Everything else is full of words I don't know (bars, front month, plan, numpy, bootstrap, Parquet, Terminal commands, STRATA_OFFLINE, Alpaca BLOCKED, tokens).
- Contradictions I couldn't settle: assistant "I can't see your file anywhere" vs the page showing it; page "whole-day studies on the daily series" vs assistant "daily bars are refused"; "No findings yet" vs "The findings above"; "withheld / not confirmed" vs "Confirmed".

Would I come back tomorrow? No. After four questions I have no number of my own and I've been sent to Terminal four times. My "first launch" copy was also full of someone else's 361 research entries, which made me think I had opened somebody else's account.

Would I trust a number from Strata? Only partly. The assistant earned some trust: it admitted its mistake, and it refused to pass the sample off as my file. But Strata itself "quietly fell back" to other data when I asked about mine, and its own pages promise things that can't be done. So I would not trust that a number is about the data I think it is, unless the page told me in plain words which data was used.
