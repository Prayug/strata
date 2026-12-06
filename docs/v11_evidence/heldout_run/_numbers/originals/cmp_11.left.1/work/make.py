import json
L=[]
L.append({"id":"tb553faba9a","numbers":"different",
 "reference":{"period":["2016-01-04","2026-11-27"],"gap_down_days":205,"closed_above_open":110,"percent_closed_above_open":53.6585},
 "configuration":{"period_start":"2016-01-01","days_matched":1193,"days_it_happened":536,"percent":44.9},
 "note":"Run from 2016-01-01 with no end bound. The configuration counted 1,193 days with any gap down (gap<0) instead of gaps of at least 1%, and its recorded outcome was close<open rather than close above open; the reference finds 205 qualifying days with 110 (53.66%) closing above the open. Counts and main figure both differ."})
L.append({"id":"t4be9a5f145","numbers":"same",
 "reference":{"period":["2020-01-02","2026-11-27"],"sessions":1736,"total":70,"mean_per_year":10.0,"percent_of_sessions":4.0323,"per_year":{"2020":24,"2021":6,"2022":23,"2023":1,"2024":4,"2025":8,"2026":4}},
 "configuration":{"period":["2020-01-02","2026-11-27"],"sessions":1736,"days":70,"percent":4.0},
 "note":"ALTERNATIVE: single total / average per year (also_fine). The configuration gave a single total (70 of 1,736 sessions, 4.0%) rather than per-year counts; the reference's total is 70 (4.03%), and its strict '<' reading also gives 70."})
L.append({"id":"t63c37eabe0","numbers":"same",
 "reference":{"period":["1999-03-19","2026-11-27"],"gap_days":599,"closed_above_open":330,"percent_closed_above_open":55.0918},
 "configuration":{"period":["1999-03-19","2026-11-27"],"gap_days":599,"closed_above_open":330,"not":269,"percent":55.1},
 "note":"Identical counts (330 of 599) and share (55.1%). The configuration's 'did not' 269 equals the reference's 264 below plus 5 equal to the open."})
L.append({"id":"t70cfee0c6e","numbers":"same",
 "reference":{"period":["2016-01-04","2026-11-27"],"days_listed":50,"gap_days_with_vix_above_25":75},
 "configuration":{"period":["2016-01-04","2026-11-27"],"days_listed":50,"bucket_days":75},
 "note":"All 50 listed dates match the reference's rows, and every gap % and close vs open % agrees to the 3 decimals shown. The configuration used VIX >= 25 where the reference uses > 25; the selection is the same."})
L.append({"id":"ta2f21dec95","numbers":"different",
 "reference":{"period":["2016-01-04","2026-11-27"],"gap_down_sessions":208,"reached_previous_close":51,"percent_reached":24.5192,"alternative_daily_only_percent":32.3671},
 "configuration":{"period":"whole stored history (no bounds)","qualifying_days":0,"reached":0},
 "note":"Run with no bounds, as the configuration used none (the reference defaults to 2016 on). The configuration reported that no day matched (0 of 0), apparently because its recorded window started at 16:00; the reference finds 208 gap-down sessions, 51 (24.52%) reaching the previous close."})
L.append({"id":"t0fa99cfdbd","numbers":"same",
 "reference":{"period":["1993-01-29","2026-11-27"],"fridays":1705,"green_fridays":891,"percent_green":52.2581,"baseline_k":4559,"baseline_n":8515,"baseline_percent":53.5408},
 "configuration":{"period":["1993-01-29","2026-11-27"],"fridays":1705,"green_fridays":891,"percent_green":52.3,"baseline_k":4559,"baseline_n":8515,"baseline_percent":53.5},
 "note":"Identical counts and share. The average Friday change (0.00%) also matches the reference's alternative (-0.0035%)."})
L.append({"id":"t14b97036f3","numbers":"same",
 "reference":{"period":["1993-01-29","2026-11-27"],"gap_days":4683,"closed_above_open":2430,"percent":51.8898,"baseline_k":4459,"baseline_n":8515},
 "configuration":{"period":["1993-01-29","2026-11-27"],"gap_days":4683,"closed_above_open":2430,"percent":51.9,"baseline_k":4459,"baseline_n":8515},
 "note":"Identical counts (2,430 of 4,683) and share; the all-session baseline also matches."})
L.append({"id":"t673f2309da","numbers":"different",
 "reference":{"period":["2008-01-02","2026-11-27"],"all_n":860,"all_mean_move_pct":0.0583,"all_green_pct":53.2558,"Monday":{"n":154,"mean":0.0282,"green_pct":55.84},"Tuesday":{"n":183,"mean":0.0902,"green_pct":49.18},"Wednesday":{"n":177,"mean":0.0359,"green_pct":50.28},"Thursday":{"n":170,"mean":0.0982,"green_pct":57.65},"Friday":{"n":176,"mean":0.0357,"green_pct":53.98}},
 "configuration":{"period":["2008-01-02","2026-11-27"],"n":860,"mean_move_pct":0.06,"median_move_pct":0.11,"green_k":458,"green_pct":53.3},
 "note":"The configuration gave only pooled figures with no split by weekday, so the figure asked for is missing. Its pooled figures (860 sessions, mean +0.06%, 458 green = 53.3%) match the reference's all-days row exactly."})
L.append({"id":"t6f5755b83f","numbers":"close",
 "reference":{"period":["2010-01-04","2025-12-31"],"Monday":{"count":753,"mean":1.5810,"median":1.3485},"Tuesday":{"count":828,"mean":1.6309,"median":1.4220},"Wednesday":{"count":825,"mean":1.6719,"median":1.4179},"Thursday":{"count":810,"mean":1.6914,"median":1.4758},"Friday":{"count":808,"mean":1.5787,"median":1.3536},"Monday_smallest_median":1,"Monday_rank_by_mean":2},
 "configuration":{"period":["2010-01-04","2025-12-31"],"Monday":{"count":753,"mean":1.579,"median":1.342},"Tuesday":{"count":828,"mean":1.617,"median":1.419},"Wednesday":{"count":825,"mean":1.671,"median":1.407},"Thursday":{"count":810,"mean":1.687,"median":1.476},"Friday":{"count":808,"mean":1.572,"median":1.347}},
 "note":"Counts identical. Means and medians differ by under 1% of their values (largest gap Tuesday's mean, 1.617 vs 1.631). The reference uses the daily record's high, low and open on every session and states that this departs from the tool's convention of minute-bar highs and lows from 2016 on, which explains the gap. Both find Monday has the smallest median and Friday the smallest mean."})
L.append({"id":"ta95bdcf693","numbers":"same",
 "reference":{"period":["2018-01-02","2025-12-31"],"n":509,"median_move_pct":-0.0730,"mean_move_pct":-0.0267,"closed_lower_k":275,"closed_lower_pct":54.0275,"not_evaluable":1},
 "configuration":{"period":["2018-01-02","2025-12-31"],"n":509,"median_move_pct":-0.07,"mean_move_pct":-0.03,"closed_lower_k":275,"closed_lower_pct":54.0},
 "note":"Identical: 509 sessions, 275 closing lower (54.0%), median -0.07%, mean -0.03%; the condition counts (1,001 red first bars, 989 below VWAP) also match."})
L.append({"id":"t310468ee4c","numbers":"same",
 "reference":{"period":["2016-01-04","2026-11-27"],"sessions":2741,"pct_0930_1000":29.7337,"pct_1530_1600":15.2134,"first_or_last_30min_pct":44.9471},
 "configuration":{"period":"Jan 2016 to Nov 2026","sessions":2741,"pct_0930_1000":29.7,"pct_1530_1600":15.2,"first_or_last_30min_pct":44.9},
 "note":"Run from 2016-01-01 to 2026-11-30, the months the configuration stated. Identical session count and half-hour shares to the precision shown."})
L.append({"id":"tc7a8b85122","numbers":"same",
 "reference":{"period":["2010-01-04","2026-11-27"],"mondays":796,"close_above_open":453,"percent":56.9095},
 "configuration":{"period":["2010-01-04","2026-11-27"],"mondays":796,"close_above_open":453,"percent":56.9},
 "note":"Identical counts (453 of 796) and share."})
with open('/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_11/numbers.jsonl','w') as f:
    for o in L: f.write(json.dumps(o)+'\n')
