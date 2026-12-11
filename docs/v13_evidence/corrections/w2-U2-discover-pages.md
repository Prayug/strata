# W2 U2-discover-pages: the /discover page (research lab findings, holdout, investigations)

## Outcome
/discover is built and type-checks. It shows the honest summary sentence, then every finding (strongest class first, rejected ones included, with a class filter and a search), a full record per finding, the user's one-time holdout action, a "Run it again" action, a question box that starts a lab conversation, and past investigations, each opening to its families. 5 new backend route tests pass. 4 new e2e tests pass against a build in a scratch folder. Screenshots of the summary, the strongest finding, a rejected finding, an investigation and the holdout offer were looked at, and the faults they showed were fixed (listed below).

## Files changed
New (frontend):
- frontend/src/pages/v13/Discover.tsx: the page. Default export. `?finding=<id>` opens a finding and `?investigation=<id>` opens an investigation. It also exports LAB_PREFIX.
- frontend/src/pages/v13/discover/api.ts: types and hooks for /api/lab. The query keys are "v13-lab".
- frontend/src/pages/v13/discover/words.ts: formatting for bp, intervals and p-values; the rule in words from the spec; names for grid axes.
- frontend/src/pages/v13/discover/FindingView.tsx: the full record of a finding.
- frontend/src/pages/v13/discover/InvestigationView.tsx: one investigation.
- frontend/src/pages/v13/discover/discover.css: only the rows, the class list, the heat-map outline and the checkbox. All other styling is v12/v8.
- frontend/e2e/zz_v13_discover.spec.ts: 4 tests.

Changed (backend, files I own):
- backend/strata/api/lab_api.py
  - `GET /findings/{id}` adds `splits`: per split, trades, period, net with its session-clustered CI and one-sided p, excess over drift with CI, placebo (or null = not run), 2x/4x/optimistic, win rate, PF, worst day, drawdown. A full evaluation uses its own stored report. A quick one (all validation rows) is bootstrapped from the stored vector with the protocol's draws and seeds, the same calculation `leaderboard.evidence_from` makes.
  - `holdout.candidate` is added to the same route.
  - `GET /summary` adds `validated` (candidates with an ok validation evaluation) and `investigation_limits` (I.DEFAULTS, HARD_CAPS, MAX_GRID).
  - `GET /findings` rows add `reasons` and `symbol`. The assistant's tool rows are unchanged, so its 8,000-character limit is not affected.
- backend/strata/lab/investigate.py
  - `candidate_id(reg, finding)`. A research team's finding (`write-finding`) has no "candidate" field, so the page used to say "no candidate" and the holdout route refused a finding that had been validated. The candidate is now found in the registry by family and spec hash. `spend_holdout` and the route both use it.
  - `run_family` checks before running that every grid axis names a place that exists in the base. Before, an axis such as `exit.stop.value` on a base without a stop failed inside Strata with a bare `KeyError: 'stop'` (internal error), after `lab_start`. It is now `invalid_spec` with a hint, and nothing is recorded. I found this with my own driver.
- backend/tests/test_v13_lab_page_routes.py: new, 5 tests.

The other lab files (leaderboard, protocol, registry, robust, stats, __main__) are being edited by another engineer tonight. I did not touch them.

## What I ran and what it printed
- Sandbox: `mk_sandbox.sh u2-discover-pages --with-library`. I copied lab_run/A1-breakouts/registry into `<sandbox>/lab`; `python -m strata.lab verify` printed 2831 lines, intact. lab_run/registry_all did not exist at 05:28, so the merged record was not loaded.
- One investigation through `strata.lab.tools.call` (driver <scratch>/u2/inv.py, log u2/inv1.log): i20261211-7f9ed7, "SPY: gap-down long and gap-up fade", real stored history, fingerprint 006073c4ed9624c4.
  - gap-down-long: 75 configurations, 26 positive after costs, SPA p 0.38, Rejected.
  - gap-up-fade: 48 configurations, 11 positive, SPA p 0.78, Rejected.
  - 125 configurations, 2.5 s. Neither centre passed development, so neither was validated.
  - My first driver attempt hit the KeyError above. I deleted the empty investigation folder from my sandbox and ran it again.
- `/api/lab/summary` on the sandbox: 16 families, 2,956 configurations, 5 candidates, 5 validated, 0 holdouts spent, 18 findings (7 Inconclusive, 11 Rejected). The page's sentence reads: "Nothing has survived historical validation. The lab has tried 16 hypothesis families and 2,956 configurations, took 5 candidates forward (5 evaluated on validation) and has spent no holdout. Of its 18 findings, the strongest class reached is Inconclusive."
- Split figures cross-check: the computed validation CI for a1-orb-gap was [-9.17, 24.95]. The team's review text says CI -9.2..25.0, so they agree. GET /findings/{id} answered in 0.42 s.
- Rerun on the sandbox: `POST /api/lab/rerun/e0001998` and `/e0002003` both gave reproduced true (figures and vectors identical), same_data true and same_code false (the lab files have changed since). That is two more rows in my sandbox registry only.
- Backend: `pytest tests/test_v13_lab_page_routes.py tests/test_v13_lab_app_api.py tests/test_v13_lab_app_investigation.py` passed 24 of 24.
  - Across all `tests/test_v13_lab_*.py`: 84 passed, 3 failed. All 3 are in test_v13_lab_registry.py (classification order, a finding's registry counts, `program_deflated` n_trials 1 vs 2). They concern leaderboard/registry/stats, which another engineer is editing right now. The failures moved while I watched (1 failure, then 3). They are not caused by my changes.
- Frontend: `pnpm typecheck` is clean. Build to <scratch>/dist/u2. `E2E_DIST=... E2E_PORT=8829 PW_CHANNEL=chrome pnpm exec playwright test e2e/zz_v13_discover.spec.ts` passed 4 of 4:
  - empty lab;
  - nothing survived, the filter, a rejected finding with its reason;
  - holdout disabled until the checkbox, POST body exactly {confirm:"evaluate the holdout once"}, result shown;
  - the question box posts to /api/ask with the lab prefix and goes to /c/<id>.
  Tests 2-4 stub /api/lab with SYNTHETIC payloads, labelled synthetic in the spec.
- Screenshots in <scratch>/u2/shots/: summary.png, strongest.png (a1-orb-gap, Inconclusive: the strongest record, validated, plateau 1.16x), rejected.png, investigation.png, holdout-offer.png (synthetic stub). Faults seen in them and fixed:
  - repeated class counts in the sentence;
  - "spent 0 holdouts";
  - a team finding saying "no candidate" when it had one;
  - "filter 1 min" as an axis label;
  - investigation links not looking like links;
  - "(the years 4 Jan …)".
- Servers on 8828 and 8829 are stopped (lsof shows nothing).

## Effect on stored results
None on the user's data. Only my sandbox registry was written (the investigation, two reruns, the validation calendar). The API changes add fields and remove none. A team finding's holdout can now be spent from the page once that finding is Promising but unvalidated. Before, the route refused it as "no validated candidate".

## NOT done / not verified
- Not run on the merged record (registry_all and LEADERBOARD.json did not exist yet). Only one team's registry plus my investigation was shown.
- The holdout was never spent on the stored history. The real-route holdout flow ran only on synthetic bars (backend test). The page flow ran only against stubbed routes (e2e).
- The question box was not run against a real Claude Code conversation (the sandbox is offline). The prefix only asks the assistant to use the lab. Whether the conversation's model has the `lab` tool depends on the toolkit registration (toolkit.py has a `lab` tool at about line 1501).
- Team registries have no `calendars/` folder. Without it, the split periods and the cumulative chart's dates fall back to "—" and session indexes. I wrote the validation calendar into my sandbox by hand (`Lab.save_calendar(data, "validation")`). The end-of-night copy needs the same step (see patches).
- Each "Run it again" is recorded as a trial in the registry, so it raises the family's and the program's trial counts. The page says so. The rerun of an options evaluation is refused with the lab's own message.
- The record's `reproduce` text names the registry path where the finding was first written (a scratchpad path for team findings). The page labels it that way and does not rewrite it.
- Reviewer texts are shown as recorded. Some say "144 configurations" where the registry counts 154 for the same family (the team's own count against registry rows). I did not reconcile them.
- No keyboard-only walk-through was done beyond the standard elements: labelled inputs, a real checkbox and buttons, a table caption and th scope.

## PATCHES FOR OTHERS
1. Orchestrator, end-of-night copy of the record into `<data>/lab`: after copying, write the session calendars once, so that periods and dates show (otherwise "—"):
   `cd backend && STRATA_DATA_DIR=<data> .venv/bin/python -c "from strata.lab import investigate as I; l=I.Lab(); d=l.data(); l.save_calendar(d,'development'); l.save_calendar(d,'validation')"`
   This writes only `<data>/lab/calendars/*.json` (session dates, no results).
2. Owner of the lab registry/stats files: tests/test_v13_lab_registry.py has 3 failures against their files in progress (classification order; a finding's registry counts; `program_deflated` n_trials == registry.count()). Please rerun after your edits settle.
