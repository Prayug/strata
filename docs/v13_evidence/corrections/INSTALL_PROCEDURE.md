# Updating the owner's installed /Applications/Strata.app at the end of V13: the procedure

Written by w2 M-mac-app, 2026-12-11. Nothing in it was run against the installed application, its engine (port 8765) or the
real data folder: every command below is for the lead engineer to run at the end, in this order. Facts marked "read" were
read without touching the installed copy (source map maps/macos-app.md, written earlier tonight, and commands on the
working tree); facts marked "check" must be read again at the time, because other engineers are still changing the tree.

## What is true now (read)

- `/Applications/Strata.app`: build 20261210.1331, built from macOS sources whose stamp was `fe85582235902e45`. Its Info.plist
  `StrataCheckout` is `<repo>`: the application holds no Strata code; it runs the engine,
  every worker, every Claude Code tool server and the interface straight from this working tree.
- Its engine: pid 70765 on port 8765 since 2026-12-10 13:31:46, started by the application, when-closed = stop (so
  Command-Q stops the engine).
- The stamp of the macOS sources now (after tonight's macos-app fixes): `1aeb497c01a12f91` (`python -m strata.desktop stamp`
  at 05:19). It differs, so the application must be rebuilt to get the V13 fixes of the application itself (the banner
  that says Strata's files changed, the note after a failed Rebuild swap, the steps of a failed Update on screen, the
  data-folder sentence, Try Building Again, Install the Research Tools).
- `backend/pyproject.toml`, `frontend/package.json` and `frontend/pnpm-lock.yaml` did not change between 6411a65 and
  e526ec0 (`git diff --stat 6411a65 HEAD -- ...` printed nothing). Check this again against the final commit.
- `backend/.venv` was made by uv, has NO pip, and holds the extras dev, mcp and ml. uv: `/opt/homebrew/bin/uv` 0.9.27.

## Never

- `scripts/setup.sh` on this Mac (it installs `backend[dev]` only, so it would leave no mcp and no ml unless the patch for
  it in fixes/w2-M-mac-app.md is applied; the shell's uv 0.10.12 also stops at the existing .venv).
- A signal to the application or its engine; `kill` of anything on port 8765.
- A second `strata serve` on `data/`.
- `macos/build.sh --install` while the owner's Strata is still open (it works, but the open copy then runs from a bundle
  that was moved aside and deleted until it is quit; do it with Strata quit, step 4).
- `pnpm build` or `strata.desktop interface` while the owner's engine runs (it swaps `frontend/dist` under it).

## The sequence

### 0. Before anything (check, read-only)

```bash
cd <repo>
git status --short                      # must be empty: everything committed (the orchestrator commits)
git log --oneline -1                    # note the commit: it is the one being installed
git diff --stat 6411a65 HEAD -- backend/pyproject.toml frontend/package.json frontend/pnpm-lock.yaml   # empty = no install step
backend/.venv/bin/python -c "import strata, mcp, sklearn; from strata.config import ENGINE_VERSION; print(ENGINE_VERSION)"
cd backend && STRATA_NO_DOTENV=1 .venv/bin/python -m strata.desktop stamp && cd ..
/usr/libexec/PlistBuddy -c 'Print :StrataSourceStamp' -c 'Print :CFBundleVersion' /Applications/Strata.app/Contents/Info.plist
df -h <repo>  # room for an APFS clone of data/ (a clone takes almost no room, but needs some)
```

Also run the tests that concern the Mac application (they use stand-ins only):
`cd backend && .venv/bin/python -m pytest -p no:warnings -q tests/test_v121_desktop.py tests/test_v121_server.py tests/test_v121_claude.py tests/test_v13_mac_app.py`
(271 passed at 05:12 tonight). And, optionally, `git diff 6411a65 HEAD --stat -- backend/strata/core/db.py backend/strata/api/db.py backend/strata/data`
to see whether V13 changes what is stored in the data folder (if it does, step 3 is not optional).

If the pyproject diff is NOT empty: `/opt/homebrew/bin/uv pip install -p backend/.venv/bin/python -e 'backend[dev,mcp,ml]'`,
then the import line above again. Do it in step 3 (with Strata quit) when it upgrades a package the engine uses.

### 1. Tell the owner, and decide the version label

Until step 5 the owner's open Strata runs whatever is in the tree for every new calculation and question (finding
macos-app-1; the new fingerprint check protects only engines started after it is installed). Ask the owner not to run
anything until the restart. If the application should say 13 in its About box and log, change `VERSION="12.1"` in
`macos/build.sh` line 27 and commit it before step 4 (the stamp changes with it; that is expected).

### 2. Keep the earlier application, so that going back is one command

```bash
mkdir -p ~/Strata-backups
/usr/bin/ditto /Applications/Strata.app ~/Strata-backups/Strata-12.1-20261210.1331.app   # reads /Applications, writes only the backup
```

### 3. The owner quits Strata; the data folder is copied

The owner chooses Strata ▸ Quit Strata (Command-Q). With when-closed = stop the engine ends within about a second; if a
question or a calculation is still running Strata asks first. Check that nothing holds the folder any more:

```bash
lsof -nP -iTCP:8765 -sTCP:LISTEN || echo "port 8765 is free"
cd <repo> && mkdir -p backups && cp -Rc data backups/data-before-v13   # an APFS clone, seconds
```

If port 8765 is still taken after 30 seconds, stop here and ask the owner (the engine was kept running on purpose, or
another Strata is open); do not signal it.

### 4. Build the interface and the application, with Strata quit

```bash
cd <repo>/backend && STRATA_NO_DOTENV=1 .venv/bin/python -m strata.desktop interface
#   one JSON line: "state" must be "built" or "current". "kept"/"missing" = the build failed: read "detail", fix, run again.
cd <repo> && macos/build.sh --install
#   builds in macos/build.noindex (about half a minute), swaps /Applications/Strata.app by two renames, sends no signal.
#   Expected last lines: "build.sh: the new application is in place at /Applications/Strata.app" and no
#   "Strata is open now". A non-zero exit leaves the earlier application in place (put back by build.sh).
/usr/libexec/PlistBuddy -c 'Print :StrataSourceStamp' /Applications/Strata.app/Contents/Info.plist   # = the stamp of step 0
```

### 5. The owner opens Strata

What the owner sees: the Strata window with "Starting Strata…" for a few seconds (longer on the first start of V13 if it
changes what is stored: the engine applies that on its first start), then the Library page. No dialog is expected. If
the interface was not built in step 4 the window shows "Preparing Strata's interface…" for about half a minute first.

### 6. Verify (read-only)

```bash
tail -n 30 ~/Library/Logs/Strata/launcher.log
#   "==== Strata <version> (<build>) opened", "started the engine: process N on port 8765", "the engine answers after … s",
#   "the page is shown: /", and no "FAILED:".
curl -s http://127.0.0.1:8765/api/health        # the new engine_version and a "started" of a minute ago
curl -s http://127.0.0.1:8765/api/desktop | /usr/bin/python3 -c 'import json,sys; print(json.load(sys.stdin)["code"])'
#   {"started": "<16 hex>", "now": "<the same 16 hex>", "changed": false, "sentence": ""}
```

In Strata ▸ Check for Updates…: "The engine is running the code that is on this computer.", "The interface is built from
the current sources.", "The Strata application matches its source." (and the copy line: same as GitHub's, or ahead of it
when the V13 commits are not pushed). No "Claude Code's research tools" row (it appears only when mcp is missing).

## If it goes wrong: how to go back

- The application will not open or misbehaves, the engine is fine: quit it, then
  `rm -rf /Applications/Strata.app && /usr/bin/ditto ~/Strata-backups/Strata-12.1-20261210.1331.app /Applications/Strata.app`
  and open it. The 12.1 application works with the V13 engine (it ignores the new fields; a missing data folder is then
  shown in the older, longer wording).
- The engine does not start (the window names the reason; View Logs shows `~/Library/Logs/Strata/engine.log`): quit
  Strata; go back to the code of the last good commit only with the owner's agreement and only by the orchestrator
  (`git` is not ours tonight); if the first start changed the data folder and that is the problem:
  `mv data data-v13-failed && cp -Rc backups/data-before-v13 data` with Strata quit.
- Nothing rolls anything back by itself. Keep `backups/data-before-v13` and `~/Strata-backups/` until the owner has used
  V13 for a while.

## Not verified

- The real swap into /Applications has never been run by a test (lifecycle and unit tests use test copies and folders
  in the scratchpad). `build.sh --install` was not run tonight.
- Whether V13 changes the stored data: not checked by this engineer (see the optional diff in step 0).
- The owner's Claude Code sign-in was not looked at.
