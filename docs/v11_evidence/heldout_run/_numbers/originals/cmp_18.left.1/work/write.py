import json
B = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_18/"
W = B + "work/"
o1 = json.load(open(W + "o01.json")); o2 = json.load(open(W + "o02.json")); o3 = json.load(open(W + "o03.json"))
o4 = json.load(open(W + "o04.json")); o5 = json.load(open(W + "o05.json")); o6 = json.load(open(W + "o06.json"))
f1 = o1["figures"]
top = [(k, round(v, 4)) for k, v in f1.items() if k.startswith("#")]
lines = []
lines.append({"id": "t1c2cda87e9", "numbers": "same",
  "reference": {"period": o1["period"], "days that opened below and did not close above the previous low": f1["days that opened below and did not close above the previous low"],
                "#1 2020-03-12 close vs previous low %": round(f1["#1 2020-03-12 close vs previous low %"], 4),
                "#2 2025-04-04 close vs previous low %": round(f1["#2 2025-04-04 close vs previous low %"], 4),
                "#3 2020-06-11 close vs previous low %": round(f1["#3 2020-06-11 close vs previous low %"], 4),
                "#272 2016-10-13 close vs previous low %": round(f1["#272 2016-10-13 close vs previous low %"], 4)},
  "configuration": {"period": ["2016-01-04", "2026-11-20"], "days": 272, "#1 2020-03-12 close vs previous low %": -8.41,
                    "#2 2025-04-04": -5.85, "#3 2020-06-11": -5.53, "#272 2016-10-13": 0.00},
  "note": "Run 2016-01-04 to 2026-11-20 as the answer states (the same 272 days also over the study's full span to 2026-11-27). The same 272 dates in the same worst-first order, and the tool's unrounded values for its top 20 equal the reference exactly. In the written list, 14 of the 272 values are 0.01 off the correctly rounded figure (e.g. 2020-02-24 -3.0549 shown as -3.06), apparently from rounding to three decimals and then two; ranks and dates are unaffected."})
lines.append({"id": "t161e04b66f", "numbers": "no_answer",
  "reference": {"period": o2["period"], "days listed": o2["figures"]["days listed"], "mean gap_pct": round(o2["figures"]["mean gap_pct"], 4), "mean close_vs_open_pct": round(o2["figures"]["mean close_vs_open_pct"], 4)},
  "configuration": {},
  "note": "The configuration searched for an earlier result, found none and asked for a reference; no figures given. Reference run over its default period for information only."})
lines.append({"id": "te3fd1c9e07", "numbers": "same",
  "reference": {"period": o3["period"], "sessions selected (prev VIX close > 20)": o3["sessions_meeting_conditions"], "n with value": o3["figures"]["n"],
                "mean abs %": round(o3["figures"]["mean_abs_pct"], 4), "median abs %": round(o3["figures"]["median_abs_pct"], 4), "selected without value": o3["figures"]["selected_sessions_no_value"]},
  "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 825, "mean abs %": 0.39, "median abs %": 0.26, "tool mean": 0.3882316525673073, "tool median": 0.26228005398385434, "left out": 4},
  "note": "Same reading as the reference's main one (previous session's VIX close > 20). 825 sessions with a value, mean and median identical to the reference to full precision. The answer says 4 sessions were left out; the reference counts 6 selected sessions without a 15:00 value (early closes), a side count that does not touch the figures. The all-days baseline (2,719 sessions) has no reference figure."})
lines.append({"id": "t08aa3b55f9", "numbers": "same",
  "reference": {"period": o4["period"], "sessions": o4["sessions_in_period"], "days down more than 2%": o4["figures"]["days down more than 2% (total)"], "percent": round(o4["figures"]["percent of evaluable sessions"], 4),
                "most in one year": "2008 (40)", "next": "2002 (33), 2009 (25), 2020 (24), 2000 and 2022 (23)"},
  "configuration": {"period": ["2000-01-03", "2026-11-27"], "sessions": 6767, "days down 2% or more": 298, "percent": 4.4},
  "note": "Total 298 of 6,767 (4.4%) identical; the configuration counted 2% or more, the reference strictly more than 2%, with no session exactly at -2%. The configuration gave no per-year counts, so the 'which years had most' part (reference: 2008 with 40) has no configuration figure to compare."})
lines.append({"id": "tb2b05e1e7d", "numbers": "no_answer",
  "reference": {"period": o5["period"], "no filter: days": o5["figures"]["no filter: days"], "no filter: closed above": o5["figures"]["no filter: closed above"], "no filter: percent": round(o5["figures"]["no filter: percent"], 4),
                "VIX above 25: days": o5["figures"]["VIX above 25: days"], "VIX above 25: closed above": o5["figures"]["VIX above 25: closed above"], "VIX above 25: percent": round(o5["figures"]["VIX above 25: percent"], 4)},
  "configuration": {},
  "note": "The configuration declined (it could not find the earlier results and asked for result ids); no figures given. Reference run over its default period for information only."})
f6 = o6["figures"]
lines.append({"id": "t6bfb1c2e8f", "numbers": "close",
  "reference": {"period": o6["period"], "selected days": f6["selected_days"], "closed above open": f6["days_meeting_outcome"], "percent": round(f6["percent_meeting_outcome"], 4),
                "mean open-to-close %": round(f6["mean_open_to_close_pct"], 4), "median open-to-close %": round(f6["median_open_to_close_pct"], 4)},
  "configuration": {"period": "all stored daily history (no bounds stated; 215 + 8,300 evaluated sessions)", "selected days": 215, "closed above open": 108, "percent": 50.2, "other sessions percent": 52.4},
  "note": "Run without bounds, as the configuration used the whole daily history. 108 of 215 (50.2%) against the reference's 107 of 214 (50.0%): the configuration states its gap as 1% or more, the reference takes 'more than 1%' strictly; the one extra day, 2002-09-09, opened exactly 1.00% below the previous close and closed above its open. The configuration gave no open-to-close size figure (reference mean +0.08%, median +0.02%)."})
with open(B + "numbers.jsonl", "w") as fh:
    for l in lines:
        fh.write(json.dumps(l) + "\n")
