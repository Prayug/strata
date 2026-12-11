# w9shell: last fix pass (11 Dec, 10:11 to 10:23 PST by `date`)

Sandbox: clone of final-verify at sandbox/w9shell, server on :8863 (STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 STRATA_SECRET_STORE=file,
STRATA_FRONTEND_DIST=dist/w9shell, a scratch build). Restarted once when the engine refused to calculate because other engineers' edits
changed the code. Stopped at the end. Scripts and output: w9shell_out/check.mjs, check2.mjs, check3.mjs, e2e*.txt, *.png.

All 12 items under w9shell in LEAD.md were handled. None changes a figure, a trade or a count of a stored result, so no stored results
are affected and nothing goes into plan/affected.py.

## 1. /results/<id> said "no result is stored" for discovery, graph, experiment, optimization and hires runs (REAL)
- Root cause: RunDetail's NoResult used the needs_decision wording or "marked finished, but no result is stored" for every finished run
  whose record had nothing it could draw. Two more causes: GET /api/runs/<id> (app.py, not mine) attaches a result only for backtest,
  portfolio, study, discovery, optimization and entry_timing, so graph.json and experiment.json never reach the page. And the palette sent
  every run to /results/<id>.
- Change: pages/results/RunDetail.tsx. A run of any kind other than backtest or study (and not stopped to ask) gets a new `OtherKind` view.
  It says what the run is ("a parameter search", "a research plan (a graph of steps)" ...). It says "and its result is stored" only when
  the server sent one. Otherwise it says "This page draws backtests and studies only, so it does not show runs of this kind here", and it
  never says "no result is stored". It then says where the run is drawn:
  - its own page: /optimize/<id>, /ml/<id> or /portfolio/<id>;
  - for a run with config.session: "the notebook it was made in, if that notebook still exists" (/ask/<session>);
  - for hires: the backtest it checks (/results/<target>), whose notebook has it under the Performance tab;
  - otherwise: the raw stored record.
- New file pages/results/runPage.ts (`runPage(kind)`). Shell.tsx's palette sends a run to `runPage(r) ?? /results/<id>`, so an
  optimization or ml run opens its own page.
- Seen fixed on the sandbox (check.mjs): 92a0d89346ab discovery, e34d003f3adc graph, 036ef5af75c2 hires, 3301e2916e27 optimization and
  47aac0fd8549 experiment each read as above. None says "no result is stored".
- Test: e2e/zz_w4_result_pages.spec.ts "a finished run of a kind this page does not draw ..." (synthetic optimization and graph
  records). Passes. I did not run it against an old build. It fails there by construction, because testid run-other-kind did not exist.

## 11. A cancelled run's page showed the red box "Run cancelled: cancelled" (REAL)
- Change: RunDetail.tsx. status "cancelled" now gets a calm line with the server's progress, for example "This run was cancelled before it
  finished, at 63%. Nothing was stored: no trades and no figures.", plus Re-run and the raw record. "Nothing was stored" holds for the
  sandbox: results/5d2f612269a5 does not exist, and the verifier found no Library entry.
- Seen on /results/5d2f612269a5. Test: zz_w4_result_pages.spec.ts "a cancelled run says so calmly ...". Passes.

## 5. Offline mode: "Re-check without a key" sent 4 requests to Alpaca (REAL, before V13)
- Root cause: the alpaca_access job (api/tasks.py) and the GET route never read STRATA_OFFLINE.
- Change:
  - data/providers/access.py: `offline()`, `OFFLINE_SUMMARY` and `offline_report()`.
  - api/tasks.py: in offline mode the job returns offline_report(). Nothing is requested, and nothing is saved over the last report.
  - v6_api.py GET /api/data/access/alpaca: in offline mode it adds `offline: true`, puts OFFLINE_SUMMARY first in the summary and sets
    status "offline" unless the saved report is verified.
- The guard is at the job and the route, not inside alpaca_matrix. The whole suite runs with STRATA_OFFLINE=1 and drives alpaca_matrix
  through a mocked transport, so a guard there failed 6 tests of test_v6_access.py. Those tests are unchanged and pass.
- Seen on the sandbox (check.mjs): the Data page reads "Alpaca: offline ... Not checked: Strata was started in offline mode, so it sends
  no request to Alpaca or to any other provider. Start Strata without offline mode to run this check." After the button was pressed,
  the browser's list of external requests was [] and the job's result was status offline with 0 requests. I could not watch the server
  process's own sockets. The job code path no longer reaches httpx, and the test asserts that.
- Test: backend/tests/test_v13_fix9_shell_offline_access.py (3 tests). Run against HEAD's tasks.py and v6_api.py in a scratch copy: all
  3 FAIL. With the fix: they pass.

## 6. Cancel on the running-job row: the row vanished without a word (REAL)
- Change: components/Shell.tsx. After the server accepts a cancel, the top bar shows "Cancelled: <name>, at 20% done." (or "before it
  started" for a queued job) for 6 s, in a role=status, aria-live region (testid jobs-cancelled). The % is the last progress the server
  gave the list.
- Seen (check3.mjs): a sandbox backtest was started and cancelled from the row. It showed "Cancelled: w9shell cancel check, at 20% done.",
  and the line was empty again after 7 s. No browser test (it needs a real running job).

## 3. Tools menu opened with the focus on "Simple" and its tooltip; the first Escape only closed the tooltip (REAL)
- Change: Shell.tsx PopoverContent `onOpenAutoFocus` puts the focus on the first item of the Research list.
- Seen (check.mjs): focus on "What the lab tried", no tooltip, one Escape closes the menu, focus back on all-tools.
- Test: zz_v13_shell.spec.ts "the Tools menu opens on its first item and one Escape closes it ...". Passes.

## 4. Cmd+K did not find saved results by a word of their title (REAL)
- Change: Shell.tsx Palette. A "Library" group from the Library's own search route GET /api/lib/entries?q=<longest word typed>&limit=30
  (debounced 200 ms). The palette's every-word filter then applies. The input is now controlled. The placeholder reads "Search saved
  results, research, runs and strategies, or jump to a page…".
- Seen (check.mjs): "reverse" lists under Library the four "Strategy D (reverse ...)" backtests and the notebook.
- Tests: zz_v13_shell.spec.ts "the palette finds a saved result by a word of its title, under Library" (passes, not skipped). The
  placeholder assertion in the existing palette test was updated, with a comment.

## 2. Account: after an edit the source still named the example (REAL)
- Change: v13/Account.tsx. When any rule differs from the example the form started from, the Source field changes from the example's own
  text to "started from the example “<name>”, then changed". A source the owner typed is left alone. Under "Start from" a line says
  "Changed since: the rules below are as entered, no longer the example's.". Once every value equals the example's again, the example's
  source returns. The rules sent to the server carry that source, so the readback reads "These rules are as entered (source: started from
  the example “…”, then changed)".
- Seen (check2.mjs) on the sandbox: profit target 3000 -> 3500 changed the source, and back to 3000 restored it.
- Test: zz_v13_account.spec.ts "rules changed from an example say they started from it ...". Passes.

## 7. Survival footer still said "a past pass rate promises no future payout" (REAL)
- Change: account/Outcome.tsx. With survival rules the footer reads "... how accounts fared on past data promises nothing about the
  future."
- Test: an assertion added to the existing survival test in zz_v13_account.spec.ts. Passes.

## 8. "the middle half took 33.3 to 72.8 trading days" (REAL)
- Change: Outcome.tsx daysText prints the server's median and quartiles with 0 decimals (whole trading days), as the Monte Carlo section
  already does. This is display rounding of the server's figures; nothing is derived. No browser test.

## 9. Home's fixed futures list left out MYM (REAL)
- Change: v12/Home.tsx. The list is the roots of the stored futures contracts from /api/futures/overview's `series` (kind "contract"; spot
  BTC is not called a future), in the server's instrument order. Without a list the sentence names none.
- The Tools description in Shell.tsx no longer lists fixed roots.
- Seen: "... and a short recent sample of NQ, ES, RTY, YM and MYM futures."

## 10. An old conversation showed the stored plan usage in the present tense (REAL)
- Change: v12/Conversation.tsx. `usageLine(u, asOf)`: for a finished turn that did not start today, the line reads, for example, "At the
  time of this answer (10 Dec, 3:47 PM): 26% of this plan's seven-day allowance was used (it was to reset 11 Dec, 1:00 PM)." Today's turns
  and running turns are unchanged.
- Seen (check2.mjs): /c/7584f593ac5a and /c/79c537f612f9 use the past form, and /c/e1090fb14db3 (today) is unchanged. No new automated
  test. The existing zz_v12 conversation test (a turn of today) passes.

## 12. "Load 50 files" answered "47 datasets written (47 new)" with no word on the other three (REAL)
- Root cause: load_sample counted distinct dataset ids only. YMZ26_{1h,1m,5m} and YM_cnbc_front_{1h,1m,5m} write into the same YMZ2026
  datasets, and store.write_bars merges a file into a dataset that is already stored.
- Change: futures/web.py. load_sample adds `files`, `files_loaded`, `files_skipped`, `repeated` ([{dataset, symbol, res, files}]) and
  `files_note`. For the owner's sample that is "50 files were read into 47 datasets: 3 of the files hold bars of a dataset another file
  also holds (YMZ2026 at 1m, YMZ2026 at 5m, YMZ2026 at 60m), and their bars were merged into that one dataset."
- The page that prints it (v13/Futures.tsx) is not mine: see PATCHES FOR OTHERS.
- Test: backend/tests/test_v13_fix9_shell_futures_sample.py (3 tests, synthetic keys). Run against HEAD's web.py in a scratch copy: all
  3 FAIL. With the fix: they pass. The existing futures tests pass.

## Tests run
- Backend: test_v13_fix9_shell_offline_access.py, test_v13_fix9_shell_futures_sample.py, test_v6_access.py,
  test_v13_fix4_futures_page.py and test_v13_futures_api.py: 41 passed.
- `python -c "import strata.api.app"`: OK.
- Frontend: `pnpm typecheck` clean at the end. Mid-pass it showed errors only in Discover.tsx and FindingView.tsx, other engineers'
  files.
- Browser (scratch build dist/w9shell, PW_CHANNEL=chrome, own E2E_DATA_DIR, --output in the scratchpad):
  - zz_v13_shell 6/6, zz_w4_result_pages all passed, v5 passed, zz_v13_account plus zz_v12 15/15.
  - In the first run one v5 test failed with a Playwright trace ENOENT under the repository's shared test-results folder (another
    engineer's run). It passed on rerun with --output in the scratchpad.

## NOT done
- The futures page does not show `files_note` yet: that needs the patch below.
- Graph and experiment results are not sent by GET /api/runs/<id> (app.py), so the "raw stored record" link of those runs shows the run's
  settings and summary, not graph.json or experiment.json. The page says exactly that. Patch below.
- No browser test for the job-row "Cancelled" line or the past-tense usage line. Both were seen on the sandbox only.
- The new browser tests were not run against a pre-fix build. They fail by construction, because their testids or words did not exist.

## PATCHES FOR OTHERS
1. frontend/src/pages/v13/futures/api.ts (owner of the Futures page). Add `files_note` to the type.
   old: `api.post<{ datasets_written: number; new: number; updated: number; roots?: string[] }>("/api/futures/sample/load", { confirm: true })`
   new: `api.post<{ datasets_written: number; new: number; updated: number; roots?: string[]; files_note?: string | null }>("/api/futures/sample/load", { confirm: true })`
2. frontend/src/pages/v13/Futures.tsx, SampleDone. Print the server's sentence on files versus datasets.
   old:
   ```
         {load.data.roots?.length ? ` for ${load.data.roots.join(", ")}` : ""}; they are listed under “Which bars are stored” below.
       </p>
   ```
   new:
   ```
         {load.data.roots?.length ? ` for ${load.data.roots.join(", ")}` : ""}; they are listed under “Which bars are stored” below.
         {load.data.files_note ? ` ${load.data.files_note}` : ""}
       </p>
   ```
3. backend/strata/api/app.py run_get (lead). Send graph and experiment results with the run, as optimization's is. With this, OtherKind
   says "and its result is stored" for them too.
   old:
   ```
       elif r["status"] == "done" and r["kind"] == "optimization":
           p = run_dir(rid) / "optimization.json"
   ```
   new:
   ```
       elif r["status"] == "done" and r["kind"] in ("graph", "experiment"):
           p = run_dir(rid) / f"{r['kind']}.json"
           if p.exists():
               r["result"] = json.loads(p.read_text())
       elif r["status"] == "done" and r["kind"] == "optimization":
           p = run_dir(rid) / "optimization.json"
   ```
   (Not applied or tested by me. Size: the graph.json files in the sandbox are run folders of a few KB to MB. Check before applying if
   /results/<id> must stay fast.)

## Browser tests affected
- zz_v13_shell.spec.ts:
  - palette placeholder line updated, with a comment;
  - 2 new tests: Tools focus and Escape; palette Library search.
- zz_w4_result_pages.spec.ts: 2 new tests (run of another kind; cancelled run).
- zz_v13_account.spec.ts: 1 assertion added to the survival test; 1 new test (source after an edit).
