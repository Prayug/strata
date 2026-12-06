# The workflow scripts of the evaluation

The scripts the Workflow tool was given: every version of the two scoring scripts, and the two that ran the
conversations. A script holds no question and no path of the machine: the folders are
passed in as arguments. Hashes are the first 16 characters of the sha256. The times a version was in place are read
from the files' own times.

| file | sha256 | used for |
|---|---|---|
| `eval_run.js` | fc9dd182ab3a0125 | the sealed passes of `tools-claude` (outside assistants through the MCP bridge, simulated users), and the first passes of `rules` and `reader-local` |
| `eval_loop.js` | cbce0cb5a6dfc5a5 | the later passes of `reader-local` and the passes of `tools-local`: simulated users, then one pass of the run tool, in turn. The later passes of `rules` (begun at 11:21 on 2026-12-04) ran this script's first state, which differed in the description line and in the text that tells the pass agent how to run a pass and wait for it; that state was overwritten at 11:55 the same day and is not kept as a file (the simulated users' instructions were the same) |
| `eval_numbers.v1.js` | bccf750476aa7555 | rehearsals only (in place until 14:10 on 2026-12-05) |
| `eval_numbers.v2_trouble_text.js` | b08c97d20e49c5ae | the first round of calculators: the runs begun at 14:12 and 14:21 on 2026-12-05 (set aside, D12) |
| `eval_numbers.v3.js` | 281faabf31b82e94 | the first round of calculators: the runs begun from 14:24 to 14:32 on 2026-12-05 (set aside, D12) |
| `eval_numbers.v4_trial1.js` | 1fbb514b1c026073 | the first practice trial of the conditions of D12 only (practice questions, 19:29 on 2026-12-05) |
| `eval_numbers.js` | 7b0903d19b41240f | calculators (from the second round on), reconcilers, comparers: as v4, with the rule that every command runs in the agent's own `work/` folder |
| `eval_judge.v1.js` | 33f450606475f3f2 | rehearsals only |
| `eval_judge.v2.js` | 10540789e9fbef7d | never used on a sealed turn (replaced before any judging) |
| `eval_judge.v3.js` | a3435c22df74a8ba | never used with a judge (before the rule that every command runs in the judge's own folder) |
| `eval_judge.js` | 18752443e96a3462 | the judges |

The scoring log (`eval/scoring_log.md`) says what changed between the versions and why.
