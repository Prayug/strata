# The Mac application

## Strata 14 beside Strata 13

`Strata 14.app` is an application of its own. Put it wherever you like (Applications, the Desktop, Downloads) and open it
with a double click. If it was downloaded or sent to this Mac, macOS stops it the first time. Since macOS 15: press Done, then
System Settings, Privacy & Security, near the bottom Open Anyway. Before: Control-click it, choose Open, and Open again.

**One at a time.** Both use the same library, and only one Strata can have it open. Quit Strata 13 before you open
Strata 14, and Strata 14 before you open Strata 13: with **Quit and Stop Background Collection** in its menu when that is
there, otherwise with Quit. If Strata 13 is still running, Strata 14 says so, starts nothing and stops nothing: quit the other
one and choose Try Again. Strata 13 does not make this check. If you open it while Strata 14 is still working, it shows
Strata 14's pages; quit both and open Strata 13 again.

**What Strata 14 uses:** the Python environment and the library of the Strata in `~/Coding/strata`. (If yours is in another
folder, the window offers Locate.) Your research is there from the start, and what you save in Strata 14 goes into the same
library.

**What it does not change:** the Strata in `~/Coding/strata` and the installed application. Strata 14 carries its own code
and pages.

**A copy first.** Before Strata 14 opens your library for the first time, it copies your research (everything except the
market files). This happens once. About Strata 14 shows where the copy is: a dated folder in
`~/Library/Application Support/Strata 14/Backups`.

### Going back to Strata 13

Quit Strata 14 and open Strata as before. The library is the same one, with what you saved in Strata 14 in it. The market data is
shared as well: Strata 13 reads what Strata 14 has added, and goes on adding its own.

If you want your conversations, notes, runs and settings as they were before Strata 14, quit both and run this in Terminal, with
the folder that About Strata 14 names:

    cd ~/Coding/strata && backend/.venv/bin/strata restore "the folder" --force

It puts back the database and the other files of that copy. The conversations, notes, runs and settings made since are then no
longer in the library. The database that held them stays in the data folder, as `app.db.before-restore-` and the time. Results
saved with Strata 14 stay in the library, and Strata 13 lists them among its own. So does market data added since.

To look at the copy without changing your library, put it into an empty folder instead, and open that folder in Strata 14 with
**Choose Data Folder…**:

    cd ~/Coding/strata && backend/.venv/bin/strata --data-dir "an empty folder" restore "the folder" --force

To remove Strata 14, put the application and the folders `Strata 14` in `~/Library/Application Support` and `~/Library/Logs`
in the Trash. The copy of your research is in the first of the two.

## The data folder

**Choose Data Folder…** in the Strata menu opens a library that is somewhere else, for example on an external disk. A folder
that holds a Strata library is used as it is. An empty folder starts a new library, after a question. A folder with other
files in it, and a backup, are refused. The application remembers the choice; **Use the Usual Data Folder** goes back. It holds
for this application only: commands in Terminal go on using the folder named in the `.env` file.

When the folder is not there (a disk that is not connected), Strata makes nothing in its place. It says which folder is missing and
goes on by itself when the folder is back while it runs; otherwise choose Try Again, or choose another folder. An empty library is only
started without a question in a copy of Strata that never had one.

When the disk is full, or can only be read, Strata says which it is and changes nothing. A disk that was pulled out sometimes comes
back so that it can only be read: eject it and connect it again, and Strata goes on by itself.

The file `app.db` in the data folder keeps your conversations, notes, runs and settings. When it is missing and there is saved
research, Strata asks before it makes a new one.

## A made-up market, to try Strata out

On a Mac that holds no prices yet there is nothing to ask. For that there is a library with an invented market: SPY and QQQ by the minute since January 2023,
same-day SPY option trades since January 2025, and NQ and ES by the minute for one quarter. Choose **Choose Data Folder…** in the Strata menu and pick the
folder `Made-up market`. Everything works in it as with real prices. Every page, table and answer says that the prices are invented, for as long as the
file `MADE-UP MARKET.txt` lies in the folder. It is a library of its own: nothing in it reaches yours, and **Use the Usual Data Folder** goes back to that.
To make a new one (ten seconds): `backend/.venv/bin/python scripts/made_up_market.py "a new folder"`.

## Offline mode

With the line `STRATA_OFFLINE=1` in the `.env` file in Strata's folder, and after Restart Strata, Strata asks nothing of any other
computer: no downloads, no checks of a source or a key, no collection, no questions to an assistant that is not on this Mac, no
updates. Whatever would need the internet says so in one sentence and sends nothing. Everything stored on this Mac works as before.
Take the line out and restart to go back. The line also counts for commands in Terminal, in whatever folder they are typed.

## When Strata cannot start

| The window says | What to do |
|---|---|
| Another Strata is open | Quit the other one, then Try Again. Nothing was changed. |
| Strata is not completely installed | An update was cut off. **Finish the Update** finishes it (about a minute, with the internet). |
| Strata's Python environment is missing, does not work or is not complete | **Set It Up in Terminal** copies the one command it needs and opens Terminal: paste it, press Return, wait for "Setup complete", then Try Again. An environment that does not work is moved to a temporary folder first. |
| Strata's data folder is not there | Connect the disk and choose Try Again, or choose another folder. |
| Where is your Strata library? | Strata was used here before and its folder is gone. Choose the folder it is in now, or start with an empty library. |
| The disk is full | Make some room on it, then Try Again. |
| Strata's data folder can only be read | Eject the disk and connect it again, then Try Again, or choose another folder. |
| Strata may not write in its data folder | In Finder, choose Get Info for the folder and look at Locked and at Sharing & Permissions, then Try Again. |
| Your library's database is missing | Put the file `app.db` back in the folder, then Try Again. **Go On Without It** makes a new, empty one: your saved results stay. |

## For whoever builds it

- `macos/build.sh --candidate "OUT/Strata 14.app"` builds the separate application: identifier `local.strata-research.Strata14`, arm64 and x86_64,
  ad-hoc signature, `backend/strata`, `backend/pyproject.toml` and `frontend/dist` in `Contents/Resources/strata`. It refuses built pages that are older
  than their sources (`--pages DIR` names other ones). `--installed FOLDER` names another installed copy than `~/Coding/strata`.
- The code is not run from inside the application. At the first start it is copied to `~/Library/Application Support/Strata 14/Code/<stamp>` and runs
  there: macOS may open a downloaded application from a read-only place that is gone after Quit, and an engine that goes on
  collecting needs its code. Nothing is written into the application, so its signature stays valid.
- The engine gets `PYTHONPATH` (the carried code), `STRATA_HOME` (the installed copy, for `.env` and `data`) and `STRATA_FRONTEND_DIST`.
  `GET /api/health` answers with `home`, the folder whose code it runs, and the application neither uses nor stops an engine with another one.
- Nothing is updated or rebuilt from inside it: a newer one is a new application.
- An update writes down what it is about to do (`.git/strata-update.json`) and removes the note when it is done, which is how one that was cut off is
  recognised. `python -m strata.desktop update` finishes it as well.
- What is said of a full or read-only disk is in `backend/strata/core/disk.py`: the window (`desktop where`), every route (507), commands and a
  server that waits for its folder use the same words. `strata init --new-database` goes on without a missing `app.db` in Terminal.
- Checked by `backend/tests/test_v14_candidate.py`, `test_v14_data_folder.py`, `test_v14_offline.py` and `test_v14_round2_offline.py`, and on test copies of the application by
  `macos/lifecycle_test.py` (the scenarios whose names start with `carried_`, `engine_of_another_copy`, `stub_data_folder`, `stub_empty_library`,
  `stub_update_that_was_cut_off`, `stub_python_environment`, `stub_library_that_cannot_be_opened`, `stub_restart_works` and `real_library_that_cannot`).

# What V13 changed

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
  open (lsof, or `/proc` on Linux); otherwise the dialog says which of the two is the case, or that it could not be found out.

## Rebuild the Application (macos-app-3)

`build.sh --swap DEST --after-pid PID --open --note FILE`: whatever ends the swap before the new build is in place (a
copy that fails, a folder that cannot be written, an application that does not close in two minutes), the earlier
build at DEST is opened again and the reason is written to FILE (`~/Library/Application Support/Strata/rebuild-failed.txt`).
The application shows it once at its next opening and removes it.

## A data folder that is not there (macos-app-4)

`desktop where` refuses a data folder named in `STRATA_DATA_DIR` that does not exist: the window says "Strata's data folder is
not there", names the disk when the folder is under /Volumes, and starts no engine, so nothing empty is created in its place.
Since V14 the default `<checkout>/data` is created by a first start only when no library was ever opened from this copy; a
running engine whose folder goes away makes nothing in its place either. In a terminal, commands still create the default folder; none of them
creates a folder that `.env` names and that is not there, except `strata restore`.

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
