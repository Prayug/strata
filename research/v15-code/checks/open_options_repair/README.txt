Not applied. A reviewer found these at 21:20 on 24 December 2026, after the last full test run (change 5b264a6).

1. A wrong strike can be bought and confirmed: a list of strikes made before the day's close is dropped whole, though the strikes it names stay listed (f3.py, f3_spy.py, f3_alpaca.py).
2. A good trade can be refused: when signals of several days want one contract on one day, the oldest list wins (a2.py).
3. A right trade can be taken away again: a list of a later day still counts against an earlier one (a1.py).
4. Rare: a damaged file asked.parquet makes every strike known from the open on (asked.py). No repair here.

repair.patch covers 1 to 3. The reviewer ran test_v15_lists.py, test_v15_ladder.py and test_v14_options.py with it, and 140 made-up markets: 13 wrong choices gone, 21 right ones back, none worse.
The complete test suite has NOT been run with it. Apply it on the branch v15-final, run everything once, then let somebody else look at it.
All prices in the scripts are made up. h.py is what they share.
