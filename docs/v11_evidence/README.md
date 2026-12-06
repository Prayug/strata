# Evidence for the V11 report

Everything `docs/V11_REPORT.md` says about the evaluation is taken from files in this folder. Nothing here is needed
to run Strata.

| folder or file | what it holds |
| --- | --- |
| `brief.md` | the V11 brief as it was given |
| `eval/` | what was fixed before the evaluation ran: the product brief given to authors and judges, the instructions for the authors, the judges, the simulated user and the reference calculators, the judging rubric, the seal (hashes of the questions and of the code), and the six authors' questions (`eval/heldout/`). Also `scoring_log.md`, the record of every step and decision of the scoring with its time. An entry of that log is never edited; a correction is a new entry |
| `heldout_run/` | the four runs. For each configuration: its state, the packets handed to the judges and its measures. `_judging` and `_numbers` hold what the judges, the reference calculators and the comparers were given and what they returned |
| `results/` | the tally (`tables.md`, `summary.json`, `rows.json`, `tally.out`), its cross-check by two separately written programs (`crosscheck/`, `crosscheck.out`), the hashes of the code the evaluation ran on (`frozen_code_files.sha256`), and `after_tally/`, the examinations made after the tally was printed |
| `tools/` | the programs that scored the runs, the order they were run in (`SCORING_ORDER.md`), the two separately written tallies (`independent_tally/`), the lock that kept sealed material closed until the tally (`guard/`) and the workflow scripts (`wf/`) |
| `scoring_review/` | the reviews of the scoring tools made before the tally, their findings and what was done about each, the tools as they were before the corrections, and the practice trials |
| `post_evaluation/` | everything changed in the repository after the tally, as a diff; every finding of the reviews of those changes, with what was done about it; the tests added after the evaluation, run against the code as it was evaluated; the before and the after of each corrected calculation; what the whole work took in tokens; and the script and the returned findings of each check of the report against its sources (`report_checks/`). None of the changes was evaluated |
| `report_drafts/sections/` | the report's sections as they were written, with a comment after each paragraph that names the files and lines its statements were taken from. `docs/V11_REPORT.md` is the same text without the comments. A line number in a comment is of the file as it was when the paragraph was written: for a paragraph about the code as evaluated that is the frozen copy, and the changes of `post_evaluation/` have since moved some of those lines in the file as it is now |

## What is not in the repository

- Each run's working folders (`heldout_run/*/sandbox`, `results`, `xdata`, `xrun`): the sandbox databases and the
  stored plan results of the runs, about 730 MB. They stay on the developer's machine and are ignored by git. A run's
  state, packets, verdicts, comparisons and measures are the record, and those are here.
- `heldout_run_first_round/`: the first round of the reference calculations. It was set aside unread before the
  tally, when the calculators were found able to see each other's working folders, and the calculations were done
  again under conditions that prevent it (the appendix of the report, "The shared scratch folder"). The folder is
  closed to reading and ignored by git.
- The stored market history the calculations ran on. It is the developer's own store as it ended on 2026-11-27.
- The desktop application's own records of the session: the developer's conversation with the user and every
  agent's transcript. The counts of tokens (`post_evaluation/session_tokens.md`,
  `results/after_tally/tools_claude_tokens.md`), the traces in `results/after_tally/handed_out_twice.txt`, what the
  question authors and the assistant agents did with their tools (`results/after_tally/agents_named.txt`), and the
  user's two decisions of 2026-12-04 (how Claude was to be reached, and the size of the evaluation) rest on those
  records. The scripts that read them are kept beside what they made.

## Reading the record files

Some record files written by the runs and by the agents name folders of the developer's machine (a run's
`state.json`, files under `heldout_run/_judging` and `heldout_run/_numbers`). They are part of the sealed record and
were left as written.
