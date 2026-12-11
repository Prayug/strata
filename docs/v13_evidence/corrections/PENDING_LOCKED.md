# PENDING_LOCKED: patches for files locked tonight

Updated by w4 INT-B, 2026-12-11 ~06:20 PST. Still locked: backend/strata/engine/**, plan/backtest.py, plan/audit.py, plan/prices.py,
plan/worker.py (an engineer is correcting the engine). Everything else below was applied by INT-B (STATUS line on each); nothing deleted.
Also still pending (not a patch in this file): w2-RS W1 (plan/worker.py Pool affinity, profile item 4a) -- locked.

# STILL PENDING

---------------------------------------------------------------------------------------------------------------------------------
## 3. backend/strata/plan/backtest.py  (owner PERF-engine)  -- asked by w2-R2-studies-insight patch 3
Reason: a zero-cost headline says "made $1,964 after $0.00 of costs" with no warning.
OLD (line ~1344-1345; the first line is kept, only the second changes and is joined with `+`):
```
    return (f"{head}: {f['trades']:,} trade{'s' if f['trades'] != 1 else ''}, {f['win_rate_percent']:.1f}% profitable, {word} of {money(abs(net)) if net else '$0.00'} "
            f"after {money(f['total_costs'])} of costs (average {money(f['average_pnl'])} a trade).{gap_words}")
```
NEW:
```
    return (f"{head}: {f['trades']:,} trade{'s' if f['trades'] != 1 else ''}, {f['win_rate_percent']:.1f}% profitable, {word} of {money(abs(net)) if net else '$0.00'} "
            + (f"after {money(f['total_costs'])} of costs" if f['total_costs'] else "with no costs assumed (the analysis gives the costs at which it would break even)")
            + f" (average {money(f['average_pnl'])} a trade).{gap_words}")
```
Then run tests that pin backtest headlines (grep "of costs (average" in tests/).
STATUS: STILL PENDING (plan/backtest.py locked). Checked 06:20: the OLD text is still in the file (grep).

# APPLIED BY INT-B (kept for the record)


Compiled by w4 INT-A, 2026-12-11 ~06:00 PST, from every w2-*.md / w3-*.md "PATCHES FOR OTHERS" and from the test runs of INT-A.
Each OLD text below was checked against the working tree at ~06:00 (grep, exactly one match) unless marked otherwise. Already applied
by the owners (NOT repeated here): app.py futures router (U3-1), app.py daily candle time at UTC midnight (U0-2, now calendar.timegm).
Note: INT-A moved ENGINE_VERSION to "7.2.1" (backend/strata/config.py), so the 7.2.1 entries of plan/affected.py now apply.

Ordered by file.

---------------------------------------------------------------------------------------------------------------------------------
## 1. backend/strata/mcp_server.py  (owner RS-results)  -- asked by w2-M-mac-app P2 (macos-app-1 and -5)
Reason: the advice names an install that does not work inside the app; and a tool server that imported code other than its
engine's must refuse (strata.desktop.code_check exists; STRATA_ENGINE_CODE is passed to the server's config by ai/claude_code.py,
applied by INT-A as M-P3).
OLD (line ~379):
```
        print("The MCP server needs the `mcp` package, which is not installed here. Install it with: pip install 'strata[mcp]'", file=sys.stderr)
        return 3
```
NEW:
```
        print("The MCP server needs the `mcp` package, which is not installed in this Python environment. In the Strata application: "
              "Strata menu, Check for Updates, Install the Research Tools. In a terminal, in the Strata folder: "
              "uv pip install -p backend/.venv/bin/python -e 'backend[mcp,ml]' (or backend/.venv/bin/pip install -e 'backend[mcp,ml]' "
              "where that environment has pip).", file=sys.stderr)
        return 3
    # V13 (macos-app-1): this tool server imported the code that is on disk now; it answers nothing for an engine that runs other code
    from strata.desktop import code_check
    chk = code_check()
    if not chk["same"]:
        print(chk["sentence"], file=sys.stderr)
        return 4
```
STATUS: APPLIED by INT-B (06:06): exactly as written; tests/test_v11_plan_cli.py's install-advice assert updated (macos-app-5). Proof: exit 4 + sentence.

---------------------------------------------------------------------------------------------------------------------------------
## 2. backend/strata/plan/affected.py  (owner RS-results)  -- asked by w3-FX-stats patch 9
(a) statistics-5 sentence. OLD (line ~191):
```
        "Its outcome spans several sessions, so neighbouring sessions share part of it; its range now comes from resampled "
        "blocks and it gets no z-test (the stored range is too narrow)."),
```
NEW:
```
        "Its outcome spans several sessions, so neighbouring sessions share part of it; its range now comes from whole calendar "
        "blocks taken as independent draws (or is not given) and it gets no z-test (the stored range is too narrow)."),
```
(b) after the three existing "7.2.1" entries (recompute-backtests-1, recompute-backtests-2, data-time-2), add:
```
    Fix("statistics-review-S1-S3", "7.2.1", ("study",), _spans_sessions,
        "Its outcome reads several sessions (a rolling window, a calendar period's final close, a streak, or an open to a later close "
        "count now), so neighbouring sessions share it; its range now comes from blocks three times the outcome's window (or is not "
        "given) and it gets no z-test."),
    Fix("statistics-review-S4", "7.2.1", ("study",), _any_or_not,
        "A session chosen through one part of an any (or not) while another part could not be checked is now not evaluable, so its "
        "count, baseline and comparison can differ."),
    Fix("statistics-review-S8", "7.2.1", ("study",), _small_counts_10,
        "A smallest expected count under 10 now gets the exact test instead of the normal approximation."),
```
with
```
def _any_or_not(rec):
    import json
    return None if any(k in json.dumps(_plan(rec).get("where") or []) for k in ('"type": "any"', '"type": "not"')) else False
```
and `_small_counts_10` = a copy of `_small_counts` with `< 10`, the expected count being `min(n*p, n*(1-p))` of both groups (the
baseline's other sessions included). The S1 predicate widens by itself (`_spans_sessions` calls `stats.horizon`).
(c) suggestion of INT-A (not asked by anyone; check before adding): analytics/metrics.py now measures `benchmark_return` and the
benchmark line from the close BEFORE the first session (w2-ED patch 2, applied by INT-A). If plan backtests show a benchmark figure,
add a "7.2.1" backtest entry saying "The buy-and-hold figure now starts from the close before the first session (before, the first
session's move was left out)." If they do not, nothing.
STATUS: APPLIED by INT-B: (a) and (b) as written (`_small_counts_10` via a shared `_min_expected`; statistics-6 `_small_counts` now also uses the expected count < 5); (c) DECIDED: plan backtests carry no benchmark (backtest.py sets "benchmark": None), so no plan entry; instead `notices()` tells older runs (results/<id>/result.json, 124 of 152 in the snapshot carry benchmark_return) where buy-and-hold now starts. Futures records now get three 7.2.1 futures entries (F1 decided, F2-F3 may for level_break/first_passage, F4-F12 may).

---------------------------------------------------------------------------------------------------------------------------------
## 4. backend/strata/plan/library.py  (owner RS-results)
(a) asked by w2-U0-shell patch 1: result cards' histograms read `value_kind` (frontend-1 on cards). OLD (line ~785):
```
        picture = {"type": "histogram", "caption": "How the value was spread over the sessions.", "edges": h["edges"],
                   "counts": h["counts"]}
```
NEW:
```
        picture = {"type": "histogram", "caption": "How the value was spread over the sessions.", "edges": h["edges"],
                   "counts": h["counts"], "value_kind": ms[0].get("value_kind")}
```
(if `ms[0]` carries no `value_kind` there, use `I._value_kind(record, 0)` as insight.py does at line ~838).
(b) asked by w2-INT-tools E (hook P11), w2-U3-futures-pages patch 2 and w2-U5-result-actions patch 2 (deduplicated): a futures
record's view. Today `result_view` of a futures record raises KeyError 'entry_date' in insight.py; lib_api.py's `_futures_view`
works around it (it merges `asset_class: "future"` and the futures block), so /r/<futures id> works without this; the hook makes
the library itself right (and cards/entries of futures results). In `_base_view`, in the `base = {...}` dict (line ~586-587) add
`"asset_class": rec.get("asset_class")` after `"plan": rec.get("plan") or {}`, and right after the dict:
```
    if rec.get("asset_class") == "future":
        from strata.futures import tools as FT
        return {**base, **FT.library_view(rec)}
```
After it, lib_api's `_futures_view` keeps working (it merges its block into whatever the library returns).
STATUS: APPLIED by INT-B: (a) value_kind from ms[0] (insight.study_measures carries it); (b) asset_class in base + futures layout from FT.library_view.

---------------------------------------------------------------------------------------------------------------------------------
## 5. backend/strata/plan/result.py  (owner RS-results)  -- asked by w3-FX-stats patch 3 (S8: say which test made the figure)
OLD (line ~115):
```
                                                 "difference_points": rest["difference_points"], "p_value": rest["p_value"]}
```
NEW:
```
                                                 "difference_points": rest["difference_points"], "p_value": rest["p_value"], "method": rest["method"]}
```
OLD (line ~618):
```
                    out["difference"] = {"between": [g1.label, g2.label], "difference_points": tp["difference_points"], "p_value": tp["p_value"]}
```
NEW:
```
                    out["difference"] = {"between": [g1.label, g2.label], "difference_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}
```
OLD (line ~622):
```
                    out["difference"] = {"between": [g1.label, g2.label], "difference_of_means": tm["difference"], "p_value": tm["p_value"]}
```
NEW:
```
                    out["difference"] = {"between": [g1.label, g2.label], "difference_of_means": tm["difference"], "p_value": tm["p_value"], "method": "welch"}
```
STATUS: APPLIED by INT-B: the three `method` copies.

---------------------------------------------------------------------------------------------------------------------------------
## 6. backend/strata/plan/toolkit.py  (owner RS-results)  -- asked by w3-FX-stats patch 4 (S5: compare_results p-value for studies)
OLD (line ~1377):
```
                    out["difference"] = {"percentage_points": tp["difference_points"], "p_value": tp["p_value"]}
```
NEW:
```
                    out["difference"] = {"percentage_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}
```
then, right before (line ~1387)
```
            if any((r.get("plan") or {}).get("groups") or (r.get("plan") or {}).get("split_by") for r in recs):
```
insert
```
            if isinstance(out.get("difference"), dict):
                # the same rule as run_study: no independent-samples test for an outcome several sessions long, nor for two
                # results that share sessions (one result's sessions inside the other's are not an independent sample)
                ST.withhold_difference(out["difference"], max(ST.horizon((r.get("plan") or {}).get("measure")) for r in recs))
                days = [set((m.get("hits") or []) + (m.get("misses") or [])) | {str(v[0]) for v in m.get("values") or []} for m in ms]
                shared = len(days[0] & days[1]) if len(days) == 2 else 0
                if shared and out["difference"].get("p_value") is not None:
                    out["difference"]["p_value"] = None
                    out["difference"]["p_value_withheld"] = f"the two results share {shared:,} sessions, so they are not independent samples"
```
and in the pair fields of the backtest comparison (line ~1319)
OLD: `"a_better", "b_better", "ties", "sign_p_value", "verdict")}`
NEW: `"a_better", "b_better", "ties", "sign_p_value", "lag", "method", "withheld", "verdict")}`
(frontend/src/pages/v12/api.ts `Pair` already carries the optional `lag`, `method`, `withheld` and nullable interval/t/p: INT-A
applied FX-stats patch 6). Re-run scratchpad/review/statistics/compare_studies.py: expected difference p_value None.
STATUS: APPLIED by INT-B: all three parts (plus `method: welch` on the of_means difference); compare_studies.py re-run on sandbox intb: difference p_value None, p_value_withheld 'the outcome spans 10 sessions ...'.

---------------------------------------------------------------------------------------------------------------------------------
## 7. Tests that fail on the locked files' in-progress state (listed, not changed by INT-A)
- backend/tests/test_v13_fix_e_toolkit.py (file not locked; the behaviour is toolkit.py's, owner RS-results, in progress):
  * test_an_unexpected_failure_inside_a_tool_is_returned_as_an_error_without_its_python_message: monkeypatching
    `kit.results.save` to raise no longer makes run_study return an error (KeyError 'error'): run_study no longer stores through
    `ResultStore.save`, or it catches the failure elsewhere.
  * test_a_result_of_an_older_engine_is_not_written_over_by_the_same_plan_run_after_the_engine_changed: the second run of the same
    plan no longer replaces the stored `question` ("older engine" kept, test expects "same engine"). This looks like a deliberate
    change (w2-U5 noted that a same-id save replaced the record whole and dropped its origin); if so, RS should update the test's
    expectation with a comment naming the change; if not, it is a regression in toolkit.py.
- (see the test status in w4-INT-A.md for anything else)
STATUS: RESOLVED by INT-B: both fix_e_toolkit tests updated per w2-RS T1 (deliberate: create() never replaces; repeat answered from the stored record); test_v12_tools per T4.

