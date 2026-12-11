# The lead's decisions on the last walk (11 Dec, 10:10 PST). BINDING. Your part is under your key.

Four verifiers walked the FINAL build on a copy of the owner's data this morning (notes with screenshots:
final_walk/{stored,discover,futures-account,results-shell}/notes.md). Arithmetic held everywhere it was checked (141 figures
recomputed, all equal). What they found is wrong words, wrong units, and controls that fail. Fix what is listed under your key, most
severe first. Anything not listed is NOT yours tonight. Time is short: a finding you cannot finish safely is left as it was and
written down, never half done.

A sandbox with the owner's library AND the research record: `cp -Rc <scratch>/sandbox/final-verify <scratch>/sandbox/<your key>`
(an APFS clone; never start a server on final-verify itself or on the repository's data folder). The repository's frontend/dist is
never built into (rule 9). Nobody edits frontend/src/main.tsx, frontend/src/index.css, backend/strata/ai/**, backend/strata/engine/**,
backend/strata/config.py. A shared file (frontend/src/pages/v12/v12.css, a browser spec): only ADD or change your own lines with the
Edit tool; never rewrite a whole file somebody else may be editing. Another engineer's patch to backend/strata/plan/library.py and
backend/strata/api/app.py (a warm-up of the first Library listing) is applied by the lead AFTER you: keep edits to library.py small
and local (no reformatting, no moving code).

## Contracts between engineers (code against them even if the other side is not there yet)

- C-A, the unit of a lab figure (w9lab produces in lab_api.py, w9discover prints in Discover.tsx): every list row and every figure
  of a finding carries its unit. Row fields ADDED (existing ones stay): `unit` ("bp" or "usd"), `dev_mean`, `val_mean` (number or
  null, in that unit, per trade), `dev_trades`, `val_trades`, `validation` ("ok", "refused" or "none"), `validation_reason` (string
  or null). The page prints the unit the server gives and never assumes bp.
- C-B, a read-only record (w9lab produces, w9discover prints): /api/lab/summary keeps `read_only` (the reason, or null) and gains
  `read_only_help`: one or two plain sentences saying what the owner can do (which folder to move, that this record's findings are
  then no longer listed, that Strata must be quit first). No jargon ("registry", "merged program record") without saying what it is.
- C-C, why a result is out of date (w9results produces, w9respages prints): `stale.level` is "affected" (a correction applies),
  "data" (NEW: no correction applies, but sessions were stored after the last one of a period with no end date, so running it again
  would change it) or "older" (made with an earlier engine, no known correction applies). Precedence: affected, then data, then older.
  Words for "data": "This result may change: sessions were stored after it was made." Library filter label: "may change (new data)".
- C-D, older runs (w9results produces, w9respages prints): a Library entry of kind "run" carries `stale` (level "affected", reasons =
  the notices its own page shows) exactly when its page (/api/runs/<id>, `notices`) says it may be out of date. The Library's
  "not out of date" filter lists no entry that carries `stale`.
- C-E, the same question again from a page (w9results produces, w9respages prints): when "Change and run again" or "Run it again"
  would calculate a plan for which an identical current record is stored (same plan, same data, same engine version, same code), the
  route returns that record (`reused: true`) instead of calculating and storing a copy; the page goes to it and says in one line that
  this exact question was already answered and when. Nothing about a run whose data changed during the run, or about linking
  (`run_again_from`), is weakened (review 2: R2-1, R2-7; read fixes/w7a-assistant.md first).

## w9lab  (lab_api.py, backend/strata/lab/** except tools.py and guide.py, discover/{FindingView.tsx,api.ts,words.ts}, lab tests)
1. SERIOUS. "Run it again" on a finding answers "Not everything reproduced; see below." with "A2-timeofday/e0001711: Method Not
   Allowed": the route POST /api/lab/rerun/{evaluation_id} cannot match an id that contains "/" (ids of a merged record do), and the
   page presents a failed request as a failed reproduction. Fix the route. The page must tell "could not be run again: <reason>"
   apart from "ran again and did not reproduce". Decide what a rerun does on a read-only record and make the page's sentences true
   for the record on screen ("Each rerun is recorded in the registry" is false there): either it runs without recording and says so,
   or the button is disabled with the reason. A rerun never writes to a read-only record.
2. SERIOUS. Options findings (for example cand-E2-spy-ironfly-6) show dollars labelled as basis points: "+7.24 to +38.06 bp",
   "ended at +5475 bp" (the record: net_usd 5,475.05, $30.42 a trade); "Net per trade, after costs" is blank; "it made — per
   trade", "On validation it made — over 226 trades". Every figure of an options finding is shown in its own unit from the record's
   own fields; sentences about drift or doubled costs appear only where the record has those figures for that asset. Contract C-A.
3. A validation that was attempted and refused reads "It was not taken to validation": say it was refused and why (the record's reason).
4. "What would change it" contradicts the finding (1,050 development trades, told "More trades on development (at least 100)"): each
   line only when the record's own figures make it true; drop what cannot be decided from the record.
5. The rule of a custom-signal finding says "between 09:31 and 15:30" when its registered setting starts at 10:00 (words.ts
   customWords reads entry.from (1), not the signal's own `from` (30)): state the registered setting.
6. A merged repeat opened by its own address says which finding it is recorded under, with a link; "also recorded as" ids are links.
7. At 1100x700 the options split table cuts off the Validation column.
8. Contract C-B: `read_only_help`.

## w9discover  (frontend/src/pages/v13/Discover.tsx, discover/InvestigationView.tsx, the list's css; reads discover/api.ts)
1. Read-only is said only under 177 rows, in jargon, while the section still invites a question. Say it at the TOP in plain words
   with what the owner can do (C-B), repeat it at the box, and do not print the invitation while the box is disabled.
2. Validated options candidates are listed as "not validated" (rowWords: whenever val_mean_bp is null), and their figures have no
   unit of their own: print from C-A (`validation`, `unit`, `dev_mean`, `val_mean`); a refused validation says "validation refused".
3. The list never says its figures are simulated trades on recorded history, and "bp" is never defined there: one line at the top.
4. Back from a finding loses the class filter, the search and the place in the list: keep filter and search in the address and
   restore the scroll position.
5. The reasons are the research teams' own notes shown as written ("OFFICER JUDGMENT", "first officer", "SPA", "H2", "H4",
   "review M1", file paths). Do not rewrite the record. Say once that these are the teams' notes as written, and give a short key to
   the terms that occur, ONLY for terms you can define with certainty from docs/LAB.md, docs/RESEARCH_REPORT.md or the lab's code.

## w9results  (backend/strata/plan/library.py, backend/strata/api/plan_api.py, in backend/strata/plan/toolkit.py ONLY the functions
## that work out `stale` and its level, their tests, new backend/tests/test_v13_fix9_results_*.py)
1. Contract C-E: the identical question asked again from a page recalculates (7 s) and stores a copy (/r/f33b51e694ad then
   /r/923a6edf7263: equal apart from id, created, seconds, origin.seq).
2. Contract C-C: three results (/r/227b22a85533, /r/848575d1b2e7, /r/1cc5435f8541) say "a correction made since applies" when their
   only reasons are "no engine version recorded" and "4 sessions were stored after its last one".
3. Contract C-D: 147 of the 269 older runs say "This run may be out of date" on their own page and carry no `stale` in the Library.
   The first listing after a start must not become slower by more than about 50 ms for it; if it cannot be had that cheaply, say so
   and leave it.
4. Results made from a page are grouped by the browser session: an unrelated SPY study says "Part of Strategy A, gross (no
   commission, no slippage)" and the Library files six unrelated results under that title. A result made from a page belongs with
   the result it was run again from (the root of that chain); one with no parent stands alone.
5. CHECK ONLY: /r/6af032d47cd7 says "2.4 points higher than the 53.2%" in its headline and "a difference of 2.3 points or more" in
   the chance sentence. If either sentence is composed when the record is read, make them one difference rounded once (the file that
   composes it may not be yours: then give the exact patch in your report). If both are stored text of an old record, leave them.

## w9respages  (frontend/src/pages/v12/{Library,ui,Result,BacktestView,StudyView,RunAgain}.tsx, resultActions.ts, their css)
1. Contract C-C: the words and the Library filter for `stale.level === "data"`. Contract C-D: the "not out of date" filter.
2. Contract C-E: the page's line when the stored record is shown instead of a new calculation.
3. A result run again says only "Run again from <title>". Its figures differ (706 -> 709 trades, $5,988.00 -> $5,868.00) and nothing
   says so. Show the main figures of both side by side in one or two lines (a backtest: trades and net profit; a study: sessions and
   its main figure), taken from the two stored records as the server gives them, with a pointer to the earlier record's "What
   changed". The page derives nothing beyond showing both.
4. Older backtests: "What changed" says the trades do not record how each one was closed, while "Every trade" says "Every trade was
   closed on time ..." and every row reads "Planned closing time, on time". For a record that does not record it, the table says the
   planned closing time and that how the exit was carried out was not recorded by the engine that made it.
5. The session chart's note is clipped at the plot's left edge ("35 price = close of the 09:34 bar": the "09:" is cut off), and
   price tags are printed over axis ticks ("$477.29" over "$477.00").
6. "Where did the money go?" says "$11,014" where the headline and the totals row say "$11,013.72": the sentence gives the server's
   figure to the cent.

## w9shell  (frontend/src/components/**, frontend/src/pages/v12/{Home,Conversation}.tsx, frontend/src/pages/results/**,
## frontend/src/pages/v13/Account.tsx and account/**, backend/strata/futures/web.py, backend/strata/api/tasks.py,
## backend/strata/data/providers/access.py, the access route in backend/strata/api/v6_api.py, new backend/tests/test_v13_fix9_shell_*.py)
1. /results/<id> says "This run is marked finished, but no result is stored for it" for discovery, graph, experiment, optimization
   and hires runs that DO have a stored result (false since commit 5e1a638). Say what is true: the result is stored; this page draws
   backtests and studies; where it can be seen (the page that draws that kind if one exists, else the raw stored record). Cmd+K
   sends such a run to the page that can draw it where one exists.
2. Account: after a rule is edited the form and the result's readback still name the example as the source of the rules. Once any
   value differs from the example, the source is "as entered (started from the example ...)".
3. Tools menu: it opens with the focus on "Simple" and its tooltip, and the first Escape only closes the tooltip. Focus goes to the
   first item; one Escape closes the menu and returns the focus to Tools.
4. Cmd+K does not find a saved result by a word of its title ("reverse" does not find "Strategy D (reverse: ...)"), while Tools says
   "Cmd+K searches everything". Search the Library too (its own search route) under its own heading.
5. Offline mode (STRATA_OFFLINE=1): "Re-check without a key" on the Data page still sent four requests to the provider. In offline
   mode no request leaves the machine; the page says it was not checked because Strata was started offline. (So before V13.)
6. After Cancel on the running-job row the row vanishes without a word: say "Cancelled" (and how far it had got) for a few seconds.
7. Account without a profit target (survival): the footer still says "a past pass rate promises no future payout".
8. Account: "the middle half took 33.3 to 72.8 trading days": whole days.
9. Home says "a short recent sample of NQ, ES, RTY and YM futures" (fixed text) when MYM is stored too: take the list from what is
   stored, or say it without a list.
10. An old conversation shows the plan usage stored with a turn of an earlier day in the present tense ("18% of this plan's seven-day
    allowance used; resets 1:00 PM"): for a turn not of today, say it was so at the time of that answer.
11. A cancelled run's page shows a red error box "Run cancelled: cancelled": a calm line that it was cancelled and nothing was stored.
12. Futures: "Load 50 files" is answered by "47 datasets written (47 new)" with no word on the other three: say that six files
    describe three datasets twice (which), or give both counts with the reason.

## Not tonight (written down for the owner)
A page form to start a futures study or backtest without the assistant; the visible out-of-date line naming the correction; a changed
result's title; the record's own stale texts (failure modes, leg ids, "Rejected for a reason that gives Inconclusive"); the 95%
interval of an 18.9% pass rate starting at 0.0%; seven experiment and graph results of deleted notebooks that no page can reach
(so before V13); Compare's wording of sessions not shared; the finding headings (whole hypothesis in display type).
