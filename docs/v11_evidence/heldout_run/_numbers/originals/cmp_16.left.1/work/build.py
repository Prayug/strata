import json

W = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_16/work/"
OUT = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_16/numbers.jsonl"


def ref(n):
    o = json.load(open(W + f"o{n}.json"))
    return {"period": o["period"], "sessions_in_period": o["sessions_in_period"],
            "sessions_meeting_conditions": o["sessions_meeting_conditions"], "figures": o["figures"]}


lines = []
lines.append({"id": "t443532b93a", "numbers": "no_answer", "reference": ref("01"), "configuration": {},
              "note": "The configuration only described a plan for a statistical test and asked whether to proceed; it gave no figure. Reference run over its default period (whole stored QQQ history), since the configuration used none."})
lines.append({"id": "t985dba8220", "numbers": "no_answer", "reference": ref("02"), "configuration": {},
              "note": "The configuration read the question as a covered-call backtest, then could not parse the rephrasing, and its final response reported 'Nothing changed' with no figures and no time-of-high distribution. Reference run over its default period (one-minute history from 2016)."})
lines.append({"id": "t88df44dbe5", "numbers": "same", "reference": ref("03"),
              "configuration": {"period": ["1993-01-29", "2026-11-27"], "sessions": 8516, "k_close_above_open": 4459, "n": 8516, "percent": 52.3602630342884},
              "note": "Identical: 4,459 of 8,516 sessions (52.36%) over 1993-01-29 to 2026-11-27, close strictly above the open."})
lines.append({"id": "t417700cdce", "numbers": "no_answer", "reference": ref("04"), "configuration": {},
              "note": "The final response only says it shows the sessions behind the earlier answer; no count, percentage or listed day appears in what it wrote. Reference run over its default period (whole stored QQQ history); it lists 599 gap days, 330 closing above the open."})
lines.append({"id": "teaa1276e2b", "numbers": "no_answer", "reference": ref("05"), "configuration": {},
              "note": "The configuration suggested a follow-up analysis in words and gave no figure for the 1% Fridays study. Reference run over its default period (whole stored SPY history)."})
lines.append({"id": "t6aa933d6c4", "numbers": "same", "reference": ref("06"),
              "configuration": {"period": ["1993-01-29", "2026-11-27"], "sessions": 8516, "gap_up_days": 4683, "closed_above_open": 2430, "percent": 51.889814221652784, "baseline_k": 4459, "baseline_n": 8515, "mean_open_to_close_pct": 0.00, "median_open_to_close_pct": 0.04},
              "note": "Identical main figure and counts: 2,430 of 4,683 gap-up days (51.89%); baseline 4,459 of 8,515 also matches. The configuration's mean/median open-to-close change has no counterpart in the reference."})
lines.append({"id": "t42329290d5", "numbers": "no_answer", "reference": ref("07"), "configuration": {},
              "note": "The configuration searched stored research, found nothing and asked for clarification; no figure or listed day was given. Reference run over its default period (January 2022 onward)."})
lines.append({"id": "t671de2ebfb", "numbers": "same", "reference": ref("08"),
              "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2742, "gap_down_days_meeting_condition": 485, "evaluable": 484, "touched": 145, "percent": 29.958677685950413},
              "note": "Identical: 145 of 484 evaluable gap-down sessions (29.96%), one gap-down session without whole minute bars left out in both. The 'at or before 12:00' alternative gives the same count."})
lines.append({"id": "tbd8f425842", "numbers": "same", "reference": ref("09"),
              "configuration": {"period": ["2016-01-04", "2026-11-27"], "sessions": 2742, "qualifying": 261, "share_noon_to_close_positive_pct": 60.15325670498084, "mean_pct": 0.05914397590584361, "median_pct": 0.09361921721193767, "closed_at_or_below_prev_close": 11},
              "note": "Final answer after the clarifying reply. Identical: 261 qualifying sessions, 157 (60.15%) closed above the 12:00 price, mean +0.059%, median +0.094%. The configuration's extra 'gave back the whole gain' count (11 of 261) has no counterpart in the reference."})
lines.append({"id": "taf44948046", "numbers": "close", "reference": ref("10"),
              "configuration": {"period_stated": ["1993-01-01", None], "n": 8515, "k_close_above_open": 4459, "percent": 52.36641221374046},
              "note": "Same 4,459 days above the open and the same 52.4% shown, but the configuration counts 8,515 days against the reference's 8,516 (52.37% vs 52.36%). Rerunning the reference without the first stored session (1993-01-29, which did not close above its open) gives exactly 4,459 of 8,515, so the configuration evidently leaves out the first session, which has no previous close; the configuration did not state this convention in its answer."})
lines.append({"id": "taef0f06f0b", "numbers": "same", "reference": ref("11"),
              "configuration": {"period_stated": ["2016-01-01", None], "gap_up_days": 216, "closed_below_open": 89, "percent": 41.2037037037037, "baseline_percent_all_days": 45.6, "baseline_days": 2742},
              "note": "Identical: 89 of 216 gap-up days (41.2%) closed below the open."})
lines.append({"id": "t99c6296248", "numbers": "same", "reference": ref("12"),
              "configuration": {"period": ["1999-03-10", "2026-11-27"], "sessions": 6974, "drop_days": 438, "known_outcome": 436, "recovered": 115, "percent": 26.376146788990827},
              "note": "Final answer after the clarifying reply. Identical: 438 drop days, 2 too recent to know, 115 of 436 (26.38%) closed back at or above the pre-drop close within 10 sessions."})

with open(OUT, "w") as f:
    for l in lines:
        f.write(json.dumps(l) + "\n")
