# Keyboard-only user (200% zoom, viewport 740x460), turn 1 — http://127.0.0.1:8842

## Good
- On load, focus is in the question box (orange underline). I can start typing without touching anything.
- Cmd+K opens a palette with search focused; pages list shows two-key shortcuts ("g v", "g u" Futures, "g c" Account rules, "g a" Ask, "g y", "g w", "g k", "g e"). Escape closes it.
- Shift+Tab from the box goes straight to the top bar (Cmd+K button, bell "19", then nav from right to left). Tab from the box goes into the "WHAT CAN I ASK?" examples; each has a clear orange box.
- Enter on the "Library" link opens /library.

## Problems
1. Top bar cut off at 200%: last item shows only "S" (Settings). When I Tab onto it the focus shows "|S" — I cannot read what I'm about to open. Screenshot 12-settings-focus.png. Nothing wraps, no overflow menu.
2. Focus ring on top-bar links is drawn as two thin vertical lines left/right ("|Tools|", "|Library|"), top and bottom are clipped. On "Ask" it is a single 1px line on the right ("Ask|") — very easy to miss. Screenshots 08, 09, 19.
3. Escape from the palette does not give focus back to the question box I was in. The orange underline disappears; the first Tab after lands on nothing I can see, the second on the STRATA logo (17-esc-tab2.png). I am thrown to the top of the page.
4. After opening Library from the top bar, focus stays on the "Library" link; next Tab goes to "Discover" (21-library-tab1.png). Focus is not moved to the page heading/search, so every page change means tabbing through the whole nav again. No skip link seen on any Tab press.
5. Pressing "?" (hoping for a shortcut list) opens the palette with "?" typed and "Account rules" as the top match (22-question-key.png). I found no list of keyboard shortcuts anywhere except the hints inside the palette.
6. Home page "Recent research" text is a wall of "out of date: It was calculated by engine 7.1.0 ..." paragraphs — very long to Tab past at 200%.

# Turn 2 — result http://127.0.0.1:8842/r/438421a8e5f4 (viewport 740x460 = 200% zoom)

## The answer
- First sentence answers me: "198 of the 383 sessions (51.7%)" and "almost exactly how often it does so on any other day". Page headline matches: "51.7% / 198 of 383 sessions". Year-by-year counts I spot-checked from the chat list agree (1999 2 of 6, 1996 6 of 8, 2011 10 of 28, 2022 17 of 33).
- WRONG CLAIM in the chat answer: "The result page lists each day with its open, close and gap size." The list ("Which sessions were these?") has only Date / Day / Happened. The gap size is nowhere: the day sheet for 8 Mar 1996 shows "Open $64.19 ... close $63.50: -3.24% (-$2.13) from the previous close of $65.63" - the red number is the close-to-close change, not the opening gap the question was about (about -2.2%, which I had to work out myself).
- Chat says years "ranged from 33.3% in 1999 ... to 75.0% in 1996 (at least 5 days)"; the page says "Among the years with 20 or more sessions it ran from 35.7% in 2011 ... to 51.5% in 2022". Two different ranges with two different cut-offs for the same thing; confusing side by side.

## Keyboard on the result page
- Good: page order is sensible: logo, nav, bell, Cmd-K, then "Show as table" under each chart (so the bar charts have a keyboard alternative - the text still says "Hover a bar for its exact wording", which I cannot do), then All / Yes / No filter, then each session row is a Tab stop with a clear orange box. Enter on a row opens that day.
- Good: in the day sheet, ArrowRight goes to the next day (8 Mar -> 8 Apr 1996, "7 of 383 in the list"). Escape closes the sheet and focus returns to the row I opened (34-day-esc.png) - exactly right.
- BAD (focus escapes the sheet): with the day sheet open, Tab shows no focus anywhere in it (32/33-day-tab*.png); "Previous day", "Next day" and the X never showed a focus ring. After 6 Tabs + Enter I was suddenly on /futures: focus had gone to the top bar hidden BEHIND the sheet and Enter followed an invisible link (39-day-tab6-enter.png). The sheet is not modal for the keyboard.
- The sessions list seemed to grow only as the page scrolled: on the first pass Tab left the list after ~27 rows (to "Change and run again" etc.), on a second pass rows up to 1999-2000 were there. I found no "show more" control; I could not tell how to reach day 383 by keyboard without scrolling.
- After every page change (g u, g c) focus goes back to the STRATA logo; no skip link, so every page starts with ~11 Tabs through the top bar.

## Command palette / shortcuts
- "g u" -> Futures and "g c" -> Account rules work from anywhere. Nice.
- BAD: typing "lib" or "library" in Cmd-K says "Nothing here contains every word typed. Saved research is in the Library; futures sessions and imported files are on the Futures page." It names the Library and still won't take me there; Enter does nothing (60-pal-lib.png, 67-pal-library.png). The palette's Pages list has no "Library" entry (68-pal-empty.png: What the lab tried, Futures, Account rules, Ask, Research workspace, Patterns, Knowledge base, Market behaviour...).
- SURPRISE: "g l" (my guess for Library) silently opened /ml "ML RESEARCH" - a page not listed in the top bar or the palette hints.
- BAD (palette not modal): with the palette open, Tab moves focus to the page behind it ("Tools" link, "Show as table"); Enter then toggled a table behind the still-open palette (61-64 shots).

## Account rules page (/account)
- Labels are good and visible above every field ("Starting balance ($)", "Daily loss limit ($)" ...), hints under fields, logical order (left column then right).
- Choosing a backtest: arrow keys on the closed select did not change it in my test; typing "I" jumped to the NQ backtest. The options are whole paragraphs ("Compare twelve versions of one SPY 0DTE trade: ... — no stop · SPY · 2026-12-11 · 33010d9af4f9"); eight of them start with the same 20 words, so type-to-find cannot tell them apart.
- At 200% the drawdown select is cut off: "Trailing, end of day: follows the highest closi".
- Enter in the "Size: multiply every trade by" field does NOT run it; I had to Tab to "Follow an account from every start date". While no backtest is chosen that button is skipped by Tab entirely (only "Choose a backtest above first." says why).
- Good: after Enter on the button, the result appeared within 2 s and the page scrolled to it; first sentence is clear: "Started on each of the 65 trading days ... passed 10 times, failed 49 times and was still open ... 6 times: 10 of the 59 starts that finished passed, 16.9%." It honestly says the 95% interval "runs from 0.0% to 100.0%, which rules out very little".

## Futures
- Real copy: "That is a short history (under 250 trade dates, about a year)" right after "at most 67 front-month trade dates (10 Sep 2026 to 11 Dec 2026)" - reads as if the history were about a year; it is about three months.
- First-launch copy (8843): clear: "No futures bars are stored yet, so Strata cannot answer a futures question." Top bar there shows "Setti" cut off instead of "S".

# Turn 3 — result http://127.0.0.1:8842/r/a8523fc80066 (viewport 740x460 = 200% zoom)

## The answer
- Chat answer and page headline agree: "Opened 1% to 2% down: 51.5% (154 of 299). opened more than 2% down: 52.4% (44 of 84)", p "about 89 times in 100". Honest apology for last turn's wrong claim. Good.
- Headline sentence starts its second half lowercase: "... (154 of 299). opened more than 2% down: ...". Subtitle under my question is engine-speak: "the sessions themselves, one row each with its date, with… · [opened 1% to 2% down] sessions where the percent change… · every session (no condition)".
- STILL NOT ON THE PAGE: the gap for each gap-down day. The new "Second measure" table does have an "opening gap %" column, but it shows 29 Jan 1993 to 26 Feb 1993 and says "The record keeps 20 of these 8,525 rows, in the order shown." None of those 20 days is a gap-down day. Above it, a group table of nothing but dashes ("opened 1% to 2% down — — — — —") and "The record holds no comparison between the groups on this measure." The day-by-day gap list exists only in the chat reply.
- The session list ("Which sessions were these?") now holds all 8,525 sessions, not my 383. A "Group" column says "none" on almost every row; the filter only offers All / Yes / No, no way to show one group. Reaching the first gap-down day (2 Mar 1994, "276 of 8,525 in the list") took ~340 Tab presses (t3-row-mar2.png). Reaching a 2020 day by keyboard is not realistic.
- The day sheet still shows only the close-to-close change: 2 Mar 1994 "Open $46.03 ... close $46.69: +0.13% (+$0.06) from the previous close of $46.63". The gap (-1.29% by my arithmetic; chat says -1.274) is not shown even though this day sits in a gap group.
- Chat vs page disagree: chat "One session couldn't be checked and is left out" / page "Every session in the period could be judged." Chat "14 of the 383 days were ex-dividend dates" / page "136 of the 8,525 selected sessions are ex-dividend dates". Chat's comparison against "all other sessions" (76 in 100) is not on the page; the page's "All sessions 8,525 ... the groups together" row includes the groups, and the year and weekday charts are over all 8,525 days ("It ran from 44.4% in 1993 to 60.7% in 2013"), not over my gap-down days.

## Keyboard
- Day sheet: same as turn 2. Tab inside the sheet shows no focus at all (t3-sheet-tab1/2.png identical); Escape returns focus to the row (good, t3-sheet-esc.png).
- Notification bell (Shift+Tab twice from the question box): Enter opens "What happened while you were away"; Tab walks the items (focus shown only as thin orange lines above/below an item); Escape closes it and focus goes back to the bell; next Tab goes to Cmd-K. That is correct behaviour. Cosmetic: on the first Tab the panel jumps from right-aligned under the bell to the middle of the screen (t3-bell-open.png vs t3-bell-tab1.png). After it closes the "19" disappears and the top bar reflows so the last item shows "Setti" instead of "S".

# Turn 4 (last) — result http://127.0.0.1:8842/r/681260e3e5fc (viewport 740x460 = 200% zoom)

## The answer
- Chat and page now agree on everything I checked: "51.7% / 198 of 383 sessions"; "1 session of the 8,525 in the period could not be judged"; "14 of the 383 selected sessions are ex-dividend dates of SPY"; 95% range 46.7% to 56.7%. The session list says "383 sessions" and starts at 2 Mar 1994. The chat's explanation of last turn's mismatch (main section had no gap rule) fits what I saw. Honest, and it fixed the second question.
- STILL NOT DELIVERED: the list with the gap. The "Second measure" table has exactly the columns I asked for (opening gap %, open to close %, previous close, open, close) and its own description says "at most 400 rows (and how many there are in all)", but under it: "The record keeps 20 of these 383 rows, in the order shown." It stops at 28 Oct 1997 (t4-tab15.png, t4-row1.png). The description promises 400 rows and the table keeps 20, two sentences apart. The assistant warned me this might happen, which is fair, but after four questions I still cannot go through my 383 days with their gaps.
- The list that does hold all 383 days ("Which sessions were these?") still has only Date / Day / Happened. The day sheet still shows only the change from the previous close: 2 Mar 1994 "close $46.69: +0.13% (+$0.06) from the previous close of $46.63" (t4-sheet.png); the -1.27% gap that got the day onto this list appears nowhere in it.
- Wording: the line under my question is still engine-speak ("the sessions themselves, one row each with its date, with…"). "Hover a bar for its exact wording" again; I can't hover (the "Show as table" button is the keyboard alternative and does get focus).

## Keyboard
- Good: the gap table is itself a Tab stop with a visible frame (t4-tab15.png), so it can be scrolled from the keyboard. Rows in the session list are Tab stops with a clear orange box; Enter opens the day; ArrowRight goes to the next day ("2 of 383 in the list").
- Same bug as turns 2 and 3: in the day sheet, Tab shows no focus at all (t4-sheet-tab2.png). Escape closes the sheet. Focus goes back to the row I first opened (2 Mar), even though I had moved on to 18 Mar with ArrowRight. I expected to land on 18 Mar.
- The session list is a box that scrolls on its own inside the page. ArrowDown scrolls the box, but focus stays on a row that has scrolled out of view, so the orange box disappears (t4-arrow.png). I found by accident that End jumps to the bottom of the box, and the next Tab then lands near the end (12 Feb 2025, t4-end-tab.png). Nothing on the page tells you this. With Tab alone, ~385 presses got me only to Nov 2008 (t4-list385.png).
- Cmd-K "lib" still answers "Saved research is in the Library" but offers no Library entry (t4-pal-lib.png). Tab x3 from the page start, then Enter, does reach /library. That page's heading is "Research", not "Library". After the page changes, focus stays on the "Library" link in the top bar, and the next Tab goes to "Discover". That is predictable, but there is still no skip link.
- Top bar at 200% still cuts off "Setti". (I could not test browser Back with Alt+Left in this driver: the address did not change. I don't blame Strata for that.)

## Overall verdict
- Would I come back tomorrow? Probably once more, but not happily. Most of the keyboard basics hold up: the top bar order, row focus, Enter to open a day, arrow keys between days, Escape closing the sheet and the bell panel with focus returned, and the "g u" / "g c" shortcuts. But the two places I spend the most time are still broken: Tab inside the day sheet shows no focus (and in turn 2 sent me to a hidden page), and Cmd-K can't find the Library. Long lists only work if you guess the End key.
- Would I trust a number? The headline numbers, yes, cautiously. 51.7% (198 of 383) stayed the same across three different pages. The page says "two independently written programs calculated this ... and agree session by session", and it is open about luck ("about 78 times in 100"). I would not trust a detail from the chat until I see it on the page. In turn 2 the chat said the page showed the gap size, and it didn't. In turn 3 the chat's counts (14 ex-dividend days, 1 day left out) disagreed with the page because the page answered a different question. In turn 4 I asked for a page I could work through, and it keeps 20 of 383 rows. The chat answers are honest about their mistakes, but I had to find every mistake myself.
