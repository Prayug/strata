# w2 M-mac-app: the seven defects of the Mac application (findings/macos-app)

Engineer: w2 M-mac-app, 2026-12-11 05:00-06:10. Nothing touched /Applications/Strata.app, port 8765, the owner's engine or
the real data folder. git used read-only (`git diff`, `git show HEAD:…`, `git archive HEAD … | tar -x` into the scratchpad).

## Outcome, defect by defect

| id | fixed where | regression test | reproduced before / after |
|---|---|---|---|
| macos-app-1 (high) | desktop.py (fingerprint, `code_check`, `engine_code_state`, `remember_engine_code`), desktop_api.py (records it at server start, `code` in GET /api/desktop), Engine.swift/Window.swift/App.swift (banner with Restart Strata, looked at once a minute) | 7 tests in test_v13_mac_app.py incl. a real `spawn` worker that finds the edited code; lifecycle scenario `stub_files_changed_under_the_engine_are_said_with_restart` | detection: yes. REFUSAL in workers/tool servers needs patches P1-P3 below (files not mine): until applied, a changed tree is SAID (banner, /api/desktop) but work is still done by the changed code under the engine's label |
| macos-app-2 (high) | desktop.py `_update`/`_put_back`: a failed install step puts the copy back (`git reset --keep <before>`), says what failed and what to do; Update is offered again; Panels.swift shows every failed step with its detail | test_v121_desktop.py (6 tests rewritten, 1 new: put-back fails); auditor's run_e.sh e1 re-run | before: copy moved forward, second Update "same as GitHub's". After (run_e.sh e1, 05:10): `ok=false changed=false`, copy at 620f5c6, "Update pressed again … installer asked again: True" |
| macos-app-3 (medium) | build.sh `--swap … --note FILE`: any failure before the new build is in place opens the earlier build and writes the reason; Panels passes `--note`; App.swift shows the note once at next opening | 3 tests (read-only folder, success, waits for the app to close) with a pretend bundle; lifecycle `stub_rebuild_whose_swap_failed_is_said_by_the_earlier_build` | read-only destination: exit 1, earlier copy opened (stand-in opener), note written, earlier copy intact |
| macos-app-4 (medium) | desktop.py `where()`/`data_missing()`: a named data folder that is missing is refused with a sentence (disk named under /Volumes), nothing created; Engine.swift shows "Strata's data folder is not there" | 4 tests; lifecycle `stub_data_folder_that_is_not_there_is_explained` | app path fixed; a terminal `strata serve` still creates it (patch P7) |
| macos-app-5 (medium) | desktop.py `tools_state()` row + `install-tools` command; Panels.swift "Install the Research Tools" | 2 tests | in-app remedy done; setup.sh / claude_code.status / mcp_server message are patches P4-P6 (not mine: `<repo>/setup.sh` named in my brief does not exist; the file is scripts/setup.sh) |
| macos-app-6 (low) | desktop.py `_clear_stale_index_lock()`: removed when >10 s old and no process has it open (lsof); else the reason is said; merge reason now in the sentence | 4 tests | auditor's e2 (lock created 0 s before): now "A file left by git (.git/index.lock) blocks the update. If no git program is running, choose Update again in a moment" (was: no cause). A lock older than 10 s with no holder is removed and the update applied (test) |
| macos-app-7 (low) | desktop.py: the failure memo records the tools (real path + mtime of node and pnpm/npm); another tool retries; `interface_state` offers `retry_interface` (not a useless Restart) while the memo applies; `interface --retry`; Panels.swift "Try Building Again" | 4 tests + the v121 test updated | auditor's h1 re-run (05:11): "build tried again after the fix: True | state: built" |

## Files changed (all mine)

- backend/strata/desktop.py, backend/strata/api/desktop_api.py
- macos/Sources/{App,Config,Engine,Panels,Window}.swift, macos/TestSupport/TestChannel.swift, macos/build.sh, macos/lifecycle_test.py
  (LOST_PORTS made movable; stub `/api/desktop` may carry `code`; stub `where` may give a scripted answer; 3 new scenarios)
- backend/tests/test_v13_mac_app.py (new, 24 tests), backend/tests/test_v121_desktop.py (update tests follow the new
  behaviour; data_folder fixture creates its folder), backend/tests/test_v121_server.py (the /api/desktop shape has `code`)
- docs/MAC_APP.md (new)
- <scratch>/fixes/INSTALL_PROCEDURE.md (new)

## What I ran and what it printed

- `pytest tests/test_v121_desktop.py tests/test_v121_server.py tests/test_v121_claude.py tests/test_v13_mac_app.py` → **271 passed in 39.38s** (05:12).
- The same new tests on HEAD's desktop.py/desktop_api.py/build.sh (a copy in scratchpad/mac_w2/head): **all 24 new tests fail**
  and the 7 rewritten update/interface tests of test_v121_desktop.py fail, i.e. each pins a behaviour the old code lacked.
- Swift: `swiftc -Onone` of Sources (and Sources+TestSupport with `-D STRATA_TEST`) into the scratchpad: no errors, no warnings.
- `bash build.sh --swap` by hand on a pretend bundle (read-only folder, then writable): exit 1 + earlier copy opened + note;
  exit 0 + new copy in place + no note.
- Auditor scripts re-run on stand-ins: run_e.sh (e1, e2) → scratchpad/mac_w2/e_after_fix.txt; h1 → scratchpad/mac_w2/h1_after_fix.txt.
- `python -m strata.desktop stamp` → `1aeb497c01a12f91` (was fe85582235902e45 in the installed build: a rebuild is needed).

## macos/lifecycle_test.py, run the safe way

Wrapper <scratch>/mac_w2/lc/run_lifecycle.py imports the harness unchanged and moves
its ports to 8880-8887 (REAL 8880-8882, ONLINE 8883 unused, STUB 8884-8886, LOST 8887); work folder in the scratchpad; test
copies only (bundle id local.strata-research.StrataLifecycleTest, built with `build.sh --test --out <scratch>`; their
~/Library folders removed afterwards: checked, none left; ports free afterwards: checked). Real-engine scenarios use the
harness's seeded throw-away data folder, STRATA_OFFLINE=1. Left out: `real_claude_code_is_found_without_a_shell` (it is
not offline and asks the owner's Claude Code program for its sign-in state).

Run 1 (05:15-05:31, the harness as it was before my three new scenarios; the test copies were built from my modified
Swift sources, the real-engine copy before my last two Swift edits of 05:18/05:21): **53 ran, 53 PASS, 0 FAIL, 0 SKIP**.
Output: <scratch>/mac_w2/lc/output_full_run.txt

```
PASS  real_cold_start  (39.2s)
PASS  real_saved_research_and_status  (30.4s)
PASS  real_diagnostics_hide_credentials  (28.1s)
PASS  real_quit_and_reopen  (27.2s)
PASS  real_second_copy_joins_the_first  (31.4s)
PASS  real_engine_killed_is_started_again  (29.5s)
PASS  real_application_killed_engine_is_found_again  (30.3s)
PASS  real_engine_started_elsewhere_is_used_and_left_alone  (29.4s)
PASS  real_keep_collecting_when_closed  (34.3s)
PASS  real_port_taken_by_another_program  (38.1s)
PASS  stub_environment_is_a_whitelist  (13.2s)
PASS  stub_quit_while_starting_waits_for_the_engine  (6.6s)
PASS  stub_engine_deaf_to_stop_is_ended_with_what_it_started  (23.5s)
PASS  stub_children_left_by_a_stopped_engine_are_ended  (1.7s)
PASS  stub_quit_asks_before_stopping_work  (4.1s)
PASS  stub_signal_closes_without_questions  (1.1s)
PASS  stub_when_closed_question_and_keep  (2.4s)
PASS  stub_engine_that_keeps_crashing_is_not_restarted_forever  (6.9s)
PASS  stub_start_failure_is_explained  (1.8s)
PASS  stub_port_lost_between_look_and_start  (1.8s)
PASS  stub_another_server_wins_the_race  (2.4s)
PASS  stub_holder_that_does_not_answer_is_waited_for  (11.0s)
PASS  stub_standby_is_shown_until_it_is_over  (7.5s)
PASS  stub_engine_that_stops_answering_is_reported_and_left_alone  (37.3s)
PASS  stub_own_engine_running_old_code_is_restarted_when_idle  (2.9s)
PASS  stub_engine_started_elsewhere_is_never_stopped  (9.4s)
PASS  stub_interface_that_cannot_be_built_is_reported  (1.4s)
PASS  stub_helper_that_fails_is_explained_and_diagnostics_fall_back  (1.8s)
PASS  stub_update_stops_the_engine_first_and_starts_it_again  (4.4s)
PASS  stub_update_in_progress_is_not_cut_off  (10.2s)
PASS  stub_rebuild_swaps_the_application_after_it_has_closed  (2.4s)
PASS  stub_page_gets_what_a_browser_gives_it  (3.4s)
PASS  stub_wake_and_second_copy  (8.4s)
PASS  stub_record_of_another_process_is_not_trusted  (1.4s)
PASS  stub_reopened_while_closing_starts_again  (15.7s)
PASS  stub_restart_keeps_the_page_and_closing_starts_nothing  (26.1s)
PASS  stub_page_asked_for_while_the_engine_comes_back_is_shown  (13.2s)
PASS  stub_load_tried_again_is_not_made_while_closing  (10.1s)
PASS  stub_page_that_answers_a_menu_item_late_asks_nothing_of_a_stopping_engine  (28.0s)
PASS  stub_back_or_reload_chosen_before_a_page_answers_is_kept  (22.3s)
PASS  stub_page_whose_process_ends_is_loaded_again  (10.4s)
PASS  stub_own_engine_that_does_not_answer_can_be_stopped  (38.7s)
PASS  stub_engine_slow_to_start_gets_buttons_and_is_left_alone  (23.3s)
PASS  stub_port_answered_for_another_data_folder_is_not_shown  (8.1s)
PASS  stub_update_running_elsewhere_is_waited_for  (23.8s)
PASS  stub_engine_without_pages_is_explained  (1.8s)
PASS  stub_python_environment_of_another_folder_is_explained  (1.5s)
PASS  stub_server_that_only_says_it_is_strata_is_not_used  (4.0s)
PASS  stub_leftovers_of_a_dead_engine_are_ended_and_nothing_else  (5.9s)
PASS  stub_answer_in_the_name_of_the_own_engine_is_not_believed  (8.3s)
PASS  stub_program_that_takes_the_port_first_is_not_shown  (17.1s)
PASS  missing_folder_is_explained_and_can_be_located  (12.4s)
PASS  build_script_installs_by_swapping_and_replaces_only_strata  (24.7s)
```

Run 2 (05:28-05:33, every source final): the three new V13 scenarios and five neighbours: **8 ran, 8 PASS**.
Output: <scratch>/mac_w2/lc/output_v13_scenarios.txt

```
PASS  real_cold_start  (40.3s)
PASS  stub_engine_that_stops_answering_is_reported_and_left_alone  (45.4s)
PASS  stub_interface_that_cannot_be_built_is_reported  (1.5s)
PASS  stub_files_changed_under_the_engine_are_said_with_restart  (67.3s)
PASS  stub_rebuild_whose_swap_failed_is_said_by_the_earlier_build  (1.6s)
PASS  stub_data_folder_that_is_not_there_is_explained  (0.9s)
PASS  stub_update_stops_the_engine_first_and_starts_it_again  (4.4s)
PASS  stub_rebuild_swaps_the_application_after_it_has_closed  (2.4s)
```

Note: the real-engine scenarios run the engine from the working tree, which other engineers were editing at the time.


## Effect on stored results

None. No calculation changed; nothing in any data folder is read differently. The fingerprint is not (yet) stored with
runs or used in the cache key (see P8). Runs saved by the owner's running engine since its start (2026-12-10 13:31)
were computed by whatever code was on disk at each run: that is unchanged by this work and cannot be told afterwards.

## NOT done / not verified

- macos-app-1 refusal: workers and tool servers do not refuse yet (P1-P3); results are not labelled with the code
  fingerprint and the cache key does not include it (P8, a trade-off for the lead). Until then the only protection is the
  banner + Restart in a rebuilt application, and only for engines started after this code is installed.
- macos-app-2: when the interface dependencies fail after the engine's packages were installed for the new version, the
  copy goes back but those packages stay (said in the sentence); a package downgrade is not attempted.
- macos-app-4: a `strata serve` from a terminal still creates a missing named folder (P7).
- macos-app-5: scripts/setup.sh, `claude_code.status()` and the tool server's pip advice are unchanged (P4-P6). The in-app
  install was tested with a stand-in installer only (no real uv/pip run).
- The real swap into /Applications, a real Update against GitHub and a Claude Code question end to end: not run.
- The Restart button in the banner was checked through the test channel (it is shown); pressing it was not driven by a test.

## PATCHES FOR OTHERS

All of P1-P5 and P7 were applied to a copy of backend/strata in the scratchpad (scratchpad/mac_w2/patchcheck): each old text matched exactly once, and the result compiles (py_compile, bash -n). Their behaviour was NOT run. Each uses only `strata.desktop` (no engine import at module level, safe to import early).

**P1 backend/strata/api/jobs.py `_worker` (macos-app-1, owner of api/jobs.py).** A spawned worker imports the code on disk now; refuse when it is not the server's.
old:
```
    from strata.config import override_settings
    override_settings(data_dir=data_dir)
    from strata.api import db as _db
    from strata.api.tasks import execute
```
new:
```
    from strata.config import override_settings
    override_settings(data_dir=data_dir)
    from strata.api import db as _db
    # V13 (macos-app-1): this process imported the code that is on disk now, which may not be the code its server loaded
    from strata.desktop import code_check
    chk = code_check()
    if not chk["same"]:
        _db.update_run(run_id, status="error", error=chk["sentence"], finished_at=_db.now(), message=chk["sentence"][:300])
        q.put({"id": run_id, "status": "error", "message": chk["sentence"][:300]})
        return
    from strata.api.tasks import execute
```

**P2 backend/strata/mcp_server.py `main` (macos-app-1 and -5, owner of mcp_server.py).**
old:
```
        print("The MCP server needs the `mcp` package, which is not installed here. Install it with: pip install 'strata[mcp]'", file=sys.stderr)
        return 3
```
new:
```
        print("The MCP server needs the `mcp` package, which is not installed in this Python environment. In the Strata application: "
              "Strata menu, Check for Updates, Install the Research Tools. In a terminal, in the Strata folder: "
              "uv pip install -p backend/.venv/bin/python -e 'backend[mcp,ml]' (or backend/.venv/bin/pip install -e 'backend[mcp,ml]' "
              "where that environment has pip).", file=sys.stderr)
        return 3
    # V13 (macos-app-1): this tool server imported the code that is on disk now; it answers nothing for an engine that runs other code
    from strata.desktop import code_check
    chk = code_check()
    if not chk["same"]:
        print(chk["sentence"], file=sys.stderr)
        return 4
```
(STRATA_ENGINE_CODE survives seal_environment: it matches none of KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH.)

**P3 backend/strata/ai/claude_code.py `write_mcp_config` (macos-app-1).** Claude Code may not pass its whole environment to a stdio server, so the fingerprint is given in the server's own config.
old:
```
                                              "--owner-pid", str(os.getpid())]}}}
    p = work / f"strata-mcp-{sid}.json"
```
new:
```
                                              "--owner-pid", str(os.getpid())]}}}
    if os.environ.get("STRATA_ENGINE_CODE"):  # V13 (macos-app-1): the tool server compares its code with the engine's (strata.desktop.code_check)
        cfg["mcpServers"]["strata"]["env"] = {"STRATA_ENGINE_CODE": os.environ["STRATA_ENGINE_CODE"]}
    p = work / f"strata-mcp-{sid}.json"
```
(The `tools_unavailable` advice "Restart Strata, then ask again" is then the right remedy for this case.)

**P4 backend/strata/ai/claude_code.py `status()` (macos-app-5).** Ready is not said while the research tools cannot start.
old:
```
    # sign_in_here (V12.1): the page may offer a button that opens Claude Code's own sign-in (POST /api/ask/sign-in)
    return {"engine": eng, "claude_code": cc, "chosen": eng == ENGINE, "sign_in_here": here}
```
new:
```
    import importlib.util  # V13 (macos-app-5): without mcp every question ends "could not start Strata's research tools"
    if cc["found"] and importlib.util.find_spec("mcp") is None:
        cc["ready"] = False
        cc["problem"] = "Strata's research tools for Claude Code are not installed in Strata's Python environment (the package mcp is missing)."
        cc["what_to_do"] = ("In the Strata application: Strata menu, Check for Updates, Install the Research Tools. In a terminal, in the Strata "
                            "folder: uv pip install -p backend/.venv/bin/python -e 'backend[mcp,ml]'")
    # sign_in_here (V12.1): the page may offer a button that opens Claude Code's own sign-in (POST /api/ask/sign-in)
    return {"engine": eng, "claude_code": cc, "chosen": eng == ENGINE, "sign_in_here": here}
```

**P5 scripts/setup.sh (macos-app-5; my brief names <repo>/setup.sh, which does not exist).** `--allow-existing` is accepted by uv 0.9.27 (`uv venv --help` lists it).
old:
```
  uv venv -p 3.12 backend/.venv
  uv pip install -p backend/.venv/bin/python -e 'backend[dev]'
else
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -e 'backend[dev]'
```
new:
```
  uv venv --allow-existing -p 3.12 backend/.venv
  uv pip install -p backend/.venv/bin/python -e 'backend[dev,mcp,ml]'   # mcp: Claude Code's research tools; ml: the models
else
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -e 'backend[dev,mcp,ml]'
```

**P6 (optional) README "Check for Updates" paragraph**: mention the two new rows/buttons (Install the Research Tools, Try Building Again) and that a failed install step puts the copy back. docs/MAC_APP.md has the text.

**P7 backend/strata/cli.py `main` (macos-app-4).** A server started from a terminal does not create an empty folder in place of a named one that is missing (only for the folder named by STRATA_DATA_DIR/.env, not one given with --data-dir). Check test_v121_server.py afterwards: a test that serves on a not-yet-existing STRATA_DATA_DIR would now be refused.
old:
```
    a = ap.parse_args(argv)
    if a.data_dir:
        from strata.config import override_settings
        override_settings(data_dir=a.data_dir)
```
new:
```
    a = ap.parse_args(argv)
    if a.data_dir:
        from strata.config import override_settings
        override_settings(data_dir=a.data_dir)
    elif a.cmd == "serve":  # V13 (macos-app-4): the folder named in .env may be on a disk that is not connected
        from strata.config import REPO_ROOT, get_settings
        from strata.desktop import data_missing
        missing = data_missing(get_settings().data_dir, REPO_ROOT)
        if missing:
            print(missing, file=sys.stderr, flush=True)  # not "NOT STARTED.": the application reads that as another server
            sys.exit(3)
```

**P8 (decision for the lead) backend/strata/api/launch.py cache keys (macos-app-1).** Add the code fingerprint to the three keys, e.g. `+ ENGINE_VERSION + os.environ.get("STRATA_ENGINE_CODE", "")`. Effect: a result is reused only by the same code; cost: every code change makes every cached result miss once. Not storing it in `runs.engine_version` (other code compares that field).
