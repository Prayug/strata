# V13 evidence

Start with docs/V13_REPORT.md: the report to the owner (what was built, what was corrected, what remains broken or unverified,
speed before and after, the simulated users, the recalculation, the research programme, futures, what needs a decision). It
names the file here behind each figure a reader might doubt; docs/V13_AUDIT.md lists every defect with its correction, its test
and its effect on stored results. Everything here is a measurement or a simulation on recorded history; fixtures that are
synthetic say so in their own text.

This folder keeps the proof behind docs/V13_REPORT.md and docs/V13_AUDIT.md. The proof was made in a session scratch folder that is deleted when the
session's temporary space is cleared, so the text of it was copied here on 2026-12-11 (06:35-06:45 PST; refreshed at about 09:00 PST).

Conventions in every copied file: `<repo>` stands for the repository folder, `<scratch>` for the session scratch folder
(`$S` and `scratchpad/` inside the texts mean the same folder), and `~/` for a home folder. Nothing else in the files was changed. Scripts
were copied as they ran: they refer to sandboxes (`<scratch>/sandbox/<name>`, copy-on-write clones of the market store) that
are not kept, so to re-run one, make a sandbox of your own and point the script at it (never at your real data folder).

`MANIFEST.json` lists every file copied (with its size) and every file left out (with its size and why). `archive.py` is
the script that made this copy; re-running it against a scratch folder refreshes the copy, including later engineers' accounts:
`backend/.venv/bin/python docs/v13_evidence/archive.py <scratch folder>` (or set `STRATA_V13_SCRATCH`). Last run 2026-12-11 about
12:08 PST: 583 files copied (5,428,342 bytes), 3 left out for size, 0 refused for an e-mail address, token, key or credential.
The script replaces the repository's and the scratch folder's paths, home folders and a test runner's temporary folders (which name
the account) before it writes a copy.

## What each folder holds

| Folder | Holds | How it was produced | Supports in docs/V13_AUDIT.md |
|---|---|---|---|
| `recalculation/studies/` | COMPARISON.md (question-by-question table, 26 study plans), FINDINGS.json, the reference scripts `mine*.py` (pandas on raw Parquet, no import of strata, written before any plan ran), `run_strata*.py`, `compare.py`, `stats_check.py`, `holes.py`, `inv*.py` and their `.txt` outputs | `python mine.py` and `run_strata.py` on a sandbox, then `compare.py` and `stats_check.py` | section 3 (studies), 2.5 |
| `recalculation/backtests/` | COMPARISON.md (9 backtests), FINDINGS.json, `ref.py`, `ref_extra.py`, `ref9.py` (polars on raw Parquet, from the stated conventions of docs/PLAN_BACKTEST.md), `run_strata.py`, `compare.py`, `compare78.py`, `mfe_check.py`, `dd_plan4.py`, logs | the scripts on a sandbox; results in `compare*.log` | section 3 (backtests), 2.10, 2.11 |
| `audit/first_audit_all_findings.json` | the first audit's 82 findings | merged from the seven auditors' journals | section 4 (the inventory), rows of the first audit |
| `audit/second_audit/` | the five FINDINGS.json of the second audit: macos-app, frontend, recompute-studies, recompute-backtests, saved-results | one auditor per area | section 4 (rows recompute-*, Mac application, pages, result store) |
| `audit/review/` | `_review_result.json` and the four REVIEW.md of the adversarial review (engine, futures, lab-account, statistics); the reviewers' reproduction scripts and outputs for engine (`r1`..`r14`, including the ladder-hole finding E1), futures and lab-account | each reviewer's scripts on its own sandbox | sections 2.3, 2.14, 4.9-4.11, E1-E5 and S1-S8 rows |
| `corrections/` | every engineer's account in the scratch folder when the copy was last refreshed (12:08 PST): `A-` to `E-` (first audit), every `w2-` to `w6-`, the review pass `w7a-*` (engine 7.2.4 and the second review's findings), the held-out users' passes `w7c-*` (backend) and `w7-{studypage,comparepage,backtestpage,shell,library,lab}` (pages), `w8-backend.md` and `w8-frontend.md` (integration), `w8-e2e.md`, the last fix pass `w7-w9{lab,discover,results,respages,shell}.md` with `w9-integrate.md`, `w9-libwarm.md` and `w9-pageload.md`, the futures form `w10-futures-form.md`, the corrections after the re-check `w11-recheck-fixes.md`, `_wave7a/b/c_result.json`, `INSTALL_PROCEDURE.md` and `PENDING_LOCKED.md`. The held-out users' backend pass reused the review pass's names `w7-{assistant,words,futures,account}.md`, so those four now hold the `w7c` text; the lead had copied the review-pass texts to `w7a-*.md` first, and all of them are here (`w7a-futures.md` holds R2-5 and S2-3, although `w7-futures.md` says its earlier content is not kept in that file) | written by each engineer at the end of the work | the "corrected" column of section 4; sections 4.13-4.15; section 6 |
| `corrections/w3fxengine_ladder_hole_scan/` | `scan_library.py` and `scan_library.out` (which stored backtests hold a trade on a strike-ladder hole: 21 records, each with a trade on 2025-03-31 at 09:35; the 2025-04-10 case appears in the harness comparison), the before/after reproductions `r*_before.out` / `r*_after.out`, the test runs, and `harness/` (differential run of the engine before and after: `diff.py`, `summarize.py`, `summary.out`, `compare.log`) | `scan_library.py` on a library snapshot; harness `diff.py` then `summarize.py` | section 2.3 (the 21 records) |
| `statistics/review_and_fix3/` | the calibration harnesses and tables of the statistics corrections: `fix3_calibration.py` (300 SYNTHETIC histories per tree, `fix3_before.out` / `fix3_after.out`), `fix3_calib_s8.py` (4,000 SYNTHETIC histories, small counts), the reviewer's generators `sim_blocks.py`, `sim_trades.py`, and the real-data checks (`*_real*.out`, `horizon_gaps`, `insight_sentence`, `opt_and_se`) | see corrections/w3-FX-stats.md, which names each script and output | sections 2.1, 2.2, 2.9, rows S1-S8 |
| `statistics/fix3_library_scan/` | `scan_library.py`, `old.txt`, `new.txt`: the horizon of every stored study, old against new | on a library snapshot | section 2.2 (which stored studies move) |
| `statistics/first_audit_statistics/` | the first statistics auditor's checks (`calibration_robust`, `overlap_significance`, `metrics_by_hand`, stored-result scans) | `run.sh` in the scratch folder ran them | rows statistics-1 to -14 |
| `performance/` | PROFILE.md (measured before any speed work), `table.md`, the measure logs (`measure*.log`, `bench.log`), raw numbers (`raw*.json`), the identity comparisons `cmp1.log`, `cmp2.log`, `cmp3.log`, `cmp_plain.log` (engine before and after the speed work, same trades and figures), `diff.py`, `measure.py`, `report.py`, `w2_table.py`, cProfile summaries (`*_tottime.txt`), the last measurements on the final build (`measure_final.log`, `raw_final.json`) and `trace_load.mjs` (a page's load read from the page's own clock, used for the page-load figures of docs/V13_REPORT.md section 4) | `measure.py [section ...]` then `report.py --merge`; `diff.py` for the comparisons. The engineer's account of the speed work is corrections/w2-PERF-engine.md (not duplicated here) | the performance rows of section 4 and the "same results" claim of the speed work |
| `users/` | TRIAGE.md (ranked issues and the lead's decisions), ALL_ISSUES.md (350 issues), `personas/<name>.notes.md` (ten simulated users of the first round; their step files and screenshots are not kept) | each simulated user drove a sandbox copy of the app and wrote notes; triage by the lead | section 4.13 (ids `users-r1-*`) |
| `users/verification/` | VERIFICATION.md (independent re-computation of the answers the users were given), `vlib.py`, `v_*.py` and their `.out`, `extract.py`, the plans and rules used, `tonight_*.json` | each `v_*.py` with the repository's interpreter on raw Parquet, no import of strata | section 4.13 (ids `verify-r1-*`); docs/V13_REPORT.md section 6 |
| `audit/review2/` | the second adversarial review (21 findings): `_result.json` (findings with severity, and each reviewer's list of checks that held, "sound"), `SUMMARY.txt`, `LEAD.md` (the lead's decisions), `engine2.REVIEW.md`, `results.REVIEW.md`, `surface.REVIEW.md` and each reviewer's reproduction scripts and outputs (`*_reproductions/`) | three reviewers on a frozen copy of commit cb69adb | section 4.14 (ids `E2-*`, `R2-*`, `S2-*`) |
| `users/round2/` | the held-out users' round on the build of 07:31: TRIAGE.md (ids A1-A18, B1-B10, C1-C3, D1-D12), LEAD.md (the lead's decisions and the list "Not tonight"), `personas/<name>.notes.md` (eleven new simulated users) | each user drove a sandbox server; triage by a separate agent | section 4.15 (ids `users-r2-*`) |
| `performance/stage2/` | the speed change that landed as commit 31281de: STAGE_A.md, STAGE_B.md (proof and timings), `timing_batch100.log` (100 configurations before and after), `cmp_*.log` (32 real plans compared whole), `mutations*.log`, `diff2.py`, `chain_eq2.py` | see STAGE_B.md | docs/V13_REPORT.md section 4 |
| `bridge/` | LIVE_TEST.md (the lead's log entry for the first four real turns of the assistant through the application), `conversations/*.json` (those four and the two later turns of 09:47: six in all), `bridge_turn.py` (the driver) | a sandbox server on frozen code (cb69adb for the four, eab4b7f for the two), real Claude Code | docs/V13_REPORT.md section 6 |
| `final/` | the last whole runs' logs: the backend suite (`suite_0908.log`; `suite_final2.log`: 4,950 passed, 2 failed, both tests that did not state their mode; `suite_final3.log`: 4,952 passed, 0 failed on fb9a3c5), the browser suite on a copy of the tree (`e2e-w8-final.log`; `e2e-w9f-run2.log`: 157 passed; `e2e-futures-form.log`: 158 passed; `e2e-w11-2.log`: 164 passed on the tree of 78ef996), the Mac lifecycle test (`lifecycle_final.log`; `lifecycle_final2.log`: 57 of 57), and the lead's own check of the final tree by request (`final_check.py`, `final_check2.py`, `final_check.json`) | each on the tree of its time; the browser suite with its own build, port and Chrome | docs/V13_REPORT.md sections 5 and 14 |
| `final/walk/` | the final walk through the pages (10:00-10:10): `_result.json` (every verifier's structured answer: what was reached, the figures compared, the defects), `<area>.notes.md`, `stored.sweep.csv` (every stored result opened), LEAD.md (the lead's decisions and the list "Not tonight") | verifiers driving a sandbox copy of the owner's data in a browser and reading the stored files themselves | section 4.16 |
| `final/recheck/` | the independent re-check of the last fix pass (10:48-11:01): `_result.json` (403 figures compared, 399 equal; 22 defects with where, what is true and the likely cause), `<area>.notes.md` | three new verifiers on the pushed tree fb9a3c5 over a fresh copy of the owner's data; the corrections that followed are in `corrections/w11-recheck-fixes.md`, the futures form in `corrections/w10-futures-form.md` | section 4.17 |
| `final/recheck2/` | the last check at noon (11:54-12:02): `_result.json` (two verifiers' structured answers), `w12pages.notes.md` (the ten corrections of commit 78ef996 read against the stored records: 110 statements and figures, 108 held), `w12fut.notes.md` (the futures form's three results recomputed from the stored bars without importing Strata: 90 of 90 figures equal); `final/e2e-last.log` is the whole browser-suite run on the tree with the two sentences changed afterwards | two new verifiers, each on its own copy of the owner's data with the final build | section 4.18 |
| `lab/` | RESEARCH_REPORT.md and LEADERBOARD.json, written by the research officer (not by this copy) | see lab/RESEARCH_REPORT.md | section 4.10 |
| `futures_data_sources.md` | where futures data can come from (written by another officer) | | section 2.14 / 4.9 |

## Research registry

The research laboratory's full registry (every idea tested, every run) is not in the repository: it is 266 MB. The plan is to
copy it into your data folder under `lab/` at installation, only if that folder does not exist (docs/V13_REPORT.md section 14 says
whether it was done). lab/RESEARCH_REPORT.md and lab/LEADERBOARD.json here are its summary.

## What is NOT here, and why

- Parquet files, databases, caches, cProfile dumps (`.prof`), built pages and screenshots: binary or bulky, and the scripts that
  made them are here. No screenshots were copied.
- Per-plan raw outputs of the recalculation (`strata_*.json`, `rec_*.json`, `mine_*.json`, `ref_*.json`: 138 files, 8.5 MB in
  all): every number in them is summarised in the two COMPARISON.md tables; re-running the scripts regenerates them. Also the
  `rerun/` subfolder of recompute-backtests (the 04:28 re-run; COMPARISON.md states it was identical).
- Three files over 400 KB: `review/futures/run_plans_out.json` (1.6 MB; summarised in audit/review/futures.REVIEW.md),
  `fixes/w3fxengine/runs.json` (0.7 MB; summarised in corrections/w3fxengine_ladder_hole_scan/harness/summary.out and
  scan_library.out), `verify_r1/journal_parsed.json` (0.45 MB; the users' answers as parsed, summarised in
  users/verification/VERIFICATION.md).
- `review/futures/env.sh` (an environment file: not read, not copied) and the scratch helpers `run.sh`.
- The users' step files (`t*.json`, `c*.json`) and their screenshots; the second audit's working files other than FINDINGS.json.
- No file was held back for containing an e-mail address, token, key or credential: the copy scanned every file for those and
  found none.
