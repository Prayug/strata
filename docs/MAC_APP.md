# The Mac application: what V13 changed

The application (`macos/`) and its Python helper (`backend/strata/desktop.py`) are described in the README (V12.1). V13
corrects the seven defects of the application's audit. Each is pinned down by a test that runs without the real
application (`backend/tests/test_v13_mac_app.py`, `backend/tests/test_v121_desktop.py`) and, where the application itself
acts, by a lifecycle scenario on a test copy (`macos/lifecycle_test.py`).

## The code a running engine's workers run (macos-app-1)

Strata runs from the working tree. A running engine starts each calculation in a new Python process and each Claude Code
question with a new tool server, and those import whatever is on disk at that moment: after an edit, a pull or an
update, they would run other code than the engine and store their results under the engine's version.

- When the server starts it records a fingerprint of the code it loaded (16 hex characters over the path and contents
  of every `.py` file of the `strata` package; a file only saved again does not change it) in its environment
  (`STRATA_ENGINE_CODE`), so every process it starts inherits it (`desktop.remember_engine_code`, called when
  `api/desktop_api.py` is imported with the routes).
- `desktop.code_check()` lets a worker or a tool server compare the code it finds with the engine's, and gives the
  sentence to answer with when they differ ("Strata's files changed after its engine started … Nothing was calculated.
  Restart Strata …"). Wiring it into the job worker, the tool server and the result cache key is in
  `api/jobs.py`, `mcp_server.py`, `ai/claude_code.py` and `api/launch.py`, which belong to other parts of V13; until those
  patches are applied a changed tree is reported (below) but not refused.
- `GET /api/desktop` carries `code: {started, now, changed, sentence}`. The application asks for it about once a minute
  and, when the files changed, says so in the line above the page with a **Restart Strata** button (for an engine
  started in a terminal: restart it there).

## Update (macos-app-2, macos-app-6)

- When installing what the new version needs fails (the engine's Python packages, or what the interface is built with),
  the copy is put back to the commit it had (`git reset --keep`) and Strata starts as before; the dialog names the step
  and what it said, and Update is offered again. Packages already installed for the new version before the failing step
  are kept, and the sentence says so. If even putting back fails, the sentence gives the one command left to run.
- When only the interface build fails, the copy stays on the new version (the engine can start) and the dialog says
  the interface shown is the earlier one.
- Every failed step and its reason are shown in the dialog (they used to reach the log only), and the reason of a merge
  that fails is in the sentence.
- A `.git/index.lock` left by a git that was ended is removed when it is older than ten seconds and no program has it
  open (lsof); otherwise the dialog says which of the two is the case.

## Rebuild the Application (macos-app-3)

`build.sh --swap DEST --after-pid PID --open --note FILE`: whatever ends the swap before the new build is in place (a
copy that fails, a folder that cannot be written, an application that does not close in two minutes), the earlier
build at DEST is opened again and the reason is written to FILE (`~/Library/Application Support/Strata/rebuild-failed.txt`).
The application shows it once at its next opening and removes it.

## A data folder that is not there (macos-app-4)

`desktop where` refuses a data folder named in `STRATA_DATA_DIR` that does not exist (only the default `<checkout>/data`
may be created by a first start): the window says "Strata's data folder is not there", names the disk when the folder is
under /Volumes, and starts no engine, so nothing empty is created in its place. A server started from a terminal still
creates it (that check belongs to `cli.py`/`core/single.py`).

## Claude Code's research tools (macos-app-5)

Check for Updates shows a row "Claude Code's research tools" when the package `mcp` is not installed, with **Install the
Research Tools** (`desktop install-tools`: the extras mcp and ml, with pip or, in a uv environment, uv). The changes to
`scripts/setup.sh`, `claude_code.status()` and the tool server's message belong to other parts of V13.

## A failed interface build (macos-app-7)

A remembered build failure (`frontend/node_modules/.strata-build/failed.json`) now also records which Node.js and pnpm
(or npm) it was made with: another Node.js or pnpm is tried again. While the memo still applies, Check for Updates no
longer offers a Restart that would not try again: it says the last build failed, why, and offers **Try Building Again**
(`desktop interface --retry`).

## How it was checked

- `backend/tests/test_v13_mac_app.py` (24 tests) and the updated `test_v121_desktop.py`, `test_v121_server.py`: stand-in
  repositories, stand-in pnpm/node, a pretend application bundle for `build.sh --swap`, a spawned worker for the
  fingerprint. All 24 new tests fail on the code before V13 (run on a copy in the scratchpad).
- `macos/lifecycle_test.py`: three new stand-in scenarios (files changed under the engine, a Rebuild whose swap failed,
  a data folder that is not there). On 2026-12-11 all 53 scenarios that were run passed, and so did the 3 new ones (the Claude Code scenario was left out).
- Not checked: the real swap into /Applications; an Update against GitHub; a Claude Code question end to end.
