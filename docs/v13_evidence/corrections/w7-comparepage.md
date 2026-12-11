# w7 comparepage: what was done (08:22 to 08:31, 2026-12-11)

Files edited: frontend/src/pages/v12/Compare.tsx, frontend/src/pages/v12/compare/util.ts, frontend/src/pages/v12/compare/Pairs.tsx,
new frontend/src/pages/v12/compare.css (imported by Compare.tsx). api.ts and format.ts were not touched.
Checks: `pnpm typecheck` clean; `backend/.venv/bin/python -c "import strata.api.app"` ok (the backend was not touched).
Scratch build: $S/dist/comparepage-w7. Sandboxes: $S/sandbox/comparepage-w7 and comparepage-w7b (both --with-library), servers
on 8863 / 8864 started from a COPY of the backend ($S/w7cmp/backend), both stopped at 08:30.
In that COPY only, library.compare_view was given (a) the origin fields of PATCH 1 below and (b) on 8863 with W7_STANDIN=1, STAND-IN
C-4 data (synthetic: one uncommon entry "+$535.00" and the sentence "STAND-IN SENTENCE: ...", and the second item marked as a run
again of the first). 8864 had no C-4 fields (today's behaviour).

## A11 (serious): the chart could not draw strategies 9-12 even with only four switched on. REAL, FIXED.
- Reproduced in code: `seriesColor(ids.indexOf(id))` gave places 9-12 no colour whatever was switched on; `beyond` counted over all.
- Root cause: colour fixed to the place in the ids; off state in React state only.
- Change: `colourSlots(ids, off)` (util.ts): the switched-on results take the palette in the order of the ids; an off result has
  none. `beyond` counts only switched-on results without a colour ("the last N switched on appear in the tables ... Switch some
  off to draw them"). The switched-off ids are kept in the address as `?off=a,b` (`readOff`, history replace, so Back still
  leaves the page); a link or reload shows the same comparison.
- Test: $S/w7cmp/util.test.ts (transpiled with the repo's tsc to $S/w7cmp/out, run with node): 9 checks, all pass. With
  colourSlots reverted to the old rule (colour = place in ids) 3 of them FAIL (seen: "got [0,1,10,11] want [0,1,2,3]").
- Seen fixed: 12 ids with 8 off (on: places 1, 10, 11, 12) on the sandbox page: four lines drawn, all four in the legend
  ($S/w7cmp/a11_equity.png); no "Only eight" note; clicking a toggle rewrote `off=` in the address.

## A5 page side (C-4) and origin labels. REAL, FIXED (C-4 read when present; origin needs PATCH 1).
- Reproduced on the sandbox: /compare?ids=12c6f24bce80,062080530bb0 (Strategy C full, and its common-sessions copy; full nets
  $2,672.00 and $1,964.00 from the server) said in "Which sessions made the difference?": "These two made exactly the same on every
  session they both traded: no session made a difference." The two labels said nothing of where each came from.
- Changes:
  1. When `uncommon_words` / `uncommon` are present, they are shown directly under the title, in both scopes (the default view
     included): the server's sentence, then one line per result with sessions > 0: "<name> on N sessions only it traded: +$X"
     (server figures, formatted only). Absent: nothing new is shown (today's behaviour).
  2. The page's own sentence: when the two are equal on every shared session but the server's full-history nets differ, it no
     longer says "no session made a difference"; it says "These two made exactly the same on every session they both traded,
     but not over each one's full history: A made +$2,672.00 and B +$1,964.00 after costs. The difference lies on sessions only
     one of them traded (said under the title); switch to "Each strategy's own full history" to see them." Only server figures
     are quoted; nothing is computed. When the nets are equal (or absent) the old sentence stays.
  3. Origin: each toggle and each line of "Each result on its own" carries "original (run again as B), engine 7.1.0, made 7 Dec
     2026" / "run again of A, engine 7.2.3, made 10 Dec 2026", from optional item fields `created`, `engine_version`,
     `run_again_from` (`originWords`, util.ts). When the server gives none of them (today), nothing is shown. Those fields do
     not exist in the compare view yet: PATCH 1.
- Tests: util.test.ts checks originWords for an original, a run again, and an item without fields (""). The sentence change was
  seen on both sandbox servers (text captured by drive.mjs). Stand-in C-4 seen under the title on 8863; absent on 8864.
- Not done here: the pair verdict sentence ("made exactly the same on every one, so there is no difference to test") is the
  server's; C-4 says the server stops saying "no session made a difference" (assistant engineer). The cost grid's as-run
  commission level (TRIAGE A5 last bullet) is not in the lead's list for this key: not done.

## D8: "Add or remove" left the comparison without remembering it. REAL, FIXED ON THIS SIDE (needs PATCH 2).
- Change: the link goes to `/library?pick=<ids>` (data-testid add-or-remove). The library's Compare button already goes to
  /compare?ids=<picked>, so once the library pre-ticks from `pick` the user comes back to the comparison with the new set.
- Seen: clicking it on the sandbox page went to /library?pick=055ff3d704f6%2C... (the library there ignores it until PATCH 2).
- The other half of D8 (skip the significance test when only costs differ; "no legs" for a put spread) is server side and not
  in the lead's list for this key.

## D1: the pair matrix had no scroll hint. REAL, FIXED.
- Change: `ScrollBox` (Pairs.tsx) wraps the matrix; a ResizeObserver compares scrollWidth with clientWidth; while wider it says
  "The table is wider than the page: scroll it sideways to see all N columns." (data-testid pair-matrix-scroll), always draws
  the sideways scroll bar (compare.css), and is a focusable labelled region so the keyboard can scroll it.
- Seen: 12 strategies at 1480 px: the sentence with "all 11 columns" appears. No unit test (layout only).

## Stored results affected
None: the page changes what it shows, not any figure, trade or count. No affected.py entry.

## NOT done
- The cost grid's as-run commission level (A5) and the D8 significance-test skip: not in this key's list.
- The address keeps commas of `ids` and `off` URL-encoded (%2C) after a toggle (URLSearchParams); it works, only looks longer.

## PATCHES FOR OTHERS
PATCH 1 (assistant engineer, backend/strata/plan/library.py, compare_view): give each compared item where it comes from.
old:
```
    subs = subtitles()  # each item's subtitle, so a legend tells two near-identical strategies apart (w5-shell PATCH 3)
    for it in out.get("items") or [] if isinstance(out, dict) else []:
        if isinstance(it, dict) and it.get("id"):
            it["subtitle"] = subs.get(str(it["id"]), "")
    return out
```
new:
```
    subs = subtitles()  # each item's subtitle, so a legend tells two near-identical strategies apart (w5-shell PATCH 3)
    by = {r.get("result_id"): r for r in recs}
    for it in out.get("items") or [] if isinstance(out, dict) else []:
        if isinstance(it, dict) and it.get("id"):
            it["subtitle"] = subs.get(str(it["id"]), "")
            # where it comes from (TRIAGE A5): the page labels "original" / "run again of X", the engine and the day from these
            r = by.get(it["id"]) or {}
            it["created"], it["engine_version"] = r.get("created"), r.get("engine_version")
            it["run_again_from"] = (r.get("origin") or {}).get("run_again_from")
    return out
```
(Records made before engine_version was stored give None: the page then omits the engine. If an older record keeps the engine
under another key, use that key here; the page reads only `engine_version`.)

PATCH 2 (library engineer, frontend/src/pages/v12/Library.tsx): pre-tick the backtests named in `?pick=` so that "Add or remove"
on the comparison comes back to it.
old: `import { Link, useNavigate } from "react-router-dom";`
new: `import { Link, useNavigate, useSearchParams } from "react-router-dom";`
old: `  const [picked, setPicked] = useState<string[]>([]);`
new:
```
  // "Add or remove" on a comparison opens the library with its backtests ticked (?pick=a,b); Compare then goes back to it
  const [sp] = useSearchParams();
  const [picked, setPicked] = useState<string[]>(() => (sp.get("pick") || "").split(",").map((s) => s.trim()).filter((s) => /^[0-9a-f]{12}$/.test(s)));
```

## Browser tests affected
- e2e/zz_v12.spec.ts:108-124 "v12 comparison: leaving a strategy out works the page out again": RUN against the scratch build
  (E2E_DIST=$S/dist/comparepage-w7 E2E_PORT=8866 PW_CHANNEL=chrome, -g comparison): 1 passed. No text it checks changed; after
  the toggle click the address now carries `&off=<id>` (the spec does not check the address).
- e2e/zz_v12.spec.ts:233 (the conversation's compare link `^/compare?ids=...$`): unaffected (the link is made elsewhere).
- No other spec opens /compare. Texts changed that a new spec could pin: "Only eight lines can be told apart: the last N switched
  on appear in the tables, not in the charts. Switch some off to draw them." (was "...the last N appear ... Compare fewer to draw
  them."); the same-on-shared sentence above; new testids cmp-uncommon, cmp-uncommon-words, cmp-uncommon-list, strategy-origin,
  compare-origin, add-or-remove, cmp-beyond, pair-matrix-scroll.
