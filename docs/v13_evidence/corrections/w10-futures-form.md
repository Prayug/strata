# w10 futures form: "Run a study now" on the Futures page (frontend only)

Patch: <scratch>/fform/fform.patch (3 files). Apply from <repo>:

    cd <repo> && patch -p0 < <scratch>/fform/fform.patch

The patch's paths are relative (`frontend/...`) on both sides, so `-p0` from the repository root patches the repository's
frontend and nothing else. Checked: `patch -p0 --dry-run` then `patch -p0` on a fresh APFS clone of the repository's frontend
(<scratch>/fform/applytest) applied cleanly, and `diff -r` of the result against my working
copy's src/ and e2e/ printed nothing. Nothing was written to the repository.

Files:
- frontend/src/pages/v13/futures/RunStudy.tsx (new): the block.
- frontend/src/pages/v13/Futures.tsx: imports it and adds one Section "Run a study now" between "What could I ask?" and
  "Which bars are stored". Nothing else on the page changes (the assistant's example questions, their lede and behaviour are as
  they were).
- frontend/e2e/zz_v13_fix10_futures_form.spec.ts (new).

## What the block offers

Section "Run a study now", lede (on the page, close to the lead that gives the trade-date count): without the assistant; runs only on
the intraday bars stored here (none before anything is loaded); with the sample, CNBC chart data collected once, unknown delay,
short history "as the first sentence of this page says"; a contract with no stored bars is not offered and nothing stands in for
it; no ETF is used for a future; the result is a simulation on recorded history and opens on its own page. No "real-time" anywhere.

Three ready plans. Each has a Contract select (only roots with intraday bars of a dated contract stored: ES, MYM, NQ, RTY, YM on
the sample; a micro priced from its mini is not offered), number/time fields, the engine's reading ("It would calculate: ..."),
"Run it" and "Back to the first numbers".
1. "How often did the price go up one distance before it went down another, from a time of day?" Fields: Up (points) 40, Before
   down (points) 20, From (New York time) 09:30, Followed until (New York time) 16:00, Bar size (minutes) 1.
2. "How large is the range of each session: Asia, London, the New York morning and the New York afternoon?" Field: Bar size 1.
3. "A simulated trade every day at a time of day, with a stop and a target, closed by a set time" (futures backtest). Fields:
   Side long/short, Contracts 1, Entry (New York time) 09:30, Stop (points) 20, Target (points) 40, Flat by (New York time) 16:00,
   Bar size 1.

Behaviour:
- After every change of a field the plan as it stands is posted to /api/plan/check (after a 350 ms pause). "Run it" is enabled only
  when the check of exactly the current plan answered valid and no field holds text that is not a number/time yet. A refusal is
  shown in the server's own words (its message and each problem's path: message), e.g. with bar size 7:
  "The plan cannot be calculated as written." / "bar_minutes: 7 is not a bar size futures plans run on: the bar sizes are 1, 2, 3,
  5, 10, 15, 30 or 60; write one of 1, 2, 3, 5, 10, 15, 30, 60".
- "Run it" posts {plan, question} to /api/plan/run and opens /r/<result_id> (the reused-record state passed as RunAgain does).
- While no intraday futures bars are stored the block is shown with every field and button disabled and no check is sent, with the
  reason: "Nothing can be run yet: no intraday futures bars are stored. Load the sample above (or import your own bars below), and
  these become available." (without a sample waiting: "... Import your own bars below, and these become available.").

Reuse: checkPlan, runPlan, PlanRefusal, getAt, setAt and the CheckAnswer/Plan types come from pages/v12/resultActions.ts (the run
path of "Change and run again"); the result page is the existing /r/:id. RunAgain.tsx itself is not reused, because it is built on a
stored result (ResultView, its stored plan, run_again_from, "nothing changed" / same-id logic, the out-of-date rerun) and its
automatic field list (planFields) does not pick up a futures study's `measure.target` / `measure.stop` (not in its threshold keys)
or a bare "09:30" time (it reads only `{clock: ...}` objects). Changing planFields would change what every result page's "Change and
run again" shows, so instead each ready plan names its own fields (path, label, kind) in RunStudy.tsx; the field editing copies
RunAgain's small draft rule (text that does not read as a number is kept as typed, the plan keeps its last value).

## The plans as they are sent (written from GET /api/plan/guide?topic=futures and the assistant's plan for the same question)

    {"kind":"futures_study","symbol":"NQ","bar_minutes":1,
     "measure":{"type":"first_passage","entries":{"type":"at_time","at":"09:30"},"target":40,"stop":20,"side":"long","horizon":{"until":"16:00"}}}
    question: "On NQ, how often did the price go up 40 points before it went down 20 points, starting at 09:30 New York time and followed until 16:00? (asked on the Futures page)"

    {"kind":"futures_study","symbol":"NQ","bar_minutes":1,"measure":{"type":"sessions","windows":["asia","london","ny_morning","ny_afternoon"]}}
    question: "On NQ, which session moves the most: Asia, London, the New York morning or the New York afternoon (the range of each)? (asked on the Futures page)"

    {"kind":"futures_backtest","symbol":"NQ","bar_minutes":1,"entry":{"type":"at_time","at":"09:30"},"direction":"long",
     "exits":{"stop":20,"targets":[{"distance":40}],"flat_at":"16:00"},"size":{"contracts":1}}
    question: "Backtest NQ: 1 contract long at 09:30 New York time every trade date, a 20-point stop and a 40-point target, flat by 16:00. What is the net result after costs? (asked on the Futures page)"

All three pass /api/plan/check as they stand (readings below). 1-minute bars: the finest the sample stores, as the guide advises
for stops and targets of a few points (and as the assistant chose).

## What I proved

Server: my own, port 8855, `STRATA_DATA_DIR=<scratch>/sandbox/fform-empty` (a clone of
sandbox/final-verify with its futures datasets removed: market/datasets/cnbc, bitstamp, coinbase and catalog_cache.json, so the
page starts with nothing stored; the sample folder imports/futures_sample was kept), STRATA_FRONTEND_DIST = my build
(<scratch>/fform/dist). (final-verify itself already had the sample loaded, so it could not
show the "before" state.) Driven with drive.mjs; steps in fform/steps1.json, steps2.json, steps3.json; outputs drive1/2/3.out;
no console errors and no failed requests in any run.

Screenshots (<scratch>/fform/shots/), read:
- 01-before-sample.png: lead "No futures bars are stored yet ...", the sample offer, then "Run a study now" with its lede and
  "Nothing can be run yet: no intraday futures bars are stored. Load the sample above ...".
- 02-after-sample.png: "Load the sample" -> "Yes, load it" -> "Done: the sample is loaded. 47 datasets written ..."; lead now
  "Strata holds intraday bars of ES, MYM, NQ, RTY, YM: at most 67 front-month trade dates ... That is a short history".
- 03-nq-40-20-result.png: Run on plan 1 as it stands opened /r/22a2f7f1a46c. Its page reads: "Target first on 27.4% of the 62
  entries decided by one level first (95% interval 14.5 to 40.3) (66 entries, 0 reached neither, 4 reached both in one bar),
  against 33.3% for a driftless path, over 66 trade dates." Table: entries 66, target first 17, stop first 45, both in one bar 4,
  neither 0; "66 of 67 trade dates were used" (no bar near 09:30 on 11 Dec 2026). = 66 days, 62 clear, 17 up first, 45 down
  first, 4 in the same bar: the hand-verified figures. Reading before the run: "NQ (E-mini Nasdaq-100, contract NQZ2026 from CNBC,
  1-minute bars, trade dates 2026-09-10 to 2026-12-11): every trade date, from the open of the bar at 09:30 New York time, taken
  long: whether a target of 40 points is reached before a stop of 20 points, followed until 16:00 New York time. ..."
- 04-target-30-checked.png: Up changed to 30 in the field (the viewport ends above the reading; that this plan was checked valid
  is shown by the run below, which Run it only allows after a valid check of the plan as it stands).
- 05-refused-bar-7.png: Bar size 7 -> the server's refusal shown verbatim (quoted above), Run it disabled.
- 06-nq-30-20-result.png: Bar size back to 1, Run -> new result /r/9c89e9b7fe8e (a changed number, run again): question "On NQ,
  how often did the price go up 30 points before it went down 20 points, ...", headline "Target first on 36.2% of the 58 entries
  decided by one level first (95% interval 21.3 to 49.1) (66 entries, 0 reached neither, 8 reached both in one bar), against 40.0%
  for a driftless path, over 66 trade dates." Its stored plan has target 30 points, stop 20, 09:30 and 16:00 New York.
- 07-sessions-result.png: plan 2 run -> /r/17792f538bd5: "Largest mean range first: New York morning, Asia, New York afternoon,
  London. Asia: mean range 277.0 points ... London: 227.4 ... New York morning: 380.3 ... New York afternoon: 273.0 ...".
- 08-backtest-checked.png: plan 3's reading ("... long, 1 contract at the bar's open; stop 20 points; target 40 points; else closed
  at 16:00 New York time ...; 1 tick of slippage ..., $2.25 a contract a side (Strata's assumption) ...").
- 09-backtest-result.png: plan 3 run -> /r/6f44e93ff83d: "66 trades, net -$7,747 ... after $297 of commission and $580 of
  slippage ..., 24.2% winners ...; with the 5 ambiguous bars taken the other way, net -$1,722." "Short history: 67 trade dates."
  The page says the starting balance is Strata's default and that margin is not modelled.

(Before the browser runs I also posted plan 1 with curl to a server on a clone of final-verify (sandbox/fform, sample already
loaded): check valid, run -> 22a2f7f1a46c with the same headline. That server was stopped before the one above was started.)

Typecheck: `pnpm typecheck` (tsc --noEmit) in my copy: clean, no output.

Browser spec frontend/e2e/zz_v13_fix10_futures_form.spec.ts (the e2e server's store has no futures bars and no sample): the block
is shown with "Run a study now", says "a simulation on recorded history" and "no ETF is used for a future", never "real-time";
the reason "Nothing can be run yet: no intraday futures bars are stored ... Import your own bars below"; three plans, every field
and Run button disabled; the first plan's values are NQ, 40, 20, 09:30; no request to /api/plan/* is sent; the assistant's
questions are not offered (as before). It runs before zz_v13_futures.spec.ts (one worker, files in name order), so no imported
bars are stored yet; it asserts that first.
- On the unchanged sources (repository src, my spec): FAILS (1 failed: the "Run a study now" heading is not found). Run with
  fform/e2e-fform-unchanged-src.sh, log fform/e2e-unchanged.log.
- Whole suite with my frontend: 158 passed (3.1m), EXIT 0 = the 157 existing tests and mine (#98, 1.1s). Log:
  <scratch>/fform/e2e-full.log (snapshot 10:55:27, ended 10:58:37). No load failures, no rerun needed.

How the suite was run: <scratch>/fform/e2e-fform.sh, a copy of e2e-w9-final.sh that takes
the repository's tree (backend, public, index.html, configs, node_modules link) with MY frontend e2e/ and src/ in place of its own,
builds into fform/e2e-dist-<name>, runs `playwright test --reporter=list` with PW_CHANNEL=chrome on port 8877 with its own
--output folder (fform/e2e-results-<name>). No other test was edited.

## What the server lacks (nothing changed there)

Nothing needed for this block. Two notes for whoever goes further:
- /api/futures/overview gives no per-root list of stored bar sizes in a form a field could offer as choices; the bar-size field is a
  free number and the check refuses sizes that are not stored or not allowed, in its own words (that is enough here).
- planFields (frontend) does not know futures study fields; a result page's "Change and run again" on a first_passage result
  therefore shows no Up/Down/time fields (only the JSON). Not changed (it would change other pages).

## What I did not do

- No period fields (the plans use the whole stored history; the reading names the dates).
- No choice of direction "both"/"random" or of other measures; the backtest offers long/short only, one target, no costs fields
  (the reading says the commission is Strata's assumption).
- The block is not added to any other page; nothing on the result pages changed.
