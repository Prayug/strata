# w4-futures: the futures page, imports, the sample, futures results (users_r1)

Engineer w4-futures, 2026-12-11 06:22-06:45 PST. Rules read and followed. Git untouched, the real data folder untouched, port 8765
untouched. My server: sandbox `futures-w4` and later `futures-w4b` (sample copied from sandbox inta-pages; two futures results copied from
sandbox users), port 8887, `STRATA_FRONTEND_DIST=scratchpad/dist/w4-futures` (built with `vite build --outDir`), stopped at 06:41.
Already applied before me (w4-INT-A #11, #12): web.py imported run.SHORT_HISTORY_DATES (250); docs FUTURES.md line 10 "collected once".

## Triage items (TRIAGE.md)
### A8 Futures data provenance (serious): fixed, all five parts
1. **Provider ignored** (ALL_ISSUES 36, blocker). Root cause: `futures/store.py:choose` honoured `series.provider` only with `series.id`.
   Change: every step of the automatic choice is limited to that provider; with none, a LookupError in words that names what other
   providers hold (and that daily bars are refused). Test: `test_a_plan_naming_a_provider_reads_that_providers_bars_or_refuses_in_words`
   (before the fix the import-provider plan read NQZ2026). guide.py's sentence "a plan that names a provider reads that series or is
   refused" is now true.
2. **Page promises daily studies** (146 blocker, 153). Root cause: `web.py` overview `can` and `quality.py` daily `usable_for` said
   "whole-day studies"; `studies.py:796` and plan.py refuse daily bars. Change: the claim is gone from both; `cannot` says daily series
   are stored and listed but refused; the preview of a daily file says "nothing yet: futures studies and backtests refuse daily bars";
   the page lead for a store of daily series only no longer says "only whole-day questions can be answered" (Futures.tsx). Tests:
   `test_the_page_never_promises_whole_day_studies...`, `test_a_daily_import_is_told_before_storing...`. Seen: daily preview on the
   sandbox page (shots/w4fut_5_daily_preview.png).
3. **Import accepts junk** (150). Change in quality.py: bars dated after today and negative volume are warned; the range that ended
   before it started (`2030-12-12 to 2030-01-01`) is replaced by "no front-month trade dates: NQH2031 becomes the front contract on
   2030-12-12, after its last bar"; the time-zone check (busiest hour) is judged only with 300+ bars, so "as expected" is not said on 3
   bars. Negative prices were already counted in bad_bars. Test: `test_future_dated_bars_negative_volume_and_a_reversed_usable_range...`.
   Seen via the sandbox API with the persona's file: 4 warnings, no reversed range, `timezone_check.ok` null.
4. **Bad row blamed on the first value** (159). importers.py `_parse_dt` names the first unreadable value and its data row. Test:
   `test_an_unreadable_time_is_quoted_with_its_row...`. Seen: "cannot read the time on data row 3 of the file ('2026-13-45 25:99')".
5. **Imported continuous file shares CNBC's id** (154, 162, 158 label). web.py `_import_args`: a continuous import without a label is
   stored as `<root>.c.import`; the page says "continuous, from your imported file" for provider import instead of "rolled by its
   provider". Test: `test_an_imported_continuous_file_is_stored_under_its_own_id...`. Seen: row `ES.c.import | import | No: ...`.
### A7 Cost waterfall and trade popup count slippage twice (219, 220; serious): fixed
Root cause: engine.py's `gross` is at the fill prices, which already hold the slippage (fill(): `price - side*slip*tick`); the page
printed it as "before costs" and subtracted slippage again. Change: web.py `result_page` adds `figures.before_costs` (gross + slippage)
and each trade's `before_costs`; BacktestPage uses them and says the prices shown are fills. Test:
`test_before_costs_less_commission_and_slippage_is_the_net...`. Seen on /r/7933cbc7a42e: -$2,010 / -$936 / -$660 / -$3,606 (adds up);
trade 52: -$474.00 before $26.40, -$500.40 after.
### A17 (futures parts)
- MYM contradiction (147): fixed at the root: the micro sentence and the instruments' "Priced from" are computed from the store
  (`_micro_words`, `priced_from`, `own_bars_stored`); with the sample: "the own bars of M2K, MES, MNQ: none are stored ... MYM has bars
  of its own stored, and a plan uses those"; MYM row "its own stored bars". Matches store.choose (test asserts both).
- Day popup side (193): fixed in StudyPage: title "10 Sep 2026, short side" and "Short from 29,377.00, target 29,337.00, stop 29,397.00.
  Outcome: stop." (shots/w4fut_8_daysheet.png). The levels were already the clicked row's own; the side was missing.
- Per-side headline (192) and range ranking/interval (204, 205): NOT done (studies.py/render.py work; no time).
- "Change and run again" NQ -> ES (206): not my file; patch below.
- get_rows sort: tools.py, not mine (not looked at).
### B6 futures plan saved with the result (287): NOT done (toolkit side).
### D futures page polish: "Bars" header -> "Bar size" (168, 169); "1 weekdays" -> singular (165); no success message after Load the
sample (157: root cause: the message lived inside the offer, which unmounts when the overview reloads; moved to page level; seen "Done:
the sample is loaded. 47 datasets written ... for BTC, ES, MYM, NQ, RTY, YM"); CNBC delay guidance (155: a `cannot` line, shown only when
every series is cnbc/coinbase/import). Left: per-instrument summary of the 47-row table (164, 165), thin roll days (271), "best while
open" (284), session-table width (322), single-row session table (331).

## The brief's ALSO items
- Short-history threshold 250: run.py was 250 and web.py imported it (INT-A). Two hand-written 60s remained on the pages and are now
  the server's value: Futures.tsx lead (`o.short_history_dates`) and common.tsx SampleSection ("fewer than 60 trade dates" ->
  `r.sample.short_history_dates`, added in web.result_page). Tests pin 250 in both payloads.
- History statements computed from the store: the `can`/`cannot` lines carry the longest stored front-month count
  (`longest_front_trade_dates`); the hand-written "the free source gives months" sentence is gone; the sample's words no longer say
  "about 63 front-month sessions" (the instruments it holds are read from its file names; MYM was missing from `roots` because only
  `_front_` files were read).
- Docs: FUTURES.md and FUTURES_DESIGN.md say the CNBC-derived bars are a sample collected once on 2026-12-11, that Strata never fetches
  them, that micros are priced from their mini where they have no bars of their own (MNQ, MES, M2K; MYM has its own), and that deep
  history is the owner's own purchase imported from files; plus the provider rule, `.c.import`, and the before-costs convention.
  SAMPLE_WORDS no longer says "will not fetch it again by itself" (implied it had fetched): "Strata never fetches CNBC bars".

## Other ALL_ISSUES items fixed
148 (partly: the error names the Contract box in words with the chosen root's example; kind options in plain words with "Not sure?
...continuous"; the contract placeholder reads "type it, for example ESZ2026"; the default stays "one contract month"), 149 (plain
verdict for daily files, off-tick share > 50% says the file may be another instrument or adjusted, roll-window warning in words, the
stored message names the series and says no other series changed instead of a dataset path), 152, 163 ("Can a question use it?" column
from the server), 156/70/285 (partly: Pacific clock in the trade popup, `entry_pacific`/`exit_pacific` on each trade; not in tables),
307/329 (prices on futures pages are points without "$"; the candle chart axis still prints "$", that is the shared v12 Candles chart),
308 ("no bar near the moment asked: once" instead of "1: ...").

## Judged not a defect (one line each)
- 151, 161, 50: the assistant answered from another copy of Strata (:8840 vs :8841), the page and store were right.
- 160, 158 (first-launch copy had data): harness (TRIAGE H3: users-fresh was built --with-library and shared).
- 187 (5-minute bars): the agent's plan chose 5-minute bars (TRIAGE H7); the result states its bar size.
- 39, 51, 69 (traceback): harness st.py (TRIAGE H1).
- 166, 167 (nav highlight / no Futures entry): real, but the shell is not my file (B3, another engineer).
## Left (not done)
164, 165 (table summary), 192, 204, 205, 206 (patch below), 249, 256, 286 (chart zoom to the trade window), 271, 284, 287/B6, 288, 306,
330 (money sign format), 309, 321, 322, 331, 42 (candle-direction entry), 62. Import still offers "Store these bars" for flagged junk
(it warns; it does not refuse).

## Tests (cwd backend/)
- New `tests/test_v13_fix4_futures_page.py`: 14 tests, pass. Each fails without its fix by construction (fields absent, old sentences,
  old choose()).
- Updated with a comment: `tests/test_v13_futures_data_store.py` (2 expectations: the contract-box message and the roll-window words).
- Pass: test_v13_futures_api (11), _data_store (15), _plan_tools (14), _data_continuous (11), _data_sessions (15), _engine_cases (38),
  _studies_families (26), _engine_agree (2), test_v13_fix3_futures_review (19).
- `python -c "import strata.api.app"`: ok. `pnpm typecheck`: clean (after the last edit).
- e2e/zz_v13_futures.spec.ts NOT run: Playwright's headless shell is not installed (browserType.launch: executable doesn't exist);
  installing it is a download. Its assertions were kept true: lead "No futures bars are stored yet", "NQ bars, scaled" for MNQ on an
  empty store, and the cannot list still contains "cannot support multi-year intraday history" (checked by calling overview() on an
  empty folder).
- Pages seen (drive.mjs, sandbox server 8887): /futures empty -> Load the sample -> confirmation; daily import (contract refusal in
  words, then continuous preview, store); junk import (API); /r/7933cbc7a42e money section; /r/70d18cac9ede day sheet. No console
  errors except the expected 422s of refused previews. Shots: scratchpad/shots/w4fut_*.png.

## Files changed
backend/strata/futures/web.py, quality.py, importers.py, store.py; frontend/src/pages/v13/Futures.tsx,
frontend/src/pages/v13/futures/{api.ts, ImportForm.tsx, BacktestPage.tsx, StudyPage.tsx, common.tsx}; docs/FUTURES.md,
docs/FUTURES_DESIGN.md; backend/tests/test_v13_fix4_futures_page.py (new), backend/tests/test_v13_futures_data_store.py.

## PATCHES FOR OTHERS
1. frontend/src/pages/v12/resultActions.ts (item 206: "Change and run again" NQ -> ES refused with "NQZ2026 holds NQ prices"; the plan
   keeps `series.id` pinned to the old root). Old:
   ```ts
   export function withSymbol(plan: Plan, symbol: string): Plan {
     return { ...plan, symbol };
   }
   ```
   New:
   ```ts
   export function withSymbol(plan: Plan, symbol: string): Plan {
     // a futures plan's series was chosen for its root (NQZ2026, NQ.c); another symbol needs the tools to choose again
     const s = (plan as Record<string, any>).series;
     if (s && typeof s === "object" && s.id && String(plan.symbol ?? "") !== symbol) {
       const { id: _id, provider: _provider, ...rest } = s;
       return { ...plan, symbol, series: Object.keys(rest).length ? rest : undefined } as Plan;
     }
     return { ...plan, symbol };
   }
   ```
2. backend/strata/futures/guide.py line 9 (the guide says every micro is priced from its mini; MYM has its own bars in the sample and a
   plan reads them). Old: `from the day it became the front month (describe_data gives the dates; about three months), micros priced from the minis' bars.`
   New: `from the day it became the front month (describe_data gives the dates; about three months); a micro with no bars of its own (MNQ, MES, M2K) is priced from its mini's bars, MYM has its own.`
3. frontend/src/pages/v12/charts/Candles.tsx (items 307, 329, cosmetic): the price axis and line labels print "$" for futures index
   points; a `priceFormat` prop (default the current money format) that the futures DaySheet can set to plain points. Not written
   exactly: I did not read that file.
