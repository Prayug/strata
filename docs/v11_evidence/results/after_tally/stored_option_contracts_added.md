# The stored option trades: two phrases corrected and two counts added

Added on 2026-12-06, after the fourth check of the report. `stored_option_contracts.md` beside this file is left as it
was written on 2026-12-05 (its hash is in the scoring log); what is wrong in it is said here.

## Two phrases of that file say "the engine" where they mean a research plan

It says of the rows that expire more than 7 days out "(scattered; the engine prices intraday only up to 7 days)", and
"So an options trade more than 7 days out can be tested only on SPY, only entered and exited at a close, and only
through 2025-12-12." Both are true of a research plan and not of the engine:

- The 7 days are a rule of the plan path. Left to choose its prices (`prices` "auto"), a plan uses the stored
  one-minute trades only when every leg can only expire within 7 days of the entry, and the end-of-day quotes
  otherwise (`backend/strata/plan/prices.py`, `INTRADAY_MAX_DAYS` and `price_mode`). A plan that asks for the
  one-minute trades by name is refused when a leg always expires more than 7 days after the entry
  (`backend/strata/plan/validate.py`); one whose leg only sometimes does is not refused.
- The engine itself has no such bound: a strategy of the older path names the days to expiration it wants, and the
  engine takes the stored expiration that matches, when there is one (`backend/strata/engine/selection.py`,
  `_choose_expiration`; `backend/strata/engine/models.py`, `dte`).

## Counts

Made by `scripts/stored_options_added.py` from the index files (the market store is not in the repository) and, for the
strike band, by the application's own measure (`strata.collector.service.stored_universe`):

```
SPY: 335,734 rows on 719 sessions; expiring more than 7 days out: 2,563 rows on 142 sessions, 2024-02-01 to 2026-11-25; by status {'empty': 790, 'ok': 1773}
    by month (sessions, rows): 2024-02 (4, 56), 2024-04 (7, 105), 2024-05 (2, 28), 2024-07 (4, 56), 2024-08 (4, 69), 2024-09 (4, 56), 2024-11 (4, 49), 2024-12 (4, 82), 2025-01 (7, 98), 2025-02 (3, 40), 2025-03 (15, 199), 2025-04 (12, 157), 2025-05 (2, 28), 2025-06 (2, 28), 2025-08 (2, 28), 2025-10 (3, 42), 2025-11 (9, 98), 2025-12 (4, 63), 2026-01 (2, 28), 2026-02 (6, 77), 2026-03 (11, 152), 2026-05 (2, 35), 2026-06 (8, 105), 2026-07 (4, 49), 2026-10 (6, 77), 2026-11 (11, 758)
QQQ: 303,809 rows on 719 sessions; expiring more than 7 days out: 0 rows on 0 sessions
IWM: 136,154 rows on 719 sessions; expiring more than 7 days out: 88 rows on 7 sessions, 2026-11-17 to 2026-11-25; by status {'empty': 25, 'ok': 63}
    by month (sessions, rows): 2026-11 (7, 88)
the reach of the stored strikes from the previous close, median over every stored session: {"IWM": "3.22%", "QQQ": "3.09%", "SPY": "3.08%"}
the reach of the stored strikes from the previous close, median over the last 45 days: {"IWM": "3.18%", "QQQ": "3.08%", "SPY": "3.08%"}
```
