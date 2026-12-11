# C1 study-engine fixes (started 04:19 PST)

## study-engine-1 (high): baseline includes sessions with an unknown condition
- Reproduced: fixture_h1_baseline.py printed BASELINE 4 of 6 = 66.7%, count 2 of 6 = 33.3%, agree True (expected 2 of 4).
  Not deliberate: section 6 says the baseline is meant to compare "with the sessions that have them, not with the decades
  before", and the headline says "can be checked", which is false for a session where one condition is false and another unknown.
- Root cause: "not evaluable" was "no condition false and some unknown" (study.py select, recheck.py _choose), so a
  session with one condition false and another unknown was in the baseline, the count's denominator and "other sessions".
- Fix: a session is evaluable when it is selected or every condition, at any depth of all/any/not/on_day, is known.
  study.py: new Evaluator.known() (before _cond) and select() uses `ne = per & ~sel & ~known`; recheck.py: new
  Interpreter.known() (before _compare) and _choose() uses it, written separately from the session-by-session truth.
  docs/PLAN_CALCULATION.md section 6 rewritten (says "before V13 such sessions were evaluable").
- After: fixture prints baseline 2 of 4 = 50.0%, count 2 of 4, headline "2 of the 4 sessions ... can be checked", agree True.
- Test: tests/test_v13_fix_c1_baseline.py (5 tests; the first three fail on the old code: they are the fixture's 4-of-6).
  Corrected an existing test that pinned the old rule: tests/test_v11_recheck.py::test_condition_counts_cumulative_and_not_evaluable
  (last assertion: [UP, fri] now has session 0 not evaluable).
- Stored results: studies whose where mixes a condition known on the whole period with one that is not (or one inside
  all/any) change: not_evaluable rises, frequency/statistics baseline n and %, count.evaluable and count.percent (percent
  rises), against_other_sessions. Selected sessions and their own k of n do not change. The auditor's scan found 0 of
  the 13 saved studies affected. Backtests: only the reported entries.not_evaluable count can rise; trades unchanged.

## study-engine-2 (medium): impossible daily volume rows enter `volume`
- Reproduced: h24b_bad_daily_volume.py lists IWM 2019-07-30 (1,200 vs 19.5M in bars), 6 IWM 2008 rows, SPY 1994-09-30 and
  1995-07-03; h24_volume_range.py printed IWM share-by-10:00 mean 115.20% (both calculations agree).
- Root cause: `volume` is the daily record's row as stored, never tested (study.py Tables.__init__, recheck.py _read_sessions).
- Fix (definition, both calculators, written independently): a daily volume has no value when 20 * volume < median of the
  volumes of sessions i-10..i+10 that exist and have one (own included). study.py: `_sound_volume()` (numpy sliding window,
  nanmedian) applied to `d_vol`; recheck.py `_read_sessions` (plain Python, statistics.median). Section 3 `volume` row of
  docs/PLAN_CALCULATION.md states the rule and that daily volume counts prints outside the bars (10-15% larger than
  volume_between open..close).
- After: h24_volume_range.py prints IWM share by 10:00 mean 12.73% (max ratio 1.023), agree True.
- Not done: a per-result note when a plan divides volume_between by volume (that is result.py, not mine); the
  definitional 10-15% feed difference is now stated in the definition.
- Test: tests/test_v13_fix_c1_volume.py (2 tests; both fail on the old code: the 1,200 and 49,000 rows had values).
- Stored results: any study reading `volume` (directly, in rolling/math) on those 9 sessions or windows containing them:
  those sessions now have no value (fewer n, higher means/mins). Auditor: no saved plan uses volume.

## study-engine-4 (medium): trading-day-of-month fields counted over stored rows
- Reproduced: h_calendar_edges.py: 408 SPY month-ends including 2026-12-10; 1993-01-29 "trading day 1"; Dec 2026 left 7..0.
- Root cause: study.py Tables.__init__ (int_range over (yr, mo)) and recheck.py _read_sessions (Counter over D) counted D.
- Fix: both count the exchange month from strata.core.calendar. study.py: one `cal.trading_days(month)` list per stored
  month, a date -> (place, left) map; recheck.py: walks each session's month day by day with `cal.is_trading_day`. A row
  whose date is not a calendar trading day has no value (recheck `_calendar` returns None). Section 3 calendar row and
  the schema.Calendar docstring updated.
- After: 407 SPY month-ends (latest 2026-11-30), first-of-month earliest 1993-02-01, Dec 2026 left 21..14, 33 in 2026; agree True.
- Test: tests/test_v13_fix_c1_calendar.py (2 tests; fail on the old code: 2024-01-17 was day 1, 2024-02-14 had 0 left).
  Corrected two tests that pinned the old rule (values worked by hand from the holiday calendar, in comments):
  tests/test_v11_study.py::test_calendar_values_and_vix, tests/test_v11_recheck.py::test_calendar_values.
- Stored results: studies using trading_day_of_month / trading_days_left_in_month: the first stored month and the month in
  progress at the time of the run change (fewer wrong selections). Auditor: no saved plan uses these fields.
- (s-e-1 and s-e-4) also corrected tests/test_v11_edges.py, which pinned both old rules:
  test_s3_calendar_fields_count_sessions_in_D renamed test_s3_calendar_fields_count_the_exchange_month (hand values
  from the September/October 2024 calendar), test_s6_condition_counts_and_not_evaluable and test_s6_count (D0, with C1
  unknown and C2 false, is now not evaluable: count 1 of 3).

## study-engine-5 (low): zone "GMT" read as Europe/London
- Reproduced: h_gmt_alias.py: At(zone='GMT').zone -> Europe/London; SPY 2025-07-15 "14:30 GMT" 627.51 (the open) vs UTC 625.48.
- Root cause: schema.py ZONES "gmt": "Europe/London".
- Fix: schema.py ZONES "gmt" -> "UTC" (comment says why); "london", "uk", "bst" stay Europe/London.
  After: 625.48 both, 0.000% mean difference over 144 summer sessions, agree True.
  Not changed: "est"/"mst"/"aest" colloquial aliases (EST -> New York with DST is what people mean; not reproduced as a defect).
- Test: tests/test_v13_fix_c1_zone.py (4 tests; fail on the old code).
- Stored results: a plan with zone GMT between late March and late October changes its time by one hour. Auditor: none saved.

## data-time-7 (medium): open/high/low from two records with different contents
- Reproduced: gapfill_two_definitions.py A: 636 of 1,278 (49.8%); B (no minute bars): 666 of 1,271 (52.4%); both confirmed.
- Root cause: study.py s_open/s_high/s_low (and recheck the same) take whole-session minute bars, else the daily record;
  the two feeds hold different prints. Nothing in the result said so.
- What changed (disclosure, NOT a change of calculation): render.py conventions() adds, for a study that reads open/high/
  low (SessionValue, price at the open, whole-session highest/lowest/touches; helper `_reads_session_range`), a sentence
  that the two records differ, in which direction, that a figure over both mixes them, and that starting the period on
  the first session with bars keeps to one definition.
- Why not more: answering on minute sessions only, or splitting by record, would drop or restructure every pre-2016 gap
  / range study (a product decision for the lead); the daily extremes before 2016 have no second source to correct from.
  Still open: the bar-audit check that lists daily extremes not found in the bars and equal to the previous close
  (audit/bars.py, not mine).
- Test: tests/test_v13_fix_c1_disclosures.py (first and third tests).
- Stored results: only the stored `conventions` text of a study would differ if recalculated; no figure changes.

## study-engine-3 + data-time-15 (low): ex-dividend sessions counted as gaps, not identified
- Reproduced (sandbox, result.run_study): SPY 2016+ gap between -0.6% and -0.3%: 160 of 290; 14 of the 290 are
  ex-dividend dates (the auditor's figure).
- Root cause: prices are not dividend-adjusted (by design, stated once in general terms) and no result names the
  ex-dividend sessions, though reference/corporate_actions holds them.
- Fix (prices unchanged, both calculations unchanged, as the suggested fix allows):
  render.py conventions(): a sentence for a study reading a price of another session (`_reads_across_sessions`:
  SessionValue/Price/Extreme with day != 0, period_close) that a gap or change spanning an ex-dividend date includes
  the drop. render.py `ex_dividend_note(plan, selected, store)`: "N of the M selected sessions are ex-dividend dates of
  SYM ..." from store.read_corporate_actions, only when N > 0. Called from result.py `_run_one` (EDIT OUTSIDE MY
  OWNERSHIP, one line: `out["notes"] = notes(plan, a) + render.ex_dividend_note(plan, a.get("selected") or [], store)`).
  On the sandbox: "14 of the 290 selected sessions are ex-dividend dates of SPY: ...".
- Not done: the count over the baseline sessions (the calculators' output does not list evaluable dates), and an option
  of `change` net of the dividend (a definition change for both calculators).
- Test: tests/test_v13_fix_c1_disclosures.py (5 tests in all; the note and sentences did not exist before).
- Stored results: notes/conventions text only; no figure changes.

## study-engine-6 (low): sessions served from Yahoo's minute bars carry inflated volumes
- Reproduced: h_yahoo_only_minutes.py (Yahoo-only clone) QQQ 2026-12-09 vwap_close 651.7607 vs 649.9647, vol to 10:00
  6,196,115 vs 4,219,486; 2026-11-10 likewise; agree True.
- Root cause: both calculators use any whole session's bar volumes as they are (store.read_bars picks the provider).
- Fix (both calculators, definition section 3): a whole session's bar volumes are not used when they sum to more than
  1.5 x the daily `volume` (unchecked when `volume` has no value): `vwap` and `volume_between` have no value there.
  study.py: Tables.vol_ok (after `whole`), used by _vwap and the WindowVolume branch; constant BAR_VOLUME_MAX.
  recheck.py: Session.bar_volumes_usable set in _attach_bars (math.fsum of the bars), checked in _vwap/_volume_between.
  On the real-store clone no Alpaca session is affected (SPY 2750/2750, QQQ 2751/2751, IWM 2750/2750 usable; Alpaca's
  max ratio is 1.028). On the Yahoo-only clone vol and vwap are now None on those sessions.
- Not done: the bad-print window high (679.35) from Yahoo's bars; a note naming the provider (needs store/result changes).
- Test: tests/test_v13_fix_c1_volume.py::test_bars_whose_volumes_far_exceed_the_daily_volume_give_no_vwap_or_window_volume
  (fails on the old code). Adjusted two vwap fixtures whose synthetic daily volume (1e6) was below their own bars' sum,
  which the new rule rightly rejects: tests/test_v11_study.py::_vwap_store (daily volume 1e30; its weights pass 2**64)
  and tests/test_v11_recheck.py::_vwap_store (1e9). The expected VWAPs are unchanged.
- Stored results: none on today's store (every stored session is Alpaca's and passes). A result calculated where Yahoo's
  bars were served would lose those sessions' vwap/volume_between values.

## data-time-9 (low): one off-market minute print sets IWM's 2018-04-02 high — NOT FIXED
- Reproduced: bad_prints.py: IWM 2018-04-02 09:45 bar high 158.78 (neighbours ~151.6), daily high 152.07; study engine
  session high 158.78; the bar audit names nothing on that date. The engine-side fix was tried and reverted:
- Tried: drop, in both calculators, a bar more than 0.5% beyond the session's daily high/low. Reverted: it breaks the
  definition's deliberate independence of minute-bar extremes from the daily record (tests/test_v11_edges.py::
  test_d_previous_low_from_the_same_source_as_the_own_low and test_s6_path_relative_to_and_sessions_left_out pin bars
  0.7% beyond the daily range; the vwap tie test has a daily range unrelated to its bars), the threshold is arbitrary,
  and data-time-7 shows the daily record is not the more trustworthy source.
- Right fix: the opposite check in audit/bars.py (bar high above the daily high / bar low below the daily low by more
  than ~0.5%), reported by the bar audit, then a decision on excluding listed bars by date (not mine: audit/bars.py).
- Stored results: none (no stored IWM study reads that session's high).

## Verification against the pre-fix code
- Copied backend/strata + tests to the scratchpad, replaced plan/{study,recheck,schema,render,result}.py with
  `git show HEAD:` versions, ran the five new test files: 16 failed (every test that pins a fix), the 4 that pin
  unchanged behaviour passed. Copy deleted afterwards.

## Tests run (final), all passing
cd backend && .venv/bin/python -m pytest -p no:warnings -q tests/test_v11_study.py tests/test_v11_recheck.py
  tests/test_v11_agree.py tests/test_v11_fuzz.py tests/test_v11_edges.py tests/test_v13_fix_c1_baseline.py
  tests/test_v13_fix_c1_calendar.py tests/test_v13_fix_c1_zone.py tests/test_v13_fix_c1_volume.py
  tests/test_v13_fix_c1_disclosures.py
plus (after the result.py/render.py edits) tests/test_v11_audit_leftovers.py test_v11_backtest.py test_v11_guide.py
  test_v11_heldout_tool.py test_v11_plan_api.py test_v11_posteval_*.py (capped_readers, capped_study, plan, tail,
  withheld) test_v11_toolkit.py test_v11_toolkit_backtest.py test_v12_plan_execution.py test_v12_tools.py
  test_v11_render.py test_v11_v10_audit_plans.py test_v12_library.py test_v11_mcp.py test_v12_claude_code.py
  test_v11_plan_cli.py test_v11_toolagent.py test_v4_stats.py test_v13_fix_e_toolkit.py test_v13_fix_c2_fingerprint.py
  (all passed). Not run: test_v11_regression.py and test_v11_audit_levels.py (they read the real data folder).

## Edits outside my ownership
- backend/strata/plan/result.py `_run_one`, one line: notes(plan, a) + render.ex_dividend_note(plan, selected, store).
- Tests corrected (they pinned the old rules): tests/test_v11_recheck.py, tests/test_v11_study.py, tests/test_v11_edges.py.
