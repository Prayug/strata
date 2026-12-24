# Evidence of version 14

What [the report](../V14_REPORT.md) says was measured, as it was printed. Everything here comes from an invented market on an Apple M1 with 8 GB; none of it says
anything about real prices.

- `performance/both_versions.txt`: Strata 13 and 14 on the same work, one line per run. `s280` and `s713` are the number of trading days. `first`, `second` and `identical`
  are one options test in a new worker, another one after it, and the first one asked for again. The plans are in `plans.py`, the order of the runs in `speed_final.sh`.
- `performance/pages.json`: how long the pages of Strata 14 took in Chrome, every single time.
- `tests/summary.txt`: the last whole runs, with the reason of every skipped test. `tests/mac_application.txt`: the 70 scenarios of the Mac application.
- `tests/strata_13_after_14.txt`: Strata 13 on a library that Strata 14 had worked in.
