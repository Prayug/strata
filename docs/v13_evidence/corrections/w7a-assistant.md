# w7 assistant: R2-1, R2-2, R2-7 (review 2), engineer "assistant", 2026-12-11 08:04-08:22 PST (by `date`)

Git read-only. Real data folder and port 8765 untouched; nothing built; no server started. Sandbox: $S/sandbox/assistant-w7
(mk_sandbox.sh --with-library). Scratch trees: $S/w7-assistant-head (backend with HEAD toolkit.py, worker.py, library.py: to see
the new tests fail), $S/w7a/snap (cp -Rc snapshot of backend at 08:14 for the related test files), $S/w7a/cc (copy for lazy_fp.py).
users_r2/LEAD.md and TRIAGE.md do not exist: nothing binding from the users round for me.

Files changed: backend/strata/plan/toolkit.py, backend/strata/plan/worker.py, backend/strata/plan/library.py,
backend/tests/test_v13_fix7_assistant_identity.py (new), backend/tests/test_v13_rs_results.py, backend/tests/test_v12_tools.py,
docs/PLAN_CALCULATION.md (section 7: the filing rules).

## R2-1 (high): a record calculated on data that changed during the run was filed under the new data and reused. REAL, FIXED
- Root cause: toolkit `_run` took `after = self._identity(node)` and, when it differed from the identity at the start, re-filed
  the record under `after`, an identity its calculation never read; `_reusable` then handed it out for the corrected data.
- Change (toolkit `_run`): calculate again while the identity is not the same after a run as before it, at most
  `DATA_CHANGE_TRIES` = 3 runs in all. Between tries (ordinary request) a record of the data-as-now that another request stored
  meanwhile is reused. If the data never stays the same through a run: the last result is stored with
  `data_changed_during_run: true`, `data_fingerprint_at_start` (of the last run; `data_fingerprint` is at its end), a sentence
  first in `notes` (`DATA_CHANGED_NOTE`, no digits, so it stays in the notes of a withheld record too), under
  `RS.plan_id(node, key + "|data changed during the run")` (never an id a request is looked up under), and `_reusable`
  refuses any record carrying the flag. A record is filed only under the identity its calculation read.
- Tests (tests/test_v13_fix7_assistant_identity.py; real writes of one more SYNTHETIC session to a temporary store as each run
  ends): `test_data_written_during_a_run_is_calculated_again_and_never_filed_under_data_it_did_not_read` (2 runs; the stored
  figures equal a fresh calculation on the final data; the next ask reuses it legitimately);
  `test_data_that_never_stays_still_through_a_run_is_stored_marked_under_its_own_id_and_never_reused` (3 runs, flag, note, own id,
  the next ask calculates again). Both FAIL on HEAD toolkit (seen: `['study'] == ['study', 'study']`, `['study'] == ['study'] * 3`).
- Seen fixed: the reviewer's midrun_write.py with a run counter ($S/w7a/midrun_write_count.py, real SPY daily data in the sandbox,
  the write simulated as the reviewer did): "calculations of the first ask: ['study', 'study']"; the record's data_fingerprint
  b69815d66ff2fcb3 = the identity after the write, and that second calculation read the data under that identity (so the reuse
  the script then prints is of a correctly filed record).

## R2-2 (high): the code fingerprint on a result could name code that did not calculate it. REAL, FIXED
- Root cause: toolkit `code_fingerprint()` was worked out lazily from the files on disk the first time it was asked for; plan pool
  workers (spawned when first needed, and again after a kill) imported whatever was on disk and never compared it with anything;
  `_run_futures` read the fingerprint after the run.
- Change:
  - worker.py: `CODE_PACKAGES`, `NOT_CALCULATION` and the hash moved here as `calculation_code()` (the files as they are now);
    toolkit imports them (same names, same values, so stored fingerprints are computed exactly as before).
  - toolkit.py: `_CODE_AT_IMPORT = calculation_code()` at import; `code_fingerprint()` returns it, never re-reads the files.
    (`_work_out_code_fingerprint` stays as an alias of `calculation_code`.)
  - worker.py `Pool.run` sends the server's fingerprint with every job (`Pool(code=...)`, default the toolkit's
    `code_fingerprint()`); `_serve` runs `code_refusal(code)` before each job: `strata.desktop.code_check()` (STRATA_ENGINE_CODE,
    as api/jobs.py) and `calculation_code() != code`; either refuses with the existing CODE_CHANGED sentence, JobError kind
    `code_changed`, nothing calculated. Cost measured: 21 ms + 7 ms per job. When nothing changed both agree: no refusal
    (tests below, and the e2e snapshot recipe is unaffected: server and workers hash the same copy).
  - `_run_futures` takes the fingerprint before the run.
- Tests: `test_a_pool_worker_refuses_a_job_when_its_code_is_not_the_code_the_server_puts_on_results` (and runs it when equal);
  `test_a_pool_worker_refuses_a_job_when_the_files_are_not_those_the_engine_started_with` (STRATA_ENGINE_CODE wrong -> refused;
  right -> runs); `test_a_result_can_no_longer_carry_the_fingerprint_of_code_that_did_not_calculate_it` (a copy of the package
  with a .git folder, in a subprocess: import the toolkit, save an edit to engine/engine.py, then: the label is still the loaded
  code's, not the files'; a worker started now refuses the job; after reverting, a new pool runs it). On HEAD: the first fails
  (no `code` argument), the second "DID NOT RAISE JobError", the third "the label names the code that was loaded, not the files
  saved later: '6d85b61447026d60' == '9eb505489ad0aba8'" (the old lazy label named the edited files).
- Seen fixed: reviewer's lazy_fp.py on a copy of the fixed tree ($S/w7a/cc): "fingerprint this process (running A) puts on its
  results: c5ba45958cae28ad" = "a fresh process on A"; "results computed by A are labelled B: False" (was True).
- The CODE_CHANGED refusal still works (tests above) and does not fire when nothing changed (same tests, and test_v11_worker.py,
  test_v12_tools.py, test_v11_toolagent.py pass). NOTE for the lead: pool-based tests (test_v11_worker, test_v12_tools command
  line / MCP server, toolagent) now fail with code_changed when another engineer saves a calculation file DURING the run: my first
  working-tree run at 08:11 had 2 such failures in test_v12_tools that passed on rerun at 08:13. Run on a cp -Rc copy if so.

## R2-7 (low): "Change and run again" stored any 12-hex id as the source. REAL, FIXED
- Root cause: api/plan_api.py matched `run_again_from` only against RESULT_ID and toolkit `_run` stored whatever `again` was.
- Change (in the toolkit, so the page route `_run_from` and `run_again` both get it): `_run` calls `_again_source(again, kind)`:
  the source must be a stored, readable record with a plan and the same kind ("study"/"backtest"); otherwise the plan runs as an
  ordinary request (no link; an identical stored record may then be reused) and the answer carries `not_linked`: "This was not
  stored as run again from <id>: <why>. It was run as an ordinary request, so its page does not link to another result."
  Read side (library.py `_neighbours`): a stored link is drawn only between results of the same plan kind (`_plan_kind` from the
  head), so a link stored before this fix to a result of another kind is no longer drawn (a missing id was already not drawn).
- Tests: `test_run_again_from_an_id_that_is_not_stored_runs_without_the_link_and_says_so` (through plan_api._run_from),
  `test_run_again_from_a_result_of_another_kind_runs_without_the_link`, `test_run_again_from_a_stored_result_of_the_same_kind_is_linked`
  (control, passes on HEAD too), `test_a_stored_link_to_a_result_of_another_kind_is_not_drawn` (FAILS on HEAD library: the study
  was drawn as the source of a backtest). The first two fail on HEAD (KeyError 'not_linked'; the bogus link was stored).
- Updated to the corrected behaviour (with a comment): tests/test_v12_tools.py
  `test_a_result_run_again_names_the_one_it_was_run_again_from_and_never_itself` linked to "0123456789ab", an id that was never
  stored; it now stores that record first (the link is kept) and adds that an unstored id is not linked.
  tests/test_v13_rs_results.py monkeypatched the old lazy cache `T._code`; it now sets `T._CODE_AT_IMPORT` (same intent: another code).
- Seen fixed: reviewer's lineage_page.py part (1) in the sandbox: "stored run_again_from: None", and the not_linked sentence.

## Tests run (counts are from the progress lines)
- tests/test_v13_fix7_assistant_identity.py: 9 passed (working tree). On $S/w7-assistant-head (HEAD toolkit/worker/library): 8 failed,
  1 passed (the same-kind control).
- Snapshot $S/w7a/snap (08:14), 15 files (fix7_assistant_identity, v11_worker, v13_rs_results, v13_int_b, v13_fix_c2_fingerprint,
  v13_fix4_api_rerun_lineage, v11_plan_api, v12_fill, v13_fix_e_toolkit, v13_fix4_assistant_r1, v11_toolagent, v12_tools, v11_toolkit,
  v11_heldout_tool, v11_posteval_withheld): 336 passed, 1 skipped, 1 failed = test_v13_int_b.py::
  test_a_futures_record_is_created_never_written_over_and_the_stored_one_is_returned. NOT mine: caused by tools13's R2-9 change to
  futures/tools.py (store_record now goes through Toolkit._store; the test's record has no code_fingerprint, so it is not
  reusable and node=None cannot give another id). With HEAD futures/tools.py and my toolkit it passes; with the patch below it passes.
- Working tree, 13 files (v12_fill, v12_lib_api, v12_library, v13_fix4_api_rerun_lineage, v13_fix4_assistant_r1, v13_fix4_assistant_w5,
  v13_fix6_reporting, fix7_assistant_identity, v13_fix_e_library, v13_int_tools, v13_rs_results, v12_tools, v11_worker): 187 passed,
  1 skipped, 0 failed. test_v11_entrypoint.py (working tree): 130 passed. Snapshot: test_v11_mcp, test_v13_int_tools,
  test_v13_fix_e_bridge, test_v12_claude_code: 86 passed (test_v11_entrypoint fails only in a copy: it needs the repository's script).
  test_v13_mac_app.py passed in the 08:11 working-tree run.
- `cd backend && .venv/bin/python -c "import strata.api.app; import strata.mcp_server"`: import ok (08:21).

## Stored results affected
- R2-1, R2-2: records made before this fix while data was being written, or labelled with code that did not calculate them, cannot be
  told apart (a record holds only the post-write data fingerprint and the label). No plan/affected.py entry is possible: no field
  identifies them. They are no longer REUSED: toolkit.py and worker.py are calculation sources (plan/), so the code fingerprint changes
  with this change (and the engine moves to 7.2.4), and `_reusable` requires both to match. No figure, trade or count of a new run on
  unchanged data changes.
- R2-7: links only (no figure); a cross-kind link stored before is no longer drawn. No affected.py entry.

## NOT done
- The in-process runner (`Inline`: tests, and the toolkits of account_api / lab / heldout, which run in api/jobs.py workers that
  code_check at their start) has no per-job check; its label is the toolkit's import-time value while calculation modules are
  imported lazily later in the same process. Narrow window, left as is.
- A worker checks at the start of each job: a file saved during a job and imported lazily later in that same job is not caught.
- The page does not show `not_linked` (resultActions.runPlan keeps only result_id/status/headline). In practice the page sends its own
  result's id, which is stored and of the same kind, so the link is kept; only an edit that changes the plan's kind drops it silently
  on the page. Optional page change, not given as a patch.

## PATCHES FOR OTHERS
1. backend/tests/test_v13_int_b.py (owner: tools13 / lead; needed after tools13's R2-9 change, verified in a snapshot):
   old:
       rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ"}
   new:
       rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ",
              "code_fingerprint": T.code_fingerprint()}  # reused only when made by this code: the toolkit's rule (review 2, R2-9)
2. backend/strata/api/plan_api.py (a worker's code_changed refusal answered 409, like "unconfirmed", instead of the default 400):
   old:
       STATUS = {"not_found": 404, "invalid_plan": 422, "invalid_arguments": 422, "unknown_tool": 422, "unsupported": 422, "unconfirmed": 409, "busy": 503,
                 "timeout": 504, "memory": 507, "limit": 422}
   new:
       STATUS = {"not_found": 404, "invalid_plan": 422, "invalid_arguments": 422, "unknown_tool": 422, "unsupported": 422, "unconfirmed": 409, "busy": 503,
                 "timeout": 504, "memory": 507, "limit": 422, "code_changed": 409}
3. docs/MCP.md, table row "Changed code":
   old (end of the row):
       it refuses to start (exit status 4) with a sentence, and stores nothing, so a result is never labelled with a version whose code it did not run. |
   new:
       it refuses to start (exit status 4) with a sentence, and stores nothing, so a result is never labelled with a version whose code it did not run. Its calculation workers check before every job: a worker whose files are not the code the server started with, or not the calculation code whose fingerprint the server puts on its results, refuses the job with that sentence and nothing is calculated. A plan whose stored data changed while it was being calculated is calculated again (at most three runs); if the data changed through every run, the result is stored marked `data_changed_during_run` under an id of its own and never reused. |

## Browser tests affected
None expected: no page file changed; /api/plan/run answers gain `not_linked` only when the source is not a stored result of the same
kind (the page's own flow sends its own id). Not run (no page change).
