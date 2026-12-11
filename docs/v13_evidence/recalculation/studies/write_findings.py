import json
D = "<scratch>/findings/recompute-studies"
out = {
 "area": "recompute-studies",
 "map_file": "<scratch>/maps/recompute-studies.md",
 "summary": ("26 Strata study plans (22 questions from V13_BRIEF section 13 plus variants) were recalculated from the raw Parquet of a sandbox "
             "clone without importing strata, the reference written before each plan ran. Every list of qualifying sessions, every "
             "count and every statistic (mean, median, std, percentiles, t-interval, t) agrees once three explained causes are removed: "
             "float32 noise in my reference (the daily record is single precision; Strata rounds to 4 dp as documented), the truncated "
             "session SPY 2019-08-12 (Strata leaves it out of minute measures and says so), and documented definitions (09:30 bar open, "
             "bar-based high/low and prev_high, 4-dp rounding of levels). No numerical defect in Strata's arithmetic was found. One "
             "reproduced, low-severity misleading reading: a data hole inside a session treated as whole is counted as 'the event did not "
             "happen' by touches/race while highest/lowest give no value. 'QQQ vs SPY on the same day' is unsupported (one symbol per study). "
             "Full table: COMPARISON.md."),
 "findings": [{
   "id": "recompute-studies-1",
   "title": "A data hole inside a 'whole' session is counted as 'the price did not reach the level' (touches/race), while highest/lowest over the same window has no value and price at T is silently stale",
   "severity": "low",
   "category": "misleading-result",
   "files": ["backend/strata/plan/study.py", "backend/strata/plan/recheck.py", "docs/PLAN_CALCULATION.md"],
   "root_cause": ("The whole-session rule (study.py 229) checks only the first and last bar, so a session with a 46-minute hole is whole; "
                  "_touches (study.py 684) maps 'no observation in the window' to FALSE (documented in PLAN_CALCULATION.md section 5), the "
                  "same way first_event feeds race/before/first_time, whereas highest/lowest return no value and price at T takes the last "
                  "bar before the hole. recheck.py (_touches at 795) implements the same definition, so the result is 'confirmed'."),
   "repro": ("repro_hole.py (cwd backend, sandbox env). QQQ 2016-02-19..23, touches at_or_above a level 50% below the open between 10:30 and "
             "11:00 (true whenever any bar exists): observed 2 of 3, outcome_unknown 0, confirmed; expected 2 of 2 with 1 unknown. Same "
             "session: highest 10:30-11:00 -> no value; price at 11:00 -> $102.92 (the 10:25 bar's close), no note."),
   "impact": ("On the real store the holes are QQQ 2016-02-22 10:26-11:11 (+11:14-11:17), all three symbols 2016-02-02 11:19-11:27, SPY/IWM "
              "2021-05-05 11:27-11:31 and 2023-06-05 09:52-09:55. A study whose window or race falls in one of them counts that session as "
              "a non-event (or 'neither'/later event) instead of unknown, with no note; the inconsistency with highest/lowest on the same "
              "plan can make two figures of one answer disagree. Effect on whole-period figures is at most one session per hole."),
   "affects_saved_results": ("Only results whose clock window or race overlaps one of the listed holes on that symbol; window from the open to "
                             "the close is affected only if the event would have occurred inside the hole. The saved library was not scanned "
                             "in this audit."),
   "suggested_fix": ("Record per session the minutes missing inside [570, C) (not counting known market-wide halts, e.g. 2020-03-09/12/16/18), "
                     "and make touches/before/race/first_time unknown (and price at T no value) when the window overlaps a hole longer than a "
                     "few minutes and no event was found outside it; add a note listing such sessions. Same change in recheck.py and the doc."),
   "confidence": "reproduced"}],
 "not_bugs_checked": [
   "Q1b green close>prev close: 1506/2751, identical session list",
   "Q2 weekday statistics: n, mean, median, std ddof1, min, max, p10/25/75/90, share_zero, t, 95% t-interval equal to 1e-15 overall and Monday (stats_check.py)",
   "Q3/Q4 time of high/low: 30-min buckets identical except 2019-08-12 (disclosed no_value) and 3 float32 ties in my reference",
   "Q5 gap %: per-session max diff 6e-6 over 2751 sessions; Strata's 6 exact-zero gaps are correct (open == prev close)",
   "Q6 gap fill up/down: differences are float32 noise in my reference (touch at exactly prev close counts as filled, correctly)",
   "Q7 first hour vs final hour: 711/1423 and 661/1295; 23 unknown (22 early closes + 2019-08-12) disclosed in a note",
   "Q8 close near high (two readings): identical apart from one 0.899999/0.900001 float32 boundary",
   "Q9 Monday after red Friday 232 sessions; Q10 after 2% down 94/57 (whole history 342/196), every statistic equal; Q11 streaks 232/141",
   "Q12 break of yesterday's high 1529/960: matches the bar-based prev_high definition; differs from the Yahoo daily high on 13 sessions (documented)",
   "Q13 races 1:1, 1:2, 2:1, short 1:1, 1:2 from the open: identical per session except 2019-08-12 (not evaluable, disclosed)",
   "Q14 both levels in one bar at 0.05/0.1/0.2%: identical; the one flip (2017-01-03) is the documented 4-dp rounding of levels",
   "Q16 1% decline recovery 457/51; Q17 race from 10:00 at 1:2: 240/955/0/1555 identical",
   "Q18 MFE/MAE means agree (difference = 2019-08-12 included by Strata with daily high/low)",
   "Q19 outside days 269/97, Q20 break of yesterday's low 1210/564, Q21 first-5-minute surge 70/40: identical lists",
   "Q22 VIX(prev session) > 25 after a 2% down day: 68/41 identical; 8 sessions after the VIX record ends correctly not evaluable and disclosed",
   "Split-by-weekday baseline equals the group itself: intentional (comment in study.py calculate)",
   "Q15 QQQ vs SPY on the same day: unsupported operation (one symbol per study), not a defect"]
}
json.dump(out, open(f"{D}/FINDINGS.json", "w"), indent=1)
print("ok")
