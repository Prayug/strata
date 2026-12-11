# w9-libwarm: warming up the library listing after a start

Patch: <scratch>/libwarm/libwarm.patch (sha256 e1388e01036de869..., 467 lines). It changes 2 files and adds 1 test file: `strata/api/app.py`, `strata/plan/library.py` and `tests/test_v13_fix9_library_warm.py`. I checked it with a dry run against the repository; applying it to a clone gives files byte-identical to my copy.

Apply from <repo>/backend:

    patch -p0 < <scratch>/libwarm/libwarm.patch

GNU patch prints "Ignoring potentially dangerous file name /Users/..." for each file. That is expected: it then uses the relative name.

I did not change ENGINE_VERSION, plan/affected.py, the code fingerprint, the changed-source refusal, or anything in the data folder. I did not use option (2), the disk cache.

## What I measured first

I profiled one cold listing in-process on my copy of the owner's library (sandbox `libwarm`: 41 results, 82 files). The parts are:
- the first record's staleness facts: 0.36 s. Most of that is building the SPY strike ladder (`_listed_ladders`, 0.28 s, a Python loop over 340,690 index rows).
- the other 40 records' facts: ≤ 27 ms each, 0.70 s for all 41 records.
- `subtitles`: 0.23 s.
- `_db_entries`: 0.02 s.
- `_all` once everything is cached: 0.02 s.

The time goes into two memos that already exist: AF `_kept` (with `_ladders` and `_sessions`) and library `_heads` / `_facts_of_file` / `_subs`. Once a request has filled them, the next listing takes 10-20 ms.

## What changed

1. **`strata/plan/library.py`**
   - New `warm()`. It runs the same functions a listing runs, in the same order, into the same memos. For each head it calls `stale_of(rid)`, exactly as `_result_entry` does. For each record file it calls `_record_facts(p, sig)`, exactly as `subtitles` does. Then it calls `_all()` and throws the result away.
   - New `start_warm()`. It runs `warm()` in one daemon thread named `strata-library-warm`. It claims the single slot under a Condition *before* the thread starts, so there is no gap in which a request can miss it. A second call returns None.
   - New `_await_warm()`, called at the top of `_all()` (listing, group, neighbours of a result view) and of `stale_of` (result view, card, futures view):
     - It returns at once unless another thread is warming.
     - Otherwise it waits on the Condition until the warm-up ends (at most `WARM_WAIT_SECONDS = 60`), so the request's work is not done twice.
     - The warm thread does not wait on itself.
     - No route holds a lock while the warm-up runs. Routes that do not read the library never wait.
   - **On an exception** the warm-up logs it, counts it in `_warm["failed"]` and empties every memo the listing fills (`clear_cache`, `_facts_of_file`, `_subs`). Then it releases the waiters. A request then works everything out as it does today. The exception does not reach the server, because the thread catches it.
   - **New `stop_warm()`.** It sets an Event. The warm-up looks at it between two records, stops, and empties its memos the same way.
2. **`strata/api/app.py`**
   - The lifespan marks a warm-up as due after a successful `startup()`. That includes the standby path, once the other copy has gone.
   - `STRATA_LIBRARY_WARM=0` switches it off.
   - The first `/api/health` that arrives over a socket starts it. The in-process TestClient is recognised by `peer.in_process` and never starts it. The check and the clear of "due" happen under a lock. The start is added as a `BackgroundTasks` task, which Starlette runs **after** the health answer has been sent.
   - On stop, the lifespan clears "due" and calls `stop_warm()` before anything else.
   - The tool server, pool workers and imports never start it, because they do not serve this app's `/api/health`. Importing `strata.api.app` or `strata.plan.library` starts no thread; a test checks this.

**Why no answer can change.** Every answer is still built by the unchanged route code from the same memos:
- The warm-up fills each memo entry by calling the same function with the same arguments a request would use. Each memo keeps its own keys and invalidation (file size, mtime, store root, engine version; 30 s for sessions and ladders).
- The warm-up only decides *when* an entry is first filled: at the first health answer instead of at the first listing.
- That timing is not new. Today the entries are filled once by whichever request comes first and then kept: the engine-reason facts until the file changes, sessions and ladders for 30 s.
- The health route's signature gained `request` and `background_tasks`. Neither appears in the schema: the `/openapi.json` sha256 is identical before and after (5ed77ccc52aa...).
- The health body is built by the same unchanged code.

## Proof

**(a) Byte-identical bodies.** For each run I captured 190 bodies on my copy of the owner's library (sandbox `libwarm`), each with its status:
- 37 listings: home `limit=12&offset=0`; Library `limit=500&offset=0`; the default; pages 50/50/50, 200/200 and 1000; `kind=` study, backtest, conversation, notebook, run, result and all; 11 `q=` searches, alone and with `kind=backtest`.
- 71 `/api/lib/groups/<gid>`, one per group.
- 41 `/api/lib/results/<id>`, one per stored result.
- 41 `/api/lib/results/<id>/card`.

Results:
- Original code, asked at the instant health answered: 190 bodies, the reference.
- Patched, asked instantly: 190/190 identical.
- Original, asked 5 s later: 190/190 identical.
- Patched, asked 5 s later: 190/190 identical.
- Sandbox `perf`, original vs patched: 190/190 identical.
- In all 20 timing runs (both versions), the first listing's sha256 was the same: ea252f6d795b...

Manifests (sha256 per URL) are in `<scratch>/libwarm/{before_now,after_now,before_later,after_later,perf_before,perf_after}/manifest.json`. Bench script: `libwarm/tools/bench.py`.

**(b) Times.** Each run is a fresh `strata.cli serve` process on port 8852 against sandbox `libwarm`, with STRATA_NO_DOTENV=1, STRATA_OFFLINE=1, STRATA_SECRET_STORE=file and STRATA_COLLECTOR=0. Health was polled every 5 ms. The listing asked for is the home page's `/api/lib/entries?limit=12&offset=0`. Medians, with (min-max):

| | before (original code) | after (patched) |
|---|---|---|
| process start → /api/health answers (n=10) | 0.495 (0.487-0.653) | 0.513 (0.502-0.546) |
| listing asked the instant health answers: health → answer (n=5) | 0.854 (0.851-0.865) | 0.866 (0.838-0.888) |
| listing asked 1 s after health: the request itself (n=5) | 0.868 (0.842-0.895) | **0.011 (0.010-0.014)** |
| same, health → answer (n=5) | 1.878 (1.852-1.905) | 1.020 (1.013-1.021) |

An earlier, independent batch gave the same picture:
- before: 0.886 / 0.966 s
- after: 0.925 / 0.011 s
- start → health: 0.534 vs 0.599 s in that batch, and 0.510 vs 0.528 s in a third batch of n=8.

The start → health difference is within the machine's noise; other agents were measuring at the same time, load average 3-5. Nothing in the patch runs before health answers. Raw lines are in `libwarm/tools/times_final.txt` and `libwarm/tools/times.txt`.

- Asked the instant health answers, the listing takes as long as before. It waits for the warm-up, which can only start once health has answered and needs about 0.85-0.95 s. It does not repeat the work, and it is not slower.
- Asked 1 s after health (or later), it is answered in about 10 ms instead of about 0.95 s.
- In the Mac app, the web view loads and runs its scripts after health before it asks for the listing, so the warm-up gets that head start.

**(c) A request during the warm-up waits; nothing is done twice.** `test_a_request_during_the_warm_up_waits_for_it_and_nothing_is_worked_out_twice`:
- `engine_reasons` is slowed to 0.4 s per record.
- A listing and a result view arrive while the warm-up is on its first record.
- Both are answered only after the warm-up ends, with bytes equal to the cold answers.
- Each record's facts were worked out exactly once: `{id: 1}` for all three.

**(d) A result stored after the warm-up.** `test_a_result_stored_after_the_warm_up_is_listed_with_its_out_of_date_state`:
- Two results are stored after the warm-up: one from engine 6.0.0, one with no engine version.
- The next listing shows both with their `stale`, and it is byte-equal to a cold listing.
- A record rewritten after the warm-up is judged again by the existing size/mtime invalidation.

**(e) Shutdown.** SIGTERM to process exit, n=5 each:

| SIGTERM sent | before | after |
|---|---|---|
| the instant health answered (the warm-up is on its first record) | 0.194-0.207 s | 0.359-0.377 s |
| 0.5 s after health | 0.196-0.249 s | 0.190-0.259 s |

Exit status is -15 in every run, before and after: uvicorn re-raises the signal. Raw lines are in `libwarm/tools/stop_final.txt`.

- The thread is a daemon, and the lifespan asks it to stop after the record it is on.
- Once the first record is done, a stop costs exactly what it did before.
- **Not fully met:** a stop that arrives during roughly the first 0.4 s after the first health answer takes about 0.2 s longer (0.36-0.38 s instead of 0.19-0.21 s, n=5). In that window the warm-up is inside its first record, building the SPY strike ladder.
- I traced the extra time: each lifespan step itself takes 0 ms, but the event loop is slow to resume between steps while that thread is busy. Lowering `sys.setswitchinterval` to 0.5 ms did not help. Importing the shutdown's modules in advance removed about a third of it.
- Removing the rest would mean changing `_listed_ladders` in affected.py, which I was told not to touch.
- The process never waits for the warm-up: a 30 s warm-up in a subprocess does not keep it from exiting (test).

**No writes.** I listed every file in the sandbox (name, size, mtime) before and after a start, a 2 s wait and a stop.
- Both versions touch the same files: `instance.json`, `server.lock` and the folder itself.
- SQLite's `app.db-wal` (0 bytes) and `app.db-shm` stay behind after any start in which the listing was read. The original code does this too (original + one listing: 2 files left; original with no request: 0).
- Because the warm-up reads the listing at every start, those two files now stay behind at every start. The home page already asks for the listing at every start of the app, so in practice this does not change.
- The warm-up itself opens nothing for writing. `market/` and `plan_results/` are unchanged.

**(f) Tests.**
- `tests/test_v13_fix9_library_warm.py`: 11 tests, all pass. They cover the same memos and bytes, a request waiting during a slowed warm-up, a failed warm-up leaving no memo, a failing thread stopping nothing, a result stored afterwards, the TestClient never warming, the first socket health starting it once and after the answer, switched off and standby, no thread on import and no delayed exit, a stop between records, and the lifespan asking it to stop.
- Test files touching plan/library, plan/affected, the lib routes, `/api/health` and the server start (21 files, plus test_v121_server, test_v13_fix_d_forwarded_peer and every file that asks `/api/health`): 490 passed, 5 skipped, 0 failed.
- That run first failed one test, `test_v6_security::test_a_container_published_on_loopback...`. It reads `../docker-compose.yml`, which my copy did not have; after I copied that file next to the copy it passed.

**Full suite** in the copy (`pytest -p no:warnings --timeout=900`): - The total is 4890 passed + 298 skipped = 5188. That is the repository's 4904 + 273 = 5177 plus the 11 new tests.
- **First run, as copied:** 4756 passed, 298 skipped, 134 failed, in 6 min 8 s. All 134 failures came from my copy lacking the repository's sibling folders:
  - `test_v11_entrypoint` (130): it needs `../scripts/docker-entrypoint.sh`.
  - `test_v13_mac_app` (3): it needs `../macos/build.sh`.
  - `test_v10` (1): it needs `../docs/v10_evidence`.
- **Rerun of those 3 files** after cloning `scripts/`, `macos/`, `docs/` and `Dockerfile` next to the copy: 189 passed, 0 failed.
- **The extra skips** (298 vs 273) are tests that look for the owner's library at `../data`. I put an APFS clone of my sandbox there and ran those 6 files: `test_v12_library`, `test_v12_compare`, `test_v12_insight`, `test_v11_audit_levels`, `test_v12_plan_execution` and `test_v8`. All passed but 1 skip in test_v8 (it needs the real market history).
- **Net:** 0 failures attributable to the change.
- **The repository moved on while I worked.** Commit 67c9ca1 changed `strata/ai/claude_code.py` and added `tests/test_v13_fix9_figures_dates.py`. `app.py` and `library.py` are unchanged there. The patch contains only my 3 files and dry-runs cleanly against the current tree. The suite above ran on the tree as I cloned it at 09:45, without commit 67c9ca1.

## What I did not do, and why
- **No disk cache (option 2).** Option (1) gives the 1-s-later case about 10 ms. The instant case cannot be helped by any warm-up that may start only after health answers. A disk cache would need every input of `facts_of` proven as a key (record, engine version, code fingerprint, the option-bar index and stored sessions of each symbol). It would also mean writing to `<data>/cache/`. That is not justified for the remaining case.
- **Nothing in affected.py changed.** So the ladder build (0.28 s) and the double JSON parse of each record (`facts_of` and `_record_facts` each read the file) remain. They are the cost the warm-up hides.
- **The residual 0.2 s shutdown delay** in the first ~0.4 s is explained above.
- **The memo is not made to persist beyond its current rules.** Sessions and ladders are still kept 30 s; an entry that expires is worked out again on demand, as today.
