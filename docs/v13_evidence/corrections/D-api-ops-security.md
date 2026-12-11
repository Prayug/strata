# Fixer D: api / ops / security — report (started 04:19 PST)

## api-db-security-2 (high) — run id `..` deletes the data folder: FIXED
- Reproduced in-process (TestClient on a tmp folder): `GET /api/backtests/%2e%2e/trades` returned the planted `<data>/trades.json`;
  `DELETE /api/runs/%2e%2e` went into `run_dir("..")` (the data folder); `DELETE /api/runs/%2e` answered ok (would rmtree results/).
- Root cause: `results.run_dir` joined any path segment to results/; routes pass the raw segment.
- Change: `backend/strata/api/results.py` new `InvalidRunId(ValueError)` and `_RUN_ID = [0-9A-Za-z_-]{1,64}` checked in `run_dir`
  (every caller, 38 of them, goes through it); `delete_results` also requires the resolved folder's parent to be results/ and refuses a
  symlink. `backend/strata/api/app.py` (after the `_Busy` handler) maps `InvalidRunId` to 404 "run not found" for every route/router.
- Test: `backend/tests/test_v13_fix_d_run_ids.py` (9 tests; 7 failed before, all pass after).
- Stored results: none change (ids made by the server are 12 hex; the 5 hand-made folders `t_auto` etc. still match).

## api-db-security-1 (high) — `X-Forwarded-For: testclient` opens the API: FIXED
- Reproduced: real uvicorn (proxy_headers default True) with the pre-fix rule: forged GET /api/settings Host evil.example -> 200.
- Root cause: the guard trusted the name "testclient" in `request.client.host`, which uvicorn's proxy-header support fills from X-Forwarded-For.
- Change: new `backend/strata/api/peer.py` (`client_host`, `in_process` = client "testclient" AND scope server ("testserver", ...),
  `local_peer`); `app.py remote_access_guard` uses `peer.in_process`; `v4_api.py import_path_for` uses `peer.local_peer`;
  `cli.py cmd_serve` passes `proxy_headers=False` to uvicorn.run (both layers; either alone closes it).
  ask_api's sign-in check compares Origin with Host; with the guard fixed a rebinding Host is refused before the route, so it was left.
- Test: `backend/tests/test_v13_fix_d_forwarded_peer.py` (real uvicorn on a socket in 8870-8899, with proxy headers on and off;
  cmd_serve's kwargs; peer unit test). The old rule gives 200 on the forged request (checked by a scratch run), 403 now.
- Stored results: none.

## ai-bridge-4 (medium) + api-db-security-8 (low) — other local pages (localhost:5173, any loopback port): FIXED together
- Reproduced by reading/running: before the change a PUT /api/settings with Origin http://localhost:9999 or :5173 was served (the new
  test's 403 assertions fail on the old `_own_origin`, which accepted any loopback netloc), and 5173 was in the default CORS list.
- Root cause: `config.py` default STRATA_CORS_ORIGINS listed http://localhost:5173; `app.py _own_origin` accepted any loopback/`*.localhost`
  origin on any port; `PUT /api/settings` stored `claude_code.path` / `max_minutes` unchecked.
- Change: `backend/strata/config.py` cors_origins default = 5199 only (ENGINE_VERSION untouched). `backend/strata/api/app.py _own_origin`:
  only Origin netloc == Host, or a listed origin. `app.py _check_claude_code_setting` (new, used by `settings_put`, all settings checked
  before any is stored): claude_code.path only from the server's own page / dev page (reuses `ask_api._sign_in_origin`; no Origin = CLI
  passes), and only an existing executable whose name is `claude`/`claude.exe` (or empty); max_minutes a whole number 1-600.
- Tests: new `backend/tests/test_v13_fix_d_local_origins.py` (15). Corrected tests that pinned the old behaviour:
  `tests/test_v121_claude.py::test_the_sign_in_route_refuses_a_page_of_another_program_of_this_computer` (asserted 5173 is a default
  origin and that the refusal came from the sign-in route; now the general guard refuses first, "another site");
  `tests/test_v12_ask_api.py::test_a_changing_request_sent_by_a_page_of_another_site_is_refused` (asserted Origin 127.0.0.1:8765 and
  [::1]:5199 pass on a server whose Host is testserver; now 127.0.0.1:8765 passes when it IS the Host, and other ports get 403).
- Note for the user: someone who runs Strata's dev page on a port other than 5199, or under [::1], must list it in STRATA_CORS_ORIGINS.
- Stored results: none.

## api-db-security-3 (medium) — restore under a running server: FIXED
- Reproduced by code reading and by the new test (a child process holding `server.lock`, as a server does): before, `backup.restore`
  never consulted `single`; the auditor's repro3 showed `restored 4 files`, exit 0, with a server running.
- Change: `backend/strata/backup.py restore`: refuses (ValueError -> "not restored", exit 1 from `cmd_restore`) when the collector
  heartbeat is < 300 s old (`_in_use`) or `single.acquire(root)` raises Taken; holds the server lock for the whole copy (`_restore`),
  releases in finally. When the guard is off (container, tests) it behaves as before.
- Tests: `backend/tests/test_v13_fix_d_restore.py` (refused while a server holds the folder, in-process and through `strata.cli restore`;
  refused while the collector heartbeat is fresh; lock held during the copy and released after).
- Stored results: none.

## api-db-security-4 (medium) — restore overwrote files without a copy: FIXED
- Change: `backup.py _restore`: every file the restore replaces is moved (rename) to `<data>/before-restore-<stamp>/<same path>`
  unless it already has the backup's size+sha256; result reports `replaced_files_moved` / `replaced_files_kept_in`; `cli.py cmd_restore`
  prints them. `RUNTIME_NAMES` (instance.json, server.lock, collector.heartbeat at the top level) are left out of `_files` (backups)
  and not copied back from an older backup that holds them. Files that exist only in the folder are still left in place (unchanged).
- Tests: same file (move-aside, unchanged file left alone, runtime files not in backups and not written back).
- Stored results: none.

## api-db-security-11 (low) — backup of a live folder dies on a vanished file: FIXED
- Change: `backup.py backup` -> `_backup`: FileNotFoundError per file is recorded in `manifest["skipped"]` (and the returned dict, and
  printed by `cmd_backup`); any other failure removes the partial `strata-backup-<stamp>` folder. Sizes are taken from the copy.
- Tests: same file (vanishing file skipped and named, backup verifies; other failure leaves no folder).

## api-db-security-6 (medium) — one exception ends the reader/scheduler thread: FIXED
- Reproduced with the auditor's repro5 (copy at scratchpad/fixD_repro5.py): reader alive False, progress stuck 0.1, scheduler alive
  False, job A queued in no queue, job B queued after 6 s. After the fix: True / 0.9 / True / A error / B error.
- Change: `backend/strata/api/jobs.py`: `_scheduler` loop calls `_schedule_once()` in try/except (traceback to the server log, next round
  goes on); new `_start()` records a run whose `proc.start()` fails as error "the job's process could not be started: ..." and publishes
  it; `_reader` wraps `_on_msg` in try/except. Liveness of the threads in /api/desktop was NOT added (they no longer die from a failure).
- Test: `backend/tests/test_v13_fix_d_jobs.py` (reader survives a failed progress write; failed start -> error, scheduler goes on).

## api-db-security-5 (medium) — worker outlives a killed server; done row keeps the error text: FIXED (parts 1 and 3)
- Reproduced in the new test: a "server" process that starts a spawned worker and dies with os._exit leaves the worker running (pre-fix
  there was nothing that watched the parent).
- Change: `jobs.py` new `_watch_server(run_id, cancel_ev)` started by `_worker`: a daemon thread polls `mp.parent_process().is_alive()`
  every 0.5 s; when the server has gone it sets the cancel event (the job stops as on a cancel and is recorded `cancelled` with
  SERVER_GONE "Strata's server stopped while this was running. Run it again."), and after CANCEL_WAIT (8 s) records that itself if the
  job has not stopped, kills its descendants and `os._exit(3)`. `_worker` writes `error=None` with status done.
  Not done: storing the worker pid in the row so `mark_interrupted` can spare a live worker (schema change; no longer needed once workers
  end with their server). Behaviour change: under `strata serve --reload` a running job now stops at each reload (it was already marked
  interrupted by the reloaded server's start, so it was an orphan).
- Tests: same file (stubborn and polite worker bodies both end within ~10 s of their server's death, record cancelled/SERVER_GONE;
  done clears an error written meanwhile; in-process worker has no watcher).
- Stored results: none of the figures. The three stored run records that read done with "interrupted: ..." (b164f14ef208, 6acd2cf39859,
  2172eda000dc per the auditor) are NOT rewritten; new runs can no longer end that way.

## api-db-security-7 (medium) — own lease from before a restart treated as another machine's: FIXED
- Reproduced by the new test's design (pre-fix code: any other kernel => claim wait HEARTBEAT+CLAIM_MARGIN >= 4.5 s, and standby while
  the record is < 600 s old); the auditor's repro6 measured 10.8 / 20.1 / 4.9 s.
- Change: `backend/strata/core/instance.py`: new `machine_id()` (macOS IOPlatformUUID from `ioreg`, Linux /etc/machine-id, sha256-hashed
  to 24 hex; "" inside a container, or when STRATA_INSTANCE_KERNEL is forced without STRATA_INSTANCE_MACHINE, so the existing
  two-computers tests keep their meaning); `_write` records `machine` and `container`; `_earlier_boot_of_this_machine(cur)` (same
  machine, other kernel, not a container record) makes `_decide` take the lease and `_take` skip the claim wait. A record without the
  field (written before V13) behaves as before.
- Test: `backend/tests/test_v13_fix_d_lease_reboot.py` (3 restart cases open in < 1 s with real timings; other machine / no field still
  >= 4 s; a container's record is never taken as this computer's). `tests/test_v6_instance.py` still passes.
- Not done: a real restart of the Mac (cannot be done here). Stored results: none.

## api-db-security-10 (low) — cached run with missing files handed back: FIXED
- Reproduced in the new test (a done row with the cache key and no files: pre-fix `launch_backtest` returned it with cached True).
- Change: `backend/strata/api/results.py has_result_files(run)` (study/discovery -> `<kind>.json`, else `result.json`; an invalid id -> False);
  `backend/strata/api/launch.py` the three cache hits (backtest, study, research) are used only when it is True; otherwise calculated again.
- Test: `backend/tests/test_v13_fix_d_cache_files.py` (2). test_v3_data / test_v4_execution_data pass.
- Stored results: none changed; a request whose cached run lost its files now produces a new run.

## api-db-security-9 (low) — daily candles stamped with the server's local midnight: FIXED (server side only)
- Reproduced: the old formula under TZ=Asia/Tokyo reads 2024-03-04 back as 2024-03-03 (the auditor saw the same for Berlin and Tokyo).
- Change: `backend/strata/api/app.py` route `candles` (tf=1d) uses `calendar.timegm((y, m, d, 0, 0, 0))`. Both readers (Explorer.tsx:161,
  DataPage.tsx:236) already read the UTC date, so `frontend/src/pages/Explorer.tsx` needed no change (no pnpm typecheck needed).
- Test: `backend/tests/test_v13_fix_d_daily_candles.py` (4 time zones). Stored results: none (display value).

## api-db-security-12 (low) — saved Polygon/Databento/ORATS key ignored: FIXED (edit outside ownership)
- Reproduced in the new test: with the key saved in the (file) credential store, pre-fix `Polygon().key == ""` (configured False).
- Change (OUTSIDE MY FILES, smallest edit): `backend/strata/data/providers/vendors.py` new `_key(name)` = `settings.get_secret(name) or ""`
  (credential store, then environment, as Settings reports), used first in the three constructors, falling back to the old config field.
- Test: `backend/tests/test_v13_fix_d_vendor_keys.py` (3; Databento's configured() still needs its package, so only its key is checked).
  test_v4_execution_data / test_data_research_opt pass. Stored results: none.

## api-db-security-13 (low) — wrong input answered with a bare 500: FIXED
- Reproduced by the auditor's repro11 (500 on 9 requests); my tests run the same requests through TestClient(raise_server_exceptions=False).
- Change: `backend/strata/api/app.py`: global handler pydantic.ValidationError -> 422 {"detail": str(exc)} (strategies POST/PUT, portfolios,
  optimizations, entry-timing); `backtest_mc` FileNotFoundError -> 404; `optimization_apply` missing file -> 404, index out of range -> 422;
  `chain_snapshot` bad `time` -> 422; `import_data` parses `meta` (must be a JSON object) before writing anything -> 422.
- Test: `backend/tests/test_v13_fix_d_bad_input.py`.

## api-db-security-14 (low) — uploads kept for ever, no size limit: FIXED
- Change: `app.py import_data`: size limit `MAX_UPLOAD_MB` (env STRATA_MAX_UPLOAD_MB, default 2048) -> 413; the file is removed on any
  refusal/failure before the job is submitted. `backend/strata/api/tasks.py` new `_remove_upload(path)` (only a file directly inside
  cache/uploads) called in a `finally` of the `import` job, success or failure.
- Test: same file (bad meta and over-limit leave nothing; job removes its upload on success and on failure; never a file elsewhere).

## api-db-security-15 (low) — /intraday drops the final equity point and exceeds max_points: FIXED
- Reproduced with the new test (n=275,357, cap 4000: old code served 4,050 points ending before the last).
- Change: `app.py backtest_intraday`: evenly spaced indices via np.linspace(0, n-1, cap) (first and last kept), at most max(2, max_points).
- Test: same file (5 sizes). Stored results: none (route output only; the route is not used by the interface).

## api-db-security-16 (low, suspected) — job error stored without the credential scrub: FIXED
- Reproduced in the new test with a synthetic placeholder key saved in the file store and an error text that echoes it: pre-fix the
  row's error and message held it verbatim, and the traceback held absolute paths under the home folder.
- Change: `backend/strata/api/jobs.py _worker`: `settings.redact` applied to the message and the traceback before they are stored, queued
  or logged; the full (redacted) traceback is printed to the server log (stderr); the row keeps it with the home folder written as `~`.
- Test: `backend/tests/test_v13_fix_d_jobs.py::test_a_job_s_error_is_scrubbed_of_credentials_before_it_is_stored_or_sent`.
- Stored results: none rewritten. Stored error texts written before were not searched for key-shaped text (not done).

## Summary (04:51 PST)
- All 17 findings fixed; none judged not-a-defect; nothing left unfixed except the noted partial items (5: no pid column in runs;
  6: no thread liveness in /api/desktop; 4: files present only in the folder are still left in place; 7: no real Mac restart tried).
- Edits outside my files: `backend/strata/data/providers/vendors.py` (finding 12, `_key()` + 3 constructor lines). Existing tests corrected
  because they pinned the old behaviour: `tests/test_v121_claude.py` (one test), `tests/test_v12_ask_api.py` (one test).
- New files: `backend/strata/api/peer.py`; tests `backend/tests/test_v13_fix_d_{run_ids,forwarded_peer,local_origins,restore,jobs,
  lease_reboot,cache_files,daily_candles,vendor_keys,bad_input}.py`.
- One mistake caught and fixed on the way: my first jobs test replaced `Process` on the process-wide spawn context and broke 9 later tests
  in the same session; it now wraps the context per manager.
- Final run (sequential, 04:50): `.venv/bin/python -m pytest -p no:warnings -q tests/test_v13_fix_d_*.py tests/test_data_research_opt.py
  tests/test_v11_entrypoint.py tests/test_v11_plan_api.py tests/test_v11_plan_cli.py tests/test_v12_ask_api.py tests/test_v12_fill.py
  tests/test_v121_claude.py tests/test_v121_server.py tests/test_v121_desktop.py tests/test_v12_shutdown.py tests/test_v2_research.py
  tests/test_v6_instance.py tests/test_v3_agent.py tests/test_v6_security.py tests/test_v6_alpaca.py tests/test_data_folder_guard.py
  tests/test_v12_claude_code.py tests/test_v3_data.py tests/test_v4_execution_data.py tests/test_v12_lib_api.py tests/test_v7_forward.py`
  -> 757 passed, 0 failed.
- ENGINE_VERSION not touched. No stored result's figures change from any of these fixes (all are API/ops/security; finding 9 is a display
  date; 15 changes only what a route serves).
