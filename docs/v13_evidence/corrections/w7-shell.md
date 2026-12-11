# w7-shell: last fix pass, the "shell" key of users_r2/LEAD.md (PAGES pass)

The files I changed: frontend/src/components/Shell.tsx, frontend/src/pages/v12/ui.tsx (Sheet), frontend/src/pages/v12/v12.css (the sheet's focus ring),
frontend/src/index.css (skip link, palette input ring), frontend/src/pages/DataPage.tsx, and a new file frontend/src/lib/focus.ts (tabbable, trapTab).
No backend file. `pnpm typecheck` is clean. `import strata.api.app` is OK.
Builds went to $S/dist/w7-shell (rule 9). Servers came from a copy of the backend at $S/w7shell/backend (sandbox shell-w7 on :8851, seeded e2e data on :8852 and :8854). All of them are stopped.
Regression check: $S/w7shell/check.mjs (18 checks) and $S/w7shell/jobs.mjs. Run against the new build, all 18 checks pass. Run against the users' r2 build on :8842, 15 fail (the other 3 pass trivially on the old build).
The frontend has no unit-test runner, and I was told not to edit e2e, so the regression tests are those scripts. Below I propose specs for the browser-test engineer.

## 1. B4 keyboard: REAL, fixed
- I reproduced it on :8842 (check.mjs):
  - The first Tab went to the wordmark (there was no skip link).
  - "lib" in the palette gave 0 items.
  - Tab inside the palette went to the Tools button behind it.
  - Escape left the focus on Tools, not on the opener.
  - "g l" opened /ml.
  - After a click on a top-bar link the focus stayed on that link.
  - With the day sheet open, Tab went BODY, then STRATA, Ask, Library, Discover, Futures (the page behind).
  - At 200% zoom (740 px CSS width) the nav was cut: scrollWidth > clientWidth.
- Root causes:
  - The Sheet and the palette had no Tab handling. A dialog that is portalled to the end of <body> lets the browser wrap round to the top of the document.
  - The palette list had no Library entry, and "l" was ML research's key.
  - Nothing moved the focus on a route change.
  - The header was `h-12` with `overflow-x-auto`, which cut it.
- Changes:
  - lib/focus.ts: trapTab() keeps Tab and Shift+Tab inside a root element.
  - Sheet (v12/ui.tsx): calls trapTab. On close, the focus goes back to the opener only if the opener is still in the page. The sheet's links and buttons get a 2px amber ring.
  - Palette:
    - It is wrapped in role=dialog with the trap.
    - Escape or a click on the scrim gives the focus back to the element that opened it. A jump to a page gives it to the page heading instead.
    - Library is a palette entry ("page Library … Saved research: every study, backtest and comparison").
    - "g l" opens /library, and ML research moves to "g j".
  - Skip link ("Skip to the page", data-testid skip-link): the first Tab stop. It focuses #main, which is the page-scroll container (now id=main tabIndex=-1).
  - After a route change, the first h1 (or h2) of #main gets the focus (it is given tabindex=-1 if needed). This only happens when nothing on the new page took the focus itself, so the autofocusing question boxes keep it. It waits up to 3 s for a lazy page to draw.
  - The header wraps (flex-wrap, gap-y, py-2), with an inline minHeight 48.
    - CAUGHT ON THE WAY: `.v8 { min-height:100% }` applies to the header, which has the class v8. The old inline `minHeight: 0` was overriding it. A first version without the inline value made the header 920 px tall on the old-tool pages, and v5.spec.ts:26 failed. Measured, then fixed with an inline 48. v5:26 passes now.
- Seen fixed (check.mjs on the new build): skip link first; palette Library item = 1; Tab stays in the palette; Escape returns to the ⌘K button; g l goes to /library; a top-bar click puts the focus on the H1; the day sheet holds 14 Tabs with a 2px solid ring; Escape returns the focus to the session row; at 200% the nav is not cut (screenshot $S/w7shell/zoom200.png: the bar wraps onto two lines).

## 2. C2 running-job row: PARTLY REAL; done for what /api/jobs knows
- Change: a Jobs row in the top bar (data-testid jobs-row) shows "working on N job(s)" and the time since the oldest job's started_at (or created_at), both from /api/jobs `recent`, plus "Cancel…".
  - "Cancel…" opens a list (jobs-list). Each job shows its name, "running, 40% done" or "waiting to start", the elapsed time, the server's message, and a Cancel button (job-cancel).
  - Cancel calls the route that exists: POST /api/jobs/{id}/cancel (app.py:1282). A refusal ({"ok": false}) is said in words.
- Seen with jobs.mjs: /api/jobs was answered by a SYNTHETIC job list (the sandbox had no running job). The row read "working on 1 job 2:06 Cancel…", Cancel posted /api/jobs/job000000001/cancel, and the row went away. I checked that the real route answers on the sandbox: `curl -X POST :8851/api/jobs/abc123/cancel` gave {"ok":false}.
- LIMIT, NOT done (backend, not my files): the users' 12-backtest batches do NOT appear in /api/jobs.
  - POST /api/plan/run runs synchronously inside the request (plan_api.py:122-141).
  - The assistant's run_backtests runs in the MCP process. Neither registers with the server's JobManager.
  - So the row shows the server's jobs only: fills of missing prices, data jobs, the older builder's runs, ML and research runs.
  - Showing and cancelling an assistant batch needs a backend registry of in-flight plan calls. The page reads /api/jobs, so it would show them if they were added there.

## 3. C3 Data page: REAL, fixed
- Reproduced on :8842 with /api/data/storage delayed by 3 s: "market 0 B · results — · download cache —". The old code added up `storage.data?.market || {}` before the data arrived.
- Change (DataPage.tsx):
  - While the sizes load, a pulse bar and "measuring the space used…" are shown (role=status, data-testid data-sizes-loading).
  - Sizes are printed only after success (data-testid data-sizes).
  - On an error: "sizes on disk could not be read".
- Seen: no "0 B" while loading; afterwards "market 2.4 GB · results 242.6 MB · download cache 0 B" (a real 0: the sandbox has no download cache).
- NOT done: the Readiness tab's empty grey box while it loads. It is `Skeleton` from pages/lab/bits.tsx, which is not my file. See the patch below.

## 4. B10 bell: REAL, fixed
- The bell has a title: "Notes from data collection and forward checks: N not read yet. Changes of the engine are shown on each result, not here." It has a matching aria-label.
- The popover header has a line saying what is listed (data-testid notifications-what). Source: notify.py's own docstring (collection cycles, unrecovered sessions, forward evaluations).
- NOT done: the TRIAGE idea of an "Engine 7.2.x: what changed" item. The lead asked only that the bell say what it counts, and an engine item needs a server notification.

## 5. Tools menu on /lab closes by itself: REAL, fixed
- Reproduced on :8842: Tools was opened, then a script moved the focus into the lab's text box (the lab does this on mount and re-render), and the menu closed.
- Root cause: Radix Popover dismisses on focus-outside.
- Change: the menu ignores focus moved by the page (onFocusOutside preventDefault). It still closes on a click outside, on Escape, on a choice, and on any route change (it is controlled now).
  - It is never taller than the room below the bar: max-h = the Radix available height, and it scrolls inside. In advanced mode, or in a small or zoomed window, the Simple/Advanced switch used to be off-screen.
- Seen: it is still open 2.5 s after the focus moved; Escape closes it; choosing Futures closes it.

## 6. D4 in my files
I found nothing that is mine:
- "Claude Code, through the MCP server" is the server's provenance text (library and assistant keys).
- The raw /private/tmp folder path is on the futures page (futures key).
- The Data page keeps the data folder only in a hover title, where it was asked for.

## Stored results affected
None. These are page-only changes. No figure, trade or count changes.

## Browser specs run (scratch build, E2E_DIST=$S/dist/w7-shell, PW_CHANNEL=chrome, E2E_PORT=8853)
- Final run: zz_v13_shell.spec.ts, v5.spec.ts and zz_w6_frontend.spec.ts gave 10 passed, 1 failed, 4 did not run.
  - The failure is v5.spec.ts:66 (the research graph). The page said "Strata's files changed after its engine started … Nothing was calculated": backend files were being edited by other engineers during the run. It is not related to the shell.
  - v5.spec.ts:26 passes with the final build. It failed with the intermediate header bug described in item 1, which is fixed.

## Browser tests affected (no spec edited; for the browser-test engineer)
- v5.spec.ts:26-55: it still passes. The workaround comment at lines 28-31 ("the menu closes when the focus leaves it … opened again whenever it has closed") now describes a fixed bug: the menu no longer closes when the lab focuses its box. The `menu()` helper stays harmless.
- zz_v13_shell.spec.ts:81 (`nav[aria-label=Main] a, button` toHaveCount(8)): unchanged. The skip link is outside the nav, and the jobs row is outside it too.
- zz_v13_shell.spec.ts:83-91 (palette and g v): unchanged. The Tools menu now closes on the tools-futures click (before, it stayed open behind the navigation).
- Any spec that presses "g" then "l" expecting /ml: none found. "g l" is /library now, and ML research is "g j".
- Proposed new specs (the logic is in $S/w7shell/check.mjs):
  - (a) `page.keyboard.press("Tab")` → `getByTestId("skip-link")` toBeFocused.
  - (b) ⌘K, fill "lib" → `[cmdk-item]` with data-value starting "page Library" count 1; Escape → the ⌘K button toBeFocused.
  - (c) /library, "g","l" → URL /library; /futures, "g","l" → /library.
  - (d) /r/<study> → click `session-row` → 14 × Tab, then the active element is inside [role=dialog].
  - (e) viewport 740x460 → nav scrollWidth <= clientWidth, and `frame` height < 120.
  - (f) /data with /api/data/storage delayed → `data-sizes-loading` visible, and the text "market 0 B" is absent.
  - (g) /api/jobs routed to a synthetic active job → `jobs-row` contains "working on 1 job"; `job-cancel` posts /api/jobs/<id>/cancel.
  - (h) /lab → open Tools, focus the composer → `mode-toggle` stays visible.

## PATCHES FOR OTHERS
1. pages/lab/bits.tsx (the owner of the lab pages), for C3, so the Readiness box is not an empty box while it loads. In `Skeleton`, add a status role and words for screen readers. The exact current text of Skeleton was not read: add `role="status" aria-label="Loading"` to its root element and a child `<span className="sr-only">Loading…</span>`.
2. Backend (assistant/eng), for C2: register synchronous /api/plan/run calls and the MCP run_backtests in-flight calls where `/api/jobs` `active` can list them (id, kind, status, progress, message), with a cancel hook. No exact patch: design needed.
