# w7-studyback (users r2 BACKEND pass: A1/C-1, A3/C-2 server side, B5)

Files edited: backend/strata/plan/{validate,schema,result}.py; backend/strata/plan/insight.py ONLY `_value_kind` and the one
line in `study_measures` that calls it. New tests: backend/tests/test_v13_fix7_studyback_units.py (7),
backend/tests/test_v13_fix7_studyback_not_evaluable.py (2). Not touched: study.py, recheck.py, agree.py, render.py (no change
needed there; no calculation changed). docs/PLAN_STUDY.md does not exist.

## A1 / contract C-1: a scaled percent change was shown as a percent (REAL, blocker)
- Reproduced: sandbox copy <scratch>/sb_studyback_w7 (cp -Rc of sandbox/users2).
  Stored headlines: 1d81bf227a57 "average +14.79%" (the plan's assumptions: dollars on $10,000 = percent change x 100),
  b3b3a8886d45 "averages -0.40% (... from -135.23% to +192.49%)" (assumptions: "times 100 to turn percent into basis points"),
  bcd2abc0063c "2016-2019: average -0.40%".
- Root cause: `validate.kind` calls percent x constant a percent (multiply keeps the one non-number kind), and every sentence
  and the page's `value_kind` used it. `kind` is right for checking a plan (a scaled change against a scaled threshold), so it
  stays; what a READER is shown is decided separately.
- Change:
  - validate.py: `percent_scale(v)` (the constant a percent value is multiplied by: 1 for a bare change, 100 for "times 100";
    through abs/negate, add/subtract a constant (a cost of 1 bp), min/max, rolling; a non-constant plain number such as
    change/|change| (a sign) does not change the scale; None for mixed scales) and `shown_kind(v)` = kind, except a percent
    with scale != 1 (or an unknown scale) is "number".
  - schema.py: `Statistics.unit` (optional, 1-16 characters, whitespace normalised, refused if it contains "%" or "percent"
    or a control character). Absent fields are not dumped, so plan ids of stored results do not change (tested).
  - result.py: `measure_unit(measure, plan)` -> (kind, unit_label): "percent" for a bare percent; a scaled percent is "number"
    with the declared `unit`, else "bp" when the factor is 100 and the plan's assumptions/title/group labels say basis points
    (bp/bps), else "$ per $N" when the factor is s, N = 100 s, and the plan names "$N" (percent change x 100 is exactly dollars
    per $10,000; only when the plan names $10,000), else None (the bare number). `fmt_measure(x, measure, plan)` prints it
    ("+14.79 $ per $10,000", "-0.40 bp", two decimals, signed like before). `state` and `_group_figure` (measure.headline,
    the result's headline, groups and splits) use it; a share ("above zero on 50.1%") stays a percent.
  - result.py: `read_units(rec)`: a confirmed stored study is READ with the headline of each scaled measure (the record's
    headline and each `more[i].headline`) said again from the stored `_raw` figures by the same `headline()`; measures that are
    not scaled keep their stored sentence; no figure changes; the input dict is not modified; a backtest, a withheld or empty
    study, or a plan with no scaled measure is returned as is (the same object). It needs one call where records are loaded
    (patches for the assistant engineer below); Store.save refuses to overwrite an existing record, so nothing is rewritten.
  - insight.py `_value_kind` now returns {"value_kind", "unit_label"} from `RS.measure_unit`; the calling line spreads it, so
    every study measure view carries `value_kind` ("number" for a scaled percent) and `unit_label` (fixed name, C-1).
- Test: test_v13_fix7_studyback_units.py (7 tests, synthetic figures): scales and kinds; the label rules (bp, $ per $10,000,
  declared unit, none); the `unit` field's validation and that plan ids do not change; the sentence prints "-0.40 bp" and no
  "-0.40%" while the share stays "50.1%"; read_units corrects a stored record's headline and `more` without changing the
  input or any figure, and study_measures gives ("number", "bp"); records with nothing scaled are returned untouched.
  FAILS WITHOUT THE FIX: yes, all 7 on the pre-fix code snapshot snap_r2/backend (seen: e.g. the old headline
  "...averages -0.40% (median +0.17%; from -135.23% to +192.49%)" fails the "-0.40 bp" assertion).
- Seen fixed: on a scratch copy of backend with the patches below applied, on the sandbox copy:
  - get_result 1d81bf227a57: "average +14.79 $ per $10,000, median +3.42 $ per $10,000 (562 sessions); all other days ...
    average -1.47 $ per $10,000"; no "dd.dd%" value left in the whole tool output (the frequency measure's "50.5% ... The
    difference is 2.0 percentage points" is a real percent and stays).
  - get_result b3b3a8886d45: "averages -0.40 bp (median +0.17 bp; from -135.23 bp to +192.49 bp); it is above zero on 50.1%";
    23 "bp" values in the output (insight's sentences included once the words patch is in), no "dd.dd%".
  - get_result bcd2abc0063c: "2016-2019: average -0.40 bp, median +0.17 bp (992 sessions); 2020-2022: average -0.46 bp ...".
  - library.result_view (the page's data): 1d81bf227a57 measures [("number", "$ per $10,000"), (None, None)];
    bcd2abc0063c [("number", "bp")]; headlines as above. Without the load patches the stored headline is served unchanged
    (value_kind/unit_label are right either way, since they come from my insight line).

## A3 / C-2 server side: one year cutoff (REAL; nothing left in my files)
- `YEAR_MIN_SESSIONS = 20` is defined by the words engineer in insight.py (line ~40) and used there. grep of result.py,
  study.py, recheck.py, render.py, stats.py, agree.py: none of my files writes a year range or has a year cutoff, so there was
  no second constant to remove. Nothing changed by me.

## B5: the left-out dates named with their reasons (REAL)
- Reproduced: get_rows {"result_id": "b3b3a8886d45", "which": "not_evaluable"} returns the date 2019-08-12 with values
  [null, null] and nothing saying why it was left out (the users' "names nothing" case on futures is the futures engineer's).
- Root cause: the record keeps only the dates (study.select's `ne`), and get_rows lists them with the evidence columns; no
  reason is put into words. No calculation is missing: the evidence plan already holds every condition's observations.
- Change: result.py `not_evaluable_why(plan, ev, by_date, dates, group)` -> {date: "condition 1 (<condition>) has no value for
  <value>"}, from the observations the two calculations gave (evidence_plan every_session); a condition whose missing value is
  not among the listed columns gets a reason that says so (never empty). The wiring is in toolkit.py (patch below).
- Test: test_v13_fix7_studyback_not_evaluable.py (2 tests, synthetic rows). FAILS WITHOUT THE FIX: yes (the function does not
  exist before; the old behaviour had no reason at all).
- Seen fixed (scratch copy with the toolkit patch, sandbox copy): rows [{"date": "2019-08-12", "values": [null, null],
  "why": "condition 1 (either the price at 10:00 is above the previous close or the price at 10:00 is below the previous
  close) has no value for the percent change from the previous close to the price at 10:00"}].

## Stored results affected
None: no figure, trade or count changes; only how scaled values are written when read. No affected.py entry.

## Tests run
- Repo: tests/test_v13_fix7_studyback_units.py + tests/test_v13_fix7_studyback_not_evaluable.py: 9 passed.
- Scratch copy of the repo backend at 08:33:52 (cp -Rc, PYTHONPATH to the copy): test_v12_insight, test_v12_library,
  test_v13_fix4_assistant_w5, test_v13_fix_b_compare, test_v11_schema, test_v11_validate, test_v13_rs_results, test_v11_agree,
  test_v11_guide, test_v11_recheck, test_v11_render, test_v11_study, test_v11_toolkit and my two: 1171 passed, 12 skipped,
  0 failed.
- Scratch copy with ALL patches below applied: test_v11_guide, test_v11_toolkit, test_v12_insight, test_v12_library,
  test_v12_tools, my two: all pass (guide 2768 words / 19,493 characters against the 2,780 / 19,600 budget). In that copy
  (taken at 08:32) test_v13_rs_results::test_stale_is_null... failed on `stale["level"]` = the assistant's in-progress C-3
  change in toolkit.py, not mine (the later copy passes it).
- Earlier copy at 08:29 showed the same stale-level failure; same cause.
- `cd backend && .venv/bin/python -c "import strata.api.app"`: import ok.

## NOT done
- Library CARDS of results stored before this fix: the card headline comes from the `.head.json` file (public_head), which has
  no plan, so it still says "%" for 1d81bf227a57 etc. until the head is read with its record (new results are right). A fix:
  in library.public_head, for a confirmed study whose headline contains "%", use RS.read_units(record(h["result_id"]))
  ["headline"] (costs one record read per such card; not written as a patch, the owner/assistant decides).
- chart_data's histogram `unit` gets "" (bare number) for a scaled measure with the patch below, not the unit_label.
- B5 reasons are given only for plan studies via get_rows (the page's "What was left out?" list is the page engineers').
- No browser test touched by me; page engineers read `value_kind`/`unit_label` per C-1.

## PATCHES FOR OTHERS

### 1. assistant: backend/strata/plan/toolkit.py, Store.load (A1: read stored records in their unit)
old:
```
        return json.loads(p.read_text())

    def heads(
```
new:
```
        return RS.read_units(json.loads(p.read_text()))  # users r2 A1 (C-1): a scaled percent change is said in its unit when read

    def heads(
```

### 2. assistant: backend/strata/plan/library.py, `_cached` (A1: the pages read stored records in their unit)
old:
```
    if not isinstance(rec, dict):
        raise LibraryError("not_found", f"The stored result {rid} cannot be read.")
    derived: dict = {}
```
new:
```
    if not isinstance(rec, dict):
        raise LibraryError("not_found", f"The stored result {rid} cannot be read.")
    from strata.plan import result as RS
    rec = RS.read_units(rec)  # users r2 A1 (C-1): a scaled percent change is said in its unit, worked out when the record is read
    derived: dict = {}
```

### 3. assistant: backend/strata/plan/toolkit.py, tool_get_rows (B5: each left-out session with its reason)
old:
```
        rows = [{"date": d, **({"outcome": label[d]} if d in label else {}), "values": [_cell(x, k) for x, k in zip(by_date.get(d) or [None] * len(kinds_), kinds_)]} for d in dates]
```
new:
```
        rows = [{"date": d, **({"outcome": label[d]} if d in label else {}), "values": [_cell(x, k) for x, k in zip(by_date.get(d) or [None] * len(kinds_), kinds_)]} for d in dates]
        if which == "not_evaluable":  # users r2 B5: each left-out session with the condition it could not check and the value it lacks
            why = RS.not_evaluable_why(plan, ev, by_date, dates, gi)
            rows = [{**r, "why": why.get(r["date"])} for r in rows]
```
(and in the get_rows tool description, after "| not_evaluable." you may add: "not_evaluable rows carry `why`.")

### 4. assistant: backend/strata/plan/toolkit.py, units of get_rows columns and chart_data (A1: no "%" on a scaled value)
old: `kinds_ = [V.kind(c.value) for c in ev.measure.columns]`
new: `kinds_ = [V.shown_kind(c.value) for c in ev.measure.columns]  # users r2 A1: a scaled percent is not a %`
old: `"unit": UNIT.get(V.kind(measure.value), "")`
new: `"unit": UNIT.get(V.shown_kind(measure.value), "")`
old: `"unit": UNIT.get(V.kind(measures[0].value), "")`
new: `"unit": UNIT.get(V.shown_kind(measures[0].value), "")`

### 5. assistant: backend/strata/plan/guide.py (A1: the plan guide's sentence; keeps the study guide under its word budget: 2,768 of 2,780)
old:
```
  from these. A split also gives the overall figure.
```
new:
```
  from these. A split also gives the overall figure.
  A percent change times a constant (100: basis points) is not a percent: set the statistics measure's "unit" ("bp",
  "$ per $10,000"). Never tell the user to read "%" as another unit.
```

### 6. words: backend/strata/plan/insight.py, `_value_text` and `_fmt_measure` (A1: insight's own sentences print the unit)
old:
```
    plan = _plan(record)
    try:
        return _fmt_measure(plan.measures()[index], x)
    except Exception:  # noqa: BLE001
        return f"{float(x):,.4g}"


def _fmt_measure(m, x) -> str:
    """A value of the statistics measure `m` (a plan node) in its own unit."""
    from strata.plan import result as RS, validate as V
    return RS.fmt(x, V.kind(m.value), RS._signed(m.value))
```
new:
```
    plan = _plan(record)
    try:
        return _fmt_measure(plan.measures()[index], x, record.get("plan"))
    except Exception:  # noqa: BLE001
        return f"{float(x):,.4g}"


def _fmt_measure(m, x, plan=None) -> str:
    """A value of the statistics measure `m` (a plan node) in the unit a reader is shown: a percent change the plan scales by a
    constant is a number with its unit ("+14.79 bp"), never a percent (result.fmt_measure; users r2 A1, contract C-1)."""
    from strata.plan import result as RS
    return RS.fmt_measure(x, m, plan)
```
and
old: `row["value"] = _fmt_measure(own, m.get("mean")) if own`
new: `row["value"] = _fmt_measure(own, m.get("mean"), record.get("plan")) if own`

All six were applied together on a scratch copy and the tests listed above passed there.

## Browser tests affected
None run or changed by me. Pages that read `value_kind` now get "number" (and `unit_label`) for scaled measures
(studypage engineer, C-1).
