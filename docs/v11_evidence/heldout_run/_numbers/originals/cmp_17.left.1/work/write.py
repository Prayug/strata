import json
B = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_17/"
L = []
L.append({"id": "te8b0bcf26c", "numbers": "same",
  "reference": {"period": ["1999-03-10", "2026-11-27"], "gap_days": 599, "closed_above_open": 330, "percent_closed_above_open": 55.09, "baseline_all_days_n": 6973, "baseline_percent": 52.37},
  "configuration": {"period": "all stored history (no bounds)", "gap_days": 599, "closed_above_open": 330, "percent": 55.1, "baseline_all_days_n": 6973, "baseline_percent": 52.4},
  "note": "Run without bounds (the configuration used the whole history). Every count and the percentage agree, and the all-days baseline (6,973 days, 52.4%) agrees too."})
L.append({"id": "tfcfc25c9ed", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "qualifying": 745, "traded_below_before_noon": 412, "percent": 55.30, "median_first_time": "09:40", "count_09:30-10:00": 287, "count_10:00-10:30": 58, "count_10:30-11:00": 34, "count_11:00-11:30": 17, "count_11:30-12:00": 16},
  "configuration": {"period": ["2016-01-04", "2026-11-27"], "qualifying": 745, "traded_below_before_noon": 412, "percent": 55.3, "median_first_time": "09:40", "15-minute buckets": [235, 52, 36, 22, 18, 16, 13, 4, 9, 7]},
  "note": "412 of 745 (55.3%) and the median first time 09:40 agree; the configuration's 15-minute bucket counts sum pairwise to the reference's 30-minute counts (287, 58, 34, 17, 16)."})
L.append({"id": "t146ac04f2f", "numbers": "no_answer",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "days_opened_below_and_closed_at_or_below_prev_low": 272, "worst": "2020-03-12 (-8.41% vs previous low)"},
  "configuration": {},
  "note": "The configuration only showed a line saying it was the sessions behind an earlier answer; no list, count or other figure was shown. Reference run from the first stored session of 2016 to the last stored session for information."})
L.append({"id": "t879fdc9a60", "numbers": "same",
  "reference": {"period": ["1999-03-10", "2026-11-27"], "signal_sessions": 255, "next_green": 148, "percent_green_after_signal": 58.04, "percent_green_after_other_sessions": 54.14, "two_proportion_p": 0.220, "exact_binomial_p": 0.233, "alt_2022_on": {"signals": 43, "next_green": 27, "percent": 62.79, "other_percent": 53.41, "two_proportion_p": 0.226}},
  "configuration": {"period": "1999-2026 (4+ red days)", "percent_green_after": 58.0, "percent_other_days": 54.1, "p_value": 0.22, "also_stated_2022_on": {"k": 28, "n": 44, "percent": 63.6, "other_percent": 53.4, "p": 0.18}},
  "note": "The answer states several periods and variants; its main figure taken here is the full-history 4+ red days version (1999-2026), the one the question asks about: 58.0% vs 54.1%, p 0.22, identical to the reference (148 of 255; 54.14%; two-proportion p 0.220). No counts were given for it. Its 3+ and exactly-4 variants are not in the reference. Its 2022-on figures (28 of 44, p 0.18) differ from the reference's 2022 alternative (27 of 43, p 0.23): the configuration selects outcome days in the period (one more case whose streak ended before 2022), the reference selects signal days in the period."})
L.append({"id": "t38e192abfb", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2742, "count_09:30-10:00": 943, "percent_09:30-10:00": 34.39, "count_15:30-16:00": 377, "percent_15:30-16:00": 13.75, "median_minute": "10:46"},
  "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2742, "count_09:30-10:00": 943, "percent_09:30-10:00": 34.4, "count_15:30-16:00": 377, "percent_15:30-16:00": 13.7, "median_time": "10:46"},
  "note": "All 13 half-hour counts agree exactly (943, 299, 191, 138, 127, 100, 87, 71, 92, 99, 105, 113, 377), as does the median time 10:46."})
L.append({"id": "tc2a775c3fe", "numbers": "no_answer",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "gap_down_vix_over_20_days": 112, "closed_above_open": 60, "percent_closed_above_open": 53.57},
  "configuration": {},
  "note": "The configuration first asked, then after the reply said nothing changed and showed no figure. Reference run from the start of 2016 for information."})
L.append({"id": "t43a346214d", "numbers": "same",
  "reference": {"period": ["1999-03-10", "2026-11-27"], "gap_days": 599, "closed_above_open": 330, "most_recent_40_rows_closed_above_open": 19},
  "configuration": {"period": "all stored history (no bounds)", "total_days": 599, "rows_shown": 40, "rows_closed_above_open": 19},
  "note": "ALSO-FINE READING NOT IN THE REFERENCE: the configuration showed the 40 most recent days with the total count (599). Marked by the main figures: the total 599 agrees, and all 40 rows (date, gap %, open, close, closed above open) match the reference's 40 most recent days exactly."})
L.append({"id": "t157deee401", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2741, "median_abs_pct": 0.391, "mean_abs_pct": 0.487, "p25": 0.182, "p75": 0.674},
  "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2741, "median_abs_pct": 0.39, "mean_abs_pct": 0.49, "p25": 0.18, "p75": 0.67},
  "note": "Median 0.39%, mean 0.49%, quartiles and the 2,741 sessions all agree (Central-time reading, 09:30 to 10:30 New York)."})
L.append({"id": "t47d44a3e7b", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "gap_days": 484, "touched_prev_close": 145, "percent": 29.96, "left_out_no_minute_bars": 1},
  "configuration": {"period": "from 2016-01-01", "gap_days": 484, "touched_prev_close": 145, "percent": 30.0, "left_out": 1},
  "note": "145 of 484 (30.0%) agrees, and both leave out one gap day without minute bars. The reference's at-or-before-noon alternative gives the same 145."})
L.append({"id": "t866efe969b", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2741, "percent_09:30-10:00": 33.78, "percent_15:30-16:00": 13.24, "first_plus_last_half_hour": 47.03},
  "configuration": {"period": "from 2016-01-01", "sessions": 2741, "percent_09:30-10:00": 33.8, "percent_15:30-16:00": 13.2, "first_plus_last_half_hour": 47.0},
  "note": "Same 30-minute bucketing; the session count and every shown share agree."})
L.append({"id": "t1fd6879f38", "numbers": "same",
  "reference": {"period": ["1993-01-29", "2026-11-27"], "1993-2009": {"k": 34, "n": 61, "percent": 55.74, "mean": 0.151, "median": 0.350}, "2010-on": {"rough_weeks": 53, "k": 31, "n": 52, "percent": 59.62, "mean": 0.853, "median": 0.982}, "all": {"k": 65, "n": 113, "percent": 57.52, "mean": 0.474, "median": 0.563}},
  "configuration": {"period": ["1993-01-29", "2026-11-27"], "1993-2009": {"k": 34, "n": 61, "percent": 55.7, "mean": 0.15, "median": 0.35}, "2010-on": {"k": 31, "n": 52, "percent": 59.6, "mean": 0.85, "median": 0.98}, "all": {"k": 65, "n": 113, "percent": 57.5, "mean": 0.47, "median": 0.56}},
  "note": "Run over the configuration's whole span; the program splits the two periods itself (to end of 2009, from 2010). Both groups and the total agree in counts, shares, means and medians; both leave out the latest rough week with no completed next week."})
L.append({"id": "t068c42075d", "numbers": "same",
  "reference": {"period": ["2016-01-04", "2026-11-25"], "opened_below_prev_low": 431, "closed_above_prev_low": 159, "percent": 36.89},
  "configuration": {"period": ["2016-01-04", "2026-11-25"], "opened_below_prev_low": 431, "closed_above_prev_low": 159, "percent": 36.9},
  "note": "159 of 431 (36.9%) agrees over the stated period; the same counts result when run to the last stored session."})
with open(B + "numbers.jsonl", "w") as f:
    for o in L:
        f.write(json.dumps(o) + "\n")
