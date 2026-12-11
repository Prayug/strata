# Review 2, key `results`: result identity, reuse, staleness, tool wiring (frozen code at cb69adb)

Reviewer ran everything below against <scratch>/code_c2 (read-only), real market data only
through the sandbox `sandbox/review2-results` (made with `--with-library`: 41 plan records, 152 older runs). Scripts and their printed
output are beside this file (`<name>.py` / `<name>.out`). Synthetic inputs are labelled so in each script. Time used: 07:42-08:00 PST.

## Findings (reproduced unless marked)

### R2-1 (high, reproduced) A record calculated on data that changed during the run is filed under the NEW data and reused for it
- Where: backend/strata/plan/toolkit.py:1158-1160 (`_run`: `after = self._identity(node); if after != key: key, rid = after, RS.plan_id(node, after)`),
  new since the first review (commit 36ac6f2).
- Why wrong: the worker read the data as it was before the write; the record is then given the identity of the data as it is after
  the write, and `_reusable` accepts it. The next identical question on the corrected data gets the old figures "without
  calculating it again". A re-download that corrects a closed session, or sessions appended to an open period during a long run,
  is exactly this case.
- Reproduction: `midrun_write.py` (real SPY daily data in the sandbox; the write is simulated by making `dataset_version("SPY")`
  change after the runner returns). Printed: first ask `9d17d06145fa` calculated, record `data_fingerprint b69815d66ff2fcb3` =
  the post-write identity; second ask on the corrected data: same id, "returned without calculating: True".
- Fix: when `after != key`, do not file the record as a reusable calculation of either identity. Simplest: run again once on the
  new data (loop until `_identity` is unchanged across a run, at most 2 tries), or store it under `_nth_id(node, key + "|data
  changed during the run", n)` with a field `data_changed_during_run: true` and make `_reusable` refuse records carrying it. Filing
  under the identity it STARTED from would also be safe (that identity can no longer be asked for), which is the opposite of the
  current comment.
- Changes stored results: records made while data was being written can have wrong figures and are being reused; they cannot be
  told apart afterwards (the record holds only the post-write fingerprint). `STRATA_NO_RESULT_CACHE=1` sidesteps it.

### R2-2 (high, mechanism reproduced; end-to-end path suspected) The code fingerprint on a result can name code that did not calculate it
- Where: backend/strata/plan/toolkit.py:342-368 (`code_fingerprint` is worked out lazily, from the files ON DISK, the first time it is
  asked for); backend/strata/plan/worker.py:112-141 (`_serve`: the plan pool's workers, spawned when first needed and again after
  one is killed, never run `strata.desktop.code_check`, unlike api/jobs.py:29 and mcp_server.py:386); toolkit.py:1175-1176
  (`_run_futures` asks for the fingerprint AFTER the run); toolkit.py:1472, 1556 (`get_rows`/`get_bars` spawn a pool worker without
  computing the fingerprint).
- Why wrong: the owner's app runs from the working tree that is edited while it runs. (a) A process that imported code A and first
  asks for the fingerprint after the files became B labels its results "code B". (b) A pool worker spawned after an edit (the
  second slot, or a respawn after a kill) calculates with B while the server labels results A. Case (a) with a worker spawned
  before the edit (by get_bars/get_rows, or a futures run whose fingerprint is taken after the run) gives records computed by A and
  labelled B; after a restart on B, `_reusable` (and `_store` for futures, which returns the stored record in place of the new
  calculation) hands back A's figures as B's. Two identical asks in one session can also be computed by different code (two
  workers) and the first stored wins.
- Reproduction: `lazy_fp.py` on a scratch copy of the tree (`cc/`). Printed: loaded module has the B edit: False; the fingerprint
  this process puts on its results `79b83f311863edb6` = a fresh process on B; a fresh process on A gives `66649a8e6864efff`.
  "results computed by A are labelled B: True". The full server+pool+edit sequence was not run (suspected).
- Fix: compute the toolkit fingerprint once at import of strata.plan.toolkit (or take it from `STRATA_ENGINE_CODE` when set, which
  desktop_api sets at server start), never lazily; have the pool worker run `desktop.code_check()` before each job (or at spawn)
  and refuse with CODE_CHANGED as jobs.py does; send the server's fingerprint with each job and have the worker refuse when its own
  differs; in `_run_futures` read the fingerprint before the run.

### R2-3 (medium, reproduced) Older records (engine before 7.2.3) word every stop and target as "on time"
- Where: backend/strata/plan/insight.py:238-251 (`exit_words`), 362-405 (`exit_detail`: note "Closed when the plan's stop fired, ..."),
  and plan/affected.py FIXES (no entry for users r1 A2).
- Why wrong: before 7.2.3 the engine also held a price exit while a leg was stale (fixes/w5-ENG-exits.md section 2: "While a leg is
  stale the price rules are still not carried out"); it just did not record the minute the level was reached. `late_exit` rightly
  returns None for such records ("nothing is guessed"), but `exit_words` then falls through to `exit_kind`, which is "on_time", so a
  row reads "stop, on time" and the drawer says the stop "fired" at the fill minute. In the 7.2.3 run quoted in w6-backend, 10 of
  148 targets/stops were late, so a share of older rows say something the record does not support. The staleness notice for a 7.2.2
  record without slippage is only the version sentence, so nothing on the page says late exits are unknown.
- Reproduction: `old_stop_words.py` (SYNTHETIC 7.2.2 stop trade). Printed: `exit_words: stop, on time`; `exit_detail` label "on time",
  note "Closed when the plan's stop fired, 14:13, at a trade recorded in that minute."; stale reasons: only "It was calculated by
  engine 7.2.2; the current engine is 7.2.3."
- Fix: in `exit_words`/`exit_detail`, when the trade's exit_reason is a price rule (RULE_EXITS) and the trade has no `price_exit`
  (record before 7.2.3), say "stop, carried out 14:13 (whether its level was reached earlier is not recorded before engine 7.2.3)"
  and label it "time reached not recorded", never "on time"; add an affected.py entry ("users-r1-A2", "7.2.3", backtest, test: any
  trade with a price-rule exit_reason and no price_exit -> None) so the stale notice says it may have late exits.

### R2-4 (medium, reproduced) An end-of-day backtest is accused of missing hundreds of sessions that are not its price source
- Where: backend/strata/plan/affected.py:498-502 (`sessions_after`: for every backtest it counts `option_days(obs="trade")`, the
  intraday trade sessions, after `period.tested.end`).
- Why wrong: a backtest on end-of-day quotes (or modeled prices) is tested to the end of ITS source. On this store the EOD quotes end
  2025-12-12 and the intraday trades 2026-12-10, so a current-engine EOD backtest over an open period, tested to the last EOD quote,
  is told 249 sessions were stored after it, though running it again gives the same period: a fine record is accused.
- Reproduction: `eod_after.py` (real sandbox store, SYNTHETIC record). Printed: `end_of_day ... last 2025-12-12`, `intraday ... last
  2026-12-10`, and `stale = {'engine': '7.2.3', ..., 'reasons': ['Its period has no end date, and 249 sessions were stored after its
  last one (2025-12-12).']}`.
- Fix: count the sessions of the dataset the record was tested on (the record's coverage `dataset` / mode: `option_sessions(store,
  sym, mode)` for intraday or end_of_day; daily or minute bars for modeled), not always the intraday trades.

### R2-5 (low-medium, reproduced) Older futures records: a trade cut by an evening end of data is left as "closed at flat_at"
- Where: backend/strata/futures/web.py:414-417 (`_cut_by_data_end`: `due = end.astimezone(z).replace(hour=hh, minute=mm)`, the flat
  time on the calendar day of the LAST EXIT, not the first flat time after the entry).
- Why wrong: a position entered 18:05 New York with flat_at 09:30 is due the next morning. If the stored bars ended at 23:30 the same
  evening, `due` becomes 09:30 of that evening's day (before `end`), the difference is negative and the trade keeps "flat_at"; the
  notice on older futures records misses it, which is the users' r1 complaint in another hour.
- Reproduction: `fut_cut.py` (SYNTHETIC). Printed: (a) data ends 07:05 -> `{1}` (marked, right); (b) data ends 23:30 -> `set()`
  (expected `{2}`).
- Fix: `due` = the first instant at or after the trade's `entry_time` whose clock in zone z is flat_at (advance one day when the
  same-day time is not after the entry).

### R2-6 (low-medium, reproduced) The assistant sees spent holdout figures, while its tool says the holdout is not available to it
- Where: backend/strata/lab/tools.py:100-105 (`_headline`: `holdout_mean_bp`), 146 (ASSISTANT_ROW), 176 (`finding_brief`: `holdout`);
  plan/toolkit.py `lab` tool description "the holdout is not available to you".
- Why wrong: no path to SPEND a holdout was found (LAB_ACTIONS has no spend; `spend_holdout` is reached only from lab_api with a
  confirm token). But once the user spends one, the assistant gets its figures in `lab findings` and `lab finding` and can then
  start a new investigation shaped by them; a later candidate's holdout (spent by the user, once per candidate) is then no longer
  out of sample. The tool's own words promise otherwise.
- Reproduction: `lab_holdout.py` (SYNTHETIC finding with a spent holdout, separate scratch data folder `labdata/`). Printed:
  `lab finding -> holdout: {'id': 'e3', 'trades': 40, 'mean_bp': -7.25, ...} | status: spent`; list row `holdout_mean_bp: -7.25`.
- Fix: decide the rule and make the words and the code agree. If the holdout must stay unseen by the assistant: drop
  `holdout_mean_bp` from ASSISTANT_ROW and `holdout` from `finding_brief` (keep `holdout_status`). If seeing a spent holdout is
  allowed: change the description to "a holdout the user has spent is shown; you cannot spend one", and have `lab start` record in
  the registry that the program's holdout figures were visible when the investigation began.

### R2-7 (low, reproduced) "Change and run again" stores any 12-hex id as the source, existing or not
- Where: backend/strata/api/plan_api.py:131-136 (`run_again_from` matched only against RESULT_ID), `_run_from`.
- Why wrong: the new record's origin names a record that may not exist (or an unrelated one, e.g. a futures result); each page then
  links to it. Records are never rewritten, so a wrong link is permanent.
- Reproduction: `lineage_page.py`. Printed: `(1) new 931e54d38ae8 stored run_again_from: abcdefabcdef | that record exists: False`.
  Also printed: running an unchanged plan again from its own id stores a second identical record (`edbc41a4c690`): by design
  ("always calculates"), noted only because the page then shows two equal results as a lineage.
- Fix: before `_run_from`, check `(results_dir / f"{source}.json").is_file()` (and that it is a plan record of the same kind); otherwise
  run without the link and say so.

### R2-8 (low, reproduced) The Account page address can reopen a different size than the one answered
- Where: backend/strata/account/tools.py:130 (`&size={size:g}`).
- Why wrong: `:g` keeps 6 significant digits: size 1.2345678 gives `size=1.23457`, 0.3333333 gives `0.333333`; the page then computes a
  different (if close) question than the answer quoted. Large sizes print as `2.5e+06`.
- Reproduction: `lineage_page.py` part (2), printed as above.
- Fix: `repr(float(size))` (or `format(size, ".17g")`), or round `size` to the precision the tool accepts before computing and use
  the same value in the address.

### R2-9 (low, reproduced by reading; test-only path) `futures.tools.run` / `store_record` returns a stored record of any status
- Where: backend/strata/futures/tools.py:496-506. When the id is taken it returns `rs.load(id)` whatever its status (a withheld
  record included) and without the engine/code checks of `Toolkit._reusable`.
- Why it matters: only tests/test_v13_futures_plan_tools.py calls `tools.run` (grep of strata/ and tests/); production goes through
  `Toolkit._run_futures` -> `_store`, which does check. The tests therefore pin a store path production does not use.
- Fix: make `store_record` go through the same rule as `_store` (or delete `run`/`store_record` and test `Toolkit._run_futures`).

## Withdrawn after checking (not defects)
- Ladder-hole entry on "at the money + N points": I first thought `_hole_target` ignoring `points` was wrong (`ladder_points.py`
  prints a mark for spot 509.90 and none for spot 505 + 5). engine/selection.py:181-192 judges the hole at the spot itself and then
  requires a "points" offset to land exactly on a listed strike (so 505 + 5 = 510 would not trade from 7.1.0 on). The entry matches
  the engine; not reported.

## Sound after a real attempt
- Same question twice: `race.py` (real QQQ daily data): two identical requests in two threads get one id; one calculates, the other
  returns the stored record (no error, no second file); a third ask is reused; the `.asked.jsonl` line is written beside it.
- create-only save: `ResultStore.create` writes a temp file and hard-links it, so a reader never sees a half-written record and a
  second writer cannot replace the first (read; the race above exercised it).
- `.asked.jsonl`: written under `contextlib.suppress(OSError)`; a failure cannot break an answer (read).
- Withheld records are never reused: `_reusable` requires status confirmed/empty, same ENGINE_VERSION and code fingerprint (read;
  `_stored_identical` skips a withheld id and continues to the next numbered id).
- Data identity covers what the options/study calculation reads: every dataset of the symbol and its volatility index, corporate
  actions folded into the symbol version, DIRTY datasets committed first (store.py:1032-1049). Events are not read by plan studies or
  backtests (plan/schema.py has no event condition).
- Plan normalisation: `plan_json` = `model_dump(mode="json", exclude_none=True)` with defaults written out (costs, sizing, account
  fields are in the id); sort_keys JSON, so dict order cannot split one question into two ids.
- Tool dispatch (`dispatch.py`): every `tool_` method is in TOOLS and the reverse; futures plan to the wrong run tool, a plan that is a
  number, `result_ids` as a string, an id that is a dict: all refused in words, nothing run.
- Older-run notices (`notices_all.py`, 152 runs): 50 drawdown notices, 124 buy-and-hold notices; an independent recomputation of the
  drawdown from each stored equity curve with and without the starting capital found 0 wrong and 0 missed drawdown notices.
- affected.py over the 41 library plan records (`stale_all.py`): the ladder-hole sentence names the trade from the record itself
  (e.g. "trade 289 (SPY 2025-03-31 09:35, leg call: the money (548.69) lies between the stored strikes 547 and 550 ...; it traded
  550)"), with position labels mapped correctly on a two-position plan (trades' `strategy` = the position label). Every record is
  engine None or 7.1.0, so the 7.2.x entries could only be checked on synthetic records.
- Account pass rate headline (passrate.py:81-97): the headline is the conservative reading's rate and the bounds are
  [min, max] of the two readings' rates, so it lies inside them by construction; the decided-only counts carry no rate. Not broken
  with a synthetic list (not attempted beyond reading: the bound holds for any list).
- Empty vs withheld: options (backtest.py:1787, result.py:389) and futures (run.py:135) set "empty" only after the checks agree;
  `no_result` additionally requires no failed check; the library view maps empty -> confirmed with `empty: true` and anything else
  unconfirmed -> withheld (library.py:725-738). `empty_lead` reads futures records' kind "backtest"/"study" correctly.
