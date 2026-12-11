# w2 U0-shell: routes and navigation, the first page, the seven display defects, `stale`, E2E_DIST

Done 2026-12-11, 05:00 to 05:20 PST. Sandbox `u0-shell` (with library), engine on 8820, vite on 8821, e2e server on 8830. All three
are stopped. Nothing touched the real data folder, the installed app or port 8765. frontend/dist was never written: builds went to
$S/dist/u0.

## Files changed (all owned by U0)
- frontend/src/main.tsx: lazy routes /discover, /futures, /account -> pages/v13/{Discover,Futures,Account}.tsx. While Discover.tsx was
  missing, the import broke every vite dev server on this tree (import-analysis 500), so for a few minutes the route pointed at a
  holding line. Once the file existed the real import went back in; typecheck is clean.
- frontend/src/components/Shell.tsx: `RESEARCH` items (What the lab tried g v, Futures g u, Account rules g c), each with a one-line
  `desc`. They are the first group of the tool rail, the first block of the quiet header's Tools menu (with what each does), and
  palette entries (searchable by label, path and description). The three paths use the quiet chrome. "Tools" is marked
  `aria-current` and lit while you are on one of them. The header still has five items: Ask, Library, Tools, Data, Settings.
- frontend/src/pages/v12/Home.tsx and v12.css (`.v12-can`): under the box, a "What can I ask?" section with five lines (price
  behaviour, an options strategy, a futures strategy on the stored sample, account rules, the research lab). Each line has a question
  that runs as written. A click puts the question in the box and focuses it; nothing is sent until Enter. Three lines also link to
  their page. The lede now names the futures sample without a number. The note under the list depends on GET /api/futures/overview
  `loaded`: if no futures bars are stored, it says the Futures page loads the sample. If the route does not answer, it says nothing.
  The old /api/v8/starters block, which repeated the new section, is removed.
- Display defects: format.ts (`duration`, new `clock`, `valueFormat`), lib/lab.ts (`fmtDur`), charts/Histogram.tsx (`valueKind`),
  StudyView.tsx, ResultCard.tsx, api.ts, BacktestView.tsx (`exitDay`, `exitShort`, `inLead`), charts/TimeSeries.tsx (`toScale`),
  Compare.tsx, components/charts/LWChart.tsx (`dailyDate`, `dailyTime`), Explorer.tsx, DataPage.tsx,
  components/research/StudyReport.tsx, pages/lab/CalendarView.tsx.
- Staleness: api.ts (`Stale`, optional `stale` on Entry and ResultView); ui.tsx (`staleOf`, `staleWords`, `StaleNote`, and the
  EntryRow marker "out of date", which carries the reasons in its title and in screen-reader text); StudyView.tsx and BacktestView.tsx
  mount `<StaleNote stale={view.stale}/>` first, right under the answer; results/RunDetail.tsx gets `RunNotices`, which shows
  `notices` from the run or from its result.
- frontend/playwright.config.ts: `E2E_DIST` chooses the folder the server serves. Without it, the folder is frontend/dist as before.
- New frontend/e2e/zz_v13_shell.spec.ts (4 tests).
- Applied the patch U4 reported (w2-U4-account-pages.md, 2): under the backtest account section, a quiet link
  "Would these trades have survived an account's rules?" to /account?result=<id>. Account.tsx reads `?result=`. U4's patch 1
  (a navigation entry for /account) was already in Shell.tsx.

## The seven defects: root fix and how each was checked
1. frontend-1 (histogram ignored value_kind). One formatter per unit, `valueFormat(kind)` in format.ts, is now used by both the
   session list (`valueIn`) and the Histogram (new prop `valueKind`). Time edges read "09:30" and the axis ticks fall on the hour or
   half hour. Checked: a real study run on the sandbox (`9094e4510d4d`, time of the SPY high in 2025, confirmed). The page's
   histogram table printed `["09:30\t09:54\t63", "09:54\t10:19\t20", "10:19\t10:43\t8"] ... ["15:35\t15:59\t53"]`, where the defect
   gave 570..594. Screenshot: shots/u0/f1-histogram.png. Cards (ResultCard) pass `p.value_kind`, which the server does not send yet
   (patch below). Until it does, a card histogram stays a plain number.
2. frontend-2 (Out column clipped). When any trade closes on a later session, the Out column is wider and writes the exit as
   "+1d 10:00" (calendar days), with the full exit_time in `title`. The table lede explains the notation. Checked: an overnight
   backtest run on the sandbox (`026837aacc86`, plan findings/frontend/plans/overnight.json, confirmed). Out cell
   `{"text":"+1d 10:00","title":"4 Aug 2026 10:00","client":76,"scroll":76}` fits at 1480 px, and at 760 px
   `{"text":"+1d 10:00","client":72,"scroll":72}` (shots/u0/f2-trades*.png). Friday entries read "+3d 10:00".
3. frontend-3 (day note keyed by entry). Trades are now keyed by the day they were closed (`exitDay`: exit_date if a server sends it,
   else parsed from exit_time "D Mon YYYY HH:MM", else the entry date), and the note says "Closed trade N ...". The column is
   "Trades closed that day". Checked on `026837aacc86`: `4 Aug 2026 $100,269.71 ... Closed trade 1 (758 call): +$357.49`,
   `5 Aug 2026 ... Closed trade 2 (773 call): +$198.81`. Before the fix, 4 Aug credited trade 2. The day's change still includes the
   open trade's mark, which "closed" now says.
4. frontend-4 (drawdown dropped by a substring match). `inLead` now matches whole figures only: a match fails if a digit, "." or ","
   is next to it. It also needs the sentence to name the quantity: a drawdown needs drawdown or peak words, a win rate needs
   "made money", "win" or "profitable". Checked with u0/check_inlead.mjs, which holds a verbatim copy of the new functions. The
   finding's two cases (dd $1,397.20 vs "costs took $1,397.67"; dd = net loss $2,100.00) now print "not in lead (figure shown)". The
   three controls (net in the lead with cents, without cents, and $1,912 vs "$1,912.00") still drop the net. Real page
   `026837aacc86`: the figures row shows 34.6% and -$2,421.12. The net is not repeated because the lead gives it.
5. frontend-5 (daily candles a day early east of UTC). Every page that turned a daily bar's unix seconds into a date (Explorer,
   DataPage, StudyReport, lab CalendarView) now uses `dailyDate`, which rounds to the nearest UTC midnight. That is correct for an
   engine anywhere from UTC-11 to UTC+11, and exact for a UTC-midnight timestamp. Checked with u0/check_daily.mjs on the timestamps
   the engine sends for 2024-01-19. Berlin, Tokyo and Kolkata changed from 2024-01-18 to 2024-01-19. UTC, Los Angeles, New York and
   Honolulu were unchanged and correct. Auckland in summer (+13) is still 2024-01-18: only the server patch below fixes that zone.
   No page was screenshotted east of UTC.
6. frontend-6 (durations "1 min 60 s"). The total is rounded first, then split, in `duration` and in lab `fmtDur`. Checked (same
   script, verbatim copies): 59.7 -> "1 min", 119.6 -> "2 min", 3599.6 -> "1 h", 7170 -> "2 h", 3661 -> "1 h 1 min".
   fmtDur: 119.6 -> "2m 0s".
7. frontend-7 (compare chart spaced by count). New TimeSeries prop `toScale`, used by the compare chart: an invisible series of
   whitespace points gives the time axis a place for every weekday from the first date to the last. The lines still join only their
   own points. Checked on the sandbox, comparing 12c8f11b3093, c4d0a176e914 and 9c6fe6a95730 on the 36 common sessions from 2024 to
   2026: ticks Aug 2024 | 2025 | Apr 2025 | Jul 2025 | Oct 2025 | 2026 | Apr 2026 | Jul 2026 | Oct 2026 are now evenly spaced by
   quarter (shots/u0/f7-compare.png). Hovering a day with no session shows no tooltip; the table twin lists the sessions.

## `stale` and `notices`
The API does not send these fields yet. The code follows the contract, and anything missing, null or of another shape shows nothing.
Checked with u0/check_stale.mjs, which passes the real sandbox answers through page.route and adds a SYNTHETIC `stale`:
- Library: rows with the field show a quiet italic "out of date". The title gives "It was calculated by engine 7.1.0; the engine is
  now 7.2.0. <reasons>".
- Result page: one paragraph right under the answer: "This result may be out of date. <engine sentence> <reasons> Running it again
  calculates it with the current engine and data and saves the new result beside this one, which is kept as it is. [Run it again]".
  The button opens the page's own "Change and run again" section (RunAgain.tsx, another engineer's), checked: section open = true.
  Without that section it goes to the first page. With `can_rerun: false` it says the result cannot be calculated again here.
- Legacy run page /results/<id>: "This run may be out of date. <notices>", checked with a synthetic notice.
- Without the field: zero notes, no page errors.
- Not covered: withheld results show no StaleNote, because Result.tsx renders the views only for confirmed results (patch below).
  Conversation and Investigation result cards show no staleness, since the Card type does not carry it.

## What I ran and what it printed
- `pnpm typecheck`: clean, last run after every change. One earlier run showed an error in pages/v13/account/Outcome.tsx (U4's file),
  gone at the next run.
- `pnpm exec vite build --outDir $S/dist/u0`: built.
- `PW_CHANNEL=chrome E2E_DIST=$S/dist/u0 E2E_PORT=8830 pnpm exec playwright test e2e/zz_v12.spec.ts e2e/zz_v13_shell.spec.ts`:
  11 passed. The downloaded Playwright browser is missing on this Mac, so PW_CHANNEL=chrome uses the installed Chrome.
- e2e/zz_v121.spec.ts (run once with zz_v12): 7 passed, 1 failed. The failure is in beforeAll, before any page: `PUT /api/settings
  {"claude_code.path": ...}` is refused by the server ("the throw-away server accepts the setting claude_code.path"). That is a
  backend settings change, not the frontend. Not investigated further.
- Screenshots (shots/u0/): home2.png, home2-narrow.png (390 px), stale-library(-narrow).png, stale-result(-narrow).png, bt-narrow.png
  (760 px), f1-histogram.png, f2-trades(-narrow).png, f7-compare.png, nav-tools(-narrow).png, nav-palette(-narrow).png,
  route-{futures,account,discover}(-narrow).png, notices-run.png.
- Sandbox runs made for the checks (stored only in sandbox u0-shell): study 9094e4510d4d and backtest 026837aacc86, questions
  prefixed "(U0 check)".

## Effect on stored results
None. Every change is display only. Stored records are read as before.

## NOT done / not verified
- Not checked that the five starting questions get correct answers from Claude Code: the sandbox is offline. Each one is meant to fit
  the plan language (studies, options backtests from 2024-01-18, futures_backtest on the stored NQ/ES intraday sample,
  account_simulate with result_id, lab findings). The futures opening-range question assumes the futures plan language has an
  opening-range break entry; FUTURES.md shows an opening-range study, not that exact backtest.
- The futures note on the first page depends on /api/futures/overview, which returns 404 until app.py includes the futures router
  (U3's patch). Until then the note says nothing about futures.
- /discover is still its engineer's placeholder ("This page is being prepared."). I checked only that the route, the chrome and the
  navigation reach it.
- Card histograms (frontend-1 on cards) need the server patch below. The daily-date fix is not verified for zones of 12 hours or more
  from UTC.
- No screen-reader run. Checked by code and test only: labels (aria-label on starting questions, `aria-labelledby` on the section),
  focus outline on the new buttons and links, `aria-current` on Tools, `role="note"` on the stale paragraph.

## PATCHES FOR OTHERS
1. backend/strata/plan/library.py (owner of the library card), `_study_card`, about line 739:
   old: `picture = {"type": "histogram", "caption": "How the value was spread over the sessions.", "edges": h["edges"],
                   "counts": h["counts"]}`
   new: `picture = {"type": "histogram", "caption": "How the value was spread over the sessions.", "edges": h["edges"],
                   "counts": h["counts"], "value_kind": ms[0].get("value_kind")}`
   Reason: frontend-1 on result cards (Investigation, Conversation). ResultCard already passes `p.value_kind` to the Histogram. If
   `ms[0]` does not carry `value_kind` there, use `_value_kind(record, 0)` as insight.py does.
2. backend/strata/api/app.py (owner of app.py), `candles`, about line 398, where a daily bar's time is built:
   old: `int(datetime(y, m, d).timestamp())` (local midnight of the engine's computer)
   new: `int(datetime(y, m, d, tzinfo=timezone.utc).timestamp())` (UTC midnight; import timezone)
   Reason: frontend-5 at the root. The pages now round to the nearest UTC midnight, which is exact for this and also handles older
   servers.
3. frontend/src/pages/v12/Result.tsx (owner of Result.tsx), so that a withheld result also says it is out of date: in the withheld
   block (`<div data-testid="withheld">`), add `<StaleNote stale={v.stale} />` as its first child, with
   `import { StaleNote } from "./ui";`. Confirmed results already show it from StudyView or BacktestView. Do not also add it at the
   page head, or it will show twice.
