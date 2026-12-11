# Review 2, key "surface": routes, pages, the Mac application's update paths (frozen code at cb69adb)

The 30 minutes were spent mostly on (1) and (2). (3) was checked for the Account page only. No futures result exists in the
sandbox library and the futures sample is not in the sandbox, so no futures page was compared with its API answer.
Sandbox server: port 8861, data folder sandbox/review2-surface. It has been stopped. Scripts and outputs are in this folder.

## Findings (reproduced)

### S2-1 (high): saving a rule set wipes every saved rule set when account/rule_sets.json cannot be read
backend/strata/api/account_api.py:103-125 (`_load` returns {} on a ValueError; `save_rule_set` / `delete_rule_set` then `_save` the whole dict).
Reproduction: ruleset_repro.sh (synthetic). A file holding two sets plus one trailing comma: GET /api/account/rule-sets lists
`saved: []` and gives no warning. A PUT of "New" then replaced the file. It held only "New"; "My 50K" and "My 100K" were gone.
The correct result is that the save is refused and the file is left untouched (or the unreadable file is kept aside first).
Fix: `_load()` should tell a missing file apart from an unreadable one. When the file is unreadable, the write paths raise
HTTPException(409/500) with the file's path and leave it alone (or first rename it to rule_sets.json.unreadable-<time>). The GET
should report that the file cannot be read instead of listing nothing.
Minor, same lines: a PUT to an existing name replaces that set without any confirmation, and nothing on the page warns about it.

### S2-2 (medium): the Account page runs a different size than the one in its box, and the address records the wrong one
frontend/src/pages/v13/Account.tsx:94-101 (`go`): `run.mutate({... size: Number.isFinite(k) ? k : 1})`.
Reproduction: drive_size.out (steps_size.json, sandbox backtest 12c8f11b3093). With "1,5" typed in Size (a decimal comma), the
page ran size 1. It showed "the size — multiplies that" and a full pass-rate answer. The address became `...&size=1%2C5`.
When that address is opened, linkedQuestion sends Number("1,5") = NaN. NaN becomes null in JSON, so the server refuses with
"size must be...". One input gives two behaviours, and the first is an answer to a question the user did not ask. The
Monte Carlo section then sends size NaN (`ran.size`).
Fix: when Number(size.trim()) is not finite and above 0, do not run. Say that the size is not a number, as the link path
does. Never fall back to 1.

## Suspected, not reproduced (no time to prove)
- Futures import merges into an existing dataset with the same id without saying so (strata/futures/importers.py:144 `write_bars`
  merges: "the last copy of a timestamp wins"). The preview reads the file into a throwaway store and reports its quality
  alone. It does not say that NQZ2025 (or NQ.c.import) is already stored, or how many stored bars the commit will replace.
  The descriptor (source_file, source_tz, stamp) also becomes the last file's. Not run, because the sandbox has no futures
  store prepared.
- setAt (frontend/src/pages/v12/resultActions.ts:167) builds an object, not an array, when a path goes through a missing array
  index (`{...undefined}`). It matters only if planFields can offer such a path. Not examined.

## Attacked and found sound
- New routers sit behind the global middlewares (app.py remote_access_guard, cross_site_guard). Every request below was refused
  with 403: PUT rule set with Origin http://evil.example, Origin null, POST /api/futures/sample/load from
  http://127.0.0.1:5173, the lab holdout from another origin, and Host evil.example (DNS rebinding) (api_probe.sh).
- A cross-site form POST with text/plain is refused with 422: the JSON body models do not accept it. The account routes refuse
  size 1e400, balances of 1e308 and n_sims 1e7 with 422 and say why. Lab limit=-1 and limit=1e20 both return 200 (empty
  lab). page-of with ../ returns 404.
- Futures import: the filename is used only for its suffix, and the pending file is named by a uuid token. root goes through
  specs.get, contract and label are matched against SERIES_ID, and commit checks the token against TOKEN. I found no way to
  write outside the data folder.
- Rule set names are keys inside one JSON file, not paths. A slash is refused, and an encoded ../ gives 405.
- desktop._clear_stale_index_lock: I tested whether `git commit` waiting on its editor leaves .git/index.lock closed and aged
  (lock_repro.sh, scratch repository). With this git it does not: no lock exists while the editor is open. Not reproduced.
  Updates also require a clean tree (git status --porcelain --untracked-files=no) and ff-only, and _put_back uses
  `reset --keep`, which refuses to touch edited files. I found no way for the owner to lose work there.
- The withheld futures result_page returns without figures, equity or trades. The notes are filtered to ones without digits.
  The check carries only counts. Read in the code, not run on a record.
- No order or broker code: the only Alpaca trading host use is GET /v2/options/contracts (data/providers/access.py:196).
  sources.py:83 refuses /orders, /positions and the other trading paths. futures/providers.py makes no CNBC request: its only
  HTTP call is Coinbase public candles (line 144).
