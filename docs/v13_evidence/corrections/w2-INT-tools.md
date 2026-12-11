# W2 INT-tools: futures, accounts and the lab reachable through the assistant's tools and the API

Outcome: done, with the exceptions listed under NOT DONE. Futures plans (futures_study / futures_backtest) go through the same
tools as options plans. account_simulate, account_pass_rate and account_monte_carlo are registered. The lab is one tool,
`lab`, with an `action`. The three routers are included in app.py. CNBC is never fetched. The instructions and the guide
topics are updated. Git was not touched. The real data folder was not touched. Every run used sandboxes `int` (with
library) and `int-nofut` (market only). I started no server.

## Files changed (all inside my ownership)
- backend/strata/plan/toolkit.py
  - Futures hooks P3-P9: parse, describe_plan, check_plan, `_run_futures`, run_study/run_backtest/run_backtests dispatch,
    `asset_class` in the listing entry, and `_brief`. get_rows, get_trades, get_trade, chart_data and compare_results branch
    on the record's `asset_class`. get_bars reads futures/BTC bars. list_research labels futures results. describe_data gets
    a `futures` block, compacted to one line per series, and its cache mark includes the futures datasets.
  - The plan_guide enum gains "futures" and "account".
  - Wrong-kind refusals, said in words.
  - Account PATCH 1: CONSULTING, three `tool_account_*` methods, ACCOUNT_TOOLS.
  - The lab as ONE tool `lab` (LAB_ACTIONS: guide, start, run_family, validate, conclude, findings, finding). `tool_lab`
    checks each action's arguments against lab.tools.LAB_TOOLS through `lab.tools.call`. There is no holdout action.
  - Tool descriptions tightened. The V11 post-evaluation sentences that tests pin are kept word for word.
  - INSTRUCTIONS: the first line names a short futures sample; new items 10 (futures), 11 (accounts) and 12 (lab).
- backend/strata/plan/jobs.py: P2. `futures()` was added, and JOBS gains futures_study and futures_backtest.
- backend/strata/plan/guide.py
  - ACCOUNT_GUIDE, every Rules field, checked against strata/account/rules.py.
  - guide() handles the "futures" and "account" topics. Neither is part of "all".
  - recompute-backtests-3: the 'time: close' line now says a leg expiring that day settles at the official close with no
    costs, and that other legs sell at the last recorded price. Two phrases were shortened ("from its price at entry" became
    "from entry", "within the same session" became "in the same session") so that test_v11_guide's 19,600-character limit
    still holds: the guide is now 19,599 characters.
- backend/strata/mcp_server.py
  - Lab patch: `lab` is in _STORES_A_RESULT and _TEXT_TOOLS.
  - Module text: the lab registry, no futures provider, and that account_* are simulations.
  - Server description mentions futures.
- backend/strata/api/app.py: includes lab_api, futures_api and account_api. I walked every included router: 266
  (method, path) pairs, no duplicates. The new prefixes /api/lab, /api/futures and /api/account held no route before. All
  three are included before the SPA catch-all.
- backend/strata/api/lib_api.py: a workaround for P11, which is not mine.
  - For a futures result, /api/lib/results/{id} and /card return the library's view (or a minimal one if the library raises)
    plus `asset_class`, a `futures` block (futures.tools.library_view) and `futures_page`.
  - /trades, /trades/{n}, /sessions and /compare refuse a futures id with 422 and the address of its own page.
  - Before this change, /api/lib/results/<futures backtest> returned 500, and /trades returned rows with null times and
    no legs.
- backend/strata/cli.py: a `futures` subcommand that hands everything after it to providers.cli. It goes through the
  normal instance lease.
- backend/strata/data/store.py: P1 only. stored_symbols() leaves out datasets of dtype "futures" and "spot".
- backend/strata/futures/providers.py: provider honesty.
  - CNBC_URL is gone. CnbcFutures.fetch and ingest always raise ProviderError(CNBC_NOT_FETCHED). parse and contract_named
    stay, for answers already saved in files. ingest_scout_files stays.
  - CNBC_LIMITS now says "sample collected once on 2026-12-11", delay unknown, front contract only, micros priced from the
    minis.
  - The CLI keeps import, import-scout, quality and list. `fetch` is BTC only (Coinbase, offline switch respected); any
    other root returns 2 with the sentence.
- backend/strata/futures/tools.py
  - describe(): per-series `front_from` and `front_trade_dates`, plus a `data` list: the provider sentence built from the
    stored series, micros priced from minis, history not stored needs a file import, never an ETF.
  - series_lines(): the compact lines the toolkit uses.
  - brief(): series `front_from` and `limitations`, plus a `sample` note under 250 trade dates.
  - describe_plan(): a micro's check_plan reading now says "priced from NQ bars". Before, only the run's reading said it.
- backend/strata/futures/store.py: series() reports front_from and front_trade_dates for dated contracts.
- backend/strata/futures/guide.py: a "WHAT IS STORED" paragraph: the sample, file import, short sample, QQQ is not NQ.
- backend/strata/account/tools.py
  - A futures backtest's trades come from futures.tools.account_path, with per-bar marks, the conservative convention, and
    an `input.sample` note under 250 trade dates.
  - Shorter parameter descriptions. `rules` points to plan_guide topic "account" instead of docs/ACCOUNT.md, which the
    model cannot read.
- Tests:
  - backend/tests/test_v11_toolkit.py (PATCH 2, with its stated reason): "account" was dropped from the banned words, but
    only the three account_* names may carry it; the count cap is now <= 20 (19 tools).
  - backend/tests/test_v11_mcp.py: `lab` added to the expected not-read-only tools. Reason: its start, run_family, validate
    and conclude actions write the lab registry.
  - NEW backend/tests/test_v13_int_tools.py: 13 tests on SYNTHETIC futures bars. They cover futures through every tool, the
    wrong-kind refusals, check_plan, futures comparison, the account tools on a futures backtest, P1, describe_data, the
    guide topics, the tool-list byte budget and instruction lines, the single lab tool with no holdout, CNBC never
    requested, the JOBS kinds, the close-exit wording, and the library route guard.

## What I ran and what it printed
- Tests:
  - Final run, 664 collected over test_v11_toolkit, test_v12_plan_execution, test_v12_ask_api, test_v121_claude,
    test_v11_mcp, test_v11_guide, test_v11_toolagent, test_v11_posteval_withheld, test_v13_int_tools and every
    test_v13_account_*, test_v13_futures_* and test_v13_lab_* file: 662 passed, 2 failed.
  - Both failures are in tests/test_v13_futures_data_store.py, which is not mine. They fetch from CNBC on purpose; the patch
    is below.
  - I then added the 13th int test. test_v13_int_tools plus test_v12_lib_api: 23 passed. test_v12_lib_api,
    test_v12_library and test_v12_shutdown: 55 passed.
  - pytest printed no summary line under this repo's options, so the counts above are collected tests minus the FAILED
    lines.
- Bytes the model receives before the first question, measured as perf/measure.py does (MCP Tool dump) and again through a
  real MCP client against sandbox `int`:

  | | tools | tool list | instructions | together |
  |---|---|---|---|---|
  | before (V13 commit e526ec0) | 15 | 16,691 B | 3,160 B | 19,851 B |
  | after | 19 | 21,434 B (real client: 21,438 B) | 4,314 B | 25,748 B |

  - The tool list is under the 24 KB budget. The seven lab functions cost 1,422 B as one tool. No honesty rule was dropped:
    the withheld-result rule is said in full in get_result, get_trades and get_trade, and briefly in run_study and
    run_backtest (WITHHELD_SHORT).
  - Long guidance loads on demand: plan_guide "futures" is 7,569 characters, "account" 2,788.
- describe_data, median of 5 cached calls: 0.015-0.017 s without futures (int-nofut), 0.021 s with futures. The futures mark
  costs 0.6-8.7 ms.
  - First call: 0.51-0.58 s without futures, 0.58-0.76 s with them (two runs each).
  - Size: 5,065 B without futures, 13,193 B with them (an 8,001 B futures block). It was 19.5 KB before I compacted it to
    one line per series.
  - Importing the toolkit now also loads strata.account: about 29 ms, of which 20 ms is numpy. The lab is not imported at
    load.
- Proof on sandbox `int` (mk_sandbox.sh int --with-library). The futures sample was loaded with ingest_scout_files from
  futures_raw: 50 datasets, 0.75 s. Then the sequence was driven through the toolkit exactly as the MCP server builds it.
  - Driver: scratchpad/int-tools/drive.py. It has a main guard; st.py has none, so spawned workers re-run its top level and
    log a traceback, although its results printed correctly.
  - Script and outputs: scratchpad/int-tools/script1.json, out/final.json, out/final_summary.txt.
  - Real outputs, shortened:
    - run_study ee1c7aae44c5, confirmed: "asia: mean rise from the open 122.1 points, mean fall 152.6 (67 dates); london:
      112.3 / 114.8 (66); ny_morning: 179.5 / 200.7 (66); ny_afternoon: 112.0 / 161.0 (64)". sample: "A short sample: 67
      trade dates (2026-09-10 to 2026-12-11), one market period."
    - run_study 2b64de6fc2b8, confirmed: "Target first on 34.6% of 1338 entries (95% interval 32.6 to 36.0), against 33.3%
      for a driftless path, over 67 trade dates."
    - run_backtest 67a298a983f0, confirmed: "66 trades, net $-8,952 after $882 of costs, 22.7% winners, average $-136 a
      trade (with the 5 ambiguous bars taken the other way: net $-2,927)". series.limitations[0]: "CNBC chart data, a sample
      collected once on 2026-12-11: Strata does not fetch CNBC ...".
    - run_backtests: 1:1 db34c2c271d7 "333 trades, net $-2,478 after $3,998 of costs, 49.8% winners"; 1:2 d6d6c3639326
      "315 trades, net $8,042 after $4,002 of costs, 36.2% winners". comparison: 67 common trade dates, "No cost grid for
      futures".
    - These figures equal F4's demo numbers on the same data.
    - check_plan MNQ: "MNQ (Micro E-mini Nasdaq-100, contract NQZ2026 from CNBC, priced from NQ bars, 5-minute bars ...)".
      run_backtest MNQ 4c0ae94d7c7f: "66 trades, net $-463 after $136 of costs, 28.8% winners".
    - list_research: result:67a298a983f0 "futures backtest result", result:ee1c7aae44c5 "futures study result", ...
    - get_result and get_research ("result id" form) give 67a298a983f0 with asset_class future. get_rows on the study: 1,338
      rows. get_trades sort best: ids 8, 10, 13, each +795.5, target. get_trade 1: short 29376.75 -> 29397.0, -409.5, stop.
    - chart_data: the backtest is a line of 66 points ending at -8952.0; the study is a table of 263 rows. compare_results:
      333 trades / -2,478.5 against 315 / +8,042.5, 67 common dates.
    - Refusals, verbatim:
      - run_study with a futures_backtest: 'This is a futures backtest plan ("kind": "futures_backtest"): run it with
        run_backtest.'
      - run_backtest with a futures_study: '... run it with run_study.'
      - run_backtests with futures_study plans: '... run_backtests runs backtest plans only; run it with run_study.'
      - compare a futures and an options result: "A futures result and an options or shares result cannot be set side by
        side figure by figure: compare futures results with futures results."
      - get_rows on a futures backtest points to get_trades; get_trades on a futures study points to get_rows.
      - Daily bars: "1440 is not a bar size futures plans run on: ...".
      - 2020 period: "NQZ2026 at this bar size is stored from 2026-02-04 to 2026-12-11 (trade dates); the period asked has
        no bars".
      - CL: "CL is not a futures root Strata knows; ...".
      - lab: "`action` is one of: guide, start, ..." and '`lab` (action "start") needs `question`.'
      - Account rules without a starting balance: "The rules cannot be read: rules.starting_balance: Field required".
    - Accounts on the stored OPTIONS backtest 9c86c59aa60b (SPY 0DTE ATM put, 709 trades). Rules are illustrative numbers
      of mine, not a firm's: 50,000 balance, 3,000 target, 2,000 end-of-day trailing drawdown, 5 minimum days.
      - account_simulate: level mae_mfe; decided failure, drawdown, 2024-06-25, after 102 trading days.
      - account_pass_rate: 709 starts; 100 passed, 602 failed, 7 censored; 14.25%; 95% interval 0.0 to 41.17.
      - account_monte_carlo, block_days, 1,000 accounts, 120 days: pass 23.6% (s.e. 1.343), fail 72.4%.
    - Accounts on FUTURES backtests. Illustrative rules: 50,000 balance, 3,000 target, 2,000 intraday trailing drawdown,
      1,000 daily limit with stop_for_day.
      - account_simulate on 67a298a983f0: level marks; decided failure, drawdown, 2026-09-15, after 4 trading days. Its
        input.sample reads "A short sample: these trades fall on 66 trade dates ...".
      - account_pass_rate: 66 starts; 0 passed, 63 failed, 3 censored; 0.0% (interval 0.0-0.0: zero width when all
        resolved starts fail, as the account verifier reported).
      - account_monte_carlo on d6d6c3639326, block_days, 1,000 accounts, 60 days: pass 29.4% (s.e. 1.441), on a history of
        67 trading days.
    - lab guide: 932 words, returned as plain text through a real MCP client. lab findings: empty in this sandbox.
- `python -m strata.plan` on sandbox int:
  - `check <futures study>`: VALID, with the reading.
  - `run <futures study>`: CONFIRMED cc63cdcae516.
  - `show 67a298a983f0`: works.
  - `run <futures backtest>`: NOT RUN, routed to run_study. `guide futures`: refused by argparse. Both need the patch to
    plan/__main__.py below, which is not my file.
- `strata futures list` works. `strata futures fetch NQ` prints the CNBC sentence and exits 2. `strata futures fetch BTC
  --days 1` under STRATA_OFFLINE prints "not fetched: STRATA_OFFLINE is set" and exits 2.

## Effect on stored results
- No stored options or study result changes. Their ids use `_mark(symbol)` and ENGINE_VERSION, neither of which I changed.
  P1 only removes futures and spot datasets from stored_symbols, so a store without them is untouched.
- New futures results carry `asset_class` in their listing entry. The results above exist only in
  scratchpad/sandbox/int/plan_results.
- The futures descriptor `limitations` text changes only for datasets ingested from now on. The sample in the real data
  folder, if any, still has the old text until it is ingested again.
- recompute-backtests-3: wording only; no figure changes.

## NOT done / not verified
- The task's data facts do not match the stored data. The brief says "front month only from 2026-09-14, about 63
  sessions". The stored contracts were computed as front month from 2026-09-10 (NQ, ES, RTY, YM and MYM Z2026 alike) with
  67 trade dates to 2026-12-11. describe_data, the brief and the guide state the computed figures, built from the store,
  not fixed words. INSTRUCTIONS says "about three months".
- The futures `sample` note in the brief uses 250 trade dates. strata/futures/run.py and futures/web.py still mark "Short
  history" only under 60, so the futures web page will not call the 67-date sample short while the tools do (patch below).
- P10 (api/plan_api.py) and P11 (plan/library.py, plan/insight.py) are not mine: patches below. lib_api.py works around
  P11 but shows no futures trades.
- `python -m strata.plan run <futures backtest>` and `guide futures` need the plan/__main__.py patch.
- The futures check refusal for a period with no bars does not say "file import" itself. The instructions tell the
  assistant to say it.
- The account pages route (account_api._example_paths) reads futures trades through the options adapter: patch below.
- No frontend change and no pnpm typecheck (I changed no frontend file). I did not lint: pyflakes is not installed. All
  changed files compile.
- The toolagent (API-key path, strata/ai/toolagent.py) now offers the account tools and `lab` too, and its tests pass.
  Whether `lab` should run there in-process is a choice for its owner (patch F).

## PATCHES FOR OTHERS
A. backend/strata/plan/__main__.py. Reason: task item 8 (`python -m strata.plan run|guide` for futures).
   old: `    p.add_argument("topic", nargs="?", default="all", choices=["study", "backtest", "all"])`
   new: `    p.add_argument("topic", nargs="?", default="all", choices=["study", "backtest", "all", "futures", "account"])`
   old: `                out = tk.call("run_backtest" if kind == "backtest" else "run_study", {"plan": text, **({"question": a.question} if a.question else {})})`
   new: `                out = tk.call("run_backtest" if kind in ("backtest", "futures_backtest") else "run_study", {"plan": text, **({"question": a.question} if a.question else {})})`
   Optional, in `_lines`: print `out["sample"]` when present (the short-sample note of a futures brief).
B. backend/tests/test_v13_futures_data_store.py. Reason: CNBC fetching is disabled by the task; these two tests fetched.
   1. In test_providers_make_no_request_when_offline:
      old: `    with pytest.raises(providers.ProviderError, match="OFFLINE"):\n        providers.CnbcFutures().fetch("NQ", "5m", date(2026, 12, 1), date(2026, 12, 2))`
      new: `    with pytest.raises(providers.ProviderError, match="terms forbid automated collection"):  # V13: CNBC is never fetched\n        providers.CnbcFutures().fetch("NQ", "5m", date(2026, 12, 1), date(2026, 12, 2))`
   2. In test_cnbc_answer_is_parsed_and_its_contract_read_from_the_company_name, replace the seven lines from
      `    monkeypatch.delenv("STRATA_OFFLINE", raising=False)` through the last
      `    assert [k.id for k in src.ingest(fs, "NQ", "5m", date(2026, 12, 1), date(2026, 12, 1))] == ["cnbc/NQZ2026/futures/trade/5m/v1"]`
      with:
      `    with pytest.raises(providers.ProviderError, match="does not fetch from CNBC"):\n        providers.CnbcFutures().fetch("NQ", "5m", date(2026, 12, 1), date(2026, 12, 1))`
C. backend/strata/api/account_api.py `_example_paths`. Reason: a futures backtest's trades must go through the futures
   adapter (per-bar marks, its own costs and contracts), not trades_from_stored.
   old: `    stored, _ = tk._trades(result_id)\n    trades = AT.trades_from_stored(stored)`
   new: `    trades, _src = AT._path_of(tk, None, result_id)`
D. backend/strata/api/plan_api.py line 103 (hook P10).
   old: `    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") == "backtest" else "run_study"`
   new: `    name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") in ("backtest", "futures_backtest") else "run_study"`
E. backend/strata/plan/library.py and plan/insight.py (hook P11): give a record with asset_class "future" its check line,
   answer and `futures` block from strata.futures.tools.library_view. Today result_view raises on a futures backtest;
   lib_api works around it. After P11, lib_api's `_futures_view` keeps working: it merges the block into whatever the
   library returns.
F. backend/strata/ai/toolagent.py (optional): `NOT_OFFERED = ("run_backtests",)` -> `("run_backtests", "lab")`. Reason:
   lab calculations run in the calling process with no kill or memory limit (lab report).
G. backend/strata/futures/web.py `SHORT_HISTORY = 60` and backend/strata/futures/run.py `SHORT_HISTORY_DATES = 60` ->
   250, so that the page and the notes call the about-three-month sample short, as the tool brief does.
H. docs/FUTURES.md line 10: "(research use, delay unknown)" -> "(a sample collected once on 2026-12-11; delay unknown;
   Strata does not fetch CNBC: its terms forbid automated collection)". Line 31 should say the bars run from 2026-09-10 as
   computed. docs/FUTURES_DESIGN.md line 136 (`class CnbcFutures`): note that fetch is disabled.
