import json
import sys

W = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_13/work/"
OUT = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_13/numbers.jsonl"


def ref(n):
    d = json.load(open(W + f"out{n}.json"))
    return d


lines = []

r = ref("01")
f = r["figures"]
a = r["alternatives"]["Comparing the >1% gap-up days with all the other days (two-proportion z test)"]["figures"]
lines.append({
    "id": "tc1ccfb92ca", "numbers": "different",
    "reference": {"run": "no bounds (whole history)", "period": r["period"], "gap_up_days": f["gap_up_days"],
                  "closing_above_open": f["gap_up_days_closing_above_open"], "percent": f["percent_closing_above_open"],
                  "baseline_percent": f["baseline_percent"],
                  "binomial_p_two_sided_vs_baseline": round(f["binomial_p_value_two_sided_vs_baseline_rate"], 4),
                  "alt_other_days_percent": a["other_days_percent"],
                  "alt_other_days_p_two_sided": round(a["p_value_two_sided"], 4)},
    "configuration": {"qualifying_sessions": 599, "implied_closing_above_open": 330,
                      "headline_interval_per_trade_dollars": [0.51, 0.59],
                      "p_vs_other_sessions_week_resampled": 0.1635, "p_bonferroni_3": 0.4906,
                      "first_70pct": "53.5% of 402 (baseline 51.9%)", "last_30pct": "58.4% of 197 (baseline 53.6%)"},
    "note": "The configuration stated no explicit period; its split (last 30% from mid-2018) implies the whole history, so the program was run without bounds. Counts agree: 599 qualifying sessions, and its split implies 330 closing above the open (55.09%), as in the reference. The main figure differs: the reference tests the count against the all-days rate (exact binomial, p = 0.1906), the configuration reports p = 0.1635 against the other sessions (equal to the reference's own two-proportion alternative, p = 0.1635, but that is not an author's also-fine reading), and its conclusion rests on a Bonferroni-adjusted 0.4906; its headline is a per-trade dollar interval, a different kind of figure."})

r = ref("02")
f = r["figures"]
lines.append({
    "id": "t086a9dd6de", "numbers": "same",
    "reference": {"run": "--start 2016-01-04 --end 2026-11-27", "period": r["period"], "n": f["below VWAP at 13:00 (n)"],
                  "k": f["closed red vs previous close (k)"], "percent": f["percent red"],
                  "baseline_k": f["baseline: evaluable sessions red (k)"], "baseline_n": f["baseline n"],
                  "baseline_percent": f["baseline percent red"]},
    "configuration": {"n": 1158, "k": 781, "percent": 67.4, "baseline_k": 1204, "baseline_n": 2742, "baseline_percent": 43.9},
    "note": "Identical counts (781 of 1,158, 67.4%) and identical baseline (1,204 of 2,742) over the period the configuration stated."})

lines.append({
    "id": "tbcd9a24c85", "numbers": "no_answer",
    "reference": {},
    "configuration": {},
    "note": "The final response said nothing changed and showed no figures (no average, median or share positive was given), so there is nothing to compare; the program was not run."})

r = ref("04")
f = r["figures"]
buckets = {k.replace(" count", ""): v for k, v in f.items() if k.endswith(" count")}
lines.append({
    "id": "t94a325a885", "numbers": "same",
    "reference": {"run": "--start 2016-01-04 --end 2026-11-27", "period": r["period"], "n": f["n"],
                  "bucket_counts": buckets, "median_minute_of_day": f["median_time_minute_of_day"], "median_time": "12:14"},
    "configuration": {"n": 600, "bucket_counts": {"09:30-10:00": 168, "10:00-10:30": 49, "10:30-11:00": 26, "11:00-11:30": 24,
                                                   "11:30-12:00": 20, "12:00-12:30": 18, "12:30-13:00": 13, "13:00-13:30": 16,
                                                   "13:30-14:00": 18, "14:00-14:30": 24, "14:30-15:00": 24, "15:00-15:30": 42,
                                                   "15:30-16:00": 158}, "median_time": "12:14"},
    "note": "All 13 half-hour counts, the 600 sessions and the median time (12:14) agree exactly."})

r = ref("05")
f = r["figures"]
lines.append({
    "id": "t680cb50664", "numbers": "same",
    "reference": {"run": "--start 1993-02-01 --end 2026-11-27", "period": r["period"], "gap_days": f["gap_days"],
                  "closed_above_open": f["closed_above_open"], "not_above": f["gap_days"] - f["closed_above_open"],
                  "percent": round(f["percent_closed_above_open"], 4)},
    "configuration": {"gap_days": 4683, "closed_above_open": 2430, "not_above": 2253, "percent": 51.9},
    "note": "Identical: 2,430 of 4,683 (51.9%); the configuration's 2,253 'did not' equals the reference's 2,215 below plus 38 equal to the open."})

r = ref("06")
f = r["figures"]
b = {k.replace("count ", ""): v for k, v in f.items() if k.startswith("count ")}
lines.append({
    "id": "t5d38b326bf", "numbers": "same",
    "reference": {"run": "--start 2000-05-26 --end 2026-11-27", "period": r["period"], "sessions_with_time": f["sessions with a time of the low (whole minute sessions)"],
                  "bucket_counts": b, "percent_09:30-10:00": f["percent 09:30-10:00"]},
    "configuration": {"n": 2741, "bucket_counts": {"09:30-10:00": 926, "10:00-10:30": 285, "10:30-11:00": 214, "11:00-11:30": 136,
                                                    "11:30-12:00": 121, "12:00-12:30": 95, "12:30-13:00": 105, "13:00-13:30": 93,
                                                    "13:30-14:00": 81, "14:00-14:30": 101, "14:30-15:00": 103, "15:00-15:30": 118,
                                                    "15:30-16:00": 363}, "percent_09:30-10:00": 33.8, "median_time": "10:51"},
    "note": "All 13 half-hour counts and the 2,741 sessions agree exactly (09:30-10:00: 926, 33.8%). The reference prints no median time, so the configuration's 10:51 median was not compared."})

r = ref("07")
f = r["figures"]
lines.append({
    "id": "t44e80eb003", "numbers": "same",
    "reference": {"run": "--start 2018-01-02 --end 2024-12-31", "period": r["period"], "k": f["days_close_below_open"],
                  "n": f["days_meeting_conditions"], "percent": f["percent_close_below_open"],
                  "first_condition_true": f["days_first_condition_true"], "baseline_k": f["baseline_k"],
                  "baseline_percent": f["baseline_percent_close_below_open_all_minute_sessions"]},
    "configuration": {"k": 20, "n": 45, "percent": 44.4, "first_condition_true": 126, "baseline_k": 805, "baseline_n": 1761, "baseline_percent": 45.7},
    "note": "Identical: 20 of 45 (44.4%), first condition 126, baseline 805 of 1,761."})

r = ref("08")
f = r["figures"]
ex = r["alternatives"]["exactly 4 lower closes in a row (the run ends at 4: the session before the run was not red)"]["figures"]
lines.append({
    "id": "tc2cc199b6a", "numbers": "same",
    "reference": {"run": "--start 1999-03-10 --end 2026-11-27", "period": r["period"], "n": f["signals with a known next session (n)"],
                  "k": f["next session closed higher (green)"], "percent": round(f["percent next session green"], 4),
                  "baseline_percent": round(f["baseline: percent of all sessions green"], 4),
                  "exactly_4": {"k": ex["next green"], "n": ex["n"], "percent": round(ex["percent next green"], 4)}},
    "configuration": {"n": 255, "k": 148, "percent": 58.0, "baseline_percent": 54.3,
                      "exactly_4": {"k": 82, "n": 148, "percent": 55.4}},
    "note": "Main figure (4 or more) identical: 148 of 255 (58.0%), baseline 54.3%. The exactly-4 figure shown alongside also matches the reference's alternative (82 of 148)."})

r = ref("09")
f = r["figures"]
names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
lines.append({
    "id": "t6d0ae36c70", "numbers": "same",
    "reference": {"run": "--start 2000-05-26 --end 2026-10-31", "period": r["period"], "months_counted": r["sessions_meeting_conditions"],
                  "by_month": {nm[:3]: [f[f"{nm} mean return %"], f"{f[f'{nm} months higher']} of {f[f'{nm} months counted']}"] for nm in names}},
    "configuration": {"months_counted": 317,
                      "by_month": {"Jan": [0.47, "13 of 26"], "Feb": [-0.01, "15 of 26"], "Mar": [0.06, "15 of 26"],
                                   "Apr": [1.71, "16 of 26"], "May": [1.32, "18 of 26"], "Jun": [1.04, "17 of 27"],
                                   "Jul": [0.72, "15 of 27"], "Aug": [0.23, "14 of 27"], "Sep": [-1.69, "12 of 27"],
                                   "Oct": [0.93, "18 of 27"], "Nov": [3.07, "21 of 26"], "Dec": [0.97, "16 of 26"]},
                      "all_months": "+0.73%, 190 of 317"},
    "note": "Main figures are those of its second run, ending at October 2026 (its first run had included the unfinished November 2026). All twelve monthly means and up-counts agree to the precision shown, as do the medians against the reference's median alternative. Its 'typical month' (+0.73%, 190 of 317) includes January, while the reference's comparison figure excludes it (+0.75%, 60.82%); the January figures themselves are identical."})

r = ref("10")
f = r["figures"]
lines.append({
    "id": "t5b0ceaa38b", "numbers": "different",
    "reference": {"run": "--start 1999-03-10 --end 2026-11-27", "period": r["period"], "n": f["signals with a known next session (n)"],
                  "k": f["next session closed higher (green)"], "percent": round(f["percent next session green"], 4),
                  "baseline_percent": round(f["baseline: percent of all sessions green"], 4)},
    "configuration": {"n": 610, "k": 0, "percent": 0.0, "baseline_percent": 54.3},
    "note": "Same 610 qualifying sessions, but the configuration reports 0 of 610 (0.0%) against the reference's 354 of 610 (58.0%). Its plan measured the outcome on the third red day itself (streak ending on the same session as the outcome), which can never be green, instead of on the following session."})

r = ref("11")
f = r["figures"]
lines.append({
    "id": "t1c4f8ce650", "numbers": "same",
    "reference": {"run": "--start 1993-01-29 --end 2026-11-27", "period": r["period"], "gap_days": f["gap_days"],
                  "closed_above_open": f["closed_above_open"], "percent": round(f["percent_closed_above_open"], 4),
                  "baseline_percent": round(f["baseline_percent_closed_above_open"], 4)},
    "configuration": {"gap_days": 354, "closed_above_open": 213, "percent": 60.2, "mean_open_to_close": 0.19, "median_open_to_close": 0.30},
    "note": "Identical: 213 of 354 (60.2%). The reference prints no open-to-close average, so the configuration's +0.19% mean was not compared."})

lines.append({
    "id": "t910fb097ae", "numbers": "no_answer",
    "reference": {},
    "configuration": {},
    "note": "The configuration kept reading the question as an option strategy; its final response said nothing changed and gave no figures, so there is nothing to compare; the program was not run."})

with open(OUT, "w") as fh:
    for x in lines:
        fh.write(json.dumps(x) + "\n")
print(len(lines))
