# W2 U4: account pages (/account)

Outcome: /account is built and working. You pick a stored backtest (from the library, or `/account?result=<id>`) and write the account's rules in your own numbers. The page answers first: the historical pass rate over every start date, with the block-bootstrap interval and why it is wide; then the start-by-start strip and a table by year; what ended the failures; how long passing took; three example accounts (a typical pass, a typical failure, the quickest failure) followed day by day; a Monte Carlo view run on request (it states its assumptions, and the IID method comes back refused, with what was measured, when the simulator says the trades are dependent); and what limits the answer. Rule sets are saved under the user's own names in `<data>/account/rule_sets.json`. Three neutral examples are labelled "Example:" and say "not any firm's terms".

## Files (all mine)
- backend/strata/api/account_api.py: routes GET /api/account/rule-sets; PUT and DELETE /api/account/rule-sets/{name}; POST /api/account/check, /api/account/pass-rate, /api/account/monte-carlo.
  - They call strata.account.tools (account_pass_rate, account_simulate, account_monte_carlo), the functions the assistant's tools use.
  - Rules are validated by strata.account.rules.parse_rules. Refusals come back as HTTP 422 with one sentence in `detail`, each problem named by its field: "The rules cannot be read: starting balance: Input should be a valid number." A field the rules do not have is refused, never dropped: "flat by: not a rule Strata can simulate, so nothing was run".
  - Withheld results are refused (422), a study is refused (422), and an unknown id gives 404.
  - /pass-rate adds `starts_by_day` (each start's outcome, from strata.account.passrate._starts, the same computation) and `example_accounts` (account_simulate from the chosen start days). Examples are taken from the decided starts when there are any.
  - /monte-carlo accepts block_days and iid_trades only; the parametric method stays with the assistant.
- backend/tests/test_v13_account_api.py: 12 tests, all on SYNTHETIC trades (labelled so in the file).
- frontend/src/pages/v13/Account.tsx (default export; the route was already registered in main.tsx by another engineer).
- frontend/src/pages/v13/account/{api.ts, RulesForm.tsx, Outcome.tsx, account.css}.
- frontend/e2e/zz_v13_account.spec.ts: 3 tests on the e2e seed's SYNTHETIC XYZ backtests. It seeds them itself (`e2e_seed --v12`) when it runs alone.

## The rules form
It holds every field of strata.account.rules and nothing else:
- starting balance and profit target;
- drawdown: static, trailing end-of-day or trailing intraday, with its amount and `stops_rising_at`;
- daily loss limit, with stop-for-day or fail;
- position limit, with reject or fail;
- consistency;
- minimum and maximum trading days, maximum calendar days;
- fees: extra commission, evaluation fee (once or monthly), reset, activation;
- payouts: split, threshold, days between, buffer;
- source and checked-on.

Allowed trading hours and a flat-by time are NOT in the rules module, so the page says in words that they cannot be simulated yet. They are not faked.

## What I ran and what it printed
- `pytest tests/test_v13_account_api.py tests/test_v13_account_tools.py`: 19 passed in 1.02 s (12 new, 7 existing).
- `pnpm typecheck`: clean. Earlier runs showed one error in main.tsx, the missing `@/pages/v13/Discover`; it is another engineer's, and it went away once they created the file.
- e2e: build to $S/dist/u4, then `E2E_DIST=$S/dist/u4 E2E_PORT=8826 PW_CHANNEL=chrome pnpm exec playwright test e2e/zz_v13_account.spec.ts`: 3 passed (8.6 s). The first runs failed for two reasons, both fixed: E2E_DIST was not set, and the seed was missing when the spec ran alone.
- Real run on sandbox u4-account-pages (with library), stored backtest 9c86c59aa60b (SPY, "Strategy C (put every day), 1% slippage", 709 trades, 19 Jan 2024 to 4 Dec 2026, mae/mfe only). Each page figure was compared with `st.py sandbox/u4-account-pages account_pass_rate` / `account_monte_carlo` (the assistant's tool) on the same rules.
  - Example "50K evaluation, end-of-day trailing" (50,000; target 3,000; EOD trailing 2,000; minimum 5 days):
    - page lead: passed 100, failed 602, still open 7; 14.3% of finished starts passed; interval 0.0% to 41.2%; about 3.9 stretches of 180 trading days; if all censored starts failed 14.1%, if all passed 15.1%;
    - passing took median 52.5 trading days, middle half 27.8 to 77.3, range 5 to 102;
    - tool: passed 100, failed 602, censored 7, 14.25%, interval 0 to 41.17, block 180, 3.9 blocks, [14.1, 15.09], median 52.5, p25 27.75, p75 77.25, min 5, max 102. They agree; the page rounds to one decimal.
  - Example "50K intraday trailing with a daily limit" (intraday trailing 2,500; daily limit 1,000, stop for day):
    - page lead: between 6.9% and 21.7%; the stricter reading passed 48, failed 652, open 9; interval 0.0% to 22.3%, 4.5 stretches of 158 days; 104 starts not decided; median 76.5 days to pass;
    - tool: conservative 48/652/9 at 6.86%, optimistic 21.71%, interval 0 to 22.3, 4.5 blocks of 158, 605 of 709 decided (so 104 not decided), median 76.5. They agree.
  - Monte Carlo, block_days (2,000 accounts, 250 days, blocks of 5, seed 7):
    - page: between 21.9% and 27.9% passed; stricter-reading drawdown failures 78.0%;
    - tool: conservative 21.9 (s.e. 0.925), optimistic 27.95 (s.e. 1.003), risk of ruin 78.05 / 72.0, censored 0.05. They agree (the tool's 27.95 shows as 27.9 because the formatter rounds the binary float).
  - Monte Carlo, iid_trades: refused on the page as "Not run", with what was measured: daily P&L lag-1 autocorrelation -0.0976, outside ±0.074.
  - Speed: /pass-rate took 0.65 s for 709 starts plus 3 example accounts.
- Screenshots looked at: $S/u4/acc1.png (end-of-day example, full page), $S/u4/acc_iid.png with crops acc_iid_crop.png and acc_mc_crop.png (bounded case and Monte Carlo), plus $S/u4/v12_result.png (the V12 page used as the reference look). What I fixed after looking:
  - "the drawdown limit…" started with a small letter;
  - a "quickest failure" example came out "not decided after 1 trading day" with an empty one-point chart. Examples now come from decided starts, and a one-day account is told in a sentence;
  - backtick field names in server text (`dependence`, block_days, effective_blocks) are now plain words;
  - the bounded Monte Carlo now gives both standard errors;
  - a note under the table explains that the not-decided count overlaps the other columns;
  - the interval sentence names the stricter reading when the rate is bounded.

## Effect on stored results
None. The routes only read stored results. The only file written is `<data folder>/account/rule_sets.json`, when a user saves a rule set (in the sandbox and the e2e temp folder only; the real data folder was never touched).

## NOT done / not verified
- No navigation entry: Shell.tsx GROUPS is not mine (see the patch below). The page can be reached by URL, and someone may already be adding the entry.
- No "Check this on the account page" link from a backtest result page (BacktestView is not mine).
- The sensitivity inputs the tool supports (`commissions`, `sizes`, `control_result_id`) are not on the page. A size multiple is.
- The Monte Carlo settings are fixed on the page (2,000 accounts, 250 days, blocks of 5); only the method can be chosen.
- I did not take screenshots of the loading or empty-library states. The error state is checked by e2e; the empty-library text exists but was not seen on screen.
- Keyboard: every field has a label (useId), focus rings are amber, tables are real `<table>`s, and the start-by-start strip has an aria-label with the year table as its text equivalent. I did not do a full screen-reader pass.
- `_example_paths` imports `passrate._starts`, `simulate._R` and `simulate.compile_path`, which are private names of strata.account. If their owner renames them, this route breaks (my tests would catch it).
- Allowed trading hours and flat-by time: not simulated, because the rules module has no such rules.

## Servers
Sandbox engine on 8826 and vite on 8827 were started by me and stopped. The e2e server on 8826 was started and stopped by Playwright. Both ports are free.

## PATCHES FOR OTHERS
1. frontend/src/components/Shell.tsx (owner of navigation): add an Item to the GROUPS array, in the "validate" group or wherever the V13 pages go, e.g. `{ to: "/account", label: "Account rules", icon: <a lucide icon such as ShieldCheck>, key: <an unused letter> }`. Reason: the page has no way in except the URL. I did not read the exact GROUPS text, so I give no literal old/new text.
2. Optional, frontend/src/pages/v12/BacktestView.tsx (owner): a quiet link under the account section, `<Link to={`/account?result=${id}`}>Would this have survived an account's rules?</Link>`. Reason: reach the page from a backtest.
