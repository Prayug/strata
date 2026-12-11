# w2 U5-result-actions: "Change and run again" and "Ask about this result" on the result page

Outcome: both features are built and mounted in Result.tsx. Result.tsx also sends a view with asset_class "future" to
pages/v13/FuturesResult.tsx. typecheck is clean. My spec passes 7 of 7. zz_v12 (7/7) and zz_v13_shell (4/4) still pass
against my build. I used both features for real on the sandbox: a symbol change and a period change, each on a stored
study and on a stored backtest. The ids and figures are below.

## Files changed (all frontend, all mine)
- frontend/src/pages/v12/resultActions.ts (new). It holds:
  - the two plan calls: POST /api/plan/check and POST /api/plan/run. It reads the response body itself, because lib/api.ts
    would keep only the status text of an `{"error": {...}}` body;
  - the plan edits: symbol, period (start/end only, because the plan schema has no `last: {years}`), and the "changes" text;
  - the question stored with the new result, written `<old> (changed: symbol: SPY → IWM)`;
  - the text of a follow-up question, and the first-use note flag (localStorage).
- frontend/src/pages/v12/RunAgain.tsx (new). Section "What if it were another symbol or period?" with a closed disclosure,
  "Change and run again". Inside:
  - a Symbol select: SPY/QQQ/IWM, or NQ MNQ ES MES RTY M2K YM MYM for a futures plan;
  - From/To date inputs, and "Use the whole stored history";
  - "Edit the plan as JSON" (a textarea; the controls rewrite the JSON);
  - "What changes" (the list of differences);
  - Check, Run, and "Start again from the stored plan".
  How it behaves:
  - Check shows the engine's reading, or its message and problems (path: message) word for word.
  - Run is disabled until the plan as it stands now has passed Check, and also while nothing is changed. Reason for the
    second rule: ResultStore.save (plan/toolkit.py:213) replaces a record with the same id whole. I read this in the code; I
    did not see it replace one in a run. So running an unchanged plan made by the current engine would rewrite the result's
    origin as website and drop its conversation link.
  - While a run is going, it shows the elapsed time, then opens /r/<new id>.
  - If the engine returns the same id, it says "Same calculation, nothing changed" and stays on the page.
  - When a period is written, it removes the assumption "no period given: ..." and says so on the page.
  - A study whose groups have their own periods: the date inputs are disabled, with a note saying why.
  - A result with no stored plan: one sentence saying it cannot be changed from here.
- frontend/src/pages/v12/AskAbout.tsx (new). One input, "Ask about this result", placed under the answer.
  - It is shown only when useAskStatus() says Claude Code is chosen and ready.
  - If the result has origin.conversation: askClaudeCode("About result <id>: <text>", conversation), then /c/<conversation>.
  - Otherwise it starts a new conversation with 'About result <id> ("<question>"): <text>'.
  - A withheld result first says it is unconfirmed, and the text sent says so too.
  - A refusal is shown in the engine's words. A 409 adds an "Open the conversation" link.
  - The first time, it shows Home's note about the Claude plan.
- frontend/src/pages/v12/Result.tsx: imports, AskAbout mounted under the answer, RunAgain (key=id) above "What exactly was
  calculated", the header comment, and the futures branch: `v.asset_class === "future"` renders
  `<FuturesResult view={v}/>`, then AskAbout and RunAgain, all inside Result's own <Page>.
- frontend/e2e/zz_v13_result.spec.ts (new). 7 tests:
  - real engine: a shorter period checked, run, and opened as a new result. It checks the new plan's period, that the old
    record is unchanged, the stored question, and that Run is disabled again after an edit made after Check;
  - Run disabled when nothing changed, plus a stand-in run answering with the same id;
  - broken JSON and a plan without `measure`: the problems shown, Run disabled;
  - ask, no conversation (new conversation): the exact posted body;
  - ask, in a conversation: a 409 refusal with its link, then the posted body;
  - nothing shown while Claude Code is not ready;
  - a synthetic futures view: no stock study view, futures symbols offered, and the plan posted to /api/plan/check with
    only the symbol changed.

## What I ran and what it printed
- `pnpm typecheck`: clean (run after every change, last at about 05:22).
- `pnpm exec vite build --outDir $S/dist/u5`, then
  `PW_CHANNEL=chrome E2E_DIST=$S/dist/u5 E2E_PORT=8831 pnpm exec playwright test e2e/zz_v13_result.spec.ts`: 7 passed (12.9 s).
  PW_CHANNEL=chrome was needed because the downloaded headless shell is not installed.
- Same build: zz_v12.spec.ts 7 passed; zz_v13_shell.spec.ts 4 passed. zz_v121.spec.ts failed in its first step, a
  beforeAll that changes a setting: "the throw-away server accepts the setting claude_code.path" (PUT /api/settings). It
  does not involve the result page, and I did not investigate it.
- Real use on sandbox u5-result-actions. Engine 8822, vite 8823, driven by $S/u5/drive.mjs. Every figure below is the
  page's lead text or the stored view's `answer.figure`:
  - Study 6af032d47cd7, SPY, 55.6% (600 of 1,080 sessions):
    - symbol → IWM: new id 22604f97442c, 54.0% (720 of 1,333 sessions). Stored question ends "(changed: symbol SPY → IWM)",
      the earlier wording. Origin via=website.
    - period 2020-01-01 to 2024-12-31: new id a28527aa8796, 48.0% (85 of 177 sessions). The plan's period is
      {start:2020-01-01, end:2024-12-31}, and the assumption "no period given: the whole stored history" was removed.
  - Backtest 15ffe88f28b2, SPY, "Over 706 trades from 18 Jan 2024 to 4 Dec 2026 this made $4,999.60 after costs":
    - symbol → QQQ: new id ade00cb0ba22, "Over 709 trades from 18 Jan 2024 to 10 Dec 2026 this made $8,324.40 after costs.
      Before costs it made $9,317.00; costs took $992.60." My script measured about 77 s from clicking Run to the new page.
    - period 2025-01-01 to 2025-12-31: new id ada88ac4297e, "Over 247 trades from 1 Jan 2025 to 31 Dec 2025 this made
      $4,402.20 after costs."
  - Backtest 830f87c2f082 ("709 trades ... lost $2,666.08 after costs"), period 2024: new id 529634cf797b, "Over 230 trades
    from 18 Jan 2024 to 31 Dec 2024 this lost $2,364.69 after costs."
  - The same plan as 6af032d47cd7, posted with curl: it got a new id, 511cc7bfb675, not the old one. The id includes the
    engine version, so stored results from an older engine get a new id. The old record's origin was unchanged.
- Screenshots in $S/u5:
  - before_study.png, before_home.png: the V12 pages before the change;
  - ask_about.png: the follow-up box, with a stand-in status, because the sandbox is offline;
  - run_again_section.png: the form, with JSON open, two changes listed and the removed assumption;
  - bt_sym_checked.png: the reading;
  - bt2_per_running.png: "Running for 1 s ...";
  - bt_sym_new.png: the new result.
- Real browser use found one bug, now fixed: a "still mounted" ref was cleared by React's double mount in development, so
  "Checking…" never ended.

## Effect on stored results
- None on the real data folder. No backend file changed.
- The sandbox gained results 3451b0f52f46 (a curl probe, question "probe"), 22604f97442c, a28527aa8796, ade00cb0ba22,
  ada88ac4297e, 529634cf797b and 511cc7bfb675.
- New results made from the page are stored by the existing routes with origin via=website, and the old question plus
  "(changed: ...)".

## NOT done / not verified
- A futures result was never shown for real. The real FuturesResult is the other engineer's (it was a placeholder when I
  checked), my sandbox has no futures datasets, and /api/lib/results views do not carry `asset_class` yet (patch 2). Only a
  synthetic stand-in view was tested.
- A futures run through /api/plan/run was not run successfully. Patch 1 is needed for futures backtests.
- AskAbout was never sent to the real Claude Code: the sandbox is offline. Only stand-in routes in e2e were used.
- "Run again" of an unchanged plan is not offered, so a result from an older engine cannot be recomputed unchanged from
  this form. To allow it, the engine would first need to keep a record's origin when the same id is stored again.
- The new result does not record which result it was changed from (Provenance "Built on"). The plan routes have no
  argument for it.
- Elapsed time is only shown, never estimated in advance.
- The dev server needed STRATA_CORS_ORIGINS=http://localhost:8823 on my sandbox engine. Without it, vite's proxy
  (changeOrigin) makes every POST a 403 "not own origin". This concerns development only, not the app.

## PATCHES FOR OTHERS
1. backend/strata/api/plan_api.py, plan_run.
   - Why: with the toolkit's futures hooks now in the working tree, a futures_backtest plan is sent to run_study, which
     refuses it with "run it with run_backtest".
   - Old: `    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") == "backtest" else "run_study"`
   - New: `    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") in ("backtest", "futures_backtest") else "run_study"`
   - Verified in a fresh process with the current tree: futures_study check and run reach the futures parser (422
     invalid_plan with its own problems). A valid futures run was not tried (no data).
   - $S/u5/patch/plan_api.diff is a larger fallback written before the hooks existed. It routes futures plans to
     strata.futures.tools. It is superseded by the one-line patch if toolkit.py keeps its `_futures_node` hooks.
2. backend/strata/plan/library.py, _base_view, for the owner of the futures view.
   - Why: Result.tsx sends a view to FuturesResult only when it carries `asset_class: "future"`, and RunAgain needs `plan`.
   - In `base = {... "plan": rec.get("plan") or {}}`, add `"asset_class": rec.get("asset_class")`.
   - Not verified.
3. To pages/v13/FuturesResult.tsx's author (a note, not a patch): it is rendered inside Result's <Page>, followed by
   AskAbout and RunAgain, so it should not wrap itself in a page of its own.
