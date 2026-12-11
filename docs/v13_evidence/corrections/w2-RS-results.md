# w2 RS-results: the same question again, staleness, every result listed, one writer per new id

Outcome: tasks 1, 2, 3 and 4 done; task 5 (profile item 4a) left, because it lives in plan/worker.py (Pool.run picks any idle
worker and takes no affinity argument; toolkit.py cannot choose the worker). Git untouched. Real data folder untouched. Every
run used sandbox `rsres` (mk_sandbox.sh rsres --with-library). I started no server (TestClient in-process only).

## Files changed (all mine)
- NEW backend/strata/plan/affected.py
  - `stale(rec, store)` / `stale_at(path, store, rec)`: the staleness contract. null, or {"engine", "current", "reasons",
    "can_rerun"}. Worked out on reading; the record-derived part is kept per file (size + mtime_ns) once per process.
  - Reasons: no engine recorded; "calculated by engine X; the current engine is Y"; the entries of `FIXES` that apply to THIS
    record; "Its period has no end date, and N sessions were stored after its last one (date)" (studies: daily sessions;
    backtests: option trade days; futures: not counted).
  - `FIXES`: 14 entries, each {finding, fixed_in, kinds, test(rec) -> True/False/None, sentence}; None is said as "May be
    affected: ...". Built from the ENGINE_VERSION history in config.py and the "effect on stored results" parts of
    fixes/A, B, C1 and w2-ED:
    - 7.1.0: exit kinds not recorded (decided: a trade without exit_kind); end-of-data positions (decided); ATM over listed
      strikes (undecidable -> may); session stored in part (may, only when a skip says "no option data").
    - 7.2.0: backtest-engine-1 (decided False unless several positions AND a skip says "already open"); audit price modes
      (decided: withheld end-of-day/modeled); backtest-engine-3 (percent/fixed strike: may); statistics-2 dependent trades
      (decided from the stored trades: shared entry date or overlap); study-engine-1 not-evaluable (may, only when the record
      has not-evaluable sessions); statistics-5 outcome spanning >= 2 sessions (decided with plan/stats.horizon); small
      counts (decided: min(k, n-k) < 5).
    - 7.2.1 (w2-ED: settlement cents, print age, VIX fallback): these apply only once ENGINE_VERSION reaches 7.2.1. ED did
      not bump it (see PATCHES).
    - An entry applies only when fixed_in <= current engine and the record's engine is older (or unrecorded). Futures
      records get only the version sentence.
  - `notices(result_json)`: for the older runs. statistics-1 is decided from the stored equity curve and initial capital. A
    notice is given when the drawdown counted from the starting capital is deeper than the stored one. It states both figures,
    worked out from the stored curve, and that the stored figures are not changed.
- backend/strata/plan/toolkit.py
  - `ResultStore.create(rid, rec, head) -> bool`. The record is put in place with os.link, so it never replaces an existing
    record and two writers cannot both win. The head is written after the record by the writer that won. `save()` (replace)
    is kept for compatibility.
  - `note_asked_again` / `asked_again`: `<id>.asked.jsonl`, one appended line per repeat (created, question, origin). The
    name is not *.json, so the size limit and the head globs do not see it.
  - `heads(limit=None)` reads every head, sorted by `created` (not mtime), and keeps each parsed by size + mtime_ns.
  - `code_fingerprint()`: when the package runs from a git checkout (REPO_ROOT/.git exists, as the installed app does), a
    sha256 of plan, engine, research, analytics, futures, data and core *.py. It leaves out the read-time modules
    plan/library, guide, insight, affected and __main__. Computed once per process; "" outside a checkout.
  - `_identity(node)` = data mark + "|engine " + ENGINE_VERSION + "|code <fp>". The result id is `RS.plan_id(node, identity)`.
    If that id is taken by a record that is not reused, the next id is plan_id(node, identity + "|stored again n").
  - `_run`:
    - It computes the id BEFORE calculating. `_stored_identical` walks that chain of ids and returns the first record that
      `_reusable` accepts: confirmed or empty, same ENGINE_VERSION, same code_fingerprint, reuse not switched off.
    - A reused record is returned without calculating (`_reused`: the repeat is noted, the record is not touched).
    - Otherwise it calculates. If the data changed during the run, the result is filed under the identity found after the run.
    - New records carry `data_fingerprint` and `code_fingerprint`.
    - run_again always calculates, and is stored beside the old record with origin.run_again_from.
  - `_run_futures`: the series fingerprint is known only after the run, so a futures plan is always calculated. If the
    identical id is already stored, the stored record is returned and never written over.
  - `_store` returns the stored record. It loops on `create`. If the id is taken by a record it may reuse, it returns that
    record; otherwise it moves to the next id. run_again_from is set for each attempt and never names the result itself.
  - STRATA_NO_RESULT_CACHE=1 turns reuse off (`NO_REUSE_ENV`).
  - Run answers (run_study, run_backtest and run_backtests items) carry `reused`, one sentence with the stored date, when
    they are reused.
  - get_result adds `stale`, and `stale_next` (how to report it) when stale is not null.
  - list_research reads ALL heads (saved-results-3). Each returned result item carries `stale`, and `next` says what it means
    when any item is stale.
  - tool_lab is untouched and never goes near the reuse path; a test pins that.
- backend/strata/plan/library.py
  - Every result entry (`_result_entry`, so entries and groups) carries `stale`.
  - `result_view` adds `stale` and `asked_again` (created, question, source, conversation of each repeat).
  - `stale_of(rid, rec)` uses a market store per market folder. A reader does not create a market folder.
  - clear_cache also clears the staleness caches.
  - Cards are unchanged: the tests pin card identity and that the group card equals the single card. Each card's entry
    carries `stale`.
- backend/strata/api/lib_api.py: the futures view `_futures_view` carries `stale` too.
- backend/strata/api/results.py: `load_result` adds `notices` (affected.notices). The file is never rewritten. It reaches
  /api/runs/{id} `result.notices` and every caller of load_result.
- backend/tests/test_v11_toolkit.py: the size-limit test now expects the same plan again to be answered from its stored
  record (no calculation; the record and head files are byte-identical; only `.asked.jsonl` is added).
- NEW backend/tests/test_v13_rs_results.py, 14 tests, all on SYNTHETIC stores:
  - repeat answered from the stored record, byte for byte unchanged, repeat noted;
  - engine or code change -> new id, old record kept;
  - uncommitted new data -> new id;
  - a withheld record is not reused and stays; the next identical request reuses the confirmed one stored beside it;
  - reuse off -> new id beside the old;
  - run_again refusal stores nothing;
  - 4 threads create one id: exactly one record, whole, with its own head;
  - list_research over 520 heads: total 520, newest first, old one found;
  - stale null when current; "1 session was stored after" once a day is added, with the record unchanged;
  - FIXES decided from records (independent vs overlapping trades, unrecorded engine, ATM may, later versions not applied);
  - library entries and result_view carry stale and asked_again and write nothing;
  - lab never touches reuse;
  - drawdown notice;
  - run_backtests answered from stored records, then run_again calculates and stores beside.
- mcp_server.py and app.py: no change was needed.

## What I ran and what it printed
- Tests, final run (`-o addopts=""`, 05:44):
  - Files: test_v11_toolkit, test_v12_plan_execution, test_v12_ask_api, test_v12_library, test_v12_lib_api,
    test_v13_fix_e_*, test_v13_fix_c2_fingerprint, test_v13_fix_d_run_ids, test_v13_fix_b_batch_next, test_v13_int_tools,
    test_v13_lab_* (all), test_v11_mcp, test_v12_fill, test_v11_toolkit_backtest, test_v13_futures_plan_tools,
    test_v13_account_tools, test_v13_rs_results, test_v121_claude, test_v11_posteval_withheld, test_v12_tools,
    test_v12_claude_code, test_v11_toolagent.
  - Result: **8 failed, 594 passed in 103.68s**.
  - All 8 failures are tests outside my ownership that pin the old overwrite or key-set behaviour. With PATCHES T1-T4 below
    applied to temporary copies (made under my test name, then deleted), those four files pass: **100 passed in 25.64s**.
  - Lab tests: all test_v13_lab_* pass after my changes.
- Timing, the "identical" call of perf/measure.py child-run on sandbox rsres, inline. Script: scratchpad/rs/measure_reuse.sh,
  output scratchpad/rs/measure_reuse.out. Reuse off (STRATA_NO_RESULT_CACHE=1) is the old behaviour on the same code.

  | call | reuse off (before) | reuse on (after) |
  |---|---|---|
  | identical run_study simple_green_days (n=3) | 0.107 / 0.114 / 0.117 s | 0.0185 / 0.0187 / 0.0188 s |
  | identical run_study intraday_target_before_stop (n=3) | 0.130 / 0.132 / 0.133 s | 0.0170 / 0.0184 / 0.0194 s |
  | identical run_backtest single_0dte (n=2) | 10.35 / 12.17 s | 0.062 / 0.070 s |

  - The after-time is mostly parsing the plan (0.012-0.047 s) plus the data mark (0.004 s).
  - First calls were unchanged: 1.28-1.43 s for studies, 11.7-14.4 s for backtests.
  - These runs started before my last two edits (the id chain and run_again_from per attempt). Those edits do not touch the
    path of a first-id reuse.
- Real stored plans through st.py (fresh processes, sandbox rsres):
  - 6af032d47cd7 (study, engine 7.1.0): calculated as new id 20dbd65b6e8a, "On 600 of 1,080 qualifying sessions (55.6%)",
    the same k/n as the stored record. Asked again: reused, process wall 0.95 s (start-up included).
  - 9c86c59aa60b (backtest, engine unrecorded): new 10ba4f4cfd7e, 713 trades, net $1,016.04 after $3,467.96 of costs.
    The next process calculated again as 84895fa35a8a, because the code fingerprint had changed between the two processes
    (209667bcb8cf73dd -> e58cf05e8eaa35c4: other engineers were editing calculation sources). A third process with the same
    fingerprint reused 84895fa35a8a (0.93 s process wall).
  - shasum of 6af032d47cd7 and 9c86c59aa60b (record and head) before and after: all OK (unchanged).
  - get_result 9c86c59aa60b, `stale`: engine null; reasons:
    - NOT_RECORDED;
    - exit kinds not recorded;
    - may: ATM;
    - may: stored in part;
    - "Its period has no end date, and 4 sessions were stored after its last one (2026-12-04)."
  - get_result 84895fa35a8a: stale null. list_research: total 44 (41 + 3 new), 41 stale.
  - TestClient: /api/lib/results/9c86c59aa60b stale equals get_result's. /api/lib/results/20dbd65b6e8a stale null,
    asked_again [the repeat]. /api/lib/entries: 44, 41 stale.
- Library cost: entries() over the 41 records, first call 0.323 s (each record parsed once), then 0.008 s.
- The 41 snapshot records are all stale. Reason counts:
  - 39 no engine recorded; 2 at 7.1.0;
  - 33 open-ended with 4 sessions added since 2026-12-04;
  - 28 exit kinds not recorded; 28 may: ATM; 17 may: stored in part;
  - 4 may: not-evaluable; 1 outcome spans sessions.
- Older runs: load_result over the 152 result.json in the snapshot gives a drawdown notice on **50 of 152**, the same count
  the auditor reported (50 of 152 differ). Example 00244924d697: stored -0.19% (-$194); from the capital -0.56% (largest fall
  -$555).

## Effect on stored results
- No stored record or head is rewritten. `stale` and `notices` are worked out on reading.
- New results:
  - The id formula gains the code fingerprint, so a plan run after this change gets a new id beside any stored one, once.
  - New records carry `data_fingerprint` and `code_fingerprint`.
  - Repeats add `<id>.asked.jsonl` beside the record.
- In a development tree, any edit to a calculation source makes the next identical request calculate again (a new record).
  That is the brief's rule; tonight many such edits are happening.

## NOT done / not verified
- Task 5 / profile 4a: worker affinity lives in plan/worker.py (Pool._idle). Not mine, not done.
- The FIXES table covers fixes A, B, C1, w2-ED and the 7.1.0 history.
  - Left out: C2's data fixes (legacy and derived data only), D (API), E (bridge), and R2.
  - R2 changed 5 of 19 study results without a version bump; I could not find a decidable test, and its fix has no version
    to hang it on.
  - fixes/B says 6af032d47cd7 has an outcome spanning sessions. plan/stats.horizon gives 1 for its measure (change from the
    previous close to today's), so the table does not flag it. Not resolved which is right.
- Staleness cannot see corrections of data INSIDE a closed period: the data mark covers a whole symbol, and older records
  hold no mark. New records store `data_fingerprint` for later use.
- Cards (/card, group cards) carry no `stale`; their entries and result views do.
- No frontend change: the pages engineers must render `stale` / `asked_again` / run `notices`.
- The MCP annotation idempotent_hint=True stays on every tool. For `lab` it is not accurate, but test_v13_int_tools pins it.
- Futures plans are not answered from the store before calculating (their bars' fingerprint comes from the run).

## PATCHES FOR OTHERS
T1. backend/tests/test_v13_fix_e_toolkit.py. Reason: the toolkit stores through `create` and never replaces a record.
  - old: `    monkeypatch.setattr(kit.results, "save", boom)` new: `    monkeypatch.setattr(kit.results, "create", boom)`
  - old: `    assert kept["question"] == "same engine" and` new: `    assert kept["question"] == "older engine" and`
T2. backend/tests/test_v12_library.py line 261. Reason: `stale` holds engine versions and session counts, not figures of
    the result.
  - old: `"unconfirmed", "headline", "neighbours", "check")) == []`
  - new: `"unconfirmed", "headline", "neighbours", "check", "stale")) == []`
T3. backend/tests/test_v11_posteval_withheld.py line 37. Reason: get_result carries `stale` (the contract) and `stale_next`.
  - old: `SHOWN = ("plan", "question", "created")`
  - new: `SHOWN = ("plan", "question", "created", "stale", "stale_next")`
T4. backend/tests/test_v12_tools.py, in test_a_result_run_again_names_the_one_it_was_run_again_from_and_never_itself.
    Reason: running again stores a NEW record beside the old one.
  - old:
    `    same = tk.run_again(old)`
    `    assert same["result_id"] == a["result_id"] and "run_again_from" not in stored(tk, a["result_id"])[0]["origin"], "the same data: the same result"`
  - new:
    `    same = tk.run_again(old)`
    `    # V13: running again always calculates and stores a NEW record beside the old one, which stays exactly as it was`
    `    assert same["result_id"] != a["result_id"] and stored(tk, same["result_id"])[0]["origin"]["run_again_from"] == a["result_id"]`
    `    assert "run_again_from" not in stored(tk, a["result_id"])[0]["origin"] and stored(tk, a["result_id"])[1] == old`
  - Also drop "On unchanged data the id is the same, so there is nothing to name;" from its docstring.
C1. backend/strata/config.py (lead). Reason: w2-ED changed settled-trade figures (cents) and price-age rules without a version
    bump, so records stored by 7.2.0 before ED cannot be told apart.
    - Change: `ENGINE_VERSION = "7.2.0"` -> `"7.2.1"`, with a history line naming ED's fixes.
    - plan/affected.py already holds the three 7.2.1 entries. They apply once the version moves.
F1. backend/strata/futures/tools.py `store_record`. Reason: it replaces a same-id record, and its id omits the engine.
  - old: `    ResultStore(Path(results)).save(rec["result_id"], rec, head)`
  - new: `    ResultStore(Path(results)).create(rec["result_id"], rec, head)  # V13: never replaces a stored record`
  - In `run()`, the id should be
    `RS.plan_id(node, raw["series"]["fingerprint"] + "|engine " + ENGINE_VERSION + (f"|code {T.code_fingerprint()}" if T.code_fingerprint() else ""))`.
W1. backend/strata/plan/worker.py (profile item 4a). Reason: related batch plans should go to one worker. Pool.run would
    need a `prefer` key (for example symbol + period + expiration rule) that picks the idle worker that last ran that key;
    toolkit.run_backtests could then pass it.
U1. Pages (frontend owners). Show `stale.reasons` on library entries and the result page, offer run-again when
    `stale.can_rerun`, list `asked_again` on the result page, and show the run page's `result.notices`.
