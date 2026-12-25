Not applied. A reviewer found these at 21:22 on 24 December 2026, after the last full test run (change 5b264a6).

A worthless rule looks good
1. What an object from a library holds is neither counted nor noticed when it changes, for example a decision tree trained on all years (a3_tree.py, a12_stale.py). Older than tonight.
2. A linear formula with 40 numbers fitted on all years needs no statement (a13_linear.py). No repair here.
3. A stored result without the new check counts as if it had passed it (a17_old.py).
An honest rule is accused
4. The test "does it know the days" blames the signal for what the rule's own filter or stop earns, and the draw decides (a1_filter.py, a6_exits.py, a8_draws.py).
5. A pair that trades daily with changing sides counts as its own benchmark (a7_pair.py).
6. A leg left out by its own filter counts as missing prices (a11_pair_filter.py).
7. A signal that holds a dataclass is refused at the first asking (a9_process.py). Older than tonight.
8. A rule that learns for three years before its first trade counts as a fixed pattern (a10_warmup.py).

repairs.diff covers all but number 2. The reviewer ran the tests of labels, joins, times and evidence with it: 186 passed.
The complete test suite has NOT been run with it. Apply it on the branch v15-final, run everything once, then let somebody else look at it.
All prices in the scripts are made up. lib.py is what they share.
