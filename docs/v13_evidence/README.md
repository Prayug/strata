# V13 evidence

Start with docs/V13_REPORT.md: the report to the owner (what was built, what was corrected, what remains broken or unverified,
speed before and after, the simulated users, the recalculation, the research programme, futures, what needs a decision). It
names the file here behind each figure a reader might doubt; docs/V13_AUDIT.md lists every defect with its correction, its test
and its effect on stored results. Everything here is a measurement or a simulation on recorded history; fixtures that are
synthetic say so in their own text.

This folder keeps the proof behind docs/V13_REPORT.md and docs/V13_AUDIT.md. The proof was made in a session scratch folder that is deleted when the
session's temporary space is cleared, so the text of it was copied here on 2026-12-11 (06:35-06:45 PST).

Conventions in every copied file: `<repo>` stands for the repository folder, `<scratch>` for the session scratch folder
(`$S` and `scratchpad/` inside the texts mean the same folder), and `~/` for a home folder. Nothing else in the files was changed. Scripts
were copied as they ran: they refer to sandboxes (`<scratch>/sandbox/<name>`, copy-on-write clones of the market store) that
are not kept, so to re-run one, make a sandbox of your own and point the script at it (never at your real data folder).

`MANIFEST.json` lists every file copied (with its size) and every file left out (with its size and why). `archive.py` is
the script that made this copy; re-running it against a scratch folder refreshes the copy, including later engineers' accounts.

## What each folder holds

| Folder | Holds | How it was produced | Supports in docs/V13_AUDIT.md |
|---|---|---|---|
| `recalculation/studies/` | COMPARISON.md (question-by-question table, 26 study plans), FINDINGS.json, the reference scripts `mine*.py` (pandas on raw Parquet, no import of strata, written before any plan ran), `run_strata*.py`, `compare.py`, `stats_check.py`, `holes.py`, `inv*.py` and their `.txt` outputs | `python mine.py` and `run_strata.py` on a sandbox, then `compare.py` and `stats_check.py` | section 3 (studies), 2.5 |
| `recalculation/backtests/` | COMPARISON.md (9 backtests), FINDINGS.json, `ref.py`, `ref_extra.py`, `ref9.py` (polars on raw Parquet, from the stated conventions of docs/PLAN_BACKTEST.md), `run_strata.py`, `compare.py`, `compare78.py`, `mfe_check.py`, `dd_plan4.py`, logs | the scripts on a sandbox; results in `compare*.log` | section 3 (backtests), 2.10, 2.11 |
| `audit/first_audit_all_findings.json` | the first audit's 82 findings | merged from the seven auditors' journals | section 4 (the inventory), rows of the first audit |
| `audit/second_audit/` | the five FINDINGS.json of the second audit: macos-app, frontend, recompute-studies, recompute-backtests, saved-results | one auditor per area | section 4 (rows recompute-*, Mac application, pages, result store) |
| `audit/review/` | `_review_result.json` and the four REVIEW.md of the adversarial review (engine, futures, lab-account, statistics); the reviewers' reproduction scripts and outputs for engine (`r1`..`r14`, including the ladder-hole finding E1), futures and lab-account | each reviewer's scripts on its own sandbox | sections 2.3, 2.14, 4.9-4.11, E1-E5 and S1-S8 rows |
| `corrections/` | the engineers' accounts present when the copy was made (06:45): `A-` to `E-` (first audit), every `w2-` and `w3-`, and `w4-INT-A`, `w4-INT-B`, `w4-account`, `w4-backtestpage`, `w4-shell`, `w4-tools13`; plus `INSTALL_PROCEDURE.md` and `PENDING_LOCKED.md`. The later accounts (the other `w4-`, every `w5-` including `w5-ENG-exits.md`, and `w6-`) are added by re-running `archive.py` | written by each engineer at the end of the work | the "corrected" column of section 4; section 6 (`PENDING_LOCKED.md` is here); section 4.13 |
| `corrections/w3fxengine_ladder_hole_scan/` | `scan_library.py` and `scan_library.out` (which stored backtests hold a trade on a strike-ladder hole: 21 records, each with a trade on 2025-03-31 at 09:35; the 2025-04-10 case appears in the harness comparison), the before/after reproductions `r*_before.out` / `r*_after.out`, the test runs, and `harness/` (differential run of the engine before and after: `diff.py`, `summarize.py`, `summary.out`, `compare.log`) | `scan_library.py` on a library snapshot; harness `diff.py` then `summarize.py` | section 2.3 (the 21 records) |
| `statistics/review_and_fix3/` | the calibration harnesses and tables of the statistics corrections: `fix3_calibration.py` (300 SYNTHETIC histories per tree, `fix3_before.out` / `fix3_after.out`), `fix3_calib_s8.py` (4,000 SYNTHETIC histories, small counts), the reviewer's generators `sim_blocks.py`, `sim_trades.py`, and the real-data checks (`*_real*.out`, `horizon_gaps`, `insight_sentence`, `opt_and_se`) | see corrections/w3-FX-stats.md, which names each script and output | sections 2.1, 2.2, 2.9, rows S1-S8 |
| `statistics/fix3_library_scan/` | `scan_library.py`, `old.txt`, `new.txt`: the horizon of every stored study, old against new | on a library snapshot | section 2.2 (which stored studies move) |
| `statistics/first_audit_statistics/` | the first statistics auditor's checks (`calibration_robust`, `overlap_significance`, `metrics_by_hand`, stored-result scans) | `run.sh` in the scratch folder ran them | rows statistics-1 to -14 |
| `performance/` | PROFILE.md (measured before any speed work), `table.md`, the measure logs (`measure*.log`, `bench.log`), raw numbers (`raw*.json`), the identity comparisons `cmp1.log`, `cmp2.log`, `cmp3.log`, `cmp_plain.log` (engine before and after the speed work, same trades and figures), `diff.py`, `measure.py`, `report.py`, `w2_table.py`, cProfile summaries (`*_tottime.txt`) | `measure.py [section ...]` then `report.py --merge`; `diff.py` for the comparisons. The engineer's account of the speed work is corrections/w2-PERF-engine.md (not duplicated here) | the performance rows of section 4 and the "same results" claim of the speed work |
| `users/` | TRIAGE.md (ranked issues and the lead's decisions), ALL_ISSUES.md (350 issues), `personas/<name>.notes.md` (ten simulated users of the first round; their step files and screenshots are not kept) | each simulated user drove a sandbox copy of the app and wrote notes; triage by the lead | section 4.13 (ids `users-r1-*`) |
| `users/verification/` | VERIFICATION.md (independent re-computation of the answers the users were given), `vlib.py`, `v_*.py` and their `.out`, `extract.py`, the plans and rules used, `tonight_*.json` | each `v_*.py` with the repository's interpreter on raw Parquet, no import of strata | section 4.13 (ids `verify-r1-*`); docs/V13_REPORT.md section 6 |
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
