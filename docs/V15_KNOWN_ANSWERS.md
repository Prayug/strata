# The questions with a known answer, looked at again in version 15

"Check the numbers" asks 17 questions whose answers a separate program had worked out from the raw price files in version 13
(`docs/v13_evidence/recalculation`). Those answers were written down on 11 December 2026, before the last corrections of version 13. So five of
them could never come out again, and three more were never found: the futures questions name no price series, while a stored result names the
one it was calculated on. And since version 14 the page could not even ask those three: it looked for the stored futures bars under a name that does
not exist, and took the error for "none are stored here".

On 24 December 2026 every one was worked out again from the raw files by programs that share no code with Strata, under the rules in force
now, and set beside Strata's own answer, the options trade by trade. (Those programs were written for this one check and are not kept in the
repository.) Twelve stay as they were. These five moved, each for a correction that is named in the list of
`backend/strata/plan/affected.py`. The page shows the earlier answer beside the new one.

| Question | Until version 15 | Now | Why it moved |
|---|---|---|---|
| `spy-race-10` | 240 up first, 955 down first, 1555 neither | 240 up first, 954 down first, 1554 neither | Two days with several missing minutes in a row are left out (`recompute-studies-1`, calculation 7.2.1) |
| `spy-call-stop` | 720 trades, −9,418.39 | 720 trades, −10,179.84 | Targets and stops on recorded prices (`users-r1-A1`, 7.2.3) and the age of a price from the start of its minute (`recompute-backtests-2`, 7.2.1) |
| `qqq-put-hour` | 719 trades, −10,351.92 | 719 trades, −10,369.38 | The age of a price (7.2.1): one exit |
| `spy-straddle` | 712 trades, −13,470.14 | 712 trades, −13,529.31 | The age of a price (7.2.1): two exits |
| `qqq-credit-spread` | 704 trades, −4,782.96 | 704 trades, −6,240.26 | Both of them |

Version 14 gave fewer trades for all five option questions, because it left out days on which it wrongly suspected a missing strike. That is
corrected in calculation 7.4.0 (`backend/strata/core/ladder.py`). The fifth of them, `spy-call-hour`, comes out as it was written down again and
so is not in the table.
