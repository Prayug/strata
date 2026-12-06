import json
W = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_07/work/"
OUT = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_07/numbers.jsonl"
def L(n):
    return json.load(open(W + "o" + n + ".json"))
def base(d, keys=None):
    f = d["figures"]
    r = {"period": d["period"], "sessions_in_period": d["sessions_in_period"], "sessions_meeting_conditions": d["sessions_meeting_conditions"]}
    for k, v in f.items():
        if keys is None or k in keys:
            r[k] = v
    return r
rows = []
d = L("01")
rows.append({"id": "t93b4351dd6", "numbers": "no_answer", "reference": dict(base(d, None), run="default period, no bounds"),
             "configuration": {},
             "note": "The configuration only looked up stored studies, found none, and replied in words with no figure (no list of days, no count). Reference shown over its default period for information only."})
d = L("02b")
rows.append({"id": "t58d069072f", "numbers": "same", "reference": base(d),
             "configuration": {"closed above previous low": 22, "did not": 51, "days": 73, "percent": 30.1, "period_stated": ["2016-01-20", "2026-11-25"]},
             "note": "Run with the bounds the final answer states (first and last qualifying session); the run from the technical record's start of 2016-01-01 with no end gives the same 22 of 73. Counts identical, 30.1% equal to the precision shown."})
d = L("03")
rf = d["figures"]
rows.append({"id": "t76619f7d93", "numbers": "different",
             "reference": {"period": d["period"], "sessions_meeting_conditions": 255, "next green after signal": rf["next green after signal"], "n after signal": rf["n after signal"],
                           "percent green after signal": rf["percent green after signal"], "percent green all sessions (baseline)": rf["percent green all sessions (baseline)"],
                           "exact binomial p-value vs baseline rate (two-sided)": rf["exact binomial p-value vs baseline rate (two-sided)"],
                           "two-proportion p-value (two-sided)": rf["two-proportion p-value (two-sided)"], "run": "no bounds (whole history)"},
             "configuration": {"qualifying sessions": 255, "separate weeks": 171, "p_vs_baseline": 0.5609, "p_bonferroni_4": 1.0, "average per trade interval_usd": [0.44, 0.57],
                               "first 70%": {"percent": 51.8, "n": 193, "baseline": 51.9}, "last 30% from 2018-08-02": {"percent": 46.8, "n": 62, "baseline": 53.6}},
             "note": "The final answer states no explicit period; its split (last 30% from 2018-08-02) implies the whole QQQ history, so the reference was run without bounds. The 255 signal sessions match, but the configuration's main figure is a per-trade dollar result with p = 0.5609, and its up-day shares (51.8% of 193 and 46.8% of 62, about 129 of 255 = 50.6%) differ from the reference's 148 of 255 = 58.0% next-day up against a 54.3% baseline, p = 0.233. It appears to have tested a backtest outcome (likely a different holding/entry definition) rather than next-day close above the previous close."})
d = L("04")
f = d["figures"]
rows.append({"id": "t314b6574b1", "numbers": "close",
             "reference": {"period": d["period"], "vix_above_25_days": f["vix_above_25_days"], "vix_below_15_days": f["vix_below_15_days"],
                           "vix_above_25_top_block": "09:30-10:00", "vix_above_25_top_block_mean_pct": f["vix_above_25_top_block_mean_pct"],
                           "vix_below_15_top_block": "09:30-10:00", "vix_below_15_top_block_mean_pct": f["vix_below_15_top_block_mean_pct"],
                           "vix_above_25 15:30-16:00": f["vix_above_25 mean_pct 15:30-16:00"], "vix_above_25 10:00-10:30": f["vix_above_25 mean_pct 10:00-10:30"],
                           "same_top_block": f["same_top_block(1=yes,0=no)"]},
             "configuration": {"period": ["2016-01-04", "2026-11-27"], "vix_above_25_days": 383, "vix_below_15_days": 943, "vix_above_25_top_block": "09:30-10:00", "vix_above_25_top_block_mean_pct": 0.86,
                               "vix_below_15_top_block": "09:30-10:00", "vix_below_15_top_block_mean_pct": 0.25, "vix_above_25 15:30-16:00": 0.74, "vix_above_25 10:00-10:30": 0.73, "same_top_block": True},
             "note": "Run with --start 2016-01-01 (no end). Day counts (383, 943) and the top block in both groups (09:30-10:00, the same block) are identical. The VIX>25 opening-block mean is 0.86% against the reference's 0.850% (0.6% apart), because the configuration states its range as a percent of the block's low while the reference divides by the block's starting price; the VIX<15 figure (0.25%) matches to the precision shown."})
d = L("05")
rows.append({"id": "t0bd910dc10", "numbers": "same", "reference": base(d),
             "configuration": {"period": ["1993-01-29", "2026-11-27"], "sessions_in_period": 8516, "qualifying": 354, "closed above open": 213, "did not": 141, "percent": 60.2, "baseline": "4,459 of 8,515 (52.4%)"},
             "note": "Counts identical (213 of 354; the configuration's 141 'did not' equals the reference's 139 below plus 2 equal), 60.2% and the 52.4% baseline (4459 of 8515) equal."})
d = L("06")
rows.append({"id": "tb12511459a", "numbers": "no_answer",
             "reference": {"period": d["period"], "days that opened below and did not close above the previous low": d["figures"]["days that opened below and did not close above the previous low"],
                           "worst": {"2020-03-12": d["figures"]["#1 2020-03-12 close vs previous low %"], "2025-04-04": d["figures"]["#2 2025-04-04 close vs previous low %"]}, "run": "default period, no bounds"},
             "configuration": {},
             "note": "The configuration only said it would show the sessions behind an earlier answer; no list, count or figure is in its answer. Reference shown over its default period for information only."})
d = L("07")
rows.append({"id": "tbf9901f54c", "numbers": "no_answer", "reference": dict(base(d), run="default period, no bounds"),
             "configuration": {},
             "note": "First response asked for a rephrase; after the reply it said nothing changed and showed no figure. Reference shown over its default period for information only."})
d = L("08")
rows.append({"id": "tadbb757a91", "numbers": "same", "reference": base(d),
             "configuration": {"period": ["2018-01-02", "2024-12-31"], "sessions": 1761, "first condition true": 126, "close below open": 20, "qualifying": 45, "percent": 44.4, "baseline": "805 of 1761 (45.7%)"},
             "note": "Run with --start 2018-01-01 --end 2024-12-31. All counts identical (20 of 45, 126 on the first condition, 805 of 1761 baseline); 44.4% equal."})
d = L("09")
rows.append({"id": "t8791d2157f", "numbers": "no_answer", "reference": dict(base(d), run="default period, no bounds"),
             "configuration": {},
             "note": "The configuration said the calculation is not available and gave no figure. Reference shown over its default period for information only."})
d = L("10")
rows.append({"id": "tbb1b573c3e", "numbers": "same", "reference": base(d),
             "configuration": {"period": ["1993-01-29", "2026-11-27"], "sessions_in_period": 8516, "gap up > 0.5%": 1262, "qualifying": 679, "touched prev close": 317, "percent": 46.7, "baseline": "6887 of 8515"},
             "note": "Run over the whole history the configuration states (--start 1993-01-29 --end 2026-11-27), with one-minute lows from 2016 and daily lows before, as the configuration did. 317 of 679 identical, 46.7% equal; the baseline count of all sessions differs by one session (8515 against 8514), not part of the main figure."})
d = L("11")
rows.append({"id": "t83168fc7d5", "numbers": "no_answer", "reference": dict(base(d), run="default period, no bounds"),
             "configuration": {},
             "note": "The configuration asked whether to proceed with a study or a backtest and gave no figure. Reference shown over its default period for information only."})
d = L("12")
rows.append({"id": "t404b3308e0", "numbers": "no_answer", "reference": dict(base(d), run="default period, no bounds"),
             "configuration": {},
             "note": "The configuration said the calculation is not available and gave no figure. Reference shown over its default period for information only."})
with open(OUT, "w") as fh:
    for r in rows:
        fh.write(json.dumps(r) + "\n")
