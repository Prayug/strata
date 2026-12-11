| Operation | Target | Median | Worst | n | Met? |
|---|---|---|---|---|---|
| **Opening Strata** | | | | | |
| engine: process start -> first good /api/health (warm, bytecode cached) | < 3 s | 828 ms | 5.93 s | 7 | yes |
| engine: process start -> first library page served (warm) | < 3 s | 867 ms | 6.00 s | 7 | yes |
| engine: process start -> /api/health, no bytecode (first start after install/update) | < 3 s | 2.78 s | 2.99 s | 5 | yes |
| import strata.api.app in a fresh interpreter (whole process) | - | 965 ms | 1.17 s | 7 | - |
| browser: home page first render, empty cache (built site served by the sandbox engine) | < 3 s | 828 ms | 857 ms | 7 | yes |
| browser: home page first render, files cached | < 3 s | 815 ms | 820 ms | 7 | yes |
| browser: library page, first rows shown (files cached) | < 3 s | 818 ms | 841 ms | 7 | yes |
| **Library (HTTP, engine warm)** | | | | | |
| list, first page (200 entries) | < 300 ms | 21 ms | 26 ms | 7 | yes |
| search q=candle | < 300 ms | 14 ms | 16 ms | 7 | yes |
| open the largest stored result | < 300 ms | 19 ms | 25 ms | 7 | yes |
| its trades page (all trades in one response) | < 300 ms | 21 ms | 23 ms | 7 | yes |
| one trade with prices, a different trade each time | < 200 ms | 31 ms | 41 ms | 7 | yes |
| chart data: one session's bars, a different session each time | < 200 ms | 31 ms | 42 ms | 7 | yes |
| chart data: daily candles SPY | - | 38 ms | 41 ms | 7 | - |
| compare 3 backtests (repeat; the first call is in raw.json) | - | 106 ms | 152 ms | 7 | - |
| /api/overview | - | 96 ms | 105 ms | 7 | - |
| **Saved research in the browser** | | | | | |
| open stored result inside the running page: answer shown | < 300 ms | 124 ms | 141 ms | 7 | yes |
| open stored result inside the running page: trades listed | < 300 ms | 137 ms | 220 ms | 7 | yes |
| load the result page directly (files cached): trades listed | < 300 ms | 394 ms | 422 ms | 7 | **no** |
| **Switching trades** | | | | | |
| browser: open the first trade | < 200 ms | 129 ms | 132 ms | 7 | yes |
| browser: next trade, not seen before | < 200 ms | 33 ms | 47 ms | 14 | yes |
| browser: back to a trade already seen | < 200 ms | 9 ms | 10 ms | 14 | yes |
| **Studies (toolkit, no AI)** | | | | | |
| simple: share of green days (SPY, all sessions) [inline], first call in a fresh process | < 1 s | 1.25 s | 1.40 s | 7 | **no** |
| simple: share of green days (SPY, all sessions) [inline], a related call (data already read) | < 1 s | 63 ms | 66 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| simple: share of green days (SPY, all sessions) [inline], the identical call again | near instant | 142 ms | 146 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| simple: share of green days (SPY, all sessions) [pool], first call in a fresh process | < 1 s | 1.68 s | 1.92 s | 7 | **no** |
| simple: share of green days (SPY, all sessions) [pool], a related call (data already read) | < 1 s | 68 ms | 95 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| simple: share of green days (SPY, all sessions) [pool], the identical call again | near instant | 142 ms | 162 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| conditional: after a 2% down day, next day up [inline], first call in a fresh process | < 1 s | 1.35 s | 1.37 s | 7 | **no** |
| conditional: after a 2% down day, next day up [inline], a related call (data already read) | < 1 s | 231 ms | 238 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| conditional: after a 2% down day, next day up [inline], the identical call again | near instant | 232 ms | 256 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| conditional: after a 2% down day, next day up [pool], first call in a fresh process | < 1 s | 1.68 s | 1.72 s | 7 | **no** |
| conditional: after a 2% down day, next day up [pool], a related call (data already read) | < 1 s | 229 ms | 232 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| conditional: after a 2% down day, next day up [pool], the identical call again | near instant | 229 ms | 240 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| intraday: time of the daily high, 2,751 sessions of minutes [inline], first call in a fresh process | < 3 s | 1.37 s | 1.38 s | 7 | yes |
| intraday: time of the daily high, 2,751 sessions of minutes [inline], a related call (data already read) | < 3 s | 251 ms | 266 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| intraday: time of the daily high, 2,751 sessions of minutes [inline], the identical call again | near instant | 239 ms | 252 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| intraday: time of the daily high, 2,751 sessions of minutes [pool], first call in a fresh process | < 3 s | 1.78 s | 2.12 s | 7 | yes |
| intraday: time of the daily high, 2,751 sessions of minutes [pool], a related call (data already read) | < 3 s | 245 ms | 263 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| intraday: time of the daily high, 2,751 sessions of minutes [pool], the identical call again | near instant | 284 ms | 328 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| intraday: +0.5% before -0.5% from the open [inline], first call in a fresh process | < 3 s | 1.29 s | 1.36 s | 7 | yes |
| intraday: +0.5% before -0.5% from the open [inline], a related call (data already read) | < 3 s | 180 ms | 192 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| intraday: +0.5% before -0.5% from the open [inline], the identical call again | near instant | 202 ms | 214 ms | 7 | **no** |
| **Studies (toolkit, no AI)** | | | | | |
| intraday: +0.5% before -0.5% from the open [pool], first call in a fresh process | < 3 s | 1.71 s | 1.83 s | 7 | yes |
| intraday: +0.5% before -0.5% from the open [pool], a related call (data already read) | < 3 s | 184 ms | 208 ms | 7 | yes |
| **Cached identical calculation** | | | | | |
| intraday: +0.5% before -0.5% from the open [pool], the identical call again | near instant | 210 ms | 242 ms | 7 | **no** |
| **Options backtests (toolkit)** | | | | | |
| single 0DTE ATM call 09:35->15:30, 713 sessions [inline], first call | 3-5 s | 14.57 s | 17.32 s | 7 | **no** |
| the same, entry 10:00 (related) [inline] | 3-5 s | 13.52 s | 14.18 s | 7 | **no** |
| **Cached identical calculation** | | | | | |
| single 0DTE backtest, identical call again [inline] | near instant | 13.68 s | 15.07 s | 7 | **no** |
| **Options backtests (toolkit)** | | | | | |
| single 0DTE ATM call 09:35->15:30, 713 sessions [pool], first call | 3-5 s | 14.00 s | 15.56 s | 3 | **no** |
| the same, entry 10:00 (related) [pool] | 3-5 s | 13.11 s | 14.26 s | 3 | **no** |
| **Cached identical calculation** | | | | | |
| single 0DTE backtest, identical call again [pool] | near instant | 12.37 s | 13.23 s | 3 | **no** |
| **Strategy batches** | | | | | |
| run_backtests of 5 related configurations (2 workers) | - | 38.18 s | 38.24 s | 2 | - |
| run_backtests of 20 related configurations (2 workers) | - | 125.55 s | 125.55 s | 1 | - |
| 100 related configurations, extrapolated linearly from the 20 (x5; not run) | 30-60 s | 627.75 s | 627.75 s | 1 | **no** |
| **MCP** | | | | | |
| python -m strata.mcp_server: process start -> initialised session | - | 338 ms | 389 ms | 7 | - |
| first list_tools | - | 1 ms | 2 ms | 7 | - |
| describe_data through MCP (calls after the first; first call in raw.json) | - | 6 ms | 6 ms | 7 | - |
| plan_guide through MCP (calls after the first; first call in raw.json) | - | 6 ms | 6 ms | 7 | - |
| run_study (simple) through MCP (calls after the first; first call in raw.json) | < 1 s | 77 ms | 87 ms | 7 | yes |
| run_study (intraday) through MCP (calls after the first; first call in raw.json) | < 3 s | 130 ms | 147 ms | 7 | yes |
| run_backtest through MCP (calls after the first; first call in raw.json) | 3-5 s | 12.63 s | 12.94 s | 2 | **no** |
| **Conversation (Claude Code bridge, stand-in program, no model)** | | | | | |
| start() returns (question accepted) | immediate | 2 ms | 4 ms | 7 | yes |
| a whole stand-in turn read and stored | - | 228 ms | 341 ms | 7 | - |
| **Cancellation** | | | | | |
| stop() returns | < 500 ms | 0 ms | 2 ms | 7 | yes |
| stop() -> the conversation reads as stopped | < 500 ms | 193 ms | 198 ms | 7 | yes |
