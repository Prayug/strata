# C2: data layer fixes (data-time-*)

Started 2026-12-11 04:19 PST. Owner: backend/strata/data/**, collector/**, audit/**, core/calendar.py.
Sandbox: <scratch>/sandbox/c2data

(Per finding: reproduced?, root cause, change, test, effect on stored results. Filled in as I go.)

## data-time-1 (high): same result id for different data between a write and its commit. FIXED
- Reproduced: result_overwrite.py printed run 1 and run 2 with the same id 03c74059e3c0, one file left holding run 2.
  fingerprint.py case 3: toolkit fingerprint unchanged after write_daily while DIRTY present.
- Root cause: `Toolkit._fingerprint` (plan/toolkit.py:497) hashed the HEAD file's mtime/size; HEAD changes only on commit.
- Change (OUTSIDE OWNERSHIP, minimal): `backend/strata/plan/toolkit.py` `_fingerprint` now hashes
  `f"{sym}:{self.store.dataset_version(sym)};"` per symbol. dataset_version commits a DIRTY dataset first, so an
  uncommitted write changes the id; it is content-based. Measured on the sandbox clone: 8-17 ms for all 7 symbols.
  Made dataset_version itself complete (data-time-11, -12 below).
- After: result_overwrite.py gives 83ead4f71a0f / d4f97130735f, two files, run 1 still readable.
- Not done here (other owners): ResultStore.save still overwrites a same-id file (ai-bridge-5 owner edits save()).
  NOTE FOR THE LEAD: the result id (RS.plan_id(node, _mark(symbol))) does not include ENGINE_VERSION. After the version
  bump, re-running a stored plan on unchanged data produces the SAME id and ResultStore.save overwrites the record made
  under the older engine. If stored results of the older version must stay, ENGINE_VERSION must enter the id (e.g. in
  `_mark`) or save() must refuse to replace a record whose engine_version differs. I did not change this (not my file,
  not my finding).
- Effect on stored results: none of the stored figures change. Every plan result id computed from now on differs from
  the one the old fingerprint gave for the same plan and data (the fingerprint's form changed), so a re-run of an old
  plan creates a new record next to the old one instead of overwriting it. describe_data cache key changes the same way.
- Test: tests/test_v13_fix_c2_fingerprint.py (first two tests).

## data-time-11 (low): writes that change a dataset without marking it changed; corporate actions in no version. FIXED
- Reproduced: fingerprint.py case 2 (mark_sessions: version 4104c427ad4c0247 unchanged) and case 4 (split: unchanged).
- Changes, backend/strata/data/store.py: `mark_sessions` calls `_dirty(key)`; `write_contracts` calls `_dirty(key)`
  under the lock; `write_iv_history` writes under the lock and calls `_dirty(dataset)`; new `_corporate_actions_version`
  and `_symbol_version` fold a hash of reference/corporate_actions/<SYM>.parquet into the symbol version (only when that
  file exists, so a symbol without corporate actions keeps exactly the version earlier releases gave);
  `rebuild_manifest` and `manifest` use `_symbol_version`. backend/strata/data/derived.py: `derive_iv_history` writes
  through `store.write_iv_history` (atomic, marks dirty) instead of `out.write_parquet(p)`.
- After: fingerprint.py cases 2 and 4 print "changed".
- Effect on stored results: no figure changes. The symbol version (legacy engine cache key, catalog cache, research
  pipeline fingerprint) changes for symbols with a corporate-actions file: in the real store QQQ (2000-03-20 split), so
  its legacy cache entries miss once and are recomputed. SPY/IWM/VIX versions unchanged.
- Test: tests/test_v13_fix_c2_fingerprint.py (marking, contracts+iv, split, unchanged-version tests).

## data-time-12 (low): commit skipped re-hash on same size + same whole second. FIXED
- Reproduced: commit_same_second.py (fails on original code per the audit output; after fix prints "changed" twice).
- Change, store.py `commit`: an entry is reused only if `bytes` and `mtime_ns` (new field) match; entries keep `mtime`
  too. A manifest from an earlier release (no `mtime_ns`) is hashed once; if the content is the same, a manifest of the
  SAME version is written once (seq+1) so that later commits do not re-hash everything. Measured on the sandbox clone:
  first commit of all SPY datasets after the change 1.17 s, version unchanged (dc7002817e25c831), next 0.08 s.
- Effect on stored results: none (versions are content hashes; unchanged content keeps its version).
- Test: test_a_same_size_rewrite_within_the_same_second_is_versioned, test_a_manifest_from_before_nanosecond_times_...
- Before/after check: all 7 tests of the file fail on the HEAD code (git archive copy), 8/8 pass now.

## data-time-2 (medium): the collector never refreshes the VIX. FIXED (root cause); two consumer parts left
- Reproduced: vix_behind.py on the audit sandbox: collector runs 5-8 'done', SPY/QQQ/IWM daily to 2026-12-10, VIX (cboe)
  2026-11-27; run_once had no step for the volatility index.
- Root cause: collector/service.py run_once downloads Yahoo/Alpaca underlying and options only.
- Change, backend/strata/collector/service.py: new `refresh_vol_index(store, syms, last_done, rep)` called once per cycle
  after the symbol loop (after a cancellation check). For each configured symbol's vol_index (default VIX) that Cboe
  publishes AND that is already stored as a daily record, it ingests `cboe vix_daily` when the record ends before the last
  completed session; failures go to rep["errors"] (cycle status 'partial'); if the source still has not published the
  latest sessions, a note says the record's last day and how many sessions it is behind. Report key `vol_index`.
  An index that is not stored at all is not downloaded by the collector (first download stays the quick start's), so no
  existing collector test reaches a new host.
- Left (not my files, recorded for their owners): (a) engine/engine.py `vix` value (~line 297: `if ser.day_index(self.today)
  >= 0: return ser.price_at(...)` then falls back to the last close) and the modeled-chain volatility (~line 1476) should
  give no value when the last VIX row is older than the instrument's previous session; (b) catalog "behind" flag not added:
  the catalog is cached by dataset_version, and "behind" depends on today's date, so it would go stale in the cache;
  the collector's note is where it is said now.
- Effect on stored results: none changes. Future cycles extend the VIX record, so plan studies/backtests with a VIX
  condition run after a cycle evaluate the sessions after 2026-11-27 that were 'not evaluable'. No stored plan result
  has a VIX condition (auditor's affected_results.py).
- Test: tests/test_v13_fix_c2_collector_vix.py (5 tests: continued to the last session, behind note, not asked again when
  current, failure reported and record untouched, nothing downloaded when no VIX record). Existing collector tests:
  test_v7_collector.py, test_v5_market.py, test_v4_execution_data.py all pass.

## data-time-3 (medium): simulated events schedule applied to SPY/QQQ/IWM. FIXED
- Reproduced: synthetic_events.py on the sandbox: 63 events, all source 'synthetic'; SPY day table flags 62 sessions;
  event_premium('SPY') sample_size 62.
- Root cause: MarketStore.read_events returned every row of the one store-wide table; its readers never said which
  instrument they were about.
- Change: backend/strata/data/store.py `read_events(symbols=None)`: given instrument(s), rows with source 'synthetic' are
  kept only when every instrument is a sandbox one (`is_synthetic`); without instruments (the /api/data/events listing)
  all rows are returned with their source. Callers (OUTSIDE OWNERSHIP, one line each, exact replace):
  research/queries.py:111 `self.store.read_events(sym)`; research/study.py:86 `store.read_events(cfg.symbol)`;
  engine/engine.py:485 `self.store.read_events({s.symbol for s in self.strategies})`.
- After: SPY day table flags 0 sessions; event_premium('SPY') answers sample_size 0 with empty buckets (no figures from
  the simulated schedule). Not done: a refusal/explicit "no real calendar covers this period" message in event_premium
  and "unknown outside the calendar's span" (research code, not mine).
- Effect on stored results: legacy results only (plan language has no events). A legacy run of SPY/QQQ/IWM with an event
  condition or the event-premium query would now see no events at all: event-day counts drop to 0 (from 62 for SPY
  2016-2026). Stored legacy results are not rewritten; re-runs differ. DEMO* sandbox results unchanged.
- Test: tests/test_v13_fix_c2_events.py (4 tests; 3 fail on the HEAD code). Existing: test_v2_research.py,
  test_v3_data.py, test_engine_hand.py, test_v6_security.py pass.

## data-time-4 (medium): extended-hours minutes became the official close/daily record on import. FIXED
- Reproduced: import_fixture.py case A: daily 90/110/90/110 vol 960000, official close 110.0, read_best_bars 720 bars.
- Root cause: importers.import_file (underlying_minutes) wrote every row and derived the daily record from all minutes.
- Change, backend/strata/data/importers.py: new `_regular_session(df)` keeps bars starting in [open, close) of a calendar
  trading day (13:00 close on shortened days), counting the rest; new `_whole_sessions(m)` keeps the sessions the
  bars span (first bar <= open+15 min, last bar end >= close-15 min, the read_best_bars test); the daily record is
  derived only from those. Report gains `outside_session`, `sessions`, `sessions_without_daily_bar`, and a `note`.
  backend/strata/data/store.py read_best_bars (line 572): also `ts >= _open` (regular session only).
- After: daily 100/101/100/101 vol 390000; official close 101.0; read_best_bars 390 bars from 09:30.
- Checked on the sandbox clone: no stored bar of SPY/QQQ/IWM/VIX at any resolution starts before 09:30, so the
  read_best_bars filter changes nothing in the real store.
- Effect on stored results: none (no 'import' provider dataset in the real store).
- Not done: minutes_to_daily (store.py) itself is still unfiltered; it is used by read_daily's fallback when no daily
  record exists and by the synthetic generator (regular hours only). After this fix no writer puts out-of-hours bars in.

## data-time-5 (medium): a second option-quote file replaced the first, session marked complete. FIXED
- Reproduced: case B: after C then P file, 2 rows (P only), state complete rows 2.
- Change, importers.py option_quotes: each session is merged with the stored day of the same provider on
  (ts, expiration, strike, right), keep last; status and session_info from bulk.session_window (partial when intraday
  snapshots stop early), passed to write_option_day.
- After: 4 rows, C and P. Effect on stored results: none (no imported option quotes in the real store).

## data-time-6 (medium): micro/nanosecond epochs read as milliseconds; junk files; success reported. FIXED
- Reproduced: case C: rows 960 rejected 0, 960 files like -167428.parquet, read_minutes 0 bars.
- Change, importers.py `_ts`: numeric stamps (Int64/Int32/UInt64/Float64) go through bulk._to_ts (s/ms/us/ns by size);
  afterwards any stamp outside 1980-01-01..2099-12-31 refuses the whole file with a plain ValueError before anything
  is written.
- After: 390 regular-session bars, first 2024-03-11 13:30 UTC, one file 2024.parquet.
- Effect on stored results: none.
- Tests (4, 5, 6): tests/test_v13_fix_c2_import.py (9 tests; 7 fail on the HEAD code, the s and ms epoch cases pass on
  both as they should). Existing: test_data_research_opt.py, test_v6_import.py pass.

## data-time-10 (low): front IV wrong on 13:00 closes (expiry counted at 16:00). FIXED (code); stored series not recomputed
- Reproduced: iv_front_halfdays.py: front/30d 0.18-0.47 on the 11 shortened sessions; 2024-12-24 13:00 snapshot counts
  same-day contracts at 0.125 day and takes them as front.
- Change, backend/strata/data/derived.py: new `expiry_close(e)` = close of the expiration's session in UTC (13:00 New
  York on shortened sessions; the session before when the market is closed that date, as plan/prices._effective counts
  it). Used in `ensure_iv` (time to expiry for quotes without an iv, via a join of unique expirations) and in
  `derive_iv_history` (days to expiry for front / 30-day interpolation) instead of a fixed 16:00.
- Check on the sandbox clone (github_eod/SPY, the 11 half days and their neighbours removed from iv.parquet then
  derived again): atm_iv_front on the half days now comes from the next expiration (e.g. 2024-12-24 0.0255 -> 0.0637,
  2020-11-27 0.0689 -> 0.1027); atm_iv_30d unchanged on the half days; on the neighbouring sessions atm_iv_front
  unchanged and atm_iv_30d changes by at most 0.00012 (contracts expiring on a half day now end 3 hours earlier).
  The front/30d ratio on those days is now 0.46-0.95: the front point spans a weekend/holiday in calendar time.
- Effect on stored data/results: the stored derived/iv.parquet of github_eod/SPY keeps its old values on those 11 sessions
  (derive_iv_history is incremental and keeps derived dates) until it is derived again with full=True; I did not touch
  it (real data folder). Legacy research answers that read atm_iv_front / iv_front_prev around those days would change
  after a full re-derivation: front IV higher (about +0.005 to +0.05 vol points absolute) on the 11 days.
- Test: tests/test_v13_fix_c2_iv_halfdays.py (4 tests; 3 fail on the HEAD code, the full-session rule passes on both).

## data-time-13 (low): a provider's fragment of a session shadowed a whole session from another. FIXED
- Reproduced: provider_precedence.py: read_bars 30 bars from alpaca, study whole=False, read_best_bars 1 daily bar.
- Change, backend/strata/data/store.py `read_bars`: reads every provider's frame, then (only when more than one provider
  holds bars) new `_session_owners` picks per session: the highest-ranked provider whose bars span the session (first
  bar <= open+15 min, last bar end >= close-15 min, the read_best_bars test), else the one with most bars (rank on a
  tie). Sessions held by a single provider are not tested at all.
- After: read_bars 390 bars from yahoo; whole=True; read_best_bars 390 one-minute bars.
- Checked on the sandbox clone: read_bars output (with provider column) for SPY/QQQ/IWM/VIX at 1m/5m/60m hashed with the
  HEAD code and with the fix: identical for all 12 (same row counts and hashes), same time (0.07-0.11 s for 1m).
- Effect on stored results: none (identical reads of the real store).
- Test: tests/test_v13_fix_c2_provider_precedence.py (4 tests; 2 fail on the HEAD code, the 2 unchanged rules pass on both).

## data-time-14 (low): retention clean-up removed no 1-minute bars and left the option index listing removed sessions. FIXED
- Reproduced: cleanup_fixture.py: 1 file removed (option day), 390 one-minute bars kept, index still lists the pair,
  integrity() reports 'the index lists 1 contracts with trades but no bars are stored'.
- Root cause: collector/service.py cleanup parsed a date from each file name (yearly files never match) and unlinked
  option day files without touching index.parquet / sessions.json.
- Change: new `MarketStore.remove_sessions_before(key, cut, dry_run)` (backend/strata/data/store.py, before
  option_bar_index), under the write lock: underlying yearly files lose their rows dated before `cut` (rewritten
  atomically, removed when empty); option day files are removed together with their index.parquet rows and their
  sessions.json entries; removed sessions leave sessions.json in both cases; the dataset is marked DIRTY. A dry run
  changes nothing and estimates bytes. collector/service.py `cleanup` now calls it per eligible dataset (same eligibility:
  yahoo / yahoo_options only; policy off by default and off in the user's configuration).
- After: 0 one-minute bars of 2024-03-11, no index rows, integrity clean.
- Effect on stored results: none (clean-up disabled in the user's configuration; nothing runs it on the real store).
- Test: tests/test_v13_fix_c2_cleanup.py (4 tests; 3 fail on the HEAD code). Existing: test_v4_execution_data.py
  (cleanup dry run), test_v7_collector.py, test_v5_market.py pass.

## Summary
- All 11 findings reproduced (scripts of the auditor, run by me) and fixed; none judged not-a-defect.
- Edits outside my ownership (minimal, exact one-line replacements, re-read just before):
  - backend/strata/plan/toolkit.py `_fingerprint` body (data-time-1).
  - backend/strata/research/queries.py:111, backend/strata/research/study.py:86, backend/strata/engine/engine.py:485:
    pass the instrument(s) to `read_events` (data-time-3).
- Left for other owners (not edited):
  - data-time-2 consumer part, engine/engine.py (backtest-engine owner): the legacy `vix` value (~lines 303-306:
    `i = ser.prev_day_index(self.today); return float(ser.d_c[i]) if i >= 0 else nan`) and the modeled-chain volatility
    (~line 1491, `float(vser.d_c[pi])`) fall back to the last VIX row of ANY age. Suggested: fall back only when that row is
    dated on or after the instrument's previous session (`s.days[s.prev_day_index(self.today)]`), else nan / no model vol.
  - The plan result id has no ENGINE_VERSION in it: after the lead's version bump a re-run of an old plan on unchanged data
    gets the old id and ResultStore.save overwrites the record made under the older engine (see data-time-1 notes).
  - event_premium should say plainly that no real events calendar covers the period instead of answering with 0 sessions.
- Tests added: tests/test_v13_fix_c2_fingerprint.py (8), _collector_vix.py (5), _events.py (4), _import.py (9),
  _iv_halfdays.py (4), _provider_precedence.py (4), _cleanup.py (4) = 38 tests, all pass; each file run against a
  `git archive HEAD` copy of the code: the behaviour tests fail there (the ones that pin unchanged rules pass on both).
  No existing test had to be changed.
- Final run: `cd backend && .venv/bin/python -m pytest -p no:warnings -q -o addopts="" tests/test_v13_fix_c2_*.py
  tests/test_v3_data.py tests/test_v4_execution_data.py tests/test_v6_import.py tests/test_data_research_opt.py
  tests/test_v6_bars.py tests/test_v6_audit.py tests/test_v6_alpaca.py tests/test_v7_collector.py tests/test_v5_market.py
  tests/test_v11_toolkit.py tests/test_v11_plan_api.py tests/test_v2_research.py tests/test_engine_hand.py
  tests/test_v11_edges.py tests/test_core.py tests/test_reproducibility.py` -> 655 passed in 50.77s.
- ENGINE_VERSION not changed; no stored result or real data file touched (sandbox: scratchpad/sandbox/c2data).
