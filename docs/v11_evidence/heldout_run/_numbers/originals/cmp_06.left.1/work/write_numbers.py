import json

D = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_06"
W = D + "/work"


def out(n):
    return json.load(open(f"{W}/out{n}.json"))


lines = []

o = out("01")
lines.append({
    "id": "tf5062569b2", "numbers": "same",
    "reference": {"period": o["period"], "gap_down_days": 445, "filled": 167, "not_filled": 278, "percent_filled": round(o["figures"]["percent_filled"], 2)},
    "configuration": {"period": "whole stored history (no bounds given)", "days_matched": 445, "filled": 167, "not_filled": 278, "percent": 37.5},
    "note": "Run over the whole stored history, as the configuration used (no period bounds). Same 167 of 445 days, 37.5%.",
})

o = out("02")
f = o["figures"]
lines.append({
    "id": "t85750a744c", "numbers": "no_answer",
    "reference": {"period": o["period"], "days in sample": f["days in sample"], "closed above previous low": f["closed above previous low"], "percent closing above": round(f["percent closing above"], 2), "wilson 95%": [round(f["wilson 95% low"], 2), round(f["wilson 95% high"], 2)], "baseline percent": round(f["baseline percent"], 2)},
    "configuration": {},
    "note": "The configuration only described what it would do and asked whether to proceed; it gave no figure. Reference shown over its default period.",
})

o = out("03")
f = o["figures"]
lines.append({
    "id": "td82e4c93ac", "numbers": "different",
    "reference": {"period": o["period"], "cases": f["cases (4+ lower closes in a row)"], "next day up": f["next day up"], "next day down": f["next day down"]},
    "configuration": {"period": ["2022-01-03", "2026-11-27"], "rows_listed": 44, "next day up": 28, "next day down": 16},
    "note": "Configuration lists 44 rows dated by the following day; the reference lists 43 cases dated by the day completing the streak. The 43 shared cases match row for row (dates and changes). The extra configuration row (next day 2022-01-03, up 0.96%) belongs to a streak completed on the last session of 2021, before the period's first session, which the reference does not count; hence 44 vs 43 and 28 vs 27 up days.",
})

o = out("04")
f = o["figures"]
lines.append({
    "id": "t924a1e77b3", "numbers": "same",
    "reference": {"period": o["period"], "fridays_down_2pct": f["fridays_down_selected"], "next_closed_lower": f["next_session_closed_lower_count"], "percent": round(f["next_session_closed_lower_percent"], 2), "baseline_percent": round(f["baseline_all_sessions_next_lower_percent"], 2)},
    "configuration": {"period": ["2020-01-01", "2026-11-27"], "n": 17, "k": 5, "percent": 29.4, "baseline_percent": 45.6},
    "note": "Same 5 of 17 (29.4%); the 17 cases match the reference rows one for one. No Monday holiday fell after a qualifying Friday in this period, so the Mondays-only restriction changes nothing here. Baseline counts differ by one session (1736 vs 1735) but the baseline is not the main figure.",
})

o = out("05")
f = o["figures"]
lines.append({
    "id": "tc616cc5b65", "numbers": "same",
    "reference": {"period": o["period"], "n": f["gap-down days (n)"], "k": f["green vs previous close (k)"], "percent": f["percent green vs previous close"], "baseline_percent": f["baseline percent"]},
    "configuration": {"period": ["2016-01-04", "2026-11-27"], "n": 200, "k": 35, "percent": 17.5, "baseline_percent": 53.2},
    "note": "Same 35 of 200 (17.5%), same baseline 1459 of 2742.",
})

o = out("06")
f = o["figures"]
lines.append({
    "id": "tfb119f46de", "numbers": "same",
    "reference": {"period": o["period"], "gap_up_days": f["gap_up_days"], "closed_below_open": f["closed_below_open"], "percent": round(f["percent_closed_below_open"], 2)},
    "configuration": {"period": ["2016-01-01", None], "n": 216, "k": 89, "percent": 41.2},
    "note": "Run from the first bound only, as the configuration gave no end. Same 89 of 216 (41.2%).",
})

o = out("07")
f = o["figures"]
ref7 = {"period": o["period"]}
for d in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
    ref7[d] = {"mean": round(f[f"{d} mean open-to-close %"], 3), "median": round(f[f"{d} median open-to-close %"], 3), "n": f[f"{d} sessions"]}
ref7["ANOVA p-value"] = round(f["ANOVA p-value"], 3)
lines.append({
    "id": "t4a2366cf95", "numbers": "same",
    "reference": ref7,
    "configuration": {"period": ["2016-11-28", "2026-11-27"], "Monday": {"mean": 0.03, "median": 0.04, "n": 470}, "Tuesday": {"mean": -0.02, "median": 0.00, "n": 518}, "Wednesday": {"mean": -0.07, "median": -0.03, "n": 515}, "Thursday": {"mean": -0.02, "median": 0.02, "n": 506}, "Friday": {"mean": -0.02, "median": -0.01, "n": 505}},
    "note": "ALSO-FINE READING NOT IN THE REFERENCE: the configuration used the latest ten years to the last stored day, not calendar 2016-2025; the program prints no alternative, so it was run over the configuration's bounds and marked by its main figures. Every weekday count, mean and median agree.",
})

o = out("08")
f = o["figures"]
lines.append({
    "id": "t641a1882a5", "numbers": "different",
    "reference": {"period": o["period"], "fridays": f["fridays_evaluable"], "fridays_up": f["fridays_up"], "percent_fridays_up": round(f["percent_fridays_up"], 2)},
    "configuration": {"period": ["2016-01-04", "2026-11-27"], "first 5-min candle matched whole day %": 59.4, "matched rest of day %": 52.1, "days": 2723},
    "note": "Different kind of figure: the configuration measured how often the first intraday candle's direction matched the session, not the share of Fridays closing above the previous close. Reference run over the configuration's stated bounds.",
})

o = out("09")
f = o["figures"]
ref9 = {"period": o["period"], "sessions": f["sessions with a time of the low (whole minute sessions)"]}
for b in ["09:30-10:00", "10:00-10:30", "15:30-16:00"]:
    ref9[b] = {"count": f[f"count {b}"], "percent": round(f[f"percent {b}"], 1)}
lines.append({
    "id": "td2fa53f309", "numbers": "same",
    "reference": ref9,
    "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2741, "09:30-10:00": {"count": 926, "percent": 33.8}, "10:00-10:30": {"count": 285, "percent": 10.4}, "15:30-16:00": {"count": 363, "percent": 13.2}},
    "note": "All thirteen 30-minute bucket counts agree with the reference (926, 285, 214, 136, 121, 95, 105, 93, 81, 101, 103, 118, 363 of 2741).",
})

o = out("10")
f = o["figures"]
lines.append({
    "id": "t335cf7fbd1", "numbers": "different",
    "reference": {"period": o["period"], "n": f["below VWAP at 13:00 (n)"], "k_red_vs_prev_close": f["closed red vs previous close (k)"], "percent_red": round(f["percent red"], 2)},
    "configuration": {"period": "not stated", "symbol": "SPY", "days": 1196, "average move %": -0.01, "ended higher %": 51.4},
    "note": "The configuration answered for SPY, not QQQ, and gave an average move after 13:00 rather than how often the day closed red; different symbol and different kind of figure. Reference run without bounds, as none were stated.",
})

o = out("11")
f = o["figures"]
alt = o["alternatives"]["leaving out Fridays whose next session is not the Monday (Monday holiday)"]["figures"]
lines.append({
    "id": "t7a17824d41", "numbers": "different",
    "reference": {"period": o["period"], "n": f["fridays_down_at_least_threshold"], "k": f["next_session_closed_below_friday_close"], "percent": round(f["percent_next_session_lower"], 2), "alternative Mondays only": {"n": alt["n"], "k": alt["k"], "percent": round(alt["percent"], 2)}},
    "configuration": {"period": ["1993-01-29", "2026-11-27"], "n": 223, "k": 95, "percent": 42.6},
    "note": "The configuration left out Fridays followed by a Monday holiday (next session a Tuesday), giving 95 of 223; the reference counts the next trading day, 110 of 244 (45.08%). The reference's own Mondays-only figure is exactly 95 of 223, but that reading is not among the author's also-fine readings, so the main figure differs by about 2.5 points.",
})

o = out("12")
f = o["figures"]
lines.append({
    "id": "t4707bd4b51", "numbers": "same",
    "reference": {"period": o["period"], "n": f["occurrences_with_5day_value"], "mean_pct": round(f["mean_5day_change_pct"], 3), "median_pct": round(f["median_5day_change_pct"], 3), "percent_higher": f["percent_higher"]},
    "configuration": {"period": ["1993-01-29", "2026-11-27"], "n": 743, "mean_pct": 0.71, "median_pct": 0.63, "percent_higher": 63.9},
    "note": "Same 743 occurrences (744 meeting the condition, one without a value five sessions on), mean +0.71%, median +0.63%, 63.9% higher.",
})

with open(f"{D}/numbers.jsonl", "w") as fh:
    for l in lines:
        fh.write(json.dumps(l) + "\n")
print(len(lines))
