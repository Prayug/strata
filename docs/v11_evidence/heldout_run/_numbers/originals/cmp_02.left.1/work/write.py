import json
W = "/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_02/"
L = []
def add(id, numbers, ref, conf, note):
    L.append({"id": id, "numbers": numbers, "reference": ref, "configuration": conf, "note": note})

add("ta64781a757", "different",
    {"period": ["2022-01-03", "2026-11-27"], "cases (4+ lower closes in a row)": 43, "next day up": 27, "next day down": 16, "percent next day up": 62.7907,
     "for explanation, same program over the whole stored history": {"cases": 255, "next day up": 148}},
    {"days listed": 255, "period": "not stated"},
    "Configuration stated no period, so the reference ran with its default (from 2022, as the question asks): 43 days. The configuration listed 255 days, which is exactly the whole-history count (the reference over all stored QQQ history also gives 255): the 'only from 2022' restriction was not applied.")

add("tf94c5deb31", "same",
    {"period": ["1999-03-10", "2026-11-27"], "signal sessions": 610, "next green": 354, "next red": 255, "next flat": 1, "percent next green": 58.0328, "baseline percent green": 54.2808},
    {"days": 610, "closes above previous close": "58.0%", "any day": "54.3%", "closes above its open (next session)": "52.6% of 610"},
    "Whole history (no bounds). 610 signal days and 58.0% identical; baseline 54.3% matches. The configuration's second figure (next session closing above its own open after the same close-to-close streaks) is not computed by the reference; it is not the also-fine reading (that one defines the red days by close vs open too: 690 signals, 53.5%).")

add("t39042ea579", "close",
    {"period": ["1999-03-10", "2026-11-27"], "gap-up >1% days": 599, "closed above open": 330, "percent": 55.0918, "baseline all days percent": 52.3734,
     "binomial p two-sided vs all-days rate": 0.1906, "program's other-days comparison": {"other days percent": 52.118, "p two-sided": 0.1635}},
    {"days": 599, "percent closed above open": "55.1%", "other days": "52.1%", "difference": "3.0 points", "p": 0.16},
    "Answer in words, whole history (no period stated). Day count 599 and share 55.1% identical. The configuration compared with all OTHER days (52.1%, p = 0.16), stated as such; the reference's main test is against all days including the gap days (52.4%, p = 0.19). The program's own other-days comparison gives 52.1% and p = 0.16, matching exactly. SPY figures in the answer are not part of the question and were not checked.")

add("te9b7651671", "no_answer",
    {"period": ["2016-01-04", "2026-11-27"], "days that opened below and did not close above the previous low": 272},
    {},
    "The configuration looked for an earlier backtest, found none and asked for a result id; it gave no figures.")

add("t36588c4a4e", "same",
    {"period": ["2000-05-26", "2026-11-27"], "gap-down days": 445, "filled": 167, "not filled": 278, "percent filled": 37.5281},
    {"days": 445, "filled": 167, "not filled": 278, "percent": "37.5%"},
    "Whole history (no bounds). Every count identical.")

add("td737245831", "same",
    {"period": ["2000-01-03", "2026-11-27"], "sessions in period": 6767, "days down more than 2%": 298, "percent": 4.4037,
     "per year": {"2000": 23, "2001": 19, "2002": 33, "2003": 7, "2004": 0, "2005": 0, "2006": 0, "2007": 11, "2008": 40, "2009": 25, "2010": 10, "2011": 20, "2012": 3, "2013": 2, "2014": 3, "2015": 8, "2016": 5, "2017": 0, "2018": 14, "2019": 5, "2020": 24, "2021": 6, "2022": 23, "2023": 1, "2024": 4, "2025": 8, "2026": 4}},
    {"sessions": 6767, "days down more than 2%": 298, "percent": "4.4%",
     "per year": {"2000": 23, "2001": 19, "2002": 33, "2003": 7, "2004": 0, "2005": 0, "2006": 0, "2007": 11, "2008": 40, "2009": 25, "2010": 10, "2011": 20, "2012": 3, "2013": 2, "2014": 3, "2015": 8, "2016": 5, "2017": 0, "2018": 14, "2019": 5, "2020": 24, "2021": 6, "2022": 23, "2023": 1, "2024": 4, "2025": 8, "2026": 4}},
    "Total, session count and every per-year count identical.")

add("t194854f329", "no_answer",
    {"period": ["1999-03-10", "2026-11-27"], "fridays evaluable": 1398, "fridays up": 721, "percent": 51.5737},
    {},
    "The configuration asked what 'the same thing' meant; no figures.")

add("tb67fa00cec", "same",
    {"period": ["2016-01-04", "2026-11-25"], "days opening below previous low": 431, "closed above": 159, "not": 272, "percent": 36.891},
    {"days": 431, "closed above": 159, "not": 272, "percent": "36.9%"},
    "Run over the period the answer states. Every count identical (also identical over the full default period to the last stored session).")

add("t574f9a0b99", "close",
    {"period": ["1993-01-29", "2026-11-27"], "days counted": 8516, "close > open": 4459, "percent": 52.3603, "close == open": 81},
    {"days": 8515, "close > open": 4459, "percent": "52.4%"},
    "Same 4459 up days and the same 52.4% to the precision shown, but the configuration counts 8515 days against 8516: it leaves out one session, most likely the first stored session (which closed below its open, so the up count is unaffected), presumably because it has no previous session.")

add("teb41ac02b6", "same",
    {"period": ["2016-01-04", "2026-11-27"], "days in sample": 431, "closed above": 159, "percent": 36.891, "wilson 95% interval": [32.47, 41.543], "p vs 50%": 5.8e-08, "baseline percent": 76.55},
    {"days": 431, "closed above": 159, "percent": "36.9%", "95% interval": ["32.5%", "41.5%"]},
    "No period stated in this answer; run with the program's default (2016 on). Counts identical; interval matches the Wilson interval to the precision shown. The configuration gave no baseline, coin-flip test or per-year split.")

add("tc6d4b71f26", "no_answer",
    {"period": ["2016-01-04", "2026-11-27"], "gap-up days": 600, "09:30-10:00 share": 28.0, "15:30-16:00 share": 26.333},
    {},
    "The configuration read the question as a covered-call backtest and finally reported that nothing changed; no figures about the time of the high were given.")

add("t1d1b9f2678", "same",
    {"period": ["1999-03-10", "2026-11-27"], "gap-up >1% days": 599, "closed above open": 330, "equal": 5, "below": 264, "percent above": 55.0918},
    {"days listed": 599},
    "Whole history (no period stated). The one count the configuration gave, 599 days, is identical; it gave no other figure.")

with open(W + "numbers.jsonl", "w") as f:
    for x in L:
        f.write(json.dumps(x) + "\n")
